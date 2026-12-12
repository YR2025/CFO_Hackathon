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
import type { Category, Department, ExpenseAnalyticsResponse, LookupEntity, TransactionListItem } from "../types/api";

export const ExpensesPage: React.FC = () => {
  const { activeCompany, dateRange, currency, dataVersion, language } = useApp();
  const navigate = useNavigate();

  const [vendorId, setVendorId] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [departmentId, setDepartmentId] = useState("");

  const [vendors, setVendors] = useState<LookupEntity[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [departments, setDepartments] = useState<Department[]>([]);

  const [data, setData] = useState<ExpenseAnalyticsResponse | null>(null);
  const [txs, setTxs] = useState<TransactionListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!activeCompany) return;
    Promise.all([api.listVendors(), api.listCategories("expense"), api.listDepartments()])
      .then(([v, cat, dep]) => {
        setVendors(v);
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
      const [expRes, txRes] = await Promise.all([
        api.getExpenseAnalytics({
          start_date: dateRange.startDate,
          end_date: dateRange.endDate,
          currency,
          vendor_id: vendorId || undefined,
          category_id: categoryId || undefined,
          department_id: departmentId || undefined,
        }),
        api.listTransactions({
          start_date: dateRange.startDate,
          end_date: dateRange.endDate,
          type: "expense",
          status: "posted",
          currency,
          vendor_id: vendorId || undefined,
          category_id: categoryId || undefined,
          department_id: departmentId || undefined,
          page_size: 50,
        }),
      ]);
      setData(expRes);
      setTxs(txRes.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load expense analytics.");
    } finally {
      setLoading(false);
    }
  }, [activeCompany, dateRange.startDate, dateRange.endDate, currency, vendorId, categoryId, departmentId]);

  useEffect(() => {
    loadData();
  }, [loadData, dataVersion]);

  return (
    <div>
      <PageHeader
        title={tr(language, "Expense Analytics", "تحليلات المصروفات")}
        subtitle={tr(
          language,
          "Operating vs non-operating expense structure across departments, categories, and vendors.",
          "هيكل المصروفات التشغيلية وغير التشغيلية عبر الأقسام والفئات والموردين."
        )}
      />

      <div className="mb-6 flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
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

        <select
          aria-label="Filter by category"
          value={categoryId}
          onChange={(e) => setCategoryId(e.target.value)}
          className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700"
        >
          <option value="">{tr(language, "All Expense Categories", "جميع فئات المصروفات")}</option>
          {categories.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name} ({c.classification})
            </option>
          ))}
        </select>

        <select
          aria-label="Filter by vendor"
          value={vendorId}
          onChange={(e) => setVendorId(e.target.value)}
          className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700"
        >
          <option value="">{tr(language, "All Vendors", "جميع الموردين")}</option>
          {vendors.map((v) => (
            <option key={v.id} value={v.id}>
              {v.name}
            </option>
          ))}
        </select>

        {(vendorId || categoryId || departmentId) && (
          <button
            type="button"
            onClick={() => {
              setVendorId("");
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
          title={`No posted expenses in ${currency}`}
          description="Adjust your filters or import expense bills via Data Sources."
        />
      ) : (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <KpiCard
              title="Total Expenses"
              value={formatCurrency(data.total_expenses, data.currency)}
              subtitle={`${data.transaction_count} posted bills`}
              currency={data.currency}
              onClick={() => navigate(`/transactions?type=expense&currency=${data.currency}`)}
            />
            <KpiCard
              title="Operating Expenses"
              value={formatCurrency(data.operating_expenses, data.currency)}
              subtitle="Included in Operating Profit"
              currency={data.currency}
              onClick={() =>
                navigate(`/transactions?type=expense&operating_classification=operating&currency=${data.currency}`)
              }
            />
            <KpiCard
              title="Non-Operating Expenses"
              value={formatCurrency(data.non_operating_expenses, data.currency)}
              subtitle="Interest, taxes & non-operating"
              currency={data.currency}
              onClick={() =>
                navigate(`/transactions?type=expense&operating_classification=non_operating&currency=${data.currency}`)
              }
            />
            <KpiCard
              title="Outstanding Payables"
              value={formatCurrency(data.outstanding_payables, data.currency)}
              subtitle={`Paid portion: ${formatCurrency(data.paid_expense_amount, data.currency)}`}
              currency={data.currency}
              tone="negative"
              onClick={() =>
                navigate(`/transactions?type=expense&payment_status=unpaid,partially_paid&currency=${data.currency}`)
              }
            />
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="mb-3 text-sm font-semibold text-slate-900">Expense Trend Over Time</h2>
            <SingleMetricTrendChart
              data={data.trend}
              metric="expenses"
              currency={data.currency}
              color="#334155"
              label="Expenses"
            />
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="mb-3 text-sm font-semibold text-slate-900">Expenses by Department</h2>
              <HorizontalBreakdownChart
                items={data.by_department}
                currency={data.currency}
                onSelect={(item) => item.id && setDepartmentId(item.id)}
              />
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="mb-3 text-sm font-semibold text-slate-900">Expenses by Category</h2>
              <HorizontalBreakdownChart
                items={data.by_category}
                currency={data.currency}
                onSelect={(item) => item.id && setCategoryId(item.id)}
              />
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="mb-3 text-sm font-semibold text-slate-900">Expenses by Vendor</h2>
              <HorizontalBreakdownChart
                items={data.by_vendor}
                currency={data.currency}
                onSelect={(item) => item.id && setVendorId(item.id)}
              />
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900">Expense Transactions</h2>
              <button
                type="button"
                onClick={() => navigate(`/transactions?type=expense&currency=${data.currency}`)}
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
                    <th className="pb-2.5 font-semibold">Vendor</th>
                    <th className="pb-2.5 font-semibold">Category</th>
                    <th className="pb-2.5 font-semibold">Classification</th>
                    <th className="pb-2.5 font-semibold">Department</th>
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
                      <td className="py-2.5 text-slate-600">{tx.vendor_name || "—"}</td>
                      <td className="py-2.5 text-slate-600">{tx.category_name || "—"}</td>
                      <td className="py-2.5">
                        <Badge variant={tx.operating_classification === "operating" ? "info" : "warning"}>
                          {tx.operating_classification}
                        </Badge>
                      </td>
                      <td className="py-2.5 text-slate-600">{tx.department_name || "—"}</td>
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
