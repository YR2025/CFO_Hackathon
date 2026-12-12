import React, { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  FileText,
  Globe,
  Info,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Users,
} from "lucide-react";
import { Badge } from "../ui/Badge";
import { EmptyState } from "../ui/States";
import { formatCurrency, formatPercent, formatSignedCurrency } from "../../lib/format";
import type { CFOAgentRunDetail, ToolCallRecord } from "../../types/api";
import { WaterfallChart } from "./WaterfallChart";
import {
  CFO_AGENT_DISCLAIMER_EN,
  approvalStatusBadgeVariant,
  classifyFindingResultType,
  classifyToolResultType,
  resultTypeBadgeVariant,
  resultTypeLabel,
  runStatusBadgeVariant,
  severityBadgeVariant,
} from "./helpers";

function stanceBadgeVariant(stance: string): "success" | "danger" | "warning" | "info" | "neutral" {
  switch (stance) {
    case "support":
      return "success";
    case "oppose":
      return "danger";
    case "caution":
      return "warning";
    case "alternative":
      return "info";
    default:
      return "neutral";
  }
}

export type ReportLanguage = "en" | "ar";

interface ReportPreviewProps {
  run: CFOAgentRunDetail | null;
  companyName?: string;
  initialLanguage?: ReportLanguage;
  onOpenEvidence?: (runId: string, evidenceId: string) => void;
}

const ARABIC_CHAR_RE = /[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]/g;
const LATIN_CHAR_RE = /[A-Za-z]/g;

export function detectReportLanguage(run: CFOAgentRunDetail | null): ReportLanguage {
  if (!run) return "en";
  const sample = `${run.objective || ""} ${run.executive_summary || ""}`;
  const arCount = (sample.match(ARABIC_CHAR_RE) || []).length;
  const enCount = (sample.match(LATIN_CHAR_RE) || []).length;
  if (arCount > enCount && arCount > 0) return "ar";
  return "en";
}

function findLastOkTool(toolCalls: ToolCallRecord[], name: string): ToolCallRecord | undefined {
  for (let i = toolCalls.length - 1; i >= 0; i -= 1) {
    if (toolCalls[i].tool_name === name && toolCalls[i].ok) {
      return toolCalls[i];
    }
  }
  return undefined;
}

function readStrMetric(payload: Record<string, unknown> | undefined, key: string): string | null {
  if (!payload) return null;
  const val = payload[key];
  if (val === null || val === undefined || val === "") return null;
  return String(val);
}

const COPY: Record<
  ReportLanguage,
  {
    reportTitle: string;
    emptyTitle: string;
    emptyDesc: string;
    inProgressBanner: string;
    sections: {
      summary: string;
      performance: string;
      findings: string;
      risk: string;
      boardroom: string;
      recommendations: string;
      assumptions: string;
    };
    riskLevels: { high: string; medium: string; low: string };
    objectiveLabel: string;
    summaryLabel: string;
    noSummary: string;
    revenue: string;
    expenses: string;
    netProfit: string;
    cashBalance: string;
    netCashFlow: string;
    margin: string;
    inflows: string;
    outflows: string;
    periodComparison: string;
    budgetVariance: string;
    profitBridge: string;
    noPerfData: string;
    noFindings: string;
    noRisks: string;
    noBoardroom: string;
    noRecommendations: string;
    noAssumptions: string;
    moderatorSynthesis: string;
    consensus: string;
    confidence: string;
    agreed: string;
    disagreements: string;
    verifierAudit: string;
    verifierClean: string;
    objection: string;
    approvalRequired: string;
    noApprovalNeeded: string;
    supportedImpact: string;
    assumptionsTitle: string;
    warningsTitle: string;
    limitationsTitle: string;
    expandAll: string;
    collapseAll: string;
    evidence: string;
    period: string;
    actual: string;
    budget: string;
    variance: string;
    category: string;
    modeDeterministic: string;
    modeLocalAi: string;
    stepsLabel: string;
    toolsLabel: string;
    verifiedLabel: string;
    mcTitle: string;
    mcP5: string;
    mcMedian: string;
    mcP95: string;
    mcProbBelow: string;
    verifierEventsSummary: (count: number) => string;
  }
> = {
  en: {
    reportTitle: "Interactive Executive CFO Report",
    emptyTitle: "No investigation report available",
    emptyDesc:
      "Select or complete a CFO Agent investigation to explore its verified 7-section Executive Report.",
    inProgressBanner:
      "This investigation is currently in progress. Completed sections below reflect persisted results so far.",
    sections: {
      summary: "1. Executive Summary",
      performance: "2. Financial Performance",
      findings: "3. Key Findings",
      risk: "4. Risk Assessment",
      boardroom: "5. Boardroom Analysis",
      recommendations: "6. Recommendations",
      assumptions: "7. Assumptions & Limitations",
    },
    riskLevels: { high: "HIGH RISK", medium: "MODERATE RISK", low: "LOW RISK" },
    objectiveLabel: "Investigation Objective",
    summaryLabel: "Executive Summary",
    noSummary: "No executive summary recorded for this investigation.",
    revenue: "Total Revenue",
    expenses: "Total Expenses",
    netProfit: "Net Profit",
    cashBalance: "Closing Cash",
    netCashFlow: "Net Cash Flow",
    margin: "Profit Margin",
    inflows: "Cash Inflows",
    outflows: "Cash Outflows",
    periodComparison: "Period Comparisons",
    budgetVariance: "Budget vs Actual Variance",
    profitBridge: "Reconciled Profit Bridge",
    noPerfData: "No verified financial performance tool outputs were recorded in this run.",
    noFindings: "No financial findings were recorded in this investigation.",
    noRisks: "No elevated risks or statistical risk simulations were detected in this run.",
    noBoardroom: "No Boardroom perspectives or Moderator synthesis were recorded in this run.",
    noRecommendations: "No actionable recommendations were generated for this investigation.",
    noAssumptions: "No explicit assumptions, warnings, or tool limitations were recorded.",
    moderatorSynthesis: "Moderator Synthesis",
    consensus: "Consensus",
    confidence: "Confidence",
    agreed: "Agreed Points",
    disagreements: "Disagreements",
    verifierAudit: "Pure-Code Evidence Verifier",
    verifierClean: "All persisted agent claims passed numeric & evidence verification (0 rejections).",
    objection: "Strongest Objection",
    approvalRequired: "Approval Required",
    noApprovalNeeded: "Informational",
    supportedImpact: "Evidence-Supported Parameters",
    assumptionsTitle: "Explicit Modeling Assumptions",
    warningsTitle: "Disclosures & Warnings",
    limitationsTitle: "Data & Tool Limitations",
    expandAll: "Expand All",
    collapseAll: "Collapse All",
    evidence: "Evidence",
    period: "Period",
    actual: "Actual",
    budget: "Budget",
    variance: "Variance",
    category: "Category",
    modeDeterministic: "Deterministic Fallback",
    modeLocalAi: "Local AI",
    stepsLabel: "Steps",
    toolsLabel: "Tools",
    verifiedLabel: "Verified",
    mcTitle: "Monte Carlo Downside Risk Distribution",
    mcP5: "P5 (Downside)",
    mcMedian: "Median",
    mcP95: "P95 (Upside)",
    mcProbBelow: "P(Profit < Target)",
    verifierEventsSummary: (count) =>
      `${count} verifier correction/rejection event(s) logged and sanitized.`,
  },
  ar: {
    reportTitle: "التقرير التنفيذي التفاعلي للوكيل المالي",
    emptyTitle: "لا يوجد تقرير تحقيق متاح",
    emptyDesc: "اختر أو أكمل تحقيقًا للوكيل المالي لاستعراض التقرير التنفيذي التفاعلي المكوّن من 7 أقسام.",
    inProgressBanner: "هذا التحقيق لا يزال قيد التنفيذ. الأقسام المعروضة تعكس النتائج المحفوظة حتى الآن.",
    sections: {
      summary: "1. الملخص التنفيذي",
      performance: "2. الأداء المالي",
      findings: "3. أبرز النتائج",
      risk: "4. تقييم المخاطر",
      boardroom: "5. تحليل مجلس الإدارة",
      recommendations: "6. التوصيات",
      assumptions: "7. الافتراضات والقيود",
    },
    riskLevels: { high: "مخاطر مرتفعة", medium: "مخاطر متوسطة", low: "مخاطر منخفضة" },
    objectiveLabel: "هدف التحقيق",
    summaryLabel: "الملخص التنفيذي",
    noSummary: "لم يتم تسجيل ملخص تنفيذي لهذا التحقيق.",
    revenue: "إجمالي الإيرادات",
    expenses: "إجمالي المصروفات",
    netProfit: "صافي الربح",
    cashBalance: "الرصيد النقدي الختامي",
    netCashFlow: "صافي التدفق النقدي",
    margin: "هامش الربح",
    inflows: "التدفقات الداخلة",
    outflows: "التدفقات الخارجة",
    periodComparison: "مقارنات الفترات",
    budgetVariance: "انحراف الموازنة مقابل الفعلي",
    profitBridge: "جسر الربح الموثّق (Waterfall)",
    noPerfData: "لا توجد مخرجات أدوات أداء مالي محفوظة في هذا التحقيق.",
    noFindings: "لم يتم تسجيل نتائج مالية في هذا التحقيق.",
    noRisks: "لم يتم رصد مخاطر مرتفعة أو محاكاة مخاطر إحصائية في هذا التحقيق.",
    noBoardroom: "لم يتم تسجيل مداولات مجلس الإدارة أو خلاصة المنسّق في هذا التحقيق.",
    noRecommendations: "لم يتم توليد توصيات إجرائية لهذا التحقيق.",
    noAssumptions: "لا توجد افتراضات أو تحذيرات أو قيود أدوات مسجلة.",
    moderatorSynthesis: "خلاصة المنسّق (Moderator)",
    consensus: "نسبة التوافق",
    confidence: "مستوى الثقة",
    agreed: "نقاط الاتفاق",
    disagreements: "نقاط الخلاف",
    verifierAudit: "مدقق الأدلة البرمجي (Pure-Code Verifier)",
    verifierClean: "اجتازت جميع تصريحات الوكلاء التحقق الرقمي والأدلة بنجاح (0 حالات رفض).",
    objection: "أقوى اعتراض محتمل",
    approvalRequired: "يتطلب موافقة",
    noApprovalNeeded: "معلوماتي",
    supportedImpact: "المعطيات المدعومة بالأدلة",
    assumptionsTitle: "افتراضات النمذجة الصريحة",
    warningsTitle: "التحذيرات والإفصاحات",
    limitationsTitle: "قيود البيانات والأدوات",
    expandAll: "توسيع الكل",
    collapseAll: "طي الكل",
    evidence: "الأدلة",
    period: "الفترة",
    actual: "الفعلي",
    budget: "الموازنة",
    variance: "الانحراف",
    category: "الفئة",
    modeDeterministic: "الوضع الحتمي",
    modeLocalAi: "الذكاء المحلي",
    stepsLabel: "الخطوات",
    toolsLabel: "الأدوات",
    verifiedLabel: "موثّق",
    mcTitle: "توزيع مخاطر الهبوط (Monte Carlo)",
    mcP5: "P5 (سيناريو هبوطي)",
    mcMedian: "الوسيط",
    mcP95: "P95 (سيناريو صعودي)",
    mcProbBelow: "احتمال الهبوط دون الهدف",
    verifierEventsSummary: (count) =>
      `تم رصد وتصحيح ${count} حالة عبر مدقق الأدلة البرمجي.`,
  },
};

export const ReportPreview: React.FC<ReportPreviewProps> = ({
  run,
  companyName,
  initialLanguage,
  onOpenEvidence,
}) => {
  const autoLang = useMemo(
    () => initialLanguage ?? detectReportLanguage(run),
    [initialLanguage, run?.id, run?.objective, run?.executive_summary]
  );
  const [lang, setLang] = useState<ReportLanguage>(autoLang);
  const [activeSection, setActiveSection] = useState<string>("exec-summary");
  const [expandedFindings, setExpandedFindings] = useState<Record<number, boolean>>({ 0: true, 1: true });

  useEffect(() => {
    setLang(initialLanguage ?? detectReportLanguage(run));
    setExpandedFindings({ 0: true, 1: true });
    // Only reset user-controlled toggles when switching runs or explicit initialLanguage changes
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [run?.id, initialLanguage]);

  const t = COPY[lang];
  const isRtl = lang === "ar";

  if (!run) {
    return <EmptyState title={t.emptyTitle} description={t.emptyDesc} />;
  }

  const isInProgress = run.status === "queued" || run.status === "running";
  const toolCalls = run.tool_calls || [];

  // Verified Financial Performance extracted strictly from persisted tool calls
  const overviewTc = findLastOkTool(toolCalls, "get_executive_overview");
  const pnlTc = findLastOkTool(toolCalls, "get_pnl_summary");
  const cashTc = findLastOkTool(toolCalls, "get_cash_flow_analysis");
  const varianceTc = findLastOkTool(toolCalls, "get_budget_variance");
  const mcTc = findLastOkTool(toolCalls, "monte_carlo");
  const spcTc = findLastOkTool(toolCalls, "spc_check");
  const compareTcs = toolCalls.filter((tc) => tc.tool_name === "compare_periods" && tc.ok);
  const failedTcs = toolCalls.filter((tc) => !tc.ok);
  const partialTcs = toolCalls.filter(
    (tc) =>
      tc.ok &&
      (tc.output_payload?.truncated === true ||
        tc.output_payload?.is_partial === true)
  );

  const revenueVal =
    readStrMetric(overviewTc?.output_payload, "total_revenue") ??
    readStrMetric(pnlTc?.output_payload, "total_revenue");
  const expensesVal =
    readStrMetric(overviewTc?.output_payload, "total_expenses") ??
    readStrMetric(pnlTc?.output_payload, "total_expenses");
  const netProfitVal =
    readStrMetric(overviewTc?.output_payload, "net_profit") ??
    readStrMetric(pnlTc?.output_payload, "net_profit");
  const marginVal =
    readStrMetric(overviewTc?.output_payload, "profit_margin_pct") ??
    readStrMetric(pnlTc?.output_payload, "profit_margin_pct");
  const closingCashVal =
    readStrMetric(cashTc?.output_payload, "closing_balance") ??
    readStrMetric(overviewTc?.output_payload, "cash_balance");
  const netCashFlowVal = readStrMetric(cashTc?.output_payload, "net_cash_flow");
  const inflowsVal = readStrMetric(cashTc?.output_payload, "cash_inflows");
  const outflowsVal = readStrMetric(cashTc?.output_payload, "cash_outflows");

  const budgetLines = Array.isArray(varianceTc?.output_payload?.lines)
    ? (varianceTc.output_payload.lines as Array<Record<string, unknown>>)
    : [];

  const hasAnyPerformanceData = Boolean(
    revenueVal ||
      expensesVal ||
      netProfitVal ||
      closingCashVal ||
      netCashFlowVal ||
      compareTcs.length > 0 ||
      budgetLines.length > 0 ||
      run.waterfall.length > 0
  );

  // Risk assessment strictly derived from persisted findings + Monte Carlo / SPC
  const riskFindings = run.findings.filter((f) => f.severity === "high" || f.severity === "medium");
  const mcProbBelow = Number(mcTc?.output_payload?.prob_below_target_pct ?? NaN);
  const hasHighRisk =
    run.findings.some((f) => f.severity === "high") ||
    Boolean(spcTc?.output_payload?.latest_is_anomaly);
  const hasMediumRisk =
    riskFindings.length > 0 || (!Number.isNaN(mcProbBelow) && mcProbBelow >= 40);
  const overallRiskLevel: "high" | "medium" | "low" = hasHighRisk
    ? "high"
    : hasMediumRisk
      ? "medium"
      : "low";
  const overallRiskVariant =
    overallRiskLevel === "high"
      ? "danger"
      : overallRiskLevel === "medium"
        ? "warning"
        : "success";

  const navItems = [
    { id: "exec-summary", label: t.sections.summary },
    { id: "exec-performance", label: t.sections.performance },
    { id: "exec-findings", label: `${t.sections.findings} (${run.findings.length})` },
    { id: "exec-risk", label: t.sections.risk },
    { id: "exec-boardroom", label: t.sections.boardroom },
    { id: "exec-recommendations", label: `${t.sections.recommendations} (${run.recommendations.length})` },
    { id: "exec-assumptions", label: t.sections.assumptions },
  ];

  const renderEvidenceChips = (evidenceIds: string[]) => {
    if (!evidenceIds.length) return null;
    return (
      <div className="flex flex-wrap items-center gap-1.5">
        {evidenceIds.map((eid) =>
          onOpenEvidence ? (
            <button
              key={eid}
              type="button"
              onClick={() => onOpenEvidence(run.id, eid)}
              className="rounded border border-blue-200 bg-blue-50 px-2 py-0.5 font-mono text-[11px] font-semibold text-blue-700 hover:bg-blue-100"
            >
              {eid}
            </button>
          ) : (
            <span
              key={eid}
              className="rounded border border-blue-200 bg-blue-50 px-2 py-0.5 font-mono text-[11px] font-semibold text-blue-700"
            >
              {eid}
            </span>
          )
        )}
      </div>
    );
  };

  const toggleAllFindings = (expand: boolean) => {
    const next: Record<number, boolean> = {};
    run.findings.forEach((_, idx) => {
      next[idx] = expand;
    });
    setExpandedFindings(next);
  };

  return (
    <article
      dir={isRtl ? "rtl" : "ltr"}
      data-report-lang={lang}
      className="space-y-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm"
    >
      {/* Report Header */}
      <header className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-200 pb-5">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <FileText className="h-5 w-5 text-navy-900" />
            <h2 className="text-lg font-bold text-slate-900">{t.reportTitle}</h2>
            <Badge variant={runStatusBadgeVariant(run.status)}>{run.status.toUpperCase()}</Badge>
            <Badge variant={overallRiskVariant}>{t.riskLevels[overallRiskLevel]}</Badge>
          </div>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-500">
            {companyName && <span className="font-semibold text-slate-700">{companyName}</span>}
            <span className="tabular-nums">
              {t.period}: {run.period_start} → {run.period_end} ({run.currency})
            </span>
            <span>
              {run.execution_mode === "local_ai" ? t.modeLocalAi : t.modeDeterministic}
            </span>
            <span className="font-mono text-[11px]">
              v{run.contract_version} / {run.formula_version}
            </span>
          </div>
        </div>

        {/* Language / RTL Toggle */}
        <div className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 p-1">
          <Globe className="mx-1.5 h-3.5 w-3.5 text-slate-500" />
          <button
            type="button"
            onClick={() => setLang("en")}
            className={`rounded-md px-2.5 py-1 text-xs font-semibold transition-colors ${
              lang === "en"
                ? "bg-navy-900 text-white"
                : "text-slate-600 hover:bg-slate-200/70"
            }`}
          >
            English
          </button>
          <button
            type="button"
            onClick={() => setLang("ar")}
            className={`rounded-md px-2.5 py-1 text-xs font-semibold transition-colors ${
              lang === "ar"
                ? "bg-navy-900 text-white"
                : "text-slate-600 hover:bg-slate-200/70"
            }`}
          >
            العربية
          </button>
        </div>
      </header>

      {isInProgress && (
        <div className="flex items-center gap-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900">
          <Info className="h-4 w-4 shrink-0" />
          <span>{t.inProgressBanner}</span>
        </div>
      )}

      {/* Section Jump Navigation */}
      <nav aria-label="Executive Report Sections" className="flex flex-wrap gap-1.5">
        {navItems.map((item) => (
          <a
            key={item.id}
            href={`#${item.id}`}
            onClick={() => setActiveSection(item.id)}
            className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
              activeSection === item.id
                ? "bg-blue-50 text-blue-800 ring-1 ring-blue-200"
                : "bg-slate-50 text-slate-600 hover:bg-slate-100"
            }`}
          >
            {item.label}
          </a>
        ))}
      </nav>

      {/* SECTION 1: Executive Summary */}
      <section id="exec-summary" className="space-y-3 rounded-xl border border-slate-200 bg-slate-50/70 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="flex items-center gap-2 text-sm font-bold text-slate-900">
            <Sparkles className="h-4 w-4 text-blue-600" />
            {t.sections.summary}
          </h3>
          <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
            <span>{t.stepsLabel}: {run.step_count}</span>
            <span>·</span>
            <span>{t.toolsLabel}: {run.tool_call_count}</span>
            {run.memo && (
              <>
                <span>·</span>
                <span>
                  {t.confidence}: {Math.round(run.memo.confidence * 100)}%
                </span>
              </>
            )}
          </div>
        </div>

        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            {t.objectiveLabel}
          </div>
          <p className="mt-1 text-sm font-semibold text-slate-900" dir="auto">
            {run.objective}
          </p>
          <div className="mt-3 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            {t.summaryLabel}
          </div>
          <p className="mt-1 whitespace-pre-line text-xs leading-relaxed text-slate-700" dir="auto">
            {run.executive_summary || t.noSummary}
          </p>
        </div>
      </section>

      {/* SECTION 2: Financial Performance */}
      <section id="exec-performance" className="space-y-4 rounded-xl border border-slate-200 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="flex items-center gap-2 text-sm font-bold text-slate-900">
            <BarChart3 className="h-4 w-4 text-teal-600" />
            {t.sections.performance}
          </h3>
          <Badge variant="info">ACTUAL</Badge>
        </div>

        {!hasAnyPerformanceData ? (
          <p className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-4 text-xs text-slate-500">
            {t.noPerfData}
          </p>
        ) : (
          <div className="space-y-5">
            {/* Headline Verified KPIs */}
            {(revenueVal || expensesVal || netProfitVal || closingCashVal || netCashFlowVal) && (
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {revenueVal && (
                  <div className="rounded-xl border border-slate-200 bg-slate-50/60 p-4">
                    <div className="flex items-center justify-between text-[11px] font-medium text-slate-500">
                      <span>{t.revenue}</span>
                      {overviewTc && renderEvidenceChips([overviewTc.evidence_id])}
                    </div>
                    <div className="mt-1.5 font-mono text-lg font-bold tabular-nums text-slate-900">
                      {formatCurrency(revenueVal, run.currency)}
                    </div>
                  </div>
                )}
                {expensesVal && (
                  <div className="rounded-xl border border-slate-200 bg-slate-50/60 p-4">
                    <div className="flex items-center justify-between text-[11px] font-medium text-slate-500">
                      <span>{t.expenses}</span>
                      {(pnlTc || overviewTc) &&
                        renderEvidenceChips([(pnlTc || overviewTc)!.evidence_id])}
                    </div>
                    <div className="mt-1.5 font-mono text-lg font-bold tabular-nums text-slate-900">
                      {formatCurrency(expensesVal, run.currency)}
                    </div>
                  </div>
                )}
                {netProfitVal && (
                  <div className="rounded-xl border border-slate-200 bg-slate-50/60 p-4">
                    <div className="flex items-center justify-between text-[11px] font-medium text-slate-500">
                      <span>{t.netProfit}</span>
                      <Badge variant={Number(netProfitVal) >= 0 ? "success" : "danger"}>
                        {marginVal ? `${t.margin}: ${formatPercent(marginVal)}` : "ACTUAL"}
                      </Badge>
                    </div>
                    <div className="mt-1.5 font-mono text-lg font-bold tabular-nums text-slate-900">
                      {formatCurrency(netProfitVal, run.currency)}
                    </div>
                  </div>
                )}
                {(closingCashVal || netCashFlowVal) && (
                  <div className="rounded-xl border border-slate-200 bg-slate-50/60 p-4">
                    <div className="flex items-center justify-between text-[11px] font-medium text-slate-500">
                      <span>{closingCashVal ? t.cashBalance : t.netCashFlow}</span>
                      {cashTc && renderEvidenceChips([cashTc.evidence_id])}
                    </div>
                    <div className="mt-1.5 font-mono text-lg font-bold tabular-nums text-slate-900">
                      {formatCurrency(closingCashVal || netCashFlowVal || "0", run.currency)}
                    </div>
                    {(inflowsVal || outflowsVal) && (
                      <div className="mt-1 text-[11px] text-slate-500 tabular-nums">
                        {t.inflows}: {formatCurrency(inflowsVal || "0", run.currency)} · {t.outflows}:{" "}
                        {formatCurrency(outflowsVal || "0", run.currency)}
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}

            {/* Period Comparisons */}
            {compareTcs.length > 0 && (
              <div className="space-y-2">
                <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  {t.periodComparison}
                </h4>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
                  {compareTcs.map((tc) => (
                    <div
                      key={tc.evidence_id}
                      className="rounded-lg border border-slate-200 bg-slate-50/50 p-3 text-xs"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold capitalize text-slate-900">
                          {String(tc.output_payload?.metric_scope || tc.tool_name)}
                        </span>
                        {renderEvidenceChips([tc.evidence_id])}
                      </div>
                      <div className="mt-1.5 font-mono text-sm font-bold tabular-nums text-slate-900">
                        {readStrMetric(tc.output_payload, "delta")
                          ? formatSignedCurrency(
                              readStrMetric(tc.output_payload, "delta")!,
                              run.currency
                            )
                          : tc.output_summary}
                      </div>
                      {readStrMetric(tc.output_payload, "delta_pct") && (
                        <div className="text-[11px] text-slate-500">
                          {readStrMetric(tc.output_payload, "delta_pct")}%
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Budget Variance Table */}
            {budgetLines.length > 0 && (
              <div className="space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                    {t.budgetVariance}
                  </h4>
                  {varianceTc && renderEvidenceChips([varianceTc.evidence_id])}
                </div>
                <div className="overflow-x-auto rounded-lg border border-slate-200">
                  <table className="w-full text-xs">
                    <thead className="bg-slate-50 text-[11px] uppercase text-slate-500">
                      <tr>
                        <th className="px-3 py-2 text-start">{t.category}</th>
                        <th className="px-3 py-2 text-end">{t.budget}</th>
                        <th className="px-3 py-2 text-end">{t.actual}</th>
                        <th className="px-3 py-2 text-end">{t.variance}</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {budgetLines.map((line, i) => {
                        const v = Number(line.variance ?? 0);
                        return (
                          <tr key={`${String(line.category || i)}-${i}`}>
                            <td className="px-3 py-2 font-medium text-slate-900">
                              {String(line.category || "—")}
                            </td>
                            <td className="px-3 py-2 text-end font-mono tabular-nums text-slate-600">
                              {formatCurrency(String(line.budget ?? "0"), run.currency)}
                            </td>
                            <td className="px-3 py-2 text-end font-mono tabular-nums text-slate-900">
                              {formatCurrency(String(line.actual ?? "0"), run.currency)}
                            </td>
                            <td
                              className={`px-3 py-2 text-end font-mono font-semibold tabular-nums ${
                                v > 0 ? "text-rose-700" : "text-emerald-700"
                              }`}
                            >
                              {formatSignedCurrency(String(line.variance ?? "0"), run.currency)}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* Reconciled Profit Bridge (WaterfallChart) */}
            <div className="space-y-2">
              <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                {t.profitBridge}
              </h4>
              <WaterfallChart
                items={run.waterfall}
                currency={run.currency}
                period={run.period}
                previousPeriod={run.previous_period}
                runId={run.id}
                onOpenEvidence={onOpenEvidence ?? (() => undefined)}
              />
            </div>
          </div>
        )}
      </section>

      {/* SECTION 3: Key Findings (Expandable with Evidence Drawer Links) */}
      <section id="exec-findings" className="space-y-3 rounded-xl border border-slate-200 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-bold text-slate-900">
            {t.sections.findings} ({run.findings.length})
          </h3>
          {run.findings.length > 0 && (
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => toggleAllFindings(true)}
                className="text-xs font-medium text-blue-700 hover:underline"
              >
                {t.expandAll}
              </button>
              <span className="text-slate-300">|</span>
              <button
                type="button"
                onClick={() => toggleAllFindings(false)}
                className="text-xs font-medium text-slate-600 hover:underline"
              >
                {t.collapseAll}
              </button>
            </div>
          )}
        </div>

        {run.findings.length === 0 ? (
          <p className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-4 text-xs text-slate-500">
            {t.noFindings}
          </p>
        ) : (
          <div className="space-y-2.5">
            {run.findings.map((finding, idx) => {
              const rType = classifyFindingResultType(finding, toolCalls);
              const isOpen = Boolean(expandedFindings[idx]);
              return (
                <div
                  key={`${finding.category}-${idx}`}
                  className="rounded-xl border border-slate-200 bg-slate-50/60"
                >
                  <button
                    type="button"
                    aria-expanded={isOpen}
                    onClick={() =>
                      setExpandedFindings((prev) => ({ ...prev, [idx]: !prev[idx] }))
                    }
                    className="flex w-full items-center justify-between gap-3 p-4 text-start hover:bg-slate-100/70"
                  >
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge variant={severityBadgeVariant(finding.severity)}>
                          {finding.severity.toUpperCase()}
                        </Badge>
                        <Badge variant={resultTypeBadgeVariant(rType)}>
                          {resultTypeLabel(rType)}
                        </Badge>
                        <span className="text-[11px] font-medium text-slate-500">
                          {finding.category}
                        </span>
                        <span className="text-[11px] text-slate-400 tabular-nums">
                          · {finding.period_start} → {finding.period_end}
                        </span>
                      </div>
                      <div className="text-sm font-semibold text-slate-900" dir="auto">
                        {finding.title}
                      </div>
                    </div>
                    {isOpen ? (
                      <ChevronUp className="h-4 w-4 shrink-0 text-slate-500" />
                    ) : (
                      <ChevronDown className="h-4 w-4 shrink-0 text-slate-500" />
                    )}
                  </button>

                  {isOpen && (
                    <div className="border-t border-slate-200 bg-white px-4 py-3 space-y-2.5 rounded-b-xl">
                      <p className="text-xs leading-relaxed text-slate-700" dir="auto">
                        {finding.detail}
                      </p>
                      <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
                        <span className="font-semibold">{t.evidence}:</span>
                        {renderEvidenceChips(finding.evidence_ids)}
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* SECTION 4: Risk Assessment */}
      <section id="exec-risk" className="space-y-3 rounded-xl border border-slate-200 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="flex items-center gap-2 text-sm font-bold text-slate-900">
            <ShieldAlert className="h-4 w-4 text-amber-600" />
            {t.sections.risk}
          </h3>
          <div className="flex items-center gap-2">
            <Badge variant={overallRiskVariant}>{t.riskLevels[overallRiskLevel]}</Badge>
            {run.memo && (
              <Badge variant="neutral">
                {t.confidence}: {Math.round(run.memo.confidence * 100)}%
              </Badge>
            )}
          </div>
        </div>

        {riskFindings.length === 0 && !mcTc && !spcTc ? (
          <p className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-4 text-xs text-slate-500">
            {t.noRisks}
          </p>
        ) : (
          <div className="space-y-3">
            {mcTc && (
              <div className="rounded-xl border border-purple-200 bg-purple-50/50 p-4 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Badge variant="info">SIMULATED</Badge>
                    <span className="font-semibold text-slate-900">
                      {t.mcTitle}
                    </span>
                  </div>
                  {renderEvidenceChips([mcTc.evidence_id])}
                </div>
                <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4 font-mono tabular-nums">
                  {readStrMetric(mcTc.output_payload, "p5") && (
                    <div>
                      <div className="text-[10px] text-slate-500">{t.mcP5}</div>
                      <div className="font-bold text-rose-700">
                        {formatCurrency(readStrMetric(mcTc.output_payload, "p5")!, run.currency)}
                      </div>
                    </div>
                  )}
                  {readStrMetric(mcTc.output_payload, "median") && (
                    <div>
                      <div className="text-[10px] text-slate-500">{t.mcMedian}</div>
                      <div className="font-bold text-slate-900">
                        {formatCurrency(readStrMetric(mcTc.output_payload, "median")!, run.currency)}
                      </div>
                    </div>
                  )}
                  {readStrMetric(mcTc.output_payload, "p95") && (
                    <div>
                      <div className="text-[10px] text-slate-500">{t.mcP95}</div>
                      <div className="font-bold text-emerald-700">
                        {formatCurrency(readStrMetric(mcTc.output_payload, "p95")!, run.currency)}
                      </div>
                    </div>
                  )}
                  {readStrMetric(mcTc.output_payload, "prob_below_target_pct") && (
                    <div>
                      <div className="text-[10px] text-slate-500">{t.mcProbBelow}</div>
                      <div className="font-bold text-amber-800">
                        {formatPercent(readStrMetric(mcTc.output_payload, "prob_below_target_pct")!)}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            )}

            {riskFindings.length > 0 && (
              <ul className="space-y-2">
                {riskFindings.map((rf, idx) => {
                  const rType = classifyFindingResultType(rf, toolCalls);
                  return (
                    <li
                      key={`${rf.category}-risk-${idx}`}
                      className="rounded-lg border border-amber-200/70 bg-amber-50/40 p-3.5 text-xs space-y-1.5"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5">
                          <Badge variant={severityBadgeVariant(rf.severity)}>
                            {rf.severity.toUpperCase()}
                          </Badge>
                          <Badge variant={resultTypeBadgeVariant(rType)}>
                            {resultTypeLabel(rType)}
                          </Badge>
                          <span className="font-semibold text-slate-900" dir="auto">
                            {rf.title}
                          </span>
                        </div>
                        {renderEvidenceChips(rf.evidence_ids)}
                      </div>
                      <p className="text-slate-700" dir="auto">
                        {rf.detail}
                      </p>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        )}
      </section>

      {/* SECTION 5: Boardroom Analysis */}
      <section id="exec-boardroom" className="space-y-4 rounded-xl border border-slate-200 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="flex items-center gap-2 text-sm font-bold text-slate-900">
            <Users className="h-4 w-4 text-indigo-600" />
            {t.sections.boardroom}
          </h3>
          {run.memo && (
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <Badge variant="info">
                {t.consensus}: {run.memo.consensus_pct}%
              </Badge>
              <Badge variant="neutral">
                {t.confidence}: {Math.round(run.memo.confidence * 100)}%
              </Badge>
            </div>
          )}
        </div>

        {!run.memo && run.agents.length === 0 ? (
          <p className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-4 text-xs text-slate-500">
            {t.noBoardroom}
          </p>
        ) : (
          <div className="space-y-4">
            {/* Moderator Synthesis */}
            {run.memo && (
              <div className="rounded-xl border border-indigo-200 bg-indigo-50/50 p-4 space-y-3 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-bold text-indigo-950">{t.moderatorSynthesis}</span>
                  {renderEvidenceChips(run.memo.evidence_ids)}
                </div>
                <p className="leading-relaxed text-slate-800" dir="auto">
                  {run.memo.recommendation}
                </p>
                <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                  {run.memo.agreed.length > 0 && (
                    <div className="rounded-lg border border-emerald-200/70 bg-white/80 p-3">
                      <div className="font-semibold text-emerald-800">{t.agreed}</div>
                      <ul className="mt-1 list-disc space-y-1 ps-4 text-slate-700">
                        {run.memo.agreed.map((pt, i) => (
                          <li key={i} dir="auto">
                            {pt}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {run.memo.disagreements.length > 0 && (
                    <div className="rounded-lg border border-amber-200/70 bg-white/80 p-3">
                      <div className="font-semibold text-amber-800">{t.disagreements}</div>
                      <ul className="mt-1 list-disc space-y-1 ps-4 text-slate-700">
                        {run.memo.disagreements.map((pt, i) => (
                          <li key={i} dir="auto">
                            {pt}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* 4 Executive Role Perspectives */}
            {run.agents.length > 0 && (
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                {run.agents.map((agent, idx) => (
                  <div
                    key={`${agent.role}-${agent.round}-${idx}`}
                    className="rounded-xl border border-slate-200 bg-slate-50/60 p-4 text-xs space-y-2"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5">
                        <span className="font-bold uppercase text-slate-900">{agent.role}</span>
                        <Badge variant={stanceBadgeVariant(agent.stance)}>
                          {agent.stance}
                        </Badge>
                        <span className="text-[11px] text-slate-500">
                          {Math.round(agent.confidence * 100)}%
                        </span>
                      </div>
                      {agent.accepted && (
                        <span className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-700">
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          {t.verifiedLabel}
                        </span>
                      )}
                    </div>
                    <p className="leading-relaxed text-slate-800" dir="auto">
                      {agent.claim}
                    </p>
                    {agent.objection_to_me && (
                      <div className="rounded bg-white px-2.5 py-1.5 text-[11px] text-slate-600 border border-slate-100" dir="auto">
                        <strong className="text-slate-700">{t.objection}: </strong>
                        {agent.objection_to_me}
                      </div>
                    )}
                    {renderEvidenceChips(agent.evidence_ids)}
                  </div>
                ))}
              </div>
            )}

            {/* Pure-Code Verifier Audit */}
            <div className="flex flex-wrap items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs text-slate-700">
              <ShieldCheck className="h-4 w-4 text-emerald-600 shrink-0" />
              <span className="font-semibold">{t.verifierAudit}:</span>
              <span>
                {run.verifier_events.length === 0
                  ? t.verifierClean
                  : t.verifierEventsSummary(run.verifier_events.length)}
              </span>
            </div>
          </div>
        )}
      </section>

      {/* SECTION 6: Recommendations */}
      <section id="exec-recommendations" className="space-y-3 rounded-xl border border-slate-200 p-5">
        <h3 className="text-sm font-bold text-slate-900">
          {t.sections.recommendations} ({run.recommendations.length})
        </h3>

        {run.recommendations.length === 0 ? (
          <p className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-4 text-xs text-slate-500">
            {t.noRecommendations}
          </p>
        ) : (
          <div className="space-y-2.5">
            {run.recommendations.map((rec, idx) => {
              const payloadEntries = Object.entries(rec.proposed_payload || {}).filter(
                ([, val]) => val !== null && val !== undefined && val !== ""
              );
              return (
                <div
                  key={rec.id || idx}
                  className="rounded-xl border border-slate-200 bg-slate-50/50 p-4 text-xs space-y-2"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Badge variant={severityBadgeVariant(rec.priority)}>
                        {rec.priority.toUpperCase()}
                      </Badge>
                      <Badge variant={approvalStatusBadgeVariant(rec.status)}>
                        {rec.status}
                      </Badge>
                      <Badge variant={rec.requires_approval ? "warning" : "neutral"}>
                        {rec.requires_approval ? t.approvalRequired : t.noApprovalNeeded}
                      </Badge>
                      <span className="font-mono text-[11px] text-slate-500">
                        {rec.action_type}
                      </span>
                    </div>
                  </div>
                  <div className="text-sm font-semibold text-slate-900" dir="auto">
                    {rec.title}
                  </div>
                  <p className="leading-relaxed text-slate-700" dir="auto">
                    {rec.rationale}
                  </p>
                  {payloadEntries.length > 0 && (
                    <div className="rounded-lg border border-slate-200 bg-white p-2.5">
                      <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                        {t.supportedImpact}
                      </div>
                      <div className="mt-1 flex flex-wrap gap-2 font-mono text-[11px] text-slate-700">
                        {payloadEntries.map(([k, v]) => (
                          <span key={k} className="rounded bg-slate-100 px-2 py-0.5">
                            {k}: {Array.isArray(v) ? v.join(", ") : String(v)}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* SECTION 7: Assumptions & Limitations */}
      <section id="exec-assumptions" className="space-y-3 rounded-xl border border-slate-200 p-5">
        <h3 className="flex items-center gap-2 text-sm font-bold text-slate-900">
          <AlertTriangle className="h-4 w-4 text-slate-600" />
          {t.sections.assumptions}
        </h3>

        {(!run.memo?.assumptions?.length &&
          run.warnings.length === 0 &&
          failedTcs.length === 0 &&
          partialTcs.length === 0) ? (
          <p className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-4 text-xs text-slate-500">
            {t.noAssumptions}
          </p>
        ) : (
          <div className="space-y-3 text-xs">
            {run.memo && run.memo.assumptions.length > 0 && (
              <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3.5">
                <div className="font-semibold text-slate-800">{t.assumptionsTitle}</div>
                <ul className="mt-1.5 list-disc space-y-1 ps-4 text-slate-700">
                  {run.memo.assumptions.map((a, i) => (
                    <li key={i} dir="auto">
                      {a}
                    </li>
                  ))}
                </ul>
                {run.memo.assumptions_detail && run.memo.assumptions_detail.length > 0 && (
                  <div className="mt-2.5 flex flex-wrap gap-2">
                    {run.memo.assumptions_detail.map((ad, idx) => (
                      <div
                        key={`${ad.name}-${idx}`}
                        className="inline-flex items-center gap-1.5 rounded border border-slate-200 bg-white px-2.5 py-1 text-[11px]"
                      >
                        <span className="font-semibold text-slate-700">
                          {ad.label_en || ad.label || ad.name}:
                        </span>
                        <span className="font-mono text-slate-900">{ad.value}</span>
                        <Badge variant={ad.source === "data_estimate" ? "warning" : "info"}>
                          {ad.source === "data_estimate" ? "ESTIMATED" : "SIMULATED"}
                        </Badge>
                        {ad.reliable === false && <Badge variant="danger">Unreliable</Badge>}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {run.memo?.coefficient_scan && run.memo.coefficient_scan.length > 0 && (
              <div className="rounded-lg border border-slate-200 bg-white p-3.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-slate-800">
                    Revenue Elasticity Scan (ρ) / مسح معامل أثر الإيراد
                  </span>
                  {run.memo.breakeven_coefficient && (
                    <Badge variant="info">Breakeven ρ = {run.memo.breakeven_coefficient}</Badge>
                  )}
                </div>
                <div className="mt-2 overflow-x-auto">
                  <table className="w-full text-left text-xs tabular-nums">
                    <thead>
                      <tr className="border-b border-slate-100 text-[11px] text-slate-500">
                        <th className="py-1 pr-3">ρ</th>
                        <th className="py-1 pr-3">Revenue Δ</th>
                        <th className="py-1 pr-3">Profit Δ</th>
                      </tr>
                    </thead>
                    <tbody>
                      {run.memo.coefficient_scan.map((pt, idx) => (
                        <tr
                          key={`${pt.rho}-${idx}`}
                          className={
                            run.memo?.breakeven_coefficient === pt.rho
                              ? "bg-amber-50/70 font-semibold"
                              : "border-b border-slate-50"
                          }
                        >
                          <td className="py-1 pr-3 font-mono">{pt.rho}</td>
                          <td className="py-1 pr-3">{pt.revenue_delta}</td>
                          <td className="py-1 pr-3">{pt.profit_delta}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {run.warnings.length > 0 && (
              <div className="rounded-lg border border-amber-200 bg-amber-50/60 p-3.5">
                <div className="font-semibold text-amber-900">{t.warningsTitle}</div>
                <ul className="mt-1.5 list-disc space-y-1 ps-4 text-amber-900/90">
                  {run.warnings.map((w, i) => (
                    <li key={i} dir="auto">
                      {w}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {(failedTcs.length > 0 || partialTcs.length > 0) && (
              <div className="rounded-lg border border-rose-200 bg-rose-50/50 p-3.5">
                <div className="font-semibold text-rose-900">{t.limitationsTitle}</div>
                <ul className="mt-1.5 list-disc space-y-1 ps-4 text-rose-900/90">
                  {failedTcs.map((tc) => (
                    <li key={`fail-${tc.evidence_id}`}>
                      [{tc.evidence_id}] {tc.tool_name} ({classifyToolResultType(tc.tool_name)}):{" "}
                      {tc.error_message || tc.error_code || "Unavailable"}
                    </li>
                  ))}
                  {partialTcs.map((tc) => (
                    <li key={`part-${tc.evidence_id}`}>
                      [{tc.evidence_id}] {tc.tool_name}: partial or truncated output (totals preserved).
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </section>

      {/* Compliance Disclaimer Footer */}
      <footer className="rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-center text-[11px] text-slate-600">
        <div dir="ltr">{CFO_AGENT_DISCLAIMER_EN}</div>
      </footer>
    </article>
  );
};
