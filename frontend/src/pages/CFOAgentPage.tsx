import React, { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  Activity,
  Bot,
  CheckSquare,
  FileText,
  FlaskConical,
  LayoutDashboard,
  MessageSquare,
  PlusCircle,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import { PageHeader } from "../components/layout/PageHeader";
import { Badge } from "../components/ui/Badge";
import { KpiCard } from "../components/ui/KpiCard";
import { EmptyState, ErrorState, LoadingSkeleton } from "../components/ui/States";
import { AgentPlanTimeline } from "../components/cfo_agent/AgentPlanTimeline";
import {
  createApprovalCoordinator,
  createRequestGuard,
  createRunPollingController,
  type ApprovalCoordinatorState,
  type RunPollingController,
} from "../components/cfo_agent/asyncControllers";
import { BoardroomPanel } from "../components/cfo_agent/BoardroomPanel";
import { ChatPanel } from "../components/cfo_agent/ChatPanel";
import { EvidenceDrawer } from "../components/cfo_agent/EvidenceDrawer";
import { FindingsPanel } from "../components/cfo_agent/FindingsPanel";
import { InsightsCard } from "../components/cfo_agent/InsightsCard";
import { ObjectiveLauncher } from "../components/cfo_agent/ObjectiveLauncher";
import { RecommendationsApprovalQueue } from "../components/cfo_agent/RecommendationsApprovalQueue";
import { RegisteredToolsSummary } from "../components/cfo_agent/RegisteredToolsSummary";
import { ReportPreview } from "../components/cfo_agent/ReportPreview";
import { RunHistoryList } from "../components/cfo_agent/RunHistoryList";
import { ScenarioLab } from "../components/cfo_agent/ScenarioLab";
import { ToolCallsPanel } from "../components/cfo_agent/ToolCallsPanel";
import { WaterfallChart } from "../components/cfo_agent/WaterfallChart";
import {
  CFO_AGENT_DISCLAIMER_EN,
  POLL_INTERVAL_MS,
  canDecideApprovals,
  canRunAgent,
  findActiveCompanyRun,
  findPersistedChatTurnId,
  runStatusBadgeVariant,
  shouldPollRun,
} from "../components/cfo_agent/helpers";
import { useApp } from "../context/AppContext";
import { api, ApiError } from "../lib/api";
import {
  cfoAgentApi,
  formatUserFriendlyError,
} from "../lib/cfoAgentApi";
import { formatCurrency, formatDateTime, formatPercent } from "../lib/format";
import { tr } from "../lib/i18n";
import type {
  CFOAgentApprovalDecisionRequest,
  CFOAgentApprovalStatus,
  CFOAgentChatHistoryItem,
  CFOAgentChatRequest,
  CFOAgentEvidenceDetailResponse,
  CFOAgentInsightsResponse,
  CFOAgentRunCreateRequest,
  CFOAgentRunDetail,
  CFOAgentRunSummary,
  CFOAgentScenarioType,
  CFOAgentToolDescriptor,
  LocalAIHealthResponse,
  OverviewResponse,
  ToolEvidence,
  ToolResult,
} from "../types/api";

type WorkspaceTab =
  | "dashboard"
  | "investigation"
  | "chat"
  | "scenarios"
  | "approvals"
  | "report";

const TABS: Array<{
  id: WorkspaceTab;
  label: string;
  labelAr: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  { id: "dashboard", label: "Dashboard", labelAr: "لوحة القيادة", icon: LayoutDashboard },
  { id: "investigation", label: "Investigation", labelAr: "التحقيقات", icon: Bot },
  { id: "chat", label: "CFO Chat", labelAr: "محادثة المدير المالي", icon: MessageSquare },
  { id: "scenarios", label: "Scenario Lab", labelAr: "مختبر السيناريوهات (OR)", icon: FlaskConical },
  { id: "approvals", label: "Approvals", labelAr: "الاعتمادات", icon: CheckSquare },
  { id: "report", label: "Executive Report", labelAr: "التقرير التنفيذي", icon: FileText },
];

const EMPTY_APPROVALS_STATE: ApprovalCoordinatorState = {
  approvals: [],
  pendingApprovals: [],
  pendingCount: 0,
};

export const CFOAgentPage: React.FC = () => {
  const { activeCompany, dateRange, currency, dataVersion, language } = useApp();
  const [searchParams] = useSearchParams();
  const demoModeEnabled = searchParams.get("demo") === "1";

  const [activeTab, setActiveTab] = useState<WorkspaceTab>("dashboard");
  const [prefillObjective, setPrefillObjective] = useState<string | undefined>(undefined);

  // Financial Health Overview & Local AI Health
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [overviewLoading, setOverviewLoading] = useState(false);
  const [overviewError, setOverviewError] = useState<string | null>(null);
  const [aiHealth, setAiHealth] = useState<LocalAIHealthResponse | null>(null);

  // Tools catalog
  const [tools, setTools] = useState<CFOAgentToolDescriptor[]>([]);
  const [toolsLoading, setToolsLoading] = useState(false);
  const [toolsError, setToolsError] = useState<string | null>(null);

  // Runs & Selected Run Detail
  const [runs, setRuns] = useState<CFOAgentRunSummary[]>([]);
  const [runsTotal, setRunsTotal] = useState(0);
  const [runsPage, setRunsPage] = useState(1);
  const [runsLoading, setRunsLoading] = useState(false);
  const [runsError, setRunsError] = useState<string | null>(null);

  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [selectedRun, setSelectedRun] = useState<CFOAgentRunDetail | null>(null);
  const [runLoading, setRunLoading] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  const [createRunSubmitting, setCreateRunSubmitting] = useState(false);
  const [createRunError, setCreateRunError] = useState<string | null>(null);
  const [cancellingRun, setCancellingRun] = useState(false);
  const [deletingRunId, setDeletingRunId] = useState<string | null>(null);

  // Evidence Drawer
  const [evidenceTarget, setEvidenceTarget] = useState<{ runId: string; evidenceId: string } | null>(
    null
  );
  const [evidenceData, setEvidenceData] = useState<CFOAgentEvidenceDetailResponse | null>(null);
  const [evidenceLoading, setEvidenceLoading] = useState(false);
  const [evidenceError, setEvidenceError] = useState<string | null>(null);

  // Insights
  const [insightsData, setInsightsData] = useState<CFOAgentInsightsResponse | null>(null);
  const [insightsLoading, setInsightsLoading] = useState(false);
  const [insightsError, setInsightsError] = useState<string | null>(null);

  // Approvals (visible filtered list + independent authoritative pending count/items)
  const [approvalsState, setApprovalsState] =
    useState<ApprovalCoordinatorState>(EMPTY_APPROVALS_STATE);
  const [approvalsLoading, setApprovalsLoading] = useState(false);
  const [approvalsError, setApprovalsError] = useState<string | null>(null);
  const [approvalFilter, setApprovalFilter] = useState<CFOAgentApprovalStatus | "all">("all");
  const [submittingApprovalId, setSubmittingApprovalId] = useState<string | null>(null);
  const [approvalDecisionError, setApprovalDecisionError] = useState<string | null>(null);

  // Chat (liveExtras strictly keyed by persisted backend message ID)
  const [chatHistory, setChatHistory] = useState<CFOAgentChatHistoryItem[]>([]);
  const [chatLiveExtras, setChatLiveExtras] = useState<
    Record<string, { evidence: ToolEvidence[]; warnings: string[] }>
  >({});
  const [chatLoading, setChatLoading] = useState(false);
  const [chatSending, setChatSending] = useState(false);
  const [chatHistoryError, setChatHistoryError] = useState<string | null>(null);
  const [chatSendError, setChatSendError] = useState<string | null>(null);

  // Scenarios
  const [scenarioRunning, setScenarioRunning] = useState(false);
  const [scenarioError, setScenarioError] = useState<string | null>(null);
  const [scenarioResult, setScenarioResult] = useState<ToolResult | null>(null);

  // Generation guards & latest-state refs for stale-response protection (H-3 / H-4)
  const companyGuardRef = useRef(createRequestGuard());
  const runGuardRef = useRef(createRequestGuard());
  const runsListGuardRef = useRef(createRequestGuard());
  const evidenceGuardRef = useRef(createRequestGuard());
  const overviewGuardRef = useRef(createRequestGuard());
  const insightsGuardRef = useRef(createRequestGuard());
  const approvalsGuardRef = useRef(createRequestGuard());
  const chatGuardRef = useRef(createRequestGuard());

  const selectedRunIdRef = useRef<string | null>(null);
  const runsPageRef = useRef(1);
  const approvalFilterRef = useRef<CFOAgentApprovalStatus | "all">("all");
  const approvalsStateRef = useRef<ApprovalCoordinatorState>(EMPTY_APPROVALS_STATE);
  const chatHistoryRef = useRef<CFOAgentChatHistoryItem[]>([]);
  const chatSendInFlightRef = useRef(false);
  const pollingControllerRef = useRef<RunPollingController | null>(null);
  const loadRunsRef = useRef<(page?: number, autoSelectFirst?: boolean) => Promise<void>>(
    async () => undefined
  );
  const refreshApprovalsRef = useRef<() => Promise<void>>(async () => undefined);

  selectedRunIdRef.current = selectedRunId;
  runsPageRef.current = runsPage;
  approvalFilterRef.current = approvalFilter;
  approvalsStateRef.current = approvalsState;
  chatHistoryRef.current = chatHistory;

  const companyId = activeCompany?.id ?? null;
  const userRole = activeCompany?.role ?? null;
  const selectedRunStatus = selectedRun?.status ?? null;

  const loadRunDetail = useCallback(async (runId: string) => {
    const companyToken = companyGuardRef.current.current();
    const runToken = runGuardRef.current.next();
    setRunLoading(true);
    setRunError(null);
    try {
      const detail = await cfoAgentApi.getRun(runId);
      if (
        !companyGuardRef.current.isCurrent(companyToken) ||
        !runGuardRef.current.isCurrent(runToken)
      ) {
        return;
      }
      setSelectedRun(detail);
    } catch (err) {
      if (
        !companyGuardRef.current.isCurrent(companyToken) ||
        !runGuardRef.current.isCurrent(runToken)
      ) {
        return;
      }
      setRunError(formatUserFriendlyError(err));
    } finally {
      if (
        companyGuardRef.current.isCurrent(companyToken) &&
        runGuardRef.current.isCurrent(runToken)
      ) {
        setRunLoading(false);
      }
    }
  }, []);

  const approvalCoordinatorRef = useRef(
    createApprovalCoordinator({
      listApprovals: (params) => cfoAgentApi.listApprovals(params),
      decideApproval: (approvalId, payload) => cfoAgentApi.decideApproval(approvalId, payload),
      onRefreshRun: async () => {
        const currentRunId = selectedRunIdRef.current;
        if (currentRunId) {
          await loadRunDetail(currentRunId);
        }
      },
    })
  );

  const loadRuns = useCallback(
    async (page = runsPageRef.current, selectFirstIfEmpty = false) => {
      if (!companyId) return;
      const companyToken = companyGuardRef.current.current();
      const listToken = runsListGuardRef.current.next();
      setRunsLoading(true);
      setRunsError(null);
      try {
        const res = await cfoAgentApi.listRuns({ page, page_size: 10 });
        if (
          !companyGuardRef.current.isCurrent(companyToken) ||
          !runsListGuardRef.current.isCurrent(listToken)
        ) {
          return;
        }
        setRuns(res.items);
        setRunsTotal(res.total);
        if (selectFirstIfEmpty && res.items.length > 0) {
          const firstId = res.items[0].id;
          setSelectedRunId(firstId);
          selectedRunIdRef.current = firstId;
          await loadRunDetail(firstId);
        }
      } catch (err) {
        if (
          !companyGuardRef.current.isCurrent(companyToken) ||
          !runsListGuardRef.current.isCurrent(listToken)
        ) {
          return;
        }
        setRunsError(formatUserFriendlyError(err));
      } finally {
        if (
          companyGuardRef.current.isCurrent(companyToken) &&
          runsListGuardRef.current.isCurrent(listToken)
        ) {
          setRunsLoading(false);
        }
      }
    },
    [companyId, loadRunDetail]
  );

  const loadApprovals = useCallback(
    async (filter: CFOAgentApprovalStatus | "all" = approvalFilterRef.current) => {
      if (!companyId) return;
      const companyToken = companyGuardRef.current.current();
      const approvalsToken = approvalsGuardRef.current.next();
      setApprovalsLoading(true);
      setApprovalsError(null);
      try {
        const nextState = await approvalCoordinatorRef.current.loadForFilter(
          filter,
          approvalsStateRef.current
        );
        if (
          !companyGuardRef.current.isCurrent(companyToken) ||
          !approvalsGuardRef.current.isCurrent(approvalsToken)
        ) {
          return;
        }
        setApprovalsState(nextState);
      } catch (err) {
        if (
          !companyGuardRef.current.isCurrent(companyToken) ||
          !approvalsGuardRef.current.isCurrent(approvalsToken)
        ) {
          return;
        }
        setApprovalsError(formatUserFriendlyError(err));
      } finally {
        if (
          companyGuardRef.current.isCurrent(companyToken) &&
          approvalsGuardRef.current.isCurrent(approvalsToken)
        ) {
          setApprovalsLoading(false);
        }
      }
    },
    [companyId]
  );

  const refreshApprovalsAfterRunChange = useCallback(async () => {
    if (!companyId) return;
    const companyToken = companyGuardRef.current.current();
    const approvalsToken = approvalsGuardRef.current.next();
    try {
      const nextState = await approvalCoordinatorRef.current.refreshAfterMutation(
        approvalFilterRef.current,
        approvalsStateRef.current
      );
      if (
        !companyGuardRef.current.isCurrent(companyToken) ||
        !approvalsGuardRef.current.isCurrent(approvalsToken)
      ) {
        return;
      }
      setApprovalsState(nextState);
    } catch (err) {
      if (
        !companyGuardRef.current.isCurrent(companyToken) ||
        !approvalsGuardRef.current.isCurrent(approvalsToken)
      ) {
        return;
      }
      setApprovalsError(formatUserFriendlyError(err));
    }
  }, [companyId]);

  const loadInsights = useCallback(async () => {
    if (!companyId) return;
    const companyToken = companyGuardRef.current.current();
    const insightsToken = insightsGuardRef.current.next();
    setInsightsLoading(true);
    setInsightsError(null);
    try {
      const res = await cfoAgentApi.getInsights({
        start_date: dateRange.startDate,
        end_date: dateRange.endDate,
        currency,
      });
      if (
        !companyGuardRef.current.isCurrent(companyToken) ||
        !insightsGuardRef.current.isCurrent(insightsToken)
      ) {
        return;
      }
      setInsightsData(res);
    } catch (err) {
      if (
        !companyGuardRef.current.isCurrent(companyToken) ||
        !insightsGuardRef.current.isCurrent(insightsToken)
      ) {
        return;
      }
      setInsightsError(formatUserFriendlyError(err));
    } finally {
      if (
        companyGuardRef.current.isCurrent(companyToken) &&
        insightsGuardRef.current.isCurrent(insightsToken)
      ) {
        setInsightsLoading(false);
      }
    }
  }, [companyId, dateRange.startDate, dateRange.endDate, currency]);

  const loadOverview = useCallback(async () => {
    if (!companyId) return;
    const companyToken = companyGuardRef.current.current();
    const overviewToken = overviewGuardRef.current.next();
    setOverviewLoading(true);
    setOverviewError(null);
    try {
      const res = await api.getOverview({
        start_date: dateRange.startDate,
        end_date: dateRange.endDate,
        currency,
      });
      if (
        !companyGuardRef.current.isCurrent(companyToken) ||
        !overviewGuardRef.current.isCurrent(overviewToken)
      ) {
        return;
      }
      setOverview(res);
    } catch (err) {
      if (
        !companyGuardRef.current.isCurrent(companyToken) ||
        !overviewGuardRef.current.isCurrent(overviewToken)
      ) {
        return;
      }
      setOverviewError(
        err instanceof ApiError ? err.detail : "Unable to load financial health overview."
      );
    } finally {
      if (
        companyGuardRef.current.isCurrent(companyToken) &&
        overviewGuardRef.current.isCurrent(overviewToken)
      ) {
        setOverviewLoading(false);
      }
    }
  }, [companyId, dateRange.startDate, dateRange.endDate, currency]);

  const loadChatHistory = useCallback(async () => {
    if (!companyId) return;
    const companyToken = companyGuardRef.current.current();
    const chatToken = chatGuardRef.current.next();
    setChatLoading(true);
    setChatHistoryError(null);
    try {
      const res = await cfoAgentApi.getChatHistory({ page: 1, page_size: 50 });
      if (
        !companyGuardRef.current.isCurrent(companyToken) ||
        !chatGuardRef.current.isCurrent(chatToken)
      ) {
        return;
      }
      setChatHistory(res.items);
    } catch (err) {
      if (
        !companyGuardRef.current.isCurrent(companyToken) ||
        !chatGuardRef.current.isCurrent(chatToken)
      ) {
        return;
      }
      setChatHistoryError(formatUserFriendlyError(err));
    } finally {
      if (
        companyGuardRef.current.isCurrent(companyToken) &&
        chatGuardRef.current.isCurrent(chatToken)
      ) {
        setChatLoading(false);
      }
    }
  }, [companyId]);

  const loadToolsAndHealth = useCallback(async () => {
    if (!companyId) return;
    const companyToken = companyGuardRef.current.current();
    setToolsLoading(true);
    setToolsError(null);
    try {
      const [toolsRes, healthRes] = await Promise.allSettled([
        cfoAgentApi.listTools(),
        api.getLocalAIHealth(),
      ]);
      if (!companyGuardRef.current.isCurrent(companyToken)) {
        return;
      }
      if (toolsRes.status === "fulfilled") {
        setTools(toolsRes.value);
        setToolsError(null);
      } else {
        setTools([]);
        setToolsError(formatUserFriendlyError(toolsRes.reason));
      }
      if (healthRes.status === "fulfilled") {
        setAiHealth(healthRes.value);
      } else {
        setAiHealth(null);
      }
    } finally {
      if (companyGuardRef.current.isCurrent(companyToken)) {
        setToolsLoading(false);
      }
    }
  }, [companyId]);

  // Keep latest callbacks accessible to long-lived polling controller without stale closures (H-3)
  loadRunsRef.current = loadRuns;
  refreshApprovalsRef.current = refreshApprovalsAfterRunChange;

  // Invalidate all in-flight requests and stop polling on unmount
  useEffect(() => {
    const companyGuard = companyGuardRef.current;
    const runGuard = runGuardRef.current;
    const runsListGuard = runsListGuardRef.current;
    const evidenceGuard = evidenceGuardRef.current;
    const overviewGuard = overviewGuardRef.current;
    const insightsGuard = insightsGuardRef.current;
    const approvalsGuard = approvalsGuardRef.current;
    const chatGuard = chatGuardRef.current;
    return () => {
      pollingControllerRef.current?.stop();
      chatSendInFlightRef.current = false;
      companyGuard.invalidate();
      runGuard.invalidate();
      runsListGuard.invalidate();
      evidenceGuard.invalidate();
      overviewGuard.invalidate();
      insightsGuard.invalidate();
      approvalsGuard.invalidate();
      chatGuard.invalidate();
    };
  }, []);

  // Reset and reload ONCE when company or dataVersion changes (H-3 & H-4)
  useEffect(() => {
    pollingControllerRef.current?.stop();
    chatSendInFlightRef.current = false;
    companyGuardRef.current.next();
    runGuardRef.current.invalidate();
    runsListGuardRef.current.invalidate();
    evidenceGuardRef.current.invalidate();
    overviewGuardRef.current.invalidate();
    insightsGuardRef.current.invalidate();
    approvalsGuardRef.current.invalidate();
    chatGuardRef.current.invalidate();

    // Reset all loading flags so switching companies mid-request never leaves stuck spinners
    setOverviewLoading(false);
    setInsightsLoading(false);
    setToolsLoading(false);
    setToolsError(null);
    setTools([]);
    setRunsLoading(false);
    setRunLoading(false);
    setCreateRunSubmitting(false);
    setCancellingRun(false);
    setDeletingRunId(null);
    setEvidenceLoading(false);
    setApprovalsLoading(false);
    setSubmittingApprovalId(null);
    setChatLoading(false);
    setChatSending(false);
    setScenarioRunning(false);

    setSelectedRunId(null);
    selectedRunIdRef.current = null;
    setSelectedRun(null);
    setRuns([]);
    setRunsTotal(0);
    setRunsPage(1);
    runsPageRef.current = 1;
    setRunError(null);
    setCreateRunError(null);
    setScenarioResult(null);
    setScenarioError(null);
    setChatHistory([]);
    chatHistoryRef.current = [];
    setChatLiveExtras({});
    setChatSendError(null);
    setApprovalFilter("all");
    approvalFilterRef.current = "all";
    setApprovalsState(EMPTY_APPROVALS_STATE);
    approvalsStateRef.current = EMPTY_APPROVALS_STATE;
    setApprovalDecisionError(null);
    setEvidenceTarget(null);
    setEvidenceData(null);
    setEvidenceError(null);

    if (!companyId) return;
    void loadRuns(1, true);
    void loadApprovals("all");
    void loadChatHistory();
    void loadToolsAndHealth();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [companyId, dataVersion]);

  // Reload period/currency-scoped overview and insights when period or currency changes
  useEffect(() => {
    if (!companyId) return;
    void loadOverview();
    void loadInsights();
  }, [companyId, dataVersion, loadOverview, loadInsights]);

  // Stable polling lifecycle bound strictly to (companyId, selectedRunId, selectedRunStatus)
  useEffect(() => {
    if (!pollingControllerRef.current) {
      pollingControllerRef.current = createRunPollingController({
        pollIntervalMs: POLL_INTERVAL_MS,
        fetchRun: (runId) => cfoAgentApi.getRun(runId),
        onUpdate: (updated) => {
          if (selectedRunIdRef.current !== updated.id) return;
          setSelectedRun(updated);
        },
        onTerminal: async (updated) => {
          if (selectedRunIdRef.current !== updated.id) return;
          await Promise.all([
            loadRunsRef.current(runsPageRef.current, false),
            refreshApprovalsRef.current(),
          ]);
        },
        onError: (err) => {
          setRunError(formatUserFriendlyError(err));
        },
      });
    }

    const controller = pollingControllerRef.current;
    if (!companyId || !selectedRunId || !selectedRunStatus || !shouldPollRun({ status: selectedRunStatus })) {
      controller.stop();
      return;
    }

    controller.start(selectedRunId, selectedRunStatus);
  }, [companyId, selectedRunId, selectedRunStatus]);

  // Stop polling whenever companyId or selectedRunId changes
  useEffect(() => {
    return () => {
      pollingControllerRef.current?.stop();
    };
  }, [companyId, selectedRunId]);

  // Actions
  const handleStartRun = async (payload: CFOAgentRunCreateRequest) => {
    const companyToken = companyGuardRef.current.current();
    setCreateRunSubmitting(true);
    setCreateRunError(null);
    try {
      const created = await cfoAgentApi.createRun(payload);
      if (!companyGuardRef.current.isCurrent(companyToken)) return;
      setSelectedRunId(created.id);
      selectedRunIdRef.current = created.id;
      setActiveTab("investigation");
      await Promise.all([loadRunDetail(created.id), loadRuns(1, false)]);
      if (companyGuardRef.current.isCurrent(companyToken)) {
        setRunsPage(1);
      }
    } catch (err) {
      if (companyGuardRef.current.isCurrent(companyToken)) {
        setCreateRunError(formatUserFriendlyError(err));
      }
    } finally {
      if (companyGuardRef.current.isCurrent(companyToken)) {
        setCreateRunSubmitting(false);
      }
    }
  };

  const handleCancelRun = async (runId: string) => {
    const companyToken = companyGuardRef.current.current();
    setCancellingRun(true);
    setCreateRunError(null);
    try {
      await cfoAgentApi.cancelRun(runId);
      if (!companyGuardRef.current.isCurrent(companyToken)) return;
      const tasks: Array<Promise<void>> = [loadRuns(runsPageRef.current, false)];
      if (selectedRunIdRef.current === runId) {
        tasks.push(loadRunDetail(runId));
      }
      await Promise.all(tasks);
    } catch (err) {
      if (companyGuardRef.current.isCurrent(companyToken)) {
        setCreateRunError(formatUserFriendlyError(err));
      }
    } finally {
      if (companyGuardRef.current.isCurrent(companyToken)) {
        setCancellingRun(false);
      }
    }
  };

  const handleDeleteRun = async (runId: string) => {
    const companyToken = companyGuardRef.current.current();
    setDeletingRunId(runId);
    setRunsError(null);
    try {
      await cfoAgentApi.deleteRun(runId);
      if (!companyGuardRef.current.isCurrent(companyToken)) return;
      const wasSelected = selectedRunIdRef.current === runId;
      if (wasSelected) {
        pollingControllerRef.current?.stop();
        runGuardRef.current.invalidate();
        setSelectedRunId(null);
        selectedRunIdRef.current = null;
        setSelectedRun(null);
      }
      await loadRuns(runsPageRef.current, wasSelected);
    } catch (err) {
      if (companyGuardRef.current.isCurrent(companyToken)) {
        setRunsError(formatUserFriendlyError(err));
      }
    } finally {
      if (companyGuardRef.current.isCurrent(companyToken)) {
        setDeletingRunId(null);
      }
    }
  };

  const handleSelectRun = async (runId: string) => {
    pollingControllerRef.current?.stop();
    if (selectedRunIdRef.current !== runId) {
      evidenceGuardRef.current.invalidate();
      setEvidenceTarget(null);
      setEvidenceData(null);
      setEvidenceError(null);
      setEvidenceLoading(false);
    }
    setSelectedRunId(runId);
    selectedRunIdRef.current = runId;
    await loadRunDetail(runId);
  };

  const handleOpenEvidence = useCallback(async (runId: string, evidenceId: string) => {
    const companyToken = companyGuardRef.current.current();
    const evToken = evidenceGuardRef.current.next();
    setEvidenceTarget({ runId, evidenceId });
    setEvidenceData(null);
    setEvidenceLoading(true);
    setEvidenceError(null);
    try {
      const detail = await cfoAgentApi.getRunEvidence(runId, evidenceId);
      if (
        !companyGuardRef.current.isCurrent(companyToken) ||
        !evidenceGuardRef.current.isCurrent(evToken)
      ) {
        return;
      }
      setEvidenceData(detail);
    } catch (err) {
      if (
        !companyGuardRef.current.isCurrent(companyToken) ||
        !evidenceGuardRef.current.isCurrent(evToken)
      ) {
        return;
      }
      setEvidenceError(formatUserFriendlyError(err));
    } finally {
      if (
        companyGuardRef.current.isCurrent(companyToken) &&
        evidenceGuardRef.current.isCurrent(evToken)
      ) {
        setEvidenceLoading(false);
      }
    }
  }, []);

  const handleSendChat = async (payload: CFOAgentChatRequest): Promise<boolean> => {
    if (chatSendInFlightRef.current) return false;
    chatSendInFlightRef.current = true;
    const companyToken = companyGuardRef.current.current();
    const previousIds = new Set(chatHistoryRef.current.map((h) => h.id));
    setChatSending(true);
    setChatSendError(null);
    try {
      const reply = await cfoAgentApi.sendChat(payload);
      if (!companyGuardRef.current.isCurrent(companyToken)) return false;

      const historyRes = await cfoAgentApi.getChatHistory({ page: 1, page_size: 50 });
      if (!companyGuardRef.current.isCurrent(companyToken)) return false;

      setChatHistory(historyRes.items);
      const persistedId = findPersistedChatTurnId(previousIds, historyRes.items, payload, reply);
      if (persistedId) {
        setChatLiveExtras((prev) => ({
          ...prev,
          [persistedId]: { evidence: reply.evidence, warnings: reply.warnings },
        }));
      }
      return true;
    } catch (err) {
      if (companyGuardRef.current.isCurrent(companyToken)) {
        setChatSendError(formatUserFriendlyError(err));
      }
      return false;
    } finally {
      if (companyGuardRef.current.isCurrent(companyToken)) {
        chatSendInFlightRef.current = false;
        setChatSending(false);
      }
    }
  };

  const handleRunScenario = async (
    scenarioType: CFOAgentScenarioType,
    payload: Record<string, unknown>
  ) => {
    const companyToken = companyGuardRef.current.current();
    setScenarioRunning(true);
    setScenarioError(null);
    try {
      const res = await cfoAgentApi.runScenario(scenarioType, payload);
      if (!companyGuardRef.current.isCurrent(companyToken)) return;
      setScenarioResult(res);
    } catch (err) {
      if (companyGuardRef.current.isCurrent(companyToken)) {
        setScenarioError(formatUserFriendlyError(err));
      }
    } finally {
      if (companyGuardRef.current.isCurrent(companyToken)) {
        setScenarioRunning(false);
      }
    }
  };

  const handleApprovalFilterChange = (nextFilter: CFOAgentApprovalStatus | "all") => {
    setApprovalFilter(nextFilter);
    approvalFilterRef.current = nextFilter;
    void loadApprovals(nextFilter);
  };

  const handleSubmitApprovalDecision = async (
    approvalId: string,
    payload: CFOAgentApprovalDecisionRequest
  ) => {
    const companyToken = companyGuardRef.current.current();
    if (approvalCoordinatorRef.current.isDecisionInFlight(approvalId)) {
      return;
    }

    setSubmittingApprovalId(approvalId);
    setApprovalDecisionError(null);
    try {
      const outcome = await approvalCoordinatorRef.current.submitDecision(
        approvalId,
        payload,
        approvalFilterRef.current,
        approvalsStateRef.current
      );
      if (outcome.skipped || !companyGuardRef.current.isCurrent(companyToken)) {
        return;
      }
      if (outcome.ok) {
        setApprovalsState(outcome.nextState);
      } else {
        if (outcome.nextState) {
          setApprovalsState(outcome.nextState);
        }
        setApprovalDecisionError(formatUserFriendlyError(outcome.error));
      }
    } finally {
      if (companyGuardRef.current.isCurrent(companyToken)) {
        setSubmittingApprovalId(null);
      }
    }
  };

  const handleTriggerDemoWrongNumber = () => {
    if (findActiveCompanyRun(selectedRun, runs)) return;
    void handleStartRun({
      objective: "نقلل التسويق 15%؟",
      start_date: dateRange.startDate,
      end_date: dateRange.endDate,
      currency,
      allow_deterministic_fallback: true,
      decision: { category: "Marketing", change_pct: -15 },
      demo_plant_wrong_number: true,
    });
  };

  if (!activeCompany) {
    return (
      <div className="space-y-6">
        <PageHeader
          title={tr(language, "Autonomous CFO Agent", "وكيل المدير المالي الذكي")}
          subtitle={tr(
            language,
            "Deterministic financial intelligence, Boardroom synthesis, Scenario Lab, and safe approvals",
            "ذكاء مالي حتمي، مجلس إدارة متعدد الوكلاء، مختبر السيناريوهات وبحوث العمليات، واعتمادات آمنة"
          )}
        />
        <EmptyState
          title={tr(language, "No active company selected", "لم يتم اختيار شركة نشطة")}
          description={tr(
            language,
            "Select or create a company in the top bar to launch CFO Agent investigations.",
            "اختر أو أنشئ شركة من الشريط العلوي لبدء تحقيقات وكيل المدير المالي."
          )}
        />
      </div>
    );
  }

  const { approvals, pendingApprovals, pendingCount: pendingApprovalsCount } = approvalsState;
  const activeCompanyRun = findActiveCompanyRun(selectedRun, runs);

  return (
    <div className="space-y-5">
      <PageHeader
        title={tr(language, "Autonomous CFO Agent", "وكيل المدير المالي الذكي")}
        subtitle={tr(
          language,
          "Evidence-verified financial investigations, multi-role Boardroom debate, Scenario Lab, and safe approvals",
          "تحقيقات مالية موثقة بالأدلة، مناقشة مجلس الإدارة متعدد الأدوار، مختبر السيناريوهات، واعتمادات آمنة"
        )}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="neutral">{tr(language, "Role:", "الدور:")} {(userRole || "viewer").toUpperCase()}</Badge>
            {aiHealth && (
              <Badge
                variant={
                  aiHealth.status === "ready"
                    ? "success"
                    : aiHealth.status === "disabled"
                      ? "neutral"
                      : "warning"
                }
              >
                <Activity className="h-3 w-3" />
                {tr(language, "Local AI:", "الذكاء المحلي:")} {aiHealth.status}
              </Badge>
            )}
            <button
              type="button"
              onClick={() => {
                void loadOverview();
                void loadInsights();
                void loadRuns(runsPageRef.current, false);
                void refreshApprovalsAfterRunChange();
              }}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              {tr(language, "Refresh", "تحديث")}
            </button>
          </div>
        }
      />

      {/* Permanent Compliance Disclaimer */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-slate-50 px-4 py-2.5 text-xs text-slate-700">
        <span className="font-medium">
          {language === "ar"
            ? "جميع الحسابات المالية والأرقام ناتجة عن محرك حتمي وموثقة بأدلة من الدفاتر الفعلية — بدون تعديل تلقائي على القيود."
            : CFO_AGENT_DISCLAIMER_EN}
        </span>
      </div>

      {/* Workspace Tabs */}
      <div className="flex flex-wrap items-center gap-1.5 border-b border-slate-200 pb-3">
        {TABS.map(({ id, label, labelAr, icon: Icon }) => {
          const isActive = activeTab === id;
          return (
            <button
              key={id}
              type="button"
              onClick={() => setActiveTab(id)}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold transition-colors ${
                isActive
                  ? "bg-navy-900 text-white shadow-sm"
                  : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              <span>{language === "ar" ? labelAr : label}</span>
              {id === "approvals" && pendingApprovalsCount > 0 && (
                <span className="rounded-full bg-amber-500 px-1.5 py-0.5 text-[10px] font-bold text-white">
                  {pendingApprovalsCount}
                </span>
              )}
            </button>
          );
        })}
      </div>

      {/* TAB 1: CFO Intelligence Dashboard */}
      {activeTab === "dashboard" && (
        <div className="space-y-6">
          {/* Financial Health Overview */}
          <section className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-semibold text-slate-900">
                  Financial Health Overview ({currency})
                </h2>
                <Badge variant="info">ACTUAL</Badge>
              </div>
              {canRunAgent(userRole) && (
                <button
                  type="button"
                  onClick={() => setActiveTab("investigation")}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-navy-900 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-navy-800"
                >
                  <PlusCircle className="h-3.5 w-3.5" />
                  New Investigation
                </button>
              )}
            </div>

            {overviewError && (
              <ErrorState
                title="Unable to load financial health overview"
                message={overviewError}
                onRetry={loadOverview}
              />
            )}

            {overviewLoading && !overview ? (
              <LoadingSkeleton rows={2} />
            ) : overview && !overview.has_data ? (
              <EmptyState
                title="No posted financial data for this window"
                description={`No posted transactions were found for ${currency} between ${dateRange.startDate} and ${dateRange.endDate}.`}
              />
            ) : (
              overview && (
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                  <KpiCard
                    title="Total Revenue"
                    value={formatCurrency(overview.total_revenue, overview.currency)}
                    currency={overview.currency}
                    periodLabel={`${overview.start_date} → ${overview.end_date}`}
                    tone="accent"
                  />
                  <KpiCard
                    title="Total Expenses"
                    value={formatCurrency(overview.total_expenses, overview.currency)}
                    currency={overview.currency}
                    periodLabel={`${overview.start_date} → ${overview.end_date}`}
                  />
                  <KpiCard
                    title="Net Profit"
                    value={formatCurrency(overview.net_profit, overview.currency)}
                    currency={overview.currency}
                    subtitle={`Margin: ${formatPercent(overview.profit_margin_pct)}`}
                    tone={Number(overview.net_profit) >= 0 ? "positive" : "negative"}
                  />
                  <KpiCard
                    title="Cash Balance"
                    value={formatCurrency(overview.cash_balance, overview.currency)}
                    currency={overview.currency}
                    periodLabel={`${overview.start_date} → ${overview.end_date}`}
                  />
                </div>
              )
            )}
          </section>

          {/* Registered Canonical Tools Summary (dynamic from GET /cfo-agent/tools) */}
          <RegisteredToolsSummary
            tools={tools}
            loading={toolsLoading}
            error={toolsError}
            onRetry={() => void loadToolsAndHealth()}
          />

          {/* Insights + Pending Approvals */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
            <div className="lg:col-span-2">
              <InsightsCard
                data={insightsData}
                loading={insightsLoading}
                error={insightsError}
                canRun={canRunAgent(userRole)}
                onRetry={loadInsights}
                onInvestigateInsight={(title) => {
                  setPrefillObjective(title);
                  setActiveTab("investigation");
                }}
              />
            </div>

            {/* Pending Approvals Summary (Independent of Approvals Center Filter) */}
            <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <ShieldCheck className="h-4 w-4 text-slate-700" />
                  <h3 className="text-sm font-semibold text-slate-900">Pending Approvals</h3>
                </div>
                <Badge variant={pendingApprovalsCount > 0 ? "warning" : "success"}>
                  {pendingApprovalsCount} pending
                </Badge>
              </div>
              <p className="mt-1 text-xs text-slate-500">
                {canDecideApprovals(userRole)
                  ? "Review and decide proposed safe actions."
                  : "Read-only summary (Admin/Owner required to approve)."}
              </p>

              {pendingApprovals.length === 0 ? (
                <p className="mt-4 rounded-lg border border-dashed border-slate-200 p-4 text-center text-xs text-slate-500">
                  No pending approvals right now.
                </p>
              ) : (
                <ul className="mt-3 space-y-2">
                  {pendingApprovals.slice(0, 4).map((a) => (
                    <li
                      key={a.id}
                      className="rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-xs"
                    >
                      <div className="font-mono text-[10px] font-semibold text-slate-500">
                        {a.action_type}
                      </div>
                      <div className="mt-0.5 font-semibold text-slate-900" dir="auto">
                        {a.title}
                      </div>
                    </li>
                  ))}
                </ul>
              )}

              <button
                type="button"
                onClick={() => setActiveTab("approvals")}
                className="mt-4 w-full rounded-lg border border-slate-200 bg-white py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                Open Approvals Center
              </button>
            </section>
          </div>

          {/* Recent Investigations + Recent Findings */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-slate-900">
                  Recent Investigations ({runsTotal})
                </h3>
                <button
                  type="button"
                  onClick={() => setActiveTab("investigation")}
                  className="text-xs font-semibold text-blue-700 hover:underline"
                >
                  Open Workspace
                </button>
              </div>
              {runs.length === 0 ? (
                <p className="mt-4 text-xs text-slate-500">No investigations run yet.</p>
              ) : (
                <ul className="mt-3 space-y-2">
                  {runs.slice(0, 5).map((r) => (
                    <li key={r.id}>
                      <button
                        type="button"
                        onClick={() => {
                          void handleSelectRun(r.id);
                          setActiveTab("investigation");
                        }}
                        className="flex w-full items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50/70 p-3 text-left text-xs hover:border-blue-300"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="truncate font-semibold text-slate-900" dir="auto">
                            {r.objective}
                          </div>
                          <div className="mt-0.5 text-[11px] text-slate-500">
                            {r.period_start} → {r.period_end} ({r.currency}) ·{" "}
                            {formatDateTime(r.created_at)}
                          </div>
                        </div>
                        <Badge variant={runStatusBadgeVariant(r.status)}>{r.status}</Badge>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <FindingsPanel
              runId={selectedRun?.id ?? null}
              findings={selectedRun?.findings ?? []}
              toolCalls={selectedRun?.tool_calls}
              onOpenEvidence={handleOpenEvidence}
            />
          </div>
        </div>
      )}

      {/* TAB 2: Investigation Workspace */}
      {activeTab === "investigation" && (
        <div className="space-y-6">
          <ObjectiveLauncher
            defaultStartDate={dateRange.startDate}
            defaultEndDate={dateRange.endDate}
            defaultCurrency={currency}
            userRole={userRole}
            activeRun={activeCompanyRun}
            selectedRunId={selectedRunId}
            demoModeEnabled={demoModeEnabled}
            submitting={createRunSubmitting}
            cancelling={cancellingRun}
            error={createRunError}
            prefillObjective={prefillObjective}
            onStartRun={handleStartRun}
            onCancelRun={handleCancelRun}
            onSelectActiveRun={(runId) => void handleSelectRun(runId)}
          />

          {runError && (
            <ErrorState
              title="Unable to load investigation details"
              message={runError}
              onRetry={() => selectedRunId && void loadRunDetail(selectedRunId)}
            />
          )}

          <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
            <div className="space-y-6 xl:col-span-2">
              <AgentPlanTimeline run={selectedRun} loading={runLoading} />

              {selectedRun && (
                <>
                  {selectedRun.status === "completed" && (
                    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50/70 px-4 py-3">
                      <div className="text-xs text-emerald-900">
                        <span className="font-semibold">Investigation completed.</span> Explore all
                        7 verified sections in the interactive Executive Report.
                      </div>
                      <button
                        type="button"
                        onClick={() => setActiveTab("report")}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-navy-900 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-navy-800"
                      >
                        <FileText className="h-3.5 w-3.5" />
                        Open Executive Report
                      </button>
                    </div>
                  )}

                  <WaterfallChart
                    items={selectedRun.waterfall}
                    currency={selectedRun.currency}
                    period={selectedRun.period}
                    previousPeriod={selectedRun.previous_period}
                    runId={selectedRun.id}
                    onOpenEvidence={handleOpenEvidence}
                  />

                  <BoardroomPanel
                    runId={selectedRun.id}
                    agents={selectedRun.agents}
                    memo={selectedRun.memo}
                    verifierEvents={selectedRun.verifier_events}
                    demoModeEnabled={demoModeEnabled}
                    canRun={canRunAgent(userRole)}
                    hasActiveRun={Boolean(activeCompanyRun)}
                    onOpenEvidence={handleOpenEvidence}
                    onTriggerDemoWrongNumber={handleTriggerDemoWrongNumber}
                  />

                  <FindingsPanel
                    runId={selectedRun.id}
                    findings={selectedRun.findings}
                    toolCalls={selectedRun.tool_calls}
                    onOpenEvidence={handleOpenEvidence}
                  />

                  <ToolCallsPanel
                    runId={selectedRun.id}
                    toolCalls={selectedRun.tool_calls}
                    registeredTools={tools}
                    onOpenEvidence={handleOpenEvidence}
                  />
                </>
              )}
            </div>

            <div className="space-y-6">
              <RunHistoryList
                runs={runs}
                total={runsTotal}
                page={runsPage}
                pageSize={10}
                selectedRunId={selectedRunId}
                loading={runsLoading}
                error={runsError}
                userRole={userRole}
                deletingId={deletingRunId}
                onSelectRun={handleSelectRun}
                onPageChange={(nextPage) => {
                  setRunsPage(nextPage);
                  runsPageRef.current = nextPage;
                  void loadRuns(nextPage, false);
                }}
                onDeleteRun={handleDeleteRun}
                onRetry={() => void loadRuns(runsPageRef.current, false)}
              />
            </div>
          </div>
        </div>
      )}

      {/* TAB 3: CFO Chat */}
      {activeTab === "chat" && (
        <ChatPanel
          defaultStartDate={dateRange.startDate}
          defaultEndDate={dateRange.endDate}
          defaultCurrency={currency}
          userRole={userRole}
          history={chatHistory}
          liveExtras={chatLiveExtras}
          loadingHistory={chatLoading}
          sending={chatSending}
          historyError={chatHistoryError}
          sendError={chatSendError}
          onSendMessage={handleSendChat}
          onRetryHistory={loadChatHistory}
        />
      )}

      {/* TAB 4: Scenario Lab */}
      {activeTab === "scenarios" && (
        <ScenarioLab
          defaultStartDate={dateRange.startDate}
          defaultEndDate={dateRange.endDate}
          defaultCurrency={currency}
          running={scenarioRunning}
          error={scenarioError}
          result={scenarioResult}
          onRunScenario={handleRunScenario}
        />
      )}

      {/* TAB 5: Approvals Center */}
      {activeTab === "approvals" && (
        <RecommendationsApprovalQueue
          userRole={userRole}
          recommendations={selectedRun?.recommendations ?? []}
          findings={selectedRun?.findings ?? []}
          approvals={approvals}
          approvalsLoading={approvalsLoading}
          approvalsError={approvalsError}
          statusFilter={approvalFilter}
          submittingId={submittingApprovalId}
          decisionError={approvalDecisionError}
          onFilterChange={handleApprovalFilterChange}
          onRefreshApprovals={() => void loadApprovals(approvalFilterRef.current)}
          onSubmitDecision={handleSubmitApprovalDecision}
        />
      )}

      {/* TAB 6: Interactive Executive Report */}
      {activeTab === "report" && (
        <ReportPreview
          run={selectedRun}
          companyName={activeCompany.name}
          initialLanguage={language}
          onOpenEvidence={handleOpenEvidence}
        />
      )}

      {/* Global Evidence Drawer */}
      <EvidenceDrawer
        open={evidenceTarget !== null}
        evidenceId={evidenceTarget?.evidenceId ?? null}
        data={evidenceData}
        loading={evidenceLoading}
        error={evidenceError}
        onClose={() => setEvidenceTarget(null)}
        onRetry={() => {
          if (evidenceTarget) {
            void handleOpenEvidence(evidenceTarget.runId, evidenceTarget.evidenceId);
          }
        }}
      />
    </div>
  );
};
