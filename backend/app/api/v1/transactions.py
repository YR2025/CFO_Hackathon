from __future__ import annotations

import math
import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import TenantContext, get_tenant_context
from app.core.database import get_db
from app.models import CashFlowEntry, Customer, Transaction, Vendor
from app.schemas.analytics import (
    CashFlowEntryItem,
    TransactionDetailResponse,
    TransactionListItem,
    TransactionListResponse,
)
from app.services.analytics import d_quant, d_str, resolve_transaction_category_name

router = APIRouter(prefix="/transactions", tags=["Transactions"])


def _to_list_item(tx: Transaction) -> TransactionListItem:
    counterparty = tx.customer.name if tx.customer else (tx.vendor.name if tx.vendor else None)
    return TransactionListItem(
        id=tx.id,
        transaction_date=tx.transaction_date,
        type=tx.type,
        description=tx.description,
        category_id=tx.category_id,
        category_name=resolve_transaction_category_name(tx),
        department_id=tx.department_id,
        department_name=tx.department.name if tx.department else None,
        customer_id=tx.customer_id,
        customer_name=tx.customer.name if tx.customer else None,
        vendor_id=tx.vendor_id,
        vendor_name=tx.vendor.name if tx.vendor else None,
        counterparty_name=counterparty,
        product_or_service=tx.product_or_service,
        reference_number=tx.reference_number,
        amount=d_str(tx.amount),
        outstanding_amount=d_str(tx.outstanding_amount),
        currency=tx.currency,
        status=tx.status,
        payment_status=tx.payment_status,
        operating_classification=tx.operating_classification,
        source_id=tx.source_id,
        source_name=tx.data_source.name if tx.data_source else "Manual",
        source_type=tx.data_source.source_type if tx.data_source else None,
        import_job_id=tx.import_job_id,
        source_row_id=tx.source_row_id,
    )


@router.get("", response_model=TransactionListResponse)
def list_transactions(
    search: str | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    type: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    payment_status: str | None = Query(default=None),
    operating_classification: str | None = Query(default=None),
    currency: str | None = Query(default=None),
    department_id: uuid.UUID | None = Query(default=None),
    category_id: uuid.UUID | None = Query(default=None),
    customer_id: uuid.UUID | None = Query(default=None),
    vendor_id: uuid.UUID | None = Query(default=None),
    source_id: uuid.UUID | None = Query(default=None),
    import_job_id: uuid.UUID | None = Query(default=None),
    sort_by: str = Query(default="transaction_date"),
    sort_dir: str = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    conditions = [Transaction.company_id == ctx.company.id]

    if start_date:
        conditions.append(Transaction.transaction_date >= start_date)
    if end_date:
        conditions.append(Transaction.transaction_date <= end_date)
    if type in ("revenue", "expense", "adjustment"):
        conditions.append(Transaction.type == type)
    if status_filter in ("posted", "draft", "void", "pending"):
        conditions.append(Transaction.status == status_filter)
    if payment_status:
        statuses = [s.strip() for s in payment_status.split(",") if s.strip()]
        if statuses:
            conditions.append(Transaction.payment_status.in_(statuses))
    if operating_classification in ("operating", "non_operating"):
        conditions.append(Transaction.operating_classification == operating_classification)
    if currency:
        conditions.append(Transaction.currency == currency.upper())
    if department_id:
        conditions.append(Transaction.department_id == department_id)
    if category_id:
        conditions.append(Transaction.category_id == category_id)
    if customer_id:
        conditions.append(Transaction.customer_id == customer_id)
    if vendor_id:
        conditions.append(Transaction.vendor_id == vendor_id)
    if source_id:
        conditions.append(Transaction.source_id == source_id)
    if import_job_id:
        conditions.append(Transaction.import_job_id == import_job_id)

    base_stmt = select(Transaction).where(and_(*conditions))

    if search and search.strip():
        pattern = f"%{search.strip()}%"
        # Match description, reference_number, source_row_id, product_or_service, customer name, or vendor name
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

    total = db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0

    # Strict currency isolation for aggregate total in filter
    currencies_in_filter = sorted(
        set(db.scalars(select(Transaction.currency).where(Transaction.id.in_(select(base_stmt.subquery().c.id)))).all())
    )
    total_amount_in_filter: str | None = None
    if len(currencies_in_filter) == 1:
        sum_val = db.scalar(
            select(func.sum(Transaction.amount)).where(Transaction.id.in_(select(base_stmt.subquery().c.id)))
        )
        total_amount_in_filter = d_str(d_quant(sum_val or Decimal("0.00")))

    sort_col_map = {
        "transaction_date": Transaction.transaction_date,
        "amount": Transaction.amount,
        "type": Transaction.type,
        "status": Transaction.status,
        "created_at": Transaction.created_at,
    }
    sort_col = sort_col_map.get(sort_by, Transaction.transaction_date)
    order_expr = sort_col.asc() if sort_dir.lower() == "asc" else sort_col.desc()

    rows = db.scalars(
        base_stmt.order_by(order_expr, Transaction.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1

    return TransactionListResponse(
        items=[_to_list_item(tx) for tx in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
        total_amount_in_filter=total_amount_in_filter,
        currencies_in_filter=currencies_in_filter,
    )


@router.get("/{transaction_id}", response_model=TransactionDetailResponse)
def get_transaction_detail(
    transaction_id: uuid.UUID,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    tx = db.scalars(
        select(Transaction).where(
            and_(Transaction.id == transaction_id, Transaction.company_id == ctx.company.id)
        )
    ).first()
    if tx is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found.")

    related_cf = db.scalars(
        select(CashFlowEntry)
        .where(
            and_(
                CashFlowEntry.company_id == ctx.company.id,
                CashFlowEntry.related_transaction_id == tx.id,
            )
        )
        .order_by(CashFlowEntry.entry_date.desc())
    ).all()

    base_item = _to_list_item(tx)
    return TransactionDetailResponse(
        **base_item.model_dump(),
        account_id=tx.account_id,
        account_code=tx.account.code if tx.account else None,
        account_name=tx.account.name if tx.account else None,
        deduplication_key=tx.deduplication_key,
        import_job_filename=tx.import_job.original_filename if tx.import_job else None,
        import_job_sheet=tx.import_job.sheet_name if tx.import_job else None,
        import_job_status=tx.import_job.status if tx.import_job else None,
        import_job_completed_at=tx.import_job.completed_at if tx.import_job else None,
        raw_metadata=tx.raw_metadata,
        related_cash_entries=[
            CashFlowEntryItem(
                id=c.id,
                entry_date=c.entry_date,
                direction=c.direction,
                amount=d_str(c.amount),
                currency=c.currency,
                category=c.category,
                description=c.description,
                payment_method=c.payment_method,
                reference_number=c.reference_number,
                account_name=c.account.name if c.account else None,
                counterparty_name=(
                    c.customer.name if c.customer else (c.vendor.name if c.vendor else None)
                ),
                related_transaction_id=c.related_transaction_id,
                source_name=c.data_source.name if c.data_source else "Manual",
                source_row_id=c.source_row_id,
                status=c.status,
            )
            for c in related_cf
        ],
        created_at=tx.created_at,
        updated_at=tx.updated_at,
    )
