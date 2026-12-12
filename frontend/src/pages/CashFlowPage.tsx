import React, { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Info } from "lucide-react";
import { CashFlowTrendChart } from "../components/charts/FinancialCharts";
import { PageHeader } from "../components/layout/PageHeader";
import { Badge } from "../components/ui/Badge";
import { KpiCard } from "../components/ui/KpiCard";
import { EmptyState, ErrorState, LoadingSkeleton } from "../components/ui/States";
import { useApp } from "../context/AppContext";
import { api, ApiError } from "../lib/api";
import { formatCurrency, formatDate, toNumber } from "../lib/format";
import { tr } from "../lib/i18n";
import type { CashFlowAnalyticsResponse } from "../types/api";

export const CashFlowPage: React.FC = () => {
  const { activeCompany, dateRange, currency, dataVersion, language } = useApp();
  const navigate = useNavigate();

  const [direction, setDirection] = useState("");
  const [data, setData] = useState<CashFlowAnalyticsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    if (!activeCompany) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.getCashFlowAnalytics({
        start_date: dateRange.startDate,
        end_date: dateRange.endDate,
        currency,
        direction: direction || undefined,
      });
      setData(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load cash flow analytics.");
    } finally {
      setLoading(false);
    }
  }, [activeCompany, dateRange.startDate, dateRange.endDate, currency, direction]);

  useEffect(() => {
    loadData();
  }, [loadData, dataVersion]);

  return (
    <div>
      <PageHeader
        title={tr(language, "Cash Flow", "التدفق النقدي")}
        subtitle={tr(
          language,
          "Actual bank and cash movements separated strictly from accrual revenue and expenses.",
          "حركات البنوك والنقدية الفعلية مفصولة تماماً عن الإيرادات والمصروفات المستحقة."
        )}
      />

      {loading ? (
        <LoadingSkeleton rows={5} />
      ) : error ? (
        <ErrorState message={error} onRetry={loadData} />
      ) : !data ? null : (
        <div className="space-y-6">
          {/* Explicit Methodology Notice */}
          <div className="flex items-start gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3.5 text-xs text-slate-600 shadow-sm">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-blue-600" />
            <div className="space-y-1">
              <p className="font-semibold text-slate-800">{tr(language, "Actual Cash Basis vs Recognized Accrual Basis", "الأساس النقدي الفعلي مقابل أساس الاستحقاق")}</p>
              <p>{data.methodology_note}</p>
              <div className="flex flex-wrap gap-4 pt-1 text-[11px] text-slate-500 tabular-nums">
                <span>
                  {tr(language, "Recognized Revenue (period):", "الإيرادات المعترف بها (للفترة):")}{" "}
                  <strong className="text-slate-800">
                    {formatCurrency(data.recognized_revenue_in_period, data.currency)}
                  </strong>
                </span>
                <span>
                  {tr(language, "Actual Cash Inflows (period):", "التدفقات النقدية الداخلة (للفترة):")}{" "}
                  <strong className="text-emerald-700">{formatCurrency(data.cash_inflows, data.currency)}</strong>
                </span>
                <span>
                  {tr(language, "Recognized Expenses (period):", "المصروفات المعترف بها (للفترة):")}{" "}
                  <strong className="text-slate-800">
                    {formatCurrency(data.recognized_expenses_in_period, data.currency)}
                  </strong>
                </span>
                <span>
                  {tr(language, "Actual Cash Outflows (period):", "التدفقات النقدية الخارجة (للفترة):")}{" "}
                  <strong className="text-rose-700">{formatCurrency(data.cash_outflows, data.currency)}</strong>
                </span>
              </div>
            </div>
          </div>

          {!data.has_data ? (
            <EmptyState
              title={`No recorded cash movements in ${currency}`}
              description="Import bank statements or cash flow entries via Data Sources (select target entity: Cash Flow Entries)."
              action={
                <button
                  type="button"
                  onClick={() => navigate("/data-sources")}
                  className="rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700"
                >
                  Import Cash Flow Entries
                </button>
              }
            />
          ) : (
            <>
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
                <KpiCard
                  title={tr(language, "Opening Balance", "الرصيد الافتتاحي")}
                  value={formatCurrency(data.opening_balance, data.currency)}
                  subtitle={tr(language, `As of ${data.start_date}`, `بتاريخ ${data.start_date}`)}
                  currency={data.currency}
                />
                <KpiCard
                  title={tr(language, "Cash Inflows", "التدفقات الداخلة")}
                  value={formatCurrency(data.cash_inflows, data.currency)}
                  subtitle={tr(language, "Actual receipts", "المقبوضات الفعلية")}
                  currency={data.currency}
                  tone="positive"
                />
                <KpiCard
                  title={tr(language, "Cash Outflows", "التدفقات الخارجة")}
                  value={formatCurrency(data.cash_outflows, data.currency)}
                  subtitle={tr(language, "Actual disbursements", "المدفوعات الفعلية")}
                  currency={data.currency}
                  tone="negative"
                />
                <KpiCard
                  title={tr(language, "Net Cash Flow", "صافي التدفق النقدي")}
                  value={formatCurrency(data.net_cash_flow, data.currency)}
                  subtitle={tr(language, "Inflows minus outflows", "الداخلة مطروحاً منها الخارجة")}
                  currency={data.currency}
                  tone={toNumber(data.net_cash_flow) >= 0 ? "positive" : "negative"}
                />
                <KpiCard
                  title="Closing Balance"
                  value={formatCurrency(data.closing_balance, data.currency)}
                  subtitle="Opening + Net Cash Flow"
                  currency={data.currency}
                  tone="accent"
                />
              </div>

              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <h2 className="mb-3 text-sm font-semibold text-slate-900">Cash Flow Trend & Running Balance</h2>
                <CashFlowTrendChart data={data.trend} currency={data.currency} />
              </div>

              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="text-sm font-semibold text-slate-900">Detailed Cash Flow Entries</h2>
                    <p className="text-xs text-slate-500">{data.total_entries} recorded cash movements</p>
                  </div>
                  <select
                    aria-label="Filter cash direction"
                    value={direction}
                    onChange={(e) => setDirection(e.target.value)}
                    className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700"
                  >
                    <option value="">All Directions</option>
                    <option value="inflow">Inflows Only</option>
                    <option value="outflow">Outflows Only</option>
                  </select>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-slate-200 text-slate-500">
                        <th className="pb-2.5 font-semibold">Date</th>
                        <th className="pb-2.5 font-semibold">Direction</th>
                        <th className="pb-2.5 font-semibold">Category</th>
                        <th className="pb-2.5 font-semibold">Description</th>
                        <th className="pb-2.5 font-semibold">Counterparty</th>
                        <th className="pb-2.5 font-semibold">Method / Ref</th>
                        <th className="pb-2.5 font-semibold">Source</th>
                        <th className="pb-2.5 text-right font-semibold">Amount</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {data.entries.map((entry) => (
                        <tr key={entry.id} className="hover:bg-slate-50">
                          <td className="py-2.5 whitespace-nowrap text-slate-600">{formatDate(entry.entry_date)}</td>
                          <td className="py-2.5">
                            <Badge variant={entry.direction === "inflow" ? "success" : "danger"}>
                              {entry.direction}
                            </Badge>
                          </td>
                          <td className="py-2.5 capitalize text-slate-700">{entry.category}</td>
                          <td className="py-2.5 font-medium text-slate-900 max-w-[240px] truncate">
                            {entry.description}
                          </td>
                          <td className="py-2.5 text-slate-600">{entry.counterparty_name || "—"}</td>
                          <td className="py-2.5 text-slate-500">
                            {entry.payment_method || "—"}
                            {entry.reference_number ? ` · ${entry.reference_number}` : ""}
                          </td>
                          <td className="py-2.5 text-slate-500">{entry.source_name || "Manual"}</td>
                          <td
                            className={`py-2.5 text-right font-semibold tabular-nums whitespace-nowrap ${
                              entry.direction === "inflow" ? "text-emerald-700" : "text-rose-700"
                            }`}
                          >
                            {entry.direction === "inflow" ? "+" : "-"}
                            {formatCurrency(entry.amount, entry.currency)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
};
