from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal
import json
import logging
from pathlib import Path
import threading
from typing import Any
import uuid

from sqlalchemy import and_, delete, func, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import decrypt_json_payload, redact_connection_config, verify_password
from app.models import (
    Account,
    Budget,
    BudgetLine,
    CashFlowEntry,
    Category,
    Company,
    CompanyMembership,
    Customer,
    DataManagementAuditLog,
    DataSource,
    Department,
    ImportErrorRecord,
    ImportJob,
    ImportMappingProfile,
    Transaction,
    User,
    Vendor,
)
from app.schemas.data_management import (
    BackupSummaryItem,
    DataManagementAuditItem,
    DataManagementOperationResponse,
    DataManagementSummaryResponse,
)
from app.services.demo_seed import _populate_demo_company

logger = logging.getLogger("smartledger.data_management")

# Thread-safe in-process registry of companies currently running an import or sync
_ACTIVE_IMPORTS_LOCK = threading.Lock()
_ACTIVE_IMPORTS: dict[uuid.UUID, int] = {}


class ActiveImportJobError(RuntimeError):
    """Raised when destructive data management is attempted while imports/syncs are active."""

    def __init__(self, message: str, reasons: list[str] | None = None):
        super().__init__(message)
        self.reasons = reasons or []


class AuthenticationRequiredError(PermissionError):
    """Raised when password re-authentication fails for Full Workspace Reset."""


@contextmanager
def company_import_guard(company_id: uuid.UUID):
    """Marks a company as having an active in-flight import/sync operation."""
    with _ACTIVE_IMPORTS_LOCK:
        _ACTIVE_IMPORTS[company_id] = _ACTIVE_IMPORTS.get(company_id, 0) + 1
    try:
        yield
    finally:
        with _ACTIVE_IMPORTS_LOCK:
            remaining = _ACTIVE_IMPORTS.get(company_id, 1) - 1
            if remaining <= 0:
                _ACTIVE_IMPORTS.pop(company_id, None)
            else:
                _ACTIVE_IMPORTS[company_id] = remaining


def get_running_jobs_for_company(db: Session, company_id: uuid.UUID) -> list[str]:
    """Detect both in-process active imports and DB-level syncing/in-progress jobs."""
    reasons: list[str] = []
    with _ACTIVE_IMPORTS_LOCK:
        in_flight = _ACTIVE_IMPORTS.get(company_id, 0)
    if in_flight > 0:
        reasons.append(f"{in_flight} in-flight import execution(s) currently running.")

    syncing_sources = list(
        db.scalars(
            select(DataSource).where(
                and_(DataSource.company_id == company_id, DataSource.status == "syncing")
            )
        ).all()
    )
    for ds in syncing_sources:
        reasons.append(f"Data source '{ds.name}' is currently syncing.")

    running_jobs = list(
        db.scalars(
            select(ImportJob).where(
                and_(
                    ImportJob.company_id == company_id,
                    ImportJob.started_at.is_not(None),
                    ImportJob.completed_at.is_(None),
                    ImportJob.status.notin_(("completed", "completed_with_errors", "failed", "rolled_back")),
                )
            )
        ).all()
    )
    for job in running_jobs:
        reasons.append(f"Import job {job.id} ({job.original_filename or job.job_type}) is currently running.")

    return reasons


def _assert_no_running_jobs(db: Session, company_id: uuid.UUID) -> None:
    reasons = get_running_jobs_for_company(db, company_id)
    if reasons:
        raise ActiveImportJobError(
            "Cannot execute destructive data management while import or synchronization jobs are running.",
            reasons=reasons,
        )


def _json_safe(value: Any) -> Any:
    if isinstance(value, (uuid.UUID, Decimal)):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def _serialize_model_row(row: Any, exclude: set[str] | None = None) -> dict[str, Any]:
    excl = exclude or set()
    data: dict[str, Any] = {}
    for col in row.__table__.columns:
        if col.name in excl:
            continue
        data[col.name] = _json_safe(getattr(row, col.name))
    return data


def create_company_local_backup(
    db: Session,
    company: Company,
    operation: str,
) -> BackupSummaryItem:
    """
    Create a local, redacted JSON backup snapshot of all data belonging strictly
    to `company` before any destructive operation. Secrets/passwords are redacted.
    """
    settings = get_settings()
    backup_dir = settings.backup_path
    now = datetime.now(timezone.utc)
    ts = now.strftime("%Y%m%dT%H%M%SZ")
    safe_slug = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in company.slug)[:60]
    filename = f"{safe_slug}_{operation}_{ts}_{uuid.uuid4().hex[:6]}.json"
    out_path = backup_dir / filename

    data_sources_serialized: list[dict[str, Any]] = []
    for ds in db.scalars(select(DataSource).where(DataSource.company_id == company.id)).all():
        item = _serialize_model_row(ds, exclude={"encrypted_config"})
        if ds.encrypted_config:
            try:
                item["redacted_config"] = redact_connection_config(decrypt_json_payload(ds.encrypted_config))
            except Exception:
                item["redacted_config"] = {"redacted": True}
        data_sources_serialized.append(item)

    payload = {
        "backup_version": 1,
        "created_at_utc": now.isoformat(),
        "operation": operation,
        "company": _serialize_model_row(company),
        "departments": [_serialize_model_row(r) for r in db.scalars(select(Department).where(Department.company_id == company.id)).all()],
        "categories": [_serialize_model_row(r) for r in db.scalars(select(Category).where(Category.company_id == company.id)).all()],
        "accounts": [_serialize_model_row(r) for r in db.scalars(select(Account).where(Account.company_id == company.id)).all()],
        "customers": [_serialize_model_row(r) for r in db.scalars(select(Customer).where(Customer.company_id == company.id)).all()],
        "vendors": [_serialize_model_row(r) for r in db.scalars(select(Vendor).where(Vendor.company_id == company.id)).all()],
        "data_sources": data_sources_serialized,
        "import_mapping_profiles": [_serialize_model_row(r) for r in db.scalars(select(ImportMappingProfile).where(ImportMappingProfile.company_id == company.id)).all()],
        "budgets": [_serialize_model_row(r) for r in db.scalars(select(Budget).where(Budget.company_id == company.id)).all()],
        "budget_lines": [_serialize_model_row(r) for r in db.scalars(select(BudgetLine).where(BudgetLine.company_id == company.id)).all()],
        "transactions": [_serialize_model_row(r) for r in db.scalars(select(Transaction).where(Transaction.company_id == company.id)).all()],
        "cash_flow_entries": [_serialize_model_row(r) for r in db.scalars(select(CashFlowEntry).where(CashFlowEntry.company_id == company.id)).all()],
        "import_jobs": [_serialize_model_row(r) for r in db.scalars(select(ImportJob).where(ImportJob.company_id == company.id)).all()],
        "import_errors": [_serialize_model_row(r) for r in db.scalars(select(ImportErrorRecord).where(ImportErrorRecord.company_id == company.id)).all()],
    }

    encoded = json.dumps(payload, indent=2, default=str).encode("utf-8")
    out_path.write_bytes(encoded)
    logger.info("Created local backup for company=%s op=%s path=%s size=%d", company.id, operation, out_path, len(encoded))

    return BackupSummaryItem(
        filename=filename,
        path=str(out_path),
        size_bytes=len(encoded),
        created_at=now,
        operation=operation,
    )


def list_company_backups(company: Company, limit: int = 20) -> list[BackupSummaryItem]:
    settings = get_settings()
    backup_dir = settings.backup_path
    safe_slug = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in company.slug)[:60]
    prefix = f"{safe_slug}_"
    items: list[BackupSummaryItem] = []
    if not backup_dir.exists():
        return items
    for p in sorted(backup_dir.glob(f"{prefix}*.json"), key=lambda x: x.stat().st_mtime, reverse=True)[:limit]:
        stat = p.stat()
        op: str | None = None
        rest = p.name[len(prefix):]
        for candidate in ("clear_financial_data", "reset_demo_data", "full_workspace_reset", "manual_backup"):
            if rest.startswith(candidate):
                op = candidate
                break
        items.append(
            BackupSummaryItem(
                filename=p.name,
                path=str(p),
                size_bytes=stat.st_size,
                created_at=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc),
                operation=op,
            )
        )
    return items


def _collect_counts(db: Session, company_id: uuid.UUID) -> tuple[dict[str, int], dict[str, int]]:
    def cnt(model) -> int:
        return int(db.scalar(select(func.count()).select_from(model).where(model.company_id == company_id)) or 0)

    financial = {
        "transactions": cnt(Transaction),
        "cash_flow_entries": cnt(CashFlowEntry),
        "budgets": cnt(Budget),
        "budget_lines": cnt(BudgetLine),
    }
    configuration = {
        "accounts": cnt(Account),
        "departments": cnt(Department),
        "categories": cnt(Category),
        "customers": cnt(Customer),
        "vendors": cnt(Vendor),
        "data_sources": cnt(DataSource),
        "import_mapping_profiles": cnt(ImportMappingProfile),
        "import_jobs": cnt(ImportJob),
        "import_errors": cnt(ImportErrorRecord),
    }
    return financial, configuration


def _list_audit_logs(db: Session, company_id: uuid.UUID, limit: int = 30) -> list[DataManagementAuditItem]:
    rows = db.scalars(
        select(DataManagementAuditLog)
        .where(DataManagementAuditLog.company_id == company_id)
        .order_by(DataManagementAuditLog.created_at.desc())
        .limit(limit)
    ).all()
    return [
        DataManagementAuditItem(
            id=r.id,
            company_id=r.company_id,
            company_name_snapshot=r.company_name_snapshot,
            user_email_snapshot=r.user_email_snapshot,
            operation=r.operation,
            status=r.status,
            backup_path=r.backup_path,
            deleted_counts=r.deleted_counts,
            preserved_counts=r.preserved_counts,
            details=r.details,
            created_at=r.created_at,
        )
        for r in rows
    ]


def get_data_management_summary(db: Session, company: Company) -> DataManagementSummaryResponse:
    financial, configuration = _collect_counts(db, company.id)
    reasons = get_running_jobs_for_company(db, company.id)
    return DataManagementSummaryResponse(
        company_id=company.id,
        company_name=company.name,
        is_demo=company.is_demo,
        active_jobs_running=len(reasons),
        active_job_reasons=reasons,
        financial_counts=financial,
        configuration_counts=configuration,
        clear_financial_confirmation_phrase=f"CLEAR {company.name}",
        reset_demo_confirmation_phrase="RESET DEMO DATA",
        full_reset_confirmation_phrase=f"RESET {company.name}",
        recent_backups=list_company_backups(company),
        audit_logs=_list_audit_logs(db, company.id),
    )


def clear_financial_data(
    db: Session,
    company: Company,
    user: User,
    confirm: bool,
    confirmation_text: str,
) -> DataManagementOperationResponse:
    """
    Operation A: Atomically clear financial ledger records for `company` ONLY.
    Preserves users, company configuration, accounts/dimensions, data source configurations,
    saved mapping profiles, import job/error audit logs, and data management audit logs.
    """
    expected_phrase = f"CLEAR {company.name}"
    if not confirm or confirmation_text.strip() != expected_phrase:
        raise ValueError(f"Explicit confirmation required. Enter exact phrase: '{expected_phrase}'.")

    _assert_no_running_jobs(db, company.id)

    backup = create_company_local_backup(db, company, "clear_financial_data")

    with db.begin_nested():
        del_cf = db.execute(delete(CashFlowEntry).where(CashFlowEntry.company_id == company.id)).rowcount or 0
        del_tx = db.execute(delete(Transaction).where(Transaction.company_id == company.id)).rowcount or 0
        del_bl = db.execute(delete(BudgetLine).where(BudgetLine.company_id == company.id)).rowcount or 0
        del_b = db.execute(delete(Budget).where(Budget.company_id == company.id)).rowcount or 0

        # Reset account opening balances so Cash Balance returns cleanly to 0.00 while preserving COA definitions
        reset_accts = (
            db.execute(
                update(Account)
                .where(Account.company_id == company.id)
                .values(opening_balance=Decimal("0.00"))
            ).rowcount
            or 0
        )

        # Reset data source sync counters/cursors while preserving DataSource configurations & credentials
        db.execute(
            update(DataSource)
            .where(DataSource.company_id == company.id)
            .values(
                total_rows_imported=0,
                total_rows_rejected=0,
                last_cursor_value=None,
                last_synced_at=None,
                last_error_message=None,
                status="configured",
            )
        )

        _, preserved_counts = _collect_counts(db, company.id)
        deleted_counts = {
            "cash_flow_entries": int(del_cf),
            "transactions": int(del_tx),
            "budget_lines": int(del_bl),
            "budgets": int(del_b),
            "accounts_opening_balance_reset": int(reset_accts),
        }

        audit = DataManagementAuditLog(
            company_id=company.id,
            company_name_snapshot=company.name,
            user_id=user.id,
            user_email_snapshot=user.email,
            operation="clear_financial_data",
            status="completed",
            backup_path=backup.path,
            deleted_counts=deleted_counts,
            preserved_counts=preserved_counts,
            details={"preserved_entities": ["users", "company_profile", "accounts", "departments", "categories", "customers", "vendors", "data_sources", "import_mapping_profiles", "import_jobs", "import_errors", "audit_logs"]},
        )
        db.add(audit)
        db.flush()

    db.commit()
    return DataManagementOperationResponse(
        operation="clear_financial_data",
        status="completed",
        company_id=company.id,
        company_name=company.name,
        backup_filename=backup.filename,
        backup_path=backup.path,
        backup_size_bytes=backup.size_bytes,
        deleted_counts=deleted_counts,
        preserved_counts=preserved_counts,
        audit_log_id=audit.id,
        message=(
            f"Cleared financial data for '{company.name}' "
            f"({del_tx} transactions, {del_cf} cash entries, {del_b} budgets, {del_bl} budget lines). "
            f"Configuration, data sources, mapping profiles, and audit logs were preserved. Backup: {backup.filename}."
        ),
    )


def reset_demo_data(
    db: Session,
    company: Company,
    user: User,
    confirm: bool,
    confirmation_text: str,
) -> DataManagementOperationResponse:
    """
    Operation B: Remove current demo dataset and restore a clean, deterministic demo dataset.
    Strictly restricted to companies where `is_demo == True`. Never affects real company data.
    """
    if not company.is_demo:
        raise ValueError("Reset Demo Data can ONLY be executed on a Demo workspace (is_demo=True). Real company workspaces are protected.")

    expected_phrase = "RESET DEMO DATA"
    if not confirm or confirmation_text.strip() != expected_phrase:
        raise ValueError(f"Explicit confirmation required. Enter exact phrase: '{expected_phrase}'.")

    _assert_no_running_jobs(db, company.id)

    backup = create_company_local_backup(db, company, "reset_demo_data")

    with db.begin_nested():
        del_cf = db.execute(delete(CashFlowEntry).where(CashFlowEntry.company_id == company.id)).rowcount or 0
        del_tx = db.execute(delete(Transaction).where(Transaction.company_id == company.id)).rowcount or 0
        del_bl = db.execute(delete(BudgetLine).where(BudgetLine.company_id == company.id)).rowcount or 0
        del_b = db.execute(delete(Budget).where(Budget.company_id == company.id)).rowcount or 0
        del_ie = db.execute(delete(ImportErrorRecord).where(ImportErrorRecord.company_id == company.id)).rowcount or 0
        del_ij = db.execute(delete(ImportJob).where(ImportJob.company_id == company.id)).rowcount or 0
        del_ds = db.execute(delete(DataSource).where(DataSource.company_id == company.id)).rowcount or 0
        del_cust = db.execute(delete(Customer).where(Customer.company_id == company.id)).rowcount or 0
        del_vend = db.execute(delete(Vendor).where(Vendor.company_id == company.id)).rowcount or 0
        del_cat = db.execute(delete(Category).where(Category.company_id == company.id)).rowcount or 0
        del_dept = db.execute(delete(Department).where(Department.company_id == company.id)).rowcount or 0
        del_acct = db.execute(delete(Account).where(Account.company_id == company.id)).rowcount or 0

        # Restore deterministic demo dataset cleanly for this demo company
        _populate_demo_company(db, company, user)
        db.flush()

        restored_fin, restored_cfg = _collect_counts(db, company.id)
        restored_counts = {**restored_fin, **restored_cfg}
        deleted_counts = {
            "cash_flow_entries": int(del_cf),
            "transactions": int(del_tx),
            "budget_lines": int(del_bl),
            "budgets": int(del_b),
            "import_errors": int(del_ie),
            "import_jobs": int(del_ij),
            "data_sources": int(del_ds),
            "customers": int(del_cust),
            "vendors": int(del_vend),
            "categories": int(del_cat),
            "departments": int(del_dept),
            "accounts": int(del_acct),
        }

        audit = DataManagementAuditLog(
            company_id=company.id,
            company_name_snapshot=company.name,
            user_id=user.id,
            user_email_snapshot=user.email,
            operation="reset_demo_data",
            status="completed",
            backup_path=backup.path,
            deleted_counts=deleted_counts,
            preserved_counts={"import_mapping_profiles": restored_cfg.get("import_mapping_profiles", 0)},
            details={"restored_counts": restored_counts},
        )
        db.add(audit)
        db.flush()

    db.commit()
    return DataManagementOperationResponse(
        operation="reset_demo_data",
        status="completed",
        company_id=company.id,
        company_name=company.name,
        backup_filename=backup.filename,
        backup_path=backup.path,
        backup_size_bytes=backup.size_bytes,
        deleted_counts=deleted_counts,
        preserved_counts={"import_mapping_profiles": restored_cfg.get("import_mapping_profiles", 0)},
        restored_counts=restored_counts,
        audit_log_id=audit.id,
        message=(
            f"Demo dataset for '{company.name}' has been cleanly restored "
            f"({restored_fin['transactions']} transactions, {restored_fin['cash_flow_entries']} cash entries, "
            f"{restored_fin['budgets']} budgets). Backup: {backup.filename}."
        ),
    )


def full_workspace_reset(
    db: Session,
    company: Company,
    user: User,
    password: str,
    confirm: bool,
    confirmation_text: str,
) -> DataManagementOperationResponse:
    """
    Operation C: Full reset of the currently selected company workspace.
    Requires password re-authentication + stronger confirmation phrase (`RESET <Company Name>`).
    Creates a local backup before execution. Never affects other companies or tenants.
    Preserves User, Company profile, CompanyMembership, and DataManagementAuditLog.
    """
    if not verify_password(password, user.password_hash):
        raise AuthenticationRequiredError("Password re-authentication failed. Full Workspace Reset aborted.")

    expected_phrase = f"RESET {company.name}"
    if not confirm or confirmation_text.strip() != expected_phrase:
        raise ValueError(f"Strong confirmation required. Enter exact phrase: '{expected_phrase}'.")

    _assert_no_running_jobs(db, company.id)

    backup = create_company_local_backup(db, company, "full_workspace_reset")

    with db.begin_nested():
        del_cf = db.execute(delete(CashFlowEntry).where(CashFlowEntry.company_id == company.id)).rowcount or 0
        del_tx = db.execute(delete(Transaction).where(Transaction.company_id == company.id)).rowcount or 0
        del_bl = db.execute(delete(BudgetLine).where(BudgetLine.company_id == company.id)).rowcount or 0
        del_b = db.execute(delete(Budget).where(Budget.company_id == company.id)).rowcount or 0
        del_ie = db.execute(delete(ImportErrorRecord).where(ImportErrorRecord.company_id == company.id)).rowcount or 0
        del_ij = db.execute(delete(ImportJob).where(ImportJob.company_id == company.id)).rowcount or 0
        del_ds = db.execute(delete(DataSource).where(DataSource.company_id == company.id)).rowcount or 0
        del_mp = db.execute(delete(ImportMappingProfile).where(ImportMappingProfile.company_id == company.id)).rowcount or 0
        del_cust = db.execute(delete(Customer).where(Customer.company_id == company.id)).rowcount or 0
        del_vend = db.execute(delete(Vendor).where(Vendor.company_id == company.id)).rowcount or 0
        del_cat = db.execute(delete(Category).where(Category.company_id == company.id)).rowcount or 0
        del_dept = db.execute(delete(Department).where(Department.company_id == company.id)).rowcount or 0
        del_acct = db.execute(delete(Account).where(Account.company_id == company.id)).rowcount or 0

        # Re-seed single minimal baseline cash account so workspace is immediately usable
        db.add(
            Account(
                company_id=company.id,
                code="1010",
                name=f"Primary Cash Account ({company.base_currency})",
                account_type="asset",
                sub_type="cash",
                currency=company.base_currency,
                opening_balance=Decimal("0.00"),
            )
        )
        db.flush()

        deleted_counts = {
            "cash_flow_entries": int(del_cf),
            "transactions": int(del_tx),
            "budget_lines": int(del_bl),
            "budgets": int(del_b),
            "import_errors": int(del_ie),
            "import_jobs": int(del_ij),
            "data_sources": int(del_ds),
            "import_mapping_profiles": int(del_mp),
            "customers": int(del_cust),
            "vendors": int(del_vend),
            "categories": int(del_cat),
            "departments": int(del_dept),
            "accounts": int(del_acct),
        }
        preserved_counts = {
            "memberships": int(
                db.scalar(select(func.count()).select_from(CompanyMembership).where(CompanyMembership.company_id == company.id)) or 0
            ),
        }

        audit = DataManagementAuditLog(
            company_id=company.id,
            company_name_snapshot=company.name,
            user_id=user.id,
            user_email_snapshot=user.email,
            operation="full_workspace_reset",
            status="completed",
            backup_path=backup.path,
            deleted_counts=deleted_counts,
            preserved_counts=preserved_counts,
            details={"baseline_account_seeded": "1010"},
        )
        db.add(audit)
        db.flush()

    db.commit()
    return DataManagementOperationResponse(
        operation="full_workspace_reset",
        status="completed",
        company_id=company.id,
        company_name=company.name,
        backup_filename=backup.filename,
        backup_path=backup.path,
        backup_size_bytes=backup.size_bytes,
        deleted_counts=deleted_counts,
        preserved_counts=preserved_counts,
        restored_counts={"accounts": 1},
        audit_log_id=audit.id,
        message=(
            f"Full Workspace Reset completed for '{company.name}'. "
            f"All tenant financial records, dimensions, data sources, and mapping profiles were cleared; "
            f"other companies and audit logs remain untouched. Backup: {backup.filename}."
        ),
    )
