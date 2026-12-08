from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import Boolean, ForeignKey, Index, Integer, JSON, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class DataManagementAuditLog(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """
    Immutable audit log for destructive data management, demo reset, backup,
    and local AI configuration operations. Preserved across Clear Financial Data
    and Full Workspace Reset.
    """

    __tablename__ = "data_management_audit_logs"
    __table_args__ = (
        Index("ix_dm_audit_company_created", "company_id", "created_at"),
    )

    company_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="SET NULL"),
        nullable=True,
    )
    company_name_snapshot: Mapped[str] = mapped_column(String(200), nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    user_email_snapshot: Mapped[str] = mapped_column(String(255), nullable=False)
    operation: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="completed")
    backup_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    deleted_counts: Mapped[dict[str, int] | None] = mapped_column(JSON, nullable=True)
    preserved_counts: Mapped[dict[str, int] | None] = mapped_column(JSON, nullable=True)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)


class LocalAIConfig(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """
    Per-company (or workspace) configurable Local AI runtime settings.
    Never stores or allows external cloud AI API keys or public endpoints.
    """

    __tablename__ = "local_ai_configs"
    __table_args__ = (
        Index("ix_local_ai_configs_company_id", "company_id", unique=True),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("companies.id", ondelete="CASCADE"),
        nullable=False,
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False, default="ollama")
    base_url: Mapped[str] = mapped_column(String(255), nullable=False, default="http://127.0.0.1:11434")
    model_name: Mapped[str] = mapped_column(String(120), nullable=False, default="qwen2.5:1.5b")
    timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=45)
    num_ctx: Mapped[int] = mapped_column(Integer, nullable=False, default=2048)
    num_predict: Mapped[int] = mapped_column(Integer, nullable=False, default=512)
    keep_alive: Mapped[str] = mapped_column(String(24), nullable=False, default="2m")
    max_sample_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
