from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models import Category, Department, Transaction
from app.services.analytics import FinancialAnalyticsService
from tests.conftest import create_user_and_company


def test_deterministic_decimal_kpi_and_operating_classification(db_session: Session):
    _, company, _ = create_user_and_company(db_session, "fin@example.com", "Delta Corp", "EGP")

    dept = Department(company_id=company.id, name="Operations", code="OPS")
    cat_op_rev = Category(company_id=company.id, name="SaaS Revenue", type="revenue", classification="operating")
    cat_nonop_rev = Category(company_id=company.id, name="Bank Interest", type="revenue", classification="non_operating")
    cat_op_exp = Category(company_id=company.id, name="Cloud Hosting", type="expense", classification="operating")
    cat_nonop_exp = Category(company_id=company.id, name="Debt Interest", type="expense", classification="non_operating")
    db_session.add_all([dept, cat_op_rev, cat_nonop_rev, cat_op_exp, cat_nonop_exp])
    db_session.flush()

    # Use tricky decimal cents that cause float rounding drift (0.1 + 0.2 != 0.3 in float)
    txs = [
        Transaction(
            company_id=company.id,
            transaction_date=date(2026, 3, 5),
            type="revenue",
            description="Sub 1",
            amount=Decimal("1000.10"),
            outstanding_amount=Decimal("0.00"),
            currency="EGP",
            category_id=cat_op_rev.id,
            department_id=dept.id,
            status="posted",
            payment_status="paid",
            operating_classification="operating",
        ),
        Transaction(
            company_id=company.id,
            transaction_date=date(2026, 3, 12),
            type="revenue",
            description="Sub 2",
            amount=Decimal("2000.20"),
            outstanding_amount=Decimal("500.20"),
            currency="EGP",
            category_id=cat_op_rev.id,
            department_id=dept.id,
            status="posted",
            payment_status="partially_paid",
            operating_classification="operating",
        ),
        Transaction(
            company_id=company.id,
            transaction_date=date(2026, 3, 15),
            type="revenue",
            description="Treasury interest",
            amount=Decimal("100.00"),
            outstanding_amount=Decimal("0.00"),
            currency="EGP",
            category_id=cat_nonop_rev.id,
            status="posted",
            payment_status="paid",
            operating_classification="non_operating",
        ),
        Transaction(
            company_id=company.id,
            transaction_date=date(2026, 3, 18),
            type="expense",
            description="Hosting bill",
            amount=Decimal("900.30"),
            outstanding_amount=Decimal("900.30"),
            currency="EGP",
            category_id=cat_op_exp.id,
            department_id=dept.id,
            status="posted",
            payment_status="unpaid",
            operating_classification="operating",
        ),
        Transaction(
            company_id=company.id,
            transaction_date=date(2026, 3, 25),
            type="expense",
            description="Loan interest",
            amount=Decimal("200.00"),
            outstanding_amount=Decimal("0.00"),
            currency="EGP",
            category_id=cat_nonop_exp.id,
            status="posted",
            payment_status="paid",
            operating_classification="non_operating",
        ),
        # Draft transaction must be excluded from posted analytics
        Transaction(
            company_id=company.id,
            transaction_date=date(2026, 3, 28),
            type="revenue",
            description="Draft invoice",
            amount=Decimal("99999.00"),
            outstanding_amount=Decimal("99999.00"),
            currency="EGP",
            status="draft",
            payment_status="unpaid",
        ),
    ]
    db_session.add_all(txs)
    db_session.commit()

    ov = FinancialAnalyticsService.get_overview(db_session, company, date(2026, 3, 1), date(2026, 3, 31), "EGP")

    # Total Revenue = 1000.10 + 2000.20 + 100.00 = 3100.30
    assert ov.total_revenue == "3100.30"
    assert ov.operating_revenue == "3000.30"
    # Total Expenses = 900.30 + 200.00 = 1100.30
    assert ov.total_expenses == "1100.30"
    assert ov.operating_expenses == "900.30"
    assert ov.non_operating_expenses == "200.00"
    # Operating Profit = 3000.30 - 900.30 = 2100.00 (excludes non-operating interest income & debt interest)
    assert ov.operating_profit == "2100.00"
    # Net Profit = 3100.30 - 1100.30 = 2000.00
    assert ov.net_profit == "2000.00"
    # Profit Margin = (2000.00 / 3100.30) * 100 = 64.51%
    assert ov.profit_margin_pct == "64.51"
    # AR & AP
    assert ov.accounts_receivable == "500.20"
    assert ov.accounts_payable == "900.30"


def test_zero_revenue_profit_margin_is_none(db_session: Session):
    _, company, _ = create_user_and_company(db_session, "zero@example.com", "ZeroRev Co", "EGP")
    db_session.add(
        Transaction(
            company_id=company.id,
            transaction_date=date(2026, 4, 10),
            type="expense",
            description="Pre-revenue rent",
            amount=Decimal("5000.00"),
            currency="EGP",
            status="posted",
            payment_status="paid",
        )
    )
    db_session.commit()

    ov = FinancialAnalyticsService.get_overview(db_session, company, date(2026, 4, 1), date(2026, 4, 30), "EGP")
    assert ov.total_revenue == "0.00"
    assert ov.net_profit == "-5000.00"
    assert ov.profit_margin_pct is None
