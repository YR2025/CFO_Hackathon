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

  const cardTone =
    tone === "positive"
      ? "border-emerald-200 border-t-4 border-t-emerald-500 bg-gradient-to-b from-emerald-50/50 to-white"
      : tone === "negative"
        ? "border-rose-200 border-t-4 border-t-rose-500 bg-gradient-to-b from-rose-50/50 to-white"
        : tone === "accent"
          ? "border-blue-200 border-t-4 border-t-blue-600 bg-gradient-to-b from-blue-50/50 to-white"
          : "border-indigo-200/80 border-t-4 border-t-indigo-500 bg-gradient-to-b from-indigo-50/35 to-white";

  const pillTone =
    tone === "positive"
      ? "bg-emerald-100/80 text-emerald-800"
      : tone === "negative"
        ? "bg-rose-100/80 text-rose-800"
        : tone === "accent"
          ? "bg-blue-100/80 text-blue-800"
          : "bg-indigo-50 text-indigo-700";

  const Wrapper = onClick ? "button" : "div";

  return (
    <Wrapper
      type={onClick ? "button" : undefined}
      onClick={onClick}
      className={`group relative flex w-full flex-col justify-between rounded-xl border p-5 text-start shadow-sm transition-all ${cardTone} ${
        onClick
          ? "cursor-pointer hover:shadow-md hover:brightness-[0.99] focus:outline-none focus:ring-2 focus:ring-blue-500/40"
          : ""
      }`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-1.5">
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-600">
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

      <div dir="ltr" className={`mt-3 text-2xl font-bold tracking-tight tabular-nums ${valueTone}`}>
        {value}
      </div>

      <div className="mt-3 flex items-center justify-between gap-2 border-t border-slate-200/70 pt-2.5 text-xs text-slate-600">
        <span className="min-w-0 flex-1 truncate" title={subtitle || periodLabel || ""}>
          {subtitle || periodLabel || ""}
        </span>
        {currency && (
          <span className={`shrink-0 rounded px-2 py-0.5 font-mono text-[11px] font-semibold ${pillTone}`}>
            {currency}
          </span>
        )}
      </div>
    </Wrapper>
  );
};
