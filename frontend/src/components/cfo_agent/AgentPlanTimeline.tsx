import React from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Cpu,
  Loader2,
  SkipForward,
  XCircle,
} from "lucide-react";
import { Badge } from "../ui/Badge";
import { EmptyState } from "../ui/States";
import { formatDateTime } from "../../lib/format";
import type { CFOAgentRunDetail, PlanStep } from "../../types/api";
import { runStatusBadgeVariant, shouldPollRun } from "./helpers";

interface AgentPlanTimelineProps {
  run: CFOAgentRunDetail | null;
  loading?: boolean;
}

function StepIcon({ status }: { status: PlanStep["status"] }) {
  switch (status) {
    case "completed":
      return <CheckCircle2 className="h-4 w-4 text-emerald-600" />;
    case "running":
      return <Loader2 className="h-4 w-4 animate-spin text-blue-600" />;
    case "failed":
      return <XCircle className="h-4 w-4 text-rose-600" />;
    case "skipped":
      return <SkipForward className="h-4 w-4 text-slate-400" />;
    case "pending":
    default:
      return <Clock className="h-4 w-4 text-slate-400" />;
  }
}

export const AgentPlanTimeline: React.FC<AgentPlanTimelineProps> = ({ run, loading }) => {
  if (loading && !run) {
    return (
      <div className="animate-pulse rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="h-4 w-44 rounded bg-slate-200" />
        <div className="mt-4 space-y-2.5">
          <div className="h-10 rounded bg-slate-100" />
          <div className="h-10 rounded bg-slate-100" />
          <div className="h-10 rounded bg-slate-100" />
        </div>
      </div>
    );
  }

  if (!run) {
    return (
      <EmptyState
        title="No investigation selected"
        description="Start a new CFO Agent investigation above or select a previous run from history to inspect its plan and progress."
      />
    );
  }

  const polling = shouldPollRun(run);

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      {/* Header & Metadata */}
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-4">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant={runStatusBadgeVariant(run.status)}>
              {polling && <Loader2 className="h-3 w-3 animate-spin" />}
              STATUS: {run.status.toUpperCase()}
            </Badge>
            <Badge variant={run.execution_mode === "local_ai" ? "info" : "warning"}>
              <Cpu className="h-3 w-3" />
              {run.execution_mode === "local_ai"
                ? `Local AI (${run.model_name || "Ollama"})`
                : "Deterministic Fallback"}
            </Badge>
            <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] font-semibold text-slate-700">
              {run.currency}
            </span>
            <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] tabular-nums text-slate-600">
              {run.period_start} → {run.period_end}
            </span>
          </div>
          <h3 className="mt-2 text-base font-semibold text-slate-900" dir="auto">
            {run.objective}
          </h3>
        </div>
        <div className="text-right text-[11px] text-slate-500 tabular-nums">
          <div>
            Steps: <strong className="text-slate-700">{run.step_count}</strong> · Tools:{" "}
            <strong className="text-slate-700">{run.tool_call_count}</strong>
          </div>
          <div>
            Elapsed:{" "}
            <strong className="text-slate-700">
              {run.elapsed_ms > 0 ? `${(run.elapsed_ms / 1000).toFixed(2)}s` : "—"}
            </strong>
          </div>
        </div>
      </div>

      {/* Mode / Warning / Error Banners */}
      {run.execution_mode === "deterministic_fallback" && (
        <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-900">
          <strong>Deterministic Mode:</strong> Executed using verified financial calculation tools
          without local LLM phrasing
          {run.warning_message ? ` — ${run.warning_message}` : "."}
        </div>
      )}

      {run.status === "failed" && (
        <div
          role="alert"
          className="mt-3 flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-800"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
          <div>
            <strong>Investigation Failed:</strong>{" "}
            {run.error_message || "The run terminated unexpectedly."}
          </div>
        </div>
      )}

      {run.status === "cancelled" && (
        <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs text-slate-700">
          <strong>Investigation Cancelled:</strong>{" "}
          {run.error_message || "Run was cancelled before completion."}
        </div>
      )}

      {run.warnings.length > 0 && (
        <div className="mt-3 space-y-1 rounded-lg border border-amber-200 bg-amber-50/70 px-3.5 py-2.5 text-xs text-amber-900">
          <div className="font-semibold">Run Warnings ({run.warnings.length})</div>
          <ul className="list-disc space-y-0.5 pl-4">
            {run.warnings.map((w, idx) => (
              <li key={idx} dir="auto">
                {w}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Executive Summary */}
      {run.executive_summary && (
        <div className="mt-4 rounded-lg border border-blue-200 bg-blue-50/60 p-3.5">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-blue-800">
            Executive Summary
          </div>
          <p className="mt-1 whitespace-pre-line text-sm text-slate-900" dir="auto">
            {run.executive_summary}
          </p>
        </div>
      )}

      {/* Execution Plan Steps */}
      <div className="mt-4">
        <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
          Investigation Plan & Progress
        </h4>
        {run.steps.length === 0 ? (
          <div className="mt-2 rounded-lg border border-dashed border-slate-200 px-4 py-5 text-center text-xs text-slate-500">
            {polling
              ? "Waiting for agent runtime to emit execution steps..."
              : "No execution steps were recorded for this run."}
          </div>
        ) : (
          <ol className="mt-2.5 space-y-2">
            {run.steps.map((step) => (
              <li
                key={step.step_index}
                className="flex items-start gap-3 rounded-lg border border-slate-200 bg-slate-50/50 px-3.5 py-2.5"
              >
                <div className="mt-0.5 shrink-0">
                  <StepIcon status={step.status} />
                </div>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-900" dir="auto">
                      Step {step.step_index}: {step.title}
                    </span>
                    <Badge
                      variant={
                        step.status === "completed"
                          ? "success"
                          : step.status === "failed"
                            ? "danger"
                            : step.status === "running"
                              ? "info"
                              : "neutral"
                      }
                    >
                      {step.status}
                    </Badge>
                  </div>
                  {step.rationale && (
                    <p className="mt-1 text-xs text-slate-600" dir="auto">
                      {step.rationale}
                    </p>
                  )}
                  {(step.started_at || step.completed_at) && (
                    <div className="mt-1 text-[11px] text-slate-400">
                      {step.started_at && `Started: ${formatDateTime(step.started_at)}`}
                      {step.started_at && step.completed_at && " · "}
                      {step.completed_at && `Completed: ${formatDateTime(step.completed_at)}`}
                    </div>
                  )}
                </div>
              </li>
            ))}
          </ol>
        )}
      </div>
    </section>
  );
};
