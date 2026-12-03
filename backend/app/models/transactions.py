from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Transaction(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint(
            "type IN ('revenue', 'expense', 'adjustment')",
            name="ck_transactions_type",
        ),
        CheckConstraint(
            "status IN ('posted', 'draft', 'void', 'pending')",
            name="ck_transactions_status",
        ),
        CheckConstraint(
            "payment_status IN ('unpaid', 'partially_paid', 'paid', 'not_applicable')",
            name="ck_transactions_payment_status",
        ),
        CheckConstraint(
            "operating_classification IN ('operating', 'non_operating')",
            name="ck_transactions_operating_classification",
        ),
        CheckConstraint("amount >= 0", name="ck_transactions_amount_non_negative"),
        UniqueConstraint(
            "company_id",
            "source_id",
            "deduplication_key",
            name="uq_transactions_company_source_dedup",
        ),
        Index("ix_transactions_company_date", "company_id", "transaction_date"),
        Index("ix_transactions_company_type_date", "company_id", "type", "transaction_date"),
        Index("ix_transactions_company_currency", "company_id", "currency"),
        Index("ix_transactions_company_dept", "company_id", "department_id"),
        Index("ix_transactions_company_source", "company_id", "source_id"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    )
    transaction_date: Mapped[date] = mapped_column(Date, nullable=False)
    type: Mapped[str] = mapped_column(String(24), nullable=False)  # revenue | expense | adjustment
    description: Mapped[str] = mapped_column(Text, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    outstanding_amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False, default=Decimal("0.00"))
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="EGP")

    category_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("categories.id", ondelete="SET NULL"),
        nullable=True,
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("departments.id", ondelete="SET NULL"),
        nullable=True,
    )
    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("customers.id", ondelete="SET NULL"),
        nullable=True,
    )
    vendor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("vendors.id", ondelete="SET NULL"),
        nullable=True,
    )
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("accounts.id", ondelete="SET NULL"),
        nullable=True,
    )
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("data_sources.id", ondelete="SET NULL"),
        nullable=True,
    )
    import_job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("import_jobs.id", ondelete="SET NULL"),
        nullable=True,
    )

    source_row_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="posted")
    payment_status: Mapped[str] = mapped_column(String(24), nullable=False, default="unpaid")
    operating_classification: Mapped[str] = mapped_column(String(20), nullable=False, default="operating")
    product_or_service: Mapped[str | None] = mapped_column(String(180), nullable=True)
    reference_number: Mapped[str | None] = mapped_column(String(120), nullable=True)
    deduplication_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    raw_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    category = relationship("Category", lazy="joined")
    department = relationship("Department", lazy="joined")
    customer = relationship("Customer", lazy="joined")
    vendor = relationship("Vendor", lazy="joined")
    account = relationship("Account", lazy="joined")
    data_source = relationship("DataSource", lazy="joined")
    import_job = relationship("ImportJob", lazy="joined")


class CashFlowEntry(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "cash_flow_entries"
    __table_args__ = (
        CheckConstraint("direction IN ('inflow', 'outflow')", name="ck_cash_flow_direction"),
        CheckConstraint("status IN ('posted', 'void', 'pending')", name="ck_cash_flow_status"),
        CheckConstraint("amount >= 0", name="ck_cash_flow_amount_non_negative"),
        UniqueConstraint(
            "company_id",
            "source_id",
            "deduplication_key",
            name="uq_cash_flow_company_source_dedup",
        ),
        Index("ix_cash_flow_company_date", "company_id", "entry_date"),
        Index("ix_cash_flow_company_currency", "company_id", "currency"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    )
    entry_date: Mapped[date] = mapped_column(Date, nullable=False)
    direction: Mapped[str] = mapped_column(String(16), nullable=False)  # inflow | outflow
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="EGP")
    category: Mapped[str] = mapped_column(String(80), nullable=False, default="operating")
    description: Mapped[str] = mapped_column(Text, nullable=False)
    payment_method: Mapped[str | None] = mapped_column(String(60), nullable=True)
    reference_number: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="posted")

    account_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("accounts.id", ondelete="SET NULL"),
        nullable=True,
    )
    related_transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("transactions.id", ondelete="SET NULL"),
        nullable=True,
    )
    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("customers.id", ondelete="SET NULL"),
        nullable=True,
    )
    vendor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("vendors.id", ondelete="SET NULL"),
        nullable=True,
    )
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("data_sources.id", ondelete="SET NULL"),
        nullable=True,
    )
    import_job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("import_jobs.id", ondelete="SET NULL"),
        nullable=True,
    )
    source_row_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    deduplication_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    raw_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    account = relationship("Account", lazy="joined")
    customer = relationship("Customer", lazy="joined")
    vendor = relationship("Vendor", lazy="joined")
    data_source = relationship("DataSource", lazy="joined")
