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
    dataset_type: str | None = None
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
    reconciliation_summary: dict[str, Any] | None = None
    created_at: datetime


class ImportErrorItem(BaseModel):
    id: uuid.UUID | None = None
    row_number: int
    source_row_id: str | None = None
    field_name: str | None = None
    severity: Literal["warning", "error"] = "error"
    error_code: str
    error_message: str
    suggested_correction: str | None = None
    raw_row_data: dict[str, Any] | None = None


# --- Dataset Schema Registry & Intelligent Inspection Schemas ---
class DatasetFieldSchema(BaseModel):
    key: str
    label: str
    required: bool = False
    type: str = "string"
    description: str = ""
    enum_values: list[str] = Field(default_factory=list)


class DatasetTypeInfo(BaseModel):
    key: str
    label: str
    description: str
    destination_entity: str
    implemented: bool
    supports_debit_credit: bool = False
    supports_reconciliation: bool = True
    fields: list[DatasetFieldSchema]


class ColumnProfile(BaseModel):
    name: str
    inferred_type: str
    non_null_count: int
    null_count: int
    sample_values: list[Any] = Field(default_factory=list)


class DatasetClassificationSuggestion(BaseModel):
    dataset_type: str
    label: str
    confidence: float
    supported: bool
    reasons: list[str] = Field(default_factory=list)


class FileInspectionReport(BaseModel):
    file_type: Literal["excel", "csv"]
    sheets: list[str] = Field(default_factory=list)
    selected_sheet: str | None = None
    total_rows_detected: int = 0
    empty_rows_detected: int = 0
    duplicate_headers: list[str] = Field(default_factory=list)
    column_profiles: list[ColumnProfile] = Field(default_factory=list)
    detected_date_formats: list[str] = Field(default_factory=list)
    recommended_date_format: str | None = None
    date_format_ambiguous: bool = False
    detected_decimal_separator: str | None = None
    detected_thousand_separator: str | None = None
    number_format_ambiguous: bool = False
    detected_currencies: list[str] = Field(default_factory=list)
    requires_explicit_currency: bool = False
    dataset_suggestions: list[DatasetClassificationSuggestion] = Field(default_factory=list)


class MappingCandidate(BaseModel):
    source_column: str
    confidence: float
    reason: str


class FieldMappingConfidence(BaseModel):
    target_field: str
    label: str
    required: bool
    source_column: str | None = None
    confidence: float = 0.0
    confidence_level: Literal["high", "medium", "low", "unmapped"] = "unmapped"
    needs_confirmation: bool = False
    reason: str = ""
    candidates: list[MappingCandidate] = Field(default_factory=list)


class TransformOptions(BaseModel):
    date_format: Literal[
        "auto",
        "YYYY-MM-DD",
        "DD/MM/YYYY",
        "MM/DD/YYYY",
        "DD-MM-YYYY",
        "MM-DD-YYYY",
        "YYYY/MM/DD",
    ] = "auto"
    decimal_separator: Literal["auto", ".", ","] = "auto"
    thousand_separator: Literal["auto", ",", ".", " ", ""] = "auto"
    default_currency: str | None = None
    negative_handling: Literal["reject", "convert_type", "allow_signed"] = "reject"
    duplicate_policy: Literal["skip", "flag_warning", "error"] = "skip"
    budget_name: str | None = None
    fiscal_year: int | None = None
    budget_period_type: Literal["monthly", "quarterly", "annual"] = "monthly"


class ImportReconciliationSummary(BaseModel):
    total_source_rows: int = 0
    valid_rows: int = 0
    warning_rows: int = 0
    error_rows: int = 0
    duplicate_rows: int = 0
    importable_rows: int = 0
    currencies: list[str] = Field(default_factory=list)
    source_total_by_currency: dict[str, str] = Field(default_factory=dict)
    accepted_total_by_currency: dict[str, str] = Field(default_factory=dict)
    rejected_invalid_by_currency: dict[str, str] = Field(default_factory=dict)
    rejected_duplicate_by_currency: dict[str, str] = Field(default_factory=dict)
    rounding_delta_by_currency: dict[str, str] = Field(default_factory=dict)
    unexplained_difference_by_currency: dict[str, str] = Field(default_factory=dict)
    source_total_amount: str | None = None
    accepted_total_amount: str | None = None
    unexplained_difference: str | None = None
    requires_explicit_acknowledgment: bool = False
    acknowledgment_reasons: list[str] = Field(default_factory=list)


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
    # Flexible import engine extensions (backward-compatible defaults)
    dataset_type: str = "transactions"
    inspection: FileInspectionReport | None = None
    mapping_suggestions: list[FieldMappingConfidence] = Field(default_factory=list)
    requires_mapping_confirmation: bool = False


class FileSheetInspectRequest(BaseModel):
    sheet_name: str | None = None
    target_entity: str = "transactions"
    dataset_type: str | None = None


class FilePreviewRequest(BaseModel):
    sheet_name: str | None = None
    target_entity: str = "transactions"
    dataset_type: str | None = None
    column_mapping: dict[str, str]
    default_currency: str | None = None
    transform_options: TransformOptions | None = None


class PreviewRowResult(BaseModel):
    row_number: int
    status: Literal["valid", "warning", "invalid", "duplicate"]
    severity: Literal["valid", "warning", "error"] = "valid"
    can_import: bool = True
    is_duplicate: bool = False
    source_row_id: str | None = None
    original_row: dict[str, Any] | None = None
    normalized: dict[str, Any] | None = None
    errors: list[ImportErrorItem] = Field(default_factory=list)


class FilePreviewResponse(BaseModel):
    import_job_id: uuid.UUID
    target_entity: str
    dataset_type: str = "transactions"
    total_rows: int
    valid_rows: int
    warning_rows: int = 0
    invalid_rows: int
    duplicate_rows: int
    preview_rows: list[PreviewRowResult]
    errors: list[ImportErrorItem]
    can_confirm: bool
    reconciliation: ImportReconciliationSummary | None = None
    requires_acknowledgment: bool = False


class ImportConfirmRequest(BaseModel):
    confirm: bool = True
    acknowledge_warnings: bool = False
    sheet_name: str | None = None
    target_entity: str = "transactions"
    dataset_type: str | None = None
    column_mapping: dict[str, str] | None = None
    default_currency: str | None = None
    transform_options: TransformOptions | None = None


class ImportConfirmResponse(BaseModel):
    import_job_id: uuid.UUID
    data_source_id: uuid.UUID
    dataset_type: str = "transactions"
    status: str
    total_rows: int
    rows_imported: int
    warning_rows: int = 0
    rows_rejected: int
    duplicate_rows: int
    error_count: int
    errors: list[ImportErrorItem]
    reconciliation: ImportReconciliationSummary | None = None
    completed_at: datetime | None = None


class MappingProfileCreate(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    dataset_type: str
    column_mapping: dict[str, str]
    transform_options: TransformOptions | None = None


class MappingProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=180)
    dataset_type: str | None = None
    column_mapping: dict[str, str] | None = None
    transform_options: TransformOptions | None = None


class MappingProfileResponse(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    name: str
    dataset_type: str
    column_mapping: dict[str, str]
    transform_options: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime


class ImportRollbackRequest(BaseModel):
    force_skip_modified: bool = False


class ImportRollbackResponse(BaseModel):
    import_job_id: uuid.UUID
    dataset_type: str
    status: str
    deleted_records: int
    deleted_related_cash_entries: int = 0
    skipped_protected_records: int = 0
    protected_reasons: list[str] = Field(default_factory=list)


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
