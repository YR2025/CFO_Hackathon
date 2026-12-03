"""Initial SmartLedger Phase 1 schema (15 normalized tables).

Revision ID: 20261201_0001
Revises:
Create Date: 2026-12-01 00:00:00
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261201_0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "companies",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column("base_currency", sa.String(length=3), nullable=False, server_default="EGP"),
        sa.Column("fiscal_year_start_month", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("industry", sa.String(length=120), nullable=True),
        sa.Column("country", sa.String(length=80), nullable=True),
        sa.Column("tax_id", sa.String(length=80), nullable=True),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("fiscal_year_start_month >= 1 AND fiscal_year_start_month <= 12", name="ck_companies_fy_month"),
    )
    op.create_index("ix_companies_slug", "companies", ["slug"], unique=True)

    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("job_title", sa.String(length=120), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "company_memberships",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False, server_default="owner"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("company_id", "user_id", name="uq_company_memberships_company_user"),
        sa.CheckConstraint("role IN ('owner', 'admin', 'analyst', 'viewer')", name="ck_company_memberships_role"),
    )
    op.create_index("ix_company_memberships_user_company", "company_memberships", ["user_id", "company_id"])

    op.create_table(
        "departments",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("company_id", "name", name="uq_departments_company_name"),
    )
    op.create_index("ix_departments_company_id", "departments", ["company_id"])

    op.create_table(
        "categories",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("type", sa.String(length=20), nullable=False),
        sa.Column("classification", sa.String(length=20), nullable=False, server_default="operating"),
        sa.Column("code", sa.String(length=40), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("company_id", "name", "type", name="uq_categories_company_name_type"),
        sa.CheckConstraint("type IN ('revenue', 'expense')", name="ck_categories_type"),
        sa.CheckConstraint("classification IN ('operating', 'non_operating')", name="ck_categories_classification"),
    )
    op.create_index("ix_categories_company_type", "categories", ["company_id", "type"])

    op.create_table(
        "customers",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=180), nullable=False),
        sa.Column("code", sa.String(length=60), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("phone", sa.String(length=60), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("company_id", "name", name="uq_customers_company_name"),
    )
    op.create_index("ix_customers_company_id", "customers", ["company_id"])

    op.create_table(
        "vendors",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=180), nullable=False),
        sa.Column("code", sa.String(length=60), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("phone", sa.String(length=60), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("company_id", "name", name="uq_vendors_company_name"),
    )
    op.create_index("ix_vendors_company_id", "vendors", ["company_id"])

    op.create_table(
        "accounts",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=180), nullable=False),
        sa.Column("account_type", sa.String(length=24), nullable=False),
        sa.Column("sub_type", sa.String(length=40), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="EGP"),
        sa.Column("opening_balance", sa.Numeric(18, 2), nullable=False, server_default="0.00"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("company_id", "code", name="uq_accounts_company_code"),
        sa.CheckConstraint(
            "account_type IN ('asset', 'liability', 'equity', 'revenue', 'expense')",
            name="ck_accounts_account_type",
        ),
    )
    op.create_index("ix_accounts_company_type", "accounts", ["company_id", "account_type"])

    op.create_table(
        "data_sources",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=180), nullable=False),
        sa.Column("source_type", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="configured"),
        sa.Column("encrypted_config", sa.Text(), nullable=True),
        sa.Column("table_mapping", sa.JSON(), nullable=True),
        sa.Column("sync_cursor_column", sa.String(length=120), nullable=True),
        sa.Column("last_cursor_value", sa.String(length=255), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("total_rows_imported", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_rows_rejected", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("source_type IN ('excel', 'csv', 'postgresql', 'mysql')", name="ck_data_sources_type"),
        sa.CheckConstraint("status IN ('configured', 'active', 'syncing', 'error', 'disabled')", name="ck_data_sources_status"),
    )
    op.create_index("ix_data_sources_company_type", "data_sources", ["company_id", "source_type"])

    op.create_table(
        "import_jobs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("data_source_id", sa.Uuid(as_uuid=True), sa.ForeignKey("data_sources.id", ondelete="CASCADE"), nullable=False),
        sa.Column("job_type", sa.String(length=24), nullable=False),
        sa.Column("target_entity", sa.String(length=32), nullable=False, server_default="transactions"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="uploaded"),
        sa.Column("original_filename", sa.String(length=255), nullable=True),
        sa.Column("stored_file_path", sa.String(length=500), nullable=True),
        sa.Column("sheet_name", sa.String(length=180), nullable=True),
        sa.Column("column_mapping", sa.JSON(), nullable=True),
        sa.Column("total_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rows_imported", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rows_rejected", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duplicate_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("summary_metadata", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("job_type IN ('file_upload', 'sql_sync', 'demo_seed')", name="ck_import_jobs_type"),
        sa.CheckConstraint(
            "status IN ('uploaded', 'previewed', 'completed', 'completed_with_errors', 'failed', 'rolled_back')",
            name="ck_import_jobs_status",
        ),
    )
    op.create_index("ix_import_jobs_company_source", "import_jobs", ["company_id", "data_source_id"])
    op.create_index("ix_import_jobs_created_at", "import_jobs", ["company_id", "created_at"])

    op.create_table(
        "import_errors",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("import_job_id", sa.Uuid(as_uuid=True), sa.ForeignKey("import_jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("row_number", sa.Integer(), nullable=False),
        sa.Column("source_row_id", sa.String(length=160), nullable=True),
        sa.Column("field_name", sa.String(length=100), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=False),
        sa.Column("raw_row_data", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_import_errors_job_id", "import_errors", ["company_id", "import_job_id"])

    op.create_table(
        "transactions",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("transaction_date", sa.Date(), nullable=False),
        sa.Column("type", sa.String(length=24), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("outstanding_amount", sa.Numeric(18, 2), nullable=False, server_default="0.00"),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="EGP"),
        sa.Column("category_id", sa.Uuid(as_uuid=True), sa.ForeignKey("categories.id", ondelete="SET NULL"), nullable=True),
        sa.Column("department_id", sa.Uuid(as_uuid=True), sa.ForeignKey("departments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("customer_id", sa.Uuid(as_uuid=True), sa.ForeignKey("customers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("vendor_id", sa.Uuid(as_uuid=True), sa.ForeignKey("vendors.id", ondelete="SET NULL"), nullable=True),
        sa.Column("account_id", sa.Uuid(as_uuid=True), sa.ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source_id", sa.Uuid(as_uuid=True), sa.ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True),
        sa.Column("import_job_id", sa.Uuid(as_uuid=True), sa.ForeignKey("import_jobs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source_row_id", sa.String(length=160), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="posted"),
        sa.Column("payment_status", sa.String(length=24), nullable=False, server_default="unpaid"),
        sa.Column("operating_classification", sa.String(length=20), nullable=False, server_default="operating"),
        sa.Column("product_or_service", sa.String(length=180), nullable=True),
        sa.Column("reference_number", sa.String(length=120), nullable=True),
        sa.Column("deduplication_key", sa.String(length=255), nullable=True),
        sa.Column("raw_metadata", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("type IN ('revenue', 'expense', 'adjustment')", name="ck_transactions_type"),
        sa.CheckConstraint("status IN ('posted', 'draft', 'void', 'pending')", name="ck_transactions_status"),
        sa.CheckConstraint(
            "payment_status IN ('unpaid', 'partially_paid', 'paid', 'not_applicable')",
            name="ck_transactions_payment_status",
        ),
        sa.CheckConstraint(
            "operating_classification IN ('operating', 'non_operating')",
            name="ck_transactions_operating_classification",
        ),
        sa.CheckConstraint("amount >= 0", name="ck_transactions_amount_non_negative"),
        sa.UniqueConstraint("company_id", "source_id", "deduplication_key", name="uq_transactions_company_source_dedup"),
    )
    op.create_index("ix_transactions_company_date", "transactions", ["company_id", "transaction_date"])
    op.create_index("ix_transactions_company_type_date", "transactions", ["company_id", "type", "transaction_date"])
    op.create_index("ix_transactions_company_currency", "transactions", ["company_id", "currency"])
    op.create_index("ix_transactions_company_dept", "transactions", ["company_id", "department_id"])
    op.create_index("ix_transactions_company_source", "transactions", ["company_id", "source_id"])

    op.create_table(
        "cash_flow_entries",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("entry_date", sa.Date(), nullable=False),
        sa.Column("direction", sa.String(length=16), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="EGP"),
        sa.Column("category", sa.String(length=80), nullable=False, server_default="operating"),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("payment_method", sa.String(length=60), nullable=True),
        sa.Column("reference_number", sa.String(length=120), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="posted"),
        sa.Column("account_id", sa.Uuid(as_uuid=True), sa.ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("related_transaction_id", sa.Uuid(as_uuid=True), sa.ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("customer_id", sa.Uuid(as_uuid=True), sa.ForeignKey("customers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("vendor_id", sa.Uuid(as_uuid=True), sa.ForeignKey("vendors.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source_id", sa.Uuid(as_uuid=True), sa.ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True),
        sa.Column("import_job_id", sa.Uuid(as_uuid=True), sa.ForeignKey("import_jobs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source_row_id", sa.String(length=160), nullable=True),
        sa.Column("deduplication_key", sa.String(length=255), nullable=True),
        sa.Column("raw_metadata", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("direction IN ('inflow', 'outflow')", name="ck_cash_flow_direction"),
        sa.CheckConstraint("status IN ('posted', 'void', 'pending')", name="ck_cash_flow_status"),
        sa.CheckConstraint("amount >= 0", name="ck_cash_flow_amount_non_negative"),
        sa.UniqueConstraint("company_id", "source_id", "deduplication_key", name="uq_cash_flow_company_source_dedup"),
    )
    op.create_index("ix_cash_flow_company_date", "cash_flow_entries", ["company_id", "entry_date"])
    op.create_index("ix_cash_flow_company_currency", "cash_flow_entries", ["company_id", "currency"])

    op.create_table(
        "budgets",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=180), nullable=False),
        sa.Column("fiscal_year", sa.Integer(), nullable=False),
        sa.Column("period_type", sa.String(length=20), nullable=False, server_default="monthly"),
        sa.Column("currency", sa.String(length=3), nullable=False, server_default="EGP"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("period_type IN ('monthly', 'quarterly', 'annual')", name="ck_budgets_period_type"),
        sa.CheckConstraint("status IN ('draft', 'active', 'archived')", name="ck_budgets_status"),
    )
    op.create_index("ix_budgets_company_fy", "budgets", ["company_id", "fiscal_year"])

    op.create_table(
        "budget_lines",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("company_id", sa.Uuid(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("budget_id", sa.Uuid(as_uuid=True), sa.ForeignKey("budgets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("department_id", sa.Uuid(as_uuid=True), sa.ForeignKey("departments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("category_id", sa.Uuid(as_uuid=True), sa.ForeignKey("categories.id", ondelete="SET NULL"), nullable=True),
        sa.Column("line_type", sa.String(length=20), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("planned_amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("line_type IN ('revenue', 'expense')", name="ck_budget_lines_type"),
        sa.CheckConstraint("period_end >= period_start", name="ck_budget_lines_period_range"),
        sa.CheckConstraint("planned_amount >= 0", name="ck_budget_lines_amount_non_negative"),
    )
    op.create_index("ix_budget_lines_company_budget", "budget_lines", ["company_id", "budget_id"])
    op.create_index("ix_budget_lines_company_period", "budget_lines", ["company_id", "period_start", "period_end"])


def downgrade() -> None:
    op.drop_table("budget_lines")
    op.drop_table("budgets")
    op.drop_table("cash_flow_entries")
    op.drop_table("transactions")
    op.drop_table("import_errors")
    op.drop_table("import_jobs")
    op.drop_table("data_sources")
    op.drop_table("accounts")
    op.drop_table("vendors")
    op.drop_table("customers")
    op.drop_table("categories")
    op.drop_table("departments")
    op.drop_table("company_memberships")
    op.drop_table("users")
    op.drop_table("companies")
