from __future__ import annotations

import csv
import io
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.api.deps import TenantContext, get_tenant_context, require_write_role
from app.core.database import get_db
from app.core.security import decrypt_json_payload, encrypt_json_payload, redact_connection_config
from app.models import DataSource, ImportErrorRecord, ImportJob, ImportMappingProfile
from app.schemas.ingestion import (
    DataSourceResponse,
    DatasetTypeInfo,
    FilePreviewRequest,
    FilePreviewResponse,
    FileSheetInspectRequest,
    FileUploadResponse,
    ImportConfirmRequest,
    ImportConfirmResponse,
    ImportErrorItem,
    ImportJobResponse,
    ImportRollbackRequest,
    ImportRollbackResponse,
    MappingProfileCreate,
    MappingProfileResponse,
    MappingProfileUpdate,
    SqlConnectionConfig,
    SqlMappingSaveRequest,
    SqlSchemaDiscoveryResponse,
    SqlSyncPreviewResponse,
    SqlTablePreviewRequest,
    SqlTablePreviewResponse,
    SqlTestResponse,
)
from app.services.import_engine.inspector import inspect_file_intelligently
from app.services.import_engine.mapper import compute_column_mapping_suggestions
from app.services.import_engine.persistence import (
    RollbackProtectedError,
    execute_flexible_import,
    rollback_import_job,
)
from app.services.import_engine.registry import (
    UnsupportedDatasetTypeError,
    assert_dataset_supported,
    get_dataset_schema,
    list_all_dataset_types,
    normalize_dataset_type,
)
from app.services.import_engine.validator import export_rejected_rows_csv, validate_dataset_rows
from app.services.importer import (
    backfill_cash_entries_for_transactions,
    load_rows_from_file,
    save_uploaded_file,
)
from app.services.sql_connector import (
    SqlSecurityError,
    discover_sql_tables,
    preview_sql_sync_validation,
    preview_sql_table,
    sync_sql_data_source,
    test_sql_connection,
    validate_safe_identifier,
)

router = APIRouter(tags=["Data Sources & Ingestion"])

SAMPLE_TEMPLATES: dict[str, tuple[list[str], list[list[str]]]] = {
    "transactions": (
        [
            "external_id",
            "transaction_date",
            "type",
            "description",
            "amount",
            "currency",
            "category",
            "department",
            "customer",
            "vendor",
            "status",
            "payment_status",
            "outstanding_amount",
            "classification",
            "reference_number",
        ],
        [
            [
                "TX-2026-001",
                "2026-01-15",
                "revenue",
                "Enterprise Annual Subscription",
                "45000.00",
                "EGP",
                "Subscriptions",
                "Sales",
                "Cairo Holdings",
                "",
                "posted",
                "paid",
                "0.00",
                "operating",
                "INV-2026-001",
            ],
            [
                "TX-2026-002",
                "2026-01-20",
                "expense",
                "Cloud Infrastructure Hosting",
                "12500.00",
                "EGP",
                "Cloud & IT",
                "Engineering",
                "",
                "CloudScale MEA",
                "posted",
                "partially_paid",
                "4500.00",
                "operating",
                "BILL-2026-001",
            ],
        ],
    ),
    "bank_statements": (
        [
            "external_id",
            "value_date",
            "description",
            "debit",
            "credit",
            "currency",
            "category",
            "payment_method",
            "reference_number",
            "account_code",
            "status",
        ],
        [
            [
                "STMT-2026-001",
                "2026-01-16",
                "Customer Wire Receipt INV-2026-001",
                "",
                "45000.00",
                "EGP",
                "operating",
                "Bank Wire",
                "WR-88412",
                "1010",
                "posted",
            ],
            [
                "STMT-2026-002",
                "2026-01-22",
                "Vendor Payment CloudScale MEA",
                "8000.00",
                "",
                "EGP",
                "operating",
                "ACH Transfer",
                "ACH-44219",
                "1010",
                "posted",
            ],
        ],
    ),
    "budgets": (
        [
            "external_id",
            "budget_name",
            "fiscal_year",
            "period_start",
            "period_end",
            "line_type",
            "department",
            "category",
            "planned_amount",
            "currency",
            "notes",
        ],
        [
            [
                "BGT-2026-01-REV",
                "FY 2026 Operating Plan",
                "2026",
                "2026-01-01",
                "2026-01-31",
                "revenue",
                "Sales",
                "Subscriptions",
                "150000.00",
                "EGP",
                "Q1 target run-rate",
            ],
            [
                "BGT-2026-01-EXP",
                "FY 2026 Operating Plan",
                "2026",
                "2026-01-01",
                "2026-01-31",
                "expense",
                "Engineering",
                "Cloud & IT",
                "35000.00",
                "EGP",
                "Production cluster budget",
            ],
        ],
    ),
    "chart_of_accounts": (
        [
            "code",
            "name",
            "account_type",
            "sub_type",
            "currency",
            "opening_balance",
            "is_active",
        ],
        [
            ["1010", "Primary Operating Bank (EGP)", "asset", "cash", "EGP", "250000.00", "true"],
            ["1200", "Accounts Receivable", "asset", "ar", "EGP", "0.00", "true"],
            ["2010", "Accounts Payable", "liability", "ap", "EGP", "0.00", "true"],
            ["4000", "Subscription Revenue", "revenue", "operating_revenue", "EGP", "0.00", "true"],
            ["5100", "Cloud Hosting Expense", "expense", "operating_expense", "EGP", "0.00", "true"],
        ],
    ),
}


def _serialize_data_source(ds: DataSource) -> DataSourceResponse:
    safe_cfg = None
    if ds.encrypted_config:
        try:
            safe_cfg = redact_connection_config(decrypt_json_payload(ds.encrypted_config))
        except Exception:
            safe_cfg = {"error": "Encrypted configuration present"}
    return DataSourceResponse(
        id=ds.id,
        company_id=ds.company_id,
        name=ds.name,
        source_type=ds.source_type,
        status=ds.status,
        safe_config=safe_cfg,
        table_mapping=ds.table_mapping,
        sync_cursor_column=ds.sync_cursor_column,
        last_cursor_value=ds.last_cursor_value,
        last_synced_at=ds.last_synced_at,
        total_rows_imported=ds.total_rows_imported,
        total_rows_rejected=ds.total_rows_rejected,
        last_error_message=ds.last_error_message,
        created_at=ds.created_at,
        updated_at=ds.updated_at,
    )


def _get_company_source(db: Session, company_id: uuid.UUID, source_id: uuid.UUID) -> DataSource:
    ds = db.scalars(
        select(DataSource).where(and_(DataSource.id == source_id, DataSource.company_id == company_id))
    ).first()
    if ds is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Data source not found.")
    return ds


def _get_company_job(db: Session, company_id: uuid.UUID, job_id: uuid.UUID) -> ImportJob:
    job = db.scalars(
        select(ImportJob).where(and_(ImportJob.id == job_id, ImportJob.company_id == company_id))
    ).first()
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Import job not found.")
    return job


# --- Dataset Schema Registry & Sample Templates ---
@router.get("/imports/dataset-types", response_model=list[DatasetTypeInfo])
def list_dataset_types(ctx: TenantContext = Depends(get_tenant_context)):
    return list_all_dataset_types()


@router.get("/imports/templates/{dataset_type}")
def download_dataset_template(
    dataset_type: str,
    ctx: TenantContext = Depends(get_tenant_context),
):
    try:
        resolved = normalize_dataset_type(dataset_type)
        assert_dataset_supported(resolved)
    except UnsupportedDatasetTypeError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    headers, sample_rows = SAMPLE_TEMPLATES[resolved]
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    for row in sample_rows:
        writer.writerow(row)
    return Response(
        content=buf.getvalue().encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="smartledger_template_{resolved}.csv"'},
    )


# --- Mapping Profiles CRUD ---
@router.get("/imports/mapping-profiles", response_model=list[MappingProfileResponse])
def list_mapping_profiles(
    dataset_type: str | None = Query(default=None),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    stmt = select(ImportMappingProfile).where(ImportMappingProfile.company_id == ctx.company.id)
    if dataset_type:
        try:
            resolved = normalize_dataset_type(dataset_type)
            stmt = stmt.where(ImportMappingProfile.dataset_type == resolved)
        except UnsupportedDatasetTypeError:
            stmt = stmt.where(ImportMappingProfile.dataset_type == dataset_type)
    items = db.scalars(stmt.order_by(ImportMappingProfile.name.asc())).all()
    return [
        MappingProfileResponse(
            id=p.id,
            company_id=p.company_id,
            name=p.name,
            dataset_type=p.dataset_type,
            column_mapping=p.column_mapping,
            transform_options=p.transform_options,
            created_at=p.created_at,
            updated_at=p.updated_at,
        )
        for p in items
    ]


@router.post("/imports/mapping-profiles", response_model=MappingProfileResponse, status_code=status.HTTP_201_CREATED)
def create_mapping_profile(
    payload: MappingProfileCreate,
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    try:
        resolved = normalize_dataset_type(payload.dataset_type)
        assert_dataset_supported(resolved)
    except UnsupportedDatasetTypeError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    name = payload.name.strip()
    existing = db.scalars(
        select(ImportMappingProfile).where(
            and_(ImportMappingProfile.company_id == ctx.company.id, ImportMappingProfile.name == name)
        )
    ).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A mapping profile with this name already exists.")

    profile = ImportMappingProfile(
        company_id=ctx.company.id,
        name=name,
        dataset_type=resolved,
        column_mapping={k: v for k, v in payload.column_mapping.items() if v},
        transform_options=payload.transform_options.model_dump() if payload.transform_options else None,
        created_by_user_id=ctx.user.id,
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return MappingProfileResponse(
        id=profile.id,
        company_id=profile.company_id,
        name=profile.name,
        dataset_type=profile.dataset_type,
        column_mapping=profile.column_mapping,
        transform_options=profile.transform_options,
        created_at=profile.created_at,
        updated_at=profile.updated_at,
    )


@router.put("/imports/mapping-profiles/{profile_id}", response_model=MappingProfileResponse)
def update_mapping_profile(
    profile_id: uuid.UUID,
    payload: MappingProfileUpdate,
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    profile = db.scalars(
        select(ImportMappingProfile).where(
            and_(ImportMappingProfile.id == profile_id, ImportMappingProfile.company_id == ctx.company.id)
        )
    ).first()
    if profile is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mapping profile not found.")

    if payload.name is not None:
        new_name = payload.name.strip()
        dup = db.scalars(
            select(ImportMappingProfile).where(
                and_(
                    ImportMappingProfile.company_id == ctx.company.id,
                    ImportMappingProfile.name == new_name,
                    ImportMappingProfile.id != profile.id,
                )
            )
        ).first()
        if dup:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A mapping profile with this name already exists.")
        profile.name = new_name
    if payload.dataset_type is not None:
        try:
            resolved = normalize_dataset_type(payload.dataset_type)
            assert_dataset_supported(resolved)
        except UnsupportedDatasetTypeError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        profile.dataset_type = resolved
    if payload.column_mapping is not None:
        profile.column_mapping = {k: v for k, v in payload.column_mapping.items() if v}
    if payload.transform_options is not None:
        profile.transform_options = payload.transform_options.model_dump()

    db.commit()
    db.refresh(profile)
    return MappingProfileResponse(
        id=profile.id,
        company_id=profile.company_id,
        name=profile.name,
        dataset_type=profile.dataset_type,
        column_mapping=profile.column_mapping,
        transform_options=profile.transform_options,
        created_at=profile.created_at,
        updated_at=profile.updated_at,
    )


@router.delete("/imports/mapping-profiles/{profile_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_mapping_profile(
    profile_id: uuid.UUID,
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    profile = db.scalars(
        select(ImportMappingProfile).where(
            and_(ImportMappingProfile.id == profile_id, ImportMappingProfile.company_id == ctx.company.id)
        )
    ).first()
    if profile is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mapping profile not found.")
    db.delete(profile)
    db.commit()


# --- Data Source Listing & Sync History ---
@router.get("/data-sources", response_model=list[DataSourceResponse])
def list_data_sources(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    items = db.scalars(
        select(DataSource)
        .where(DataSource.company_id == ctx.company.id)
        .order_by(DataSource.created_at.desc())
    ).all()
    return [_serialize_data_source(ds) for ds in items]


@router.post("/data-sources/backfill-cash-entries")
def backfill_company_cash_entries(
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    created = backfill_cash_entries_for_transactions(db, company_id=ctx.company.id)
    return {
        "company_id": str(ctx.company.id),
        "cash_entries_created": created,
    }


@router.delete("/data-sources/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_data_source(
    source_id: uuid.UUID,
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    ds = _get_company_source(db, ctx.company.id, source_id)
    db.delete(ds)
    db.commit()


@router.get("/imports/jobs", response_model=list[ImportJobResponse])
def list_import_jobs(
    source_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    stmt = select(ImportJob).where(ImportJob.company_id == ctx.company.id)
    if source_id:
        stmt = stmt.where(ImportJob.data_source_id == source_id)
    jobs = db.scalars(stmt.order_by(ImportJob.created_at.desc()).limit(limit)).all()
    return [
        ImportJobResponse(
            id=j.id,
            company_id=j.company_id,
            data_source_id=j.data_source_id,
            data_source_name=j.data_source.name if j.data_source else None,
            job_type=j.job_type,
            target_entity=j.target_entity,
            dataset_type=j.dataset_type or normalize_dataset_type(None, j.target_entity),
            status=j.status,
            original_filename=j.original_filename,
            sheet_name=j.sheet_name,
            total_rows=j.total_rows,
            rows_imported=j.rows_imported,
            rows_rejected=j.rows_rejected,
            duplicate_rows=j.duplicate_rows,
            error_count=j.error_count,
            started_at=j.started_at,
            completed_at=j.completed_at,
            summary_metadata=j.summary_metadata,
            reconciliation_summary=j.reconciliation_summary,
            created_at=j.created_at,
        )
        for j in jobs
    ]


@router.get("/imports/jobs/{job_id}/errors", response_model=list[ImportErrorItem])
def list_import_job_errors(
    job_id: uuid.UUID,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    _get_company_job(db, ctx.company.id, job_id)
    errs = db.scalars(
        select(ImportErrorRecord)
        .where(
            and_(
                ImportErrorRecord.company_id == ctx.company.id,
                ImportErrorRecord.import_job_id == job_id,
            )
        )
        .order_by(ImportErrorRecord.row_number.asc())
        .limit(500)
    ).all()
    return [
        ImportErrorItem(
            id=e.id,
            row_number=e.row_number,
            source_row_id=e.source_row_id,
            field_name=e.field_name,
            severity="warning" if e.severity == "warning" else "error",
            error_code=e.error_code,
            error_message=e.error_message,
            suggested_correction=e.suggested_correction,
            raw_row_data=e.raw_row_data,
        )
        for e in errs
    ]


@router.get("/imports/jobs/{job_id}/errors/export")
def export_import_job_errors_csv(
    job_id: uuid.UUID,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    job = _get_company_job(db, ctx.company.id, job_id)
    errs = db.scalars(
        select(ImportErrorRecord)
        .where(
            and_(
                ImportErrorRecord.company_id == ctx.company.id,
                ImportErrorRecord.import_job_id == job_id,
            )
        )
        .order_by(ImportErrorRecord.row_number.asc())
    ).all()
    items = [
        ImportErrorItem(
            id=e.id,
            row_number=e.row_number,
            source_row_id=e.source_row_id,
            field_name=e.field_name,
            severity="warning" if e.severity == "warning" else "error",
            error_code=e.error_code,
            error_message=e.error_message,
            suggested_correction=e.suggested_correction,
            raw_row_data=e.raw_row_data,
        )
        for e in errs
    ]
    csv_bytes = export_rejected_rows_csv(items)
    fname = f"rejected_rows_{job.id}.csv"
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.post("/imports/jobs/{job_id}/rollback", response_model=ImportRollbackResponse)
def rollback_import_batch(
    job_id: uuid.UUID,
    payload: ImportRollbackRequest | None = None,
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    job = _get_company_job(db, ctx.company.id, job_id)
    req = payload or ImportRollbackRequest()
    try:
        return rollback_import_job(
            db=db,
            company=ctx.company,
            job=job,
            force_skip_modified=req.force_skip_modified,
        )
    except RollbackProtectedError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"message": str(exc), "protected_reasons": exc.reasons},
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


# --- Flexible Excel / CSV Import Workflow ---
@router.post("/imports/upload", response_model=FileUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_file_for_import(
    file: UploadFile = File(...),
    source_name: str | None = Form(default=None),
    data_source_id: uuid.UUID | None = Form(default=None),
    target_entity: str = Form(default="transactions"),
    dataset_type: str | None = Form(default=None),
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    content = await file.read()
    filename = file.filename or "upload.csv"
    try:
        stored_path, file_type = save_uploaded_file(ctx.company.id, filename, content)
        inspection, columns, sample_rows = inspect_file_intelligently(stored_path, file_type)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unable to parse uploaded file: {exc}")

    # Determine dataset type:
    # - 'auto' selects the top classifier suggestion (even if unsupported, never falling back silently)
    # - explicit dataset_type validates against registry
    # - legacy callers passing only target_entity stay 100% compatible
    if dataset_type and dataset_type.strip().lower() == "auto":
        resolved_type = (
            inspection.dataset_suggestions[0].dataset_type
            if inspection.dataset_suggestions
            else "transactions"
        )
    else:
        try:
            resolved_type = normalize_dataset_type(dataset_type, target_entity)
        except UnsupportedDatasetTypeError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    schema = get_dataset_schema(resolved_type)

    if data_source_id:
        ds = _get_company_source(db, ctx.company.id, data_source_id)
    else:
        ds_name = (source_name or f"{Path(filename).stem} ({file_type.upper()})").strip()[:180]
        ds = DataSource(
            company_id=ctx.company.id,
            name=ds_name,
            source_type=file_type,
            status="configured",
        )
        db.add(ds)
        db.flush()

    suggested, mapping_suggestions, req_map_conf = compute_column_mapping_suggestions(
        columns=columns,
        dataset_type=resolved_type,
        profiles=inspection.column_profiles,
    )

    job = ImportJob(
        company_id=ctx.company.id,
        data_source_id=ds.id,
        job_type="file_upload",
        target_entity=schema.destination_entity,
        dataset_type=resolved_type,
        status="uploaded",
        original_filename=filename,
        stored_file_path=str(stored_path),
        sheet_name=inspection.selected_sheet,
        column_mapping=suggested,
        total_rows=inspection.total_rows_detected,
        created_by_user_id=ctx.user.id,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    return FileUploadResponse(
        import_job_id=job.id,
        data_source_id=ds.id,
        original_filename=filename,
        file_type=file_type,  # type: ignore[arg-type]
        sheets=inspection.sheets,
        selected_sheet=inspection.selected_sheet,
        columns=columns,
        sample_rows=sample_rows,
        total_rows_detected=inspection.total_rows_detected,
        suggested_mapping=suggested,
        target_fields=schema.to_legacy_target_fields(),
        dataset_type=resolved_type,
        inspection=inspection,
        mapping_suggestions=mapping_suggestions,
        requires_mapping_confirmation=req_map_conf,
    )


@router.post("/imports/{job_id}/inspect", response_model=FileUploadResponse)
def inspect_file_sheet(
    job_id: uuid.UUID,
    payload: FileSheetInspectRequest,
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    job = _get_company_job(db, ctx.company.id, job_id)
    if not job.stored_file_path or not Path(job.stored_file_path).exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Staged file is no longer available.")

    file_type = job.data_source.source_type if job.data_source else "csv"
    try:
        inspection, columns, sample_rows = inspect_file_intelligently(
            Path(job.stored_file_path), file_type, sheet_name=payload.sheet_name
        )
        resolved_type = normalize_dataset_type(payload.dataset_type, payload.target_entity)
    except UnsupportedDatasetTypeError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Sheet inspection failed: {exc}")

    schema = get_dataset_schema(resolved_type)
    suggested, mapping_suggestions, req_map_conf = compute_column_mapping_suggestions(
        columns=columns,
        dataset_type=resolved_type,
        profiles=inspection.column_profiles,
    )
    job.sheet_name = inspection.selected_sheet
    job.dataset_type = resolved_type
    job.target_entity = schema.destination_entity
    job.total_rows = inspection.total_rows_detected
    db.commit()

    return FileUploadResponse(
        import_job_id=job.id,
        data_source_id=job.data_source_id,
        original_filename=job.original_filename or "file",
        file_type="excel" if file_type == "excel" else "csv",
        sheets=inspection.sheets,
        selected_sheet=inspection.selected_sheet,
        columns=columns,
        sample_rows=sample_rows,
        total_rows_detected=inspection.total_rows_detected,
        suggested_mapping=suggested,
        target_fields=schema.to_legacy_target_fields(),
        dataset_type=resolved_type,
        inspection=inspection,
        mapping_suggestions=mapping_suggestions,
        requires_mapping_confirmation=req_map_conf,
    )


@router.post("/imports/{job_id}/preview", response_model=FilePreviewResponse)
def preview_file_import(
    job_id: uuid.UUID,
    payload: FilePreviewRequest,
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    job = _get_company_job(db, ctx.company.id, job_id)
    if not job.stored_file_path or not Path(job.stored_file_path).exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Staged file is no longer available.")

    try:
        resolved_type = normalize_dataset_type(payload.dataset_type or job.dataset_type, payload.target_entity)
        schema = assert_dataset_supported(resolved_type)
    except UnsupportedDatasetTypeError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    file_type = job.data_source.source_type if job.data_source else "csv"
    sheet_name = payload.sheet_name or job.sheet_name

    try:
        raw_rows = load_rows_from_file(Path(job.stored_file_path), file_type, sheet_name=sheet_name)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unable to read rows from file: {exc}")

    effective_default_ccy = (
        payload.default_currency
        if payload.transform_options is not None
        else (payload.default_currency or ctx.company.base_currency)
    )
    preview_results, importable_records, all_issues, reconciliation = validate_dataset_rows(
        db=db,
        company=ctx.company,
        data_source_id=job.data_source_id,
        raw_rows=raw_rows,
        column_mapping=payload.column_mapping,
        dataset_type=resolved_type,
        default_currency=effective_default_ccy,
        transform_options=payload.transform_options,
    )

    job.sheet_name = sheet_name
    job.dataset_type = resolved_type
    job.target_entity = schema.destination_entity
    job.column_mapping = payload.column_mapping
    job.transform_options = payload.transform_options.model_dump() if payload.transform_options else None
    job.reconciliation_summary = reconciliation.model_dump()
    job.status = "previewed"
    job.total_rows = len(raw_rows)
    db.commit()

    return FilePreviewResponse(
        import_job_id=job.id,
        target_entity=schema.destination_entity,
        dataset_type=resolved_type,
        total_rows=len(raw_rows),
        valid_rows=reconciliation.valid_rows,
        warning_rows=reconciliation.warning_rows,
        invalid_rows=reconciliation.error_rows,
        duplicate_rows=reconciliation.duplicate_rows,
        preview_rows=preview_results[:100],
        errors=all_issues[:250],
        can_confirm=len(importable_records) > 0,
        reconciliation=reconciliation,
        requires_acknowledgment=reconciliation.requires_explicit_acknowledgment,
    )


@router.post("/imports/{job_id}/preview/rejected-export")
def export_preview_rejected_rows_csv(
    job_id: uuid.UUID,
    payload: FilePreviewRequest,
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    job = _get_company_job(db, ctx.company.id, job_id)
    if not job.stored_file_path or not Path(job.stored_file_path).exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Staged file is no longer available.")

    try:
        resolved_type = normalize_dataset_type(payload.dataset_type or job.dataset_type, payload.target_entity)
        assert_dataset_supported(resolved_type)
    except UnsupportedDatasetTypeError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    file_type = job.data_source.source_type if job.data_source else "csv"
    sheet_name = payload.sheet_name or job.sheet_name
    raw_rows = load_rows_from_file(Path(job.stored_file_path), file_type, sheet_name=sheet_name)
    effective_default_ccy = (
        payload.default_currency
        if payload.transform_options is not None
        else (payload.default_currency or ctx.company.base_currency)
    )
    _, _, all_issues, _ = validate_dataset_rows(
        db=db,
        company=ctx.company,
        data_source_id=job.data_source_id,
        raw_rows=raw_rows,
        column_mapping=payload.column_mapping,
        dataset_type=resolved_type,
        default_currency=effective_default_ccy,
        transform_options=payload.transform_options,
    )
    csv_bytes = export_rejected_rows_csv(all_issues)
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="preview_issues_{job.id}.csv"'},
    )


@router.post("/imports/{job_id}/confirm", response_model=ImportConfirmResponse)
def confirm_file_import(
    job_id: uuid.UUID,
    payload: ImportConfirmRequest,
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    if not payload.confirm:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit user confirmation (confirm=true) is required before importing records.",
        )

    job = _get_company_job(db, ctx.company.id, job_id)
    if job.status in ("completed", "completed_with_errors"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This import job has already been confirmed and executed.",
        )
    if not job.stored_file_path or not Path(job.stored_file_path).exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Staged file is no longer available.")

    try:
        resolved_type = normalize_dataset_type(payload.dataset_type or job.dataset_type, payload.target_entity or job.target_entity)
        assert_dataset_supported(resolved_type)
    except UnsupportedDatasetTypeError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    ds = _get_company_source(db, ctx.company.id, job.data_source_id)
    sheet_name = payload.sheet_name or job.sheet_name
    mapping = payload.column_mapping or job.column_mapping or {}
    transform_opts = payload.transform_options

    raw_rows = load_rows_from_file(Path(job.stored_file_path), ds.source_type, sheet_name=sheet_name)

    effective_default_ccy = (
        payload.default_currency
        if transform_opts is not None
        else (payload.default_currency or ctx.company.base_currency)
    )

    # Enforce explicit acknowledgment when flexible transform_options are used and warnings/differences exist
    if transform_opts is not None and not payload.acknowledge_warnings:
        _, _, _, pre_recon = validate_dataset_rows(
            db=db,
            company=ctx.company,
            data_source_id=ds.id,
            raw_rows=raw_rows,
            column_mapping=mapping,
            dataset_type=resolved_type,
            default_currency=effective_default_ccy,
            transform_options=transform_opts,
        )
        if pre_recon.requires_explicit_acknowledgment:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Explicit acknowledgment (acknowledge_warnings=true) is required because warnings, "
                    "rejected rows, duplicates, or rounding differences exist: "
                    + " ".join(pre_recon.acknowledgment_reasons)
                ),
            )

    try:
        from app.services.data_management import company_import_guard

        with company_import_guard(ctx.company.id):
            updated_job, all_issues, reconciliation = execute_flexible_import(
                db=db,
                company=ctx.company,
                data_source=ds,
                import_job=job,
                raw_rows=raw_rows,
                column_mapping=mapping,
                dataset_type=resolved_type,
                default_currency=effective_default_ccy,
                transform_options=transform_opts,
            )
    except UnsupportedDatasetTypeError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Import failed and was rolled back cleanly: {exc}",
        )

    return ImportConfirmResponse(
        import_job_id=updated_job.id,
        data_source_id=ds.id,
        dataset_type=resolved_type,
        status=updated_job.status,
        total_rows=updated_job.total_rows,
        rows_imported=updated_job.rows_imported,
        warning_rows=reconciliation.warning_rows,
        rows_rejected=updated_job.rows_rejected,
        duplicate_rows=updated_job.duplicate_rows,
        error_count=updated_job.error_count,
        errors=all_issues[:250],
        reconciliation=reconciliation,
        completed_at=updated_job.completed_at,
    )


# --- External Read-Only SQL Connectors (PostgreSQL & MySQL) ---
@router.post("/data-sources/sql/test", response_model=SqlTestResponse)
def test_sql_source(
    payload: SqlConnectionConfig,
    ctx: TenantContext = Depends(require_write_role),
):
    return test_sql_connection(payload)


@router.post("/data-sources/sql", response_model=DataSourceResponse, status_code=status.HTTP_201_CREATED)
def create_sql_data_source(
    payload: SqlConnectionConfig,
    skip_connection_check: bool = Query(default=False, include_in_schema=False),
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    if not skip_connection_check:
        test_result = test_sql_connection(payload)
        if not test_result.ok:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Connection validation failed before saving: {test_result.message}",
            )

    secret_config = {
        "host": payload.host,
        "port": payload.port,
        "database": payload.database,
        "username": payload.username,
        "password": payload.password,
        "ssl_mode": payload.ssl_mode,
    }
    encrypted = encrypt_json_payload(secret_config)

    ds = DataSource(
        company_id=ctx.company.id,
        name=payload.name.strip(),
        source_type=payload.source_type,
        status="configured",
        encrypted_config=encrypted,
    )
    db.add(ds)
    db.commit()
    db.refresh(ds)
    return _serialize_data_source(ds)


@router.get("/data-sources/{source_id}/sql/schemas", response_model=SqlSchemaDiscoveryResponse)
def discover_sql_source_schemas(
    source_id: uuid.UUID,
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    ds = _get_company_source(db, ctx.company.id, source_id)
    if ds.source_type not in ("postgresql", "mysql"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Data source is not a SQL connector.")
    try:
        tables = discover_sql_tables(ds)
    except (SqlSecurityError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Schema discovery failed: {exc}")

    return SqlSchemaDiscoveryResponse(data_source_id=ds.id, source_type=ds.source_type, tables=tables)


@router.post("/data-sources/{source_id}/sql/preview", response_model=SqlTablePreviewResponse)
def preview_sql_source_table(
    source_id: uuid.UUID,
    payload: SqlTablePreviewRequest,
    target_entity: str = Query(default="transactions"),
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    ds = _get_company_source(db, ctx.company.id, source_id)
    if ds.source_type not in ("postgresql", "mysql"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Data source is not a SQL connector.")
    try:
        return preview_sql_table(
            ds,
            schema_name=payload.schema_name,
            table_name=payload.table_name,
            limit=payload.limit,
            target_entity=target_entity,
        )
    except SqlSecurityError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Table preview failed: {exc}")


@router.put("/data-sources/{source_id}/sql/mapping", response_model=DataSourceResponse)
def save_sql_mapping(
    source_id: uuid.UUID,
    payload: SqlMappingSaveRequest,
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    ds = _get_company_source(db, ctx.company.id, source_id)
    if ds.source_type not in ("postgresql", "mysql"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Data source is not a SQL connector.")

    try:
        validate_safe_identifier(payload.schema_name, "schema_name")
        validate_safe_identifier(payload.table_name, "table_name")
        for col in payload.column_mapping.values():
            if col:
                validate_safe_identifier(col, "column_name")
        if payload.sync_cursor_column:
            validate_safe_identifier(payload.sync_cursor_column, "sync_cursor_column")
    except SqlSecurityError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    ds.table_mapping = {
        "schema_name": payload.schema_name,
        "table_name": payload.table_name,
        "target_entity": payload.target_entity,
        "column_mapping": payload.column_mapping,
        "default_currency": (payload.default_currency or ctx.company.base_currency).upper(),
    }
    if ds.sync_cursor_column != payload.sync_cursor_column:
        ds.sync_cursor_column = payload.sync_cursor_column
        ds.last_cursor_value = None
    ds.status = "active"
    db.commit()
    db.refresh(ds)
    return _serialize_data_source(ds)


@router.post("/data-sources/{source_id}/sql/sync-preview", response_model=SqlSyncPreviewResponse)
def preview_sql_sync(
    source_id: uuid.UUID,
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    ds = _get_company_source(db, ctx.company.id, source_id)
    try:
        result = preview_sql_sync_validation(db, ctx.company, ds)
        return SqlSyncPreviewResponse(**result)
    except SqlSecurityError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"SQL sync preview failed: {exc}")


@router.post("/data-sources/{source_id}/sql/sync", response_model=ImportConfirmResponse)
def trigger_sql_sync(
    source_id: uuid.UUID,
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    ds = _get_company_source(db, ctx.company.id, source_id)
    if ds.source_type not in ("postgresql", "mysql"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Data source is not a SQL connector.")
    try:
        job, errors = sync_sql_data_source(db, ctx.company, ds, user_id=ctx.user.id)
    except SqlSecurityError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"SQL sync failed: {exc}")

    return ImportConfirmResponse(
        import_job_id=job.id,
        data_source_id=ds.id,
        dataset_type=job.dataset_type or normalize_dataset_type(None, job.target_entity),
        status=job.status,
        total_rows=job.total_rows,
        rows_imported=job.rows_imported,
        rows_rejected=job.rows_rejected,
        duplicate_rows=job.duplicate_rows,
        error_count=job.error_count,
        errors=errors[:200],
        completed_at=job.completed_at,
    )
