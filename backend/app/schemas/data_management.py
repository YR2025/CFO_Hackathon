from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class BackupSummaryItem(BaseModel):
    filename: str
    path: str
    size_bytes: int
    created_at: datetime
    operation: str | None = None


class DataManagementAuditItem(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID | None = None
    company_name_snapshot: str
    user_email_snapshot: str
    operation: str
    status: str
    backup_path: str | None = None
    deleted_counts: dict[str, int] | None = None
    preserved_counts: dict[str, int] | None = None
    details: dict[str, Any] | None = None
    created_at: datetime


class DataManagementSummaryResponse(BaseModel):
    company_id: uuid.UUID
    company_name: str
    is_demo: bool
    active_jobs_running: int
    active_job_reasons: list[str] = Field(default_factory=list)
    financial_counts: dict[str, int]
    configuration_counts: dict[str, int]
    clear_financial_confirmation_phrase: str
    reset_demo_confirmation_phrase: str
    full_reset_confirmation_phrase: str
    recent_backups: list[BackupSummaryItem] = Field(default_factory=list)
    audit_logs: list[DataManagementAuditItem] = Field(default_factory=list)


class ClearFinancialDataRequest(BaseModel):
    confirm: bool = False
    confirmation_text: str = Field(min_length=1, max_length=250)


class ResetDemoDataRequest(BaseModel):
    confirm: bool = False
    confirmation_text: str = Field(min_length=1, max_length=250)


class FullWorkspaceResetRequest(BaseModel):
    confirm: bool = False
    confirmation_text: str = Field(min_length=1, max_length=250)
    password: str = Field(min_length=1, max_length=128)


class DataManagementOperationResponse(BaseModel):
    operation: str
    status: str
    company_id: uuid.UUID
    company_name: str
    backup_filename: str | None = None
    backup_path: str | None = None
    backup_size_bytes: int = 0
    deleted_counts: dict[str, int] = Field(default_factory=dict)
    preserved_counts: dict[str, int] = Field(default_factory=dict)
    restored_counts: dict[str, int] = Field(default_factory=dict)
    audit_log_id: uuid.UUID
    message: str
