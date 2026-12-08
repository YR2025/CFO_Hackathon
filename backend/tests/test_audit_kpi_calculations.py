"""
SmartLedger Financial Accuracy Audit — KPI Unit Tests.

Independently verifies every KPI calculation against the manually computed
Golden Dataset expected-results oracle (expected_results.json) using Python Decimal.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy.orm import Session

from app.models import Budget, BudgetLine, Transaction
from app.services.analytics import FinancialAnalyticsService
from app.services.reports import build_report
from tests.conftest import create_user_and_company
from tests.golden_helpers import load_expected_results, seed_golden_company


def _calc_growth_pct(prev: Decimal, curr: Decimal) -> Decimal | None:
    if prev == Decimal("0.00"):
        return None
    return (((curr - prev) / prev) * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def test_golden_revenue_expenses_operating_net_profit_and_margin_h1_egp(db_session: Session):
    ctx = seed_golden_company(db_session, email="kpi1@audit.test")
    expected = load_expected_results()["periods"]["2026_H1_EGP"]

    ov = FinancialAnalyticsService.get_overview(
        db_session, ctx["company"], date(2026, 1, 1), date(2026, 6, 30), "EGP"
    )

    assert Decimal(ov.total_revenue) == Decimal(expected["total_revenue"])
    assert Decimal(ov.operating_revenue) == Decimal(expected["operating_revenue"])
    assert Decimal(ov.non_operating_revenue) == Decimal(expected["non_operating_revenue"])
    assert Decimal(ov.operating_revenue) + Decimal(ov.non_operating_revenue) == Decimal(ov.total_revenue)

    assert Decimal(ov.total_expenses) == Decimal(expected["total_expenses"])
    assert Decimal(ov.operating_expenses) == Decimal(expected["operating_expenses"])
    assert Decimal(ov.non_operating_expenses) == Decimal(expected["non_operating_expenses"])
    assert Decimal(ov.operating_expenses) + Decimal(ov.non_operating_expenses) == Decimal(ov.total_expenses)

    assert Decimal(ov.operating_profit) == Decimal(expected["operating_profit"])
    assert Decimal(ov.operating_margin_pct) == Decimal(expected["operating_margin_pct"])
    assert Decimal(ov.net_non_operating) == Decimal(expected["net_non_operating"])
    assert Decimal(ov.net_profit) == Decimal(expected["net_profit"])
    assert Decimal(ov.profit_margin_pct) == Decimal(expected["profit_margin_pct"])

    # Adjustments reconciled separately
    assert Decimal(ov.total_adjustments) == Decimal(expected["total_adjustments"])
    assert ov.adjustments_count == expected["adjustments_count"]

    # Department expense breakdown sums exactly to total_expenses
    dept_map = {d.name: d for d in ov.expense_by_department}
    assert sum((Decimal(d.amount) for d in ov.expense_by_department), Decimal("0.00")) == Decimal(
        expected["total_expenses"]
    )
    for dept_name, exp_dept in expected["expense_by_department"].items():
        assert dept_map[dept_name].amount == exp_dept["amount"]
        assert dept_map[dept_name].share_pct == exp_dept["share_pct"]
        assert dept_map[dept_name].transaction_count == exp_dept["count"]


def test_golden_quarterly_kpis_and_derived_revenue_expense_growth(db_session: Session):
    ctx = seed_golden_company(db_session, email="kpi2@audit.test")
    exp_all = load_expected_results()
    exp_q1 = exp_all["periods"]["2026_Q1_EGP"]
    exp_q2 = exp_all["periods"]["2026_Q2_EGP"]
    exp_growth = exp_all["derived_growth"]

    q1 = FinancialAnalyticsService.get_overview(
        db_session, ctx["company"], date(2026, 1, 1), date(2026, 3, 31), "EGP"
    )
    q2 = FinancialAnalyticsService.get_overview(
        db_session, ctx["company"], date(2026, 4, 1), date(2026, 6, 30), "EGP"
    )

    assert q1.total_revenue == exp_q1["total_revenue"]
    assert q1.total_expenses == exp_q1["total_expenses"]
    assert q1.operating_profit == exp_q1["operating_profit"]
    assert q1.net_non_operating == exp_q1["net_non_operating"]
    assert q1.net_profit == exp_q1["net_profit"]
    assert q1.profit_margin_pct == exp_q1["profit_margin_pct"]

    assert q2.total_revenue == exp_q2["total_revenue"]
    assert q2.total_expenses == exp_q2["total_expenses"]
    assert q2.operating_profit == exp_q2["operating_profit"]
    assert q2.net_non_operating == exp_q2["net_non_operating"]
    assert q2.net_profit == exp_q2["net_profit"]
    assert q2.profit_margin_pct == exp_q2["profit_margin_pct"]

    # QoQ Revenue Growth & Expense Growth derived independently from quarterly totals
    qoq_rev_growth = _calc_growth_pct(Decimal(q1.total_revenue), Decimal(q2.total_revenue))
    qoq_exp_growth = _calc_growth_pct(Decimal(q1.total_expenses), Decimal(q2.total_expenses))
    assert f"{qoq_rev_growth:.2f}" == exp_growth["q1_to_q2_2026_egp"]["revenue_growth_pct"]
    assert f"{qoq_exp_growth:.2f}" == exp_growth["q1_to_q2_2026_egp"]["expense_growth_pct"]

    # MoM Growth (Jan -> Feb 2026) derived from monthly time series
    jan, feb = q1.revenue_vs_expenses[0], q1.revenue_vs_expenses[1]
    assert jan.period == "2026-01" and feb.period == "2026-02"
    mom_rev = _calc_growth_pct(Decimal(jan.revenue), Decimal(feb.revenue))
    mom_exp = _calc_growth_pct(Decimal(jan.expenses), Decimal(feb.expenses))
    assert f"{mom_rev:.2f}" == exp_growth["jan_to_feb_2026_egp"]["revenue_growth_pct"]
    assert f"{mom_exp:.2f}" == exp_growth["jan_to_feb_2026_egp"]["expense_growth_pct"]


def test_audit_explicit_revenue_and_expense_growth_kpi_fields_present(db_session: Session):
    """
    Strict audit check: verifies whether SmartLedger exposes first-class
    revenue_growth_pct / expense_growth_pct KPIs on OverviewResponse.
    """
    ctx = seed_golden_company(db_session, email="kpi_growth_audit@audit.test")
    ov = FinancialAnalyticsService.get_overview(
        db_session, ctx["company"], date(2026, 4, 1), date(2026, 6, 30), "EGP"
    )
    payload = ov.model_dump()
    assert "revenue_growth_pct" in payload, (
        "AUDIT FINDING: OverviewResponse does not implement a dedicated revenue_growth_pct KPI field."
    )
    assert "expense_growth_pct" in payload, (
        "AUDIT FINDING: OverviewResponse does not implement a dedicated expense_growth_pct KPI field."
    )


def test_golden_budget_variance_calculations_and_zero_budget_handling(db_session: Session):
    ctx = seed_golden_company(db_session, email="kpi3@audit.test", include_budget=True)
    exp_q1_bva = load_expected_results()["periods"]["2026_Q1_EGP"]["budget_vs_actual"]
    exp_h1_bva = load_expected_results()["periods"]["2026_H1_EGP"]["budget_vs_actual"]

    q1_bva = FinancialAnalyticsService.get_budget_vs_actual(
        db_session, ctx["company"], date(2026, 1, 1), date(2026, 3, 31), "EGP"
    )
    assert q1_bva.has_budget is True
    for field, val in exp_q1_bva.items():
        assert getattr(q1_bva, field) == val, f"Q1 BvA mismatch on {field}"

    h1_bva = FinancialAnalyticsService.get_budget_vs_actual(
        db_session, ctx["company"], date(2026, 1, 1), date(2026, 6, 30), "EGP"
    )
    assert h1_bva.has_budget is True
    for field, val in exp_h1_bva.items():
        assert getattr(h1_bva, field) == val, f"H1 BvA mismatch on {field}"

    # Month with zero budget (2026-06) must return None for variance_pct (no ZeroDivisionError)
    june = next(m for m in h1_bva.monthly_comparison if m.period == "2026-06")
    assert june.has_budget_for_period is False
    assert june.budgeted_revenue == "0.00"
    assert june.actual_revenue == "100.01"
    assert june.revenue_variance_pct is None
    assert june.budgeted_expenses == "0.00"
    assert june.actual_expenses == "3200.00"
    assert june.expense_variance_pct is None

    # Unbudgeted category (Tax Provision) must be flagged status='no_budget'
    tax_cat = next(c for c in h1_bva.by_category if c.name == "Tax Provision")
    assert tax_cat.status == "no_budget"
    assert tax_cat.variance_pct is None


def test_audit_budget_overlap_proration_for_quarterly_budget_line(db_session: Session):
    """
    Strict audit check: if a quarterly BudgetLine spans 2026-01-01..2026-03-31 (90 days, EGP 90,000),
    querying January only (2026-01-01..2026-01-31) should not assign the entire quarterly 90,000
    without pro-rating or warning.
    """
    _, company, _ = create_user_and_company(db_session, "bva_overlap@audit.test", "Overlap Corp", "EGP")
    budget = Budget(
        company_id=company.id,
        name="Q1 Quarterly Plan",
        fiscal_year=2026,
        period_type="quarterly",
        currency="EGP",
        status="active",
    )
    db_session.add(budget)
    db_session.flush()
    db_session.add(
        BudgetLine(
            company_id=company.id,
            budget_id=budget.id,
            line_type="revenue",
            period_start=date(2026, 1, 1),
            period_end=date(2026, 3, 31),
            planned_amount=Decimal("90000.00"),
        )
    )
    db_session.commit()

    jan_bva = FinancialAnalyticsService.get_budget_vs_actual(
        db_session, company, date(2026, 1, 1), date(2026, 1, 31), "EGP"
    )
    # 31 of 90 days prorated would be 31,000.00, NOT the full quarter 90,000.00
    assert Decimal(jan_bva.budgeted_revenue) < Decimal("90000.00"), (
        f"AUDIT FINDING: Quarterly budget line (2026-01-01..2026-03-31, 90,000.00) was counted "
        f"at 100% ({jan_bva.budgeted_revenue}) for a 1-month query (2026-01-01..2026-01-31) without pro-rating."
    )


def test_golden_cash_flow_opening_inflows_outflows_and_closing_balance(db_session: Session):
    ctx = seed_golden_company(
        db_session,
        email="kpi4@audit.test",
        include_cash_account_opening=True,
        include_standalone_cash_flow=True,
    )
    exp_combined = load_expected_results()["periods"]["2026_H1_EGP"]["combined_cash_flow"]

    cf = FinancialAnalyticsService.get_cash_flow_analytics(
        db_session, ctx["company"], date(2026, 1, 1), date(2026, 6, 30), "EGP"
    )
    ov = FinancialAnalyticsService.get_overview(
        db_session, ctx["company"], date(2026, 1, 1), date(2026, 6, 30), "EGP"
    )

    assert cf.opening_balance == exp_combined["opening_balance"]
    assert cf.cash_inflows == exp_combined["cash_inflows"]
    assert cf.cash_outflows == exp_combined["cash_outflows"]
    assert cf.net_cash_flow == exp_combined["net_cash_flow"]
    assert cf.closing_balance == exp_combined["closing_balance"]
    assert ov.cash_balance == cf.closing_balance

    # Running balance in monthly trend must end on exact closing_balance
    assert cf.trend[-1].ending_balance == cf.closing_balance
    assert Decimal(cf.opening_balance) + sum(
        (Decimal(p.net_cash_flow) for p in cf.trend), Decimal("0.00")
    ) == Decimal(cf.closing_balance)


def test_golden_accounts_receivable_and_payable_cumulative_vs_period_scope(db_session: Session):
    ctx = seed_golden_company(db_session, email="kpi5@audit.test")
    periods = load_expected_results()["periods"]

    # Check AR & AP cumulative snapshots across 2025-12-31, 2026-03-31, 2026-06-30
    for key, s_str, e_str in [
        ("2025_FY_EGP", "2025-01-01", "2025-12-31"),
        ("2026_Q1_EGP", "2026-01-01", "2026-03-31"),
        ("2026_Q2_EGP", "2026-04-01", "2026-06-30"),
        ("2026_H1_EGP", "2026-01-01", "2026-06-30"),
    ]:
        ov = FinancialAnalyticsService.get_overview(
            db_session, ctx["company"], date.fromisoformat(s_str), date.fromisoformat(e_str), "EGP"
        )
        assert ov.accounts_receivable == periods[key]["accounts_receivable_as_of_end"], f"AR mismatch in {key}"
        assert ov.accounts_payable == periods[key]["accounts_payable_as_of_end"], f"AP mismatch in {key}"

    # Verify Revenue & Expense Analytics endpoints compute period-scoped receivables/payables
    rev_h1 = FinancialAnalyticsService.get_revenue_analytics(
        db_session, ctx["company"], date(2026, 1, 1), date(2026, 6, 30), "EGP"
    )
    exp_h1 = FinancialAnalyticsService.get_expense_analytics(
        db_session, ctx["company"], date(2026, 1, 1), date(2026, 6, 30), "EGP"
    )
    assert rev_h1.outstanding_receivables == periods["2026_H1_EGP"]["period_only_uncollected_receivables"]
    assert exp_h1.outstanding_payables == periods["2026_H1_EGP"]["period_only_outstanding_payables"]


def test_golden_pnl_waterfall_exact_structure_and_totals(db_session: Session):
    ctx = seed_golden_company(db_session, email="kpi6@audit.test")
    expected = load_expected_results()["periods"]["2026_H1_EGP"]

    pnl = build_report(db_session, ctx["company"], "profit_and_loss", date(2026, 1, 1), date(2026, 6, 30), "EGP")
    labels = [line.label for line in pnl.lines]
    assert labels == expected["pnl_waterfall_labels"]

    assert pnl.summary["operating_revenue"] == expected["operating_revenue"]
    assert pnl.summary["non_operating_revenue"] == expected["non_operating_revenue"]
    assert pnl.summary["total_revenue"] == expected["total_revenue"]
    assert pnl.summary["operating_expenses"] == expected["operating_expenses"]
    assert pnl.summary["non_operating_expenses"] == expected["non_operating_expenses"]
    assert pnl.summary["operating_profit"] == expected["operating_profit"]
    assert pnl.summary["net_non_operating"] == expected["net_non_operating"]
    assert pnl.summary["net_profit"] == expected["net_profit"]
    assert pnl.summary["total_adjustments"] == expected["total_adjustments"]
    assert pnl.summary["adjustments_count"] == expected["adjustments_count"]


def test_zero_revenue_and_negative_profit_margin_behavior(db_session: Session):
    _, company, _ = create_user_and_company(db_session, "neg@audit.test", "Loss Co", "EGP")
    db_session.add_all(
        [
            Transaction(
                company_id=company.id,
                transaction_date=date(2026, 1, 10),
                type="expense",
                description="Setup legal fee",
                amount=Decimal("4000.00"),
                currency="EGP",
                status="posted",
                payment_status="paid",
                operating_classification="operating",
            ),
            # Month 2 has small revenue < expense -> negative margin
            Transaction(
                company_id=company.id,
                transaction_date=date(2026, 2, 10),
                type="revenue",
                description="Pilot invoice",
                amount=Decimal("1000.00"),
                currency="EGP",
                status="posted",
                payment_status="paid",
                operating_classification="operating",
            ),
            Transaction(
                company_id=company.id,
                transaction_date=date(2026, 2, 15),
                type="expense",
                description="Pilot cost",
                amount=Decimal("2500.00"),
                currency="EGP",
                status="posted",
                payment_status="paid",
                operating_classification="operating",
            ),
        ]
    )
    db_session.commit()

    jan = FinancialAnalyticsService.get_overview(db_session, company, date(2026, 1, 1), date(2026, 1, 31), "EGP")
    assert jan.total_revenue == "0.00"
    assert jan.operating_profit == "-4000.00"
    assert jan.net_profit == "-4000.00"
    assert jan.operating_margin_pct is None
    assert jan.profit_margin_pct is None

    feb = FinancialAnalyticsService.get_overview(db_session, company, date(2026, 2, 1), date(2026, 2, 28), "EGP")
    assert feb.net_profit == "-1500.00"
    assert feb.profit_margin_pct == "-150.00"
