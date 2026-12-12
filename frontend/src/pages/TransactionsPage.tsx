import React, { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ChevronLeft, ChevronRight, Database, FileText, Search } from "lucide-react";
import { PageHeader } from "../components/layout/PageHeader";
import { Badge } from "../components/ui/Badge";
import { Drawer } from "../components/ui/Overlays";
import { EmptyState, ErrorState, LoadingSkeleton } from "../components/ui/States";
import { useApp } from "../context/AppContext";
import { api, ApiError } from "../lib/api";
import { formatCurrency, formatDate, formatDateTime } from "../lib/format";
import { tr } from "../lib/i18n";
import type {
  Category,
  DataSource,
  Department,
  TransactionDetailResponse,
  TransactionListResponse,
} from "../types/api";

export const TransactionsPage: React.FC = () => {
  const { activeCompany, dateRange, currency, dataVersion, language } = useApp();
  const [searchParams, setSearchParams] = useSearchParams();

  const [search, setSearch] = useState(searchParams.get("search") || "");
  const [txType, setTxType] = useState(searchParams.get("type") || "");
  const [statusFilter, setStatusFilter] = useState(searchParams.get("status") || "");
  const [paymentStatus, setPaymentStatus] = useState(searchParams.get("payment_status") || "");
  const [opClass, setOpClass] = useState(searchParams.get("operating_classification") || "");
  const [departmentId, setDepartmentId] = useState(searchParams.get("department_id") || "");
  const [categoryId, setCategoryId] = useState(searchParams.get("category_id") || "");
  const [sourceId, setSourceId] = useState(searchParams.get("source_id") || "");
  const [filterCurrency, setFilterCurrency] = useState(searchParams.get("currency") || "");
  const [page, setPage] = useState(1);

  const [departments, setDepartments] = useState<Department[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [sources, setSources] = useState<DataSource[]>([]);

  const [data, setData] = useState<TransactionListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Detail Drawer
  const [selectedId, setSelectedId] = useState<string | null>(searchParams.get("selected"));
  const [detail, setDetail] = useState<TransactionDetailResponse | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  // Sync URL query params when navigated from KPI drill-downs or TopBar search
  useEffect(() => {
    setSearch(searchParams.get("search") || "");
    setTxType(searchParams.get("type") || "");
    setStatusFilter(searchParams.get("status") || "");
    setPaymentStatus(searchParams.get("payment_status") || "");
    setOpClass(searchParams.get("operating_classification") || "");
    setDepartmentId(searchParams.get("department_id") || "");
    setCategoryId(searchParams.get("category_id") || "");
    setSourceId(searchParams.get("source_id") || "");
    setFilterCurrency(searchParams.get("currency") || "");
    const sel = searchParams.get("selected");
    if (sel) setSelectedId(sel);
    setPage(1);
  }, [searchParams]);

  useEffect(() => {
    if (!activeCompany) return;
    Promise.all([api.listDepartments(), api.listCategories(), api.listDataSources()])
      .then(([d, c, s]) => {
        setDepartments(d);
        setCategories(c);
        setSources(s);
      })
      .catch(() => {});
  }, [activeCompany, dataVersion]);

  const loadList = useCallback(async () => {
    if (!activeCompany) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.listTransactions({
        start_date: dateRange.startDate,
        end_date: dateRange.endDate,
        search: search || undefined,
        type: txType || undefined,
        status: statusFilter || undefined,
        payment_status: paymentStatus || undefined,
        operating_classification: opClass || undefined,
        department_id: departmentId || undefined,
        category_id: categoryId || undefined,
        source_id: sourceId || undefined,
        currency: filterCurrency || currency,
        page,
        page_size: 25,
      });
      setData(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load transactions.");
    } finally {
      setLoading(false);
    }
  }, [
    activeCompany,
    dateRange.startDate,
    dateRange.endDate,
    search,
    txType,
    statusFilter,
    paymentStatus,
    opClass,
    departmentId,
    categoryId,
    sourceId,
    filterCurrency,
    currency,
    page,
  ]);

  useEffect(() => {
    loadList();
  }, [loadList, dataVersion]);

  useEffect(() => {
    if (!selectedId || !activeCompany) {
      setDetail(null);
      return;
    }
    setDetailLoading(true);
    api
      .getTransactionDetail(selectedId)
      .then(setDetail)
      .catch(() => setDetail(null))
      .finally(() => setDetailLoading(false));
  }, [selectedId, activeCompany]);

  const resetFilters = () => {
    setSearch("");
    setTxType("");
    setStatusFilter("");
    setPaymentStatus("");
    setOpClass("");
    setDepartmentId("");
    setCategoryId("");
    setSourceId("");
    setFilterCurrency("");
    setPage(1);
    setSearchParams({});
  };

  return (
    <div>
      <PageHeader
        title={tr(language, "Transactions Ledger", "دفتر المعاملات المالية")}
        subtitle={tr(
          language,
          "Auditable transaction records with row-level lineage back to source files, SQL tables, and import jobs.",
          "سجلات معاملات قابلة للتدقيق مع تتبع مصدر كل صف حتى الملفات أو جداول SQL وعمليات الاستيراد."
        )}
      />

      {/* Search & Multi-Filter Bar */}
      <div className="mb-5 space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
          <div className="relative md:col-span-2">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="search"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
              placeholder={tr(
                language,
                "Search description, invoice/ref #, source row ID, customer or vendor...",
                "ابحث في الوصف، رقم الفاتورة/المرجع، العميل أو المورد..."
              )}
              className="w-full rounded-lg border border-slate-200 bg-slate-50 py-2 pl-9 pr-3 text-xs text-slate-800 focus:border-blue-500 focus:bg-white focus:outline-none"
            />
          </div>

          <select
            aria-label="Filter by type"
            value={txType}
            onChange={(e) => {
              setTxType(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-medium text-slate-700"
          >
            <option value="">{tr(language, "All Types", "جميع الأنواع")}</option>
            <option value="revenue">{tr(language, "Revenue", "إيراد")}</option>
            <option value="expense">{tr(language, "Expense", "مصروف")}</option>
            <option value="adjustment">{tr(language, "Adjustment", "تسوية")}</option>
          </select>

          <select
            aria-label="Filter by payment status"
            value={paymentStatus}
            onChange={(e) => {
              setPaymentStatus(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-medium text-slate-700"
          >
            <option value="">All Payment Statuses</option>
            <option value="paid">Paid</option>
            <option value="unpaid">Unpaid</option>
            <option value="partially_paid">Partially Paid</option>
            <option value="unpaid,partially_paid">Open (Unpaid + Partial)</option>
          </select>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <select
            aria-label="Filter by department"
            value={departmentId}
            onChange={(e) => {
              setDepartmentId(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs text-slate-700"
          >
            <option value="">All Departments</option>
            {departments.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by category"
            value={categoryId}
            onChange={(e) => {
              setCategoryId(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs text-slate-700"
          >
            <option value="">All Categories</option>
            {categories.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by classification"
            value={opClass}
            onChange={(e) => {
              setOpClass(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs text-slate-700"
          >
            <option value="">All Classifications</option>
            <option value="operating">Operating</option>
            <option value="non_operating">Non-Operating</option>
          </select>

          <select
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs text-slate-700"
          >
            <option value="">All Posting Statuses</option>
            <option value="posted">Posted</option>
            <option value="draft">Draft</option>
            <option value="pending">Pending</option>
            <option value="void">Void</option>
          </select>

          <select
            aria-label="Filter by data source"
            value={sourceId}
            onChange={(e) => {
              setSourceId(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs text-slate-700"
          >
            <option value="">All Data Sources</option>
            {sources.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>

          <button
            type="button"
            onClick={resetFilters}
            className="ml-auto text-xs font-semibold text-blue-600 hover:underline"
          >
            Reset all filters
          </button>
        </div>
      </div>

      {loading ? (
        <LoadingSkeleton rows={8} />
      ) : error ? (
        <ErrorState message={error} onRetry={loadList} />
      ) : !data || data.items.length === 0 ? (
        <EmptyState
          title="No matching transactions"
          description="Try broadening your date range, currency, or filter criteria, or import new financial records."
        />
      ) : (
        <div className="rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-slate-50/70 px-5 py-3 text-xs text-slate-600">
            <span>
              Showing <strong className="text-slate-900">{data.items.length}</strong> of{" "}
              <strong className="text-slate-900">{data.total.toLocaleString()}</strong> transactions
            </span>
            {data.total_amount_in_filter !== null && data.currencies_in_filter.length === 1 && (
              <span className="tabular-nums">
                Filtered Sum:{" "}
                <strong className="text-slate-900">
                  {formatCurrency(data.total_amount_in_filter, data.currencies_in_filter[0])}
                </strong>
              </span>
            )}
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50/50 text-slate-500">
                  <th className="px-4 py-3 font-semibold">ID / Ref</th>
                  <th className="px-4 py-3 font-semibold">Date</th>
                  <th className="px-4 py-3 font-semibold">Type</th>
                  <th className="px-4 py-3 font-semibold">Description</th>
                  <th className="px-4 py-3 font-semibold">Category</th>
                  <th className="px-4 py-3 font-semibold">Department</th>
                  <th className="px-4 py-3 font-semibold">Customer / Vendor</th>
                  <th className="px-4 py-3 text-right font-semibold">Amount</th>
                  <th className="px-4 py-3 font-semibold">Currency</th>
                  <th className="px-4 py-3 font-semibold">Status</th>
                  <th className="px-4 py-3 font-semibold">Data Source</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.items.map((tx) => (
                  <tr
                    key={tx.id}
                    onClick={() => setSelectedId(tx.id)}
                    className="cursor-pointer transition-colors hover:bg-blue-50/40"
                  >
                    <td className="px-4 py-3 font-mono text-[11px] text-slate-500 whitespace-nowrap">
                      {tx.reference_number || tx.id.slice(0, 8)}
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap text-slate-600">
                      {formatDate(tx.transaction_date)}
                    </td>
                    <td className="px-4 py-3">
                      <Badge variant={tx.type === "revenue" ? "success" : tx.type === "expense" ? "neutral" : "info"}>
                        {tx.type}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 max-w-[220px] truncate font-medium text-slate-900">
                      {tx.description}
                    </td>
                    <td className="px-4 py-3 text-slate-600">{tx.category_name || "—"}</td>
                    <td className="px-4 py-3 text-slate-600">{tx.department_name || "—"}</td>
                    <td className="px-4 py-3 text-slate-600">{tx.counterparty_name || "—"}</td>
                    <td className="px-4 py-3 text-right font-semibold tabular-nums text-slate-900 whitespace-nowrap">
                      {formatCurrency(tx.amount, tx.currency)}
                    </td>
                    <td className="px-4 py-3 font-mono text-slate-600">{tx.currency}</td>
                    <td className="px-4 py-3">
                      <Badge variant={tx.status === "posted" ? "info" : tx.status === "void" ? "danger" : "warning"}>
                        {tx.status}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 text-slate-500 max-w-[150px] truncate">
                      {tx.source_name || "Manual"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Pagination */}
          <div className="flex items-center justify-between border-t border-slate-200 px-5 py-3 text-xs text-slate-600">
            <span>
              Page <strong>{data.page}</strong> of <strong>{data.total_pages}</strong>
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={data.page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-3 py-1.5 font-medium hover:bg-slate-50 disabled:opacity-40"
              >
                <ChevronLeft className="h-3.5 w-3.5" />
                Previous
              </button>
              <button
                type="button"
                disabled={data.page >= data.total_pages}
                onClick={() => setPage((p) => p + 1)}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-3 py-1.5 font-medium hover:bg-slate-50 disabled:opacity-40"
              >
                Next
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Traceability Detail Drawer */}
      <Drawer
        open={Boolean(selectedId)}
        onClose={() => {
          setSelectedId(null);
          if (searchParams.has("selected")) {
            const next = new URLSearchParams(searchParams);
            next.delete("selected");
            setSearchParams(next);
          }
        }}
        title="Transaction Audit & Source Lineage"
        subtitle={detail ? `ID: ${detail.id}` : "Loading transaction details..."}
      >
        {detailLoading ? (
          <LoadingSkeleton rows={4} />
        ) : !detail ? (
          <ErrorState message="Could not retrieve transaction details." />
        ) : (
          <div className="space-y-6 text-xs">
            {/* Financial Summary */}
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <div className="text-[11px] font-semibold uppercase text-slate-500">
                    {detail.type} · {detail.operating_classification}
                  </div>
                  <div className="mt-1 text-base font-bold text-slate-900">{detail.description}</div>
                </div>
                <div className="text-right">
                  <div className="text-xl font-bold tabular-nums text-slate-900">
                    {formatCurrency(detail.amount, detail.currency)}
                  </div>
                  <div className="mt-0.5 text-[11px] text-slate-500">
                    Outstanding: {formatCurrency(detail.outstanding_amount, detail.currency)} ({detail.payment_status})
                  </div>
                </div>
              </div>
            </div>

            {/* Normalized Ledger Fields */}
            <div>
              <h3 className="mb-2.5 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
                <FileText className="h-3.5 w-3.5" />
                Normalized Ledger Attributes
              </h3>
              <dl className="grid grid-cols-2 gap-3 rounded-xl border border-slate-200 p-4">
                <div>
                  <dt className="text-slate-400">Transaction Date</dt>
                  <dd className="mt-0.5 font-medium text-slate-800">{formatDate(detail.transaction_date)}</dd>
                </div>
                <div>
                  <dt className="text-slate-400">Posting Status</dt>
                  <dd className="mt-0.5 font-medium text-slate-800 capitalize">{detail.status}</dd>
                </div>
                <div>
                  <dt className="text-slate-400">Category</dt>
                  <dd className="mt-0.5 font-medium text-slate-800">{detail.category_name || "Unassigned"}</dd>
                </div>
                <div>
                  <dt className="text-slate-400">Department</dt>
                  <dd className="mt-0.5 font-medium text-slate-800">{detail.department_name || "Unassigned"}</dd>
                </div>
                <div>
                  <dt className="text-slate-400">Customer / Vendor</dt>
                  <dd className="mt-0.5 font-medium text-slate-800">{detail.counterparty_name || "—"}</dd>
                </div>
                <div>
                  <dt className="text-slate-400">Product / Service</dt>
                  <dd className="mt-0.5 font-medium text-slate-800">{detail.product_or_service || "—"}</dd>
                </div>
                <div>
                  <dt className="text-slate-400">Reference Number</dt>
                  <dd className="mt-0.5 font-mono text-slate-800">{detail.reference_number || "—"}</dd>
                </div>
                <div>
                  <dt className="text-slate-400">Account</dt>
                  <dd className="mt-0.5 font-medium text-slate-800">
                    {detail.account_code ? `${detail.account_code} — ${detail.account_name}` : "—"}
                  </dd>
                </div>
              </dl>
            </div>

            {/* Source Traceability */}
            <div>
              <h3 className="mb-2.5 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
                <Database className="h-3.5 w-3.5" />
                Source & Import Traceability
              </h3>
              <dl className="grid grid-cols-2 gap-3 rounded-xl border border-slate-200 bg-slate-50/50 p-4">
                <div>
                  <dt className="text-slate-400">Data Source</dt>
                  <dd className="mt-0.5 font-semibold text-slate-800">
                    {detail.source_name || "Manual"} {detail.source_type ? `(${detail.source_type.toUpperCase()})` : ""}
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-400">Original Row ID</dt>
                  <dd className="mt-0.5 font-mono text-slate-800">{detail.source_row_id || "—"}</dd>
                </div>
                <div>
                  <dt className="text-slate-400">Source File / SQL Table</dt>
                  <dd className="mt-0.5 font-mono text-slate-800 break-all">
                    {detail.import_job_filename || detail.import_job_sheet || "—"}
                    {detail.import_job_filename && detail.import_job_sheet ? ` [${detail.import_job_sheet}]` : ""}
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-400">Import Job ID</dt>
                  <dd className="mt-0.5 font-mono text-[11px] text-slate-700 break-all">
                    {detail.import_job_id || "—"}
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-400">Imported At</dt>
                  <dd className="mt-0.5 text-slate-700">{formatDateTime(detail.import_job_completed_at || detail.created_at)}</dd>
                </div>
                <div>
                  <dt className="text-slate-400">Deduplication Key</dt>
                  <dd className="mt-0.5 font-mono text-[11px] text-slate-600 break-all">
                    {detail.deduplication_key || "—"}
                  </dd>
                </div>
              </dl>
            </div>

            {/* Related Cash Movements */}
            <div>
              <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
                Linked Cash Movements ({detail.related_cash_entries.length})
              </h3>
              {detail.related_cash_entries.length === 0 ? (
                <p className="rounded-lg border border-dashed border-slate-200 p-3 text-slate-500">
                  No linked cash movement entries recorded for this transaction yet.
                </p>
              ) : (
                <div className="space-y-2">
                  {detail.related_cash_entries.map((cf) => (
                    <div key={cf.id} className="flex items-center justify-between rounded-lg border border-slate-200 p-3">
                      <div>
                        <div className="font-medium text-slate-800">{cf.description}</div>
                        <div className="text-[11px] text-slate-500">
                          {formatDate(cf.entry_date)} · {cf.payment_method || "Cash"} · Ref: {cf.reference_number || "—"}
                        </div>
                      </div>
                      <div className="font-semibold tabular-nums text-slate-900">
                        {formatCurrency(cf.amount, cf.currency)}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Raw Source Metadata */}
            {detail.raw_metadata && (
              <div>
                <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Original Source Metadata
                </h3>
                <pre className="max-h-48 overflow-auto rounded-lg border border-slate-200 bg-navy-900 p-3 font-mono text-[11px] text-slate-200">
                  {JSON.stringify(detail.raw_metadata, null, 2)}
                </pre>
              </div>
            )}
          </div>
        )}
      </Drawer>
    </div>
  );
};
