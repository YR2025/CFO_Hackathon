import { CFOAgentApiError } from "../../lib/cfoAgentApi.ts";
import type {
  CFOAgentChatHistoryItem,
  CFOAgentChatQuestionType,
  CFOAgentChatRequest,
  CFOAgentDisplayClassification,
  CFOAgentResultType,
  CFOAgentRunStatus,
  CFOAgentRunSummary,
  ChatResponse,
  Finding,
  ToolCallRecord,
  ToolEvidence,
  WaterfallItem,
} from "../../types/api.ts";

export const POLL_INTERVAL_MS = 2500;

export const SUPPORTED_CURRENCIES = ["EGP", "USD", "EUR", "GBP", "SAR", "AED"] as const;

export const CFO_AGENT_DISCLAIMER_AR = "النتائج مساعدة تحليلية وليست استشارة مالية معتمدة";
export const CFO_AGENT_DISCLAIMER_EN =
  "Analytical decision support only — not certified financial or accounting advice.";

const ACTUAL_TOOLS = new Set<string>([
  "get_executive_overview",
  "get_revenue_breakdown",
  "get_expense_breakdown",
  "get_cash_flow_analysis",
  "get_budget_variance",
  "get_pnl_summary",
  "search_transactions",
  "get_transaction_detail",
  "get_company_dimensions",
  "inspect_data_quality",
  "compare_periods",
  "get_waterfall",
  "pareto",
  "spc_check",
]);

const SIMULATED_TOOLS = new Set<string>([
  "simulate_change",
  "what_if",
  "monte_carlo",
  "sensitivity",
  "budget_optimize",
]);

const ESTIMATED_TOOLS = new Set<string>(["forecast", "roi_analysis"]);

const SIMULATED_EVIDENCE_SOURCES = new Set<string>([
  "scenario_simulation",
  "what_if",
  "monte_carlo",
  "sensitivity",
  "budget_optimize",
]);

const ESTIMATED_EVIDENCE_SOURCES = new Set<string>(["holt_forecast", "forecast", "roi_analysis"]);

const ACTUAL_EVIDENCE_SOURCES = new Set<string>([
  "analytics_overview",
  "analytics_revenue",
  "analytics_expenses",
  "analytics_cash_flow",
  "executive_overview",
  "overview",
  "revenue_breakdown",
  "expense_breakdown",
  "cash_flow",
  "cash_flow_analysis",
  "budget_variance",
  "budget_vs_actual",
  "pnl_summary",
  "pnl_report",
  "profit_and_loss",
  "transactions",
  "transactions_search",
  "transaction_detail",
  "company_dimensions",
  "dimensions",
  "data_quality",
  "period_comparison",
  "profit_waterfall",
  "pareto",
  "spc_imr",
]);

export function canRunAgent(role?: string | null): boolean {
  const normalized = (role || "").trim().toLowerCase();
  return normalized === "owner" || normalized === "admin" || normalized === "analyst";
}

export function canUseChatWrite(role?: string | null): boolean {
  return canRunAgent(role);
}

export function canDecideApprovals(role?: string | null): boolean {
  const normalized = (role || "").trim().toLowerCase();
  return normalized === "owner" || normalized === "admin";
}

export function canDeleteRuns(role?: string | null): boolean {
  return canDecideApprovals(role);
}

export function isTerminalRunStatus(status: CFOAgentRunStatus): boolean {
  return status === "completed" || status === "failed" || status === "cancelled";
}

export function shouldPollRun(run: Pick<CFOAgentRunSummary, "status"> | null): boolean {
  if (!run) return false;
  return run.status === "queued" || run.status === "running";
}

/**
 * Locate any currently active (`queued` or `running`) investigation for the active company,
 * checking both `selectedRun` and the broader `runs` list so launching a duplicate run is
 * prevented even when the user is inspecting an older completed run.
 */
export function findActiveCompanyRun(
  selectedRun: CFOAgentRunSummary | null,
  runs: ReadonlyArray<CFOAgentRunSummary>
): CFOAgentRunSummary | null {
  if (selectedRun && shouldPollRun(selectedRun)) {
    return selectedRun;
  }
  return runs.find((run) => shouldPollRun(run)) ?? null;
}

export function isTerminalPollingError(err: unknown): boolean {
  if (err instanceof CFOAgentApiError) {
    return err.status === 401 || err.status === 403 || err.status === 404;
  }
  if (err && typeof err === "object" && "status" in err) {
    const status = (err as { status?: unknown }).status;
    return status === 401 || status === 403 || status === 404;
  }
  return false;
}

export function classifyToolResultTypeStrict(
  toolName: string,
  payload?: Record<string, unknown> | null
): CFOAgentDisplayClassification {
  const explicit =
    payload && typeof payload.result_type === "string"
      ? payload.result_type.trim().toLowerCase()
      : "";
  if (explicit === "actual" || explicit === "estimated" || explicit === "simulated") {
    return explicit;
  }
  if (SIMULATED_TOOLS.has(toolName)) {
    return "simulated";
  }
  if (ESTIMATED_TOOLS.has(toolName)) {
    return "estimated";
  }
  if (ACTUAL_TOOLS.has(toolName)) {
    return "actual";
  }
  return "unclassified";
}

export function classifyToolResultType(
  toolName: string,
  payload?: Record<string, unknown> | null
): CFOAgentResultType {
  const strict = classifyToolResultTypeStrict(toolName, payload);
  return strict === "unclassified" ? "actual" : strict;
}

/**
 * Derive a finding's data classification strictly from its backing ToolCallRecords
 * (via `evidence_ids`), never from LLM prose wording. Returns `"unclassified"` when
 * backing evidence metadata is unavailable or unrecognized.
 */
export function classifyFindingResultType(
  finding: Pick<Finding, "evidence_ids">,
  toolCalls?: ToolCallRecord[] | null
): CFOAgentDisplayClassification {
  if (!toolCalls || toolCalls.length === 0 || !finding.evidence_ids || finding.evidence_ids.length === 0) {
    return "unclassified";
  }

  const byEvidenceId = new Map<string, ToolCallRecord>();
  for (const tc of toolCalls) {
    byEvidenceId.set(tc.evidence_id, tc);
  }

  const matchedTypes: CFOAgentDisplayClassification[] = [];
  for (const eid of finding.evidence_ids) {
    const tc = byEvidenceId.get(eid);
    if (tc) {
      matchedTypes.push(classifyToolResultTypeStrict(tc.tool_name, tc.output_payload));
    }
  }

  if (matchedTypes.length === 0) {
    return "unclassified";
  }
  // Conservative precedence: never mask simulated/estimated/unclassified sources as ACTUAL
  if (matchedTypes.includes("simulated")) return "simulated";
  if (matchedTypes.includes("estimated")) return "estimated";
  if (matchedTypes.includes("unclassified")) return "unclassified";
  return "actual";
}

/**
 * Derive a chat turn's classification strictly from structured `evidence[].source_type`
 * metadata returned by the backend. Returns `null` when abstained or when the schema
 * (e.g. persisted history without `evidence[]`) does not expose enough metadata.
 */
export function classifyChatTurnResultType(turn: {
  question_type: CFOAgentChatQuestionType;
  abstained: boolean;
  evidence?: ToolEvidence[];
}): CFOAgentDisplayClassification | null {
  if (turn.abstained) return null;
  if (!turn.evidence || turn.evidence.length === 0) {
    return null;
  }

  const normalizedSources = turn.evidence.map((ev) => (ev.source_type || "").trim().toLowerCase());
  const nonEmptySources = normalizedSources.filter(Boolean);
  if (nonEmptySources.length === 0) {
    return null;
  }

  if (nonEmptySources.some((s) => SIMULATED_EVIDENCE_SOURCES.has(s))) {
    return "simulated";
  }
  if (nonEmptySources.some((s) => ESTIMATED_EVIDENCE_SOURCES.has(s))) {
    return "estimated";
  }
  if (
    turn.question_type !== "prescriptive" &&
    normalizedSources.every((s) => s !== "" && ACTUAL_EVIDENCE_SOURCES.has(s))
  ) {
    return "actual";
  }
  return "unclassified";
}

function stringArraysEqual(a?: ReadonlyArray<string> | null, b?: ReadonlyArray<string> | null): boolean {
  const left = a ?? [];
  const right = b ?? [];
  if (left.length !== right.length) return false;
  for (let i = 0; i < left.length; i += 1) {
    if (left[i] !== right[i]) return false;
  }
  return true;
}

/**
 * Locate the exact persisted backend chat message ID created by `POST /chat`
 * by inspecting newly persisted rows in `GET /chat/history`.
 *
 * Fail-closed identity guarantee:
 * - Requires an exact match on question, question_type, period, currency, answer,
 *   abstained flag, evidence_ids, and missing list.
 * - Returns an ID ONLY when exactly ONE newly persisted row matches (`matches.length === 1`).
 * - Returns `null` if zero rows match (delayed/missing persistence) OR if multiple identical
 *   new rows match concurrently (ambiguous identity). Never invents IDs and never guesses.
 */
export function findPersistedChatTurnId(
  previousIds: ReadonlySet<string>,
  updatedHistory: CFOAgentChatHistoryItem[],
  payload: CFOAgentChatRequest,
  reply: ChatResponse
): string | null {
  const cleanQuestion = payload.question.trim();
  const cleanCurrency = payload.currency.trim().toUpperCase();

  const matches = updatedHistory.filter(
    (item) =>
      Boolean(item.id) &&
      !previousIds.has(item.id) &&
      item.question.trim() === cleanQuestion &&
      item.question_type === reply.question_type &&
      item.period_start === payload.start_date &&
      item.period_end === payload.end_date &&
      item.currency.trim().toUpperCase() === cleanCurrency &&
      item.answer === reply.answer &&
      item.abstained === reply.abstained &&
      stringArraysEqual(item.evidence_ids, reply.evidence_ids) &&
      stringArraysEqual(item.missing, reply.missing)
  );

  return matches.length === 1 ? matches[0].id : null;
}

export function resultTypeBadgeVariant(
  resultType: CFOAgentDisplayClassification
): "info" | "warning" | "demo" | "neutral" {
  if (resultType === "simulated") return "demo";
  if (resultType === "estimated") return "warning";
  if (resultType === "unclassified") return "neutral";
  return "info";
}

export function resultTypeLabel(resultType: CFOAgentDisplayClassification): string {
  if (resultType === "simulated") return "SIMULATED";
  if (resultType === "estimated") return "ESTIMATED";
  if (resultType === "unclassified") return "UNCLASSIFIED";
  return "ACTUAL";
}

export interface WaterfallChartDatum {
  label: string;
  /** Exact [lowK, highK] interval in thousands for single-Bar Recharts rendering (supports negative values & zero crossings). */
  range: [number, number];
  startK: number;
  endK: number;
  base: number;
  bar: number;
  kind: "total" | "up" | "down";
  rawValue: number;
  valueK: number;
  type: "start" | "delta" | "end";
  evidence_id: string | null;
}

export function buildWaterfallChartData(items: WaterfallItem[]): WaterfallChartDatum[] {
  let running = 0;
  return items.map((it) => {
    const rawValue = Number(it.value);
    const safeRaw = Number.isFinite(rawValue) ? rawValue : 0;
    const v = safeRaw / 1000;
    if (it.type === "start" || it.type === "end") {
      running = v;
      return {
        label: it.label,
        range: [Math.min(0, v), Math.max(0, v)],
        startK: 0,
        endK: v,
        base: Math.min(0, v),
        bar: Math.abs(v),
        kind: "total" as const,
        rawValue: safeRaw,
        valueK: v,
        type: it.type,
        evidence_id: it.evidence_id,
      };
    }
    const start = running;
    running += v;
    const low = Math.min(start, running);
    const high = Math.max(start, running);
    return {
      label: it.label,
      range: [low, high],
      startK: start,
      endK: running,
      base: low,
      bar: Math.abs(v),
      kind: v >= 0 ? ("up" as const) : ("down" as const),
      rawValue: safeRaw,
      valueK: v,
      type: it.type,
      evidence_id: it.evidence_id,
    };
  });
}

export type ParetoMetric = "expenses" | "revenue";
export type ParetoDimension = "category" | "department" | "vendor" | "customer";

export const PARETO_DIMENSIONS_BY_METRIC: Readonly<
  Record<ParetoMetric, ReadonlyArray<{ value: ParetoDimension; label: string }>>
> = {
  expenses: [
    { value: "category", label: "Category" },
    { value: "department", label: "Department" },
    { value: "vendor", label: "Vendor" },
  ],
  revenue: [
    { value: "category", label: "Category" },
    { value: "department", label: "Department" },
    { value: "customer", label: "Customer" },
  ],
};

export function getValidParetoDimensions(
  metric: ParetoMetric
): ReadonlyArray<{ value: ParetoDimension; label: string }> {
  return PARETO_DIMENSIONS_BY_METRIC[metric];
}

export function normalizeParetoDimension(
  metric: ParetoMetric,
  dimension: ParetoDimension
): ParetoDimension {
  const allowed = PARETO_DIMENSIONS_BY_METRIC[metric];
  if (allowed.some((opt) => opt.value === dimension)) {
    return dimension;
  }
  return allowed[0].value;
}

export interface ForecastChartPoint {
  period: string;
  actual: number | null;
  forecast: number | null;
  ci80_low: number | null;
  ci80_high: number | null;
  /** Exact [low, high] band tuple for Recharts ranged Area rendering (never [0, high]). */
  ci80_band: [number, number] | null;
}

function parseFiniteNumber(value: unknown): number | null {
  if (value === null || value === undefined || value === "") return null;
  const n = typeof value === "number" ? value : Number(String(value).replace(/,/g, "").trim());
  return Number.isFinite(n) ? n : null;
}

export function buildForecastChartData(
  rawHistory: unknown,
  rawForecasts: unknown
): ForecastChartPoint[] {
  const history: ForecastChartPoint[] = Array.isArray(rawHistory)
    ? (rawHistory as Array<{ period: string; value: string | number }>).map((h) => ({
        period: String(h.period),
        actual: parseFiniteNumber(h.value),
        forecast: null,
        ci80_low: null,
        ci80_high: null,
        ci80_band: null,
      }))
    : [];

  const forecasts: ForecastChartPoint[] = Array.isArray(rawForecasts)
    ? (
        rawForecasts as Array<{
          period: string;
          forecast: string | number;
          ci80_low: string | number;
          ci80_high: string | number;
        }>
      ).map((f) => {
        const forecastVal = parseFiniteNumber(f.forecast);
        const lowVal = parseFiniteNumber(f.ci80_low);
        const highVal = parseFiniteNumber(f.ci80_high);
        const band: [number, number] | null =
          lowVal !== null && highVal !== null
            ? [Math.min(lowVal, highVal), Math.max(lowVal, highVal)]
            : null;
        return {
          period: String(f.period),
          actual: null,
          forecast: forecastVal,
          ci80_low: lowVal,
          ci80_high: highVal,
          ci80_band: band,
        };
      })
    : [];

  return [...history, ...forecasts];
}

export interface MonteCarloHistogramBin {
  range: string;
  binStart: number;
  binEnd: number;
  count: number;
  containsTarget: boolean;
}

export interface MonteCarloHistogramModel {
  bins: MonteCarloHistogramBin[];
  targetValue: number | null;
  targetBinLabel: string | null;
  targetPosition: "in_range" | "below_min" | "above_max" | null;
}

function formatCompactK(val: number): string {
  const k = val / 1000;
  return `${Math.abs(k) < 10 && !Number.isInteger(k) ? k.toFixed(1) : k.toFixed(0)}k`;
}

/**
 * Transform backend Monte Carlo `histogram` and optional `target` into chart bins.
 * Never fabricates a target if the backend omits `data.target`.
 */
export function buildMonteCarloHistogramData(
  rawHistogram: unknown,
  rawTarget: unknown
): MonteCarloHistogramModel {
  const targetValue = parseFiniteNumber(rawTarget);
  const rows = Array.isArray(rawHistogram)
    ? (rawHistogram as Array<{ bin_start: string | number; bin_end: string | number; count: number }>)
    : [];

  const parsed = rows
    .map((b) => {
      const binStart = parseFiniteNumber(b.bin_start);
      const binEnd = parseFiniteNumber(b.bin_end);
      const count = Number.isFinite(Number(b.count)) ? Number(b.count) : 0;
      if (binStart === null || binEnd === null) return null;
      return {
        range: `${formatCompactK(binStart)}–${formatCompactK(binEnd)}`,
        binStart,
        binEnd,
        count,
      };
    })
    .filter((b): b is { range: string; binStart: number; binEnd: number; count: number } => b !== null);

  let targetBinLabel: string | null = null;
  let targetPosition: "in_range" | "below_min" | "above_max" | null = null;

  if (targetValue !== null && parsed.length > 0) {
    const firstStart = parsed[0].binStart;
    const lastEnd = parsed[parsed.length - 1].binEnd;
    if (targetValue < firstStart) {
      targetPosition = "below_min";
    } else if (targetValue > lastEnd) {
      targetPosition = "above_max";
    } else {
      targetPosition = "in_range";
      for (let i = 0; i < parsed.length; i += 1) {
        const bin = parsed[i];
        const isLast = i === parsed.length - 1;
        if (targetValue >= bin.binStart && (isLast ? targetValue <= bin.binEnd : targetValue < bin.binEnd)) {
          targetBinLabel = bin.range;
          break;
        }
      }
      if (!targetBinLabel) {
        targetBinLabel = parsed[parsed.length - 1].range;
      }
    }
  }

  const bins: MonteCarloHistogramBin[] = parsed.map((b) => ({
    ...b,
    containsTarget: targetBinLabel !== null && b.range === targetBinLabel,
  }));

  return {
    bins,
    targetValue,
    targetBinLabel,
    targetPosition,
  };
}

export function validateDateWindow(startDate: string, endDate: string): string | null {
  if (!startDate || !endDate) {
    return "Both start date and end date are required.";
  }
  const s = new Date(`${startDate}T00:00:00Z`);
  const e = new Date(`${endDate}T00:00:00Z`);
  if (Number.isNaN(s.getTime()) || Number.isNaN(e.getTime())) {
    return "Invalid date format.";
  }
  if (e < s) {
    return "End date must be on or after start date.";
  }
  const diffDays = Math.round((e.getTime() - s.getTime()) / (1000 * 60 * 60 * 24));
  if (diffDays > 366) {
    return "Reporting window cannot exceed 366 days.";
  }
  return null;
}

export function sanitizeScenarioPayload<T extends Record<string, unknown>>(
  raw: T
): Record<string, unknown> {
  const clean: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(raw)) {
    if (key === "company_id") continue;
    if (value === undefined || value === null || value === "") continue;
    if (typeof value === "number" && !Number.isFinite(value)) continue;
    clean[key] = value;
  }
  return clean;
}

export function runStatusBadgeVariant(
  status: CFOAgentRunStatus
): "neutral" | "info" | "success" | "danger" | "warning" {
  switch (status) {
    case "completed":
      return "success";
    case "running":
      return "info";
    case "queued":
      return "warning";
    case "failed":
      return "danger";
    case "cancelled":
    default:
      return "neutral";
  }
}

export function severityBadgeVariant(
  severity: string
): "neutral" | "info" | "success" | "danger" | "warning" {
  const s = severity.toLowerCase();
  if (s === "critical" || s === "high") return "danger";
  if (s === "medium") return "warning";
  if (s === "low" || s === "info") return "info";
  return "neutral";
}

export function approvalStatusBadgeVariant(
  status: string
): "warning" | "success" | "danger" | "neutral" {
  if (status === "approved") return "success";
  if (status === "rejected") return "danger";
  if (status === "pending") return "warning";
  return "neutral";
}
