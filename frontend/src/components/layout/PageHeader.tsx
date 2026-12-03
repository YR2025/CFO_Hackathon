import React from "react";
import { useApp } from "../../context/AppContext";
import { Badge } from "../ui/Badge";

export const PageHeader: React.FC<{
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
}> = ({ title, subtitle, actions }) => {
  const { activeCompany, dateRange, currency } = useApp();

  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">{title}</h1>
          {activeCompany?.is_demo ? (
            <Badge variant="demo">DEMO DATA</Badge>
          ) : (
            <Badge variant="info">IMPORTED DATA</Badge>
          )}
        </div>
        {subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}
        <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-slate-500">
          <span className="rounded-md border border-slate-200 bg-white px-2 py-0.5 tabular-nums">
            Period: <strong className="text-slate-700">{dateRange.startDate}</strong> to{" "}
            <strong className="text-slate-700">{dateRange.endDate}</strong>
          </span>
          <span className="rounded-md border border-slate-200 bg-white px-2 py-0.5 font-mono">
            Currency: <strong className="text-slate-700">{currency}</strong>
          </span>
        </div>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
};
