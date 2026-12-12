import React, { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AlertTriangle, Clock, Database, FileSpreadsheet, Upload } from "lucide-react";
import { DonutBreakdownChart, RevenueVsExpensesChart, SingleMetricTrendChart } from "../components/charts/FinancialCharts";
import { PageHeader } from "../components/layout/PageHeader";
import { Badge } from "../components/ui/Badge";
import { KpiCard } from "../components/ui/KpiCard";
import { EmptyState, ErrorState, LoadingSkeleton } from "../components/ui/States";
import { useApp } from "../context/AppContext";
import { api, ApiError } from "../lib/api";
import { formatCurrency, formatDate, formatDateTime, formatPercent, formatSignedCurrency, toNumber } from "../lib/format";
import { tr } from "../lib/i18n";
import type { OverviewResponse } from "../types/api";

export const OverviewPage: React.FC = () => {
  const { activeCompany, dateRange, currency, setCurrency, dataVersion, language } = useApp();
  const navigate = useNavigate();

  const [data, setData] = useState<OverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    if (!activeCompany) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.getOverview({
        start_date: dateRange.startDate,
        end_date: dateRange.endDate,
        currency,
      });
      setData(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load executive overview.");
    } finally {
      setLoading(false);
    }
  }, [activeCompany, dateRange.startDate, dateRange.endDate, currency]);

  useEffect(() => {
    loadData();
  }, [loadData, dataVersion]);

  const defMap = new Map((data?.kpi_definitions || []).map((d) => [d.key, `${d.formula} — ${d.notes}`]));
  const periodSub = `${dateRange.startDate} ${tr(language, "to", "إلى")} ${dateRange.endDate}`;

  return (
    <div>
      <PageHeader
        title={tr(language, "Executive Overview", "نظرة تنفيذية عامة")}
        subtitle={tr(
          language,
          "Deterministic financial performance, liquidity position, and data freshness.",
          "الأداء المالي الحتمي، وموقف السيولة، وحداثة البيانات."
        )}
        actions={
          <>
            <button
              type="button"
              onClick={() => navigate("/data-sources")}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              <Upload className="h-3.5 w-3.5" />
              {tr(language, "Import Data", "استيراد البيانات")}
            </button>
            <button
              type="button"
              onClick={() => navigate("/reports")}
              className="inline-flex items-center gap-1.5 rounded-lg bg-navy-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-navy-800"
            >
              <FileSpreadsheet className="h-3.5 w-3.5" />
              {tr(language, "Export Reports", "تصدير التقارير")}
            </button>
          </>
        }
      />

      {loading ? (
        <LoadingSkeleton rows={6} />
      ) : error ? (
        <ErrorState message={error} onRetry={loadData} />
      ) : !data ? null : (
        <div className="space-y-6">
          {/* Currency Isolation Banner when other currencies exist */}
          {data.currency_warning && (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-blue-200 bg-blue-50 px-4 py-3 text-xs text-blue-900">
              <div className="flex items-center gap-2">
                <AlertTriangle className="h-4 w-4 shrink-0 text-blue-600" />
                <span>{data.currency_warning}</span>
              </div>
              <div className="flex items-center gap-1.5">
                {data.available_currencies.map((c) => (
                  <button
                    key={c}
                    type="button"
                    onClick={() => setCurrency(c)}
                    className={`rounded px-2 py-0.5 font-mono text-[11px] font-semibold ${
                      c === data.currency
                        ? "bg-blue-600 text-white"
                        : "border border-blue-200 bg-white text-blue-700 hover:bg-blue-100"
                    }`}
                  >
                    {c}
                  </button>
                ))}
              </div>
            </div>
          )}

          {!data.has_data ? (
            <EmptyState
              title={`No posted ${data.currency} financial records in this period`}
              description="Import an Excel/CSV ledger or connect a read-only PostgreSQL/MySQL database to populate deterministic KPIs and cash flow analytics."
              action={
                <button
                  type="button"
                  onClick={() => navigate("/data-sources")}
                  className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700"
                >
                  <Upload className="h-4 w-4" />
                  Connect Data Source or Upload File
                </button>
              }
            />
          ) : (
            <>
              {/* 8 Clickable KPI Cards */}
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
                <KpiCard
                  title={tr(language, "Total Revenue", "إجمالي الإيرادات")}
                  value={formatCurrency(data.total_revenue, data.currency)}
                  subtitle={`${tr(language, "Operating:", "التشغيلي:")} ${formatCurrency(data.operating_revenue, data.currency)}`}
                  currency={data.currency}
                  periodLabel={periodSub}
                  formulaTooltip={defMap.get("total_revenue")}
                  onClick={() => navigate(`/transactions?type=revenue&status=posted&currency=${data.currency}`)}
                />
                <KpiCard
                  title={tr(language, "Total Expenses", "إجمالي المصروفات")}
                  value={formatCurrency(data.total_expenses, data.currency)}
                  subtitle={`${tr(language, "Operating:", "التشغيلي:")} ${formatCurrency(data.operating_expenses, data.currency)}`}
                  currency={data.currency}
                  periodLabel={periodSub}
                  formulaTooltip={defMap.get("total_expenses")}
                  onClick={() => navigate(`/transactions?type=expense&status=posted&currency=${data.currency}`)}
                />
                <KpiCard
                  title={tr(language, "Operating Profit", "الربح التشغيلي")}
                  value={formatCurrency(data.operating_profit, data.currency)}
                  subtitle={`${tr(language, "Op Margin:", "هامش التشغيل:")} ${formatPercent(data.operating_margin_pct)}`}
                  currency={data.currency}
                  tone={toNumber(data.operating_profit) >= 0 ? "positive" : "negative"}
                  formulaTooltip={defMap.get("operating_profit")}
                  onClick={() =>
                    navigate(`/transactions?operating_classification=operating&status=posted&currency=${data.currency}`)
                  }
                />
                <KpiCard
                  title={tr(language, "Net Profit", "صافي الربح")}
                  value={formatCurrency(data.net_profit, data.currency)}
                  subtitle={`${tr(language, "Net Non-Op:", "صافي غير التشغيلي:")} ${formatSignedCurrency(data.net_non_operating, data.currency)}`}
                  currency={data.currency}
                  tone={toNumber(data.net_profit) >= 0 ? "positive" : "negative"}
                  formulaTooltip={defMap.get("net_profit")}
                  onClick={() => navigate(`/transactions?status=posted&currency=${data.currency}`)}
                />
                <KpiCard
                  title={tr(language, "Net Profit Margin", "هامش صافي الربح")}
                  value={formatPercent(data.profit_margin_pct)}
                  subtitle={periodSub}
                  currency={data.currency}
                  tone={
                    data.profit_margin_pct === null
                      ? "default"
                      : toNumber(data.profit_margin_pct) >= 0
                        ? "positive"
                        : "negative"
                  }
                  formulaTooltip={defMap.get("profit_margin_pct")}
                  onClick={() => navigate("/reports")}
                />
                <KpiCard
                  title={tr(language, "Cash Balance", "الرصيد النقدي")}
                  value={formatCurrency(data.cash_balance, data.currency)}
                  subtitle={tr(language, `As of ${data.end_date} (actual cash entries)`, `حتى ${data.end_date} (التدفقات الفعلية)`)}
                  currency={data.currency}
                  tone="accent"
                  formulaTooltip={defMap.get("cash_balance")}
                  onClick={() => navigate("/cash-flow")}
                />
                <KpiCard
                  title={tr(language, "Accounts Receivable", "الذمم المدينة (مستحقات لنا)")}
                  value={formatCurrency(data.accounts_receivable, data.currency)}
                  subtitle={tr(language, `Unpaid / partially paid revenue · As of ${data.end_date}`, `إيرادات غير محصلة / محصلة جزئياً · حتى ${data.end_date}`)}
                  currency={data.currency}
                  formulaTooltip={defMap.get("accounts_receivable")}
                  onClick={() =>
                    navigate(`/transactions?type=revenue&status=posted&payment_status=unpaid,partially_paid&currency=${data.currency}`)
                  }
                />
                <KpiCard
                  title={tr(language, "Accounts Payable", "الذمم الدائنة (مستحقات علينا)")}
                  value={formatCurrency(data.accounts_payable, data.currency)}
                  subtitle={tr(language, `Unpaid / partially paid expenses · As of ${data.end_date}`, `مصروفات غير مسددة / مسددة جزئياً · حتى ${data.end_date}`)}
                  currency={data.currency}
                  formulaTooltip={defMap.get("accounts_payable")}
                  onClick={() =>
                    navigate(`/transactions?type=expense&status=posted&payment_status=unpaid,partially_paid&currency=${data.currency}`)
                  }
                />
              </div>

              {/* Charts Row 1 */}
              <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
                <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm lg:col-span-2">
                  <div className="mb-4 flex items-center justify-between">
                    <div>
                      <h2 className="text-sm font-semibold text-slate-900">Revenue vs Expenses & Net Profit</h2>
                      <p className="text-xs text-slate-500">
                        Monthly posted ledger comparison ({data.currency})
                      </p>
                    </div>
                  </div>
                  <RevenueVsExpensesChart data={data.revenue_vs_expenses} currency={data.currency} />
                </div>

                <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                  <div className="mb-4 flex items-center justify-between">
                    <div>
                      <h2 className="text-sm font-semibold text-slate-900">Expenses by Department</h2>
                      <p className="text-xs text-slate-500">Share of total posted expenses</p>
                    </div>
                    <button
                      type="button"
                      onClick={() => navigate("/expenses")}
                      className="text-xs font-semibold text-blue-600 hover:underline"
                    >
                      Drill down
                    </button>
                  </div>
                  <DonutBreakdownChart items={data.expense_by_department} currency={data.currency} />
                </div>
              </div>

              {/* Charts Row 2: Revenue Trend + Budget vs Actual Summary */}
              <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
                <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                  <div className="mb-4 flex items-center justify-between">
                    <div>
                      <h2 className="text-sm font-semibold text-slate-900">Revenue Trend</h2>
                      <p className="text-xs text-slate-500">Monthly posted revenue trajectory ({data.currency})</p>
                    </div>
                    <button
                      type="button"
                      onClick={() => navigate("/revenue")}
                      className="text-xs font-semibold text-blue-600 hover:underline"
                    >
                      View revenue
                    </button>
                  </div>
                  <SingleMetricTrendChart
                    data={data.revenue_vs_expenses}
                    metric="revenue"
                    currency={data.currency}
                    label="Revenue"
                  />
                </div>

                <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm flex flex-col justify-between">
                  <div>
                    <div className="flex items-center justify-between">
                      <div>
                        <h2 className="text-sm font-semibold text-slate-900">Budget vs Actual Summary</h2>
                        <p className="text-xs text-slate-500">
                          {data.budget_summary.has_budget
                            ? data.budget_summary.budget_name
                            : "No active budget found for this currency/period"}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => navigate("/budget-vs-actual")}
                        className="text-xs font-semibold text-blue-600 hover:underline"
                      >
                        Full variance
                      </button>
                    </div>

                    {data.budget_summary.has_budget ? (
                      <div className="mt-5 overflow-x-auto">
                        <table className="w-full text-left text-xs">
                          <thead>
                            <tr className="border-b border-slate-200 text-slate-500">
                              <th className="pb-2 font-semibold">Metric</th>
                              <th className="pb-2 text-right font-semibold">Budget</th>
                              <th className="pb-2 text-right font-semibold">Actual</th>
                              <th className="pb-2 text-right font-semibold">Variance</th>
                              <th className="pb-2 text-right font-semibold">Var %</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-slate-100 tabular-nums">
                            <tr>
                              <td className="py-3 font-medium text-slate-800">Revenue</td>
                              <td className="py-3 text-right text-slate-600">
                                {formatCurrency(data.budget_summary.budgeted_revenue, data.currency)}
                              </td>
                              <td className="py-3 text-right font-semibold text-slate-900">
                                {formatCurrency(data.budget_summary.actual_revenue, data.currency)}
                              </td>
                              <td
                                className={`py-3 text-right font-semibold ${
                                  toNumber(data.budget_summary.revenue_variance) >= 0
                                    ? "text-emerald-700"
                                    : "text-rose-700"
                                }`}
                              >
                                {formatCurrency(data.budget_summary.revenue_variance, data.currency)}
                              </td>
                              <td className="py-3 text-right text-slate-600">
                                {formatPercent(data.budget_summary.revenue_variance_pct)}
                              </td>
                            </tr>
                            <tr>
                              <td className="py-3 font-medium text-slate-800">Expenses</td>
                              <td className="py-3 text-right text-slate-600">
                                {formatCurrency(data.budget_summary.budgeted_expenses, data.currency)}
                              </td>
                              <td className="py-3 text-right font-semibold text-slate-900">
                                {formatCurrency(data.budget_summary.actual_expenses, data.currency)}
                              </td>
                              <td
                                className={`py-3 text-right font-semibold ${
                                  toNumber(data.budget_summary.expense_variance) <= 0
                                    ? "text-emerald-700"
                                    : "text-rose-700"
                                }`}
                              >
                                {formatCurrency(data.budget_summary.expense_variance, data.currency)}
                              </td>
                              <td className="py-3 text-right text-slate-600">
                                {formatPercent(data.budget_summary.expense_variance_pct)}
                              </td>
                            </tr>
                            <tr className="bg-slate-50/70">
                              <td className="py-3 font-semibold text-slate-900">Net Profit</td>
                              <td className="py-3 text-right text-slate-600">
                                {formatCurrency(data.budget_summary.budgeted_profit, data.currency)}
                              </td>
                              <td className="py-3 text-right font-bold text-slate-900">
                                {formatCurrency(data.budget_summary.actual_profit, data.currency)}
                              </td>
                              <td
                                className={`py-3 text-right font-bold ${
                                  toNumber(data.budget_summary.profit_variance) >= 0
                                    ? "text-emerald-700"
                                    : "text-rose-700"
                                }`}
                              >
                                {formatCurrency(data.budget_summary.profit_variance, data.currency)}
                              </td>
                              <td className="py-3 text-right font-semibold text-slate-700">
                                {formatPercent(data.budget_summary.profit_variance_pct)}
                              </td>
                            </tr>
                          </tbody>
                        </table>
                      </div>
                    ) : (
                      <div className="mt-6 rounded-lg border border-dashed border-slate-200 bg-slate-50 p-6 text-center">
                        <p className="text-xs text-slate-600">
                          No active {data.currency} budget covers this date range.
                        </p>
                        <button
                          type="button"
                          onClick={() => navigate("/settings")}
                          className="mt-3 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                        >
                          Create Budget in Settings
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              </div>

              {/* Bottom Row: Recent Transactions + Data Source Freshness */}
              <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
                <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm lg:col-span-2">
                  <div className="mb-4 flex items-center justify-between">
                    <div>
                      <h2 className="text-sm font-semibold text-slate-900">Recent Transactions</h2>
                      <p className="text-xs text-slate-500">Latest posted entries in selected period</p>
                    </div>
                    <button
                      type="button"
                      onClick={() => navigate("/transactions")}
                      className="text-xs font-semibold text-blue-600 hover:underline"
                    >
                      View all transactions
                    </button>
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="border-b border-slate-200 text-slate-500">
                          <th className="pb-2.5 font-semibold">Date</th>
                          <th className="pb-2.5 font-semibold">Description</th>
                          <th className="pb-2.5 font-semibold">Category</th>
                          <th className="pb-2.5 font-semibold">Type</th>
                          <th className="pb-2.5 text-right font-semibold">Amount</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {data.recent_transactions.map((tx) => (
                          <tr
                            key={tx.id}
                            onClick={() => navigate(`/transactions?selected=${tx.id}`)}
                            className="cursor-pointer hover:bg-slate-50"
                          >
                            <td className="py-2.5 whitespace-nowrap text-slate-600">
                              {formatDate(tx.transaction_date)}
                            </td>
                            <td className="py-2.5 max-w-[240px] truncate font-medium text-slate-900">
                              {tx.description}
                            </td>
                            <td className="py-2.5 text-slate-600">{tx.category_name || "—"}</td>
                            <td className="py-2.5">
                              <Badge
                                variant={
                                  tx.type === "revenue"
                                    ? "success"
                                    : tx.type === "adjustment"
                                      ? "warning"
                                      : "neutral"
                                }
                              >
                                {tx.type}
                              </Badge>
                            </td>
                            <td className="py-2.5 text-right font-semibold tabular-nums text-slate-900 whitespace-nowrap">
                              {formatCurrency(tx.amount, tx.currency)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>

                {/* Data Source Freshness */}
                <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                  <div className="mb-4 flex items-center justify-between">
                    <div>
                      <h2 className="text-sm font-semibold text-slate-900">Data Source Freshness</h2>
                      <p className="mt-0.5 flex items-center gap-1 text-xs text-slate-500">
                        <Clock className="h-3.5 w-3.5" />
                        Last sync: {formatDateTime(data.last_sync_at)}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => navigate("/data-sources")}
                      className="text-xs font-semibold text-blue-600 hover:underline"
                    >
                      Manage
                    </button>
                  </div>

                  {data.data_sources.length === 0 ? (
                    <p className="py-6 text-center text-xs text-slate-400">No data sources connected yet.</p>
                  ) : (
                    <div className="space-y-3">
                      {data.data_sources.map((src) => (
                        <div
                          key={src.id}
                          className="rounded-lg border border-slate-100 bg-slate-50 p-3 text-xs"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <div className="flex items-center gap-2 min-w-0">
                              <Database className="h-3.5 w-3.5 shrink-0 text-slate-500" />
                              <span className="truncate font-semibold text-slate-800">{src.name}</span>
                            </div>
                            <Badge
                              variant={
                                src.status === "active"
                                  ? "success"
                                  : src.status === "error"
                                    ? "danger"
                                    : "neutral"
                              }
                            >
                              {src.status}
                            </Badge>
                          </div>
                          <div className="mt-1.5 flex items-center justify-between text-[11px] text-slate-500">
                            <span className="uppercase font-mono">{src.source_type}</span>
                            <span>{formatDateTime(src.last_synced_at)}</span>
                          </div>
                          <div className="mt-1 text-[11px] text-slate-500 tabular-nums">
                            {src.total_rows_imported.toLocaleString()} imported ·{" "}
                            {src.total_rows_rejected.toLocaleString()} rejected
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
};
