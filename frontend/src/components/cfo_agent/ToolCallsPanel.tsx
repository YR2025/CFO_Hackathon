import React, { useState } from "react";
import { CheckCircle2, ChevronDown, ChevronUp, FileSearch, Wrench, XCircle } from "lucide-react";
import { Badge } from "../ui/Badge";
import { EmptyState } from "../ui/States";
import type { CFOAgentToolDescriptor, ToolCallRecord } from "../../types/api";
import { classifyToolResultType, resultTypeBadgeVariant, resultTypeLabel } from "./helpers";

interface ToolCallsPanelProps {
  runId: string | null;
  toolCalls: ToolCallRecord[];
  registeredTools: CFOAgentToolDescriptor[];
  onOpenEvidence: (runId: string, evidenceId: string) => void;
}

export const ToolCallsPanel: React.FC<ToolCallsPanelProps> = ({
  runId,
  toolCalls,
  registeredTools,
  onOpenEvidence,
}) => {
  const [showCatalog, setShowCatalog] = useState(false);

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Wrench className="h-4 w-4 text-slate-700" />
          <h3 className="text-sm font-semibold text-slate-900">
            Deterministic Tool Execution Trace ({toolCalls.length})
          </h3>
        </div>
        {registeredTools.length > 0 && (
          <button
            type="button"
            onClick={() => setShowCatalog((s) => !s)}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
          >
            Registered Tools ({registeredTools.length})
            {showCatalog ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
          </button>
        )}
      </div>

      {showCatalog && registeredTools.length > 0 && (
        <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50 p-3">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            Backend Read-Only Tool Registry (`GET /api/v1/cfo-agent/tools`)
          </div>
          <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {registeredTools.map((tool) => (
              <div key={tool.name} className="rounded border border-slate-200 bg-white p-2.5">
                <div className="font-mono text-xs font-semibold text-slate-900">{tool.name}</div>
                <p className="mt-1 line-clamp-2 text-[11px] text-slate-600">{tool.description}</p>
              </div>
            ))}
          </div>
        </div>
      )}

      {toolCalls.length === 0 ? (
        <div className="mt-3">
          <EmptyState
            title="No tool calls recorded yet"
            description="Every calculation performed during an investigation appears here with its E1..En evidence reference."
          />
        </div>
      ) : (
        <div className="mt-3 space-y-2.5">
          {toolCalls.map((tc) => {
            const resultType = classifyToolResultType(tc.tool_name, tc.output_payload);
            return (
              <div
                key={tc.evidence_id}
                className="rounded-lg border border-slate-200 bg-slate-50/60 p-3.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded bg-navy-900 px-2 py-0.5 font-mono text-xs font-bold text-white">
                      {tc.evidence_id}
                    </span>
                    <span className="font-mono text-xs font-semibold text-slate-900">
                      {tc.tool_name}
                    </span>
                    <Badge variant={resultTypeBadgeVariant(resultType)}>
                      {resultTypeLabel(resultType)}
                    </Badge>
                    {tc.ok ? (
                      <Badge variant="success">
                        <CheckCircle2 className="h-3 w-3" /> OK
                      </Badge>
                    ) : (
                      <Badge variant="danger">
                        <XCircle className="h-3 w-3" /> {tc.error_code || "Error"}
                      </Badge>
                    )}
                    <span className="text-[11px] text-slate-500 tabular-nums">
                      Step {tc.step_index} · {tc.elapsed_ms} ms
                    </span>
                  </div>
                  {runId && (
                    <button
                      type="button"
                      onClick={() => onOpenEvidence(runId, tc.evidence_id)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-blue-200 bg-white px-2.5 py-1 text-xs font-medium text-blue-700 hover:bg-blue-50"
                    >
                      <FileSearch className="h-3.5 w-3.5" />
                      Inspect Evidence
                    </button>
                  )}
                </div>

                {tc.output_summary && (
                  <p className="mt-2 text-xs text-slate-700" dir="auto">
                    {tc.output_summary}
                  </p>
                )}

                {!tc.ok && tc.error_message && (
                  <p className="mt-1.5 text-xs font-medium text-rose-700">{tc.error_message}</p>
                )}

                {tc.warnings.length > 0 && (
                  <div className="mt-1.5 text-[11px] text-amber-800">
                    {tc.warnings.join(" · ")}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
};
