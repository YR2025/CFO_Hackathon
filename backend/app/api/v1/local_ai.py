from __future__ import annotations

from pathlib import Path
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.api.deps import TenantContext, get_tenant_context, require_admin_role, require_write_role
from app.core.database import get_db
from app.models import DataManagementAuditLog, ImportErrorRecord, ImportJob
from app.services.import_engine.inspector import inspect_file_intelligently
from app.services.import_engine.mapper import compute_column_mapping_suggestions
from app.services.import_engine.registry import UnsupportedDatasetTypeError, normalize_dataset_type
from app.services.local_ai import LocalPrivacyViolationError, get_local_ai_service
from app.services.local_ai.schemas import (
    AIDataPrepResponse,
    AIErrorExplainRequest,
    AIErrorExplainResponse,
    AIImportSummaryResponse,
    LocalAIConfigResponse,
    LocalAIConfigUpdate,
    LocalAIHealthResponse,
)

router = APIRouter(prefix="/local-ai", tags=["Local AI & Model Management"])


def _get_company_job(db: Session, company_id: uuid.UUID, job_id: uuid.UUID) -> ImportJob:
    job = db.scalars(
        select(ImportJob).where(and_(ImportJob.id == job_id, ImportJob.company_id == company_id))
    ).first()
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Import job not found.")
    return job


@router.get("/config", response_model=LocalAIConfigResponse)
def get_local_ai_config(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    return get_local_ai_service().get_effective_config(db, ctx.company.id)


@router.put("/config", response_model=LocalAIConfigResponse)
def update_local_ai_config(
    payload: LocalAIConfigUpdate,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    svc = get_local_ai_service()
    try:
        updated = svc.update_config(db, ctx.company, payload)
    except LocalPrivacyViolationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    db.add(
        DataManagementAuditLog(
            company_id=ctx.company.id,
            company_name_snapshot=ctx.company.name,
            user_id=ctx.user.id,
            user_email_snapshot=ctx.user.email,
            operation="ai_config_updated",
            status="completed",
            details={
                "enabled": updated.enabled,
                "provider": updated.provider,
                "base_url": updated.base_url,
                "model_name": updated.model_name,
                "timeout_seconds": updated.timeout_seconds,
            },
        )
    )
    db.commit()
    return updated


@router.get("/health", response_model=LocalAIHealthResponse)
def local_ai_health(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    return get_local_ai_service().check_health(db, ctx.company.id)


@router.post("/test-connection", response_model=LocalAIHealthResponse)
def test_local_ai_connection(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    return get_local_ai_service().check_health(db, ctx.company.id)


@router.post("/imports/{job_id}/assist", response_model=AIDataPrepResponse)
def assist_import_with_local_ai(
    job_id: uuid.UUID,
    dataset_type: str | None = None,
    sheet_name: str | None = None,
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    job = _get_company_job(db, ctx.company.id, job_id)
    if not job.stored_file_path or not Path(job.stored_file_path).exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Staged file is no longer available.")

    file_type = job.data_source.source_type if job.data_source else "csv"
    try:
        resolved_type = normalize_dataset_type(dataset_type or job.dataset_type, job.target_entity)
    except UnsupportedDatasetTypeError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    inspection, columns, sample_rows = inspect_file_intelligently(
        Path(job.stored_file_path),
        file_type,
        sheet_name=sheet_name or job.sheet_name,
    )
    rule_suggested, mapping_suggestions, _ = compute_column_mapping_suggestions(
        columns=columns,
        dataset_type=resolved_type,
        profiles=inspection.column_profiles,
    )
    ambiguous_fields = [
        s.target_field
        for s in mapping_suggestions
        if s.confidence_level in ("low", "unmapped") or s.needs_confirmation
    ]

    return get_local_ai_service().assist_import_preparation(
        db=db,
        company=ctx.company,
        import_job=job,
        dataset_type=resolved_type,
        columns=columns,
        sample_rows=sample_rows,
        column_profiles=[p.model_dump() for p in inspection.column_profiles],
        rule_suggested_mapping=rule_suggested,
        ambiguous_fields=ambiguous_fields,
    )


@router.post("/imports/{job_id}/reject-suggestions")
def reject_ai_suggestions(
    job_id: uuid.UUID,
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    """Explicitly record user rejection of AI suggestions without altering confirmed column_mapping."""
    job = _get_company_job(db, ctx.company.id, job_id)
    meta = dict(job.ai_assistance_metadata or {})
    meta["user_status"] = "rejected"
    job.ai_assistance_metadata = meta
    db.commit()
    return {
        "import_job_id": str(job.id),
        "user_status": "rejected",
        "confirmed_column_mapping_preserved": True,
    }


@router.post("/imports/{job_id}/explain-errors", response_model=AIErrorExplainResponse)
def explain_import_errors(
    job_id: uuid.UUID,
    payload: AIErrorExplainRequest | None = None,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    job = _get_company_job(db, ctx.company.id, job_id)
    errors = list(payload.errors) if (payload and payload.errors) else []
    if not errors:
        db_errs = db.scalars(
            select(ImportErrorRecord)
            .where(and_(ImportErrorRecord.company_id == ctx.company.id, ImportErrorRecord.import_job_id == job.id))
            .limit(30)
        ).all()
        errors = [
            {
                "error_code": e.error_code,
                "field_name": e.field_name,
                "error_message": e.error_message,
                "suggested_correction": e.suggested_correction,
            }
            for e in db_errs
        ]
    return get_local_ai_service().explain_validation_errors(
        db=db,
        company=ctx.company,
        import_job=job,
        errors=errors,
    )


@router.post("/imports/{job_id}/summary", response_model=AIImportSummaryResponse)
def summarize_import_job(
    job_id: uuid.UUID,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    job = _get_company_job(db, ctx.company.id, job_id)
    return get_local_ai_service().generate_import_summary(
        db=db,
        company=ctx.company,
        import_job=job,
    )
