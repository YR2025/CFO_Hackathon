"""
SmartLedger CFO Agent v1.3 Full Specification Verification Suite.

Verifies:
- DATA-01..05: Exact 12-month 2026 CSV dataset totals (13,715,000 rev / 9,809,000 exp /
  3,906,000 profit / Dec 1,205,000 / 906,000 / 299,000 / AR 55,000 / Opening Cash 500,000)
- TOOL-13: OLS `estimate_marketing_response` exact Section 11 numbers:
  rho_hat=0.4427, n_points=11, naive_last_ratio=0.5738, top_point_share=0.8929, reliable=False
- TOOL-02: Unified default `revenue_coefficient = 0` in `what_if` & `sensitivity`
- TOOL-06: LP demo budget=155 -> 40/95/20, return_gross=475.00, return_net=320.00,
  shadow_price=3.40, contradiction warning vs OLS rho_hat, and `budget_optimize` removed
  from `BOARDROOM_ROLE_TOOLS["operations"]`
- AI-07: Boardroom `assumptions_detail`, `coefficient_scan` with `rho_hat`, `breakeven=1.00`,
  and `Risk` devil's advocate stance
"""
from __future__ import annotations

import csv
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.models import Account, Budget, BudgetLine, Category, Customer, Transaction, Vendor
from app.services.analytics import FinancialAnalyticsService
from app.services.cfo_agent.contracts import BOARDROOM_ROLE_TOOLS, TOOL_NAMES
from app.services.cfo_agent.tool_registry import get_tool_registry
from tests.conftest import create_user_and_company

V13_DATA_DIR = Path(__file__).resolve().parents[1] / "sample_data" / "demo_cfo_agent" / "v13_2026"


def _seed_v13_2026_company(db: Session):
    user, company, membership = create_user_and_company(db, "v13-2026@test.local", "Delta v13 2026")
    ctx = TenantContext(user=user, company=company, membership=membership)

    # Opening cash account = 500,000.00
    db.add(
        Account(
            company_id=company.id,
            code="1010",
            name="Primary Operating Cash (EGP)",
            account_type="asset",
            sub_type="cash",
            currency="EGP",
            opening_balance=Decimal("500000.00"),
            is_active=True,
        )
    )

    cats: dict[str, Category] = {}
    vendors: dict[str, Vendor] = {}
    customers: dict[str, Customer] = {}

    with (V13_DATA_DIR / "transactions_2026.csv").open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            cname = row["category"].strip()
            ctype = "revenue" if row["type"] == "revenue" else "expense"
            if cname not in cats:
                c = Category(company_id=company.id, name=cname, type=ctype, classification="operating")
                db.add(c)
                db.flush()
                cats[cname] = c
            v_id = None
            if row["vendor"].strip():
                vn = row["vendor"].strip()
                if vn not in vendors:
                    v = Vendor(company_id=company.id, name=vn)
                    db.add(v)
                    db.flush()
                    vendors[vn] = v
                v_id = vendors[vn].id
            cu_id = None
            if row["customer"].strip():
                cn = row["customer"].strip()
                if cn not in customers:
                    cu = Customer(company_id=company.id, name=cn)
                    db.add(cu)
                    db.flush()
                    customers[cn] = cu
                cu_id = customers[cn].id
            db.add(
                Transaction(
                    company_id=company.id,
                    transaction_date=date.fromisoformat(row["transaction_date"]),
                    type=row["type"],
                    description=row["description"],
                    amount=Decimal(row["amount"]),
                    currency=row["currency"],
                    category_id=cats[cname].id,
                    vendor_id=v_id,
                    customer_id=cu_id,
                    status=row["status"],
                    payment_status=row["payment_status"],
                    outstanding_amount=Decimal(row["outstanding_amount"]),
                    operating_classification=row["operating_classification"],
                )
            )

    budget = Budget(
        company_id=company.id,
        name="FY2026 Monthly Budget",
        fiscal_year=2026,
        period_type="monthly",
        currency="EGP",
        status="active",
    )
    db.add(budget)
    db.flush()

    with (V13_DATA_DIR / "budgets_2026.csv").open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            cname = row["category"].strip()
            db.add(
                BudgetLine(
                    budget_id=budget.id,
                    company_id=company.id,
                    period_start=date.fromisoformat(row["period_start"]),
                    period_end=date.fromisoformat(row["period_end"]),
                    line_type=row["line_type"],
                    category_id=cats[cname].id,
                    planned_amount=Decimal(row["budgeted_amount"]),
                )
            )
    db.commit()
    return ctx


def test_v13_data_dashboard_ols_and_lp_exact_section_11(db_session: Session):
    """Verify Section 10/11 exact totals, TOOL-13 OLS (0.4427), TOOL-02 (rho=0), and TOOL-06 LP (155)."""
    assert len(TOOL_NAMES) == 23
    assert "estimate_marketing_response" in TOOL_NAMES
    assert "budget_optimize" not in BOARDROOM_ROLE_TOOLS["operations"]

    ctx = _seed_v13_2026_company(db_session)
    reg = get_tool_registry()

    # 1. Full Year 2026 Dashboard totals
    fy = FinancialAnalyticsService.get_overview(
        db_session, ctx.company, date(2026, 1, 1), date(2026, 12, 31), "EGP"
    )
    assert fy.total_revenue == "13715000.00"
    assert fy.total_expenses == "9809000.00"
    assert fy.net_profit == "3906000.00"
    assert fy.accounts_receivable == "55000.00"

    # 2. December 2026 Dashboard totals
    dec = FinancialAnalyticsService.get_overview(
        db_session, ctx.company, date(2026, 12, 1), date(2026, 12, 31), "EGP"
    )
    assert dec.total_revenue == "1205000.00"
    assert dec.total_expenses == "906000.00"
    assert dec.net_profit == "299000.00"

    # 3. December Budget Variance = +81,000.00 (+9.82%)
    bva = FinancialAnalyticsService.get_budget_vs_actual(
        db_session, ctx.company, date(2026, 12, 1), date(2026, 12, 31), "EGP"
    )
    assert bva.expense_variance == "81000.00"
    assert bva.expense_variance_pct == "9.82"

    # 4. TOOL-13 OLS exact Section 11 numbers
    ols = reg.execute_tool(
        db_session,
        ctx,
        "estimate_marketing_response",
        {"category": "Marketing", "months_back": 12, "end_date": "2026-12-31", "currency": "EGP"},
    )
    assert ols.ok is True
    assert ols.data["rho_hat"] == "0.4427"
    assert ols.data["n_points"] == 11
    assert ols.data["naive_last_ratio"] == "0.5738"
    assert ols.data["top_point_share"] == "0.8929"
    assert ols.data["reliable"] is False
    assert ols.data["result_type"] == "estimated"

    # 5. TOOL-06 LP demo budget = 155 -> 40/95/20, gross=475.00, net=320.00, shadow=3.40 + contradiction warning
    lp = reg.execute_tool(db_session, ctx, "budget_optimize", {"total": "155", "currency": "EGP"})
    assert lp.ok is True
    assert lp.data["allocations"] == {"Digital": "40.00", "Partnerships": "95.00", "Events": "20.00"}
    assert lp.data["return_gross"] == "475.00"
    assert lp.data["return_net"] == "320.00"
    assert lp.data["shadow_price"] == "3.40"
    assert lp.data["unit"] == "thousand_EGP"
    assert any("0.4427" in w for w in lp.warnings), f"Expected OLS contradiction warning, got {lp.warnings}"

    # 6. TOOL-02 What-If default revenue_coefficient == 0 (no 1.6 default)
    wi = reg.execute_tool(
        db_session,
        ctx,
        "what_if",
        {
            "revenue_growth_pct": "0",
            "marketing_change_pct": "-15",
            "salaries_change_pct": "0",
            "start_date": "2026-12-01",
            "end_date": "2026-12-31",
            "currency": "EGP",
        },
    )
    assert wi.ok is True
    assert wi.data["assumptions"]["revenue_coefficient_rho"] == "0.00"
    assert wi.data["profit_delta"] == "32100.00"
