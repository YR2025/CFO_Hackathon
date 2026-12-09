"""
Read-only Company Dimensions and Data Quality inspection tools.

- `get_company_dimensions`: reads company-scoped Department, Category, Account, Customer, Vendor.
- `inspect_data_quality`: inspects Transaction statuses (posted/draft/void/pending), uncategorized
  rows, multi-currency presence, DataSource freshness, ImportJob totals/duplicates, and ImportErrorRecord.
"""
from __future__ import annotations

from collections import Counter

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.models import (
    Account,
    Category,
    Customer,
    DataSource,
    Department,
    ImportErrorRecord,
    ImportJob,
    Transaction,
    Vendor,
)
from app.services.analytics import d_str
from app.services.cfo_agent.contracts import PeriodWindow, ToolEvidence, ToolResult
from app.services.cfo_agent.tool_registry import ToolRegistry
from app.services.cfo_agent.tool_schemas import CompanyDimensionsArgs, DataQualityArgs

DIM_CAP = 50


def get_company_dimensions_tool(
    db: Session,
    ctx: TenantContext,
    args: CompanyDimensionsArgs,
) -> ToolResult:
    """Return company-scoped master dimensions (departments, categories, accounts, customers, vendors)."""
    cid = ctx.company.id
    selected_currency = (args.currency or ctx.company.base_currency).upper()

    dept_stmt = select(Department).where(Department.company_id == cid)
    cat_stmt = select(Category).where(Category.company_id == cid)
    acc_stmt = select(Account).where(Account.company_id == cid)
    cust_stmt = select(Customer).where(Customer.company_id == cid)
    vend_stmt = select(Vendor).where(Vendor.company_id == cid)

    if not args.include_inactive:
        dept_stmt = dept_stmt.where(Department.is_active.is_(True))
        cat_stmt = cat_stmt.where(Category.is_active.is_(True))
        acc_stmt = acc_stmt.where(Account.is_active.is_(True))
        cust_stmt = cust_stmt.where(Customer.is_active.is_(True))
        vend_stmt = vend_stmt.where(Vendor.is_active.is_(True))

    if args.currency:
        acc_stmt = acc_stmt.where(Account.currency == selected_currency)

    departments = list(db.scalars(dept_stmt.order_by(Department.name.asc()).limit(DIM_CAP)).all())
    categories = list(db.scalars(cat_stmt.order_by(Category.type.asc(), Category.name.asc()).limit(DIM_CAP)).all())
    accounts = list(db.scalars(acc_stmt.order_by(Account.code.asc()).limit(DIM_CAP)).all())
    customers = list(db.scalars(cust_stmt.order_by(Customer.name.asc()).limit(DIM_CAP)).all())
    vendors = list(db.scalars(vend_stmt.order_by(Vendor.name.asc()).limit(DIM_CAP)).all())

    expense_categories = [c.name for c in categories if c.type == "expense"]
    revenue_categories = [c.name for c in categories if c.type == "revenue"]

    data = {
        "base_currency": ctx.company.base_currency,
        "departments": [d.name for d in departments],
        "categories": [c.name for c in categories],
        "expense_categories": expense_categories,
        "revenue_categories": revenue_categories,
        "accounts": [a.name for a in accounts],
        "customers": [c.name for c in customers[:20]],
        "vendors": [v.name for v in vendors[:20]],
        "counts": {
            "departments": len(departments),
            "categories": len(categories),
            "accounts": len(accounts),
            "customers": len(customers),
            "vendors": len(vendors),
        },
        "account_details": [
            {
                "code": a.code,
                "name": a.name,
                "account_type": a.account_type,
                "sub_type": a.sub_type,
                "currency": a.currency,
                "opening_balance": d_str(a.opening_balance),
            }
            for a in accounts[:15]
        ],
    }

    summary = (
        f"Company dimensions: {len(departments)} departments, {len(categories)} categories "
        f"({len(expense_categories)} expense, {len(revenue_categories)} revenue), "
        f"{len(accounts)} accounts, {len(customers)} customers, {len(vendors)} vendors."
    )

    return ToolResult(
        tool_name="get_company_dimensions",
        ok=True,
        currency=selected_currency,
        period=None,
        summary=summary,
        data=data,
        evidence=[
            ToolEvidence(
                source_type="company_dimensions",
                label=f"Company Dimensions ({ctx.company.name})",
                record_ids=[],
                metrics={
                    "department_count": len(departments),
                    "category_count": len(categories),
                    "account_count": len(accounts),
                    "customer_count": len(customers),
                    "vendor_count": len(vendors),
                },
            )
        ],
        warnings=[],
    )


def inspect_data_quality_tool(
    db: Session,
    ctx: TenantContext,
    args: DataQualityArgs,
) -> ToolResult:
    """Inspect ledger statuses, uncategorized records, multi-currency mix, and import audit issues."""
    cid = ctx.company.id
    selected_currency = (args.currency or ctx.company.base_currency).upper()
    period = (
        PeriodWindow(start_date=args.start_date, end_date=args.end_date)
        if args.start_date and args.end_date
        else None
    )

    tx_conditions = [Transaction.company_id == cid]
    if args.start_date:
        tx_conditions.append(Transaction.transaction_date >= args.start_date)
    if args.end_date:
        tx_conditions.append(Transaction.transaction_date <= args.end_date)

    # Status distribution across ALL statuses (this is the one tool that inspects draft/void/pending)
    status_rows = db.execute(
        select(Transaction.status, func.count(Transaction.id))
        .where(and_(*tx_conditions))
        .group_by(Transaction.status)
    ).all()
    status_counts: dict[str, int] = {str(st): int(cnt) for st, cnt in status_rows}
    posted_count = status_counts.get("posted", 0)
    draft_count = status_counts.get("draft", 0)
    void_count = status_counts.get("void", 0)
    pending_count = status_counts.get("pending", 0)
    total_tx_count = sum(status_counts.values())

    uncategorized_count = int(
        db.scalar(
            select(func.count(Transaction.id)).where(
                and_(*tx_conditions, Transaction.category_id.is_(None))
            )
        )
        or 0
    )
    unassigned_dept_count = int(
        db.scalar(
            select(func.count(Transaction.id)).where(
                and_(*tx_conditions, Transaction.department_id.is_(None))
            )
        )
        or 0
    )

    currencies_detected = sorted(
        {
            str(c).upper()
            for c in db.scalars(
                select(Transaction.currency).where(and_(*tx_conditions)).distinct()
            ).all()
            if c
        }
    )

    # Data sources & import jobs (company-wide provenance)
    sources = list(
        db.scalars(
            select(DataSource)
            .where(DataSource.company_id == cid)
            .order_by(DataSource.last_synced_at.desc().nullslast(), DataSource.created_at.desc())
            .limit(10)
        ).all()
    )
    jobs = list(
        db.scalars(
            select(ImportJob)
            .where(ImportJob.company_id == cid)
            .order_by(ImportJob.created_at.desc())
            .limit(20)
        ).all()
    )

    total_rows_imported = sum(int(j.rows_imported or 0) for j in jobs)
    total_rows_rejected = sum(int(j.rows_rejected or 0) for j in jobs)
    total_duplicate_rows = sum(int(j.duplicate_rows or 0) for j in jobs)
    total_error_count = sum(int(j.error_count or 0) for j in jobs)

    error_records = list(
        db.scalars(
            select(ImportErrorRecord)
            .where(ImportErrorRecord.company_id == cid)
            .order_by(ImportErrorRecord.created_at.desc())
            .limit(100)
        ).all()
    )
    error_code_counts = Counter(rec.error_code for rec in error_records)
    top_error_codes = [
        {"error_code": code, "count": cnt} for code, cnt in error_code_counts.most_common(10)
    ]

    warnings: list[str] = []
    if draft_count > 0 or void_count > 0 or pending_count > 0:
        warnings.append(
            f"Detected non-posted transactions (draft={draft_count}, void={void_count}, "
            f"pending={pending_count}); excluded from posted financial KPIs."
        )
    if uncategorized_count > 0:
        warnings.append(f"{uncategorized_count} transaction(s) have no assigned category.")
    if len(currencies_detected) > 1:
        warnings.append(
            f"Multiple currencies detected ({', '.join(currencies_detected)}). "
            "SmartLedger strictly isolates currencies and never sums across them."
        )
    if total_rows_rejected > 0 or total_duplicate_rows > 0:
        warnings.append(
            f"Import audit recorded {total_rows_rejected} rejected row(s) and "
            f"{total_duplicate_rows} duplicate row(s) across {len(jobs)} import job(s)."
        )

    data = {
        "total_transactions": total_tx_count,
        "posted_count": posted_count,
        "draft_count": draft_count,
        "void_count": void_count,
        "pending_count": pending_count,
        "uncategorized_count": uncategorized_count,
        "unassigned_department_count": unassigned_dept_count,
        "currencies_detected": currencies_detected,
        "has_multiple_currencies": len(currencies_detected) > 1,
        "data_sources_count": len(sources),
        "import_jobs_count": len(jobs),
        "total_rows_imported": total_rows_imported,
        "total_rows_rejected": total_rows_rejected,
        "duplicate_rows_rejected": total_duplicate_rows,
        "import_error_count": total_error_count,
        "top_error_codes": top_error_codes,
        "recent_import_jobs": [
            {
                "id": str(j.id),
                "filename": j.original_filename,
                "dataset_type": j.dataset_type or j.target_entity,
                "status": j.status,
                "rows_imported": j.rows_imported,
                "rows_rejected": j.rows_rejected,
                "duplicate_rows": j.duplicate_rows,
                "error_count": j.error_count,
            }
            for j in jobs[:5]
        ],
    }

    summary = (
        f"Data quality audit: {posted_count} posted, {draft_count} draft, {void_count} void, "
        f"{pending_count} pending transactions; {uncategorized_count} uncategorized; "
        f"currencies={currencies_detected or [selected_currency]}; "
        f"imports rejected {total_rows_rejected} row(s) and {total_duplicate_rows} duplicate(s)."
    )

    return ToolResult(
        tool_name="inspect_data_quality",
        ok=True,
        currency=selected_currency,
        period=period,
        summary=summary,
        data=data,
        evidence=[
            ToolEvidence(
                source_type="data_quality",
                label="Company Data Quality & Import Audit",
                record_ids=[str(j.id) for j in jobs[:5]],
                metrics={
                    "posted_count": posted_count,
                    "draft_count": draft_count,
                    "void_count": void_count,
                    "pending_count": pending_count,
                    "uncategorized_count": uncategorized_count,
                    "duplicate_rows_rejected": total_duplicate_rows,
                    "total_rows_rejected": total_rows_rejected,
                },
            )
        ],
        warnings=warnings,
    )


def register_dimensions_and_quality_tools(registry: ToolRegistry) -> None:
    registry.register(
        name="get_company_dimensions",
        description=(
            "List company-scoped departments, categories, accounts, customers, and vendors "
            "without exposing any other tenant's data."
        ),
        input_schema=CompanyDimensionsArgs,
        handler=get_company_dimensions_tool,
    )
    registry.register(
        name="inspect_data_quality",
        description=(
            "Audit transaction statuses (posted/draft/void/pending), uncategorized records, "
            "multi-currency presence, data sources, and import job errors/duplicates."
        ),
        input_schema=DataQualityArgs,
        handler=inspect_data_quality_tool,
    )
