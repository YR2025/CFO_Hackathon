"""
SmartLedger Autonomous CFO Agent — Database Models (Person 3).

Eight strictly additive, company-scoped tables:
1. cfo_agent_runs
2. cfo_agent_plan_steps
3. cfo_agent_tool_calls
4. cfo_agent_agent_messages
5. cfo_agent_findings
6. cfo_agent_recommendations
7. cfo_agent_approvals
8. cfo_agent_chat_messages

Preserves all existing financial tables without modification.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class CFOAgentRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Persistent record for a single Autonomous CFO Agent execution."""

    __tablename__ = "cfo_agent_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed', 'cancelled')",
            name="ck_cfo_agent_runs_status",
        ),
        CheckConstraint(
            "execution_mode IN ('local_ai', 'deterministic_fallback')",
            name="ck_cfo_agent_runs_execution_mode",
        ),
        Index("ix_cfo_agent_runs_company_created", "company_id", "created_at"),
        Index("ix_cfo_agent_runs_company_status", "company_id", "status"),
        # Dual-dialect partial unique index preventing concurrent active runs per company
        Index(
            "uq_cfo_agent_runs_active_company",
            "company_id",
            unique=True,
            postgresql_where=text("status IN ('queued', 'running')"),
            sqlite_where=text("status IN ('queued', 'running')"),
        ),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    decision: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="queued")
    execution_mode: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="deterministic_fallback",
    )
    model_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    step_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tool_call_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    executive_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    warning_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    plan_steps: Mapped[list["CFOAgentPlanStep"]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="CFOAgentPlanStep.step_index",
    )
    tool_calls: Mapped[list["CFOAgentToolCall"]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="CFOAgentToolCall.created_at",
    )
    agent_messages: Mapped[list["CFOAgentAgentMessage"]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="CFOAgentAgentMessage.created_at",
    )
    findings: Mapped[list["CFOAgentFinding"]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="CFOAgentFinding.created_at",
    )
    recommendations: Mapped[list["CFOAgentRecommendation"]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="CFOAgentRecommendation.created_at",
    )
    approvals: Mapped[list["CFOAgentApproval"]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="CFOAgentApproval.created_at",
    )


class CFOAgentPlanStep(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Execution timeline step persisted for a CFO Agent run."""

    __tablename__ = "cfo_agent_plan_steps"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'skipped', 'failed')",
            name="ck_cfo_agent_plan_steps_status",
        ),
        UniqueConstraint("run_id", "step_index", name="uq_cfo_agent_plan_steps_run_step"),
        Index("ix_cfo_agent_plan_steps_company_run", "company_id", "run_id"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cfo_agent_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    step_index: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    run: Mapped["CFOAgentRun"] = relationship(back_populates="plan_steps")


class CFOAgentToolCall(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Auditable tool invocation tagged with deterministic evidence_id (E1..En)."""

    __tablename__ = "cfo_agent_tool_calls"
    __table_args__ = (
        UniqueConstraint("run_id", "evidence_id", name="uq_cfo_agent_tool_calls_run_evidence"),
        Index("ix_cfo_agent_tool_calls_company_run", "company_id", "run_id"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cfo_agent_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    step_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    evidence_id: Mapped[str] = mapped_column(String(32), nullable=False)
    tool_name: Mapped[str] = mapped_column(String(80), nullable=False)
    input_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    output_summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    output_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    ok: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    elapsed_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    evidence_items: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    warnings: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)

    run: Mapped["CFOAgentRun"] = relationship(back_populates="tool_calls")


class CFOAgentAgentMessage(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Boardroom agent statement and optional Evidence Verifier audit record."""

    __tablename__ = "cfo_agent_agent_messages"
    __table_args__ = (
        Index("ix_cfo_agent_agent_messages_company_run", "company_id", "run_id"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cfo_agent_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    round_no: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    decision: Mapped[str] = mapped_column(Text, nullable=False, default="")
    stance: Mapped[str] = mapped_column(String(32), nullable=False, default="caution")
    claim: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[Decimal] = mapped_column(
        Numeric(5, 4),
        nullable=False,
        default=Decimal("0.7500"),
    )
    objection_to_me: Mapped[str] = mapped_column(Text, nullable=False, default="")
    evidence_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    accepted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    original_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    rejection_errors: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    replaced_text: Mapped[str | None] = mapped_column(Text, nullable=True)

    run: Mapped["CFOAgentRun"] = relationship(back_populates="agent_messages")


class CFOAgentFinding(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Verified financial finding scoped to a company, period, and currency."""

    __tablename__ = "cfo_agent_findings"
    __table_args__ = (
        CheckConstraint(
            "severity IN ('info', 'low', 'medium', 'high', 'critical')",
            name="ck_cfo_agent_findings_severity",
        ),
        Index("ix_cfo_agent_findings_company_run", "company_id", "run_id"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cfo_agent_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    severity: Mapped[str] = mapped_column(String(24), nullable=False, default="medium")
    category: Mapped[str] = mapped_column(String(120), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    evidence_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    run: Mapped["CFOAgentRun"] = relationship(back_populates="findings")
    recommendations: Mapped[list["CFOAgentRecommendation"]] = relationship(
        back_populates="finding",
    )


class CFOAgentRecommendation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Actionable CFO recommendation linked to an optional finding and approval."""

    __tablename__ = "cfo_agent_recommendations"
    __table_args__ = (
        CheckConstraint(
            "priority IN ('low', 'medium', 'high', 'critical')",
            name="ck_cfo_agent_recommendations_priority",
        ),
        CheckConstraint(
            "status IN ('proposed', 'pending_approval', 'approved', 'rejected')",
            name="ck_cfo_agent_recommendations_status",
        ),
        Index("ix_cfo_agent_recommendations_company_run", "company_id", "run_id"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cfo_agent_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    finding_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cfo_agent_findings.id", ondelete="SET NULL"),
        nullable=True,
    )
    priority: Mapped[str] = mapped_column(String(24), nullable=False, default="medium")
    action_type: Mapped[str] = mapped_column(String(80), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    requires_approval: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    proposed_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="proposed")

    run: Mapped["CFOAgentRun"] = relationship(back_populates="recommendations")
    finding: Mapped["CFOAgentFinding | None"] = relationship(back_populates="recommendations")
    approval: Mapped["CFOAgentApproval | None"] = relationship(
        back_populates="recommendation",
        uselist=False,
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class CFOAgentApproval(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Single-transition human-in-the-loop approval record (zero ledger mutation)."""

    __tablename__ = "cfo_agent_approvals"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="ck_cfo_agent_approvals_status",
        ),
        UniqueConstraint("recommendation_id", name="uq_cfo_agent_approvals_recommendation"),
        Index("ix_cfo_agent_approvals_company_status", "company_id", "status"),
        Index("ix_cfo_agent_approvals_company_run", "company_id", "run_id"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cfo_agent_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    recommendation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cfo_agent_recommendations.id", ondelete="CASCADE"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    decided_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    execution_result: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    run: Mapped["CFOAgentRun"] = relationship(back_populates="approvals")
    recommendation: Mapped["CFOAgentRecommendation"] = relationship(back_populates="approval")


class CFOAgentChatMessage(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Persistent Financial Chat Q&A turn with verified evidence or abstention."""

    __tablename__ = "cfo_agent_chat_messages"
    __table_args__ = (
        CheckConstraint(
            "question_type IN ('descriptive', 'diagnostic', 'prescriptive')",
            name="ck_cfo_agent_chat_messages_question_type",
        ),
        Index("ix_cfo_agent_chat_company_created", "company_id", "created_at"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    question: Mapped[str] = mapped_column(Text, nullable=False)
    question_type: Mapped[str] = mapped_column(String(32), nullable=False, default="descriptive")
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    abstained: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    missing: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
