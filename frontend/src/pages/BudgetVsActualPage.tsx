import React, { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AlertCircle } from "lucide-react";
import { BudgetMonthlyChart } from "../components/charts/FinancialCharts";
import { PageHeader } from "../components/layout/PageHeader";
import { Badge } from "../components/ui/Badge";
import { KpiCard } from "../components/ui/KpiCard";
import { ErrorState, LoadingSkeleton } from "../components/ui/States";
import { useApp } from "../context/AppContext";
import { api, ApiError } from "../lib/api";
import { formatCurrency, formatPeriodLabel, formatPercent, toNumber } from "../lib/format";
import { tr } from "../lib/i18n";
import type { BudgetVsActualResponse } from "../types/api";

export const BudgetVsActualPage: React.FC = () => {
  const { activeCompany, dateRange, currency, dataVersion, language } = useApp();
  const navigate = useNavigate();

  const [data, setData] = useState<BudgetVsActualResponse | null>(null);
  const [chartMode, setChartMode] = useState<"revenue" | "expenses">("revenue");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    if (!activeCompany) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.getBudgetVsActual({
        start_date: dateRange.startDate,
        end_date: dateRange.endDate,
        currency,
      });
      setData(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load budget variance analysis.");
    } finally {
      setLoading(false);
    }
  }, [activeCompany, dateRange.startDate, dateRange.endDate, currency]);

  useEffect(() => {
    loadData();
  }, [loadData, dataVersion]);

  const statusBadge = (status: string) => {
    if (status === "favorable") return <Badge variant="success">{tr(language, "Favorable", "ملائم")}</Badge>;
    if (status === "unfavorable") return <Badge variant="danger">{tr(language, "Unfavorable", "غير ملائم")}</Badge>;
    if (status === "no_budget") return <Badge variant="warning">{tr(language, "No Budget", "بدون ميزانية")}</Badge>;
    return <Badge variant="neutral">{tr(language, "On Target", "مطابق للهدف")}</Badge>;
  };

  return (
    <div>
      <PageHeader
        title={tr(language, "Budget vs Actual", "الميزانية مقابل الفعلي")}
        subtitle={tr(
          language,
          "Deterministic variance tracking (Actual − Budget) across monthly periods, departments, and categories.",
          "تتبع الانحرافات الحتمي (الفعلي − الميزانية) عبر الأشهر والأقسام والفئات."
        )}
        actions={
          <button
            type="button"
            onClick={() => navigate("/settings")}
            className="rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            {tr(language, "Manage Budgets", "إدارة الميزانيات")}
          </button>
        }
      />

      {loading ? (
        <LoadingSkeleton rows={6} />
      ) : error ? (
        <ErrorState message={error} onRetry={loadData} />
      ) : !data ? null : (
        <div className="space-y-6">
          {!data.has_budget && (
            <div className="flex items-start gap-3 rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-900">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
              <div className="flex-1">
                <p className="font-semibold">Missing Budget Configuration</p>
                <p className="mt-1">{data.missing_budget_message}</p>
              </div>
              <button
                type="button"
                onClick={() => navigate("/settings")}
                className="shrink-0 rounded-lg bg-amber-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-800"
              >
                Configure Budget
              </button>
            </div>
          )}

          {/* Top Variance Cards */}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            <KpiCard
              title={tr(language, "Revenue Variance", "انحراف الإيرادات")}
              value={formatCurrency(data.revenue_variance, data.currency)}
              subtitle={`${tr(language, "Budget", "الميزانية")} ${formatCurrency(data.budgeted_revenue, data.currency)} · ${tr(language, "Actual", "الفعلي")} ${formatCurrency(data.actual_revenue, data.currency)}`}
              currency={data.currency}
              tone={toNumber(data.revenue_variance) >= 0 ? "positive" : "negative"}
              badge={<Badge variant="neutral">{formatPercent(data.revenue_variance_pct)}</Badge>}
            />
            <KpiCard
              title={tr(language, "Expense Variance", "انحراف المصروفات")}
              value={formatCurrency(data.expense_variance, data.currency)}
              subtitle={`${tr(language, "Budget", "الميزانية")} ${formatCurrency(data.budgeted_expenses, data.currency)} · ${tr(language, "Actual", "الفعلي")} ${formatCurrency(data.actual_expenses, data.currency)}`}
              currency={data.currency}
              tone={toNumber(data.expense_variance) <= 0 ? "positive" : "negative"}
              badge={<Badge variant="neutral">{formatPercent(data.expense_variance_pct)}</Badge>}
            />
            <KpiCard
              title={tr(language, "Net Profit Variance", "انحراف صافي الربح")}
              value={formatCurrency(data.profit_variance, data.currency)}
              subtitle={`${tr(language, "Budget", "الميزانية")} ${formatCurrency(data.budgeted_profit, data.currency)} · ${tr(language, "Actual", "الفعلي")} ${formatCurrency(data.actual_profit, data.currency)}`}
              currency={data.currency}
              tone={toNumber(data.profit_variance) >= 0 ? "positive" : "negative"}
              badge={<Badge variant="neutral">{formatPercent(data.profit_variance_pct)}</Badge>}
            />
          </div>

          {/* Monthly Chart + Table */}
          {data.monthly_comparison.length > 0 && (
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-sm font-semibold text-slate-900">
                    {tr(language, "Monthly Comparison", "المقارنة الشهرية")} {data.budget_name ? `— ${data.budget_name}` : ""}
                  </h2>
                  <p className="text-xs text-slate-500">{tr(language, "Planned budget vs posted actuals by month", "الميزانية المخططة مقابل الفعلي المرحّل شهرياً")}</p>
                </div>
                <div className="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-0.5">
                  <button
                    type="button"
                    onClick={() => setChartMode("revenue")}
                    className={`rounded-md px-3 py-1 text-xs font-semibold ${
                      chartMode === "revenue" ? "bg-white text-slate-900 shadow-sm" : "text-slate-500"
                    }`}
                  >
                    Revenue
                  </button>
                  <button
                    type="button"
                    onClick={() => setChartMode("expenses")}
                    className={`rounded-md px-3 py-1 text-xs font-semibold ${
                      chartMode === "expenses" ? "bg-white text-slate-900 shadow-sm" : "text-slate-500"
                    }`}
                  >
                    Expenses
                  </button>
                </div>
              </div>

              <BudgetMonthlyChart data={data.monthly_comparison} currency={data.currency} mode={chartMode} />

              <div className="mt-6 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 text-slate-500">
                      <th className="pb-2 font-semibold">Month</th>
                      <th className="pb-2 text-right font-semibold">Bud. Rev</th>
                      <th className="pb-2 text-right font-semibold">Act. Rev</th>
                      <th className="pb-2 text-right font-semibold">Rev Var</th>
                      <th className="pb-2 text-right font-semibold">Bud. Exp</th>
                      <th className="pb-2 text-right font-semibold">Act. Exp</th>
                      <th className="pb-2 text-right font-semibold">Exp Var</th>
                      <th className="pb-2 text-right font-semibold">Profit Var</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 tabular-nums">
                    {data.monthly_comparison.map((row) => (
                      <tr key={row.period} className="hover:bg-slate-50">
                        <td className="py-2 font-medium text-slate-800">
                          {formatPeriodLabel(row.period)}
                          {!row.has_budget_for_period && (
                            <span className="ml-1.5 text-[10px] text-amber-700">(No budget)</span>
                          )}
                        </td>
                        <td className="py-2 text-right text-slate-600">{formatCurrency(row.budgeted_revenue, data.currency)}</td>
                        <td className="py-2 text-right text-slate-900">{formatCurrency(row.actual_revenue, data.currency)}</td>
                        <td className={`py-2 text-right font-medium ${toNumber(row.revenue_variance) >= 0 ? "text-emerald-700" : "text-rose-700"}`}>
                          {formatCurrency(row.revenue_variance, data.currency)}
                        </td>
                        <td className="py-2 text-right text-slate-600">{formatCurrency(row.budgeted_expenses, data.currency)}</td>
                        <td className="py-2 text-right text-slate-900">{formatCurrency(row.actual_expenses, data.currency)}</td>
                        <td className={`py-2 text-right font-medium ${toNumber(row.expense_variance) <= 0 ? "text-emerald-700" : "text-rose-700"}`}>
                          {formatCurrency(row.expense_variance, data.currency)}
                        </td>
                        <td className={`py-2 text-right font-semibold ${toNumber(row.profit_variance) >= 0 ? "text-emerald-700" : "text-rose-700"}`}>
                          {formatCurrency(row.profit_variance, data.currency)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* Department & Category Breakdown */}
          {data.has_budget && (
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <h2 className="mb-3 text-sm font-semibold text-slate-900">Variance by Department</h2>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-slate-200 text-slate-500">
                        <th className="pb-2 font-semibold">Department</th>
                        <th className="pb-2 font-semibold">Type</th>
                        <th className="pb-2 text-right font-semibold">Budget</th>
                        <th className="pb-2 text-right font-semibold">Actual</th>
                        <th className="pb-2 text-right font-semibold">Variance</th>
                        <th className="pb-2 text-right font-semibold">Status</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 tabular-nums">
                      {data.by_department.map((row, idx) => (
                        <tr key={`${row.name}-${row.line_type}-${idx}`} className="hover:bg-slate-50">
                          <td className="py-2.5 font-medium text-slate-800">{row.name}</td>
                          <td className="py-2.5 capitalize text-slate-500">{row.line_type}</td>
                          <td className="py-2.5 text-right text-slate-600">{formatCurrency(row.budgeted, data.currency)}</td>
                          <td className="py-2.5 text-right text-slate-900">{formatCurrency(row.actual, data.currency)}</td>
                          <td className="py-2.5 text-right font-semibold text-slate-800">
                            {formatCurrency(row.variance, data.currency)}
                            <span className="ml-1 text-[10px] text-slate-400">({formatPercent(row.variance_pct)})</span>
                          </td>
                          <td className="py-2.5 text-right">{statusBadge(row.status)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <h2 className="mb-3 text-sm font-semibold text-slate-900">Variance by Category</h2>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-slate-200 text-slate-500">
                        <th className="pb-2 font-semibold">Category</th>
                        <th className="pb-2 font-semibold">Type</th>
                        <th className="pb-2 text-right font-semibold">Budget</th>
                        <th className="pb-2 text-right font-semibold">Actual</th>
                        <th className="pb-2 text-right font-semibold">Variance</th>
                        <th className="pb-2 text-right font-semibold">Status</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 tabular-nums">
                      {data.by_category.map((row, idx) => (
                        <tr key={`${row.name}-${row.line_type}-${idx}`} className="hover:bg-slate-50">
                          <td className="py-2.5 font-medium text-slate-800">{row.name}</td>
                          <td className="py-2.5 capitalize text-slate-500">{row.line_type}</td>
                          <td className="py-2.5 text-right text-slate-600">{formatCurrency(row.budgeted, data.currency)}</td>
                          <td className="py-2.5 text-right text-slate-900">{formatCurrency(row.actual, data.currency)}</td>
                          <td className="py-2.5 text-right font-semibold text-slate-800">
                            {formatCurrency(row.variance, data.currency)}
                            <span className="ml-1 text-[10px] text-slate-400">({formatPercent(row.variance_pct)})</span>
                          </td>
                          <td className="py-2.5 text-right">{statusBadge(row.status)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
