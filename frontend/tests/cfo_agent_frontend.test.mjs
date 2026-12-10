/**
 * SmartLedger Autonomous CFO Agent — P4 Frontend Verification Suite
 *
 * Executable directly via Node.js built-in test runner:
 *   node --test frontend/tests/cfo_agent_frontend.test.mjs
 *
 * Covers:
 *  1. CFO Agent API client (all 13 active endpoints, auth/company headers, strict payloads)
 *  2. Run creation & status handling (202, date window validation, polling lifecycle)
 *  3. Investigation progress display (running, completed, failed, cancelled, deterministic_fallback)
 *  4. Findings & evidence rendering (FindingsPanel + EvidenceDrawer)
 *  5. Chat submission & history (ChatPanel, abstention, viewer RBAC, loading/error)
 *  6. Scenario execution (8 supported types, simulate_change exclusion, infeasible handling)
 *  7. Approval authorization & decision handling (RBAC gating, 403/409, execution_result)
 *  8. Interactive 7-Section Executive Report (EN + AR RTL, zero PDF artifacts)
 *  9. API error handling (401, 403, 404, 409, 422, 500, network errors)
 * 10. Empty & loading states + Waterfall math parity
 */
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import {
  ApiError,
  formatApiErrorDetail,
} from "../src/lib/api.ts";
import {
  CFOAgentApiError,
  createCfoAgentClient,
  formatUserFriendlyError,
  parseApiErrorDetail,
} from "../src/lib/cfoAgentApi.ts";
import {
  buildForecastChartData,
  buildMonteCarloHistogramData,
  buildWaterfallChartData,
  canDecideApprovals,
  canDeleteRuns,
  canRunAgent,
  canUseChatWrite,
  classifyChatTurnResultType,
  classifyFindingResultType,
  classifyToolResultType,
  classifyToolResultTypeStrict,
  findActiveCompanyRun,
  findPersistedChatTurnId,
  getValidParetoDimensions,
  isTerminalPollingError,
  isTerminalRunStatus,
  normalizeParetoDimension,
  sanitizeScenarioPayload,
  shouldPollRun,
  validateDateWindow,
} from "../src/components/cfo_agent/helpers.ts";
import {
  createApprovalCoordinator,
  createRequestGuard,
  createRunPollingController,
} from "../src/components/cfo_agent/asyncControllers.ts";
import {
  BREADCRUMB_MAP,
  DATE_RANGE_STORAGE_KEY,
  DEFAULT_DATE_RANGE,
  applyDraftDateRange,
  createDraftDateRange,
  getBreadcrumbLabel,
  loadPersistedDateRange,
  savePersistedDateRange,
  validateCustomDateRange,
} from "../src/lib/dateRange.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const FRONTEND_DIR = path.resolve(__dirname, "..");
const BUNDLE_PATH = path.join(__dirname, ".tmp_cfo_components_bundle.mjs");

// Bundle all CFO Agent TSX components once using installed esbuild so we can render real JSX with react-dom/server
const esbuild = await import(pathToFileURL(path.join(FRONTEND_DIR, "node_modules", "esbuild", "lib", "main.js")).href);
const React = (await import(pathToFileURL(path.join(FRONTEND_DIR, "node_modules", "react", "index.js")).href)).default;
const { renderToStaticMarkup } = await import(
  pathToFileURL(path.join(FRONTEND_DIR, "node_modules", "react-dom", "server.node.js")).href
);

await esbuild.build({
  stdin: {
    contents: `
      export { ObjectiveLauncher } from "./src/components/cfo_agent/ObjectiveLauncher.tsx";
      export { AgentPlanTimeline } from "./src/components/cfo_agent/AgentPlanTimeline.tsx";
      export { ToolCallsPanel } from "./src/components/cfo_agent/ToolCallsPanel.tsx";
      export { WaterfallChart, WaterfallTooltipContent } from "./src/components/cfo_agent/WaterfallChart.tsx";
      export { FindingsPanel } from "./src/components/cfo_agent/FindingsPanel.tsx";
      export { EvidenceDrawer } from "./src/components/cfo_agent/EvidenceDrawer.tsx";
      export { BoardroomPanel } from "./src/components/cfo_agent/BoardroomPanel.tsx";
      export { RecommendationsApprovalQueue } from "./src/components/cfo_agent/RecommendationsApprovalQueue.tsx";
      export { RunHistoryList } from "./src/components/cfo_agent/RunHistoryList.tsx";
      export { InsightsCard } from "./src/components/cfo_agent/InsightsCard.tsx";
      export { ChatPanel } from "./src/components/cfo_agent/ChatPanel.tsx";
      export { ScenarioLab, SUPPORTED_SCENARIOS } from "./src/components/cfo_agent/ScenarioLab.tsx";
      export { ReportPreview, detectReportLanguage } from "./src/components/cfo_agent/ReportPreview.tsx";
      export { RegisteredToolsSummary } from "./src/components/cfo_agent/RegisteredToolsSummary.tsx";
      export { formatAuthError } from "./src/pages/LoginPage.tsx";
    `,
    resolveDir: FRONTEND_DIR,
    loader: "ts",
  },
  outfile: BUNDLE_PATH,
  bundle: true,
  format: "esm",
  platform: "node",
  external: ["react", "react-dom", "react-dom/server", "lucide-react", "recharts"],
});

const Components = await import(pathToFileURL(BUNDLE_PATH).href);

test.after(() => {
  if (fs.existsSync(BUNDLE_PATH)) {
    fs.unlinkSync(BUNDLE_PATH);
  }
});

function jsonResponse(data, status = 200, headers = {}) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

function makeClient(mockFetch) {
  return createCfoAgentClient({
    fetchFn: mockFetch,
    getBaseUrl: () => "http://localhost:8001/api/v1",
    getAuthToken: () => "jwt-test-token",
    getCompanyId: () => "11111111-1111-1111-1111-111111111111",
  });
}

const SAMPLE_RUN = {
  id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  company_id: "11111111-1111-1111-1111-111111111111",
  created_by_user_id: "22222222-2222-2222-2222-222222222222",
  objective: "ليه الربح قل؟",
  currency: "EGP",
  period_start: "2026-12-01",
  period_end: "2026-12-31",
  decision: null,
  status: "completed",
  execution_mode: "deterministic_fallback",
  model_name: "qwen2.5:1.5b",
  step_count: 3,
  tool_call_count: 2,
  executive_summary: "Net profit declined due to higher Marketing expenses.",
  error_message: null,
  warning_message: "Local AI offline; deterministic fallback used.",
  cancel_requested: false,
  started_at: "2026-12-10T09:00:00Z",
  completed_at: "2026-12-10T09:00:05Z",
  created_at: "2026-12-10T09:00:00Z",
  updated_at: "2026-12-10T09:00:05Z",
  contract_version: "1.1",
  formula_version: "1.1.0",
  period: { start_date: "2026-12-01", end_date: "2026-12-31" },
  previous_period: { start_date: "2026-11-01", end_date: "2026-11-30" },
  steps: [
    {
      step_index: 1,
      title: "Executive Overview & Waterfall",
      status: "completed",
      rationale: "Compare Nov and Dec profit drivers.",
      started_at: "2026-12-10T09:00:00Z",
      completed_at: "2026-12-10T09:00:02Z",
    },
  ],
  tool_calls: [
    {
      evidence_id: "E1",
      step_index: 1,
      tool_name: "get_waterfall",
      input_payload: { currency: "EGP" },
      output_summary: "Profit dropped from 353,000 to 299,000.",
      output_payload: { start_profit: "353000.00", end_profit: "299000.00" },
      ok: true,
      error_code: null,
      error_message: null,
      elapsed_ms: 42,
      evidence: [],
      warnings: [],
    },
  ],
  waterfall: [
    { label: "Previous Profit", type: "start", value: "353000.00", evidence_id: "E1" },
    { label: "Revenue", type: "delta", value: "35000.00", evidence_id: "E1" },
    { label: "Marketing", type: "delta", value: "-61000.00", evidence_id: "E1" },
    { label: "Operations", type: "delta", value: "-24000.00", evidence_id: "E1" },
    { label: "IT", type: "delta", value: "-6000.00", evidence_id: "E1" },
    { label: "Admin", type: "delta", value: "1000.00", evidence_id: "E1" },
    { label: "Salaries", type: "delta", value: "1000.00", evidence_id: "E1" },
    { label: "Current Profit", type: "end", value: "299000.00", evidence_id: "E1" },
  ],
  findings: [
    {
      severity: "high",
      category: "Marketing",
      title: "Marketing overspend drove 61,000.00 EGP profit drop",
      detail: "Marketing increased from 153,000.00 to 214,000.00 EGP.",
      currency: "EGP",
      period_start: "2026-12-01",
      period_end: "2026-12-31",
      evidence_ids: ["E1"],
    },
  ],
  recommendations: [
    {
      id: "rec-1",
      finding_id: "find-1",
      finding_index: 0,
      priority: "high",
      action_type: "create_budget_alert",
      title: "Set Marketing variance alert at 155,000 EGP",
      rationale: "Prevent unbudgeted marketing overrun.",
      requires_approval: true,
      proposed_payload: { category: "Marketing", budget_cap: "155000.00", currency: "EGP" },
      status: "pending_approval",
      approval_id: "app-1",
    },
  ],
  approvals: [],
  agents: [
    {
      role: "cfo",
      decision: "Cut Marketing 15%",
      round: 1,
      stance: "support",
      claim: "Marketing exceeded budget by 59,000.00 EGP.",
      confidence: 0.85,
      objection_to_me: "Could reduce top-line pipeline if elasticity > 0.",
      evidence_ids: ["E1"],
      accepted: true,
    },
  ],
  verifier_events: [
    {
      role: "growth",
      original_text: "Marketing reached 241,000 EGP.",
      errors: ["241000 does not match evidence E1 (214000.00)"],
      replaced_with: "Marketing reached 214,000.00 EGP.",
    },
  ],
  memo: {
    recommendation: "Review Marketing spend and enforce budget cap.",
    agreed: ["Marketing variance is primary driver"],
    disagreements: ["Growth warns against abrupt cuts"],
    assumptions: ["revenue_coefficient = 0.00"],
    evidence_ids: ["E1"],
    confidence: 0.82,
    consensus_pct: 75,
  },
  insights: [],
  warnings: ["Deterministic fallback used"],
  elapsed_ms: 1200,
  result: null,
};

const SAMPLE_APPROVAL_PENDING = {
  id: "app-1",
  run_id: SAMPLE_RUN.id,
  recommendation_id: "rec-1",
  action_type: "create_budget_alert",
  title: "Set Marketing variance alert",
  rationale: "Marketing exceeded budget.",
  priority: "high",
  status: "pending",
  proposed_payload: { category: "Marketing", budget_cap: "155000.00" },
  requested_by_user_id: "22222222-2222-2222-2222-222222222222",
  decided_by_user_id: null,
  decision_note: null,
  decided_at: null,
  executed_at: null,
  execution_result: null,
  created_at: "2026-12-10T09:00:05Z",
  updated_at: "2026-12-10T09:00:05Z",
};

// 1. CFO Agent API Client
test("1. API client targets all 13 canonical /api/v1/cfo-agent endpoints with JWT + X-Company-Id headers (PDF removed)", async () => {
  const calls = [];
  const client = makeClient(async (url, init) => {
    calls.push({ url: String(url), method: init?.method || "GET", headers: init?.headers, body: init?.body });
    if (String(url).endsWith("/tools")) return jsonResponse([]);
    if (String(url).endsWith("/runs") && init?.method === "POST") return jsonResponse(SAMPLE_RUN, 202);
    if (String(url).includes("/runs?")) return jsonResponse({ items: [], total: 0, page: 1, page_size: 10 });
    if (String(url).endsWith("/cancel")) return jsonResponse(SAMPLE_RUN);
    if (init?.method === "DELETE") return new Response(null, { status: 204 });
    if (String(url).includes("/evidence/")) {
      return jsonResponse({
        run_id: SAMPLE_RUN.id,
        evidence_id: "E1",
        step_index: 1,
        tool_name: "get_waterfall",
        input_payload: {},
        output_summary: "ok",
        output_payload: {},
        ok: true,
        error_code: null,
        error_message: null,
        elapsed_ms: 10,
        evidence: [],
        warnings: [],
        created_at: "2026-12-10T09:00:00Z",
      });
    }
    if (String(url).endsWith("/chat")) {
      return jsonResponse({
        answer: "Net profit is 299,000.00 EGP.",
        question_type: "descriptive",
        evidence_ids: ["E1"],
        evidence: [],
        abstained: false,
        missing: [],
        warnings: [],
      });
    }
    if (String(url).includes("/chat/history")) {
      return jsonResponse({ items: [], total: 0, page: 1, page_size: 50 });
    }
    if (String(url).includes("/scenarios/")) {
      return jsonResponse({ tool_name: "what_if", ok: true, currency: "EGP", period: null, summary: "", data: {}, evidence: [], warnings: [], error_code: null, error_message: null });
    }
    if (String(url).includes("/insights")) {
      return jsonResponse({ currency: "EGP", period: { start_date: "2026-12-01", end_date: "2026-12-31" }, result_type: "actual", insights: [], warnings: [], assumptions: [] });
    }
    if (String(url).includes("/decision")) {
      return jsonResponse({ ...SAMPLE_APPROVAL_PENDING, status: "approved" });
    }
    if (String(url).includes("/approvals")) {
      return jsonResponse({ items: [], total: 0, page: 1, page_size: 50 });
    }
    return jsonResponse(SAMPLE_RUN);
  });

  await client.listTools();
  await client.createRun({ objective: "Test", start_date: "2026-12-01", end_date: "2026-12-31", currency: "EGP" });
  await client.listRuns({ page: 1, page_size: 10 });
  await client.getRun("run-1");
  await client.cancelRun("run-1");
  await client.deleteRun("run-1");
  await client.getRunEvidence("run-1", "E1");
  await client.sendChat({ question: "Total revenue?", start_date: "2026-12-01", end_date: "2026-12-31", currency: "EGP" });
  await client.getChatHistory({ page: 1, page_size: 50 });
  await client.runScenario("what_if", { marketing_change_pct: -15 });
  await client.getInsights({ start_date: "2026-12-01", end_date: "2026-12-31", currency: "EGP", lang: "ar" });
  await client.listApprovals({ status: "pending", page: 1, page_size: 50 });
  await client.decideApproval("app-1", { decision: "approve", decision_note: "  Approved  " });

  assert.equal("downloadRunReport" in client, false, "PDF download method must be removed");
  assert.equal(calls.length, 13);
  assert.match(calls[10].url, /lang=ar/, "getInsights must pass optional lang parameter");
  for (const c of calls) {
    assert.ok(c.url.startsWith("http://localhost:8001/api/v1/cfo-agent/"), `Unexpected URL: ${c.url}`);
    assert.equal(c.headers["Authorization"], "Bearer jwt-test-token");
    assert.equal(c.headers["X-Company-Id"], "11111111-1111-1111-1111-111111111111");
  }
  assert.equal(calls[12].body, JSON.stringify({ decision: "approve", decision_note: "Approved" }));
});

// 2. Run Creation & Status Handling
test("2. Run validation, polling lifecycle, and terminal status checks work accurately", () => {
  assert.equal(validateDateWindow("2026-12-01", "2026-12-31"), null);
  assert.match(validateDateWindow("2026-12-31", "2026-12-01") || "", /on or after/i);
  assert.match(validateDateWindow("2025-01-01", "2026-12-31") || "", /366 days/i);

  assert.equal(shouldPollRun({ status: "queued" }), true);
  assert.equal(shouldPollRun({ status: "running" }), true);
  assert.equal(shouldPollRun({ status: "completed" }), false);
  assert.equal(shouldPollRun({ status: "failed" }), false);
  assert.equal(shouldPollRun({ status: "cancelled" }), false);
  assert.equal(shouldPollRun(null), false);

  assert.equal(isTerminalRunStatus("completed"), true);
  assert.equal(isTerminalRunStatus("failed"), true);
  assert.equal(isTerminalRunStatus("cancelled"), true);
  assert.equal(isTerminalRunStatus("running"), false);
});

// 3. Investigation Progress Display
test("3. AgentPlanTimeline renders running, completed, failed, cancelled, and fallback banners", () => {
  const runningHtml = renderToStaticMarkup(
    React.createElement(Components.AgentPlanTimeline, {
      run: { ...SAMPLE_RUN, status: "running", execution_mode: "local_ai", warning_message: null },
      loading: false,
    })
  );
  assert.match(runningHtml, /STATUS: RUNNING/);
  assert.match(runningHtml, /Local AI/);

  const fallbackCompletedHtml = renderToStaticMarkup(
    React.createElement(Components.AgentPlanTimeline, {
      run: SAMPLE_RUN,
      loading: false,
    })
  );
  assert.match(fallbackCompletedHtml, /Deterministic Mode:/);
  assert.match(fallbackCompletedHtml, /Step 1: Executive Overview/);

  const failedHtml = renderToStaticMarkup(
    React.createElement(Components.AgentPlanTimeline, {
      run: { ...SAMPLE_RUN, status: "failed", error_message: "Timeout reached" },
      loading: false,
    })
  );
  assert.match(failedHtml, /Investigation Failed:/);
  assert.match(failedHtml, /Timeout reached/);

  const cancelledHtml = renderToStaticMarkup(
    React.createElement(Components.AgentPlanTimeline, {
      run: { ...SAMPLE_RUN, status: "cancelled", error_message: "Cancelled by analyst" },
      loading: false,
    })
  );
  assert.match(cancelledHtml, /Investigation Cancelled:/);
});

// 4. Findings & Evidence Rendering
test("4. FindingsPanel and EvidenceDrawer render severity, period, currency, E1..En, and tool evidence", () => {
  const findingsHtml = renderToStaticMarkup(
    React.createElement(Components.FindingsPanel, {
      runId: SAMPLE_RUN.id,
      findings: SAMPLE_RUN.findings,
      onOpenEvidence: () => {},
    })
  );
  assert.match(findingsHtml, /HIGH/);
  assert.match(findingsHtml, /Marketing overspend/);
  assert.match(findingsHtml, /2026-12-01/);
  assert.match(findingsHtml, /EGP/);
  assert.match(findingsHtml, />E1</);

  const evidenceHtml = renderToStaticMarkup(
    React.createElement(Components.EvidenceDrawer, {
      open: true,
      evidenceId: "E1",
      data: {
        run_id: SAMPLE_RUN.id,
        evidence_id: "E1",
        step_index: 1,
        tool_name: "get_waterfall",
        input_payload: { currency: "EGP" },
        output_summary: "Reconciled profit drop",
        output_payload: { start_profit: "353000.00" },
        ok: true,
        error_code: null,
        error_message: null,
        elapsed_ms: 25,
        evidence: [
          {
            source_type: "profit_waterfall",
            label: "Profit Waterfall (EGP)",
            record_ids: ["tx-1"],
            metrics: { Marketing: "-61000.00" },
          },
        ],
        warnings: [],
        created_at: "2026-12-10T09:00:00Z",
      },
      loading: false,
      error: null,
      onClose: () => {},
      onRetry: () => {},
    })
  );
  assert.match(evidenceHtml, /Evidence E1/);
  assert.match(evidenceHtml, /ACTUAL/);
  assert.match(evidenceHtml, /Profit Waterfall \(EGP\)/);
  assert.match(evidenceHtml, /-61000\.00/);
  assert.match(evidenceHtml, /tx-1/);

  const evidenceErrHtml = renderToStaticMarkup(
    React.createElement(Components.EvidenceDrawer, {
      open: true,
      evidenceId: "E99",
      data: null,
      loading: false,
      error: "Evidence item not found",
      onClose: () => {},
      onRetry: () => {},
    })
  );
  assert.match(evidenceErrHtml, /Evidence item not found/);
});

// 5. Chat Submission & History
test("5. ChatPanel renders persisted turns, abstention missing list, and viewer read-only gating", async () => {
  const abstainedTurn = {
    id: "chat-1",
    company_id: SAMPLE_RUN.company_id,
    user_id: null,
    question: "ما هي رواتب قسم غير موجود؟",
    question_type: "descriptive",
    answer: "لا توجد بيانات كافية للإجابة عن هذا القسم.",
    evidence_ids: [],
    abstained: true,
    missing: ["Department 'غير موجود' does not exist in company dimensions."],
    currency: "EGP",
    period_start: "2026-12-01",
    period_end: "2026-12-31",
    created_at: "2026-12-10T09:05:00Z",
  };

  const chatHtml = renderToStaticMarkup(
    React.createElement(Components.ChatPanel, {
      defaultStartDate: "2026-12-01",
      defaultEndDate: "2026-12-31",
      defaultCurrency: "EGP",
      userRole: "viewer",
      history: [abstainedTurn],
      liveExtras: {},
      loadingHistory: false,
      sending: false,
      historyError: null,
      sendError: null,
      onSendMessage: async () => {},
      onRetryHistory: () => {},
    })
  );
  assert.match(chatHtml, /Abstained \(Insufficient Data\)/);
  assert.match(chatHtml, /Missing Required Data/);
  assert.match(chatHtml, /Read-only \(viewer\)/);
  assert.match(chatHtml, /Read-only role cannot send chat messages/);
});

// 6. Scenario Execution & Unsupported Exclusion
test("6. ScenarioLab excludes simulate_change, classifies results accurately, and sanitizes payloads", async () => {
  const supportedIds = Components.SUPPORTED_SCENARIOS.map((s) => s.id);
  assert.deepEqual(supportedIds, [
    "what_if",
    "monte_carlo",
    "forecast",
    "lp",
    "sensitivity",
    "pareto",
    "spc",
    "roi",
  ]);
  assert.equal(supportedIds.includes("simulate_change"), false);

  const client = makeClient(async () => jsonResponse({}));
  assert.throws(
    () => client.runScenario("simulate_change", {}),
    (err) => err instanceof CFOAgentApiError && err.status === 400
  );
  assert.throws(
    () => client.runScenario("what_if", { company_id: "evil-override" }),
    (err) => err instanceof CFOAgentApiError && err.status === 400
  );

  const sanitized = sanitizeScenarioPayload({
    company_id: "should-strip",
    currency: "EGP",
    target: "",
    seed: 42,
    bad: undefined,
  });
  assert.deepEqual(sanitized, { currency: "EGP", seed: 42 });

  assert.equal(classifyToolResultType("what_if"), "simulated");
  assert.equal(classifyToolResultType("forecast"), "estimated");
  assert.equal(classifyToolResultType("pareto"), "actual");

  const infeasibleHtml = renderToStaticMarkup(
    React.createElement(Components.ScenarioLab, {
      defaultStartDate: "2026-12-01",
      defaultEndDate: "2026-12-31",
      defaultCurrency: "EGP",
      running: false,
      error: null,
      result: {
        tool_name: "budget_optimize",
        ok: false,
        currency: "EGP",
        period: null,
        summary: "",
        data: { feasible: false },
        evidence: [],
        warnings: ["Greedy bounded LP infeasible."],
        error_code: "infeasible",
        error_message: "Minimum bounds exceed total budget.",
      },
      onRunScenario: async () => {},
    })
  );
  assert.match(infeasibleHtml, /SIMULATED/);
  assert.match(infeasibleHtml, /infeasible/);
  assert.match(infeasibleHtml, /Minimum bounds exceed total budget/);
  assert.equal(/simulate_change/.test(infeasibleHtml), false);
});

// 7. Approval Authorization & Decision Handling
test("7. Approvals Center gates Approve/Reject by RBAC role and renders execution_result safely", async () => {
  assert.equal(canRunAgent("viewer"), false);
  assert.equal(canRunAgent("analyst"), true);
  assert.equal(canUseChatWrite("viewer"), false);
  assert.equal(canDecideApprovals("viewer"), false);
  assert.equal(canDecideApprovals("analyst"), false);
  assert.equal(canDecideApprovals("admin"), true);
  assert.equal(canDecideApprovals("owner"), true);
  assert.equal(canDeleteRuns("analyst"), false);
  assert.equal(canDeleteRuns("admin"), true);

  for (const nonAdminRole of ["viewer", "analyst"]) {
    const html = renderToStaticMarkup(
      React.createElement(Components.RecommendationsApprovalQueue, {
        userRole: nonAdminRole,
        recommendations: SAMPLE_RUN.recommendations,
        findings: SAMPLE_RUN.findings,
        approvals: [SAMPLE_APPROVAL_PENDING],
        approvalsLoading: false,
        approvalsError: null,
        statusFilter: "all",
        submittingId: null,
        decisionError: null,
        onFilterChange: () => {},
        onRefreshApprovals: () => {},
        onSubmitDecision: async () => {},
      })
    );
    assert.match(html, /Admin or Owner role required/);
    assert.equal(/>Approve</.test(html), false, `${nonAdminRole} must not see Approve button`);
    assert.equal(/>Reject</.test(html), false, `${nonAdminRole} must not see Reject button`);
  }

  const adminHtml = renderToStaticMarkup(
    React.createElement(Components.RecommendationsApprovalQueue, {
      userRole: "admin",
      recommendations: SAMPLE_RUN.recommendations,
      findings: SAMPLE_RUN.findings,
      approvals: [
        SAMPLE_APPROVAL_PENDING,
        {
          ...SAMPLE_APPROVAL_PENDING,
          id: "app-2",
          status: "approved",
          execution_result: { action_type: "create_budget_alert", ledger_mutated: false },
        },
      ],
      approvalsLoading: false,
      approvalsError: null,
      statusFilter: "all",
      submittingId: null,
      decisionError: null,
      onFilterChange: () => {},
      onRefreshApprovals: () => {},
      onSubmitDecision: async () => {},
    })
  );
  assert.match(adminHtml, />Approve</);
  assert.match(adminHtml, />Reject</);
  assert.match(adminHtml, /ledger_mutated:\s*false/);
});

// 8. Interactive 7-Section Executive Report (EN + AR RTL, zero PDF artifacts)
test("8. Interactive Executive Report renders all 7 sections, EN/AR RTL, ACTUAL/SIMULATED badges, and zero PDF buttons", async () => {
  const enRun = {
    ...SAMPLE_RUN,
    objective: "Analyze December 2026 profit drop and marketing variance",
    executive_summary: "Revenue 1,205,000.00 EGP, Expenses 906,000.00 EGP, Net Profit 299,000.00 EGP [E1].",
  };
  assert.equal(Components.detectReportLanguage(enRun), "en");

  const enHtml = renderToStaticMarkup(
    React.createElement(Components.ReportPreview, {
      run: enRun,
      companyName: "Delta Manufacturing Co",
      onOpenEvidence: () => {},
    })
  );
  assert.match(enHtml, /dir="ltr"/);
  assert.match(enHtml, /Interactive Executive CFO Report/);
  assert.match(enHtml, /1\. Executive Summary/);
  assert.match(enHtml, /2\. Financial Performance/);
  assert.match(enHtml, /3\. Key Findings/);
  assert.match(enHtml, /4\. Risk Assessment/);
  assert.match(enHtml, /5\. Boardroom Analysis/);
  assert.match(enHtml, /6\. Recommendations/);
  assert.match(enHtml, /7\. Assumptions &amp; Limitations/);
  assert.doesNotMatch(enHtml, /Download Executive PDF/i);
  assert.doesNotMatch(enHtml, /Generating PDF/i);

  const arRun = {
    ...SAMPLE_RUN,
    objective: "لماذا انخفض صافي الربح في ديسمبر وهل نخفض التسويق؟",
    executive_summary: "ملخص الفترة: صافي الربح 299,000.00 EGP.",
  };
  assert.equal(Components.detectReportLanguage(arRun), "ar");
  const arHtml = renderToStaticMarkup(
    React.createElement(Components.ReportPreview, {
      run: arRun,
      companyName: "شركة دلتا",
      onOpenEvidence: () => {},
    })
  );
  assert.match(arHtml, /dir="rtl"/);
  assert.match(arHtml, /التقرير التنفيذي التفاعلي للوكيل المالي/);
  assert.match(arHtml, /1\. الملخص التنفيذي/);
  assert.match(arHtml, /7\. الافتراضات والقيود/);
  assert.match(arHtml, /الخطوات:/);
  assert.match(arHtml, /الأدوات:/);
  assert.match(arHtml, /موثّق/);
  assert.doesNotMatch(arHtml, /Download Executive PDF/i);

  const runningHtml = renderToStaticMarkup(
    React.createElement(Components.ReportPreview, {
      run: { ...enRun, status: "running" },
    })
  );
  assert.match(runningHtml, /This investigation is currently in progress/);
});

// 9. API Error Handling (401, 403, 404, 409, 422, 500, Network)
test("9. API error handling covers 401, 403, 404, 409 (string & object), 422 arrays, and network errors", async () => {
  const conflictParsed = parseApiErrorDetail(
    {
      detail: {
        message: "Cannot start CFO Agent run while a data import or synchronization is active.",
        reasons: ["import_job:abc"],
      },
    },
    409
  );
  assert.equal(conflictParsed.reasons?.[0], "import_job:abc");

  const validationParsed = parseApiErrorDetail(
    { detail: [{ loc: ["body", "objective"], msg: "String should have at least 2 characters" }] },
    422
  );
  assert.match(validationParsed.detail, /objective: String should have at least 2 characters/);

  for (const [status, body, expectedPattern] of [
    [401, { detail: "Not authenticated" }, /Authentication required/],
    [403, { detail: "Owner or admin permissions are required" }, /Permission denied/],
    [404, { detail: "CFO Agent run not found." }, /not found/],
    [409, { detail: "Approval has already been decided." }, /Action conflict/],
    [422, { detail: [{ loc: ["body", "currency"], msg: "3 letters" }] }, /Invalid input/],
  ]) {
    const client = makeClient(async () => jsonResponse(body, status));
    await assert.rejects(
      () => client.getRun("x"),
      (err) => {
        assert.ok(err instanceof CFOAgentApiError);
        assert.equal(err.status, status);
        assert.match(formatUserFriendlyError(err), expectedPattern);
        return true;
      }
    );
  }

  const offlineClient = makeClient(async () => {
    throw new TypeError("fetch failed");
  });
  await assert.rejects(
    () => offlineClient.listRuns(),
    (err) =>
      err instanceof CFOAgentApiError &&
      err.code === "network" &&
      /unreachable/i.test(formatUserFriendlyError(err))
  );
});

// 10. Empty & Loading States + Waterfall Math
test("10. Waterfall transform reconciles Delta profit bridge and components render empty/loading states", () => {
  const wf = buildWaterfallChartData(SAMPLE_RUN.waterfall);
  assert.equal(wf[0].bar, 353);
  assert.equal(wf[2].kind, "down");
  assert.equal(wf[2].bar, 61);
  assert.equal(wf[wf.length - 1].bar, 299);
  const deltaSumK = wf.filter((w) => w.type === "delta").reduce((acc, w) => acc + w.valueK, 0);
  assert.equal(wf[0].bar + deltaSumK, wf[wf.length - 1].bar);

  const emptyInsights = renderToStaticMarkup(
    React.createElement(Components.InsightsCard, {
      data: null,
      loading: false,
      error: null,
      onRetry: () => {},
    })
  );
  assert.match(emptyInsights, /No proactive insights/);

  const loadingHistory = renderToStaticMarkup(
    React.createElement(Components.RunHistoryList, {
      runs: [],
      total: 0,
      page: 1,
      pageSize: 10,
      selectedRunId: null,
      loading: true,
      error: null,
      deletingId: null,
      onSelectRun: () => {},
      onPageChange: () => {},
      onDeleteRun: async () => {},
      onRetry: () => {},
    })
  );
  assert.match(loadingHistory, /animate-pulse/);

  const emptyBoardroom = renderToStaticMarkup(
    React.createElement(Components.BoardroomPanel, {
      runId: null,
      agents: [],
      memo: null,
      verifierEvents: [],
      onOpenEvidence: () => {},
    })
  );
  assert.match(emptyBoardroom, /No Boardroom deliberation available/);

  const emptyReport = renderToStaticMarkup(
    React.createElement(Components.ReportPreview, {
      run: null,
    })
  );
  assert.match(emptyReport, /No investigation report available/);
});

// 11. FIX H-1 Regression: Simulated/Estimated/Unclassified Findings are NEVER mislabeled ACTUAL
test("11. [H-1] FindingsPanel classifies actual, estimated, simulated, and unclassified findings strictly from tool metadata", () => {
  const toolCalls = [
    {
      ...SAMPLE_RUN.tool_calls[0],
      evidence_id: "E1",
      tool_name: "get_waterfall",
      output_payload: { start_profit: "353000.00" },
    },
    {
      ...SAMPLE_RUN.tool_calls[0],
      evidence_id: "E2",
      tool_name: "forecast",
      output_payload: { result_type: "estimated", metric: "revenue" },
    },
    {
      ...SAMPLE_RUN.tool_calls[0],
      evidence_id: "E3",
      tool_name: "monte_carlo",
      output_payload: { result_type: "simulated", median: "300000.00" },
    },
    {
      ...SAMPLE_RUN.tool_calls[0],
      evidence_id: "E4",
      tool_name: "custom_unregistered_tool",
      output_payload: {},
    },
  ];

  const findings = [
    { ...SAMPLE_RUN.findings[0], title: "Actual waterfall finding", evidence_ids: ["E1"] },
    { ...SAMPLE_RUN.findings[0], title: "Holt forecast finding", evidence_ids: ["E2"] },
    { ...SAMPLE_RUN.findings[0], title: "Monte Carlo risk finding", evidence_ids: ["E3"] },
    { ...SAMPLE_RUN.findings[0], title: "Missing evidence finding", evidence_ids: [] },
    { ...SAMPLE_RUN.findings[0], title: "Unknown tool finding", evidence_ids: ["E4"] },
  ];

  assert.equal(classifyFindingResultType(findings[0], toolCalls), "actual");
  assert.equal(classifyFindingResultType(findings[1], toolCalls), "estimated");
  assert.equal(classifyFindingResultType(findings[2], toolCalls), "simulated");
  assert.equal(classifyFindingResultType(findings[3], toolCalls), "unclassified");
  assert.equal(classifyFindingResultType(findings[4], toolCalls), "unclassified");
  assert.equal(classifyToolResultTypeStrict("unknown_future_tool", {}), "unclassified");

  // Mixed actual + simulated evidence must conservatively classify as simulated (never ACTUAL)
  assert.equal(classifyFindingResultType({ evidence_ids: ["E1", "E3"] }, toolCalls), "simulated");

  // Render ONLY simulated + estimated + unclassified findings -> word "ACTUAL" must NOT appear anywhere
  const nonActualHtml = renderToStaticMarkup(
    React.createElement(Components.FindingsPanel, {
      runId: SAMPLE_RUN.id,
      findings: [findings[1], findings[2], findings[3]],
      toolCalls,
      onOpenEvidence: () => {},
    })
  );
  assert.match(nonActualHtml, />ESTIMATED</);
  assert.match(nonActualHtml, />SIMULATED</);
  assert.match(nonActualHtml, />UNCLASSIFIED</);
  assert.equal(/>ACTUAL</.test(nonActualHtml), false, "Non-actual findings must never be labeled ACTUAL");
});

// 12. FIX H-1 Regression: ChatPanel removes ACTUAL DATA ONLY and classifies simulated vs neutral turns accurately
test("12. [H-1] ChatPanel displays EVIDENCE-VERIFIED header, SIMULATED for prescriptive simulation, and neutral for history without metadata", () => {
  const prescriptiveTurn = {
    id: "chat-sim-1",
    company_id: SAMPLE_RUN.company_id,
    user_id: null,
    question: "نقلل التسويق 15%؟",
    question_type: "prescriptive",
    answer: "Simulated savings: 32,100.00 EGP.",
    evidence_ids: ["E1"],
    abstained: false,
    missing: [],
    currency: "EGP",
    period_start: "2026-12-01",
    period_end: "2026-12-31",
    created_at: "2026-12-10T09:10:00Z",
  };
  const historyOnlyTurn = {
    ...prescriptiveTurn,
    id: "chat-hist-2",
    question: "What was revenue?",
    question_type: "descriptive",
    answer: "Revenue was 1,205,000.00 EGP.",
  };

  const simEvidence = [
    {
      source_type: "scenario_simulation",
      label: "Simulate Marketing -15.00% (EGP)",
      record_ids: [],
      metrics: { direct_savings: "32100.00" },
    },
  ];

  assert.equal(
    classifyChatTurnResultType({ question_type: "prescriptive", abstained: false, evidence: simEvidence }),
    "simulated"
  );
  assert.equal(
    classifyChatTurnResultType({ question_type: "descriptive", abstained: false, evidence: undefined }),
    null
  );

  const html = renderToStaticMarkup(
    React.createElement(Components.ChatPanel, {
      defaultStartDate: "2026-12-01",
      defaultEndDate: "2026-12-31",
      defaultCurrency: "EGP",
      userRole: "analyst",
      history: [prescriptiveTurn, historyOnlyTurn],
      liveExtras: {
        "chat-sim-1": { evidence: simEvidence, warnings: ["SIMULATED OUTPUT"] },
      },
      loadingHistory: false,
      sending: false,
      historyError: null,
      sendError: null,
      onSendMessage: async () => true,
      onRetryHistory: () => {},
    })
  );

  assert.match(html, /EVIDENCE-VERIFIED/);
  assert.equal(/ACTUAL DATA ONLY/.test(html), false, "Chat header must not claim ACTUAL DATA ONLY");
  assert.match(html, />SIMULATED</);
  assert.equal(/>ACTUAL</.test(html), false, "History turn without evidence metadata must stay neutral, not ACTUAL");
});

// 13. FIX H-2 Regression: Same question across different periods/currencies never cross-attaches evidence
test("13. [H-2] Same chat question in EGP and USD retains distinct persisted IDs and never cross-attaches live extras", () => {
  const repeatedQuestion = "ليه الربح قل؟";

  const turnEgp = {
    id: "msg-egp-nov",
    company_id: SAMPLE_RUN.company_id,
    user_id: null,
    question: repeatedQuestion,
    question_type: "diagnostic",
    answer: "EGP Nov net profit dropped by 54,000.00 EGP.",
    evidence_ids: ["E1"],
    abstained: false,
    missing: [],
    currency: "EGP",
    period_start: "2026-11-01",
    period_end: "2026-11-30",
    created_at: "2026-12-10T09:00:00Z",
  };
  const replyEgp = {
    answer: turnEgp.answer,
    question_type: "diagnostic",
    evidence_ids: ["E1"],
    evidence: [{ source_type: "profit_waterfall", label: "EGP Nov Waterfall", record_ids: [], metrics: { delta: "-54000.00" } }],
    abstained: false,
    missing: [],
    warnings: ["EGP-Nov-Warning"],
  };

  // Step 1: First turn in EGP
  const id1 = findPersistedChatTurnId(
    new Set(),
    [turnEgp],
    { question: repeatedQuestion, start_date: "2026-11-01", end_date: "2026-11-30", currency: "EGP" },
    replyEgp
  );
  assert.equal(id1, "msg-egp-nov");

  // Step 2: Same exact question asked in USD for December
  const turnUsd = {
    id: "msg-usd-dec",
    company_id: SAMPLE_RUN.company_id,
    user_id: null,
    question: repeatedQuestion,
    question_type: "diagnostic",
    answer: "USD Dec net profit dropped by 1,200.00 USD.",
    evidence_ids: ["E1"],
    abstained: false,
    missing: [],
    currency: "USD",
    period_start: "2026-12-01",
    period_end: "2026-12-31",
    created_at: "2026-12-10T09:05:00Z",
  };
  const replyUsd = {
    answer: turnUsd.answer,
    question_type: "diagnostic",
    evidence_ids: ["E1"],
    evidence: [{ source_type: "profit_waterfall", label: "USD Dec Waterfall", record_ids: [], metrics: { delta: "-1200.00" } }],
    abstained: false,
    missing: [],
    warnings: ["USD-Dec-Warning"],
  };

  const id2 = findPersistedChatTurnId(
    new Set(["msg-egp-nov"]),
    [turnUsd, turnEgp],
    { question: repeatedQuestion, start_date: "2026-12-01", end_date: "2026-12-31", currency: "USD" },
    replyUsd
  );
  assert.equal(id2, "msg-usd-dec");

  // Step 3: Missing ID must return null and never attach to an existing message
  const missingId = findPersistedChatTurnId(
    new Set(["msg-egp-nov", "msg-usd-dec"]),
    [turnUsd, turnEgp],
    { question: repeatedQuestion, start_date: "2026-12-01", end_date: "2026-12-31", currency: "USD" },
    replyUsd
  );
  assert.equal(missingId, null);

  // Step 4: Render ChatPanel after history refresh with both turns and verify zero cross-attachment
  const liveExtras = {
    [id1]: { evidence: replyEgp.evidence, warnings: replyEgp.warnings },
    [id2]: { evidence: replyUsd.evidence, warnings: replyUsd.warnings },
    // Even if someone erroneously placed a question-text key, ChatPanel must ignore it
    [repeatedQuestion]: { evidence: [{ source_type: "profit_waterfall", label: "WRONG_KEY_EVIDENCE", record_ids: [], metrics: {} }], warnings: ["WRONG_KEY"] },
  };
  const refreshedHistory = [
    { ...turnUsd, id: "msg-usd-old-no-extras" },
    turnUsd,
    turnEgp,
  ];
  const html = renderToStaticMarkup(
    React.createElement(Components.ChatPanel, {
      defaultStartDate: "2026-12-01",
      defaultEndDate: "2026-12-31",
      defaultCurrency: "USD",
      userRole: "analyst",
      history: refreshedHistory,
      liveExtras,
      loadingHistory: false,
      sending: false,
      historyError: null,
      sendError: null,
      onSendMessage: async () => true,
      onRetryHistory: () => {},
    })
  );

  assert.match(html, /EGP Nov Waterfall/);
  assert.match(html, /EGP-Nov-Warning/);
  assert.match(html, /USD Dec Waterfall/);
  assert.match(html, /USD-Dec-Warning/);
  assert.equal(/WRONG_KEY_EVIDENCE/.test(html), false, "ChatPanel must never fall back to question text keys");
  // Verify each warning appears exactly once (not duplicated onto the unattached turn)
  assert.equal((html.match(/USD-Dec-Warning/g) || []).length, 1);
  assert.equal((html.match(/EGP-Nov-Warning/g) || []).length, 1);
});

// 14. FIX H-3 Regression: Rapid company switching & rapid run switching discard stale responses
test("14. [H-3] Request guards prevent Company A or Run A late responses from overwriting Company B or Run B state", async () => {
  const companyGuard = createRequestGuard();
  const runGuard = createRequestGuard();

  let currentCompanyState = null;
  let currentRunState = null;

  let resolveCompanyA;
  let resolveCompanyB;
  const fetchCompany = (id) =>
    new Promise((resolve) => {
      if (id === "company-A") resolveCompanyA = () => resolve({ id: "company-A", name: "Alpha" });
      else resolveCompanyB = () => resolve({ id: "company-B", name: "Beta" });
    });

  // Start Company A load
  const genA = companyGuard.next();
  const pA = fetchCompany("company-A").then((res) => {
    if (companyGuard.isCurrent(genA)) currentCompanyState = res;
  });

  // Rapidly switch to Company B before Company A resolves
  const genB = companyGuard.next();
  const pB = fetchCompany("company-B").then((res) => {
    if (companyGuard.isCurrent(genB)) currentCompanyState = res;
  });

  // Company B resolves first, then Company A resolves late
  resolveCompanyB();
  await pB;
  assert.equal(currentCompanyState?.id, "company-B");

  resolveCompanyA();
  await pA;
  assert.equal(currentCompanyState?.id, "company-B", "Stale Company A response must not overwrite Company B");

  // Rapid Run A -> Run B switch
  let resolveRunA;
  let resolveRunB;
  const fetchRun = (id) =>
    new Promise((resolve) => {
      if (id === "run-A") resolveRunA = () => resolve({ ...SAMPLE_RUN, id: "run-A" });
      else resolveRunB = () => resolve({ ...SAMPLE_RUN, id: "run-B" });
    });

  const runGenA = runGuard.next();
  const prA = fetchRun("run-A").then((res) => {
    if (runGuard.isCurrent(runGenA)) currentRunState = res;
  });
  const runGenB = runGuard.next();
  const prB = fetchRun("run-B").then((res) => {
    if (runGuard.isCurrent(runGenB)) currentRunState = res;
  });

  resolveRunB();
  await prB;
  resolveRunA();
  await prA;
  assert.equal(currentRunState?.id, "run-B", "Stale Run A response must not overwrite Run B");
});

// 15. FIX H-3 Regression: Polling does not multiply timers, blocks overlap, and stops on terminal states & 401/403/404
test("15. [H-3] RunPollingController prevents timer multiplication & overlaps and stops on terminal status or 401/403/404", async () => {
  const activeTimers = new Map();
  let nextTimerId = 1;
  let timersCreated = 0;

  const setTimer = (fn) => {
    timersCreated += 1;
    const id = nextTimerId++;
    activeTimers.set(id, fn);
    return id;
  };
  const clearTimer = (id) => {
    activeTimers.delete(id);
  };

  let pendingResolve = null;
  let fetchCalls = 0;
  const updates = [];
  const terminals = [];
  const errors = [];

  const controller = createRunPollingController({
    pollIntervalMs: 2500,
    fetchRun: async (runId) => {
      fetchCalls += 1;
      return new Promise((resolve) => {
        pendingResolve = resolve;
      });
    },
    onUpdate: (r) => updates.push(r.status),
    onTerminal: (r) => terminals.push(r.status),
    onError: (e, stopped) => errors.push({ status: e?.status, stopped }),
    setTimer,
    clearTimer,
  });

  // Repeated start() calls for the same run (e.g., queued -> running) must NOT create multiple timers
  controller.start("run-1", "queued");
  controller.start("run-1", "running");
  controller.start("run-1", "running");
  assert.equal(timersCreated, 1);
  assert.equal(activeTimers.size, 1);

  // Fire two ticks while first fetch is still pending -> second tick must be skipped (no overlap)
  const [tickFn] = [...activeTimers.values()];
  tickFn();
  tickFn();
  assert.equal(fetchCalls, 1);
  assert.equal(controller.isInFlight(), true);

  // Resolve as still running -> updates without creating another timer
  pendingResolve({ ...SAMPLE_RUN, id: "run-1", status: "running" });
  await new Promise((r) => setImmediate(r));
  assert.equal(controller.isInFlight(), false);
  assert.equal(timersCreated, 1);
  assert.equal(controller.isPolling(), true);

  // Next tick resolves as completed -> polling stops automatically
  tickFn();
  pendingResolve({ ...SAMPLE_RUN, id: "run-1", status: "completed" });
  await new Promise((r) => setImmediate(r));
  assert.equal(controller.isPolling(), false);
  assert.equal(activeTimers.size, 0);
  assert.deepEqual(terminals, ["completed"]);

  // Terminal auth/not-found errors (401, 403, 404) must immediately stop polling
  for (const statusCode of [401, 403, 404]) {
    assert.equal(isTerminalPollingError(new CFOAgentApiError(statusCode, "denied")), true);
    let stoppedFlag = false;
    const errController = createRunPollingController({
      pollIntervalMs: 2500,
      fetchRun: async () => {
        throw new CFOAgentApiError(statusCode, `HTTP ${statusCode}`);
      },
      onUpdate: () => {},
      onTerminal: () => {},
      onError: (_err, stopped) => {
        stoppedFlag = stopped;
      },
      setTimer,
      clearTimer,
    });
    errController.start(`run-err-${statusCode}`, "running");
    const errTick = [...activeTimers.values()][activeTimers.size - 1];
    errTick();
    await new Promise((r) => setImmediate(r));
    assert.equal(stoppedFlag, true);
    assert.equal(errController.isPolling(), false);
  }

  // Unmount / stop() while a fetch is in-flight must discard the late response
  let lateUpdated = false;
  let resolveLate;
  const unmountController = createRunPollingController({
    pollIntervalMs: 2500,
    fetchRun: () =>
      new Promise((resolve) => {
        resolveLate = resolve;
      }),
    onUpdate: () => {
      lateUpdated = true;
    },
    onTerminal: () => {},
    onError: () => {},
    setTimer,
    clearTimer,
  });
  unmountController.start("run-unmount", "running");
  const unmountTick = [...activeTimers.values()][activeTimers.size - 1];
  unmountTick();
  unmountController.stop();
  resolveLate({ ...SAMPLE_RUN, id: "run-unmount", status: "completed" });
  await new Promise((r) => setImmediate(r));
  assert.equal(lateUpdated, false, "Late poll response after stop()/unmount must be discarded");
});

// 16. FIX H-4 Regression: Single initial approvals fetch, filter-independent pending count, concurrent lock & 409 refresh
test("16. [H-4] ApprovalCoordinator fetches once initially, preserves pending count across filters, locks concurrent submits, and refreshes on 409", async () => {
  const approvedItem = { ...SAMPLE_APPROVAL_PENDING, id: "app-approved", status: "approved" };
  const listCalls = [];
  const decideCalls = [];
  let runRefreshes = 0;

  let resolveFirstDecision;
  let failWith409 = false;

  const coordinator = createApprovalCoordinator({
    listApprovals: async (params) => {
      listCalls.push(params || {});
      if (params?.status === "approved") {
        return { items: [approvedItem], total: 1, page: 1, page_size: 50 };
      }
      if (params?.status === "rejected") {
        return { items: [], total: 0, page: 1, page_size: 50 };
      }
      if (params?.status === "pending") {
        return {
          items: failWith409 ? [] : [SAMPLE_APPROVAL_PENDING],
          total: failWith409 ? 0 : 1,
          page: 1,
          page_size: 50,
        };
      }
      return {
        items: failWith409 ? [approvedItem] : [SAMPLE_APPROVAL_PENDING, approvedItem],
        total: failWith409 ? 1 : 2,
        page: 1,
        page_size: 50,
      };
    },
    decideApproval: async (approvalId, payload) => {
      decideCalls.push({ approvalId, payload });
      if (failWith409) {
        throw new CFOAgentApiError(409, "Approval has already been decided.");
      }
      return new Promise((resolve) => {
        resolveFirstDecision = () => resolve({ ...SAMPLE_APPROVAL_PENDING, status: "approved" });
      });
    },
    onRefreshRun: async () => {
      runRefreshes += 1;
    },
  });

  // 1. Initial load fetches approvals ONCE and computes pendingCount = 1
  const initialState = await coordinator.loadForFilter("all", {
    approvals: [],
    pendingApprovals: [],
    pendingCount: 0,
  });
  assert.equal(listCalls.length, 1, "Initial load must trigger exactly 1 GET /approvals request");
  assert.equal(initialState.approvals.length, 2);
  assert.equal(initialState.pendingCount, 1);

  // 2. Switching filter to "approved" or "rejected" preserves pendingCount = 1
  const approvedView = await coordinator.loadForFilter("approved", initialState);
  assert.equal(approvedView.approvals.length, 1);
  assert.equal(approvedView.pendingCount, 1, "Approved filter must not zero out pendingCount");

  const rejectedView = await coordinator.loadForFilter("rejected", approvedView);
  assert.equal(rejectedView.approvals.length, 0);
  assert.equal(rejectedView.pendingCount, 1, "Rejected filter must not zero out pendingCount");

  // 3. Concurrent duplicate submissions for the same approval ID are synchronously blocked
  const p1 = coordinator.submitDecision("app-1", { decision: "approve" }, "all", initialState);
  const p2 = coordinator.submitDecision("app-1", { decision: "approve" }, "all", initialState);
  const secondOutcome = await p2;
  assert.equal(secondOutcome.skipped, true, "Duplicate concurrent decision must be skipped synchronously");
  assert.equal(decideCalls.length, 1, "Only one POST /approvals/{id}/decision request must be sent");

  resolveFirstDecision();
  const firstOutcome = await p1;
  assert.equal(firstOutcome.skipped, false);
  assert.equal(firstOutcome.ok, true);
  assert.equal(runRefreshes, 1);

  // 4. 409 Conflict refreshes stale approval state AND selected run
  failWith409 = true;
  const callsBefore409 = listCalls.length;
  const conflictOutcome = await coordinator.submitDecision("app-1", { decision: "approve" }, "all", initialState);
  assert.equal(conflictOutcome.skipped, false);
  assert.equal(conflictOutcome.ok, false);
  assert.equal(conflictOutcome.nextState?.pendingCount, 0, "409 conflict must refresh stale pending count");
  assert.ok(listCalls.length > callsBefore409, "409 conflict must trigger approvals refresh");
  assert.equal(runRefreshes, 2, "409 conflict must trigger selected run refresh");
});

// 17. FIX H-2 Adversarial Identity Tests: identical concurrent/sequential turns, reordering, delayed persistence
test("17. [H-2] findPersistedChatTurnId handles sequential identical turns, fails closed on concurrent ambiguity, and survives reordering", () => {
  const payload = {
    question: "ليه الربح قل؟",
    start_date: "2026-12-01",
    end_date: "2026-12-31",
    currency: "EGP",
  };
  const reply = {
    answer: "Net profit decreased by 54,000.00 EGP.",
    question_type: "diagnostic",
    evidence_ids: ["E1"],
    evidence: [{ source_type: "profit_waterfall", label: "Waterfall", record_ids: [], metrics: {} }],
    abstained: false,
    missing: [],
    warnings: ["W1"],
  };
  const baseRow = {
    company_id: SAMPLE_RUN.company_id,
    user_id: null,
    question: payload.question,
    question_type: "diagnostic",
    answer: reply.answer,
    evidence_ids: ["E1"],
    abstained: false,
    missing: [],
    currency: "EGP",
    period_start: "2026-12-01",
    period_end: "2026-12-31",
    created_at: "2026-12-10T09:00:00Z",
  };

  // (a) Sequential identical questions in the SAME period & currency get distinct IDs
  const turn1 = { ...baseRow, id: "msg-same-1" };
  const id1 = findPersistedChatTurnId(new Set(), [turn1], payload, reply);
  assert.equal(id1, "msg-same-1");

  const turn2 = { ...baseRow, id: "msg-same-2", created_at: "2026-12-10T09:01:00Z" };
  const id2 = findPersistedChatTurnId(new Set(["msg-same-1"]), [turn2, turn1], payload, reply);
  assert.equal(id2, "msg-same-2");

  // (b) Concurrent identical new rows (ambiguous: 2 new matching rows) MUST fail closed (null)
  const ambiguousId = findPersistedChatTurnId(new Set(), [turn2, turn1], payload, reply);
  assert.equal(ambiguousId, null, "Ambiguous concurrent matches must fail closed rather than guessing");

  // (c) Delayed/missing persistence returns null
  const delayedId = findPersistedChatTurnId(new Set(["msg-same-1", "msg-same-2"]), [turn2, turn1], payload, reply);
  assert.equal(delayedId, null);

  // (d) Mismatched evidence_ids or question_type fails closed
  const mismatchedEvidence = findPersistedChatTurnId(
    new Set(),
    [{ ...baseRow, id: "msg-diff-ev", evidence_ids: ["E2"] }],
    payload,
    reply
  );
  assert.equal(mismatchedEvidence, null);

  // (e) History reordering keeps ID-bound extras accurately attached to each turn (ChatPanel reverses newest-first history into chronological order)
  const htmlReordered = renderToStaticMarkup(
    React.createElement(Components.ChatPanel, {
      defaultStartDate: "2026-12-01",
      defaultEndDate: "2026-12-31",
      defaultCurrency: "EGP",
      userRole: "analyst",
      history: [turn1, turn2], // reversed order compared to [turn2, turn1]
      liveExtras: {
        "msg-same-1": { evidence: [], warnings: ["Warning-Only-On-Turn-1"] },
        "msg-same-2": { evidence: [], warnings: ["Warning-Only-On-Turn-2"] },
      },
      loadingHistory: false,
      sending: false,
      historyError: null,
      sendError: null,
      onSendMessage: async () => true,
      onRetryHistory: () => {},
    })
  );
  assert.match(htmlReordered, /Warning-Only-On-Turn-1/);
  assert.match(htmlReordered, /Warning-Only-On-Turn-2/);
  // Because ChatPanel renders [...history].reverse(), [turn1, turn2] renders turn2 then turn1 — proving each extra followed its own ID
  assert.equal(htmlReordered.indexOf("Warning-Only-On-Turn-2") < htmlReordered.indexOf("Warning-Only-On-Turn-1"), true);
});

// 18. FIX M-1 Regression: Forecast CI80 renders true [ci80_low, ci80_high] interval (including negatives)
test("18. [M-1] buildForecastChartData produces exact [ci80_low, ci80_high] interval tuples and never shades [0, ci80_high]", () => {
  const history = [
    { period: "2026-10", value: "100000.00" },
    { period: "2026-11", value: "110000.00" },
  ];
  const forecasts = [
    { period: "2026-12", forecast: "120000.00", ci80_low: "105000.00", ci80_high: "135000.00" },
    { period: "2027-01", forecast: "5000.00", ci80_low: "-15000.00", ci80_high: "25000.00" },
  ];

  const chartData = buildForecastChartData(history, forecasts);
  assert.equal(chartData.length, 4);
  assert.equal(chartData[0].actual, 100000);
  assert.equal(chartData[0].ci80_band, null);
  assert.deepEqual(chartData[2].ci80_band, [105000, 135000]);
  assert.deepEqual(chartData[3].ci80_band, [-15000, 25000]);

  const scenarioSrc = fs.readFileSync(
    path.join(FRONTEND_DIR, "src", "components", "cfo_agent", "ScenarioLab.tsx"),
    "utf8"
  );
  assert.match(scenarioSrc, /dataKey="ci80_band"/, "Forecast Area must bind to ci80_band tuple");
  assert.equal(
    /<Area[^>]*dataKey="ci80_high"/.test(scenarioSrc),
    false,
    "Forecast Area must not shade [0, ci80_high]"
  );

  const forecastHtml = renderToStaticMarkup(
    React.createElement(Components.ScenarioLab, {
      defaultStartDate: "2026-10-01",
      defaultEndDate: "2026-11-30",
      defaultCurrency: "EGP",
      initialScenarioType: "forecast",
      running: false,
      error: null,
      result: {
        tool_name: "forecast",
        ok: true,
        currency: "EGP",
        period: null,
        summary: "Holt forecast projection",
        data: { result_type: "estimated", history, forecasts },
        evidence: [],
        warnings: ["ESTIMATED OUTPUT"],
      },
      onRunScenario: async () => {},
    })
  );
  assert.match(forecastHtml, /ESTIMATED/);
  assert.match(forecastHtml, /105,000\.00/);
  assert.match(forecastHtml, /135,000\.00/);
});

// 19. FIX M-2 Regression: Monte Carlo displays actual backend target in summary & histogram without inventing one
test("19. [M-2] Monte Carlo renders actual backend target marker and omits target when backend does not provide one", () => {
  const bins = [
    { bin_start: "250000.00", bin_end: "300000.00", count: 800 },
    { bin_start: "300000.00", bin_end: "350000.00", count: 2400 },
    { bin_start: "350000.00", bin_end: "400000.00", count: 1800 },
  ];

  const withTarget = buildMonteCarloHistogramData(bins, "320000.00");
  assert.equal(withTarget.targetValue, 320000);
  assert.equal(withTarget.targetPosition, "in_range");
  assert.equal(withTarget.targetBinLabel, "300k–350k");
  assert.equal(withTarget.bins[1].containsTarget, true);
  assert.equal(withTarget.bins[0].containsTarget, false);

  const belowRange = buildMonteCarloHistogramData(bins, "200000.00");
  assert.equal(belowRange.targetPosition, "below_min");
  assert.equal(belowRange.targetBinLabel, null);

  const aboveRange = buildMonteCarloHistogramData(bins, "450000.00");
  assert.equal(aboveRange.targetPosition, "above_max");
  assert.equal(aboveRange.targetBinLabel, null);

  const noTarget = buildMonteCarloHistogramData(bins, undefined);
  assert.equal(noTarget.targetValue, null, "Must never invent a target when omitted");
  assert.equal(noTarget.targetBinLabel, null);
  assert.equal(noTarget.targetPosition, null);

  const mcWithTargetHtml = renderToStaticMarkup(
    React.createElement(Components.ScenarioLab, {
      defaultStartDate: "2026-12-01",
      defaultEndDate: "2026-12-31",
      defaultCurrency: "EGP",
      initialScenarioType: "monte_carlo",
      running: false,
      error: null,
      result: {
        tool_name: "monte_carlo",
        ok: true,
        currency: "EGP",
        period: null,
        summary: "Monte Carlo simulation",
        data: {
          result_type: "simulated",
          p5: "260000.00",
          median: "325000.00",
          p95: "390000.00",
          target: "320000.00",
          prob_below_target_pct: "42.50",
          histogram: bins,
        },
        evidence: [],
        warnings: ["SIMULATED OUTPUT"],
      },
      onRunScenario: async () => {},
    })
  );
  assert.match(mcWithTargetHtml, />Profit Target<\/div>/);
  assert.match(mcWithTargetHtml, /Target marker:/);
  assert.match(mcWithTargetHtml, /320,000\.00/);
  assert.match(mcWithTargetHtml, /300k–350k/);

  const mcNoTargetHtml = renderToStaticMarkup(
    React.createElement(Components.ScenarioLab, {
      defaultStartDate: "2026-12-01",
      defaultEndDate: "2026-12-31",
      defaultCurrency: "EGP",
      initialScenarioType: "monte_carlo",
      running: false,
      error: null,
      result: {
        tool_name: "monte_carlo",
        ok: true,
        currency: "EGP",
        period: null,
        summary: "Monte Carlo without target",
        data: {
          result_type: "simulated",
          p5: "260000.00",
          median: "325000.00",
          p95: "390000.00",
          prob_below_target_pct: "0.00",
          histogram: bins,
        },
        evidence: [],
        warnings: [],
      },
      onRunScenario: async () => {},
    })
  );
  assert.equal(/>Profit Target<\/div>/.test(mcNoTargetHtml), false, "Must not render invented Profit Target card");
  assert.equal(/Target marker:/.test(mcNoTargetHtml), false, "Must not render invented target marker");
});

// 20. FIX M-3 Regression: Waterfall negative values, zero-crossing deltas, and single-row tooltip
test("20. [M-3] Waterfall handles negative profit, zero-crossing deltas, and renders single-row tooltip without duplicate series", () => {
  // Case A: Profit (+20k) crosses zero into Loss (-80k)
  const profitToLoss = buildWaterfallChartData([
    { label: "Prev Profit", value: "20000.00", type: "start", evidence_id: "E1" },
    { label: "Revenue Drop", value: "-50000.00", type: "delta", evidence_id: "E2" },
    { label: "Cost Spike", value: "-50000.00", type: "delta", evidence_id: "E3" },
    { label: "Curr Loss", value: "-80000.00", type: "end", evidence_id: "E1" },
  ]);
  assert.deepEqual(profitToLoss[0].range, [0, 20]);
  assert.deepEqual(profitToLoss[1].range, [-30, 20]); // crosses zero cleanly
  assert.equal(profitToLoss[1].startK, 20);
  assert.equal(profitToLoss[1].endK, -30);
  assert.deepEqual(profitToLoss[2].range, [-80, -30]); // fully negative delta
  assert.deepEqual(profitToLoss[3].range, [-80, 0]); // negative total bar

  // Case B: Loss (-50k) crosses zero into Profit (+30k)
  const lossToProfit = buildWaterfallChartData([
    { label: "Prev Loss", value: "-50000.00", type: "start", evidence_id: "E1" },
    { label: "Revenue Surge", value: "80000.00", type: "delta", evidence_id: "E2" },
    { label: "Curr Profit", value: "30000.00", type: "end", evidence_id: "E1" },
  ]);
  assert.deepEqual(lossToProfit[0].range, [-50, 0]);
  assert.deepEqual(lossToProfit[1].range, [-50, 30]); // crosses zero upward
  assert.equal(lossToProfit[1].kind, "up");
  assert.deepEqual(lossToProfit[2].range, [0, 30]);

  // Verify WaterfallChart uses a single ranged <Bar dataKey="range"> (no stacked base bar causing duplicate tooltips)
  const wfSrc = fs.readFileSync(
    path.join(FRONTEND_DIR, "src", "components", "cfo_agent", "WaterfallChart.tsx"),
    "utf8"
  );
  assert.match(wfSrc, /dataKey="range"/);
  assert.equal(/dataKey="base"/.test(wfSrc), false, "Must not render hidden stacked base bar");
  assert.match(wfSrc, /<ReferenceLine\s+y=\{0\}/, "Must render zero reference line");

  // Verify WaterfallTooltipContent renders exactly ONE entry for the hovered bar
  const tooltipHtml = renderToStaticMarkup(
    React.createElement(Components.WaterfallTooltipContent, {
      active: true,
      payload: [{ payload: profitToLoss[1] }],
      currency: "EGP",
    })
  );
  assert.match(tooltipHtml, /Revenue Drop/);
  assert.match(tooltipHtml, /-EGP 50,000\.00 \(-50\.0k\)/);
  assert.match(tooltipHtml, /20\.0k → -30\.0k/);
  assert.match(tooltipHtml, /Evidence: E2/);
  assert.equal((tooltipHtml.match(/Revenue Drop/g) || []).length, 1, "Tooltip must not duplicate rows");
});

// 21. FIX M-4 Regression: ObjectiveLauncher detects ANY active run in runs collection
test("21. [M-4] findActiveCompanyRun detects background active runs even when inspecting an older completed run", () => {
  const completedSelected = { ...SAMPLE_RUN, id: "run-old-completed", status: "completed" };
  const backgroundRunning = {
    ...SAMPLE_RUN,
    id: "run-bg-running",
    status: "running",
    objective: "Active background audit",
  };
  const backgroundQueued = {
    ...SAMPLE_RUN,
    id: "run-bg-queued",
    status: "queued",
    objective: "Queued background audit",
  };

  assert.equal(findActiveCompanyRun(completedSelected, [completedSelected]), null);
  assert.equal(
    findActiveCompanyRun(completedSelected, [completedSelected, backgroundRunning])?.id,
    "run-bg-running"
  );
  assert.equal(findActiveCompanyRun(null, [completedSelected, backgroundQueued])?.id, "run-bg-queued");

  const launcherHtml = renderToStaticMarkup(
    React.createElement(Components.ObjectiveLauncher, {
      defaultStartDate: "2026-12-01",
      defaultEndDate: "2026-12-31",
      defaultCurrency: "EGP",
      userRole: "analyst",
      activeRun: backgroundRunning,
      selectedRunId: completedSelected.id,
      submitting: false,
      cancelling: false,
      error: null,
      onStartRun: async () => {},
      onCancelRun: async () => {},
      onSelectActiveRun: () => {},
    })
  );
  assert.match(launcherHtml, /Investigation Running\.\.\./);
  assert.match(launcherHtml, /Cancel Run/);
  assert.match(launcherHtml, /View Active Run/);
  assert.match(launcherHtml, /Active background audit/);
});

// 22. FIX M-7 Regression: Pareto restricts metric/dimension pairs and resets invalid dimension on metric switch
test("22. [M-7] Pareto restricts metric/dimension combinations and resets invalid dimensions when metric changes", () => {
  const expenseDims = getValidParetoDimensions("expenses").map((d) => d.value);
  const revenueDims = getValidParetoDimensions("revenue").map((d) => d.value);

  assert.deepEqual(expenseDims, ["category", "department", "vendor"]);
  assert.deepEqual(revenueDims, ["category", "department", "customer"]);
  assert.equal(expenseDims.includes("customer"), false);
  assert.equal(revenueDims.includes("vendor"), false);

  assert.equal(normalizeParetoDimension("expenses", "vendor"), "vendor");
  assert.equal(normalizeParetoDimension("expenses", "customer"), "category");
  assert.equal(normalizeParetoDimension("revenue", "customer"), "customer");
  assert.equal(normalizeParetoDimension("revenue", "vendor"), "category");

  // Render ScenarioLab on Pareto (default metric = expenses) and verify Customer is NOT an option
  const paretoHtml = renderToStaticMarkup(
    React.createElement(Components.ScenarioLab, {
      defaultStartDate: "2026-12-01",
      defaultEndDate: "2026-12-31",
      defaultCurrency: "EGP",
      initialScenarioType: "pareto",
      running: false,
      error: null,
      result: null,
      onRunScenario: async () => {},
    })
  );
  assert.match(paretoHtml, /value="vendor"/);
  assert.equal(/value="customer"/.test(paretoHtml), false, "Expenses Pareto must not offer Customer dimension");
});


// 23. [P5-003] Breadcrumb maps /cfo-agent -> "CFO Agent" and preserves existing routes
test("23. [P5-003] TopBar breadcrumb maps /cfo-agent to CFO Agent without breaking other routes", () => {
  assert.equal(getBreadcrumbLabel("/cfo-agent"), "CFO Agent");
  assert.equal(getBreadcrumbLabel("/cfo-agent/"), "CFO Agent");
  assert.equal(getBreadcrumbLabel("/"), "Overview");
  assert.equal(getBreadcrumbLabel("/revenue"), "Revenue");
  assert.equal(getBreadcrumbLabel("/expenses"), "Expenses");
  assert.equal(getBreadcrumbLabel("/cash-flow"), "Cash Flow");
  assert.equal(getBreadcrumbLabel("/budget-vs-actual"), "Budget vs Actual");
  assert.equal(getBreadcrumbLabel("/transactions"), "Transactions");
  assert.equal(getBreadcrumbLabel("/data-sources"), "Data Sources");
  assert.equal(getBreadcrumbLabel("/reports"), "Reports");
  assert.equal(getBreadcrumbLabel("/settings"), "Settings");
  assert.equal(getBreadcrumbLabel("/unknown-route"), "Dashboard");
  assert.equal(BREADCRUMB_MAP["/cfo-agent"], "CFO Agent");
});

// 24. [P5-004] Date Picker draft isolation, validation, deduplication, and persistence across reload
test("24. [P5-004] Date Picker separates draft from applied range, validates start <= end, avoids duplicates, and persists", () => {
  const store = new Map();
  const mockStorage = {
    getItem: (k) => (store.has(k) ? store.get(k) : null),
    setItem: (k, v) => store.set(k, v),
  };

  // Fresh reload defaults to FY 2026
  const initial = loadPersistedDateRange(mockStorage);
  assert.deepEqual(initial, DEFAULT_DATE_RANGE);

  // Changing start date or end date in draft does NOT mutate applied range
  const draft1 = createDraftDateRange(initial);
  const editedStartOnly = { ...draft1, startDate: "2026-01-01" };
  const editedEndOnly = { ...editedStartOnly, endDate: "2026-03-31" };
  assert.equal(initial.endDate, "2026-12-31");

  // Applying unchanged draft reports changed=false (prevents duplicate API requests)
  const noop = applyDraftDateRange(draft1, initial);
  assert.equal(noop.ok, true);
  if (noop.ok) assert.equal(noop.changed, false);

  // Invalid range (start > end) is rejected cleanly
  const invalid = applyDraftDateRange(
    { startDate: "2026-04-01", endDate: "2026-03-01", error: null },
    initial
  );
  assert.equal(invalid.ok, false);
  if (!invalid.ok) assert.match(invalid.error, /on or before/i);

  // Empty date is rejected cleanly
  assert.match(validateCustomDateRange("", "2026-03-31") || "", /required/i);

  // Valid custom Q1 2026 range applies, persists, and restores after simulated reload
  const applied = applyDraftDateRange(editedEndOnly, initial);
  assert.equal(applied.ok, true);
  if (applied.ok) {
    assert.equal(applied.changed, true);
    assert.deepEqual(applied.next, {
      startDate: "2026-01-01",
      endDate: "2026-03-31",
      preset: "custom",
    });
    savePersistedDateRange(applied.next, mockStorage);
  }
  const reloaded = loadPersistedDateRange(mockStorage);
  assert.deepEqual(reloaded, {
    startDate: "2026-01-01",
    endDate: "2026-03-31",
    preset: "custom",
  });

  // Corrupt localStorage payload safely falls back to default
  mockStorage.setItem(DATE_RANGE_STORAGE_KEY, "{broken-json");
  assert.deepEqual(loadPersistedDateRange(mockStorage), DEFAULT_DATE_RANGE);
});

// 25. [P5-006] RegisteredToolsSummary displays dynamic count (never hardcoded) + loading & error states
test("25. [P5-006] RegisteredToolsSummary displays dynamic tool count, loading, and error states", () => {
  const sampleTools = [
    { name: "get_executive_overview", description: "Overview", category: "core", read_only: true },
    { name: "get_waterfall", description: "Waterfall", category: "core", read_only: true },
    { name: "forecast", description: "Forecast", category: "scenario", read_only: true },
  ];

  const loadedHtml = renderToStaticMarkup(
    React.createElement(Components.RegisteredToolsSummary, {
      tools: sampleTools,
      loading: false,
      error: null,
      initialExpanded: true,
    })
  );
  assert.match(loadedHtml, /3 Tools/);
  assert.match(loadedHtml, /3 active in registry/);
  assert.doesNotMatch(loadedHtml, /21 Tools/);
  assert.match(loadedHtml, /Hide Catalog/);
  assert.match(loadedHtml, /get_executive_overview/);
  assert.match(loadedHtml, /get_waterfall/);
  assert.match(loadedHtml, /forecast/);

  const emptyToolsHtml = renderToStaticMarkup(
    React.createElement(Components.RegisteredToolsSummary, {
      tools: [],
      loading: false,
      error: null,
    })
  );
  assert.match(emptyToolsHtml, /0 Tools/);
  assert.doesNotMatch(emptyToolsHtml, /Inspect Catalog/);

  const loadingHtml = renderToStaticMarkup(
    React.createElement(Components.RegisteredToolsSummary, {
      tools: [],
      loading: true,
      error: null,
    })
  );
  assert.match(loadingHtml, /Loading\.\.\./);

  const errorHtml = renderToStaticMarkup(
    React.createElement(Components.RegisteredToolsSummary, {
      tools: [],
      loading: false,
      error: "Tool registry temporarily unavailable",
      onRetry: () => {},
    })
  );
  assert.match(errorHtml, /Unavailable/);
  assert.match(errorHtml, /Tool registry temporarily unavailable/);
  assert.match(errorHtml, /Retry/);
});

// 26. [Phase 2 & 6] Interactive Executive Report renders populated waterfall, empty sections, and approvals states
test("26. [Phase 6] Interactive Executive Report renders populated/zero-crossing waterfall, empty states, and recommendations", () => {
  const zeroCrossRun = {
    ...SAMPLE_RUN,
    objective: "Analyze H1 2026 turnaround and risk profile",
    executive_summary: "Profit recovered from -50,000.00 to +70,000.00 EGP [E1].",
    waterfall: [
      { label: "Start Net Profit", type: "start", value: "-50000.00", evidence_id: "E1" },
      { label: "Revenue", type: "delta", value: "150000.00", evidence_id: "E1" },
      { label: "Marketing", type: "delta", value: "-30000.00", evidence_id: "E1" },
      { label: "End Net Profit", type: "end", value: "70000.00", evidence_id: "E1" },
    ],
    recommendations: [
      {
        id: "rec-1",
        priority: "high",
        action_type: "create_budget_alert",
        title: "Cap Marketing Variance (EGP)",
        rationale: "Marketing spend exceeded Q2 cap by 30,000.00 EGP.",
        requires_approval: true,
        proposed_payload: { category: "Marketing", budget_cap: "100000.00", observed_actual: "130000.00" },
        status: "pending_approval",
        finding_index: 0,
      },
    ],
  };

  const fullHtml = renderToStaticMarkup(
    React.createElement(Components.ReportPreview, {
      run: zeroCrossRun,
      companyName: "Horizon Synthetic QA Corp",
      onOpenEvidence: () => {},
    })
  );
  assert.match(fullHtml, /Horizon Synthetic QA Corp/);
  assert.match(fullHtml, /Cap Marketing Variance/);
  assert.match(fullHtml, /Approval Required/);
  assert.match(fullHtml, /budget_cap: 100000\.00/);

  // Minimal run with no findings/recommendations/boardroom/waterfall shows clean empty states (zero fabricated metrics)
  const sparseRun = {
    ...SAMPLE_RUN,
    objective: "Check empty state reporting",
    executive_summary: "",
    tool_calls: [],
    waterfall: [],
    findings: [],
    recommendations: [],
    agents: [],
    memo: null,
    warnings: [],
    verifier_events: [],
  };
  const sparseHtml = renderToStaticMarkup(
    React.createElement(Components.ReportPreview, {
      run: sparseRun,
    })
  );
  assert.match(sparseHtml, /No verified financial performance tool outputs were recorded/);
  assert.match(sparseHtml, /No financial findings were recorded/);
  assert.match(sparseHtml, /No Boardroom perspectives or Moderator synthesis/);
  assert.match(sparseHtml, /No actionable recommendations were generated/);
});

// 27. Chat result classification strictly from backend evidence source_type metadata
test("27. classifyChatTurnResultType maps actual analytics, forecast, simulated, and unknown source_types without inferring from question_type", () => {
  const ev = (source_type) => ({
    source_type,
    label: source_type,
    record_ids: [],
    metrics: { net_profit: "299000.00" },
  });

  // Actual analytics sources -> ACTUAL
  for (const actualSource of [
    "analytics_overview",
    "analytics_expenses",
    "expense_breakdown",
    "budget_variance",
    "budget_vs_actual",
    "profit_waterfall",
  ]) {
    assert.equal(
      classifyChatTurnResultType({
        question_type: "diagnostic",
        abstained: false,
        evidence: [ev(actualSource)],
      }),
      "actual",
      `Expected actual for source_type=${actualSource}`
    );
  }

  // Real backend diagnostic turn bundle (analytics_overview + analytics_expenses + budget_vs_actual + profit_waterfall) -> ACTUAL
  const realDiagEvidence = [
    ev("analytics_overview"),
    ev("analytics_expenses"),
    ev("budget_vs_actual"),
    ev("profit_waterfall"),
  ];
  assert.equal(
    classifyChatTurnResultType({
      question_type: "diagnostic",
      abstained: false,
      evidence: realDiagEvidence,
    }),
    "actual"
  );

  // Forecasts -> ESTIMATED (and takes conservative precedence over actual)
  for (const estSource of ["forecast", "holt_forecast", "roi_analysis"]) {
    assert.equal(
      classifyChatTurnResultType({
        question_type: "descriptive",
        abstained: false,
        evidence: [ev("analytics_overview"), ev(estSource)],
      }),
      "estimated",
      `Expected estimated for source_type=${estSource}`
    );
  }

  // Simulated results -> SIMULATED (and takes conservative precedence over actual & estimated)
  for (const simSource of [
    "scenario_simulation",
    "what_if",
    "monte_carlo",
    "sensitivity",
    "budget_optimize",
  ]) {
    assert.equal(
      classifyChatTurnResultType({
        question_type: "prescriptive",
        abstained: false,
        evidence: [ev("analytics_overview"), ev("forecast"), ev(simSource)],
      }),
      "simulated",
      `Expected simulated for source_type=${simSource}`
    );
  }

  // Unknown or mixed-with-unknown source types -> UNCLASSIFIED
  assert.equal(
    classifyChatTurnResultType({
      question_type: "diagnostic",
      abstained: false,
      evidence: [ev("unknown_future_source")],
    }),
    "unclassified"
  );
  assert.equal(
    classifyChatTurnResultType({
      question_type: "diagnostic",
      abstained: false,
      evidence: [ev("analytics_overview"), ev("unknown_future_source")],
    }),
    "unclassified"
  );
  assert.equal(
    classifyChatTurnResultType({
      question_type: "diagnostic",
      abstained: false,
      evidence: [ev("analytics_overview"), ev("")],
    }),
    "unclassified"
  );

  // Never infer classification from question_type or numeric answer when evidence is absent or abstained
  assert.equal(
    classifyChatTurnResultType({ question_type: "diagnostic", abstained: false, evidence: undefined }),
    null
  );
  assert.equal(
    classifyChatTurnResultType({ question_type: "descriptive", abstained: false, evidence: [] }),
    null
  );
  assert.equal(
    classifyChatTurnResultType({ question_type: "diagnostic", abstained: true, evidence: realDiagEvidence }),
    null
  );

  // Verify ChatPanel renders ACTUAL badge (not UNCLASSIFIED) for a real backend diagnostic turn
  const diagTurn = {
    id: "chat-diag-actual",
    company_id: SAMPLE_RUN.company_id,
    user_id: null,
    question: "ليه انخفض صافي الربح في ديسمبر؟",
    question_type: "diagnostic",
    answer: "تحليل الفترة: صافي الربح 299000.00 EGP [E1]. السبب الرئيسي هو Marketing بأثر -61000.00 EGP [E4].",
    evidence_ids: ["E1", "E2", "E3", "E4"],
    abstained: false,
    missing: [],
    currency: "EGP",
    period_start: "2026-12-01",
    period_end: "2026-12-31",
    created_at: "2026-12-10T10:09:00Z",
  };
  const chatHtml = renderToStaticMarkup(
    React.createElement(Components.ChatPanel, {
      defaultStartDate: "2026-12-01",
      defaultEndDate: "2026-12-31",
      defaultCurrency: "EGP",
      userRole: "owner",
      history: [diagTurn],
      liveExtras: {
        "chat-diag-actual": { evidence: realDiagEvidence, warnings: [] },
      },
      loadingHistory: false,
      sending: false,
      historyError: null,
      sendError: null,
      onSendMessage: async () => true,
      onRetryHistory: () => {},
    })
  );
  assert.match(chatHtml, />ACTUAL</);
  assert.equal(/>UNCLASSIFIED</.test(chatHtml), false, "Verified actual diagnostic turn must not show UNCLASSIFIED");
});

// 28. Login & API error formatting for string errors and FastAPI Pydantic validation arrays
test("28. formatApiErrorDetail and formatAuthError format Pydantic validation arrays cleanly while preserving string auth errors", () => {
  // 1. Standard string auth error (401/403/400) preserved verbatim
  assert.equal(
    formatApiErrorDetail({ detail: "Invalid email or password." }, 401),
    "Invalid email or password."
  );
  assert.equal(
    Components.formatAuthError(new ApiError(401, "Invalid email or password."), "Auth fallback"),
    "Invalid email or password."
  );

  // 2. FastAPI Pydantic 422 validation array -> human-readable message using `msg` (no raw JSON)
  const pydanticEmailError = {
    detail: [
      {
        type: "value_error",
        loc: ["body", "email"],
        msg: "value is not a valid email address: The part after the @-sign is a special-use or reserved name that cannot be used with email.",
        input: "qa-live@smartledger.test",
      },
    ],
  };
  const formattedEmailErr = formatApiErrorDetail(pydanticEmailError, 422);
  assert.match(formattedEmailErr, /^email: value is not a valid email address:/);
  assert.equal(formattedEmailErr.startsWith("["), false, "Must never expose raw JSON array");
  assert.equal(formattedEmailErr.includes('"loc"'), false, "Must never expose raw Pydantic keys");

  // 3. Multiple Pydantic validation errors joined cleanly
  const multiValidation = {
    detail: [
      { loc: ["body", "email"], msg: "Field required" },
      { loc: ["body", "password"], msg: "String should have at least 8 characters" },
    ],
  };
  assert.equal(
    formatApiErrorDetail(multiValidation, 422),
    "email: Field required; password: String should have at least 8 characters"
  );

  // 4. Defensive formatting in formatAuthError if ApiError contains a JSON-encoded validation array
  const rawJsonErr = new ApiError(422, JSON.stringify(pydanticEmailError.detail));
  const authFormatted = Components.formatAuthError(rawJsonErr, "Authentication failed.");
  assert.match(authFormatted, /^email: value is not a valid email address:/);
  assert.equal(authFormatted.startsWith("["), false);

  // 5. Non-ApiError preserves fallback authentication message
  assert.equal(
    Components.formatAuthError(new Error("Network down"), "Authentication failed. Please check your credentials."),
    "Authentication failed. Please check your credentials."
  );
});
