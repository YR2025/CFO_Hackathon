import { getApiAuthToken, getApiBaseUrl, getApiCompanyId } from "./api.ts";
import type {
  CFOAgentApprovalDecisionRequest,
  CFOAgentApprovalItem,
  CFOAgentApprovalListResponse,
  CFOAgentApprovalStatus,
  CFOAgentChatHistoryResponse,
  CFOAgentChatRequest,
  CFOAgentEvidenceDetailResponse,
  CFOAgentInsightsResponse,
  CFOAgentRunCreateRequest,
  CFOAgentRunDetail,
  CFOAgentRunListResponse,
  CFOAgentRunSummary,
  CFOAgentScenarioType,
  CFOAgentToolDescriptor,
  ChatResponse,
  ScenarioRequestPayloadMap,
  ToolResult,
} from "../types/api.ts";

export type CFOAgentErrorCode =
  | "unauthorized"
  | "forbidden"
  | "not_found"
  | "conflict"
  | "validation"
  | "bad_request"
  | "server"
  | "network";

const SUPPORTED_SCENARIO_TYPES: ReadonlySet<string> = new Set<CFOAgentScenarioType>([
  "what_if",
  "monte_carlo",
  "forecast",
  "lp",
  "sensitivity",
  "pareto",
  "spc",
  "roi",
]);

function mapStatusToErrorCode(status: number): CFOAgentErrorCode {
  if (status === 401) return "unauthorized";
  if (status === 403) return "forbidden";
  if (status === 404) return "not_found";
  if (status === 409) return "conflict";
  if (status === 422) return "validation";
  if (status >= 400 && status < 500) return "bad_request";
  if (status === 0) return "network";
  return "server";
}

export class CFOAgentApiError extends Error {
  status: number;
  code: CFOAgentErrorCode;
  detail: string;
  reasons?: string[];
  rawBody?: unknown;

  constructor(
    status: number,
    detail: string,
    options?: { reasons?: string[]; rawBody?: unknown; code?: CFOAgentErrorCode }
  ) {
    super(detail);
    this.name = "CFOAgentApiError";
    this.status = status;
    this.code = options?.code ?? mapStatusToErrorCode(status);
    this.detail = detail;
    this.reasons = options?.reasons;
    this.rawBody = options?.rawBody;
  }
}

export function parseApiErrorDetail(
  body: unknown,
  status: number
): { detail: string; reasons?: string[] } {
  const fallback = `Request failed (${status})`;
  if (!body || typeof body !== "object") {
    return { detail: typeof body === "string" && body.trim() ? body.trim() : fallback };
  }

  const record = body as Record<string, unknown>;
  const rawDetail = "detail" in record ? record.detail : body;

  if (typeof rawDetail === "string") {
    return { detail: rawDetail.trim() || fallback };
  }

  if (Array.isArray(rawDetail)) {
    const messages = rawDetail
      .map((entry) => {
        if (typeof entry === "string") return entry;
        if (entry && typeof entry === "object") {
          const item = entry as Record<string, unknown>;
          const loc = Array.isArray(item.loc)
            ? item.loc
                .filter((part) => part !== "body" && part !== "query")
                .map((part) => String(part))
                .join(".")
            : "";
          const msg = typeof item.msg === "string" ? item.msg : JSON.stringify(item);
          return loc ? `${loc}: ${msg}` : msg;
        }
        return String(entry);
      })
      .filter(Boolean);
    return { detail: messages.length > 0 ? messages.join("; ") : fallback };
  }

  if (rawDetail && typeof rawDetail === "object") {
    const detailObj = rawDetail as Record<string, unknown>;
    const message =
      typeof detailObj.message === "string" && detailObj.message.trim()
        ? detailObj.message.trim()
        : fallback;
    const reasons = Array.isArray(detailObj.reasons)
      ? detailObj.reasons.map((r) => String(r)).filter(Boolean)
      : undefined;
    return { detail: message, reasons: reasons?.length ? reasons : undefined };
  }

  return { detail: fallback };
}

export function formatUserFriendlyError(err: unknown): string {
  if (err instanceof CFOAgentApiError) {
    const reasonsSuffix =
      err.reasons && err.reasons.length > 0 ? ` (${err.reasons.join("; ")})` : "";
    switch (err.code) {
      case "unauthorized":
        return `Authentication required or session expired: ${err.detail}`;
      case "forbidden":
        return `Permission denied: ${err.detail}`;
      case "not_found":
        return `Requested resource was not found for the active company: ${err.detail}`;
      case "conflict":
        return `Action conflict: ${err.detail}${reasonsSuffix}`;
      case "validation":
        return `Invalid input: ${err.detail}`;
      case "network":
        return `CFO Agent service is unreachable. Confirm SmartLedger backend is running and try again.`;
      default:
        return `${err.detail}${reasonsSuffix}`;
    }
  }
  if (err instanceof Error) {
    return err.message;
  }
  return "An unexpected error occurred while communicating with the CFO Agent API.";
}

function buildQuery(params?: Record<string, string | number | boolean | null | undefined>): string {
  if (!params) return "";
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") {
      sp.set(k, String(v));
    }
  });
  const s = sp.toString();
  return s ? `?${s}` : "";
}

export interface CfoAgentClientDeps {
  fetchFn?: typeof fetch;
  getBaseUrl: () => string;
  getAuthToken: () => string | null;
  getCompanyId: () => string | null;
}

export function createCfoAgentClient(deps: CfoAgentClientDeps) {
  const execFetch = (...args: Parameters<typeof fetch>) =>
    (deps.fetchFn ?? fetch)(...args);

  function buildHeaders(extra?: HeadersInit, hasJsonBody = false): Record<string, string> {
    const headers: Record<string, string> = {};
    if (extra) {
      if (extra instanceof Headers) {
        extra.forEach((value, key) => {
          headers[key] = value;
        });
      } else if (Array.isArray(extra)) {
        extra.forEach(([key, value]) => {
          headers[key] = value;
        });
      } else {
        Object.assign(headers, extra);
      }
    }
    const token = deps.getAuthToken();
    const companyId = deps.getCompanyId();
    if (token) {
      headers["Authorization"] = `Bearer ${token}`;
    }
    if (companyId) {
      headers["X-Company-Id"] = companyId;
    }
    if (hasJsonBody && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }
    return headers;
  }

  async function requestJson<T>(path: string, options: RequestInit = {}): Promise<T> {
    const hasJsonBody =
      options.body !== undefined &&
      !(typeof FormData !== "undefined" && options.body instanceof FormData);
    const headers = buildHeaders(options.headers, hasJsonBody);
    const url = `${deps.getBaseUrl()}/cfo-agent${path}`;

    let res: Response;
    try {
      res = await execFetch(url, { ...options, headers });
    } catch (networkErr) {
      throw new CFOAgentApiError(
        0,
        networkErr instanceof Error ? networkErr.message : "Network request failed",
        { code: "network" }
      );
    }

    if (res.status === 204) {
      return undefined as unknown as T;
    }

    const contentType = res.headers.get("content-type") || "";
    if (!res.ok) {
      let parsedBody: unknown = null;
      if (contentType.includes("application/json")) {
        try {
          parsedBody = await res.json();
        } catch {
          parsedBody = null;
        }
      } else {
        try {
          parsedBody = await res.text();
        } catch {
          parsedBody = null;
        }
      }
      const { detail, reasons } = parseApiErrorDetail(parsedBody, res.status);
      throw new CFOAgentApiError(res.status, detail, { reasons, rawBody: parsedBody });
    }

    return (await res.json()) as T;
  }

  return {
    listTools: () => requestJson<CFOAgentToolDescriptor[]>("/tools"),

    createRun: (payload: CFOAgentRunCreateRequest) =>
      requestJson<CFOAgentRunSummary>("/runs", {
        method: "POST",
        body: JSON.stringify(payload),
      }),

    listRuns: (params?: { page?: number; page_size?: number }) =>
      requestJson<CFOAgentRunListResponse>(`/runs${buildQuery(params)}`),

    getRun: (runId: string) =>
      requestJson<CFOAgentRunDetail>(`/runs/${encodeURIComponent(runId)}`),

    cancelRun: (runId: string) =>
      requestJson<CFOAgentRunSummary>(`/runs/${encodeURIComponent(runId)}/cancel`, {
        method: "POST",
      }),

    deleteRun: (runId: string) =>
      requestJson<void>(`/runs/${encodeURIComponent(runId)}`, {
        method: "DELETE",
      }),

    getRunEvidence: (runId: string, evidenceId: string) =>
      requestJson<CFOAgentEvidenceDetailResponse>(
        `/runs/${encodeURIComponent(runId)}/evidence/${encodeURIComponent(evidenceId)}`
      ),

    downloadRunReport: async (runId: string): Promise<{ blob: Blob; filename: string }> => {
      const headers = buildHeaders(undefined, false);
      const url = `${deps.getBaseUrl()}/cfo-agent/runs/${encodeURIComponent(runId)}/report`;

      let res: Response;
      try {
        res = await execFetch(url, { headers });
      } catch (networkErr) {
        throw new CFOAgentApiError(
          0,
          networkErr instanceof Error ? networkErr.message : "Network request failed",
          { code: "network" }
        );
      }

      if (!res.ok) {
        const contentType = res.headers.get("content-type") || "";
        let parsedBody: unknown = null;
        if (contentType.includes("application/json")) {
          try {
            parsedBody = await res.json();
          } catch {
            parsedBody = null;
          }
        } else {
          try {
            parsedBody = await res.text();
          } catch {
            parsedBody = null;
          }
        }
        const { detail, reasons } = parseApiErrorDetail(parsedBody, res.status);
        throw new CFOAgentApiError(res.status, detail, { reasons, rawBody: parsedBody });
      }

      const blob = await res.blob();
      if (blob.size === 0) {
        throw new CFOAgentApiError(500, "Generated executive PDF report is empty.");
      }

      const disposition = res.headers.get("content-disposition") || "";
      const match = disposition.match(/filename="?([^";]+)"?/i);
      const filename = match ? match[1] : `smartledger_cfo_agent_run_${runId}.pdf`;
      return { blob, filename };
    },

    sendChat: (payload: CFOAgentChatRequest) =>
      requestJson<ChatResponse>("/chat", {
        method: "POST",
        body: JSON.stringify(payload),
      }),

    getChatHistory: (params?: { page?: number; page_size?: number }) =>
      requestJson<CFOAgentChatHistoryResponse>(`/chat/history${buildQuery(params)}`),

    runScenario: <K extends CFOAgentScenarioType>(
      scenarioType: K,
      payload: ScenarioRequestPayloadMap[K] | Record<string, unknown>
    ) => {
      if (!SUPPORTED_SCENARIO_TYPES.has(scenarioType)) {
        throw new CFOAgentApiError(
          400,
          `Unsupported scenario type '${String(scenarioType)}'.`,
          { code: "bad_request" }
        );
      }
      if (payload && typeof payload === "object" && "company_id" in payload) {
        throw new CFOAgentApiError(
          400,
          "company_id must not be provided in scenario payloads.",
          { code: "bad_request" }
        );
      }
      return requestJson<ToolResult>(`/scenarios/${encodeURIComponent(scenarioType)}`, {
        method: "POST",
        body: JSON.stringify(payload ?? {}),
      });
    },

    getInsights: (params?: { start_date?: string; end_date?: string; currency?: string }) =>
      requestJson<CFOAgentInsightsResponse>(`/insights${buildQuery(params)}`),

    listApprovals: (params?: {
      status?: CFOAgentApprovalStatus;
      run_id?: string;
      page?: number;
      page_size?: number;
    }) => requestJson<CFOAgentApprovalListResponse>(`/approvals${buildQuery(params)}`),

    decideApproval: (approvalId: string, payload: CFOAgentApprovalDecisionRequest) => {
      const strictBody: CFOAgentApprovalDecisionRequest = {
        decision: payload.decision,
      };
      if (payload.decision_note !== undefined && payload.decision_note !== null) {
        const trimmed = payload.decision_note.trim();
        if (trimmed) {
          strictBody.decision_note = trimmed;
        }
      }
      return requestJson<CFOAgentApprovalItem>(
        `/approvals/${encodeURIComponent(approvalId)}/decision`,
        {
          method: "POST",
          body: JSON.stringify(strictBody),
        }
      );
    },
  };
}

export function triggerBlobDownload(blob: Blob, filename: string): void {
  const objectUrl = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = objectUrl;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(objectUrl);
}

export const cfoAgentApi = createCfoAgentClient({
  getBaseUrl: getApiBaseUrl,
  getAuthToken: getApiAuthToken,
  getCompanyId: getApiCompanyId,
});
