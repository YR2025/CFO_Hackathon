from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class DataSourceResponse(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    name: str
    source_type: str
    status: str
    safe_config: dict[str, Any] | None = None
    table_mapping: dict[str, Any] | None = None
    sync_cursor_column: str | None = None
    last_cursor_value: str | None = None
    last_synced_at: datetime | None = None
    total_rows_imported: int
    total_rows_rejected: int
    last_error_message: str | None = None
    created_at: datetime
    updated_at: datetime


class ImportJobResponse(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    data_source_id: uuid.UUID
    data_source_name: str | None = None
    job_type: str
    target_entity: str
    status: str
    original_filename: str | None = None
    sheet_name: str | None = None
    total_rows: int
    rows_imported: int
    rows_rejected: int
    duplicate_rows: int
    error_count: int
    started_at: datetime | None = None
    completed_at: datetime | None = None
    summary_metadata: dict[str, Any] | None = None
    created_at: datetime


class ImportErrorItem(BaseModel):
    id: uuid.UUID | None = None
    row_number: int
    source_row_id: str | None = None
    field_name: str | None = None
    error_code: str
    error_message: str
    raw_row_data: dict[str, Any] | None = None


class FileUploadResponse(BaseModel):
    import_job_id: uuid.UUID
    data_source_id: uuid.UUID
    original_filename: str
    file_type: Literal["excel", "csv"]
    sheets: list[str]
    selected_sheet: str | None = None
    columns: list[str]
    sample_rows: list[dict[str, Any]]
    total_rows_detected: int
    suggested_mapping: dict[str, str]
    target_fields: list[dict[str, Any]]


class FileSheetInspectRequest(BaseModel):
    sheet_name: str | None = None
    target_entity: Literal["transactions", "cash_flow_entries"] = "transactions"


class FilePreviewRequest(BaseModel):
    sheet_name: str | None = None
    target_entity: Literal["transactions", "cash_flow_entries"] = "transactions"
    column_mapping: dict[str, str]
    default_currency: str | None = None


class PreviewRowResult(BaseModel):
    row_number: int
    status: Literal["valid", "invalid", "duplicate"]
    source_row_id: str | None = None
    normalized: dict[str, Any] | None = None
    errors: list[ImportErrorItem] = Field(default_factory=list)


class FilePreviewResponse(BaseModel):
    import_job_id: uuid.UUID
    target_entity: str
    total_rows: int
    valid_rows: int
    invalid_rows: int
    duplicate_rows: int
    preview_rows: list[PreviewRowResult]
    errors: list[ImportErrorItem]
    can_confirm: bool


class ImportConfirmRequest(BaseModel):
    confirm: bool = True
    sheet_name: str | None = None
    target_entity: Literal["transactions", "cash_flow_entries"] = "transactions"
    column_mapping: dict[str, str] | None = None
    default_currency: str | None = None


class ImportConfirmResponse(BaseModel):
    import_job_id: uuid.UUID
    data_source_id: uuid.UUID
    status: str
    total_rows: int
    rows_imported: int
    rows_rejected: int
    duplicate_rows: int
    error_count: int
    errors: list[ImportErrorItem]
    completed_at: datetime | None = None


class SqlConnectionConfig(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    source_type: Literal["postgresql", "mysql"]
    host: str = Field(min_length=1, max_length=255)
    port: int = Field(ge=1, le=65535)
    database: str = Field(min_length=1, max_length=180)
    username: str = Field(min_length=1, max_length=180)
    password: str = Field(default="", max_length=512)
    ssl_mode: str = Field(default="prefer", max_length=40)


class SqlTestResponse(BaseModel):
    ok: bool
    message: str
    server_version: str | None = None
    read_only_verified: bool = False


class SqlTableInfo(BaseModel):
    schema_name: str
    table_name: str
    table_type: str  # BASE TABLE | VIEW


class SqlSchemaDiscoveryResponse(BaseModel):
    data_source_id: uuid.UUID
    source_type: str
    tables: list[SqlTableInfo]


class SqlTablePreviewRequest(BaseModel):
    schema_name: str = Field(min_length=1, max_length=128)
    table_name: str = Field(min_length=1, max_length=128)
    limit: int = Field(default=20, ge=1, le=100)


class SqlColumnInfo(BaseModel):
    name: str
    data_type: str
    is_nullable: bool


class SqlTablePreviewResponse(BaseModel):
    schema_name: str
    table_name: str
    columns: list[SqlColumnInfo]
    sample_rows: list[dict[str, Any]]
    suggested_mapping: dict[str, str]
    suggested_cursor_columns: list[str]


class SqlMappingSaveRequest(BaseModel):
    schema_name: str = Field(min_length=1, max_length=128)
    table_name: str = Field(min_length=1, max_length=128)
    target_entity: Literal["transactions", "cash_flow_entries"] = "transactions"
    column_mapping: dict[str, str]
    sync_cursor_column: str | None = None
    default_currency: str | None = None


class SqlSyncPreviewResponse(BaseModel):
    data_source_id: uuid.UUID
    schema_name: str
    table_name: str
    sync_mode: Literal["incremental", "full"]
    total_rows_sampled: int
    valid_rows: int
    invalid_rows: int
    duplicate_rows: int
    preview_rows: list[PreviewRowResult]
    errors: list[ImportErrorItem]
