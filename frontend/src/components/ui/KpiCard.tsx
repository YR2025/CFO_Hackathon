import React from "react";
import { ArrowUpRight, Info } from "lucide-react";

interface KpiCardProps {
  title: string;
  value: string;
  subtitle?: string;
  currency?: string;
  periodLabel?: string;
  formulaTooltip?: string;
  tone?: "default" | "positive" | "negative" | "accent";
  onClick?: () => void;
  badge?: React.ReactNode;
}

export const KpiCard: React.FC<KpiCardProps> = ({
  title,
  value,
  subtitle,
  currency,
  periodLabel,
  formulaTooltip,
  tone = "default",
  onClick,
  badge,
}) => {
  const valueTone =
    tone === "positive"
      ? "text-emerald-700"
      : tone === "negative"
        ? "text-rose-700"
        : tone === "accent"
          ? "text-blue-700"
          : "text-slate-900";

  const Wrapper = onClick ? "button" : "div";

  return (
    <Wrapper
      type={onClick ? "button" : undefined}
      onClick={onClick}
      className={`group relative flex w-full flex-col justify-between rounded-xl border border-slate-200 bg-white p-5 text-left shadow-sm transition-all ${
        onClick
          ? "cursor-pointer hover:border-blue-300 hover:shadow-md focus:outline-none focus:ring-2 focus:ring-blue-500/40"
          : ""
      }`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-1.5">
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            {title}
          </span>
          {formulaTooltip && (
            <span
              title={formulaTooltip}
              className="inline-flex text-slate-400 hover:text-slate-600"
              onClick={(e) => e.stopPropagation()}
            >
              <Info className="h-3.5 w-3.5" aria-label={formulaTooltip} />
            </span>
          )}
        </div>
        <div className="flex items-center gap-1.5">
          {badge}
          {onClick && (
            <ArrowUpRight className="h-4 w-4 text-slate-400 transition-transform group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-blue-600" />
          )}
        </div>
      </div>

      <div className={`mt-3 text-2xl font-bold tracking-tight tabular-nums ${valueTone}`}>
        {value}
      </div>

      <div className="mt-3 flex items-center justify-between gap-2 border-t border-slate-100 pt-2.5 text-xs text-slate-500">
        <span className="min-w-0 flex-1 truncate" title={subtitle || periodLabel || ""}>
          {subtitle || periodLabel || ""}
        </span>
        {currency && (
          <span className="shrink-0 rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] font-medium text-slate-600">
            {currency}
          </span>
        )}
      </div>
    </Wrapper>
  );
};
