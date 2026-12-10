"""
LocalAIService – Resource-Efficient, Privacy-First Local AI Data Preparation Orchestrator.

Strict Financial Safety Invariants:
  1. Never sends entire Excel/CSV files to the LLM (only headers + small truncated sample rows).
  2. Never writes directly to financial database tables.
  3. Stores AI-suggested mappings separately (`ImportJob.ai_suggested_mapping`) from user-confirmed mappings (`ImportJob.column_mapping`).
  4. Never invents missing financial values, never modifies monetary amounts, never guesses ambiguous dates/currencies.
  5. Deterministic validation always remains the final authority.
  6. Never falls back to any external cloud AI API.
"""
from __future__ import annotations

import json
import logging
import time
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Category, Company, ImportJob, LocalAIConfig
from app.services.import_engine.registry import DATASET_REGISTRY, get_dataset_schema
from app.services.local_ai.privacy import LocalPrivacyViolationError, validate_local_ai_url
from app.services.local_ai.provider import (
    LocalAIBusyError,
    LocalAIInvalidOutputError,
    LocalAIProvider,
    LocalAITimeoutError,
    LocalAIUnavailableError,
    OllamaProvider,
)
from app.services.local_ai.schemas import (
    AIDataPrepResponse,
    AIErrorExplainResponse,
    AIErrorExplanationItem,
    AIImportSummaryResponse,
    LLMColumnSuggestion,
    LLMDataPrepRawOutput,
    LLMErrorExplainRawOutput,
    LLMImportSummaryRawOutput,
    LocalAIConfigResponse,
    LocalAIConfigUpdate,
    LocalAIHardwareProfile,
    LocalAIHealthResponse,
)

logger = logging.getLogger("smartledger.local_ai")

FINANCIAL_SAFETY_GUARANTEES = [
    "AI never writes directly to financial ledger tables.",
    "AI suggestions are stored separately from user-confirmed mappings.",
    "AI never invents missing amounts, dates, or currencies.",
    "Only column headers and a small truncated sample (never the full file) are processed locally.",
    "Deterministic Decimal validation and reconciliation remain the final authority.",
]

RECOMMENDED_HARDWARE_PROFILES = [
    LocalAIHardwareProfile(
        name="Dev / Low-RAM CPU (Current Machine)",
        target_hardware="8 GB RAM (5.9 GB usable), CPU-only or 2 GB integrated GPU",
        recommended_model="qwen2.5:1.5b",
        estimated_ram_gb="~1.3–1.8 GB during active inference (unloads after 2m idle)",
        num_ctx=2048,
        num_predict=512,
        max_concurrency=1,
        notes="Recommended default for resource-constrained development. Alternative: llama3.2:1b (~1.0 GB).",
    ),
    LocalAIHardwareProfile(
        name="Mid-Range On-Premise GPU (6 GB VRAM)",
        target_hardware="16 GB RAM, 6 GB dedicated GPU",
        recommended_model="qwen2.5:3b",
        estimated_ram_gb="~2.5–3.2 GB VRAM/RAM",
        num_ctx=4096,
        num_predict=768,
        max_concurrency=1,
        notes="Stronger schema understanding and Arabic/English header normalization while staying well under 6 GB VRAM.",
    ),
    LocalAIHardwareProfile(
        name="Production Company Server (8–16+ GB GPU)",
        target_hardware="32 GB RAM, 8–16 GB GPU or dedicated LAN Ollama host",
        recommended_model="qwen2.5:7b-instruct-q4_K_M",
        estimated_ram_gb="~5.2–6.0 GB VRAM",
        num_ctx=4096,
        num_predict=1024,
        max_concurrency=2,
        notes="Deploy on a dedicated LAN AI host (e.g., http://10.0.10.20:11434) without changing SmartLedger application code.",
    ),
]

PROVISIONING_INSTRUCTIONS = [
    "Install Ollama locally or start the optional Docker AI profile: docker compose --profile ai up -d ollama",
    "Provision a lightweight 1B–2B quantized model for 8 GB RAM CPU dev: ollama pull qwen2.5:1.5b (or ollama pull llama3.2:1b)",
    "For a 6 GB GPU server, pull: ollama pull qwen2.5:3b or qwen2.5:7b-instruct-q4_K_M",
    "Verify installed models locally: ollama list",
    "Once provisioned, Ollama operates 100% offline with zero external model downloads during normal operation.",
]

OFFLINE_IMPORT_INSTRUCTIONS = [
    "On an internet-connected staging machine, pull the model: ollama pull qwen2.5:1.5b",
    "Archive the Ollama models directory (Linux/Docker: /root/.ollama/models, Windows: %USERPROFILE%\\.ollama\\models) to encrypted offline media.",
    "Transfer the archive to the air-gapped company server and extract into the persistent Docker volume `smartledger_ollama_models`.",
    "Alternatively, import a standalone GGUF weight file offline using a local Modelfile (`FROM ./qwen2.5-1.5b-q4_k_m.gguf`) via: ollama create smartledger-prep -f Modelfile",
    "Set LOCAL_AI_MODEL=smartledger-prep in .env and restart with SMARTLEDGER_DEPLOYMENT_MODE=local.",
]


def _truncate_cell(val: Any, max_len: int = 80) -> Any:
    if val is None:
        return None
    s = str(val).strip()
    return s[:max_len] + ("…" if len(s) > max_len else "")


def _build_safe_sample_rows(sample_rows: list[dict[str, Any]], max_rows: int) -> list[dict[str, Any]]:
    """Never send full files to the LLM: cap rows and truncate cell text."""
    capped = max(1, min(int(max_rows), 10))
    safe: list[dict[str, Any]] = []
    for row in sample_rows[:capped]:
        safe.append({str(k)[:60]: _truncate_cell(v) for k, v in row.items()})
    return safe


class LocalAIService:
    """Provider-agnostic local AI coordinator for SmartLedger."""

    def __init__(self, provider: LocalAIProvider | None = None):
        settings = get_settings()
        self._provider: LocalAIProvider = provider or OllamaProvider(max_concurrency=settings.local_ai_max_concurrency)

    def get_effective_config(self, db: Session | None, company_id: Any | None = None) -> LocalAIConfigResponse:
        """
        Resolve effective Local AI configuration using a strict safety precedence model:
        1. Process/environment `LOCAL_AI_ENABLED=false` is a HARD SAFETY OVERRIDE:
           persisted `local_ai_configs` rows cannot re-enable Local AI when disabled at the server level.
        2. When `LOCAL_AI_ENABLED=true`, per-company `local_ai_configs.enabled` controls tenant opt-in/opt-out
           (defaulting to True if no tenant row exists yet).
        3. Existing DB rows are never silently rewritten when overridden.
        """
        settings = get_settings()
        row: LocalAIConfig | None = None
        if db is not None and company_id is not None:
            row = db.scalars(select(LocalAIConfig).where(LocalAIConfig.company_id == company_id)).first()

        env_enabled = bool(settings.local_ai_enabled)
        db_enabled = bool(row.enabled) if row is not None else True
        effective_enabled = env_enabled and db_enabled

        return LocalAIConfigResponse(
            deployment_mode=settings.smartledger_deployment_mode,
            enabled=effective_enabled,
            required_on_startup=settings.local_ai_required_on_startup,
            provider=row.provider if row is not None else settings.local_ai_provider,
            base_url=row.base_url if row is not None else settings.local_ai_base_url,
            model_name=row.model_name if row is not None else settings.local_ai_model,
            timeout_seconds=row.timeout_seconds if row is not None else settings.local_ai_timeout_seconds,
            max_concurrency=settings.local_ai_max_concurrency,
            num_ctx=row.num_ctx if row is not None else settings.local_ai_num_ctx,
            num_predict=row.num_predict if row is not None else settings.local_ai_num_predict,
            keep_alive=row.keep_alive if row is not None else settings.local_ai_keep_alive,
            max_sample_rows=row.max_sample_rows if row is not None else settings.local_ai_max_sample_rows,
            allow_private_lan=settings.local_ai_allow_private_lan,
            notes=row.notes if row is not None else None,
            recommended_profiles=RECOMMENDED_HARDWARE_PROFILES,
            provisioning_instructions=PROVISIONING_INSTRUCTIONS,
            offline_import_instructions=OFFLINE_IMPORT_INSTRUCTIONS,
        )

    def update_config(
        self,
        db: Session,
        company: Company,
        payload: LocalAIConfigUpdate,
    ) -> LocalAIConfigResponse:
        settings = get_settings()
        current = self.get_effective_config(db, company.id)

        new_url = payload.base_url if payload.base_url is not None else current.base_url
        # Strict privacy validation: blocks all cloud AI APIs and public hosts
        validated_url = validate_local_ai_url(
            new_url,
            deployment_mode=settings.smartledger_deployment_mode,
            allow_private_lan=settings.local_ai_allow_private_lan,
        )

        row = db.scalars(select(LocalAIConfig).where(LocalAIConfig.company_id == company.id)).first()
        if row is None:
            row = LocalAIConfig(
                company_id=company.id,
                enabled=current.enabled,
                provider=current.provider,
                base_url=validated_url,
                model_name=current.model_name,
                timeout_seconds=current.timeout_seconds,
                num_ctx=current.num_ctx,
                num_predict=current.num_predict,
                keep_alive=current.keep_alive,
                max_sample_rows=current.max_sample_rows,
            )
            db.add(row)

        if payload.enabled is not None:
            row.enabled = payload.enabled
        if payload.provider is not None:
            row.provider = payload.provider
        row.base_url = validated_url
        if payload.model_name is not None:
            row.model_name = payload.model_name.strip()
        if payload.timeout_seconds is not None:
            row.timeout_seconds = payload.timeout_seconds
        if payload.num_ctx is not None:
            row.num_ctx = payload.num_ctx
        if payload.num_predict is not None:
            row.num_predict = payload.num_predict
        if payload.keep_alive is not None:
            row.keep_alive = payload.keep_alive.strip()
        if payload.max_sample_rows is not None:
            row.max_sample_rows = payload.max_sample_rows
        if payload.notes is not None:
            row.notes = payload.notes.strip() or None

        db.commit()
        return self.get_effective_config(db, company.id)

    def check_health(self, db: Session | None = None, company_id: Any | None = None) -> LocalAIHealthResponse:
        settings = get_settings()
        cfg = self.get_effective_config(db, company_id)
        try:
            validate_local_ai_url(
                cfg.base_url,
                deployment_mode=cfg.deployment_mode,
                allow_private_lan=cfg.allow_private_lan,
            )
        except LocalPrivacyViolationError as exc:
            return LocalAIHealthResponse(
                deployment_mode=cfg.deployment_mode,
                enabled=cfg.enabled,
                provider=cfg.provider,
                base_url=cfg.base_url,
                configured_model=cfg.model_name,
                reachable=False,
                model_available=False,
                status="privacy_blocked",
                message=str(exc),
            )

        if not cfg.enabled:
            reason = (
                "Local AI is disabled by server environment configuration (LOCAL_AI_ENABLED=false); "
                "application is running in 100% deterministic fallback mode with no outbound Ollama probes."
                if not settings.local_ai_enabled
                else "Local AI is disabled for this company (running 100% deterministically; no outbound Ollama probes)."
            )
            return LocalAIHealthResponse(
                deployment_mode=cfg.deployment_mode,
                enabled=False,
                provider=cfg.provider,
                base_url=cfg.base_url,
                configured_model=cfg.model_name,
                reachable=False,
                model_available=False,
                status="disabled",
                latency_ms=None,
                installed_models=[],
                message=reason,
            )

        reachable, model_available, latency_ms, models, msg = self._provider.check_health(
            base_url=cfg.base_url,
            model_name=cfg.model_name,
            timeout_seconds=min(cfg.timeout_seconds, 8),
            deployment_mode=cfg.deployment_mode,
            allow_private_lan=cfg.allow_private_lan,
        )

        if not reachable:
            status_val = "unreachable"
        elif not model_available:
            status_val = "model_missing"
        else:
            status_val = "ready"

        return LocalAIHealthResponse(
            deployment_mode=cfg.deployment_mode,
            enabled=cfg.enabled,
            provider=cfg.provider,
            base_url=cfg.base_url,
            configured_model=cfg.model_name,
            reachable=reachable,
            model_available=model_available,
            status=status_val,
            latency_ms=latency_ms,
            installed_models=models,
            message=msg,
        )

    def verify_startup_requirements(self) -> None:
        """
        Enforces local-mode startup requirement:
        - Always validates configured local AI URL against cloud/external hosts.
        - If SMARTLEDGER_DEPLOYMENT_MODE=local AND LOCAL_AI_ENABLED=true AND LOCAL_AI_REQUIRED_ON_STARTUP=true,
          fails fast with a clear error when local Ollama is unreachable or model is missing.
          Never silently switches to an external API.
        """
        settings = get_settings()
        validate_local_ai_url(
            settings.local_ai_base_url,
            deployment_mode=settings.smartledger_deployment_mode,
            allow_private_lan=settings.local_ai_allow_private_lan,
        )
        if (
            settings.smartledger_deployment_mode.lower() == "local"
            and settings.local_ai_enabled
            and settings.local_ai_required_on_startup
        ):
            health = self.check_health(db=None, company_id=None)
            if not health.reachable or not health.model_available:
                raise RuntimeError(
                    f"[SMARTLEDGER_DEPLOYMENT_MODE=local] Required local AI service ({health.provider} at "
                    f"{health.base_url}, model '{health.configured_model}') is unavailable: {health.message}. "
                    "SmartLedger will NEVER fall back to an external cloud AI API."
                )

    def assist_import_preparation(
        self,
        *,
        db: Session,
        company: Company,
        import_job: ImportJob,
        dataset_type: str,
        columns: list[str],
        sample_rows: list[dict[str, Any]],
        column_profiles: list[dict[str, Any]],
        rule_suggested_mapping: dict[str, str],
        ambiguous_fields: list[str],
    ) -> AIDataPrepResponse:
        """
        AI-assisted preparation step:
          Upload -> Local File Inspection -> Rule-Based Mapper -> Local LLM Assistance (headers + small sample only)
          -> Strict Pydantic validation -> Stored separately in ImportJob.ai_suggested_mapping -> User Review -> Deterministic Validation.
        """
        cfg = self.get_effective_config(db, company.id)
        safe_samples = _build_safe_sample_rows(sample_rows, cfg.max_sample_rows)
        t0 = time.perf_counter()

        if not cfg.enabled:
            return AIDataPrepResponse(
                import_job_id=import_job.id,
                dataset_type=dataset_type,
                ai_used=False,
                fallback_to_rules_used=True,
                provider=cfg.provider,
                model_name=cfg.model_name,
                elapsed_ms=int((time.perf_counter() - t0) * 1000),
                sample_rows_sent=0,
                warning_message="Local AI assistance is disabled. Rule-based mapping and deterministic validation remain active.",
                safety_guarantees=FINANCIAL_SAFETY_GUARANTEES,
            )

        schema = get_dataset_schema(dataset_type)
        valid_targets = {f.key for f in schema.fields}
        valid_source_cols = set(columns)
        existing_categories = [
            {"name": c.name, "type": c.type, "classification": c.classification}
            for c in db.scalars(select(Category).where(Category.company_id == company.id).limit(40)).all()
        ]

        system_prompt = (
            "You are a local financial data preparation assistant for SmartLedger. "
            "Respond ONLY with a valid JSON object matching the requested schema. "
            "CRITICAL SAFETY RULES: Never invent missing financial values, never modify numbers, "
            "never guess ambiguous DD/MM vs MM/DD dates (set date_is_ambiguous=true), "
            "never assume an ambiguous currency (set currency_is_ambiguous=true), "
            "and ONLY map source columns that exist verbatim in the provided `columns` list."
        )

        compact_payload = {
            "current_dataset_type": dataset_type,
            "registered_dataset_types": list(DATASET_REGISTRY.keys()),
            "target_fields": [
                {"key": f.key, "label": f.label, "required": f.required, "type": f.type}
                for f in schema.fields
            ],
            "columns": columns,
            "column_profiles": [
                {"name": p.get("name"), "inferred_type": p.get("inferred_type"), "null_count": p.get("null_count")}
                for p in column_profiles
            ],
            "rule_based_mapping": rule_suggested_mapping,
            "ambiguous_or_unmapped_fields": ambiguous_fields,
            "sample_rows": safe_samples,
            "existing_company_categories": existing_categories[:20],
            "required_json_shape": {
                "suggested_dataset_type": "one of registered_dataset_types",
                "dataset_confidence": "float 0..1",
                "dataset_explanation": "short string",
                "column_mappings": [
                    {
                        "target_field": "field key from target_fields",
                        "source_column": "exact header from columns or null",
                        "confidence": "float 0..1",
                        "explanation": "short reason",
                        "is_ambiguous": "bool",
                    }
                ],
                "format_hint": {
                    "likely_date_format": "YYYY-MM-DD | DD/MM/YYYY | MM/DD/YYYY | null",
                    "date_is_ambiguous": "bool",
                    "likely_decimal_separator": ". | , | null",
                    "likely_thousand_separator": ", | . | space | null",
                    "likely_currency": "3-letter ISO or null",
                    "currency_is_ambiguous": "bool",
                    "explanation": "short string",
                },
                "category_suggestions": [
                    {
                        "raw_value": "sample category/description text",
                        "suggested_category": "category name",
                        "suggested_classification": "operating | non_operating",
                        "confidence": "float 0..1",
                        "explanation": "short reason",
                    }
                ],
                "cleaning_recommendations": [
                    {
                        "field_name": "field key",
                        "recommendation": "safe human-reviewed cleaning advice",
                        "safe_deterministic_rule": "e.g. trim_whitespace | explicit_date_format | decimal_comma",
                        "requires_user_confirmation": True,
                    }
                ],
            },
        }

        try:
            raw_json, elapsed_ms = self._provider.generate_json(
                base_url=cfg.base_url,
                model_name=cfg.model_name,
                system_prompt=system_prompt,
                user_prompt=json.dumps(compact_payload, ensure_ascii=False),
                timeout_seconds=cfg.timeout_seconds,
                num_ctx=cfg.num_ctx,
                num_predict=cfg.num_predict,
                keep_alive=cfg.keep_alive,
                deployment_mode=cfg.deployment_mode,
                allow_private_lan=cfg.allow_private_lan,
            )
            parsed = LLMDataPrepRawOutput.model_validate(raw_json)
        except (
            LocalPrivacyViolationError,
            LocalAIUnavailableError,
            LocalAITimeoutError,
            LocalAIBusyError,
            LocalAIInvalidOutputError,
            ValidationError,
        ) as exc:
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            logger.warning("Local AI preparation degraded gracefully to deterministic rules: %s", exc)
            return AIDataPrepResponse(
                import_job_id=import_job.id,
                dataset_type=dataset_type,
                ai_used=False,
                fallback_to_rules_used=True,
                provider=cfg.provider,
                model_name=cfg.model_name,
                elapsed_ms=elapsed_ms,
                sample_rows_sent=len(safe_samples),
                warning_message=f"Local AI unavailable or returned invalid structured output ({exc}). Deterministic rule-based mapping remains active.",
                safety_guarantees=FINANCIAL_SAFETY_GUARANTEES,
            )

        # Strict deterministic post-filtering: reject any hallucinated target field or non-existent source column!
        sanitized_suggestions: list[LLMColumnSuggestion] = []
        ai_mapping_dict: dict[str, str] = {}
        for item in parsed.column_mappings:
            if item.target_field not in valid_targets:
                continue
            if item.source_column is not None and item.source_column not in valid_source_cols:
                continue
            sanitized_suggestions.append(item)
            if item.source_column:
                ai_mapping_dict[item.target_field] = item.source_column

        suggested_ds = (
            parsed.suggested_dataset_type
            if parsed.suggested_dataset_type in DATASET_REGISTRY
            else None
        )

        # Store AI suggestions SEPARATELY from confirmed `import_job.column_mapping`!
        import_job.ai_suggested_mapping = ai_mapping_dict
        import_job.ai_assistance_metadata = {
            "provider": cfg.provider,
            "model_name": cfg.model_name,
            "elapsed_ms": elapsed_ms,
            "sample_rows_sent": len(safe_samples),
            "suggested_dataset_type": suggested_ds,
            "dataset_confidence": parsed.dataset_confidence,
            "user_status": "pending_review",
        }
        db.commit()

        return AIDataPrepResponse(
            import_job_id=import_job.id,
            dataset_type=dataset_type,
            ai_used=True,
            fallback_to_rules_used=False,
            provider=cfg.provider,
            model_name=cfg.model_name,
            elapsed_ms=elapsed_ms,
            sample_rows_sent=len(safe_samples),
            suggested_dataset_type=suggested_ds,
            dataset_confidence=parsed.dataset_confidence,
            dataset_explanation=parsed.dataset_explanation or None,
            ai_suggested_mapping=ai_mapping_dict,
            column_suggestions=sanitized_suggestions,
            format_hint=parsed.format_hint,
            category_suggestions=parsed.category_suggestions[:10],
            cleaning_recommendations=parsed.cleaning_recommendations[:10],
            safety_guarantees=FINANCIAL_SAFETY_GUARANTEES,
        )

    def explain_validation_errors(
        self,
        *,
        db: Session,
        company: Company,
        import_job: ImportJob,
        errors: list[dict[str, Any]],
    ) -> AIErrorExplainResponse:
        cfg = self.get_effective_config(db, company.id)
        t0 = time.perf_counter()

        # Deduplicate by (error_code, field_name) and cap to 10 issues (minimal token footprint)
        unique_issues: list[dict[str, Any]] = []
        seen: set[tuple[str, str | None]] = set()
        for err in errors:
            code = str(err.get("error_code", "UNKNOWN"))
            fld = err.get("field_name")
            key = (code, str(fld) if fld else None)
            if key in seen:
                continue
            seen.add(key)
            unique_issues.append(
                {
                    "error_code": code,
                    "field_name": fld,
                    "error_message": _truncate_cell(err.get("error_message"), 160),
                    "suggested_correction": _truncate_cell(err.get("suggested_correction"), 120),
                }
            )
            if len(unique_issues) >= 10:
                break

        deterministic_fallback = [
            AIErrorExplanationItem(
                error_code=i["error_code"],
                field_name=i["field_name"],
                plain_english_explanation=str(i["error_message"] or i["error_code"]),
                recommended_fix=str(i["suggested_correction"] or "Review the source column and transformation settings."),
            )
            for i in unique_issues
        ]

        if not cfg.enabled or not unique_issues:
            return AIErrorExplainResponse(
                import_job_id=import_job.id,
                ai_used=False,
                provider=cfg.provider,
                model_name=cfg.model_name,
                elapsed_ms=int((time.perf_counter() - t0) * 1000),
                warning_message=None if unique_issues else "No validation errors to explain.",
                explanations=deterministic_fallback,
            )

        try:
            raw_json, elapsed_ms = self._provider.generate_json(
                base_url=cfg.base_url,
                model_name=cfg.model_name,
                system_prompt=(
                    "Explain SmartLedger import validation errors clearly for a finance user. "
                    "Return JSON {\"explanations\": [{\"error_code\": str, \"field_name\": str|null, "
                    "\"plain_english_explanation\": str, \"recommended_fix\": str}]}. "
                    "Never advise bypassing validation or inventing financial figures."
                ),
                user_prompt=json.dumps({"dataset_type": import_job.dataset_type, "issues": unique_issues}),
                timeout_seconds=cfg.timeout_seconds,
                num_ctx=cfg.num_ctx,
                num_predict=cfg.num_predict,
                keep_alive=cfg.keep_alive,
                deployment_mode=cfg.deployment_mode,
                allow_private_lan=cfg.allow_private_lan,
            )
            parsed = LLMErrorExplainRawOutput.model_validate(raw_json)
            return AIErrorExplainResponse(
                import_job_id=import_job.id,
                ai_used=True,
                provider=cfg.provider,
                model_name=cfg.model_name,
                elapsed_ms=elapsed_ms,
                explanations=parsed.explanations or deterministic_fallback,
            )
        except Exception as exc:
            return AIErrorExplainResponse(
                import_job_id=import_job.id,
                ai_used=False,
                provider=cfg.provider,
                model_name=cfg.model_name,
                elapsed_ms=int((time.perf_counter() - t0) * 1000),
                warning_message=f"Local AI explanation unavailable ({exc}); showing deterministic explanations.",
                explanations=deterministic_fallback,
            )

    def generate_import_summary(
        self,
        *,
        db: Session,
        company: Company,
        import_job: ImportJob,
    ) -> AIImportSummaryResponse:
        cfg = self.get_effective_config(db, company.id)
        t0 = time.perf_counter()
        recon = import_job.reconciliation_summary or {}
        facts = {
            "filename": import_job.original_filename,
            "dataset_type": import_job.dataset_type or import_job.target_entity,
            "status": import_job.status,
            "total_rows": import_job.total_rows,
            "rows_imported": import_job.rows_imported,
            "rows_rejected": import_job.rows_rejected,
            "duplicate_rows": import_job.duplicate_rows,
            "accepted_total_by_currency": recon.get("accepted_total_by_currency", {}),
            "unexplained_difference_by_currency": recon.get("unexplained_difference_by_currency", {}),
        }

        det_headline = (
            f"{facts['dataset_type']} batch '{facts['filename'] or import_job.id}': "
            f"{facts['rows_imported']} imported, {facts['rows_rejected']} rejected, {facts['duplicate_rows']} duplicates."
        )
        det_bullets = [
            f"Total source rows evaluated: {facts['total_rows']}",
            f"Accepted totals by currency: {facts['accepted_total_by_currency'] or 'N/A'}",
            f"Unexplained reconciliation delta: {facts['unexplained_difference_by_currency'] or '0.00'}",
        ]
        det_cautions = []
        if facts["rows_rejected"]:
            det_cautions.append(f"{facts['rows_rejected']} row(s) were rejected and excluded from financial KPIs.")
        if facts["duplicate_rows"]:
            det_cautions.append(f"{facts['duplicate_rows']} duplicate row(s) were skipped to prevent double counting.")

        if not cfg.enabled:
            return AIImportSummaryResponse(
                import_job_id=import_job.id,
                ai_used=False,
                provider=cfg.provider,
                model_name=cfg.model_name,
                elapsed_ms=int((time.perf_counter() - t0) * 1000),
                headline=det_headline,
                bullets=det_bullets,
                cautions=det_cautions,
            )

        try:
            raw_json, elapsed_ms = self._provider.generate_json(
                base_url=cfg.base_url,
                model_name=cfg.model_name,
                system_prompt=(
                    "Summarize a SmartLedger financial import strictly from the provided reconciliation facts. "
                    "Never invent or alter any number. Return JSON {\"headline\": str, \"bullets\": [str], \"cautions\": [str]}."
                ),
                user_prompt=json.dumps(facts),
                timeout_seconds=cfg.timeout_seconds,
                num_ctx=cfg.num_ctx,
                num_predict=cfg.num_predict,
                keep_alive=cfg.keep_alive,
                deployment_mode=cfg.deployment_mode,
                allow_private_lan=cfg.allow_private_lan,
            )
            parsed = LLMImportSummaryRawOutput.model_validate(raw_json)
            return AIImportSummaryResponse(
                import_job_id=import_job.id,
                ai_used=True,
                provider=cfg.provider,
                model_name=cfg.model_name,
                elapsed_ms=elapsed_ms,
                headline=parsed.headline,
                bullets=parsed.bullets or det_bullets,
                cautions=parsed.cautions,
            )
        except Exception as exc:
            return AIImportSummaryResponse(
                import_job_id=import_job.id,
                ai_used=False,
                provider=cfg.provider,
                model_name=cfg.model_name,
                elapsed_ms=int((time.perf_counter() - t0) * 1000),
                warning_message=f"Local AI summary unavailable ({exc}); showing deterministic summary.",
                headline=det_headline,
                bullets=det_bullets,
                cautions=det_cautions,
            )

    def generate_structured_json(
        self,
        *,
        db: Session | None,
        company_id: Any | None,
        system_prompt: str,
        user_prompt: str,
        timeout_seconds: int | None = None,
        num_ctx: int | None = None,
        num_predict: int | None = None,
    ) -> tuple[dict[str, Any], int, str]:
        """
        Generic strictly-local structured JSON inference entry point for CFO Agent Runtime.
        Enforces local/private-LAN URL policy, single-concurrency semaphore, and configured
        timeouts without altering any existing import-preparation methods.
        """
        settings = get_settings()
        cfg = self.get_effective_config(db, company_id)
        if not cfg.enabled:
            raise LocalAIUnavailableError("Local AI is disabled for this workspace.")

        safe_url = validate_local_ai_url(
            cfg.base_url,
            deployment_mode=cfg.deployment_mode,
            allow_private_lan=cfg.allow_private_lan,
        )
        effective_timeout = min(
            int(cfg.timeout_seconds),
            int(timeout_seconds or settings.cfo_agent_llm_call_timeout_seconds),
        )
        raw_json, elapsed_ms = self._provider.generate_json(
            base_url=safe_url,
            model_name=cfg.model_name,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            timeout_seconds=max(1, effective_timeout),
            num_ctx=int(num_ctx or cfg.num_ctx),
            num_predict=int(num_predict or cfg.num_predict),
            keep_alive=cfg.keep_alive,
            deployment_mode=cfg.deployment_mode,
            allow_private_lan=cfg.allow_private_lan,
        )
        return raw_json, elapsed_ms, cfg.model_name


_default_local_ai_service: LocalAIService | None = None


def get_local_ai_service() -> LocalAIService:
    global _default_local_ai_service
    if _default_local_ai_service is None:
        _default_local_ai_service = LocalAIService()
    return _default_local_ai_service
