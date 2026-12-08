from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import TenantContext, get_tenant_context, require_admin_role
from app.core.database import get_db
from app.models import DataManagementAuditLog
from app.schemas.data_management import (
    BackupSummaryItem,
    ClearFinancialDataRequest,
    DataManagementAuditItem,
    DataManagementOperationResponse,
    DataManagementSummaryResponse,
    FullWorkspaceResetRequest,
    ResetDemoDataRequest,
)
from app.services.data_management import (
    ActiveImportJobError,
    AuthenticationRequiredError,
    clear_financial_data,
    create_company_local_backup,
    full_workspace_reset,
    get_data_management_summary,
    list_company_backups,
    reset_demo_data,
)

router = APIRouter(prefix="/data-management", tags=["Data Management"])


@router.get("/summary", response_model=DataManagementSummaryResponse)
def data_management_summary(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    return get_data_management_summary(db, ctx.company)


@router.get("/backups", response_model=list[BackupSummaryItem])
def get_company_backups(
    ctx: TenantContext = Depends(get_tenant_context),
):
    return list_company_backups(ctx.company)


@router.post("/backup", response_model=BackupSummaryItem, status_code=status.HTTP_201_CREATED)
def trigger_manual_backup(
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    backup = create_company_local_backup(db, ctx.company, "manual_backup")
    audit = DataManagementAuditLog(
        company_id=ctx.company.id,
        company_name_snapshot=ctx.company.name,
        user_id=ctx.user.id,
        user_email_snapshot=ctx.user.email,
        operation="backup_created",
        status="completed",
        backup_path=backup.path,
        details={"filename": backup.filename, "size_bytes": backup.size_bytes},
    )
    db.add(audit)
    db.commit()
    return backup


@router.get("/audit-logs", response_model=list[DataManagementAuditItem])
def get_audit_logs(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    return get_data_management_summary(db, ctx.company).audit_logs


@router.post("/clear-financial-data", response_model=DataManagementOperationResponse)
def api_clear_financial_data(
    payload: ClearFinancialDataRequest,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    try:
        return clear_financial_data(
            db=db,
            company=ctx.company,
            user=ctx.user,
            confirm=payload.confirm,
            confirmation_text=payload.confirmation_text,
        )
    except ActiveImportJobError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"message": str(exc), "reasons": exc.reasons},
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("/reset-demo-data", response_model=DataManagementOperationResponse)
def api_reset_demo_data(
    payload: ResetDemoDataRequest,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    try:
        return reset_demo_data(
            db=db,
            company=ctx.company,
            user=ctx.user,
            confirm=payload.confirm,
            confirmation_text=payload.confirmation_text,
        )
    except ActiveImportJobError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"message": str(exc), "reasons": exc.reasons},
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("/full-workspace-reset", response_model=DataManagementOperationResponse)
def api_full_workspace_reset(
    payload: FullWorkspaceResetRequest,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    try:
        return full_workspace_reset(
            db=db,
            company=ctx.company,
            user=ctx.user,
            password=payload.password,
            confirm=payload.confirm,
            confirmation_text=payload.confirmation_text,
        )
    except AuthenticationRequiredError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc))
    except ActiveImportJobError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"message": str(exc), "reasons": exc.reasons},
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
