from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class DataSource(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "data_sources"
    __table_args__ = (
        CheckConstraint(
            "source_type IN ('excel', 'csv', 'postgresql', 'mysql')",
            name="ck_data_sources_type",
        ),
        CheckConstraint(
            "status IN ('configured', 'active', 'syncing', 'error', 'disabled')",
            name="ck_data_sources_status",
        ),
        Index("ix_data_sources_company_type", "company_id", "source_type"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    source_type: Mapped[str] = mapped_column(String(24), nullable=False)  # excel | csv | postgresql | mysql
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="configured")
    encrypted_config: Mapped[str | None] = mapped_column(Text, nullable=True)
    table_mapping: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    sync_cursor_column: Mapped[str | None] = mapped_column(String(120), nullable=True)
    last_cursor_value: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    total_rows_imported: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_rows_rejected: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    import_jobs: Mapped[list["ImportJob"]] = relationship(
        back_populates="data_source",
        cascade="all, delete-orphan",
    )


class ImportJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "import_jobs"
    __table_args__ = (
        CheckConstraint("job_type IN ('file_upload', 'sql_sync', 'demo_seed')", name="ck_import_jobs_type"),
        CheckConstraint(
            "status IN ('uploaded', 'previewed', 'completed', 'completed_with_errors', 'failed', 'rolled_back')",
            name="ck_import_jobs_status",
        ),
        Index("ix_import_jobs_company_source", "company_id", "data_source_id"),
        Index("ix_import_jobs_created_at", "company_id", "created_at"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    )
    data_source_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("data_sources.id", ondelete="CASCADE"),
        nullable=False,
    )
    job_type: Mapped[str] = mapped_column(String(24), nullable=False)
    target_entity: Mapped[str] = mapped_column(String(32), nullable=False, default="transactions")
    dataset_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="uploaded")
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    stored_file_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    sheet_name: Mapped[str | None] = mapped_column(String(180), nullable=True)
    column_mapping: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    ai_suggested_mapping: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    ai_assistance_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    transform_options: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    reconciliation_summary: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    total_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rows_imported: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rows_rejected: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicate_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    summary_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    data_source: Mapped["DataSource"] = relationship(back_populates="import_jobs")
    errors: Mapped[list["ImportErrorRecord"]] = relationship(
        back_populates="import_job",
        cascade="all, delete-orphan",
    )


class ImportErrorRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "import_errors"
    __table_args__ = (
        Index("ix_import_errors_job_id", "company_id", "import_job_id"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    )
    import_job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("import_jobs.id", ondelete="CASCADE"),
        nullable=False,
    )
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    source_row_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    field_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="error")
    error_code: Mapped[str] = mapped_column(String(64), nullable=False)
    error_message: Mapped[str] = mapped_column(Text, nullable=False)
    suggested_correction: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_row_data: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    import_job: Mapped["ImportJob"] = relationship(back_populates="errors")


class ImportMappingProfile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "import_mapping_profiles"
    __table_args__ = (
        UniqueConstraint("company_id", "name", name="uq_import_mapping_profiles_company_name"),
        Index("ix_import_mapping_profiles_company_type", "company_id", "dataset_type"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    dataset_type: Mapped[str] = mapped_column(String(40), nullable=False)
    column_mapping: Mapped[dict[str, str]] = mapped_column(JSON, nullable=False)
    transform_options: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
