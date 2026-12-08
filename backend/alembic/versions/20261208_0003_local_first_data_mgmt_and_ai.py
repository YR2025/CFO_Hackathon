"""Add data management audit logs, local AI configs, and separate AI mapping columns.

Revision ID: 20261208_0003
Revises: 20261208_0002
Create Date: 2026-12-08 04:00:00
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261208_0003"
down_revision: Union[str, None] = "20261208_0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "data_management_audit_logs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="SET NULL"), nullable=True),
        sa.Column("company_name_snapshot", sa.String(length=200), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("user_email_snapshot", sa.String(length=255), nullable=False),
        sa.Column("operation", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="completed"),
        sa.Column("backup_path", sa.String(length=500), nullable=True),
        sa.Column("deleted_counts", sa.JSON(), nullable=True),
        sa.Column("preserved_counts", sa.JSON(), nullable=True),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_dm_audit_company_created", "data_management_audit_logs", ["company_id", "created_at"])

    op.create_table(
        "local_ai_configs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("provider", sa.String(length=32), nullable=False, server_default="ollama"),
        sa.Column("base_url", sa.String(length=255), nullable=False, server_default="http://127.0.0.1:11434"),
        sa.Column("model_name", sa.String(length=120), nullable=False, server_default="qwen2.5:1.5b"),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False, server_default="45"),
        sa.Column("num_ctx", sa.Integer(), nullable=False, server_default="2048"),
        sa.Column("num_predict", sa.Integer(), nullable=False, server_default="512"),
        sa.Column("keep_alive", sa.String(length=24), nullable=False, server_default="2m"),
        sa.Column("max_sample_rows", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_local_ai_configs_company_id", "local_ai_configs", ["company_id"], unique=True)

    with op.batch_alter_table("import_jobs") as batch:
        batch.add_column(sa.Column("ai_suggested_mapping", sa.JSON(), nullable=True))
        batch.add_column(sa.Column("ai_assistance_metadata", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("import_jobs") as batch:
        batch.drop_column("ai_assistance_metadata")
        batch.drop_column("ai_suggested_mapping")

    op.drop_index("ix_local_ai_configs_company_id", table_name="local_ai_configs")
    op.drop_table("local_ai_configs")

    op.drop_index("ix_dm_audit_company_created", table_name="data_management_audit_logs")
    op.drop_table("data_management_audit_logs")
