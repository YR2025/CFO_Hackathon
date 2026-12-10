import React from "react";
import { AlertCircle, FileSearch } from "lucide-react";
import { Badge } from "../ui/Badge";
import { EmptyState } from "../ui/States";
import type { Finding, ToolCallRecord } from "../../types/api";
import {
  classifyFindingResultType,
  resultTypeBadgeVariant,
  resultTypeLabel,
  severityBadgeVariant,
} from "./helpers";

interface FindingsPanelProps {
  runId: string | null;
  findings: Finding[];
  toolCalls?: ToolCallRecord[];
  onOpenEvidence: (runId: string, evidenceId: string) => void;
}

export const FindingsPanel: React.FC<FindingsPanelProps> = ({
  runId,
  findings,
  toolCalls,
  onOpenEvidence,
}) => {
  if (findings.length === 0) {
    return (
      <EmptyState
        title="No findings generated"
        description="When an investigation completes, verified findings with severity, period, currency, and evidence citations appear here."
      />
    );
  }

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <AlertCircle className="h-4 w-4 text-slate-700" />
          <h3 className="text-sm font-semibold text-slate-900">
            Verified Financial Findings ({findings.length})
          </h3>
        </div>
        <Badge variant="neutral">Evidence-Linked</Badge>
      </div>

      <div className="mt-4 space-y-3">
        {findings.map((finding, index) => {
          const classification = classifyFindingResultType(finding, toolCalls);
          return (
            <article
              key={`${finding.category}-${finding.title}-${index}`}
              className="rounded-lg border border-slate-200 bg-slate-50/60 p-4"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant={severityBadgeVariant(finding.severity)}>
                    {finding.severity.toUpperCase()}
                  </Badge>
                  <Badge variant={resultTypeBadgeVariant(classification)}>
                    {resultTypeLabel(classification)}
                  </Badge>
                  <span className="rounded bg-white px-2 py-0.5 text-[11px] font-semibold text-slate-700 border border-slate-200">
                    {finding.category}
                  </span>
                </div>
                <div className="flex items-center gap-2 text-[11px] text-slate-500">
                  <span className="tabular-nums">
                    {finding.period_start} → {finding.period_end}
                  </span>
                  <span className="rounded bg-slate-200/70 px-1.5 py-0.5 font-mono font-semibold text-slate-700">
                    {finding.currency}
                  </span>
                </div>
              </div>

              <h4 className="mt-2 text-sm font-semibold text-slate-900" dir="auto">
                {finding.title}
              </h4>
              <p className="mt-1 text-xs leading-relaxed text-slate-700" dir="auto">
                {finding.detail}
              </p>

              {finding.evidence_ids.length > 0 && (
                <div className="mt-3 flex flex-wrap items-center gap-1.5">
                  <span className="text-[11px] font-medium text-slate-500">
                    Supporting evidence:
                  </span>
                  {finding.evidence_ids.map((eid) => (
                    <button
                      key={eid}
                      type="button"
                      disabled={!runId}
                      onClick={() => runId && onOpenEvidence(runId, eid)}
                      className="inline-flex items-center gap-1 rounded border border-blue-200 bg-white px-2 py-0.5 font-mono text-[11px] font-semibold text-blue-700 hover:bg-blue-50 disabled:opacity-50"
                    >
                      <FileSearch className="h-3 w-3" />
                      {eid}
                    </button>
                  ))}
                </div>
              )}
            </article>
          );
        })}
      </div>
    </section>
  );
};
