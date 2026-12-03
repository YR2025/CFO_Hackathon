from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models import Account, Budget, BudgetLine, CashFlowEntry, Department, Transaction
from app.services.analytics import FinancialAnalyticsService
from tests.conftest import create_user_and_company


def test_budget_variance_and_missing_budget_handling(db_session: Session):
    _, company, _ = create_user_and_company(db_session, "bva@example.com", "Budget Corp", "EGP")
    dept_sales = Department(company_id=company.id, name="Sales")
    dept_eng = Department(company_id=company.id, name="Engineering")
    db_session.add_all([dept_sales, dept_eng])
    db_session.flush()

    db_session.add_all(
        [
            Transaction(
                company_id=company.id,
                transaction_date=date(2026, 2, 10),
                type="revenue",
                description="Feb Revenue",
                amount=Decimal("120000.00"),
                currency="EGP",
                department_id=dept_sales.id,
                status="posted",
                payment_status="paid",
            ),
            Transaction(
                company_id=company.id,
                transaction_date=date(2026, 2, 15),
                type="expense",
                description="Feb Eng Spend",
                amount=Decimal("45000.00"),
                currency="EGP",
                department_id=dept_eng.id,
                status="posted",
                payment_status="paid",
            ),
        ]
    )
    db_session.commit()

    # Before creating budget -> missing budget handled explicitly
    bva_missing = FinancialAnalyticsService.get_budget_vs_actual(
        db_session, company, date(2026, 2, 1), date(2026, 2, 28), "EGP"
    )
    assert bva_missing.has_budget is False
    assert bva_missing.missing_budget_message is not None
    assert bva_missing.actual_revenue == "120000.00"

    # Now add active budget
    budget = Budget(
        company_id=company.id,
        name="FY26 Plan",
        fiscal_year=2026,
        period_type="monthly",
        currency="EGP",
        status="active",
    )
    db_session.add(budget)
    db_session.flush()
    db_session.add_all(
        [
            BudgetLine(
                company_id=company.id,
                budget_id=budget.id,
                department_id=dept_sales.id,
                line_type="revenue",
                period_start=date(2026, 2, 1),
                period_end=date(2026, 2, 28),
                planned_amount=Decimal("100000.00"),
            ),
            BudgetLine(
                company_id=company.id,
                budget_id=budget.id,
                department_id=dept_eng.id,
                line_type="expense",
                period_start=date(2026, 2, 1),
                period_end=date(2026, 2, 28),
                planned_amount=Decimal("50000.00"),
            ),
        ]
    )
    db_session.commit()

    bva = FinancialAnalyticsService.get_budget_vs_actual(
        db_session, company, date(2026, 2, 1), date(2026, 2, 28), "EGP"
    )
    assert bva.has_budget is True
    # Revenue: Actual 120k - Budget 100k = +20k (+20.00%)
    assert bva.revenue_variance == "20000.00"
    assert bva.revenue_variance_pct == "20.00"
    # Expenses: Actual 45k - Budget 50k = -5k (-10.00%, favorable!)
    assert bva.expense_variance == "-5000.00"
    assert bva.expense_variance_pct == "-10.00"
    # Profit: Actual 75k - Budget 50k = +25k (+50.00%)
    assert bva.budgeted_profit == "50000.00"
    assert bva.actual_profit == "75000.00"
    assert bva.profit_variance == "25000.00"
    assert bva.profit_variance_pct == "50.00"

    eng_row = next(r for r in bva.by_department if r.name == "Engineering")
    assert eng_row.status == "favorable"


def test_cash_flow_is_strictly_derived_from_cash_entries_not_revenue(db_session: Session):
    _, company, _ = create_user_and_company(db_session, "cf@example.com", "CashFlow Corp", "EGP")

    cash_acct = Account(
        company_id=company.id,
        code="1010",
        name="Operating Bank",
        account_type="asset",
        sub_type="cash",
        currency="EGP",
        opening_balance=Decimal("100000.00"),
    )
    db_session.add(cash_acct)
    db_session.flush()

    # Recognized revenue that is UNPAID must NOT inflate cash inflows!
    db_session.add(
        Transaction(
            company_id=company.id,
            transaction_date=date(2026, 3, 5),
            type="revenue",
            description="Unpaid Enterprise Invoice",
            amount=Decimal("80000.00"),
            outstanding_amount=Decimal("80000.00"),
            currency="EGP",
            status="posted",
            payment_status="unpaid",
        )
    )

    # Prior period cash entry (before March 1) affects Opening Balance on March 1
    db_session.add(
        CashFlowEntry(
            company_id=company.id,
            entry_date=date(2026, 2, 20),
            direction="inflow",
            amount=Decimal("25000.00"),
            currency="EGP",
            category="operating",
            description="Feb receipt",
            account_id=cash_acct.id,
            status="posted",
        )
    )

    # March actual cash movements
    db_session.add_all(
        [
            CashFlowEntry(
                company_id=company.id,
                entry_date=date(2026, 3, 10),
                direction="inflow",
                amount=Decimal("30000.00"),
                currency="EGP",
                category="operating",
                description="Partial customer collection",
                account_id=cash_acct.id,
                status="posted",
            ),
            CashFlowEntry(
                company_id=company.id,
                entry_date=date(2026, 3, 20),
                direction="outflow",
                amount=Decimal("12000.00"),
                currency="EGP",
                category="operating",
                description="Payroll disbursement",
                account_id=cash_acct.id,
                status="posted",
            ),
        ]
    )
    db_session.commit()

    cf = FinancialAnalyticsService.get_cash_flow_analytics(
        db_session, company, date(2026, 3, 1), date(2026, 3, 31), "EGP"
    )

    # Opening on March 1 = 100,000 + 25,000 = 125,000.00
    assert cf.opening_balance == "125000.00"
    # Inflows strictly 30,000 (NOT 80,000 unpaid revenue!)
    assert cf.cash_inflows == "30000.00"
    assert cf.cash_outflows == "12000.00"
    assert cf.net_cash_flow == "18000.00"
    # Closing = 125,000 + 18,000 = 143,000.00
    assert cf.closing_balance == "143000.00"
    assert cf.recognized_revenue_in_period == "80000.00"
