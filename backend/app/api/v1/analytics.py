from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import TenantContext, get_tenant_context
from app.core.database import get_db
from app.schemas.analytics import (
    BudgetVsActualResponse,
    CashFlowAnalyticsResponse,
    ExpenseAnalyticsResponse,
    KpiDefinition,
    OverviewResponse,
    RevenueAnalyticsResponse,
)
from app.services.analytics import FinancialAnalyticsService

router = APIRouter(prefix="/analytics", tags=["Financial Analytics"])


def _default_date_range(start_date: date | None, end_date: date | None) -> tuple[date, date]:
    today = date.today()
    s = start_date or date(today.year, 1, 1)
    e = end_date or date(today.year, 12, 31)
    if e < s:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="end_date must be greater than or equal to start_date.",
        )
    return s, e


@router.get("/kpi-definitions", response_model=list[KpiDefinition])
def get_kpi_definitions():
    return FinancialAnalyticsService.get_kpi_definitions()


@router.get("/overview", response_model=OverviewResponse)
def get_overview(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    currency: str | None = Query(default=None, min_length=3, max_length=3),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    s, e = _default_date_range(start_date, end_date)
    return FinancialAnalyticsService.get_overview(db, ctx.company, s, e, currency)


@router.get("/revenue", response_model=RevenueAnalyticsResponse)
def get_revenue_analytics(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    currency: str | None = Query(default=None, min_length=3, max_length=3),
    customer_id: uuid.UUID | None = Query(default=None),
    category_id: uuid.UUID | None = Query(default=None),
    department_id: uuid.UUID | None = Query(default=None),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    s, e = _default_date_range(start_date, end_date)
    return FinancialAnalyticsService.get_revenue_analytics(
        db,
        ctx.company,
        s,
        e,
        currency=currency,
        customer_id=customer_id,
        category_id=category_id,
        department_id=department_id,
    )


@router.get("/expenses", response_model=ExpenseAnalyticsResponse)
def get_expense_analytics(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    currency: str | None = Query(default=None, min_length=3, max_length=3),
    vendor_id: uuid.UUID | None = Query(default=None),
    category_id: uuid.UUID | None = Query(default=None),
    department_id: uuid.UUID | None = Query(default=None),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    s, e = _default_date_range(start_date, end_date)
    return FinancialAnalyticsService.get_expense_analytics(
        db,
        ctx.company,
        s,
        e,
        currency=currency,
        vendor_id=vendor_id,
        category_id=category_id,
        department_id=department_id,
    )


@router.get("/cash-flow", response_model=CashFlowAnalyticsResponse)
def get_cash_flow_analytics(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    currency: str | None = Query(default=None, min_length=3, max_length=3),
    direction: str | None = Query(default=None),
    category: str | None = Query(default=None),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    s, e = _default_date_range(start_date, end_date)
    return FinancialAnalyticsService.get_cash_flow_analytics(
        db,
        ctx.company,
        s,
        e,
        currency=currency,
        direction=direction,
        category=category,
    )


@router.get("/budget-vs-actual", response_model=BudgetVsActualResponse)
def get_budget_vs_actual(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    currency: str | None = Query(default=None, min_length=3, max_length=3),
    budget_id: uuid.UUID | None = Query(default=None),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    s, e = _default_date_range(start_date, end_date)
    return FinancialAnalyticsService.get_budget_vs_actual(
        db,
        ctx.company,
        s,
        e,
        currency=currency,
        budget_id=budget_id,
    )
