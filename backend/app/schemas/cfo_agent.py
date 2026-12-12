"""
SmartLedger Autonomous CFO Agent — Pydantic v2 API Schemas (Person 3).

Imports all frozen contract models verbatim from `app.services.cfo_agent.contracts` (v1.1)
without redefining duplicates, and defines REST request/response envelopes for the
14 `/api/v1/cfo-agent` endpoints.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.services.cfo_agent.contracts import (
    CONTRACT_VERSION,
    FORMULA_VERSION,
    AgentClaim,
    Assumption,
    CFOAgentRunCreateRequest,
    ChatResponse,
    DecisionSpec,
    Fact,
    Finding,
    Memo,
    PeriodWindow,
    PlanStep,
    ProgressEvent,
    Recommendation,
    RunResult,
    ToolCallRecord,
    ToolEvidence,
    ToolResult,
    VerifierEvent,
    WaterfallItem,
)


class CFOAgentToolDescriptor(BaseModel):
    """Registered financial/OR tool metadata returned by `GET /tools`."""

    name: str
    description: str
    parameters: dict[str, Any] = Field(default_factory=dict)


class CFOAgentRecommendationDetail(Recommendation):
    """Persisted recommendation record extending frozen `Recommendation` with DB metadata."""

    id: uuid.UUID | None = None
    finding_id: uuid.UUID | None = None
    status: Literal["proposed", "pending_approval", "approved", "rejected"] = "proposed"
    approval_id: uuid.UUID | None = None


class CFOAgentApprovalItem(BaseModel):
    """Human-in-the-loop approval record returned by `GET /approvals` and `GET /runs/{id}`."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    run_id: uuid.UUID
    recommendation_id: uuid.UUID
    action_type: str
    title: str
    rationale: str = ""
    priority: str = "medium"
    status: Literal["pending", "approved", "rejected"]
    proposed_payload: dict[str, Any] = Field(default_factory=dict)
    requested_by_user_id: uuid.UUID | None = None
    decided_by_user_id: uuid.UUID | None = None
    decision_note: str | None = None
    decided_at: datetime | None = None
    executed_at: datetime | None = None
    execution_result: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime


class CFOAgentApprovalListResponse(BaseModel):
    """Paginated list of company approvals."""

    items: list[CFOAgentApprovalItem] = Field(default_factory=list)
    total: int = 0
    page: int = 1
    page_size: int = 50


class CFOAgentApprovalDecisionRequest(BaseModel):
    """Request body for `POST /approvals/{id}/decision`."""

    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject"]
    decision_note: str | None = Field(default=None, max_length=1000)


class CFOAgentRunSummary(BaseModel):
    """Compact run summary returned by `POST /runs`, `GET /runs`, and `POST /runs/{id}/cancel`."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    created_by_user_id: uuid.UUID | None = None
    objective: str
    currency: str
    period_start: date
    period_end: date
    decision: dict[str, Any] | None = None
    status: Literal["queued", "running", "completed", "failed", "cancelled"]
    execution_mode: Literal["local_ai", "deterministic_fallback"]
    model_name: str | None = None
    step_count: int = 0
    tool_call_count: int = 0
    executive_summary: str | None = None
    error_message: str | None = None
    warning_message: str | None = None
    cancel_requested: bool = False
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class CFOAgentRunListResponse(BaseModel):
    """Paginated run history response for `GET /runs`."""

    items: list[CFOAgentRunSummary] = Field(default_factory=list)
    total: int = 0
    page: int = 1
    page_size: int = 20


class CFOAgentRunDetail(CFOAgentRunSummary):
    """
    Full run detail returned by `GET /runs/{id}`.
    Exposes every frozen `RunResult` v1.1 field alongside persisted approvals & metadata.
    """

    contract_version: str = CONTRACT_VERSION
    formula_version: str = FORMULA_VERSION
    fallback_reason: str | None = None
    period: PeriodWindow
    previous_period: PeriodWindow | None = None
    steps: list[PlanStep] = Field(default_factory=list)
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    facts: list[Fact] = Field(default_factory=list)
    assumptions: list[Assumption] = Field(default_factory=list)
    waterfall: list[WaterfallItem] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    recommendations: list[CFOAgentRecommendationDetail] = Field(default_factory=list)
    approvals: list[CFOAgentApprovalItem] = Field(default_factory=list)
    agents: list[AgentClaim] = Field(default_factory=list)
    verifier_events: list[VerifierEvent] = Field(default_factory=list)
    memo: Memo | None = None
    insights: list[Finding] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    elapsed_ms: int = 0
    result: dict[str, Any] | None = None


class CFOAgentEvidenceDetailResponse(BaseModel):
    """Detailed tool call & evidence payload for `GET /runs/{id}/evidence/{eid}`."""

    run_id: uuid.UUID
    evidence_id: str
    step_index: int
    tool_name: str
    input_payload: dict[str, Any] = Field(default_factory=dict)
    output_summary: str = ""
    output_payload: dict[str, Any] = Field(default_factory=dict)
    ok: bool = True
    error_code: str | None = None
    error_message: str | None = None
    elapsed_ms: int = 0
    evidence: list[ToolEvidence] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    created_at: datetime


class CFOAgentChatRequest(BaseModel):
    """Request body for `POST /chat` (converts flat dates to `PeriodWindow` for P1)."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=1000)
    start_date: date
    end_date: date
    currency: str = Field(default="EGP", min_length=3, max_length=3)
    agent: Literal["auto", "cfo", "growth", "risk", "operations"] = "auto"
    run_id: uuid.UUID | None = None

    @field_validator("question")
    @classmethod
    def _clean_question(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("question must not be empty.")
        return cleaned

    @field_validator("currency")
    @classmethod
    def _upper_currency(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if len(cleaned) != 3 or not cleaned.isalpha():
            raise ValueError("currency must be a 3-letter ISO code.")
        return cleaned

    @model_validator(mode="after")
    def _validate_range(self) -> "CFOAgentChatRequest":
        if self.end_date < self.start_date:
            raise ValueError("end_date must be >= start_date.")
        if (self.end_date - self.start_date).days > 366:
            raise ValueError("Reporting window cannot exceed 366 days.")
        return self


class CFOAgentChatHistoryItem(BaseModel):
    """Persisted Financial Chat turn returned by `GET /chat/history`."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    user_id: uuid.UUID | None = None
    question: str
    question_type: Literal["descriptive", "diagnostic", "prescriptive"]
    answer: str
    evidence_ids: list[str] = Field(default_factory=list)
    abstained: bool = False
    missing: list[str] = Field(default_factory=list)
    currency: str
    period_start: date
    period_end: date
    created_at: datetime


class CFOAgentChatHistoryResponse(BaseModel):
    """Paginated chat history for `GET /chat/history`."""

    items: list[CFOAgentChatHistoryItem] = Field(default_factory=list)
    total: int = 0
    page: int = 1
    page_size: int = 50


class CFOAgentInsightsResponse(BaseModel):
    """Proactive verified insights response for `GET /insights`."""

    currency: str
    period: PeriodWindow
    result_type: Literal["actual", "estimated", "simulated"] = "actual"
    insights: list[Finding] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)


__all__ = [
    "CONTRACT_VERSION",
    "FORMULA_VERSION",
    "PeriodWindow",
    "ToolEvidence",
    "ToolResult",
    "PlanStep",
    "ToolCallRecord",
    "WaterfallItem",
    "Finding",
    "Recommendation",
    "AgentClaim",
    "VerifierEvent",
    "Memo",
    "DecisionSpec",
    "CFOAgentRunCreateRequest",
    "ProgressEvent",
    "RunResult",
    "ChatResponse",
    "CFOAgentToolDescriptor",
    "CFOAgentRecommendationDetail",
    "CFOAgentApprovalItem",
    "CFOAgentApprovalListResponse",
    "CFOAgentApprovalDecisionRequest",
    "CFOAgentRunSummary",
    "CFOAgentRunListResponse",
    "CFOAgentRunDetail",
    "CFOAgentEvidenceDetailResponse",
    "CFOAgentChatRequest",
    "CFOAgentChatHistoryItem",
    "CFOAgentChatHistoryResponse",
    "CFOAgentInsightsResponse",
]
