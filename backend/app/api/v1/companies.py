from __future__ import annotations

import re
import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.api.deps import TenantContext, get_current_user, get_tenant_context, require_write_role
from app.core.database import get_db
from app.models import (
    Account,
    Budget,
    BudgetLine,
    Category,
    Company,
    CompanyMembership,
    Customer,
    Department,
    User,
    Vendor,
)
from app.schemas.company import (
    BudgetCreate,
    BudgetLineCreate,
    BudgetLineResponse,
    BudgetResponse,
    CategoryCreate,
    CategoryResponse,
    CompanyCreate,
    CompanyResponse,
    CompanyUpdate,
    DepartmentCreate,
    DepartmentResponse,
)
from app.services.analytics import d_quant, d_str

router = APIRouter(tags=["Companies & Settings"])


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "company"
    return f"{base[:80]}-{uuid.uuid4().hex[:6]}"


@router.get("/companies", response_model=list[CompanyResponse])
def list_companies(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(Company, CompanyMembership.role)
        .join(CompanyMembership, CompanyMembership.company_id == Company.id)
        .where(CompanyMembership.user_id == current_user.id)
        .order_by(Company.is_demo.asc(), Company.created_at.asc())
    ).all()

    return [
        CompanyResponse(
            id=co.id,
            name=co.name,
            slug=co.slug,
            base_currency=co.base_currency,
            fiscal_year_start_month=co.fiscal_year_start_month,
            industry=co.industry,
            country=co.country,
            tax_id=co.tax_id,
            is_demo=co.is_demo,
            role=role,
            created_at=co.created_at,
        )
        for co, role in rows
    ]


@router.post("/companies", response_model=CompanyResponse, status_code=status.HTTP_201_CREATED)
def create_company(
    payload: CompanyCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company = Company(
        name=payload.name.strip(),
        slug=_slugify(payload.name),
        base_currency=payload.base_currency.upper(),
        fiscal_year_start_month=payload.fiscal_year_start_month,
        industry=payload.industry,
        country=payload.country,
        tax_id=payload.tax_id,
        is_demo=False,
    )
    db.add(company)
    db.flush()
    db.add(CompanyMembership(company_id=company.id, user_id=current_user.id, role="owner"))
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
    db.commit()
    db.refresh(company)
    return CompanyResponse(
        id=company.id,
        name=company.name,
        slug=company.slug,
        base_currency=company.base_currency,
        fiscal_year_start_month=company.fiscal_year_start_month,
        industry=company.industry,
        country=company.country,
        tax_id=company.tax_id,
        is_demo=company.is_demo,
        role="owner",
        created_at=company.created_at,
    )


@router.get("/settings/company", response_model=CompanyResponse)
def get_company_settings(ctx: TenantContext = Depends(get_tenant_context)):
    co = ctx.company
    return CompanyResponse(
        id=co.id,
        name=co.name,
        slug=co.slug,
        base_currency=co.base_currency,
        fiscal_year_start_month=co.fiscal_year_start_month,
        industry=co.industry,
        country=co.country,
        tax_id=co.tax_id,
        is_demo=co.is_demo,
        role=ctx.membership.role,
        created_at=co.created_at,
    )


@router.patch("/settings/company", response_model=CompanyResponse)
def update_company_settings(
    payload: CompanyUpdate,
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    co = ctx.company
    if payload.name is not None:
        co.name = payload.name.strip()
    if payload.base_currency is not None:
        co.base_currency = payload.base_currency.upper()
    if payload.fiscal_year_start_month is not None:
        co.fiscal_year_start_month = payload.fiscal_year_start_month
    if payload.industry is not None:
        co.industry = payload.industry.strip() or None
    if payload.country is not None:
        co.country = payload.country.strip() or None
    if payload.tax_id is not None:
        co.tax_id = payload.tax_id.strip() or None
    db.commit()
    db.refresh(co)
    return CompanyResponse(
        id=co.id,
        name=co.name,
        slug=co.slug,
        base_currency=co.base_currency,
        fiscal_year_start_month=co.fiscal_year_start_month,
        industry=co.industry,
        country=co.country,
        tax_id=co.tax_id,
        is_demo=co.is_demo,
        role=ctx.membership.role,
        created_at=co.created_at,
    )


# --- Departments ---
@router.get("/settings/departments", response_model=list[DepartmentResponse])
def list_departments(
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    items = db.scalars(
        select(Department)
        .where(Department.company_id == ctx.company.id)
        .order_by(Department.name.asc())
    ).all()
    return [DepartmentResponse.model_validate(i) for i in items]


@router.post("/settings/departments", response_model=DepartmentResponse, status_code=status.HTTP_201_CREATED)
def create_department(
    payload: DepartmentCreate,
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    existing = db.scalars(
        select(Department).where(
            and_(Department.company_id == ctx.company.id, Department.name == payload.name.strip())
        )
    ).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Department name already exists.")
    dept = Department(company_id=ctx.company.id, name=payload.name.strip(), code=payload.code)
    db.add(dept)
    db.commit()
    db.refresh(dept)
    return DepartmentResponse.model_validate(dept)


@router.delete("/settings/departments/{department_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_department(
    department_id: uuid.UUID,
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    dept = db.scalars(
        select(Department).where(
            and_(Department.id == department_id, Department.company_id == ctx.company.id)
        )
    ).first()
    if not dept:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Department not found.")
    db.delete(dept)
    db.commit()


# --- Categories ---
@router.get("/settings/categories", response_model=list[CategoryResponse])
def list_categories(
    type: str | None = Query(default=None),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    stmt = select(Category).where(Category.company_id == ctx.company.id)
    if type in ("revenue", "expense"):
        stmt = stmt.where(Category.type == type)
    items = db.scalars(stmt.order_by(Category.type.asc(), Category.name.asc())).all()
    return [CategoryResponse.model_validate(i) for i in items]


@router.post("/settings/categories", response_model=CategoryResponse, status_code=status.HTTP_201_CREATED)
def create_category(
    payload: CategoryCreate,
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    existing = db.scalars(
        select(Category).where(
            and_(
                Category.company_id == ctx.company.id,
                Category.name == payload.name.strip(),
                Category.type == payload.type,
            )
        )
    ).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Category already exists for this type.")
    cat = Category(
        company_id=ctx.company.id,
        name=payload.name.strip(),
        type=payload.type,
        classification=payload.classification,
        code=payload.code,
    )
    db.add(cat)
    db.commit()
    db.refresh(cat)
    return CategoryResponse.model_validate(cat)


@router.delete("/settings/categories/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(
    category_id: uuid.UUID,
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    cat = db.scalars(
        select(Category).where(and_(Category.id == category_id, Category.company_id == ctx.company.id))
    ).first()
    if not cat:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found.")
    db.delete(cat)
    db.commit()


# --- Customers & Vendors lookup lists for filters ---
@router.get("/settings/customers")
def list_customers(ctx: TenantContext = Depends(get_tenant_context), db: Session = Depends(get_db)):
    items = db.scalars(
        select(Customer).where(Customer.company_id == ctx.company.id).order_by(Customer.name.asc())
    ).all()
    return [{"id": str(c.id), "name": c.name, "code": c.code} for c in items]


@router.get("/settings/vendors")
def list_vendors(ctx: TenantContext = Depends(get_tenant_context), db: Session = Depends(get_db)):
    items = db.scalars(
        select(Vendor).where(Vendor.company_id == ctx.company.id).order_by(Vendor.name.asc())
    ).all()
    return [{"id": str(v.id), "name": v.name, "code": v.code} for v in items]


# --- Budgets ---
@router.get("/budgets", response_model=list[BudgetResponse])
def list_budgets(ctx: TenantContext = Depends(get_tenant_context), db: Session = Depends(get_db)):
    budgets = db.scalars(
        select(Budget)
        .where(Budget.company_id == ctx.company.id)
        .order_by(Budget.fiscal_year.desc(), Budget.created_at.desc())
    ).all()

    result: list[BudgetResponse] = []
    for b in budgets:
        lines = db.scalars(select(BudgetLine).where(BudgetLine.budget_id == b.id)).all()
        rev_sum = sum((d_quant(l.planned_amount) for l in lines if l.line_type == "revenue"), Decimal("0.00"))
        exp_sum = sum((d_quant(l.planned_amount) for l in lines if l.line_type == "expense"), Decimal("0.00"))
        result.append(
            BudgetResponse(
                id=b.id,
                company_id=b.company_id,
                name=b.name,
                fiscal_year=b.fiscal_year,
                period_type=b.period_type,
                currency=b.currency,
                status=b.status,
                line_count=len(lines),
                total_revenue_budget=d_str(rev_sum),
                total_expense_budget=d_str(exp_sum),
                created_at=b.created_at,
            )
        )
    return result


@router.post("/budgets", response_model=BudgetResponse, status_code=status.HTTP_201_CREATED)
def create_budget(
    payload: BudgetCreate,
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    budget = Budget(
        company_id=ctx.company.id,
        name=payload.name.strip(),
        fiscal_year=payload.fiscal_year,
        period_type=payload.period_type,
        currency=payload.currency.upper(),
        status=payload.status,
    )
    db.add(budget)
    db.flush()

    rev_sum = Decimal("0.00")
    exp_sum = Decimal("0.00")
    for line in payload.lines:
        if line.period_end < line.period_start:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Budget line period_end cannot precede period_start.",
            )
        bl = BudgetLine(
            company_id=ctx.company.id,
            budget_id=budget.id,
            department_id=line.department_id,
            category_id=line.category_id,
            line_type=line.line_type,
            period_start=line.period_start,
            period_end=line.period_end,
            planned_amount=d_quant(line.planned_amount),
            notes=line.notes,
        )
        db.add(bl)
        if line.line_type == "revenue":
            rev_sum += bl.planned_amount
        else:
            exp_sum += bl.planned_amount

    db.commit()
    db.refresh(budget)
    return BudgetResponse(
        id=budget.id,
        company_id=budget.company_id,
        name=budget.name,
        fiscal_year=budget.fiscal_year,
        period_type=budget.period_type,
        currency=budget.currency,
        status=budget.status,
        line_count=len(payload.lines),
        total_revenue_budget=d_str(rev_sum),
        total_expense_budget=d_str(exp_sum),
        created_at=budget.created_at,
    )


@router.post("/budgets/{budget_id}/lines", response_model=BudgetLineResponse, status_code=status.HTTP_201_CREATED)
def add_budget_line(
    budget_id: uuid.UUID,
    payload: BudgetLineCreate,
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    budget = db.scalars(
        select(Budget).where(and_(Budget.id == budget_id, Budget.company_id == ctx.company.id))
    ).first()
    if not budget:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Budget not found.")
    if payload.period_end < payload.period_start:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="period_end must be >= period_start.")

    bl = BudgetLine(
        company_id=ctx.company.id,
        budget_id=budget.id,
        department_id=payload.department_id,
        category_id=payload.category_id,
        line_type=payload.line_type,
        period_start=payload.period_start,
        period_end=payload.period_end,
        planned_amount=d_quant(payload.planned_amount),
        notes=payload.notes,
    )
    db.add(bl)
    db.commit()
    db.refresh(bl)
    return BudgetLineResponse(
        id=bl.id,
        budget_id=bl.budget_id,
        department_id=bl.department_id,
        department_name=bl.department.name if bl.department else None,
        category_id=bl.category_id,
        category_name=bl.category.name if bl.category else None,
        line_type=bl.line_type,
        period_start=bl.period_start,
        period_end=bl.period_end,
        planned_amount=d_str(bl.planned_amount),
        notes=bl.notes,
    )
