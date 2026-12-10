import { CFOAgentApiError } from "../../lib/cfoAgentApi.ts";
import type {
  CFOAgentApprovalDecisionRequest,
  CFOAgentApprovalItem,
  CFOAgentApprovalListResponse,
  CFOAgentApprovalStatus,
  CFOAgentRunDetail,
  CFOAgentRunStatus,
} from "../../types/api.ts";
import { isTerminalPollingError, isTerminalRunStatus, shouldPollRun } from "./helpers.ts";

export interface RequestGuard {
  next: () => number;
  invalidate: () => void;
  current: () => number;
  isCurrent: (token: number) => boolean;
}

/**
 * Monotonic generation guard for invalidating stale in-flight async requests
 * across rapid company switches, run switches, or component unmounts.
 */
export function createRequestGuard(): RequestGuard {
  let generation = 0;
  return {
    next: () => {
      generation += 1;
      return generation;
    },
    invalidate: () => {
      generation += 1;
    },
    current: () => generation,
    isCurrent: (token: number) => token === generation,
  };
}

export interface RunPollingControllerOptions {
  pollIntervalMs: number;
  fetchRun: (runId: string) => Promise<CFOAgentRunDetail>;
  onUpdate: (run: CFOAgentRunDetail) => void;
  onTerminal: (run: CFOAgentRunDetail) => void | Promise<void>;
  onError: (err: unknown, stopped: boolean) => void;
  setTimer?: (fn: () => void, ms: number) => unknown;
  clearTimer?: (handle: unknown) => void;
}

export interface RunPollingController {
  start: (runId: string, status: CFOAgentRunStatus) => void;
  stop: () => void;
  isPolling: () => boolean;
  isInFlight: () => boolean;
  getActiveRunId: () => string | null;
}

/**
 * Single-interval, overlap-safe, stale-response-safe run polling controller.
 * - Does not recreate timers when `start()` is called again for the same active run.
 * - Never resets its in-flight guard while a request is still unresolved.
 * - Automatically stops on terminal run states (`completed`/`failed`/`cancelled`)
 *   and terminal HTTP errors (`401`/`403`/`404`).
 */
export function createRunPollingController(
  options: RunPollingControllerOptions
): RunPollingController {
  const setTimerFn =
    options.setTimer ?? ((fn: () => void, ms: number) => globalThis.setInterval(fn, ms));
  const clearTimerFn =
    options.clearTimer ?? ((handle: unknown) => globalThis.clearInterval(handle as ReturnType<typeof setInterval>));

  let timerHandle: unknown = null;
  let activeRunId: string | null = null;
  let sessionToken = 0;
  let inFlightCount = 0;

  const stop = () => {
    sessionToken += 1;
    activeRunId = null;
    if (timerHandle !== null) {
      clearTimerFn(timerHandle);
      timerHandle = null;
    }
  };

  const tick = (runId: string, token: number) => {
    if (token !== sessionToken || activeRunId !== runId) {
      return;
    }
    if (inFlightCount > 0) {
      return;
    }

    inFlightCount += 1;
    void options
      .fetchRun(runId)
      .then(async (updated) => {
        if (token !== sessionToken || activeRunId !== runId) {
          return;
        }
        options.onUpdate(updated);
        if (isTerminalRunStatus(updated.status)) {
          stop();
          await options.onTerminal(updated);
        }
      })
      .catch((err: unknown) => {
        if (token !== sessionToken || activeRunId !== runId) {
          return;
        }
        const terminalErr = isTerminalPollingError(err);
        if (terminalErr) {
          stop();
        }
        options.onError(err, terminalErr);
      })
      .finally(() => {
        inFlightCount = Math.max(0, inFlightCount - 1);
      });
  };

  const start = (runId: string, status: CFOAgentRunStatus) => {
    if (!runId || !shouldPollRun({ status })) {
      stop();
      return;
    }
    if (activeRunId === runId && timerHandle !== null) {
      return;
    }

    stop();
    activeRunId = runId;
    const token = sessionToken;
    timerHandle = setTimerFn(() => tick(runId, token), options.pollIntervalMs);
  };

  return {
    start,
    stop,
    isPolling: () => timerHandle !== null,
    isInFlight: () => inFlightCount > 0,
    getActiveRunId: () => activeRunId,
  };
}

export interface ApprovalCoordinatorState {
  approvals: CFOAgentApprovalItem[];
  pendingApprovals: CFOAgentApprovalItem[];
  pendingCount: number;
}

export interface ApprovalCoordinatorOptions {
  listApprovals: (params?: {
    status?: CFOAgentApprovalStatus;
    page?: number;
    page_size?: number;
  }) => Promise<CFOAgentApprovalListResponse>;
  decideApproval: (
    approvalId: string,
    payload: CFOAgentApprovalDecisionRequest
  ) => Promise<CFOAgentApprovalItem>;
  onRefreshRun?: () => Promise<void>;
}

/**
 * Coordinates approval list loading, independent pending-count tracking,
 * synchronous duplicate-submission prevention, and 409 conflict recovery.
 */
export function createApprovalCoordinator(options: ApprovalCoordinatorOptions) {
  const inFlightDecisions = new Set<string>();

  async function loadForFilter(
    filter: CFOAgentApprovalStatus | "all",
    currentState: ApprovalCoordinatorState
  ): Promise<ApprovalCoordinatorState> {
    const res = await options.listApprovals({
      status: filter === "all" ? undefined : filter,
      page: 1,
      page_size: 50,
    });

    if (filter === "all") {
      const pendingItems = res.items.filter((item) => item.status === "pending");
      // If total exceeds the single page size, also query authoritative pending total
      if (res.total > res.items.length) {
        const pendingRes = await options.listApprovals({
          status: "pending",
          page: 1,
          page_size: 50,
        });
        return {
          approvals: res.items,
          pendingApprovals: pendingRes.items,
          pendingCount: pendingRes.total,
        };
      }
      return {
        approvals: res.items,
        pendingApprovals: pendingItems,
        pendingCount: pendingItems.length,
      };
    }

    if (filter === "pending") {
      return {
        approvals: res.items,
        pendingApprovals: res.items,
        pendingCount: res.total,
      };
    }

    // Filtered to "approved" or "rejected": preserve authoritative pending count & preview
    return {
      approvals: res.items,
      pendingApprovals: currentState.pendingApprovals,
      pendingCount: currentState.pendingCount,
    };
  }

  async function refreshAfterMutation(
    filter: CFOAgentApprovalStatus | "all",
    currentState: ApprovalCoordinatorState
  ): Promise<ApprovalCoordinatorState> {
    if (filter === "all" || filter === "pending") {
      return loadForFilter(filter, currentState);
    }

    const [filteredRes, pendingRes] = await Promise.all([
      options.listApprovals({ status: filter, page: 1, page_size: 50 }),
      options.listApprovals({ status: "pending", page: 1, page_size: 50 }),
    ]);

    return {
      approvals: filteredRes.items,
      pendingApprovals: pendingRes.items,
      pendingCount: pendingRes.total,
    };
  }

  async function submitDecision(
    approvalId: string,
    payload: CFOAgentApprovalDecisionRequest,
    filter: CFOAgentApprovalStatus | "all",
    currentState: ApprovalCoordinatorState
  ): Promise<
    | { skipped: true }
    | { skipped: false; ok: true; nextState: ApprovalCoordinatorState }
    | { skipped: false; ok: false; error: unknown; nextState?: ApprovalCoordinatorState }
  > {
    if (inFlightDecisions.has(approvalId)) {
      return { skipped: true };
    }

    inFlightDecisions.add(approvalId);
    try {
      await options.decideApproval(approvalId, payload);
      const [nextState] = await Promise.all([
        refreshAfterMutation(filter, currentState),
        options.onRefreshRun ? options.onRefreshRun() : Promise.resolve(),
      ]);
      return { skipped: false, ok: true, nextState };
    } catch (err) {
      let nextState: ApprovalCoordinatorState | undefined;
      const isConflict =
        (err instanceof CFOAgentApiError && err.status === 409) ||
        (Boolean(err) &&
          typeof err === "object" &&
          "status" in (err as Record<string, unknown>) &&
          (err as { status?: unknown }).status === 409);

      if (isConflict) {
        try {
          const [refreshed] = await Promise.all([
            refreshAfterMutation(filter, currentState),
            options.onRefreshRun ? options.onRefreshRun() : Promise.resolve(),
          ]);
          nextState = refreshed;
        } catch {
          // Preserve original 409 error even if background refresh fails
        }
      }
      return { skipped: false, ok: false, error: err, nextState };
    } finally {
      inFlightDecisions.delete(approvalId);
    }
  }

  return {
    loadForFilter,
    refreshAfterMutation,
    submitDecision,
    isDecisionInFlight: (approvalId: string) => inFlightDecisions.has(approvalId),
  };
}
