"""
Read-only Transaction search & detail tools aligned with `app/api/v1/transactions.py`.

Security & accuracy invariants:
- Strictly scoped to `ctx.company.id`.
- Defaults to `status="posted"` unless caller explicitly investigates drafts/voids/pending.
- Hard-caps `page_size` at 25 (validated by `SearchTransactionsArgs`).
- Resolves category/department filters by company-scoped name lookup (never trusts LLM UUIDs).
- Enforces single-currency isolation (defaults to `ctx.company.base_currency`).
- Parameterized SQLAlchemy queries only (zero raw SQL).
"""
from __future__ import annotations

import math
from decimal import Decimal

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.models import CashFlowEntry, Category, Customer, Department, Transaction, Vendor
from app.services.analytics import d_quant, d_str, resolve_transaction_category_name
from app.services.cfo_agent.contracts import PeriodWindow, ToolEvidence, ToolResult
from app.services.cfo_agent.tool_registry import ToolRegistry
from app.services.cfo_agent.tool_schemas import SearchTransactionsArgs, TransactionDetailArgs

MAX_DESC_LEN = 200


def _sanitize_text(value: str | None, max_len: int = MAX_DESC_LEN) -> str | None:
    if value is None:
        return None
    cleaned = " ".join(value.split())
    if len(cleaned) > max_len:
        return cleaned[: max_len - 3] + "..."
    return cleaned


def _serialize_transaction_item(tx: Transaction) -> dict[str, object]:
    counterparty = tx.customer.name if tx.customer else (tx.vendor.name if tx.vendor else None)
    return {
        "id": str(tx.id),
        "transaction_date": tx.transaction_date.isoformat(),
        "type": tx.type,
        "description": _sanitize_text(tx.description) or "",
        "category_name": resolve_transaction_category_name(tx),
        "department_name": tx.department.name if tx.department else None,
        "counterparty_name": counterparty,
        "product_or_service": _sanitize_text(tx.product_or_service, 120),
        "reference_number": _sanitize_text(tx.reference_number, 100),
        "amount": d_str(tx.amount),
        "outstanding_amount": d_str(tx.outstanding_amount),
        "currency": tx.currency,
        "status": tx.status,
        "payment_status": tx.payment_status,
        "operating_classification": tx.operating_classification,
        "source_name": tx.data_source.name if tx.data_source else "Manual",
        "source_row_id": tx.source_row_id,
        "import_job_id": str(tx.import_job_id) if tx.import_job_id else None,
    }


def search_transactions_tool(
    db: Session,
    ctx: TenantContext,
    args: SearchTransactionsArgs,
) -> ToolResult:
    """Search company transactions with deterministic filters, single-currency isolation, and page cap <= 25."""
    selected_currency = (args.currency or ctx.company.base_currency).upper()
    period = (
        PeriodWindow(start_date=args.start_date, end_date=args.end_date)
        if args.start_date and args.end_date
        else None
    )

    conditions = [
        Transaction.company_id == ctx.company.id,
        Transaction.currency == selected_currency,
        Transaction.status == args.status,
    ]
    warnings: list[str] = []

    if args.status != "posted":
        warnings.append(
            f"Query explicitly includes non-posted transactions (status='{args.status}'); "
            "exclude these from authoritative financial totals."
        )
    if args.start_date:
        conditions.append(Transaction.transaction_date >= args.start_date)
    if args.end_date:
        conditions.append(Transaction.transaction_date <= args.end_date)
    if args.type:
        conditions.append(Transaction.type == args.type)
    if args.payment_status:
        conditions.append(Transaction.payment_status == args.payment_status)
    if args.min_amount is not None:
        conditions.append(Transaction.amount >= d_quant(args.min_amount))
    if args.max_amount is not None:
        conditions.append(Transaction.amount <= d_quant(args.max_amount))

    if args.category:
        cat_ids = list(
            db.scalars(
                select(Category.id).where(
                    and_(
                        Category.company_id == ctx.company.id,
                        func.lower(Category.name) == args.category.strip().lower(),
                    )
                )
            ).all()
        )
        if not cat_ids:
            return ToolResult(
                tool_name="search_transactions",
                ok=True,
                currency=selected_currency,
                period=period,
                summary=(
                    f"No category named '{args.category}' exists for this company; "
                    "0 transactions matched."
                ),
                data={
                    "has_data": False,
                    "currency": selected_currency,
                    "status_filter": args.status,
                    "total": 0,
                    "page": args.page,
                    "page_size": args.page_size,
                    "total_pages": 1,
                    "total_amount_in_filter": "0.00",
                    "items": [],
                },
                evidence=[],
                warnings=[f"Category '{args.category}' was not found in company dimensions."],
            )
        conditions.append(Transaction.category_id.in_(cat_ids))

    if args.department:
        dept_ids = list(
            db.scalars(
                select(Department.id).where(
                    and_(
                        Department.company_id == ctx.company.id,
                        func.lower(Department.name) == args.department.strip().lower(),
                    )
                )
            ).all()
        )
        if not dept_ids:
            return ToolResult(
                tool_name="search_transactions",
                ok=True,
                currency=selected_currency,
                period=period,
                summary=(
                    f"No department named '{args.department}' exists for this company; "
                    "0 transactions matched."
                ),
                data={
                    "has_data": False,
                    "currency": selected_currency,
                    "status_filter": args.status,
                    "total": 0,
                    "page": args.page,
                    "page_size": args.page_size,
                    "total_pages": 1,
                    "total_amount_in_filter": "0.00",
                    "items": [],
                },
                evidence=[],
                warnings=[f"Department '{args.department}' was not found in company dimensions."],
            )
        conditions.append(Transaction.department_id.in_(dept_ids))

    base_stmt = select(Transaction).where(and_(*conditions))

    if args.search and args.search.strip():
        pattern = f"%{args.search.strip()}%"
        matching_cust_ids = select(Customer.id).where(
            and_(Customer.company_id == ctx.company.id, Customer.name.ilike(pattern))
        )
        matching_vend_ids = select(Vendor.id).where(
            and_(Vendor.company_id == ctx.company.id, Vendor.name.ilike(pattern))
        )
        base_stmt = base_stmt.where(
            or_(
                Transaction.description.ilike(pattern),
                Transaction.reference_number.ilike(pattern),
                Transaction.source_row_id.ilike(pattern),
                Transaction.product_or_service.ilike(pattern),
                Transaction.customer_id.in_(matching_cust_ids),
                Transaction.vendor_id.in_(matching_vend_ids),
            )
        )

    subq = base_stmt.subquery()
    total = int(db.scalar(select(func.count()).select_from(subq)) or 0)
    sum_val = db.scalar(select(func.sum(Transaction.amount)).where(Transaction.id.in_(select(subq.c.id))))
    total_amount_str = d_str(d_quant(sum_val or Decimal("0.00")))

    sort_col_map = {
        "transaction_date": Transaction.transaction_date,
        "amount": Transaction.amount,
        "created_at": Transaction.created_at,
    }
    sort_col = sort_col_map[args.sort_by]
    order_expr = sort_col.asc() if args.sort_dir == "asc" else sort_col.desc()

    rows = list(
        db.scalars(
            base_stmt.order_by(order_expr, Transaction.created_at.desc())
            .offset((args.page - 1) * args.page_size)
            .limit(args.page_size)
        ).all()
    )

    items = [_serialize_transaction_item(tx) for tx in rows]
    total_pages = max(1, math.ceil(total / args.page_size)) if total > 0 else 1
    is_partial = total > len(items)
    omitted_count = max(0, total - len(items))

    if total == 0:
        warnings.append(
            f"No {args.status} transactions matched the filter in {selected_currency}."
        )
    elif is_partial:
        warnings.append(
            f"INCOMPLETE RESULTS: Showing page {args.page} of {total_pages} ({len(items)} of {total} "
            f"matching transactions; {omitted_count} not shown on this page; page_size hard-capped at 25)."
        )

    record_ids = [str(tx.id) for tx in rows]
    summary = (
        f"Transaction search ({selected_currency}, status={args.status}): "
        f"{total} matched totaling {total_amount_str}; returning {len(items)} row(s) on page {args.page}"
        + (f" of {total_pages} (partial view)." if is_partial else ".")
    )

    return ToolResult(
        tool_name="search_transactions",
        ok=True,
        currency=selected_currency,
        period=period,
        summary=summary,
        data={
            "has_data": total > 0,
            "currency": selected_currency,
            "status_filter": args.status,
            "total": total,
            "returned_count": len(items),
            "omitted_count": omitted_count,
            "is_partial": is_partial,
            "page": args.page,
            "page_size": args.page_size,
            "total_pages": total_pages,
            "total_amount_in_filter": total_amount_str,
            "items": items,
        },
        evidence=[
            ToolEvidence(
                source_type="transactions_search",
                label=f"Transactions Search ({selected_currency}, status={args.status})",
                record_ids=record_ids,
                metrics={
                    "matched_count": total,
                    "returned_count": len(items),
                    "total_amount_in_filter": total_amount_str,
                },
            )
        ],
        warnings=warnings,
    )


def get_transaction_detail_tool(
    db: Session,
    ctx: TenantContext,
    args: TransactionDetailArgs,
) -> ToolResult:
    """Return full traceable details for one company-scoped transaction and its cash settlements."""
    tx = db.scalars(
        select(Transaction).where(
            and_(
                Transaction.id == args.transaction_id,
                Transaction.company_id == ctx.company.id,
            )
        )
    ).first()

    if tx is None:
        return ToolResult(
            tool_name="get_transaction_detail",
            ok=False,
            error_code="not_found",
            error_message="Transaction not found for the current company.",
        )

    related_cf = list(
        db.scalars(
            select(CashFlowEntry)
            .where(
                and_(
                    CashFlowEntry.company_id == ctx.company.id,
                    CashFlowEntry.related_transaction_id == tx.id,
                )
            )
            .order_by(CashFlowEntry.entry_date.desc())
            .limit(10)
        ).all()
    )

    period = PeriodWindow(start_date=tx.transaction_date, end_date=tx.transaction_date)
    base_item = _serialize_transaction_item(tx)
    related_cash = [
        {
            "id": str(c.id),
            "entry_date": c.entry_date.isoformat(),
            "direction": c.direction,
            "amount": d_str(c.amount),
            "currency": c.currency,
            "category": c.category,
            "description": _sanitize_text(c.description) or "",
            "payment_method": c.payment_method,
            "reference_number": c.reference_number,
            "account_name": c.account.name if c.account else None,
            "source_name": c.data_source.name if c.data_source else "Manual",
            "source_row_id": c.source_row_id,
            "status": c.status,
        }
        for c in related_cf
    ]

    data = {
        **base_item,
        "account_code": tx.account.code if tx.account else None,
        "account_name": tx.account.name if tx.account else None,
        "import_job_filename": tx.import_job.original_filename if tx.import_job else None,
        "import_job_sheet": tx.import_job.sheet_name if tx.import_job else None,
        "import_job_status": tx.import_job.status if tx.import_job else None,
        "related_cash_entries": related_cash,
        "related_cash_count": len(related_cash),
    }

    warnings: list[str] = []
    if tx.status != "posted":
        warnings.append(f"Transaction status is '{tx.status}' (not posted in authoritative ledger totals).")

    summary = (
        f"Transaction {tx.id} ({tx.transaction_date.isoformat()}, {tx.type}, {tx.status}): "
        f"{d_str(tx.amount)} {tx.currency} — {base_item['category_name'] or 'Uncategorized'} "
        f"(source: {base_item['source_name']})."
    )

    return ToolResult(
        tool_name="get_transaction_detail",
        ok=True,
        currency=tx.currency,
        period=period,
        summary=summary,
        data=data,
        evidence=[
            ToolEvidence(
                source_type="transaction_detail",
                label=f"Transaction {tx.id} ({tx.currency})",
                record_ids=[str(tx.id), *[str(c.id) for c in related_cf]],
                metrics={
                    "amount": d_str(tx.amount),
                    "outstanding_amount": d_str(tx.outstanding_amount),
                    "status": tx.status,
                    "payment_status": tx.payment_status,
                },
            )
        ],
        warnings=warnings,
    )


def register_transaction_tools(registry: ToolRegistry) -> None:
    registry.register(
        name="search_transactions",
        description=(
            "Search company transactions with deterministic filters (date range, type, status "
            "defaulting to 'posted', category/department name, text search) and page_size <= 25."
        ),
        input_schema=SearchTransactionsArgs,
        handler=search_transactions_tool,
    )
    registry.register(
        name="get_transaction_detail",
        description=(
            "Return full traceable record details, source provenance, and related cash settlements "
            "for a single company transaction UUID."
        ),
        input_schema=TransactionDetailArgs,
        handler=get_transaction_detail_tool,
    )
