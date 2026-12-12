import React from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Legend,
  Line,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { formatCompactNumber, formatCurrency, formatPeriodLabel, toNumber } from "../../lib/format";
import type {
  BreakdownItem,
  BudgetMonthlyComparison,
  CashFlowTrendPoint,
  TimeSeriesPoint,
} from "../../types/api";

const PALETTE = ["#1D4ED8", "#0F766E", "#475569", "#0369A1", "#B45309", "#6D28D9", "#BE123C", "#334155"];

export const RevenueVsExpensesChart: React.FC<{
  data: TimeSeriesPoint[];
  currency: string;
}> = ({ data, currency }) => {
  const chartData = data.map((d) => ({
    period: formatPeriodLabel(d.period),
    revenue: toNumber(d.revenue),
    expenses: toNumber(d.expenses),
    net_profit: toNumber(d.net_profit),
  }));

  return (
    <div className="h-72 w-full">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={chartData} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
          <XAxis dataKey="period" tick={{ fontSize: 12, fill: "#64748B" }} axisLine={{ stroke: "#CBD5E1" }} tickLine={false} />
          <YAxis tickFormatter={formatCompactNumber} tick={{ fontSize: 12, fill: "#64748B" }} axisLine={false} tickLine={false} width={56} />
          <Tooltip
            formatter={(val: number, name: string) => [formatCurrency(val, currency), name]}
            contentStyle={{
              borderRadius: "10px",
              border: "1px solid #E2E8F0",
              boxShadow: "0 4px 12px rgba(15,23,42,0.08)",
              fontSize: "12px",
            }}
          />
          <Legend wrapperStyle={{ fontSize: "12px", paddingTop: "8px" }} />
          <Bar dataKey="revenue" name="Revenue" fill="#1D4ED8" radius={[4, 4, 0, 0]} maxBarSize={28} />
          <Bar dataKey="expenses" name="Expenses" fill="#94A3B8" radius={[4, 4, 0, 0]} maxBarSize={28} />
          <Line type="monotone" dataKey="net_profit" name="Net Profit" stroke="#0F766E" strokeWidth={2.2} dot={{ r: 3 }} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
};

export const SingleMetricTrendChart: React.FC<{
  data: TimeSeriesPoint[];
  metric: "revenue" | "expenses";
  currency: string;
  color?: string;
  label?: string;
}> = ({ data, metric, currency, color = "#1D4ED8", label }) => {
  const chartData = data.map((d) => ({
    period: formatPeriodLabel(d.period),
    value: toNumber(d[metric]),
  }));

  return (
    <div className="h-64 w-full">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={chartData} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
          <defs>
            <linearGradient id={`grad-${metric}`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="5%" stopColor={color} stopOpacity={0.22} />
              <stop offset="95%" stopColor={color} stopOpacity={0.01} />
            </linearGradient>
          </defs>
          <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
          <XAxis dataKey="period" tick={{ fontSize: 12, fill: "#64748B" }} axisLine={{ stroke: "#CBD5E1" }} tickLine={false} />
          <YAxis tickFormatter={formatCompactNumber} tick={{ fontSize: 12, fill: "#64748B" }} axisLine={false} tickLine={false} width={56} />
          <Tooltip
            formatter={(val: number) => [formatCurrency(val, currency), label || metric]}
            contentStyle={{ borderRadius: "10px", border: "1px solid #E2E8F0", fontSize: "12px" }}
          />
          <Area type="monotone" dataKey="value" stroke={color} strokeWidth={2.2} fill={`url(#grad-${metric})`} />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
};

export const HorizontalBreakdownChart: React.FC<{
  items: BreakdownItem[];
  currency: string;
  onSelect?: (item: BreakdownItem) => void;
}> = ({ items, currency, onSelect }) => {
  const top = items.slice(0, 8).map((item, idx) => ({
    ...item,
    numericAmount: toNumber(item.amount),
    fill: PALETTE[idx % PALETTE.length],
  }));

  if (top.length === 0) {
    return <p className="py-8 text-center text-sm text-slate-400">No breakdown records in selected period.</p>;
  }

  return (
    <div className="h-64 w-full">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={top} layout="vertical" margin={{ top: 4, right: 16, left: 10, bottom: 4 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" horizontal={false} />
          <XAxis type="number" tickFormatter={formatCompactNumber} tick={{ fontSize: 11, fill: "#64748B" }} axisLine={false} tickLine={false} />
          <YAxis
            type="category"
            dataKey="name"
            width={130}
            tick={{ fontSize: 11, fill: "#334155" }}
            axisLine={false}
            tickLine={false}
          />
          <Tooltip
            formatter={(val: number) => [formatCurrency(val, currency), "Amount"]}
            contentStyle={{ borderRadius: "10px", border: "1px solid #E2E8F0", fontSize: "12px" }}
          />
          <Bar
            dataKey="numericAmount"
            radius={[0, 4, 4, 0]}
            maxBarSize={22}
            className={onSelect ? "cursor-pointer" : undefined}
            onClick={(entry) => {
              if (onSelect && entry) onSelect(entry as unknown as BreakdownItem);
            }}
          >
            {top.map((entry, idx) => (
              <Cell key={entry.name + idx} fill={entry.fill} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
};

export const DonutBreakdownChart: React.FC<{
  items: BreakdownItem[];
  currency: string;
}> = ({ items, currency }) => {
  const primaryItems = items.length > 6 ? items.slice(0, 6) : items;
  const remainderItems = items.length > 6 ? items.slice(6) : [];
  const top = primaryItems.map((item, idx) => ({
    name: item.name,
    value: toNumber(item.amount),
    share: item.share_pct,
    fill: PALETTE[idx % PALETTE.length],
  }));

  if (remainderItems.length > 0) {
    const otherCents = remainderItems.reduce((acc, item) => acc + Math.round(toNumber(item.amount) * 100), 0);
    const totalCents = items.reduce((acc, item) => acc + Math.round(toNumber(item.amount) * 100), 0);
    const otherShare = totalCents > 0 ? ((otherCents / totalCents) * 100).toFixed(2) : null;
    top.push({
      name: "Other",
      value: otherCents / 100,
      share: otherShare,
      fill: "#94A3B8",
    });
  }

  if (top.length === 0) {
    return <p className="py-8 text-center text-sm text-slate-400">No data in selected period.</p>;
  }

  return (
    <div className="flex flex-col items-center gap-3">
      <div className="h-40 w-40 shrink-0">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie data={top} dataKey="value" nameKey="name" innerRadius={44} outerRadius={68} paddingAngle={2}>
              {top.map((entry, idx) => (
                <Cell key={entry.name + idx} fill={entry.fill} />
              ))}
            </Pie>
            <Tooltip
              formatter={(val: number, name: string) => [formatCurrency(val, currency), name]}
              contentStyle={{ borderRadius: "10px", border: "1px solid #E2E8F0", fontSize: "12px" }}
            />
          </PieChart>
        </ResponsiveContainer>
      </div>
      <div className="w-full space-y-2">
        {top.map((item) => (
          <div key={item.name} className="flex items-center justify-between gap-2 text-xs">
            <div className="flex min-w-0 items-center gap-2">
              <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ backgroundColor: item.fill }} />
              <span className="truncate font-medium text-slate-700" title={item.name}>
                {item.name}
              </span>
            </div>
            <div className="shrink-0 whitespace-nowrap text-right tabular-nums text-slate-600">
              <span className="font-semibold text-slate-900">{formatCurrency(item.value, currency)}</span>
              {item.share && <span className="ml-1 text-slate-400">({item.share}%)</span>}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
};

export const CashFlowTrendChart: React.FC<{
  data: CashFlowTrendPoint[];
  currency: string;
}> = ({ data, currency }) => {
  const chartData = data.map((d) => ({
    period: formatPeriodLabel(d.period),
    inflows: toNumber(d.inflows),
    outflows: toNumber(d.outflows),
    ending_balance: toNumber(d.ending_balance),
  }));

  return (
    <div className="h-72 w-full">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={chartData} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
          <XAxis dataKey="period" tick={{ fontSize: 12, fill: "#64748B" }} axisLine={{ stroke: "#CBD5E1" }} tickLine={false} />
          <YAxis tickFormatter={formatCompactNumber} tick={{ fontSize: 12, fill: "#64748B" }} axisLine={false} tickLine={false} width={56} />
          <Tooltip
            formatter={(val: number, name: string) => [formatCurrency(val, currency), name]}
            contentStyle={{ borderRadius: "10px", border: "1px solid #E2E8F0", fontSize: "12px" }}
          />
          <Legend wrapperStyle={{ fontSize: "12px", paddingTop: "8px" }} />
          <Bar dataKey="inflows" name="Cash Inflows" fill="#0F766E" radius={[4, 4, 0, 0]} maxBarSize={24} />
          <Bar dataKey="outflows" name="Cash Outflows" fill="#E11D48" radius={[4, 4, 0, 0]} maxBarSize={24} />
          <Line type="monotone" dataKey="ending_balance" name="Closing Balance" stroke="#1D4ED8" strokeWidth={2.4} dot={{ r: 3 }} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
};

export const BudgetMonthlyChart: React.FC<{
  data: BudgetMonthlyComparison[];
  currency: string;
  mode: "revenue" | "expenses";
}> = ({ data, currency, mode }) => {
  const chartData = data.map((d) => ({
    period: formatPeriodLabel(d.period),
    budget: toNumber(mode === "revenue" ? d.budgeted_revenue : d.budgeted_expenses),
    actual: toNumber(mode === "revenue" ? d.actual_revenue : d.actual_expenses),
  }));

  return (
    <div className="h-64 w-full">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={chartData} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
          <XAxis dataKey="period" tick={{ fontSize: 12, fill: "#64748B" }} axisLine={{ stroke: "#CBD5E1" }} tickLine={false} />
          <YAxis tickFormatter={formatCompactNumber} tick={{ fontSize: 12, fill: "#64748B" }} axisLine={false} tickLine={false} width={56} />
          <Tooltip
            formatter={(val: number, name: string) => [formatCurrency(val, currency), name]}
            contentStyle={{ borderRadius: "10px", border: "1px solid #E2E8F0", fontSize: "12px" }}
          />
          <Legend wrapperStyle={{ fontSize: "12px", paddingTop: "8px" }} />
          <Bar dataKey="budget" name="Budget" fill="#CBD5E1" radius={[4, 4, 0, 0]} maxBarSize={22} />
          <Bar
            dataKey="actual"
            name="Actual"
            fill={mode === "revenue" ? "#1D4ED8" : "#0F172A"}
            radius={[4, 4, 0, 0]}
            maxBarSize={22}
          />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
};
