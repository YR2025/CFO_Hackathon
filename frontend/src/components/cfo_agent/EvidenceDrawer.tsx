import React, { useState } from "react";
import { CheckCircle2, ChevronDown, ChevronUp, XCircle } from "lucide-react";
import { Badge } from "../ui/Badge";
import { Drawer } from "../ui/Overlays";
import { ErrorState, LoadingSkeleton } from "../ui/States";
import { formatDateTime } from "../../lib/format";
import type { CFOAgentEvidenceDetailResponse } from "../../types/api";
import { classifyToolResultType, resultTypeBadgeVariant, resultTypeLabel } from "./helpers";

interface EvidenceDrawerProps {
  open: boolean;
  evidenceId: string | null;
  data: CFOAgentEvidenceDetailResponse | null;
  loading: boolean;
  error: string | null;
  onClose: () => void;
  onRetry: () => void;
}

export const EvidenceDrawer: React.FC<EvidenceDrawerProps> = ({
  open,
  evidenceId,
  data,
  loading,
  error,
  onClose,
  onRetry,
}) => {
  const [showRawPayload, setShowRawPayload] = useState(false);

  const resultType = data ? classifyToolResultType(data.tool_name, data.output_payload) : "actual";

  return (
    <Drawer
      open={open}
      onClose={onClose}
      title={data ? `Evidence ${data.evidence_id} · ${data.tool_name}` : `Evidence ${evidenceId || ""}`}
      subtitle={
        data
          ? `Run ${data.run_id} · Step ${data.step_index} · ${data.elapsed_ms} ms`
          : "Persisted tool call payload & verification evidence"
      }
    >
      {loading && <LoadingSkeleton rows={4} />}

      {!loading && error && (
        <ErrorState
          title="Unable to load evidence record"
          message={error}
          onRetry={onRetry}
        />
      )}

      {!loading && !error && data && (
        <div className="space-y-5 text-xs">
          {/* Status & Classification */}
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded bg-navy-900 px-2.5 py-0.5 font-mono text-xs font-bold text-white">
              {data.evidence_id}
            </span>
            <Badge variant={resultTypeBadgeVariant(resultType)}>
              {resultTypeLabel(resultType)}
            </Badge>
            {data.ok ? (
              <Badge variant="success">
                <CheckCircle2 className="h-3 w-3" /> Tool Succeeded
              </Badge>
            ) : (
              <Badge variant="danger">
                <XCircle className="h-3 w-3" /> {data.error_code || "Tool Failed"}
              </Badge>
            )}
            <span className="text-[11px] text-slate-500">
              Recorded: {formatDateTime(data.created_at)}
            </span>
          </div>

          {data.output_summary && (
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-3.5">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                Tool Summary
              </div>
              <p className="mt-1 text-xs leading-relaxed text-slate-800" dir="auto">
                {data.output_summary}
              </p>
            </div>
          )}

          {!data.ok && data.error_message && (
            <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-rose-800">
              <strong>Error:</strong> {data.error_message}
            </div>
          )}

          {data.warnings.length > 0 && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-amber-900">
              <div className="font-semibold">Warnings</div>
              <ul className="mt-1 list-disc space-y-0.5 pl-4">
                {data.warnings.map((w, idx) => (
                  <li key={idx} dir="auto">
                    {w}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {/* Input Parameters */}
          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Tool Input Parameters
            </h3>
            <pre className="mt-1.5 overflow-x-auto rounded-lg border border-slate-200 bg-slate-900 p-3 font-mono text-[11px] text-slate-100">
              {JSON.stringify(data.input_payload, null, 2)}
            </pre>
          </div>

          {/* Structured Evidence Items */}
          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Verified Evidence Items ({data.evidence.length})
            </h3>
            {data.evidence.length === 0 ? (
              <p className="mt-1.5 text-slate-500">No structured evidence items attached.</p>
            ) : (
              <div className="mt-2 space-y-3">
                {data.evidence.map((ev, idx) => (
                  <div
                    key={`${ev.source_type}-${idx}`}
                    className="rounded-lg border border-slate-200 bg-white p-3.5 shadow-sm"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-slate-900" dir="auto">
                        {ev.label}
                      </span>
                      <Badge variant="neutral">{ev.source_type}</Badge>
                    </div>

                    {Object.keys(ev.metrics).length > 0 && (
                      <div className="mt-2.5 overflow-x-auto">
                        <table className="w-full text-left text-xs">
                          <tbody className="divide-y divide-slate-100">
                            {Object.entries(ev.metrics).map(([k, v]) => (
                              <tr key={k}>
                                <td className="py-1 pr-3 font-mono text-[11px] text-slate-500">
                                  {k}
                                </td>
                                <td className="py-1 text-right font-mono font-semibold text-slate-900 tabular-nums">
                                  {typeof v === "object" && v !== null
                                    ? JSON.stringify(v)
                                    : String(v ?? "—")}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}

                    {ev.record_ids.length > 0 && (
                      <div className="mt-2 border-t border-slate-100 pt-2">
                        <div className="text-[11px] font-medium text-slate-500">
                          Referenced Record IDs ({ev.record_ids.length})
                        </div>
                        <div className="mt-1 flex flex-wrap gap-1">
                          {ev.record_ids.slice(0, 20).map((rid) => (
                            <span
                              key={rid}
                              className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-700"
                            >
                              {rid}
                            </span>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Raw Output Payload (Collapsible) */}
          <div>
            <button
              type="button"
              onClick={() => setShowRawPayload((s) => !s)}
              className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-700 hover:text-blue-700"
            >
              {showRawPayload ? (
                <ChevronUp className="h-3.5 w-3.5" />
              ) : (
                <ChevronDown className="h-3.5 w-3.5" />
              )}
              {showRawPayload ? "Hide Raw Tool Output Payload" : "Show Raw Tool Output Payload"}
            </button>
            {showRawPayload && (
              <pre className="mt-2 overflow-x-auto rounded-lg border border-slate-200 bg-slate-900 p-3 font-mono text-[11px] text-slate-100">
                {JSON.stringify(data.output_payload, null, 2)}
              </pre>
            )}
          </div>
        </div>
      )}
    </Drawer>
  );
};
