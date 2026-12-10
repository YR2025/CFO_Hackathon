import React from "react";
import { Download, FileText, Loader2 } from "lucide-react";
import { Badge } from "../ui/Badge";
import { EmptyState, ErrorState } from "../ui/States";
import { formatCurrency, formatSignedCurrency } from "../../lib/format";
import type { CFOAgentRunDetail } from "../../types/api";
import {
  CFO_AGENT_DISCLAIMER_AR,
  CFO_AGENT_DISCLAIMER_EN,
  approvalStatusBadgeVariant,
  runStatusBadgeVariant,
  severityBadgeVariant,
} from "./helpers";

interface ReportPreviewProps {
  run: CFOAgentRunDetail | null;
  downloading: boolean;
  downloadError: string | null;
  onDownloadPdf: (runId: string) => Promise<void>;
}

export const ReportPreview: React.FC<ReportPreviewProps> = ({
  run,
  downloading,
  downloadError,
  onDownloadPdf,
}) => {
  if (!run) {
    return (
      <EmptyState
        title="No investigation report available"
        description="Select or complete a CFO Agent investigation to preview and download its auditable Executive PDF Report."
      />
    );
  }

  const isInProgress = run.status === "queued" || run.status === "running";

  return (
    <section className="space-y-5 rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-200 pb-4">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <FileText className="h-4 w-4 text-slate-700" />
            <h3 className="text-base font-semibold text-slate-900">
              Executive CFO Investigation Report
            </h3>
            <Badge variant={runStatusBadgeVariant(run.status)}>{run.status.toUpperCase()}</Badge>
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Contract v{run.contract_version} · Formula v{run.formula_version} · Period{" "}
            {run.period_start} to {run.period_end} ({run.currency})
          </p>
        </div>

        <button
          type="button"
          disabled={downloading || isInProgress}
          onClick={() => onDownloadPdf(run.id)}
          className="inline-flex items-center gap-2 rounded-lg bg-navy-900 px-4 py-2 text-xs font-semibold text-white hover:bg-navy-800 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {downloading ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <Download className="h-4 w-4" />
          )}
          {downloading
            ? "Generating PDF..."
            : isInProgress
              ? "Report Pending Completion"
              : "Download Executive PDF"}
        </button>
      </div>

      {isInProgress && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900">
          Report download is unavailable while the investigation is still {run.status}. Wait for
          completion to export the full PDF.
        </div>
      )}

      {downloadError && (
        <ErrorState title="Executive PDF Download Failed" message={downloadError} />
      )}

      {/* Executive Summary */}
      <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
        <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
          Objective & Executive Summary
        </div>
        <div className="mt-1 text-sm font-semibold text-slate-900" dir="auto">
          {run.objective}
        </div>
        <p className="mt-2 whitespace-pre-line text-xs leading-relaxed text-slate-700" dir="auto">
          {run.executive_summary || "No executive summary recorded."}
        </p>
      </div>

      {/* Profit Bridge Table */}
      {run.waterfall.length > 0 && (
        <div>
          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Reconciled Profit Bridge ({run.currency})
          </h4>
          <div className="mt-2 overflow-x-auto rounded-lg border border-slate-200">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-[11px] uppercase text-slate-500">
                <tr>
                  <th className="px-3 py-2">Driver / Stage</th>
                  <th className="px-3 py-2">Type</th>
                  <th className="px-3 py-2 text-right">Amount</th>
                  <th className="px-3 py-2 text-right">Evidence</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {run.waterfall.map((w, i) => (
                  <tr key={`${w.label}-${i}`}>
                    <td className="px-3 py-2 font-medium text-slate-900" dir="auto">
                      {w.label}
                    </td>
                    <td className="px-3 py-2 uppercase text-[11px] text-slate-500">{w.type}</td>
                    <td className="px-3 py-2 text-right font-mono font-semibold tabular-nums text-slate-900">
                      {w.type === "delta"
                        ? formatSignedCurrency(w.value, run.currency)
                        : formatCurrency(w.value, run.currency)}
                    </td>
                    <td className="px-3 py-2 text-right font-mono text-[11px] text-blue-700">
                      {w.evidence_id || "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Findings & Memo Summary */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-lg border border-slate-200 p-4">
          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Key Findings ({run.findings.length})
          </h4>
          {run.findings.length === 0 ? (
            <p className="mt-2 text-xs text-slate-400">No findings recorded.</p>
          ) : (
            <ul className="mt-2 space-y-2 text-xs">
              {run.findings.map((f, idx) => (
                <li key={idx} className="rounded border border-slate-100 bg-slate-50 p-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <Badge variant={severityBadgeVariant(f.severity)}>{f.severity}</Badge>
                    <span className="font-mono text-[10px] text-slate-500">
                      {f.evidence_ids.join(", ") || "—"}
                    </span>
                  </div>
                  <div className="mt-1 font-semibold text-slate-900" dir="auto">
                    {f.title}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="rounded-lg border border-slate-200 p-4">
          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Boardroom Memo & Recommendations
          </h4>
          {run.memo ? (
            <div className="mt-2 space-y-2 text-xs">
              <p className="font-semibold text-slate-900" dir="auto">
                {run.memo.recommendation}
              </p>
              <div className="text-[11px] text-slate-600">
                Consensus: <strong>{run.memo.consensus_pct}%</strong> · Confidence:{" "}
                <strong>{Math.round(run.memo.confidence * 100)}%</strong>
              </div>
            </div>
          ) : (
            <p className="mt-2 text-xs text-slate-400">No Boardroom memo recorded.</p>
          )}

          {run.recommendations.length > 0 && (
            <ul className="mt-3 space-y-1.5 border-t border-slate-100 pt-2.5 text-xs">
              {run.recommendations.map((r, idx) => (
                <li key={r.id || idx} className="flex items-center justify-between gap-2">
                  <span className="truncate text-slate-800" dir="auto">
                    {r.title}
                  </span>
                  <Badge variant={approvalStatusBadgeVariant(r.status)}>{r.status}</Badge>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      {/* Compliance Disclaimer Footer */}
      <div className="rounded-lg border border-slate-200 bg-slate-50 px-4 py-2.5 text-center text-[11px] text-slate-600">
        <div dir="rtl" className="font-medium text-slate-800">
          {CFO_AGENT_DISCLAIMER_AR}
        </div>
        <div>{CFO_AGENT_DISCLAIMER_EN}</div>
      </div>
    </section>
  );
};
