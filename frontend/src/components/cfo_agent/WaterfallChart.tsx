import React from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ArrowDown, ArrowUp, BarChart3, Minus } from "lucide-react";
import { Badge } from "../ui/Badge";
import { EmptyState } from "../ui/States";
import { formatCurrency, formatSignedCurrency } from "../../lib/format";
import type { PeriodWindow, WaterfallItem } from "../../types/api";
import { buildWaterfallChartData, type WaterfallChartDatum } from "./helpers";

interface WaterfallChartProps {
  items: WaterfallItem[];
  currency: string;
  period: PeriodWindow | null;
  previousPeriod: PeriodWindow | null;
  runId: string | null;
  onOpenEvidence: (runId: string, evidenceId: string) => void;
}

interface WaterfallTooltipProps {
  active?: boolean;
  payload?: Array<{ payload?: WaterfallChartDatum }>;
  currency: string;
}

export const WaterfallTooltipContent: React.FC<WaterfallTooltipProps> = ({
  active,
  payload,
  currency,
}) => {
  if (!active || !payload || payload.length === 0) return null;
  const row = payload[0]?.payload;
  if (!row) return null;

  const formatted =
    row.type === "delta"
      ? formatSignedCurrency(row.rawValue, currency)
      : formatCurrency(row.rawValue, currency);

  return (
    <div className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs shadow-md">
      <div className="font-semibold text-slate-900" dir="auto">
        {row.label}
      </div>
      <div className="mt-1 font-mono font-bold tabular-nums text-slate-800">
        {formatted} ({row.valueK >= 0 && row.type === "delta" ? "+" : ""}
        {row.valueK.toFixed(1)}k)
      </div>
      {row.type === "delta" && (
        <div className="mt-0.5 font-mono text-[11px] text-slate-500 tabular-nums">
          Bridge: {row.startK.toFixed(1)}k → {row.endK.toFixed(1)}k
        </div>
      )}
      {row.evidence_id && (
        <div className="mt-0.5 font-mono text-[10px] text-blue-700">
          Evidence: {row.evidence_id}
        </div>
      )}
    </div>
  );
};

export const WaterfallChart: React.FC<WaterfallChartProps> = ({
  items,
  currency,
  period,
  previousPeriod,
  runId,
  onOpenEvidence,
}) => {
  if (items.length === 0) {
    return (
      <EmptyState
        title="No profit bridge waterfall available"
        description="Run an investigation across two periods to generate a reconciled profit bridge from posted transactions."
      />
    );
  }

  const data = buildWaterfallChartData(items);

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <BarChart3 className="h-4 w-4 text-slate-700" />
            <h3 className="text-sm font-semibold text-slate-900">
              Profit Bridge Waterfall (Values in Thousands · {currency})
            </h3>
            <Badge variant="info">ACTUAL</Badge>
          </div>
          {period && (
            <p className="mt-1 text-xs text-slate-500">
              {previousPeriod
                ? `${previousPeriod.start_date}..${previousPeriod.end_date} → ${period.start_date}..${period.end_date}`
                : `${period.start_date}..${period.end_date}`}{" "}
              · Full-precision amounts shown in breakdown below.
            </p>
          )}
        </div>
      </div>

      <div className="mt-4 h-72 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 10, right: 16, left: 4, bottom: 10 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
            <XAxis dataKey="label" tick={{ fontSize: 11, fill: "#475569" }} />
            <YAxis
              tick={{ fontSize: 11, fill: "#475569" }}
              tickFormatter={(val: number) => `${val.toFixed(0)}k`}
            />
            <ReferenceLine y={0} stroke="#64748B" strokeWidth={1} />
            <Tooltip content={<WaterfallTooltipContent currency={currency} />} />
            <Bar
              dataKey="range"
              name="Bridge Value"
              radius={[3, 3, 3, 3]}
              isAnimationActive={false}
              onClick={(entry) => {
                const eid = entry?.evidence_id as string | null | undefined;
                if (runId && eid) {
                  onOpenEvidence(runId, eid);
                }
              }}
            >
              {data.map((entry, idx) => (
                <Cell
                  key={`${entry.label}-${idx}`}
                  cursor={runId && entry.evidence_id ? "pointer" : "default"}
                  fill={
                    entry.kind === "total"
                      ? "#1E293B"
                      : entry.kind === "up"
                        ? "#059669"
                        : "#E11D48"
                  }
                />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>

      {/* Exact Full-Currency Chips with ▲▼ + Evidence Click */}
      <div className="mt-4 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
        {data.map((row, idx) => {
          const isPositive = row.rawValue > 0;
          const isNegative = row.rawValue < 0;
          const toneClass =
            row.kind === "total"
              ? "border-slate-200 bg-slate-50 text-slate-900"
              : isPositive
                ? "border-emerald-200 bg-emerald-50/70 text-emerald-900"
                : isNegative
                  ? "border-rose-200 bg-rose-50/70 text-rose-900"
                  : "border-slate-200 bg-slate-50 text-slate-700";

          return (
            <button
              key={`${row.label}-${idx}`}
              type="button"
              disabled={!runId || !row.evidence_id}
              onClick={() => {
                if (runId && row.evidence_id) {
                  onOpenEvidence(runId, row.evidence_id);
                }
              }}
              className={`flex items-center justify-between gap-2 rounded-lg border px-3 py-2 text-left text-xs transition-colors hover:border-blue-400 disabled:cursor-default ${toneClass}`}
            >
              <div className="min-w-0">
                <div className="truncate font-semibold" dir="auto">
                  {row.label}
                </div>
                <div className="mt-0.5 font-mono text-[11px] font-bold tabular-nums">
                  {row.type === "delta"
                    ? formatSignedCurrency(row.rawValue, currency)
                    : formatCurrency(row.rawValue, currency)}
                </div>
              </div>
              <div className="flex shrink-0 items-center gap-1">
                {row.kind !== "total" &&
                  (isPositive ? (
                    <ArrowUp className="h-3.5 w-3.5 text-emerald-700" aria-label="Positive impact" />
                  ) : isNegative ? (
                    <ArrowDown className="h-3.5 w-3.5 text-rose-700" aria-label="Negative impact" />
                  ) : (
                    <Minus className="h-3.5 w-3.5 text-slate-500" aria-label="Neutral" />
                  ))}
                {row.evidence_id && (
                  <span className="rounded bg-white/80 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-blue-700 border border-blue-200">
                    {row.evidence_id}
                  </span>
                )}
              </div>
            </button>
          );
        })}
      </div>
    </section>
  );
};
