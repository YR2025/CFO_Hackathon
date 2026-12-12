"""
SmartLedger Autonomous CFO Agent — Frozen Shared Contracts (v1.1).

Single source of truth for P1 (Runtime), P2 (Financial Tools), P3 (DB & API),
P4 (Frontend API parity), and P5 (QA & Benchmark).

Reconciled against `docs/TEAM_PARALLEL_DEVELOPMENT_GUIDE.md` (v2.0, Section 8.2 & 11).
Do not modify field names or canonical tool names without team agreement.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Callable, Literal, Protocol, runtime_checkable

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from app.api.deps import TenantContext

CONTRACT_VERSION = "1.1"
FORMULA_VERSION = "1.3"

# Canonical 23 tool names (v1.3 adds get_change_drivers + estimate_marketing_response).
TOOL_NAMES: tuple[str, ...] = (
    # Core service wrappers (10)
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
    # Analytical & operations-research tools (13)
    "compare_periods",
    "get_waterfall",
    "get_change_drivers",
    "estimate_marketing_response",
    "simulate_change",
    "forecast",
    "monte_carlo",
    "sensitivity",
    "what_if",
    "budget_optimize",
    "roi_analysis",
    "pareto",
    "spc_check",
)

TOOL_NAMES_SET: frozenset[str] = frozenset(TOOL_NAMES)

# Reconciled Conflict #1: URL slugs used by P3/P4 `/scenarios/{type}` -> canonical TOOL_NAMES.
SCENARIO_TOOL_ALIASES: dict[str, str] = {
    "lp": "budget_optimize",
    "spc": "spc_check",
    "roi": "roi_analysis",
    "forecast": "forecast",
    "monte_carlo": "monte_carlo",
    "what_if": "what_if",
    "sensitivity": "sensitivity",
    "pareto": "pareto",
    "budget_optimize": "budget_optimize",
    "spc_check": "spc_check",
    "roi_analysis": "roi_analysis",
}

# Role-scoped tool allowlists enforced by Boardroom (v1.3 TOOL-06 removes budget_optimize from operations).
BOARDROOM_ROLE_TOOLS: dict[str, tuple[str, ...]] = {
    "cfo": ("get_budget_variance", "get_waterfall", "pareto", "get_change_drivers"),
    "growth": ("compare_periods", "forecast", "roi_analysis", "simulate_change", "estimate_marketing_response"),
    "risk": ("monte_carlo", "sensitivity", "what_if"),
    "operations": ("pareto", "spc_check", "get_change_drivers"),
}


class Fact(BaseModel):
    """Structured deterministic fact extracted from a tool result (v1.3 AI-01)."""

    key: str  # "F1", "F2", ...
    label: str
    label_ar: str = ""
    label_en: str = ""
    value: str | None = None
    kind: Literal["money", "pct", "count", "ratio", "category", "date"]
    currency: str | None = None
    period_start: date | None = None
    period_end: date | None = None
    evidence_id: str
    data_path: str = ""
    source: Literal["data", "assumption", "user"] = "data"
    is_ranking: bool = False


class TextSpan(BaseModel):
    """Character span mapping a rendered fact value back to its Fact key and evidence_id."""

    start: int = Field(ge=0)
    end: int = Field(ge=0)
    fact_key: str
    evidence_id: str


class RenderedText(BaseModel):
    """Rendered text produced strictly from `{Fn}` placeholders and deterministic Facts."""

    template: str
    text: str
    spans: list[TextSpan] = Field(default_factory=list)


class Assumption(BaseModel):
    """Explicit modeling assumption surfaced to the user (v1.3 G-3)."""

    name: str
    label: str = ""
    label_ar: str = ""
    label_en: str = ""
    value: str
    source: Literal["default", "user", "data", "data_estimate"] = "default"
    reliable: bool | None = None
    note: str = ""


class CoefficientPoint(BaseModel):
    """Single point in the Boardroom revenue_coefficient (rho) sensitivity scan."""

    rho: str
    label: str = ""
    revenue_delta: str
    profit_delta: str
    evidence_id: str = ""


class DrillDownItem(BaseModel):
    """Single level in a diagnostic Chat drill-down tree (metric -> category -> vendor -> tx)."""

    level: Literal["metric", "category", "vendor", "department", "customer", "transaction"]
    label: str
    previous: str | None = None
    current: str | None = None
    delta: str | None = None
    share_of_change_pct: str | None = None
    evidence_id: str = ""
    record_ids: list[str] = Field(default_factory=list)


class PeriodWindow(BaseModel):
    """Explicit reporting date range (inclusive)."""

    start_date: date
    end_date: date

    @model_validator(mode="after")
    def _validate_range(self) -> "PeriodWindow":
        if self.end_date < self.start_date:
            raise ValueError("end_date must be greater than or equal to start_date.")
        return self


class PeriodArgs(BaseModel):
    """Two-period comparison arguments used by compare_periods and get_waterfall."""

    model_config = ConfigDict(extra="forbid")

    period_a_start: date
    period_a_end: date
    period_b_start: date
    period_b_end: date
    currency: str = Field(default="EGP", min_length=3, max_length=3)

    @field_validator("currency")
    @classmethod
    def _upper_currency(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if len(cleaned) != 3 or not cleaned.isalpha():
            raise ValueError("currency must be a 3-letter ISO code.")
        return cleaned

    @model_validator(mode="after")
    def _validate_periods(self) -> "PeriodArgs":
        if self.period_a_end < self.period_a_start:
            raise ValueError("period_a_end must be >= period_a_start.")
        if self.period_b_end < self.period_b_start:
            raise ValueError("period_b_end must be >= period_b_start.")
        return self


class ToolEvidence(BaseModel):
    """Structured deterministic evidence returned by a financial tool."""

    source_type: str
    label: str
    record_ids: list[str] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)


# Alias exported for convenience across consumers.
Evidence = ToolEvidence


class ToolResult(BaseModel):
    """Standard response envelope returned by every registered financial tool."""

    tool_name: str
    ok: bool = True
    currency: str | None = None
    period: PeriodWindow | None = None
    summary: str = ""
    data: dict[str, Any] = Field(default_factory=dict)
    evidence: list[ToolEvidence] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None


class PlanStep(BaseModel):
    """Execution plan step persisted in cfo_agent_plan_steps and streamed via on_progress."""

    step_index: int = Field(ge=0)
    title: str
    status: Literal["pending", "running", "completed", "skipped", "failed"] = "pending"
    rationale: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None


class ToolCallRecord(BaseModel):
    """Recorded tool invocation tagged with deterministic evidence_id (E1..En)."""

    evidence_id: str
    step_index: int = Field(default=0, ge=0)
    tool_name: str
    input_payload: dict[str, Any] = Field(default_factory=dict)
    output_summary: str = ""
    output_payload: dict[str, Any] = Field(default_factory=dict)
    ok: bool = True
    error_code: str | None = None
    error_message: str | None = None
    elapsed_ms: int = Field(default=0, ge=0)
    evidence: list[ToolEvidence] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class WaterfallItem(BaseModel):
    """Single bar in the profit bridge waterfall (values in full currency Decimal strings)."""

    label: str
    type: Literal["start", "delta", "end"]
    value: str
    evidence_id: str | None = None


class Finding(BaseModel):
    """Evidence-backed financial finding with explicit period and currency."""

    severity: Literal["info", "low", "medium", "high", "critical"] = "medium"
    category: str
    title: str
    detail: str
    detail_rendered: RenderedText | None = None
    fact_keys: list[str] = Field(default_factory=list)
    currency: str
    period_start: date
    period_end: date
    evidence_ids: list[str] = Field(default_factory=list)


class Recommendation(BaseModel):
    """Actionable CFO recommendation with explicit approval requirement."""

    priority: Literal["low", "medium", "high", "critical"] = "medium"
    action_type: str
    title: str
    rationale: str
    rationale_rendered: RenderedText | None = None
    fact_keys: list[str] = Field(default_factory=list)
    requires_approval: bool = True
    proposed_payload: dict[str, Any] = Field(default_factory=dict)
    finding_index: int | None = None


class AgentClaim(BaseModel):
    """Single Boardroom agent statement verified by pure-code verifier.py."""

    model_config = ConfigDict(populate_by_name=True)

    role: Literal["cfo", "growth", "risk", "operations"]
    decision: str
    round: int = Field(default=1, ge=1, le=2)
    stance: Literal["support", "oppose", "caution", "alternative"]
    claim: str
    claim_rendered: RenderedText | None = None
    fact_keys: list[str] = Field(default_factory=list)
    responds_to: str | None = None
    confidence: float = Field(default=0.75, ge=0.0, le=1.0)
    objection_to_me: str = Field(
        default="",
        validation_alias=AliasChoices("objection_to_me", "strongest_objection_to_me"),
    )
    evidence_ids: list[str] = Field(default_factory=list)
    accepted: bool = True


# Canonical alias referenced in P1 prompt & Master Guide.
BoardroomAgentMessage = AgentClaim


class VerifierEvent(BaseModel):
    """Immutable audit event recorded whenever verifier.py rejects or replaces a claim."""

    role: str
    original_text: str
    errors: list[str] = Field(default_factory=list)
    replaced_with: str


class Memo(BaseModel):
    """Final Moderator Boardroom memo assembled in deterministic code and verified."""

    recommendation: str
    recommendation_rendered: RenderedText | None = None
    agreed: list[str] = Field(default_factory=list)
    disagreements: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    assumptions_detail: list[Assumption] = Field(default_factory=list)
    structured_assumptions: list[Assumption] = Field(default_factory=list)
    coefficient_scan: list[CoefficientPoint] = Field(default_factory=list)
    breakeven_coefficient: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.75, ge=0.0, le=1.0)
    consensus_pct: int = Field(default=0, ge=0, le=100)


# Canonical alias referenced in P1 prompt & Master Guide.
BoardroomMemo = Memo


class DecisionSpec(BaseModel):
    """Optional structured decision target (e.g., cut Marketing by 15%)."""

    category: str = Field(min_length=1, max_length=120)
    change_pct: Decimal = Field(ge=Decimal("-100"), le=Decimal("100"))


class CFOAgentRunCreateRequest(BaseModel):
    """Request contract for launching a CFO Agent investigation run."""

    objective: str = Field(min_length=1, max_length=1000)
    start_date: date
    end_date: date
    currency: str = Field(default="EGP", min_length=3, max_length=3)
    allow_deterministic_fallback: bool = True
    decision: DecisionSpec | None = None
    revenue_coefficient: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("10"))
    mode: Literal["boardroom", "single_agent"] = "boardroom"
    demo_plant_wrong_number: bool = False

    @field_validator("objective")
    @classmethod
    def _clean_objective(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("objective must not be empty.")
        return cleaned

    @field_validator("currency")
    @classmethod
    def _upper_currency(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if len(cleaned) != 3 or not cleaned.isalpha():
            raise ValueError("currency must be a 3-letter ISO code.")
        return cleaned

    @model_validator(mode="after")
    def _validate_dates(self) -> "CFOAgentRunCreateRequest":
        if self.end_date < self.start_date:
            raise ValueError("end_date must be >= start_date.")
        if (self.end_date - self.start_date).days > 366:
            raise ValueError("Reporting window cannot exceed 366 days.")
        return self


class AgentActionEnvelope(BaseModel):
    """Strict structured JSON protocol returned by local LLM during Phase B."""

    action: Literal["call_tool", "conclude", "abstain"]
    reasoning: str = ""
    tool_name: str | None = None
    tool_args: dict[str, Any] = Field(default_factory=dict)
    executive_summary: str | None = None
    findings: list[Finding] = Field(default_factory=list)
    recommendations: list[Recommendation] = Field(default_factory=list)
    abstain: bool = False
    missing: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _normalize_abstain(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if data.get("abstain") is True and "action" not in data:
                data = {**data, "action": "abstain"}
            if isinstance(data.get("missing"), str):
                data = {**data, "missing": [data["missing"]]}
        return data

    @model_validator(mode="after")
    def _validate_action_fields(self) -> "AgentActionEnvelope":
        if self.action == "call_tool":
            if not self.tool_name or not self.tool_name.strip():
                raise ValueError("call_tool action requires non-empty tool_name.")
            # Security invariant: LLM must never supply company_id in tool_args.
            if "company_id" in self.tool_args:
                raise ValueError("LLM tool_args must never contain company_id.")
        elif self.action == "abstain":
            self.abstain = True
        return self


class ProgressEvent(BaseModel):
    """Structured progress update passed to P3's `on_progress` callback."""

    event_type: Literal[
        "run_started",
        "step_started",
        "step_completed",
        "step_failed",
        "tool_called",
        "boardroom_update",
        "verifier_event",
        "run_completed",
        "run_cancelled",
        "run_failed",
    ]
    stage: Literal["investigation", "boardroom", "synthesis", "verification"] | None = None
    status: Literal["queued", "running", "completed", "failed", "cancelled"] = "running"
    step_index: int = Field(default=0, ge=0)
    step_title: str | None = None
    step_status: Literal["pending", "running", "completed", "skipped", "failed"] | None = None
    agent: str | None = None
    round: int | None = None
    elapsed_ms: int = Field(default=0, ge=0)
    tool_call: ToolCallRecord | None = None
    message: str = ""
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class RunResult(BaseModel):
    """Canonical final result structure returned by run_agent(...) and persisted by P3."""

    contract_version: str = CONTRACT_VERSION
    formula_version: str = FORMULA_VERSION
    status: Literal["completed", "failed", "cancelled"] = "completed"
    execution_mode: Literal["local_ai", "deterministic_fallback"] = "deterministic_fallback"
    fallback_reason: str | None = None
    model_name: str | None = None
    currency: str
    period: PeriodWindow
    previous_period: PeriodWindow | None = None
    executive_summary: str = ""
    steps: list[PlanStep] = Field(default_factory=list)
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    facts: list[Fact] = Field(default_factory=list)
    assumptions: list[Assumption] = Field(default_factory=list)
    waterfall: list[WaterfallItem] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    recommendations: list[Recommendation] = Field(default_factory=list)
    agents: list[AgentClaim] = Field(default_factory=list)
    verifier_events: list[VerifierEvent] = Field(default_factory=list)
    memo: Memo | None = None
    insights: list[Finding] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error_message: str | None = None
    elapsed_ms: int = Field(default=0, ge=0)


class ChatResponse(BaseModel):
    """Structured Financial Chat response with verified evidence or explicit abstention."""

    answer: str
    answer_rendered: RenderedText | None = None
    role: str | None = None
    question_type: Literal["descriptive", "diagnostic", "prescriptive"] = "descriptive"
    evidence_ids: list[str] = Field(default_factory=list)
    evidence: list[ToolEvidence] = Field(default_factory=list)
    drill_down: list[DrillDownItem] = Field(default_factory=list)
    recommendations: list[Recommendation] = Field(default_factory=list)
    facts: list[Fact] = Field(default_factory=list)
    abstained: bool = False
    missing: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class AgentRunState(BaseModel):
    """Mutable in-memory execution state tracked during a single CFO Agent run."""

    objective: str
    currency: str
    period: PeriodWindow
    previous_period: PeriodWindow | None = None
    decision: DecisionSpec | None = None
    revenue_coefficient: Decimal | None = None
    mode: Literal["boardroom", "single_agent"] = "boardroom"
    demo_plant_wrong_number: bool = False
    status: Literal["queued", "running", "completed", "failed", "cancelled"] = "queued"
    execution_mode: Literal["local_ai", "deterministic_fallback"] = "deterministic_fallback"
    fallback_reason: str | None = None
    model_name: str | None = None
    step_count: int = 0
    tool_call_count: int = 0
    llm_call_count: int = 0
    max_steps: int = 6
    max_tool_calls: int = 12
    max_llm_calls: int = 10
    started_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    steps: list[PlanStep] = Field(default_factory=list)
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    facts: list[Fact] = Field(default_factory=list)
    assumptions: list[Assumption] = Field(default_factory=list)
    waterfall: list[WaterfallItem] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    recommendations: list[Recommendation] = Field(default_factory=list)
    agents: list[AgentClaim] = Field(default_factory=list)
    verifier_events: list[VerifierEvent] = Field(default_factory=list)
    memo: Memo | None = None
    insights: list[Finding] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    executive_summary: str = ""
    error_message: str | None = None


@runtime_checkable
class ToolRegistryProtocol(Protocol):
    """Minimal registry interface implemented by P2's ToolRegistry and P1's MockToolRegistry."""

    def list(self) -> list[dict[str, Any]]: ...

    def execute_tool(
        self,
        db: Session | None,
        ctx: TenantContext,
        name: str,
        raw_args: dict[str, Any],
    ) -> ToolResult: ...


ProgressCallback = Callable[[dict[str, Any]], None]
CancelChecker = Callable[[], bool]
