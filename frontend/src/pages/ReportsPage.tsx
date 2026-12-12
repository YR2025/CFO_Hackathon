import React, { useCallback, useEffect, useState } from "react";
import { Download, FileSpreadsheet, FileText } from "lucide-react";
import { PageHeader } from "../components/layout/PageHeader";
import { Badge } from "../components/ui/Badge";
import { ErrorState, LoadingSkeleton } from "../components/ui/States";
import { useApp } from "../context/AppContext";
import { api, ApiError } from "../lib/api";
import { formatCurrency, formatDateTime, formatPercent } from "../lib/format";
import { tr } from "../lib/i18n";
import type { ReportResponse, ReportType } from "../types/api";

const REPORT_CATALOG: Array<{ type: ReportType; title: string; titleAr: string; description: string; descriptionAr: string }> = [
  {
    type: "profit_and_loss",
    title: "Profit & Loss Summary",
    titleAr: "ملخص الأرباح والخسائر",
    description: "Operating vs non-operating income and expenses, operating profit, adjustments, and net margin.",
    descriptionAr: "الإيرادات والمصروفات التشغيلية وغير التشغيلية، والربح التشغيلي، والتسويات، وصافي الهامش.",
  },
  {
    type: "revenue",
    title: "Revenue Report",
    titleAr: "تقرير الإيرادات",
    description: "Recognized revenue breakdown by customer, department, and product/service.",
    descriptionAr: "تفصيل الإيرادات المعترف بها حسب العميل والقسم والمنتج أو الخدمة.",
  },
  {
    type: "expenses",
    title: "Expense Report",
    titleAr: "تقرير المصروفات",
    description: "Detailed expenses segmented by department, category classification, and vendor.",
    descriptionAr: "تفصيل المصروفات مقسمة حسب القسم وتصنيف الفئة والمورد.",
  },
  {
    type: "cash_flow",
    title: "Cash Flow Report",
    titleAr: "تقرير التدفق النقدي",
    description: "Actual cash inflows, outflows, opening balance, and closing cash reconciliation.",
    descriptionAr: "التدفقات النقدية الداخلة والخارجة الفعلية والرصيد الافتتاحي وتسوية النقدية الختامية.",
  },
  {
    type: "budget_variance",
    title: "Budget Variance Report",
    titleAr: "تقرير انحرافات الميزانية",
    description: "Budgeted vs actual performance with variance amounts and percentages.",
    descriptionAr: "الأداء المخطط مقابل الفعلي مع قيم ونسب الانحرافات.",
  },
];

export const ReportsPage: React.FC = () => {
  const { activeCompany, dateRange, currency, dataVersion, language } = useApp();

  const [selectedType, setSelectedType] = useState<ReportType>("profit_and_loss");
  const [report, setReport] = useState<ReportResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState<"csv" | "pdf" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadReport = useCallback(async () => {
    if (!activeCompany) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.getReportPreview(selectedType, {
        start_date: dateRange.startDate,
        end_date: dateRange.endDate,
        currency,
      });
      setReport(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to generate financial report.");
    } finally {
      setLoading(false);
    }
  }, [activeCompany, selectedType, dateRange.startDate, dateRange.endDate, currency]);

  useEffect(() => {
    loadReport();
  }, [loadReport, dataVersion]);

  const handleExport = async (format: "csv" | "pdf") => {
    setExporting(format);
    setError(null);
    try {
      await api.downloadReport(selectedType, format, {
        start_date: dateRange.startDate,
        end_date: dateRange.endDate,
        currency,
      });
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : `Failed to export ${format.toUpperCase()}.`);
    } finally {
      setExporting(null);
    }
  };

  return (
    <div>
      <PageHeader
        title={tr(language, "Financial Reports", "التقارير المالية")}
        subtitle={tr(
          language,
          "Deterministic, audit-ready financial statements with CSV and PDF export.",
          "قوائم مالية حتمية جاهزة للتدقيق مع إمكانية التصدير بصيغتي CSV وPDF."
        )}
        actions={
          <>
            <button
              type="button"
              disabled={loading || exporting !== null}
              onClick={() => handleExport("csv")}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              <FileSpreadsheet className="h-3.5 w-3.5 text-emerald-600" />
              {exporting === "csv" ? tr(language, "Exporting...", "جارٍ التصدير...") : tr(language, "Export CSV", "تصدير CSV")}
            </button>
            <button
              type="button"
              disabled={loading || exporting !== null}
              onClick={() => handleExport("pdf")}
              className="inline-flex items-center gap-1.5 rounded-lg bg-navy-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-navy-800 disabled:opacity-50"
            >
              <Download className="h-3.5 w-3.5" />
              {exporting === "pdf" ? tr(language, "Generating PDF...", "جارٍ إنشاء PDF...") : tr(language, "Export PDF", "تصدير PDF")}
            </button>
          </>
        }
      />

      {/* Report Selector Tabs */}
      <div className="mb-6 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
        {REPORT_CATALOG.map((item) => {
          const active = item.type === selectedType;
          return (
            <button
              key={item.type}
              type="button"
              onClick={() => setSelectedType(item.type)}
              className={`rounded-xl border p-4 text-left transition-all ${
                active
                  ? "border-blue-600 bg-blue-50/50 ring-1 ring-blue-600"
                  : "border-slate-200 bg-white hover:border-slate-300"
              }`}
            >
              <div className="flex items-center gap-2">
                <FileText className={`h-4 w-4 ${active ? "text-blue-600" : "text-slate-400"}`} />
                <span className="text-xs font-semibold text-slate-900">{language === "ar" ? item.titleAr : item.title}</span>
              </div>
              <p className="mt-1.5 text-[11px] leading-relaxed text-slate-500">
                {language === "ar" ? item.descriptionAr : item.description}
              </p>
            </button>
          );
        })}
      </div>

      {loading ? (
        <LoadingSkeleton rows={7} />
      ) : error ? (
        <ErrorState message={error} onRetry={loadReport} />
      ) : !report ? null : (
        <div className="rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden">
          {/* Formal Statement Header */}
          <div className="border-b border-slate-200 bg-slate-50 px-6 py-5">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <div className="flex items-center gap-2">
                  <h2 className="text-lg font-bold text-slate-900">{report.title}</h2>
                  <Badge variant={report.is_demo ? "demo" : "info"}>
                    {report.is_demo ? "DEMO DATA" : "IMPORTED DATA"}
                  </Badge>
                </div>
                <p className="mt-1 text-xs font-medium text-slate-600">{report.company_name}</p>
              </div>
              <div className="text-right text-xs text-slate-500 space-y-0.5 tabular-nums">
                <div>
                  Period: <strong className="text-slate-800">{report.start_date}</strong> to{" "}
                  <strong className="text-slate-800">{report.end_date}</strong>
                </div>
                <div>
                  Currency: <strong className="font-mono text-slate-800">{report.currency}</strong>
                </div>
                <div>
                  Generated: <strong className="text-slate-800">{formatDateTime(report.generated_at)} UTC</strong>
                </div>
              </div>
            </div>
          </div>

          {/* Statement Table */}
          <div className="overflow-x-auto p-6">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b-2 border-slate-900 text-slate-600">
                  <th className="pb-2.5 font-semibold">Section</th>
                  <th className="pb-2.5 font-semibold">Line Item</th>
                  {report.report_type === "budget_variance" ? (
                    <>
                      <th className="pb-2.5 text-right font-semibold">Budget</th>
                      <th className="pb-2.5 text-right font-semibold">Actual</th>
                      <th className="pb-2.5 text-right font-semibold">Variance</th>
                      <th className="pb-2.5 text-right font-semibold">Var %</th>
                    </>
                  ) : (
                    <th className="pb-2.5 text-right font-semibold">Amount ({report.currency})</th>
                  )}
                  <th className="pb-2.5 pl-4 font-semibold">Notes</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 tabular-nums">
                {report.lines.map((line, idx) => {
                  const isTotal =
                    line.label.startsWith("Total ") ||
                    line.label === "Operating Profit" ||
                    line.label === "Net Profit" ||
                    line.label === "Closing Cash Balance" ||
                    line.label === "Net Cash Flow";
                  return (
                    <tr key={idx} className={isTotal ? "bg-slate-50 font-semibold text-slate-900" : "hover:bg-slate-50/50"}>
                      <td className="py-2.5 text-slate-500">{line.section}</td>
                      <td className="py-2.5 text-slate-900">{line.label}</td>
                      {report.report_type === "budget_variance" ? (
                        <>
                          <td className="py-2.5 text-right text-slate-600">
                            {formatCurrency(line.budget, report.currency)}
                          </td>
                          <td className="py-2.5 text-right text-slate-900">
                            {formatCurrency(line.amount, report.currency)}
                          </td>
                          <td className="py-2.5 text-right font-semibold text-slate-900">
                            {formatCurrency(line.variance, report.currency)}
                          </td>
                          <td className="py-2.5 text-right text-slate-600">
                            {formatPercent(line.variance_pct)}
                          </td>
                        </>
                      ) : (
                        <td className="py-2.5 text-right font-semibold text-slate-900">
                          {formatCurrency(line.amount, report.currency)}
                        </td>
                      )}
                      <td className="py-2.5 pl-4 text-slate-500">{line.notes || ""}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>

            {/* Methodology Footer */}
            <div className="mt-6 rounded-lg border border-slate-200 bg-slate-50 p-4 text-[11px] text-slate-600">
              <div className="font-semibold text-slate-800">Audit & Methodology Notes</div>
              <ul className="mt-1.5 list-disc space-y-1 pl-4">
                {report.methodology_notes.map((n, i) => (
                  <li key={i}>{n}</li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
