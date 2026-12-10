import React, { useState } from "react";
import { ChevronLeft, ChevronRight, History, Trash2 } from "lucide-react";
import { Badge } from "../ui/Badge";
import { ConfirmDialog } from "../ui/Overlays";
import { EmptyState, ErrorState, LoadingSkeleton } from "../ui/States";
import { formatDateTime } from "../../lib/format";
import type { CFOAgentRunSummary } from "../../types/api";
import { canDeleteRuns, isTerminalRunStatus, runStatusBadgeVariant } from "./helpers";

interface RunHistoryListProps {
  runs: CFOAgentRunSummary[];
  total: number;
  page: number;
  pageSize: number;
  selectedRunId: string | null;
  loading: boolean;
  error: string | null;
  userRole?: string | null;
  deletingId: string | null;
  onSelectRun: (runId: string) => void;
  onPageChange: (page: number) => void;
  onDeleteRun: (runId: string) => Promise<void>;
  onRetry: () => void;
}

export const RunHistoryList: React.FC<RunHistoryListProps> = ({
  runs,
  total,
  page,
  pageSize,
  selectedRunId,
  loading,
  error,
  userRole,
  deletingId,
  onSelectRun,
  onPageChange,
  onDeleteRun,
  onRetry,
}) => {
  const [confirmDeleteRun, setConfirmDeleteRun] = useState<CFOAgentRunSummary | null>(null);
  const canDelete = canDeleteRuns(userRole);
  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <History className="h-4 w-4 text-slate-700" />
          <h3 className="text-sm font-semibold text-slate-900">
            Investigation History ({total})
          </h3>
        </div>
        <span className="text-[11px] text-slate-500">
          Page {page} of {totalPages}
        </span>
      </div>

      {error && (
        <div className="mt-3">
          <ErrorState title="Unable to load investigation history" message={error} onRetry={onRetry} />
        </div>
      )}

      {loading && runs.length === 0 ? (
        <div className="mt-4">
          <LoadingSkeleton rows={3} />
        </div>
      ) : runs.length === 0 ? (
        <div className="mt-4">
          <EmptyState
            title="No past investigations"
            description="Launch your first CFO Agent investigation to build an auditable decision history."
          />
        </div>
      ) : (
        <div className="mt-3 space-y-2">
          {runs.map((run) => {
            const isSelected = run.id === selectedRunId;
            const deletable = canDelete && isTerminalRunStatus(run.status);

            return (
              <div
                key={run.id}
                className={`flex items-start justify-between gap-2 rounded-lg border p-3 transition-colors ${
                  isSelected
                    ? "border-blue-400 bg-blue-50/60"
                    : "border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50/70"
                }`}
              >
                <button
                  type="button"
                  onClick={() => onSelectRun(run.id)}
                  className="min-w-0 flex-1 text-left"
                >
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge variant={runStatusBadgeVariant(run.status)}>{run.status}</Badge>
                    <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-slate-700">
                      {run.currency}
                    </span>
                    <span className="text-[11px] tabular-nums text-slate-500">
                      {run.period_start} → {run.period_end}
                    </span>
                  </div>
                  <div className="mt-1.5 truncate text-xs font-semibold text-slate-900" dir="auto">
                    {run.objective}
                  </div>
                  <div className="mt-1 text-[11px] text-slate-500">
                    {run.execution_mode === "local_ai" ? "Local AI" : "Deterministic"} ·{" "}
                    {run.step_count} steps · {run.tool_call_count} tools ·{" "}
                    {formatDateTime(run.created_at)}
                  </div>
                </button>

                {deletable && (
                  <button
                    type="button"
                    aria-label={`Delete run ${run.objective}`}
                    disabled={deletingId === run.id}
                    onClick={() => setConfirmDeleteRun(run)}
                    className="shrink-0 rounded-md p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600 disabled:opacity-50"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                )}
              </div>
            );
          })}
        </div>
      )}

      {totalPages > 1 && (
        <div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-3">
          <button
            type="button"
            disabled={page <= 1 || loading}
            onClick={() => onPageChange(page - 1)}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40"
          >
            <ChevronLeft className="h-3.5 w-3.5" /> Prev
          </button>
          <button
            type="button"
            disabled={page >= totalPages || loading}
            onClick={() => onPageChange(page + 1)}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40"
          >
            Next <ChevronRight className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      <ConfirmDialog
        open={confirmDeleteRun !== null}
        title="Delete Investigation Run"
        message={`Permanently delete investigation "${confirmDeleteRun?.objective || ""}" and its persisted trace?`}
        confirmLabel="Delete Run"
        danger
        loading={Boolean(deletingId)}
        onCancel={() => setConfirmDeleteRun(null)}
        onConfirm={async () => {
          if (!confirmDeleteRun) return;
          await onDeleteRun(confirmDeleteRun.id);
          setConfirmDeleteRun(null);
        }}
      />
    </section>
  );
};
