"""P5-owned reusable test fixtures for Delta demo dataset and CFO Agent QA suites."""
from __future__ import annotations

import csv
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.models import (
    Account,
    Budget,
    BudgetLine,
    CashFlowEntry,
    Category,
    Company,
    CompanyMembership,
    Customer,
    Department,
    Transaction,
    User,
    Vendor,
)
from tests.conftest import create_user_and_company

DEMO_DATA_DIR = Path(__file__).resolve().parent.parent / "sample_data" / "demo_cfo_agent"


def make_tenant_context(db: Session, user: User, company: Company) -> TenantContext:
    membership = db.scalars(
        select(CompanyMembership).where(
            CompanyMembership.user_id == user.id,
            CompanyMembership.company_id == company.id,
        )
    ).first()
    assert membership is not None
    return TenantContext(user=user, company=company, membership=membership)


def load_csv_rows(filename: str) -> list[dict[str, str]]:
    path = DEMO_DATA_DIR / filename
    with path.open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def seed_delta_company(
    db: Session,
    *,
    email: str = "cfo@delta-qa.local",
    company_name: str = "Delta Manufacturing Co",
    include_usd: bool = False,
    include_drafts: bool = False,
    opening_cash_balance: Decimal = Decimal("500000.00"),
) -> tuple[User, Company, TenantContext]:
    """
    Populate a company strictly from the P5 static CSV files under
    `backend/sample_data/demo_cfo_agent/` so every test runs against real ledger rows.
    """
    user, company, _headers = create_user_and_company(
        db,
        email=email,
        company_name=company_name,
        base_currency="EGP",
    )

    # Cash account (opening balance explicitly tracked separately from accrual revenue)
    cash_account = Account(
        company_id=company.id,
        code="1010",
        name="Main Operating Bank EGP",
        account_type="asset",
        sub_type="cash",
        currency="EGP",
        opening_balance=opening_cash_balance,
        is_active=True,
    )
    db.add(cash_account)
    db.flush()

    dept_cache: dict[str, Department] = {}
    cat_cache: dict[tuple[str, str], Category] = {}
    cust_cache: dict[str, Customer] = {}
    vend_cache: dict[str, Vendor] = {}

    def _get_dept(name: str) -> Department | None:
        clean = (name or "").strip()
        if not clean:
            return None
        if clean not in dept_cache:
            d = Department(company_id=company.id, name=clean, code=clean[:6].upper())
            db.add(d)
            db.flush()
            dept_cache[clean] = d
        return dept_cache[clean]

    def _get_cat(name: str, cat_type: str) -> Category | None:
        clean = (name or "").strip()
        if not clean:
            return None
        key = (clean, cat_type)
        if key not in cat_cache:
            c = Category(company_id=company.id, name=clean, type=cat_type)
            db.add(c)
            db.flush()
            cat_cache[key] = c
        return cat_cache[key]

    def _get_cust(name: str) -> Customer | None:
        clean = (name or "").strip()
        if not clean:
            return None
        if clean not in cust_cache:
            c = Customer(company_id=company.id, name=clean)
            db.add(c)
            db.flush()
            cust_cache[clean] = c
        return cust_cache[clean]

    def _get_vend(name: str) -> Vendor | None:
        clean = (name or "").strip()
        if not clean:
            return None
        if clean not in vend_cache:
            v = Vendor(company_id=company.id, name=clean)
            db.add(v)
            db.flush()
            vend_cache[clean] = v
        return vend_cache[clean]

    def _insert_tx_rows(rows: list[dict[str, str]]) -> None:
        for row in rows:
            tx_type = row["type"].strip().lower()
            dept = _get_dept(row.get("department", ""))
            cat = _get_cat(row.get("category", ""), "revenue" if tx_type == "revenue" else "expense")
            cust = _get_cust(row.get("customer", ""))
            vend = _get_vend(row.get("vendor", ""))
            tx = Transaction(
                company_id=company.id,
                transaction_date=date.fromisoformat(row["transaction_date"]),
                type=tx_type,
                description=row["description"],
                amount=Decimal(row["amount"]),
                outstanding_amount=Decimal(row.get("outstanding_amount") or "0.00"),
                currency=row["currency"].strip().upper(),
                status=row.get("status", "posted").strip().lower(),
                payment_status=row.get("payment_status", "paid").strip().lower(),
                operating_classification=row.get("operating_classification", "operating").strip().lower(),
                reference_number=row.get("reference_number") or None,
                source_row_id=row.get("source_row_id") or None,
                department_id=dept.id if dept else None,
                category_id=cat.id if cat else None,
                customer_id=cust.id if cust else None,
                vendor_id=vend.id if vend else None,
            )
            db.add(tx)

    _insert_tx_rows(load_csv_rows("delta_transactions_2026.csv"))
    if include_usd:
        _insert_tx_rows(load_csv_rows("delta_usd_transactions_2026.csv"))

    if include_drafts:
        mkt_cat = _get_cat("Marketing", "expense")
        mkt_dept = _get_dept("Marketing")
        db.add(
            Transaction(
                company_id=company.id,
                transaction_date=date(2026, 12, 20),
                type="expense",
                description="Draft marketing invoice excluded from posted KPIs",
                amount=Decimal("99999.00"),
                outstanding_amount=Decimal("99999.00"),
                currency="EGP",
                status="draft",
                payment_status="unpaid",
                operating_classification="operating",
                category_id=mkt_cat.id if mkt_cat else None,
                department_id=mkt_dept.id if mkt_dept else None,
            )
        )
        db.add(
            Transaction(
                company_id=company.id,
                transaction_date=date(2026, 12, 21),
                type="revenue",
                description="Voided revenue invoice excluded from posted KPIs",
                amount=Decimal("88888.00"),
                outstanding_amount=Decimal("0.00"),
                currency="EGP",
                status="void",
                payment_status="not_applicable",
                operating_classification="operating",
            )
        )

    # Budgets from CSV
    budget_rows = load_csv_rows("delta_budgets_2026.csv")
    budget = Budget(
        company_id=company.id,
        name="Delta FY2026 Operating Budget",
        fiscal_year=2026,
        currency="EGP",
        status="active",
    )
    db.add(budget)
    db.flush()
    for row in budget_rows:
        dept = _get_dept(row.get("department", ""))
        cat = _get_cat(row.get("category", ""), row["line_type"].strip().lower())
        db.add(
            BudgetLine(
                company_id=company.id,
                budget_id=budget.id,
                period_start=date.fromisoformat(row["period_start"]),
                period_end=date.fromisoformat(row["period_end"]),
                line_type=row["line_type"].strip().lower(),
                planned_amount=Decimal(row["planned_amount"]),
                department_id=dept.id if dept else None,
                category_id=cat.id if cat else None,
                notes=row.get("notes") or None,
            )
        )

    # Cash flow entries from CSV (bank statements)
    for row in load_csv_rows("delta_bank_statements_2026.csv"):
        db.add(
            CashFlowEntry(
                company_id=company.id,
                account_id=cash_account.id,
                entry_date=date.fromisoformat(row["entry_date"]),
                direction=row["direction"].strip().lower(),
                amount=Decimal(row["amount"]),
                currency=row["currency"].strip().upper(),
                category=row.get("category", "operating"),
                description=row["description"],
                payment_method=row.get("payment_method") or None,
                reference_number=row.get("reference_number") or None,
                source_row_id=row.get("source_row_id") or None,
                status=row.get("status", "posted"),
            )
        )

    db.commit()
    ctx = make_tenant_context(db, user, company)
    return user, company, ctx
