from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models import Category, Department, Transaction
from app.services.analytics import FinancialAnalyticsService
from app.services.reports import build_report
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
    assert ov.non_operating_revenue == "100.00"
    # Total Expenses = 900.30 + 200.00 = 1100.30
    assert ov.total_expenses == "1100.30"
    assert ov.operating_expenses == "900.30"
    assert ov.non_operating_expenses == "200.00"
    assert ov.net_non_operating == "-100.00"
    # Operating Profit = 3000.30 - 900.30 = 2100.00 (excludes non-operating interest income & debt interest)
    assert ov.operating_profit == "2100.00"
    # Net Profit = 2100.00 + 100.00 - 200.00 = 2000.00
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


def test_pnl_waterfall_non_operating_income_and_adjustments(db_session: Session):
    _, company, _ = create_user_and_company(db_session, "pnl@example.com", "Waterfall Corp", "EGP")

    cat_sales = Category(company_id=company.id, name="Product Sales", type="revenue", classification="operating")
    cat_other_inc = Category(company_id=company.id, name="Other Income", type="revenue", classification="non_operating")
    cat_cogs = Category(company_id=company.id, name="COGS", type="expense", classification="operating")
    cat_fin_fee = Category(company_id=company.id, name="Bank Fees", type="expense", classification="non_operating")
    db_session.add_all([cat_sales, cat_other_inc, cat_cogs, cat_fin_fee])
    db_session.flush()

    db_session.add_all(
        [
            Transaction(
                company_id=company.id,
                transaction_date=date(2026, 5, 5),
                type="revenue",
                description="Core product sale",
                amount=Decimal("100000.00"),
                currency="EGP",
                category_id=cat_sales.id,
                status="posted",
                payment_status="paid",
                operating_classification="operating",
            ),
            Transaction(
                company_id=company.id,
                transaction_date=date(2026, 5, 10),
                type="revenue",
                description="Bank interest earned",
                amount=Decimal("12000.00"),
                currency="EGP",
                category_id=cat_other_inc.id,
                status="posted",
                payment_status="paid",
                operating_classification="non_operating",
            ),
            Transaction(
                company_id=company.id,
                transaction_date=date(2026, 5, 12),
                type="expense",
                description="Inventory purchase",
                amount=Decimal("60000.00"),
                currency="EGP",
                category_id=cat_cogs.id,
                status="posted",
                payment_status="paid",
                operating_classification="operating",
            ),
            Transaction(
                company_id=company.id,
                transaction_date=date(2026, 5, 15),
                type="expense",
                description="Loan interest",
                amount=Decimal("4500.00"),
                currency="EGP",
                category_id=cat_fin_fee.id,
                status="posted",
                payment_status="paid",
                operating_classification="non_operating",
            ),
            # Posted adjustments (category preserved in raw_metadata, matching CSV imports)
            Transaction(
                company_id=company.id,
                transaction_date=date(2026, 5, 18),
                type="adjustment",
                description="Sales return 1",
                amount=Decimal("3000.50"),
                currency="EGP",
                status="posted",
                payment_status="paid",
                operating_classification="operating",
                raw_metadata={"category": "Sales Adjustments"},
            ),
            Transaction(
                company_id=company.id,
                transaction_date=date(2026, 5, 20),
                type="adjustment",
                description="Sales return 2",
                amount=Decimal("1500.25"),
                currency="EGP",
                status="posted",
                payment_status="paid",
                operating_classification="operating",
                raw_metadata={"category": "Sales Adjustments"},
            ),
            Transaction(
                company_id=company.id,
                transaction_date=date(2026, 5, 22),
                type="adjustment",
                description="Accounting recon",
                amount=Decimal("900.00"),
                currency="EGP",
                status="posted",
                payment_status="paid",
                operating_classification="non_operating",
                raw_metadata={"category": "Accounting Adjustments"},
            ),
            # Excluded adjustments: draft, out-of-range, and different currency
            Transaction(
                company_id=company.id,
                transaction_date=date(2026, 5, 25),
                type="adjustment",
                description="Draft adjustment",
                amount=Decimal("5000.00"),
                currency="EGP",
                status="draft",
                payment_status="unpaid",
                operating_classification="operating",
                raw_metadata={"category": "Sales Adjustments"},
            ),
            Transaction(
                company_id=company.id,
                transaction_date=date(2025, 12, 15),
                type="adjustment",
                description="Prior year adjustment",
                amount=Decimal("4000.00"),
                currency="EGP",
                status="posted",
                payment_status="paid",
                operating_classification="operating",
                raw_metadata={"category": "Inventory Adjustments"},
            ),
            Transaction(
                company_id=company.id,
                transaction_date=date(2026, 5, 26),
                type="adjustment",
                description="USD adjustment",
                amount=Decimal("2000.00"),
                currency="USD",
                status="posted",
                payment_status="paid",
                operating_classification="operating",
                raw_metadata={"category": "Sales Adjustments"},
            ),
        ]
    )
    db_session.commit()

    ov = FinancialAnalyticsService.get_overview(db_session, company, date(2026, 5, 1), date(2026, 5, 31), "EGP")
    report = build_report(db_session, company, "profit_and_loss", date(2026, 5, 1), date(2026, 5, 31), "EGP")

    # Overview KPIs: Op Profit = 40,000; Net Non-Op = +7,500; Net Profit = 47,500; Total Rev = 112,000
    assert ov.total_revenue == "112000.00"
    assert ov.operating_revenue == "100000.00"
    assert ov.non_operating_revenue == "12000.00"
    assert ov.operating_expenses == "60000.00"
    assert ov.non_operating_expenses == "4500.00"
    assert ov.net_non_operating == "7500.00"
    assert ov.operating_profit == "40000.00"
    assert ov.net_profit == "47500.00"
    assert ov.total_adjustments == "5400.75"
    assert ov.adjustments_count == 3

    # P&L summary must match Overview exactly
    assert report.summary["operating_revenue"] == "100000.00"
    assert report.summary["non_operating_revenue"] == "12000.00"
    assert report.summary["total_revenue"] == "112000.00"
    assert report.summary["operating_expenses"] == "60000.00"
    assert report.summary["non_operating_expenses"] == "4500.00"
    assert report.summary["operating_profit"] == "40000.00"
    assert report.summary["net_non_operating"] == "7500.00"
    assert report.summary["net_profit"] == "47500.00"
    assert report.summary["total_adjustments"] == "5400.75"
    assert report.summary["adjustments_count"] == 3

    # Verify strict waterfall ordering
    section_labels = [(line.section, line.label, line.amount, line.notes) for line in report.lines]
    labels_only = [line.label for line in report.lines]
    assert labels_only == [
        "Product Sales",
        "Total Operating Revenue",
        "COGS",
        "Total Operating Expenses",
        "Operating Profit",
        "Other Income",
        "Total Non-Operating Income",
        "Bank Fees",
        "Total Non-Operating Expenses",
        "Net Profit",
        "Sales Adjustments",
        "Accounting Adjustments",
        "Total Adjustments",
    ]

    # Verify Non-Operating Income is in its own section (NOT in Operating Revenue)
    other_inc_line = next(l for l in report.lines if l.label == "Other Income")
    assert other_inc_line.section == "Non-Operating Income"
    assert other_inc_line.amount == "12000.00"

    # Verify Adjustments grouping, counts, and classification in notes
    sales_adj_line = next(l for l in report.lines if l.label == "Sales Adjustments")
    assert sales_adj_line.section == "Adjustments"
    assert sales_adj_line.amount == "4500.75"
    assert sales_adj_line.notes == "operating (2 txns)"

    acct_adj_line = next(l for l in report.lines if l.label == "Accounting Adjustments")
    assert acct_adj_line.section == "Adjustments"
    assert acct_adj_line.amount == "900.00"
    assert acct_adj_line.notes == "non_operating (1 txns)"

    total_adj_line = next(l for l in report.lines if l.label == "Total Adjustments")
    assert total_adj_line.amount == "5400.75"
    assert any("type='adjustment'" in note for note in report.methodology_notes)
    assert len(section_labels) == 13
