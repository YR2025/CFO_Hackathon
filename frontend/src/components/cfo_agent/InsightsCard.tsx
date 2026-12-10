import React from "react";
import { Lightbulb, PlayCircle } from "lucide-react";
import { Badge } from "../ui/Badge";
import { EmptyState, ErrorState, LoadingSkeleton } from "../ui/States";
import type { CFOAgentInsightsResponse } from "../../types/api";
import { resultTypeBadgeVariant, resultTypeLabel, severityBadgeVariant } from "./helpers";

interface InsightsCardProps {
  data: CFOAgentInsightsResponse | null;
  loading: boolean;
  error: string | null;
  canRun?: boolean;
  onRetry: () => void;
  onInvestigateInsight?: (objective: string) => void;
}

export const InsightsCard: React.FC<InsightsCardProps> = ({
  data,
  loading,
  error,
  canRun = false,
  onRetry,
  onInvestigateInsight,
}) => {
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Lightbulb className="h-4 w-4 text-amber-600" />
          <h3 className="text-sm font-semibold text-slate-900">Proactive CFO Insights</h3>
          {data && (
            <Badge variant={resultTypeBadgeVariant(data.result_type)}>
              {resultTypeLabel(data.result_type)}
            </Badge>
          )}
        </div>
        {data && (
          <span className="text-[11px] text-slate-500 tabular-nums">
            {data.period.start_date} → {data.period.end_date} · {data.currency}
          </span>
        )}
      </div>

      {error && (
        <div className="mt-3">
          <ErrorState title="Unable to load CFO insights" message={error} onRetry={onRetry} />
        </div>
      )}

      {loading && !data ? (
        <div className="mt-4">
          <LoadingSkeleton rows={3} />
        </div>
      ) : !data || data.insights.length === 0 ? (
        <div className="mt-4">
          <EmptyState
            title="No proactive insights for this window"
            description={
              data?.warnings?.[0] ||
              "No posted financial transactions or budget variances were found for the active period and currency."
            }
          />
        </div>
      ) : (
        <div className="mt-4 space-y-3">
          {data.insights.map((insight, idx) => (
            <article
              key={`${insight.category}-${idx}`}
              className="rounded-lg border border-slate-200 bg-slate-50/70 p-3.5"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Badge variant={severityBadgeVariant(insight.severity)}>
                    {insight.severity.toUpperCase()}
                  </Badge>
                  <span className="text-xs font-semibold text-slate-700">{insight.category}</span>
                </div>
                <span className="font-mono text-[11px] text-slate-500">
                  {insight.currency} · {insight.period_start}..{insight.period_end}
                </span>
              </div>
              <h4 className="mt-2 text-xs font-bold text-slate-900" dir="auto">
                {insight.title}
              </h4>
              <p className="mt-1 text-xs text-slate-700" dir="auto">
                {insight.detail}
              </p>
              {canRun && onInvestigateInsight && (
                <button
                  type="button"
                  onClick={() => onInvestigateInsight(insight.title)}
                  className="mt-2 inline-flex items-center gap-1 text-[11px] font-semibold text-blue-700 hover:underline"
                >
                  <PlayCircle className="h-3.5 w-3.5" />
                  Investigate in Workspace
                </button>
              )}
            </article>
          ))}

          {data.assumptions.length > 0 && (
            <p className="text-[11px] text-slate-500">
              <strong>Basis:</strong> {data.assumptions.join(" ")}
            </p>
          )}
        </div>
      )}
    </section>
  );
};
