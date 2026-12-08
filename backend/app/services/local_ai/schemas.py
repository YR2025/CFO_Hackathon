from __future__ import annotations

from typing import Any, Literal
import uuid

from pydantic import BaseModel, Field


class LocalAIHardwareProfile(BaseModel):
    name: str
    target_hardware: str
    recommended_model: str
    estimated_ram_gb: str
    num_ctx: int
    num_predict: int
    max_concurrency: int
    notes: str


class LocalAIConfigResponse(BaseModel):
    deployment_mode: str
    enabled: bool
    required_on_startup: bool
    provider: str
    base_url: str
    model_name: str
    timeout_seconds: int
    max_concurrency: int
    num_ctx: int
    num_predict: int
    keep_alive: str
    max_sample_rows: int
    allow_private_lan: bool
    notes: str | None = None
    recommended_profiles: list[LocalAIHardwareProfile] = Field(default_factory=list)
    provisioning_instructions: list[str] = Field(default_factory=list)
    offline_import_instructions: list[str] = Field(default_factory=list)


class LocalAIConfigUpdate(BaseModel):
    enabled: bool | None = None
    provider: Literal["ollama"] | None = None
    base_url: str | None = Field(default=None, min_length=7, max_length=255)
    model_name: str | None = Field(default=None, min_length=2, max_length=120)
    timeout_seconds: int | None = Field(default=None, ge=5, le=180)
    num_ctx: int | None = Field(default=None, ge=512, le=8192)
    num_predict: int | None = Field(default=None, ge=64, le=2048)
    keep_alive: str | None = Field(default=None, min_length=1, max_length=24)
    max_sample_rows: int | None = Field(default=None, ge=1, le=20)
    notes: str | None = Field(default=None, max_length=500)


class LocalAIModelInfo(BaseModel):
    name: str
    size_bytes: int | None = None
    modified_at: str | None = None
    parameter_size: str | None = None
    quantization_level: str | None = None


class LocalAIHealthResponse(BaseModel):
    deployment_mode: str
    enabled: bool
    provider: str
    base_url: str
    configured_model: str
    reachable: bool
    model_available: bool
    status: Literal["ready", "disabled", "unreachable", "model_missing", "privacy_blocked"]
    latency_ms: int | None = None
    installed_models: list[LocalAIModelInfo] = Field(default_factory=list)
    message: str


# --- Strict Pydantic Schemas for LLM Structured JSON Outputs ---


class LLMColumnSuggestion(BaseModel):
    target_field: str
    source_column: str | None = None
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    explanation: str = Field(default="", max_length=300)
    is_ambiguous: bool = False


class LLMFormatHint(BaseModel):
    likely_date_format: str | None = None
    date_is_ambiguous: bool = False
    likely_decimal_separator: str | None = None
    likely_thousand_separator: str | None = None
    likely_currency: str | None = None
    currency_is_ambiguous: bool = False
    explanation: str = Field(default="", max_length=300)


class LLMCategorySuggestion(BaseModel):
    raw_value: str
    suggested_category: str
    suggested_classification: Literal["operating", "non_operating"] = "operating"
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    explanation: str = Field(default="", max_length=250)


class LLMCleaningRecommendation(BaseModel):
    field_name: str
    recommendation: str = Field(max_length=300)
    safe_deterministic_rule: str = Field(default="review_required", max_length=120)
    requires_user_confirmation: bool = True


class LLMDataPrepRawOutput(BaseModel):
    suggested_dataset_type: str | None = None
    dataset_confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    dataset_explanation: str = Field(default="", max_length=350)
    column_mappings: list[LLMColumnSuggestion] = Field(default_factory=list)
    format_hint: LLMFormatHint | None = None
    category_suggestions: list[LLMCategorySuggestion] = Field(default_factory=list)
    cleaning_recommendations: list[LLMCleaningRecommendation] = Field(default_factory=list)


class AIDataPrepResponse(BaseModel):
    import_job_id: uuid.UUID
    dataset_type: str
    ai_used: bool
    fallback_to_rules_used: bool
    provider: str
    model_name: str
    elapsed_ms: int
    sample_rows_sent: int
    warning_message: str | None = None
    suggested_dataset_type: str | None = None
    dataset_confidence: float | None = None
    dataset_explanation: str | None = None
    ai_suggested_mapping: dict[str, str] = Field(default_factory=dict)
    column_suggestions: list[LLMColumnSuggestion] = Field(default_factory=list)
    format_hint: LLMFormatHint | None = None
    category_suggestions: list[LLMCategorySuggestion] = Field(default_factory=list)
    cleaning_recommendations: list[LLMCleaningRecommendation] = Field(default_factory=list)
    safety_guarantees: list[str] = Field(default_factory=list)


class AIErrorExplanationItem(BaseModel):
    error_code: str
    field_name: str | None = None
    plain_english_explanation: str
    recommended_fix: str


class LLMErrorExplainRawOutput(BaseModel):
    explanations: list[AIErrorExplanationItem] = Field(default_factory=list)


class AIErrorExplainRequest(BaseModel):
    errors: list[dict[str, Any]] = Field(default_factory=list)


class AIErrorExplainResponse(BaseModel):
    import_job_id: uuid.UUID
    ai_used: bool
    provider: str
    model_name: str
    elapsed_ms: int
    warning_message: str | None = None
    explanations: list[AIErrorExplanationItem] = Field(default_factory=list)


class LLMImportSummaryRawOutput(BaseModel):
    headline: str = Field(max_length=200)
    bullets: list[str] = Field(default_factory=list)
    cautions: list[str] = Field(default_factory=list)


class AIImportSummaryResponse(BaseModel):
    import_job_id: uuid.UUID
    ai_used: bool
    provider: str
    model_name: str
    elapsed_ms: int
    warning_message: str | None = None
    headline: str
    bullets: list[str] = Field(default_factory=list)
    cautions: list[str] = Field(default_factory=list)
