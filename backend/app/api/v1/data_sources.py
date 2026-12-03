from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.api.deps import TenantContext, get_tenant_context, require_write_role
from app.core.database import get_db
from app.core.security import decrypt_json_payload, encrypt_json_payload, redact_connection_config
from app.models import DataSource, ImportErrorRecord, ImportJob
from app.schemas.ingestion import (
    DataSourceResponse,
    FilePreviewRequest,
    FilePreviewResponse,
    FileSheetInspectRequest,
    FileUploadResponse,
    ImportConfirmRequest,
    ImportConfirmResponse,
    ImportErrorItem,
    ImportJobResponse,
    SqlConnectionConfig,
    SqlMappingSaveRequest,
    SqlSchemaDiscoveryResponse,
    SqlSyncPreviewResponse,
    SqlTablePreviewRequest,
    SqlTablePreviewResponse,
    SqlTestResponse,
)
from app.services.importer import (
    backfill_cash_entries_for_transactions,
    execute_transactional_import,
    get_target_fields,
    inspect_uploaded_file,
    load_rows_from_file,
    save_uploaded_file,
    suggest_column_mapping,
    validate_and_normalize_rows,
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
            error_code=e.error_code,
            error_message=e.error_message,
            raw_row_data=e.raw_row_data,
        )
        for e in errs
    ]


# --- Excel / CSV Import Workflow ---
@router.post("/imports/upload", response_model=FileUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_file_for_import(
    file: UploadFile = File(...),
    source_name: str | None = Form(default=None),
    data_source_id: uuid.UUID | None = Form(default=None),
    target_entity: str = Form(default="transactions"),
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    if target_entity not in ("transactions", "cash_flow_entries"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid target_entity.")

    content = await file.read()
    filename = file.filename or "upload.csv"
    try:
        stored_path, file_type = save_uploaded_file(ctx.company.id, filename, content)
        sheets, selected_sheet, columns, sample_rows, total_rows = inspect_uploaded_file(stored_path, file_type)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unable to parse uploaded file: {exc}")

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

    suggested = suggest_column_mapping(columns, target_entity=target_entity)

    job = ImportJob(
        company_id=ctx.company.id,
        data_source_id=ds.id,
        job_type="file_upload",
        target_entity=target_entity,
        status="uploaded",
        original_filename=filename,
        stored_file_path=str(stored_path),
        sheet_name=selected_sheet,
        column_mapping=suggested,
        total_rows=total_rows,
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
        sheets=sheets,
        selected_sheet=selected_sheet,
        columns=columns,
        sample_rows=sample_rows,
        total_rows_detected=total_rows,
        suggested_mapping=suggested,
        target_fields=get_target_fields(target_entity),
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
        sheets, selected_sheet, columns, sample_rows, total_rows = inspect_uploaded_file(
            Path(job.stored_file_path), file_type, sheet_name=payload.sheet_name
        )
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Sheet inspection failed: {exc}")

    suggested = suggest_column_mapping(columns, target_entity=payload.target_entity)
    job.sheet_name = selected_sheet
    job.target_entity = payload.target_entity
    job.total_rows = total_rows
    db.commit()

    return FileUploadResponse(
        import_job_id=job.id,
        data_source_id=job.data_source_id,
        original_filename=job.original_filename or "file",
        file_type="excel" if file_type == "excel" else "csv",
        sheets=sheets,
        selected_sheet=selected_sheet,
        columns=columns,
        sample_rows=sample_rows,
        total_rows_detected=total_rows,
        suggested_mapping=suggested,
        target_fields=get_target_fields(payload.target_entity),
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

    file_type = job.data_source.source_type if job.data_source else "csv"
    sheet_name = payload.sheet_name or job.sheet_name

    try:
        raw_rows = load_rows_from_file(Path(job.stored_file_path), file_type, sheet_name=sheet_name)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unable to read rows from file: {exc}")

    preview_results, valid_records, errors = validate_and_normalize_rows(
        db=db,
        company=ctx.company,
        data_source_id=job.data_source_id,
        raw_rows=raw_rows,
        column_mapping=payload.column_mapping,
        target_entity=payload.target_entity,
        default_currency=payload.default_currency or ctx.company.base_currency,
    )

    job.sheet_name = sheet_name
    job.target_entity = payload.target_entity
    job.column_mapping = payload.column_mapping
    job.status = "previewed"
    job.total_rows = len(raw_rows)
    db.commit()

    valid_count = len(valid_records)
    invalid_count = sum(1 for r in preview_results if r.status == "invalid")
    duplicate_count = sum(1 for r in preview_results if r.status == "duplicate")

    return FilePreviewResponse(
        import_job_id=job.id,
        target_entity=payload.target_entity,
        total_rows=len(raw_rows),
        valid_rows=valid_count,
        invalid_rows=invalid_count,
        duplicate_rows=duplicate_count,
        preview_rows=preview_results[:50],
        errors=errors[:200],
        can_confirm=valid_count > 0,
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

    ds = _get_company_source(db, ctx.company.id, job.data_source_id)
    sheet_name = payload.sheet_name or job.sheet_name
    mapping = payload.column_mapping or job.column_mapping or {}
    target_entity = payload.target_entity or job.target_entity

    raw_rows = load_rows_from_file(Path(job.stored_file_path), ds.source_type, sheet_name=sheet_name)

    try:
        updated_job, errors = execute_transactional_import(
            db=db,
            company=ctx.company,
            data_source=ds,
            import_job=job,
            raw_rows=raw_rows,
            column_mapping=mapping,
            target_entity=target_entity,
            default_currency=payload.default_currency or ctx.company.base_currency,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Import failed and was rolled back cleanly: {exc}",
        )

    return ImportConfirmResponse(
        import_job_id=updated_job.id,
        data_source_id=ds.id,
        status=updated_job.status,
        total_rows=updated_job.total_rows,
        rows_imported=updated_job.rows_imported,
        rows_rejected=updated_job.rows_rejected,
        duplicate_rows=updated_job.duplicate_rows,
        error_count=updated_job.error_count,
        errors=errors[:200],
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
    # Validate connection before saving (unless explicitly bypassed in isolated unit test)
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
        status=job.status,
        total_rows=job.total_rows,
        rows_imported=job.rows_imported,
        rows_rejected=job.rows_rejected,
        duplicate_rows=job.duplicate_rows,
        error_count=job.error_count,
        errors=errors[:200],
        completed_at=job.completed_at,
    )
