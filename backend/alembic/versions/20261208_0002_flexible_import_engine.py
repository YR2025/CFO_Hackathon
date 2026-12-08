"""Add flexible financial import engine tables and traceability columns.

Revision ID: 20261208_0002
Revises: 20261201_0001
Create Date: 2026-12-08 01:30:00
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261208_0002"
down_revision: Union[str, None] = "20261201_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "import_mapping_profiles",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=180), nullable=False),
        sa.Column("dataset_type", sa.String(length=40), nullable=False),
        sa.Column("column_mapping", sa.JSON(), nullable=False),
        sa.Column("transform_options", sa.JSON(), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("company_id", "name", name="uq_import_mapping_profiles_company_name"),
    )
    op.create_index("ix_import_mapping_profiles_company_type", "import_mapping_profiles", ["company_id", "dataset_type"])

    with op.batch_alter_table("import_jobs") as batch:
        batch.add_column(sa.Column("dataset_type", sa.String(length=40), nullable=True))
        batch.add_column(sa.Column("transform_options", sa.JSON(), nullable=True))
        batch.add_column(sa.Column("reconciliation_summary", sa.JSON(), nullable=True))

    with op.batch_alter_table("import_errors") as batch:
        batch.add_column(sa.Column("severity", sa.String(length=16), nullable=False, server_default="error"))
        batch.add_column(sa.Column("suggested_correction", sa.Text(), nullable=True))

    with op.batch_alter_table("accounts") as batch:
        batch.add_column(sa.Column("source_id", sa.Uuid(as_uuid=True), nullable=True))
        batch.add_column(sa.Column("import_job_id", sa.Uuid(as_uuid=True), nullable=True))
        batch.add_column(sa.Column("source_row_id", sa.String(length=160), nullable=True))
        batch.add_column(sa.Column("raw_metadata", sa.JSON(), nullable=True))

    with op.batch_alter_table("budgets") as batch:
        batch.add_column(sa.Column("source_id", sa.Uuid(as_uuid=True), nullable=True))
        batch.add_column(sa.Column("import_job_id", sa.Uuid(as_uuid=True), nullable=True))

    with op.batch_alter_table("budget_lines") as batch:
        batch.add_column(sa.Column("source_id", sa.Uuid(as_uuid=True), nullable=True))
        batch.add_column(sa.Column("import_job_id", sa.Uuid(as_uuid=True), nullable=True))
        batch.add_column(sa.Column("source_row_id", sa.String(length=160), nullable=True))
        batch.add_column(sa.Column("deduplication_key", sa.String(length=255), nullable=True))
        batch.add_column(sa.Column("raw_metadata", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("budget_lines") as batch:
        batch.drop_column("raw_metadata")
        batch.drop_column("deduplication_key")
        batch.drop_column("source_row_id")
        batch.drop_column("import_job_id")
        batch.drop_column("source_id")

    with op.batch_alter_table("budgets") as batch:
        batch.drop_column("import_job_id")
        batch.drop_column("source_id")

    with op.batch_alter_table("accounts") as batch:
        batch.drop_column("raw_metadata")
        batch.drop_column("source_row_id")
        batch.drop_column("import_job_id")
        batch.drop_column("source_id")

    with op.batch_alter_table("import_errors") as batch:
        batch.drop_column("suggested_correction")
        batch.drop_column("severity")

    with op.batch_alter_table("import_jobs") as batch:
        batch.drop_column("reconciliation_summary")
        batch.drop_column("transform_options")
        batch.drop_column("dataset_type")

    op.drop_index("ix_import_mapping_profiles_company_type", table_name="import_mapping_profiles")
    op.drop_table("import_mapping_profiles")
