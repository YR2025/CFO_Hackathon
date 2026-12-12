import React, { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { HorizontalBreakdownChart, SingleMetricTrendChart } from "../components/charts/FinancialCharts";
import { PageHeader } from "../components/layout/PageHeader";
import { Badge } from "../components/ui/Badge";
import { KpiCard } from "../components/ui/KpiCard";
import { EmptyState, ErrorState, LoadingSkeleton } from "../components/ui/States";
import { useApp } from "../context/AppContext";
import { api, ApiError } from "../lib/api";
import { formatCurrency, formatDate } from "../lib/format";
import { tr } from "../lib/i18n";
import type { Category, Department, LookupEntity, RevenueAnalyticsResponse, TransactionListItem } from "../types/api";

export const RevenuePage: React.FC = () => {
  const { activeCompany, dateRange, currency, dataVersion, language } = useApp();
  const navigate = useNavigate();

  const [customerId, setCustomerId] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [departmentId, setDepartmentId] = useState("");

  const [customers, setCustomers] = useState<LookupEntity[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [departments, setDepartments] = useState<Department[]>([]);

  const [data, setData] = useState<RevenueAnalyticsResponse | null>(null);
  const [txs, setTxs] = useState<TransactionListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!activeCompany) return;
    Promise.all([api.listCustomers(), api.listCategories("revenue"), api.listDepartments()])
      .then(([c, cat, dep]) => {
        setCustomers(c);
        setCategories(cat);
        setDepartments(dep);
      })
      .catch(() => {});
  }, [activeCompany, dataVersion]);

  const loadData = useCallback(async () => {
    if (!activeCompany) return;
    setLoading(true);
    setError(null);
    try {
      const [revRes, txRes] = await Promise.all([
        api.getRevenueAnalytics({
          start_date: dateRange.startDate,
          end_date: dateRange.endDate,
          currency,
          customer_id: customerId || undefined,
          category_id: categoryId || undefined,
          department_id: departmentId || undefined,
        }),
        api.listTransactions({
          start_date: dateRange.startDate,
          end_date: dateRange.endDate,
          type: "revenue",
          status: "posted",
          currency,
          customer_id: customerId || undefined,
          category_id: categoryId || undefined,
          department_id: departmentId || undefined,
          page_size: 50,
        }),
      ]);
      setData(revRes);
      setTxs(txRes.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load revenue analytics.");
    } finally {
      setLoading(false);
    }
  }, [activeCompany, dateRange.startDate, dateRange.endDate, currency, customerId, categoryId, departmentId]);

  useEffect(() => {
    loadData();
  }, [loadData, dataVersion]);

  return (
    <div>
      <PageHeader
        title={tr(language, "Revenue Analytics", "تحليلات الإيرادات")}
        subtitle={tr(
          language,
          "Recognized revenue performance by customer, product/service, category, and department.",
          "أداء الإيرادات المعترف بها حسب العميل والمنتج/الخدمة والفئة والقسم."
        )}
      />

      {/* Filter Bar */}
      <div className="mb-6 flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <select
          aria-label="Filter by customer"
          value={customerId}
          onChange={(e) => setCustomerId(e.target.value)}
          className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700"
        >
          <option value="">{tr(language, "All Customers", "جميع العملاء")}</option>
          {customers.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>

        <select
          aria-label="Filter by category"
          value={categoryId}
          onChange={(e) => setCategoryId(e.target.value)}
          className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700"
        >
          <option value="">{tr(language, "All Revenue Categories", "جميع فئات الإيرادات")}</option>
          {categories.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>

        <select
          aria-label="Filter by department"
          value={departmentId}
          onChange={(e) => setDepartmentId(e.target.value)}
          className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700"
        >
          <option value="">{tr(language, "All Departments", "جميع الأقسام")}</option>
          {departments.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </select>

        {(customerId || categoryId || departmentId) && (
          <button
            type="button"
            onClick={() => {
              setCustomerId("");
              setCategoryId("");
              setDepartmentId("");
            }}
            className="text-xs font-semibold text-blue-600 hover:underline"
          >
            Clear filters
          </button>
        )}
      </div>

      {loading ? (
        <LoadingSkeleton rows={5} />
      ) : error ? (
        <ErrorState message={error} onRetry={loadData} />
      ) : !data || !data.has_data ? (
        <EmptyState
          title={`No posted revenue in ${currency}`}
          description="Adjust your filters or import revenue transactions in Data Sources."
        />
      ) : (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <KpiCard
              title="Total Revenue"
              value={formatCurrency(data.total_revenue, data.currency)}
              subtitle={`${data.transaction_count} posted transactions`}
              currency={data.currency}
              onClick={() => navigate(`/transactions?type=revenue&currency=${data.currency}`)}
            />
            <KpiCard
              title="Operating Revenue"
              value={formatCurrency(data.operating_revenue, data.currency)}
              subtitle={`Non-operating: ${formatCurrency(data.non_operating_revenue, data.currency)}`}
              currency={data.currency}
            />
            <KpiCard
              title="Avg Transaction Value"
              value={formatCurrency(data.average_invoice_value, data.currency)}
              subtitle="Mean posted revenue entry"
              currency={data.currency}
            />
            <KpiCard
              title="Uncollected Receivables"
              value={formatCurrency(data.outstanding_receivables, data.currency)}
              subtitle={`Settled portion: ${formatCurrency(data.collected_revenue_amount, data.currency)}`}
              currency={data.currency}
              tone="accent"
              onClick={() =>
                navigate(`/transactions?type=revenue&payment_status=unpaid,partially_paid&currency=${data.currency}`)
              }
            />
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="mb-3 text-sm font-semibold text-slate-900">Revenue Trend Over Time</h2>
            <SingleMetricTrendChart data={data.trend} metric="revenue" currency={data.currency} label="Revenue" />
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="mb-3 text-sm font-semibold text-slate-900">Revenue by Customer</h2>
              <HorizontalBreakdownChart
                items={data.by_customer}
                currency={data.currency}
                onSelect={(item) => item.id && setCustomerId(item.id)}
              />
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="mb-3 text-sm font-semibold text-slate-900">Revenue by Product / Service</h2>
              <HorizontalBreakdownChart items={data.by_product_service} currency={data.currency} />
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="mb-3 text-sm font-semibold text-slate-900">Revenue by Department</h2>
              <HorizontalBreakdownChart
                items={data.by_department}
                currency={data.currency}
                onSelect={(item) => item.id && setDepartmentId(item.id)}
              />
            </div>
          </div>

          {/* Revenue Transactions Table */}
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900">Revenue Transactions</h2>
              <button
                type="button"
                onClick={() => navigate(`/transactions?type=revenue&currency=${data.currency}`)}
                className="text-xs font-semibold text-blue-600 hover:underline"
              >
                Open full ledger
              </button>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-500">
                    <th className="pb-2.5 font-semibold">Date</th>
                    <th className="pb-2.5 font-semibold">Description</th>
                    <th className="pb-2.5 font-semibold">Customer</th>
                    <th className="pb-2.5 font-semibold">Product / Service</th>
                    <th className="pb-2.5 font-semibold">Department</th>
                    <th className="pb-2.5 font-semibold">Payment</th>
                    <th className="pb-2.5 text-right font-semibold">Amount</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {txs.map((tx) => (
                    <tr
                      key={tx.id}
                      onClick={() => navigate(`/transactions?selected=${tx.id}`)}
                      className="cursor-pointer hover:bg-slate-50"
                    >
                      <td className="py-2.5 whitespace-nowrap text-slate-600">{formatDate(tx.transaction_date)}</td>
                      <td className="py-2.5 font-medium text-slate-900 max-w-[240px] truncate">{tx.description}</td>
                      <td className="py-2.5 text-slate-600">{tx.customer_name || "—"}</td>
                      <td className="py-2.5 text-slate-600">{tx.product_or_service || "—"}</td>
                      <td className="py-2.5 text-slate-600">{tx.department_name || "—"}</td>
                      <td className="py-2.5">
                        <Badge
                          variant={
                            tx.payment_status === "paid"
                              ? "success"
                              : tx.payment_status === "partially_paid"
                                ? "warning"
                                : "neutral"
                          }
                        >
                          {tx.payment_status}
                        </Badge>
                      </td>
                      <td className="py-2.5 text-right font-semibold tabular-nums text-slate-900">
                        {formatCurrency(tx.amount, tx.currency)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
