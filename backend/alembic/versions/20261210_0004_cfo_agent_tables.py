"""Add eight Autonomous CFO Agent persistence tables and active-run unique index.

Revision ID: 20261210_0004
Revises: 20261208_0003
Create Date: 2026-12-10 04:35:00
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261210_0004"
down_revision: Union[str, None] = "20261208_0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. cfo_agent_runs
    op.create_table(
        "cfo_agent_runs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("objective", sa.Text(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("decision", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="queued"),
        sa.Column("execution_mode", sa.String(length=32), nullable=False, server_default="deterministic_fallback"),
        sa.Column("model_name", sa.String(length=120), nullable=True),
        sa.Column("step_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tool_call_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("executive_summary", sa.Text(), nullable=True),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("warning_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed', 'cancelled')",
            name="ck_cfo_agent_runs_status",
        ),
        sa.CheckConstraint(
            "execution_mode IN ('local_ai', 'deterministic_fallback')",
            name="ck_cfo_agent_runs_execution_mode",
        ),
    )
    op.create_index("ix_cfo_agent_runs_company_created", "cfo_agent_runs", ["company_id", "created_at"])
    op.create_index("ix_cfo_agent_runs_company_status", "cfo_agent_runs", ["company_id", "status"])
    op.create_index(
        "uq_cfo_agent_runs_active_company",
        "cfo_agent_runs",
        ["company_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('queued', 'running')"),
        sqlite_where=sa.text("status IN ('queued', 'running')"),
    )

    # 2. cfo_agent_plan_steps
    op.create_table(
        "cfo_agent_plan_steps",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", sa.Uuid(as_uuid=True), sa.ForeignKey("cfo_agent_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("step_index", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'skipped', 'failed')",
            name="ck_cfo_agent_plan_steps_status",
        ),
        sa.UniqueConstraint("run_id", "step_index", name="uq_cfo_agent_plan_steps_run_step"),
    )
    op.create_index("ix_cfo_agent_plan_steps_company_run", "cfo_agent_plan_steps", ["company_id", "run_id"])

    # 3. cfo_agent_tool_calls
    op.create_table(
        "cfo_agent_tool_calls",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", sa.Uuid(as_uuid=True), sa.ForeignKey("cfo_agent_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("step_index", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("evidence_id", sa.String(length=32), nullable=False),
        sa.Column("tool_name", sa.String(length=80), nullable=False),
        sa.Column("input_payload", sa.JSON(), nullable=False),
        sa.Column("output_summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("output_payload", sa.JSON(), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("elapsed_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("evidence_items", sa.JSON(), nullable=True),
        sa.Column("warnings", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("run_id", "evidence_id", name="uq_cfo_agent_tool_calls_run_evidence"),
    )
    op.create_index("ix_cfo_agent_tool_calls_company_run", "cfo_agent_tool_calls", ["company_id", "run_id"])

    # 4. cfo_agent_agent_messages
    op.create_table(
        "cfo_agent_agent_messages",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", sa.Uuid(as_uuid=True), sa.ForeignKey("cfo_agent_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("round_no", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("decision", sa.Text(), nullable=False, server_default=""),
        sa.Column("stance", sa.String(length=32), nullable=False, server_default="caution"),
        sa.Column("claim", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Numeric(5, 4), nullable=False, server_default="0.7500"),
        sa.Column("objection_to_me", sa.Text(), nullable=False, server_default=""),
        sa.Column("evidence_ids", sa.JSON(), nullable=False),
        sa.Column("accepted", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("original_text", sa.Text(), nullable=True),
        sa.Column("rejection_errors", sa.JSON(), nullable=True),
        sa.Column("replaced_text", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_cfo_agent_agent_messages_company_run", "cfo_agent_agent_messages", ["company_id", "run_id"])

    # 5. cfo_agent_findings
    op.create_table(
        "cfo_agent_findings",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", sa.Uuid(as_uuid=True), sa.ForeignKey("cfo_agent_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("severity", sa.String(length=24), nullable=False, server_default="medium"),
        sa.Column("category", sa.String(length=120), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("evidence_payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "severity IN ('info', 'low', 'medium', 'high', 'critical')",
            name="ck_cfo_agent_findings_severity",
        ),
    )
    op.create_index("ix_cfo_agent_findings_company_run", "cfo_agent_findings", ["company_id", "run_id"])

    # 6. cfo_agent_recommendations
    op.create_table(
        "cfo_agent_recommendations",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", sa.Uuid(as_uuid=True), sa.ForeignKey("cfo_agent_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("finding_id", sa.Uuid(as_uuid=True), sa.ForeignKey("cfo_agent_findings.id", ondelete="SET NULL"), nullable=True),
        sa.Column("priority", sa.String(length=24), nullable=False, server_default="medium"),
        sa.Column("action_type", sa.String(length=80), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("requires_approval", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("proposed_payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="proposed"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "priority IN ('low', 'medium', 'high', 'critical')",
            name="ck_cfo_agent_recommendations_priority",
        ),
        sa.CheckConstraint(
            "status IN ('proposed', 'pending_approval', 'approved', 'rejected')",
            name="ck_cfo_agent_recommendations_status",
        ),
    )
    op.create_index("ix_cfo_agent_recommendations_company_run", "cfo_agent_recommendations", ["company_id", "run_id"])

    # 7. cfo_agent_approvals
    op.create_table(
        "cfo_agent_approvals",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", sa.Uuid(as_uuid=True), sa.ForeignKey("cfo_agent_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "recommendation_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("cfo_agent_recommendations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("requested_by_user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("decided_by_user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("execution_result", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="ck_cfo_agent_approvals_status",
        ),
        sa.UniqueConstraint("recommendation_id", name="uq_cfo_agent_approvals_recommendation"),
    )
    op.create_index("ix_cfo_agent_approvals_company_status", "cfo_agent_approvals", ["company_id", "status"])
    op.create_index("ix_cfo_agent_approvals_company_run", "cfo_agent_approvals", ["company_id", "run_id"])

    # 8. cfo_agent_chat_messages
    op.create_table(
        "cfo_agent_chat_messages",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("question_type", sa.String(length=32), nullable=False, server_default="descriptive"),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("evidence_ids", sa.JSON(), nullable=False),
        sa.Column("abstained", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("missing", sa.JSON(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "question_type IN ('descriptive', 'diagnostic', 'prescriptive')",
            name="ck_cfo_agent_chat_messages_question_type",
        ),
    )
    op.create_index("ix_cfo_agent_chat_company_created", "cfo_agent_chat_messages", ["company_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_cfo_agent_chat_company_created", table_name="cfo_agent_chat_messages")
    op.drop_table("cfo_agent_chat_messages")

    op.drop_index("ix_cfo_agent_approvals_company_run", table_name="cfo_agent_approvals")
    op.drop_index("ix_cfo_agent_approvals_company_status", table_name="cfo_agent_approvals")
    op.drop_table("cfo_agent_approvals")

    op.drop_index("ix_cfo_agent_recommendations_company_run", table_name="cfo_agent_recommendations")
    op.drop_table("cfo_agent_recommendations")

    op.drop_index("ix_cfo_agent_findings_company_run", table_name="cfo_agent_findings")
    op.drop_table("cfo_agent_findings")

    op.drop_index("ix_cfo_agent_agent_messages_company_run", table_name="cfo_agent_agent_messages")
    op.drop_table("cfo_agent_agent_messages")

    op.drop_index("ix_cfo_agent_tool_calls_company_run", table_name="cfo_agent_tool_calls")
    op.drop_table("cfo_agent_tool_calls")

    op.drop_index("ix_cfo_agent_plan_steps_company_run", table_name="cfo_agent_plan_steps")
    op.drop_table("cfo_agent_plan_steps")

    op.drop_index("uq_cfo_agent_runs_active_company", table_name="cfo_agent_runs")
    op.drop_index("ix_cfo_agent_runs_company_status", table_name="cfo_agent_runs")
    op.drop_index("ix_cfo_agent_runs_company_created", table_name="cfo_agent_runs")
    op.drop_table("cfo_agent_runs")
