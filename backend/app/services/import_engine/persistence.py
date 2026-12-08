from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.models import (
    Account,
    Budget,
    BudgetLine,
    CashFlowEntry,
    Category,
    Company,
    Customer,
    DataSource,
    Department,
    ImportErrorRecord,
    ImportJob,
    Transaction,
    Vendor,
)
from app.schemas.ingestion import (
    ImportErrorItem,
    ImportReconciliationSummary,
    ImportRollbackResponse,
    TransformOptions,
)
from app.services.import_engine.registry import assert_dataset_supported, normalize_dataset_type
from app.services.import_engine.validator import validate_dataset_rows


class RollbackProtectedError(ValueError):
    """Raised when an import batch rollback is blocked by modified or externally referenced records."""

    def __init__(self, message: str, reasons: list[str]):
        super().__init__(message)
        self.reasons = reasons


def _utc_naive_or_aware_after(record_updated: datetime | None, job_completed: datetime | None) -> bool:
    """Return True if record was modified meaningfully (>2s) after the import job completed."""
    if record_updated is None or job_completed is None:
        return False
    ru = record_updated.replace(tzinfo=timezone.utc) if record_updated.tzinfo is None else record_updated
    jc = job_completed.replace(tzinfo=timezone.utc) if job_completed.tzinfo is None else job_completed
    return ru > (jc + timedelta(seconds=2))


def execute_flexible_import(
    db: Session,
    company: Company,
    data_source: DataSource,
    import_job: ImportJob,
    raw_rows: list[dict[str, Any]],
    column_mapping: dict[str, str],
    dataset_type: str = "transactions",
    default_currency: str | None = None,
    transform_options: TransformOptions | None = None,
    fail_on_db_hook: Any | None = None,
) -> tuple[ImportJob, list[ImportErrorItem], ImportReconciliationSummary]:
    """
    Validate, transform, reconcile, and persist importable rows to their proper destination entity
    inside a transactional savepoint.
    """
    from app.services.importer import (
        _build_cash_entry_for_transaction,
        _compute_transaction_paid_amount,
        _get_cash_account_for_currency,
        _get_or_create_category,
        _get_or_create_customer,
        _get_or_create_department,
        _get_or_create_vendor,
        _transaction_cash_dedup_key,
    )

    resolved_type = normalize_dataset_type(dataset_type)
    schema = assert_dataset_supported(resolved_type)

    preview_results, importable_records, all_issues, reconciliation = validate_dataset_rows(
        db=db,
        company=company,
        data_source_id=data_source.id,
        raw_rows=raw_rows,
        column_mapping=column_mapping,
        dataset_type=resolved_type,
        default_currency=default_currency,
        transform_options=transform_options,
    )

    now = datetime.now(timezone.utc)
    import_job.started_at = now
    import_job.dataset_type = resolved_type
    import_job.target_entity = schema.destination_entity
    import_job.column_mapping = column_mapping
    import_job.transform_options = transform_options.model_dump() if transform_options else None
    import_job.total_rows = len(raw_rows)

    dept_cache: dict[str, Department] = {}
    cat_cache: dict[tuple[str, str], Category] = {}
    cust_cache: dict[str, Customer] = {}
    vend_cache: dict[str, Vendor] = {}
    cash_acct_cache: dict[tuple[uuid.UUID, str], Account | None] = {}
    budget_cache: dict[tuple[str, int, str], Budget] = {}

    existing_cf_keys: set[str] = set()
    if resolved_type == "transactions":
        existing_cf_keys = set(
            db.scalars(
                select(CashFlowEntry.deduplication_key).where(
                    and_(
                        CashFlowEntry.company_id == company.id,
                        CashFlowEntry.source_id == data_source.id,
                        CashFlowEntry.deduplication_key.is_not(None),
                    )
                )
            ).all()
        )

    cash_entries_generated = 0

    try:
        with db.begin_nested():
            created_transactions: list[Transaction] = []
            for idx, rec in enumerate(importable_records):
                if fail_on_db_hook is not None:
                    fail_on_db_hook(idx, rec)

                if resolved_type == "bank_statements":
                    customer = _get_or_create_customer(db, company.id, rec.get("customer"), cust_cache)
                    vendor = _get_or_create_vendor(db, company.id, rec.get("vendor"), vend_cache)
                    account = None
                    if rec.get("account_code"):
                        account = db.scalars(
                            select(Account).where(
                                and_(
                                    Account.company_id == company.id,
                                    Account.code == rec["account_code"],
                                )
                            )
                        ).first()
                    cf = CashFlowEntry(
                        company_id=company.id,
                        entry_date=date.fromisoformat(rec["entry_date"]),
                        direction=rec["direction"],
                        amount=Decimal(rec["amount"]),
                        currency=rec["currency"],
                        category=rec["category"],
                        description=rec["description"],
                        payment_method=rec.get("payment_method"),
                        reference_number=rec.get("reference_number"),
                        status=rec["status"],
                        account_id=account.id if account else None,
                        customer_id=customer.id if customer else None,
                        vendor_id=vendor.id if vendor else None,
                        source_id=data_source.id,
                        import_job_id=import_job.id,
                        source_row_id=rec["source_row_id"],
                        deduplication_key=rec["deduplication_key"],
                        raw_metadata=rec.get("raw_row"),
                    )
                    db.add(cf)

                elif resolved_type == "budgets":
                    b_key = (rec["budget_name"], int(rec["fiscal_year"]), rec["currency"])
                    budget = budget_cache.get(b_key)
                    if budget is None:
                        budget = db.scalars(
                            select(Budget).where(
                                and_(
                                    Budget.company_id == company.id,
                                    Budget.name == rec["budget_name"],
                                    Budget.fiscal_year == int(rec["fiscal_year"]),
                                    Budget.currency == rec["currency"],
                                )
                            )
                        ).first()
                        if budget is None:
                            budget = Budget(
                                company_id=company.id,
                                name=rec["budget_name"],
                                fiscal_year=int(rec["fiscal_year"]),
                                period_type=rec.get("period_type", "monthly"),
                                currency=rec["currency"],
                                status="active",
                                source_id=data_source.id,
                                import_job_id=import_job.id,
                            )
                            db.add(budget)
                            db.flush()
                        budget_cache[b_key] = budget

                    dept = _get_or_create_department(db, company.id, rec.get("department"), dept_cache)
                    cat = _get_or_create_category(
                        db, company.id, rec.get("category"), rec["line_type"], "operating", cat_cache
                    )
                    bl = BudgetLine(
                        company_id=company.id,
                        budget_id=budget.id,
                        department_id=dept.id if dept else None,
                        category_id=cat.id if cat else None,
                        line_type=rec["line_type"],
                        period_start=date.fromisoformat(rec["period_start"]),
                        period_end=date.fromisoformat(rec["period_end"]),
                        planned_amount=Decimal(rec["planned_amount"]),
                        notes=rec.get("notes"),
                        source_id=data_source.id,
                        import_job_id=import_job.id,
                        source_row_id=rec["source_row_id"],
                        deduplication_key=rec["deduplication_key"],
                        raw_metadata=rec.get("raw_row"),
                    )
                    db.add(bl)

                elif resolved_type == "chart_of_accounts":
                    acct = Account(
                        company_id=company.id,
                        code=rec["code"],
                        name=rec["name"],
                        account_type=rec["account_type"],
                        sub_type=rec.get("sub_type"),
                        currency=rec["currency"],
                        opening_balance=Decimal(rec["opening_balance"]),
                        is_active=bool(rec["is_active"]),
                        source_id=data_source.id,
                        import_job_id=import_job.id,
                        source_row_id=rec["source_row_id"],
                        raw_metadata=rec.get("raw_row"),
                    )
                    db.add(acct)

                else:  # transactions
                    dept = _get_or_create_department(db, company.id, rec.get("department"), dept_cache)
                    cat = _get_or_create_category(
                        db,
                        company.id,
                        rec.get("category"),
                        rec["type"],
                        rec["operating_classification"],
                        cat_cache,
                    )
                    customer = _get_or_create_customer(db, company.id, rec.get("customer"), cust_cache)
                    vendor = _get_or_create_vendor(db, company.id, rec.get("vendor"), vend_cache)

                    tx = Transaction(
                        company_id=company.id,
                        transaction_date=date.fromisoformat(rec["transaction_date"]),
                        type=rec["type"],
                        description=rec["description"],
                        amount=Decimal(rec["amount"]),
                        outstanding_amount=Decimal(rec["outstanding_amount"]),
                        currency=rec["currency"],
                        category_id=cat.id if cat else None,
                        department_id=dept.id if dept else None,
                        customer_id=customer.id if customer else None,
                        vendor_id=vendor.id if vendor else None,
                        source_id=data_source.id,
                        import_job_id=import_job.id,
                        source_row_id=rec["source_row_id"],
                        status=rec["status"],
                        payment_status=rec["payment_status"],
                        operating_classification=rec["operating_classification"],
                        product_or_service=rec.get("product_or_service"),
                        reference_number=rec.get("reference_number"),
                        deduplication_key=rec["deduplication_key"],
                        raw_metadata=rec.get("raw_row"),
                    )
                    db.add(tx)
                    created_transactions.append(tx)

            db.flush()

            if resolved_type == "transactions" and created_transactions:
                for tx in created_transactions:
                    paid_amount = _compute_transaction_paid_amount(tx)
                    if paid_amount <= Decimal("0.00"):
                        continue
                    cf_dedup_key = _transaction_cash_dedup_key(tx)
                    if cf_dedup_key in existing_cf_keys:
                        continue
                    cash_acct = _get_cash_account_for_currency(db, company.id, tx.currency, cash_acct_cache)
                    db.add(_build_cash_entry_for_transaction(tx, paid_amount, cash_acct, cf_dedup_key))
                    existing_cf_keys.add(cf_dedup_key)
                    cash_entries_generated += 1
                db.flush()

        # Persist all row-level error & warning audit records
        for issue in all_issues:
            db.add(
                ImportErrorRecord(
                    company_id=company.id,
                    import_job_id=import_job.id,
                    row_number=issue.row_number,
                    source_row_id=issue.source_row_id,
                    field_name=issue.field_name,
                    severity=issue.severity,
                    error_code=issue.error_code,
                    error_message=issue.error_message,
                    suggested_correction=issue.suggested_correction,
                    raw_row_data=issue.raw_row_data,
                )
            )

        imported_count = len(importable_records)
        rejected_count = reconciliation.error_rows + reconciliation.duplicate_rows
        blocking_errors = [i for i in all_issues if i.severity == "error"]

        import_job.rows_imported = imported_count
        import_job.rows_rejected = rejected_count
        import_job.duplicate_rows = reconciliation.duplicate_rows
        import_job.error_count = len(blocking_errors)
        import_job.completed_at = datetime.now(timezone.utc)
        import_job.status = "completed_with_errors" if rejected_count > 0 else "completed"
        import_job.reconciliation_summary = reconciliation.model_dump()
        import_job.summary_metadata = {
            "dataset_type": resolved_type,
            "valid_rows": reconciliation.valid_rows,
            "warning_rows": reconciliation.warning_rows,
            "invalid_rows": reconciliation.error_rows,
            "duplicate_rows": reconciliation.duplicate_rows,
            "cash_entries_generated": cash_entries_generated,
        }

        data_source.last_synced_at = import_job.completed_at
        data_source.total_rows_imported += imported_count
        data_source.total_rows_rejected += rejected_count
        data_source.status = "active"
        data_source.last_error_message = (
            f"{rejected_count} rows rejected during latest import." if rejected_count > 0 else None
        )

        db.commit()
        db.refresh(import_job)
        return import_job, all_issues, reconciliation

    except Exception as exc:
        import_job.status = "rolled_back"
        import_job.rows_imported = 0
        import_job.rows_rejected = len(raw_rows)
        import_job.error_count = 1
        import_job.completed_at = datetime.now(timezone.utc)
        import_job.summary_metadata = {"rollback_reason": str(exc), "dataset_type": resolved_type}
        data_source.status = "error"
        data_source.last_error_message = f"Import rolled back: {exc}"
        db.add(
            ImportErrorRecord(
                company_id=company.id,
                import_job_id=import_job.id,
                row_number=0,
                field_name=None,
                severity="error",
                error_code="TRANSACTION_ROLLBACK",
                error_message=f"Import transaction rolled back: {exc}",
                raw_row_data=None,
            )
        )
        db.commit()
        db.refresh(import_job)
        raise


def rollback_import_job(
    db: Session,
    company: Company,
    job: ImportJob,
    force_skip_modified: bool = False,
) -> ImportRollbackResponse:
    """
    Safely roll back a completed import batch.
    Protects against deleting unrelated records, subsequently modified records,
    or records referenced by downstream entities outside this batch.
    """
    if job.status not in ("completed", "completed_with_errors"):
        raise ValueError(f"Import job status '{job.status}' cannot be rolled back.")

    resolved_type = normalize_dataset_type(job.dataset_type, job.target_entity)
    protected_reasons: list[str] = []
    deleted_records = 0
    deleted_related_cf = 0
    skipped_protected = 0

    if resolved_type == "transactions":
        txs = list(
            db.scalars(
                select(Transaction).where(
                    and_(Transaction.company_id == company.id, Transaction.import_job_id == job.id)
                )
            ).all()
        )
        deletable_txs: list[Transaction] = []
        for tx in txs:
            if _utc_naive_or_aware_after(tx.updated_at, job.completed_at):
                protected_reasons.append(f"Transaction {tx.id} ({tx.source_row_id or tx.description[:30]}) was modified after import.")
                continue
            ext_cf = db.scalars(
                select(CashFlowEntry).where(
                    and_(
                        CashFlowEntry.company_id == company.id,
                        CashFlowEntry.related_transaction_id == tx.id,
                        or_(CashFlowEntry.import_job_id.is_(None), CashFlowEntry.import_job_id != job.id),
                    )
                )
            ).first()
            if ext_cf is not None:
                protected_reasons.append(f"Transaction {tx.id} is referenced by external cash entry {ext_cf.id}.")
                continue
            deletable_txs.append(tx)

        if protected_reasons and not force_skip_modified:
            raise RollbackProtectedError(
                f"Rollback blocked: {len(protected_reasons)} record(s) were modified or externally referenced.",
                protected_reasons,
            )

        skipped_protected = len(txs) - len(deletable_txs)
        tx_ids = [t.id for t in deletable_txs]
        if tx_ids:
            batch_cfs = list(
                db.scalars(
                    select(CashFlowEntry).where(
                        and_(
                            CashFlowEntry.company_id == company.id,
                            CashFlowEntry.import_job_id == job.id,
                            CashFlowEntry.related_transaction_id.in_(tx_ids),
                        )
                    )
                ).all()
            )
            for cf in batch_cfs:
                db.delete(cf)
                deleted_related_cf += 1
            for tx in deletable_txs:
                db.delete(tx)
                deleted_records += 1

    elif resolved_type == "bank_statements":
        entries = list(
            db.scalars(
                select(CashFlowEntry).where(
                    and_(CashFlowEntry.company_id == company.id, CashFlowEntry.import_job_id == job.id)
                )
            ).all()
        )
        deletable_cfs: list[CashFlowEntry] = []
        for cf in entries:
            if _utc_naive_or_aware_after(cf.updated_at, job.completed_at):
                protected_reasons.append(f"CashFlowEntry {cf.id} was modified after import.")
                continue
            deletable_cfs.append(cf)

        if protected_reasons and not force_skip_modified:
            raise RollbackProtectedError(
                f"Rollback blocked: {len(protected_reasons)} cash entry record(s) were modified after import.",
                protected_reasons,
            )
        skipped_protected = len(entries) - len(deletable_cfs)
        for cf in deletable_cfs:
            db.delete(cf)
            deleted_records += 1

    elif resolved_type == "budgets":
        lines = list(
            db.scalars(
                select(BudgetLine).where(
                    and_(BudgetLine.company_id == company.id, BudgetLine.import_job_id == job.id)
                )
            ).all()
        )
        deletable_lines: list[BudgetLine] = []
        touched_budget_ids: set[uuid.UUID] = set()
        for line in lines:
            if _utc_naive_or_aware_after(line.updated_at, job.completed_at):
                protected_reasons.append(f"BudgetLine {line.id} was modified after import.")
                continue
            deletable_lines.append(line)
            touched_budget_ids.add(line.budget_id)

        if protected_reasons and not force_skip_modified:
            raise RollbackProtectedError(
                f"Rollback blocked: {len(protected_reasons)} budget line(s) were modified after import.",
                protected_reasons,
            )
        skipped_protected = len(lines) - len(deletable_lines)
        for line in deletable_lines:
            db.delete(line)
            deleted_records += 1
        db.flush()

        # Remove budget headers created solely by this job if no lines remain
        for bid in touched_budget_ids:
            budget = db.scalars(
                select(Budget).where(
                    and_(Budget.id == bid, Budget.company_id == company.id, Budget.import_job_id == job.id)
                )
            ).first()
            if budget is not None:
                rem = db.scalars(select(BudgetLine).where(BudgetLine.budget_id == budget.id)).first()
                if rem is None:
                    db.delete(budget)

    elif resolved_type == "chart_of_accounts":
        accts = list(
            db.scalars(
                select(Account).where(
                    and_(Account.company_id == company.id, Account.import_job_id == job.id)
                )
            ).all()
        )
        deletable_accts: list[Account] = []
        for acc in accts:
            if _utc_naive_or_aware_after(acc.updated_at, job.completed_at):
                protected_reasons.append(f"Account '{acc.code}' ({acc.name}) was modified after import.")
                continue
            ref_tx = db.scalars(
                select(Transaction.id).where(and_(Transaction.company_id == company.id, Transaction.account_id == acc.id))
            ).first()
            ref_cf = db.scalars(
                select(CashFlowEntry.id).where(and_(CashFlowEntry.company_id == company.id, CashFlowEntry.account_id == acc.id))
            ).first()
            if ref_tx is not None or ref_cf is not None:
                protected_reasons.append(f"Account '{acc.code}' ({acc.name}) is referenced by existing ledger/cash entries.")
                continue
            deletable_accts.append(acc)

        if protected_reasons and not force_skip_modified:
            raise RollbackProtectedError(
                f"Rollback blocked: {len(protected_reasons)} account(s) are modified or referenced by ledger entries.",
                protected_reasons,
            )
        skipped_protected = len(accts) - len(deletable_accts)
        for acc in deletable_accts:
            db.delete(acc)
            deleted_records += 1

    # Update job & data source audit state
    job.status = "rolled_back"
    meta = dict(job.summary_metadata or {})
    meta["rolled_back_at"] = datetime.now(timezone.utc).isoformat()
    meta["deleted_records"] = deleted_records
    meta["deleted_related_cash_entries"] = deleted_related_cf
    meta["skipped_protected_records"] = skipped_protected
    job.summary_metadata = meta

    if job.data_source is not None:
        job.data_source.total_rows_imported = max(0, job.data_source.total_rows_imported - deleted_records)

    db.commit()
    db.refresh(job)

    return ImportRollbackResponse(
        import_job_id=job.id,
        dataset_type=resolved_type,
        status=job.status,
        deleted_records=deleted_records,
        deleted_related_cash_entries=deleted_related_cf,
        skipped_protected_records=skipped_protected,
        protected_reasons=protected_reasons,
    )
