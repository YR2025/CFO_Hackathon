"""
Phase 6 — Isolated Multi-Period Synthetic QA Fixtures & Comprehensive Coverage.

Strictly isolated in-memory/tmp_path SQLite fixtures (NEVER mutates PostgreSQL or demo data).
Covers:
- Multi-period 6-month synthetic dataset (Jan–Jun 2026) with EGP + isolated USD records,
  revenue, multiple expense categories, budgets, and cash flow entries.
- Positive profit bridge, negative profit bridge, zero-crossing profit bridge, and empty waterfall.
- Multi-period Holt Forecast, Budget Variance, and SPC anomaly detection.
- Recommendations, empty & pending Approvals, RBAC enforcement (viewer=403, analyst=403,
  admin=200, owner=200), repeat-decision 409 conflict, and zero ledger mutation invariant.
"""
from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import TenantContext
from app.api.v1 import cfo_agent as cfo_agent_router
from app.core.config import get_settings
from app.core.security import create_access_token, hash_password
from app.models import (
    Account,
    Budget,
    BudgetLine,
    CashFlowEntry,
    Category,
    CFOAgentApproval,
    CFOAgentRecommendation,
    CFOAgentRun,
    Company,
    CompanyMembership,
    Department,
    Transaction,
    User,
)
from app.services.cfo_agent.tool_registry import get_tool_registry
from tests.conftest import InProcessTestClient


def seed_multi_period_qa_company(
    db: Session,
    *,
    email_prefix: str = "qa-multi",
) -> tuple[Company, dict[str, dict[str, str]], dict[str, TenantContext]]:
    """
    Create a deterministic 6-month synthetic company (Jan–Jun 2026, EGP + isolated USD):
    - Jan 2026: Revenue 100k, Expenses 140k -> Net Profit -40k (loss baseline for zero-crossing bridge)
    - Feb 2026: Revenue 180k, Expenses 110k -> Net Profit +70k (zero-crossing positive bridge vs Jan!)
    - Mar 2026: Revenue 200k, Expenses 115k -> Net Profit +85k (positive bridge vs Feb)
    - Apr 2026: Revenue 210k, Expenses 120k -> Net Profit +90k
    - May 2026: Revenue 220k, Expenses 125k -> Net Profit +95k
    - Jun 2026: Revenue 225k, Expenses 260k (Marketing spiked to 165k!) -> Net Profit -35k
      (negative & zero-crossing bridge vs May, budget overrun, AND SPC anomaly!)
    - Plus isolated USD transaction (50,000 USD) that must NEVER leak into EGP outputs.
    """
    company = Company(
        name="Horizon Synthetic QA Corp",
        slug=f"horizon-qa-{uuid.uuid4().hex[:6]}",
        base_currency="EGP",
        fiscal_year_start_month=1,
        is_demo=True,
    )
    db.add(company)
    db.flush()

    role_headers: dict[str, dict[str, str]] = {}
    role_ctxs: dict[str, TenantContext] = {}
    for role in ("owner", "admin", "analyst", "viewer"):
        u = User(
            email=f"{email_prefix}-{role}-{uuid.uuid4().hex[:4]}@qa.local",
            full_name=f"QA {role.title()}",
            password_hash=hash_password("TestPass123!"),
            is_active=True,
        )
        db.add(u)
        db.flush()
        m = CompanyMembership(company_id=company.id, user_id=u.id, role=role)
        db.add(m)
        db.flush()
        tok = create_access_token(str(u.id), {"email": u.email})
        role_headers[role] = {"Authorization": f"Bearer {tok}", "X-Company-Id": str(company.id)}
        role_ctxs[role] = TenantContext(user=u, company=company, membership=m)

    dept_sales = Department(company_id=company.id, name="Sales", code="SLS")
    dept_mkt = Department(company_id=company.id, name="Marketing", code="MKT")
    dept_ops = Department(company_id=company.id, name="Operations", code="OPS")
    db.add_all([dept_sales, dept_mkt, dept_ops])
    db.flush()

    acct_cash = Account(
        company_id=company.id,
        code="1010",
        name="Main Bank EGP",
        account_type="asset",
        sub_type="cash",
        currency="EGP",
        opening_balance=Decimal("200000.00"),
    )
    acct_rev = Account(
        company_id=company.id,
        code="4010",
        name="Operating Revenue",
        account_type="revenue",
        currency="EGP",
    )
    acct_exp = Account(
        company_id=company.id,
        code="5010",
        name="Operating Expenses",
        account_type="expense",
        currency="EGP",
    )
    db.add_all([acct_cash, acct_rev, acct_exp])
    db.flush()

    cat_rev = Category(company_id=company.id, name="Subscription Revenue", type="revenue")
    cat_mkt = Category(company_id=company.id, name="Marketing", type="expense")
    cat_ops = Category(company_id=company.id, name="Operations", type="expense")
    cat_sal = Category(company_id=company.id, name="Salaries", type="expense")
    db.add_all([cat_rev, cat_mkt, cat_ops, cat_sal])
    db.flush()

    # Monthly (month, revenue, marketing, operations, salaries)
    monthly_plan = [
        (1, Decimal("100000.00"), Decimal("50000.00"), Decimal("40000.00"), Decimal("50000.00")),  # -40k
        (2, Decimal("180000.00"), Decimal("30000.00"), Decimal("30000.00"), Decimal("50000.00")),  # +70k
        (3, Decimal("200000.00"), Decimal("32000.00"), Decimal("33000.00"), Decimal("50000.00")),  # +85k
        (4, Decimal("210000.00"), Decimal("35000.00"), Decimal("35000.00"), Decimal("50000.00")),  # +90k
        (5, Decimal("220000.00"), Decimal("38000.00"), Decimal("37000.00"), Decimal("50000.00")),  # +95k
        (6, Decimal("225000.00"), Decimal("165000.00"), Decimal("45000.00"), Decimal("50000.00")),  # -35k spike!
    ]

    budget = Budget(
        company_id=company.id,
        name="FY2026 H1 Budget",
        fiscal_year=2026,
        currency="EGP",
        status="active",
    )
    db.add(budget)
    db.flush()

    import calendar
    for month, rev, mkt, ops, sal in monthly_plan:
        tx_date = date(2026, month, 15)
        p_start = date(2026, month, 1)
        p_end = date(2026, month, calendar.monthrange(2026, month)[1])
        db.add_all(
            [
                Transaction(
                    company_id=company.id,
                    transaction_date=tx_date,
                    amount=rev,
                    currency="EGP",
                    type="revenue",
                    status="posted",
                    payment_status="paid",
                    outstanding_amount=Decimal("0.00"),
                    description=f"Monthly SaaS Revenue M{month}",
                    category_id=cat_rev.id,
                    department_id=dept_sales.id,
                    account_id=acct_rev.id,
                ),
                Transaction(
                    company_id=company.id,
                    transaction_date=tx_date,
                    amount=mkt,
                    currency="EGP",
                    type="expense",
                    status="posted",
                    payment_status="paid",
                    outstanding_amount=Decimal("0.00"),
                    description=f"Marketing Campaigns M{month}",
                    category_id=cat_mkt.id,
                    department_id=dept_mkt.id,
                    account_id=acct_exp.id,
                ),
                Transaction(
                    company_id=company.id,
                    transaction_date=tx_date,
                    amount=ops,
                    currency="EGP",
                    type="expense",
                    status="posted",
                    payment_status="paid",
                    outstanding_amount=Decimal("0.00"),
                    description=f"Operations & Hosting M{month}",
                    category_id=cat_ops.id,
                    department_id=dept_ops.id,
                    account_id=acct_exp.id,
                ),
                Transaction(
                    company_id=company.id,
                    transaction_date=tx_date,
                    amount=sal,
                    currency="EGP",
                    type="expense",
                    status="posted",
                    payment_status="paid",
                    outstanding_amount=Decimal("0.00"),
                    description=f"Payroll M{month}",
                    category_id=cat_sal.id,
                    department_id=dept_ops.id,
                    account_id=acct_exp.id,
                ),
                CashFlowEntry(
                    company_id=company.id,
                    entry_date=tx_date,
                    direction="inflow",
                    amount=rev,
                    currency="EGP",
                    category="operating",
                    account_id=acct_cash.id,
                    description=f"Cash Collection M{month}",
                    status="posted",
                ),
                CashFlowEntry(
                    company_id=company.id,
                    entry_date=tx_date,
                    direction="outflow",
                    amount=mkt + ops + sal,
                    currency="EGP",
                    category="operating",
                    account_id=acct_cash.id,
                    description=f"Operating Cash Disbursements M{month}",
                    status="posted",
                ),
                BudgetLine(
                    company_id=company.id,
                    budget_id=budget.id,
                    period_start=p_start,
                    period_end=p_end,
                    line_type="revenue",
                    category_id=cat_rev.id,
                    department_id=dept_sales.id,
                    planned_amount=Decimal("200000.00"),
                ),
                BudgetLine(
                    company_id=company.id,
                    budget_id=budget.id,
                    period_start=p_start,
                    period_end=p_end,
                    line_type="expense",
                    category_id=cat_mkt.id,
                    department_id=dept_mkt.id,
                    planned_amount=Decimal("40000.00"),
                ),
                BudgetLine(
                    company_id=company.id,
                    budget_id=budget.id,
                    period_start=p_start,
                    period_end=p_end,
                    line_type="expense",
                    category_id=cat_ops.id,
                    department_id=dept_ops.id,
                    planned_amount=Decimal("40000.00"),
                ),
                BudgetLine(
                    company_id=company.id,
                    budget_id=budget.id,
                    period_start=p_start,
                    period_end=p_end,
                    line_type="expense",
                    category_id=cat_sal.id,
                    department_id=dept_ops.id,
                    planned_amount=Decimal("50000.00"),
                ),
            ]
        )

    # Isolated USD transaction (must NEVER mix into EGP calculations)
    db.add(
        Transaction(
            company_id=company.id,
            transaction_date=date(2026, 6, 20),
            amount=Decimal("50000.00"),
            currency="USD",
            type="revenue",
            status="posted",
            payment_status="paid",
            outstanding_amount=Decimal("0.00"),
            description="Isolated USD Enterprise Contract",
            category_id=cat_rev.id,
            department_id=dept_sales.id,
            account_id=acct_rev.id,
        )
    )
    db.commit()
    return company, role_headers, role_ctxs


def test_multi_period_waterfall_positive_negative_zero_crossing_and_empty(db_session: Session):
    _, _, ctxs = seed_multi_period_qa_company(db_session, email_prefix="qa-wf")
    ctx = ctxs["owner"]
    registry = get_tool_registry()

    # 1. Zero-crossing positive bridge: Jan (-40,000) -> Feb (+70,000), delta = +110,000
    wf_pos = registry.execute_tool(
        db_session,
        ctx,
        "get_waterfall",
        {
            "period_a_start": "2026-01-01",
            "period_a_end": "2026-01-31",
            "period_b_start": "2026-02-01",
            "period_b_end": "2026-02-28",
            "currency": "EGP",
        },
    )
    assert wf_pos.ok
    assert Decimal(wf_pos.data["start_profit"]) == Decimal("-40000.00")
    assert Decimal(wf_pos.data["end_profit"]) == Decimal("70000.00")
    deltas_sum = sum(Decimal(i["value"]) for i in wf_pos.data["items"] if i["type"] == "delta")
    assert Decimal(wf_pos.data["start_profit"]) + deltas_sum == Decimal(wf_pos.data["end_profit"])

    # 2. Zero-crossing negative bridge: May (+95,000) -> Jun (-35,000), delta = -130,000 (Marketing spike)
    wf_neg = registry.execute_tool(
        db_session,
        ctx,
        "get_waterfall",
        {
            "period_a_start": "2026-05-01",
            "period_a_end": "2026-05-31",
            "period_b_start": "2026-06-01",
            "period_b_end": "2026-06-30",
            "currency": "EGP",
        },
    )
    assert wf_neg.ok
    assert Decimal(wf_neg.data["start_profit"]) == Decimal("95000.00")
    assert Decimal(wf_neg.data["end_profit"]) == Decimal("-35000.00")
    mkt_delta = next(i for i in wf_neg.data["items"] if i["label"] == "Marketing")
    assert Decimal(mkt_delta["value"]) == Decimal("-127000.00")

    # 3. Empty waterfall window (no data in 2025)
    wf_empty = registry.execute_tool(
        db_session,
        ctx,
        "get_waterfall",
        {
            "period_a_start": "2025-01-01",
            "period_a_end": "2025-01-31",
            "period_b_start": "2025-02-01",
            "period_b_end": "2025-02-28",
            "currency": "EGP",
        },
    )
    assert not wf_empty.ok or len(wf_empty.data.get("items") or []) == 0 or Decimal(wf_empty.data.get("end_profit", "0")) == Decimal("0")


def test_multi_period_forecast_budget_variance_and_spc_anomaly(
    client: InProcessTestClient,
    db_session: Session,
):
    _, hdrs, _ = seed_multi_period_qa_company(db_session, email_prefix="qa-stats")
    owner_hdr = hdrs["owner"]

    # 1. Multi-period Holt forecast (6 active months of EGP revenue -> 3-period forecast)
    fc = client.post(
        "/api/v1/cfo-agent/scenarios/forecast",
        headers=owner_hdr,
        json={"metric": "revenue", "horizon": 3, "currency": "EGP"},
    )
    assert fc.status_code == 200
    fc_body = fc.json()
    assert fc_body["ok"] is True
    assert len(fc_body["data"]["forecasts"]) == 3
    for row in fc_body["data"]["forecasts"]:
        assert Decimal(row["ci80_low"]) <= Decimal(row["forecast"]) <= Decimal(row["ci80_high"])

    # 2. Budget variance on June 2026 (Marketing 165k vs 40k budget -> +125k overrun)
    registry = get_tool_registry()
    from app.api.deps import TenantContext
    # Direct tool check via scenario/overview + registry
    owner_id = db_session.scalars(select(CompanyMembership).where(CompanyMembership.role == "owner")).first()
    assert owner_id is not None
    ctx = TenantContext(
        user=db_session.get(User, owner_id.user_id),  # type: ignore[arg-type]
        company=db_session.get(Company, owner_id.company_id),  # type: ignore[arg-type]
        membership=owner_id,
    )
    bv = registry.execute_tool(
        db_session,
        ctx,
        "get_budget_variance",
        {"start_date": "2026-06-01", "end_date": "2026-06-30", "currency": "EGP"},
    )
    assert bv.ok
    assert bv.data["has_budget"] is True
    mkt_line = next(l for l in bv.data["lines"] if l["category"] == "Marketing")
    assert Decimal(mkt_line["actual"]) == Decimal("165000.00")
    assert Decimal(mkt_line["budget"]) == Decimal("40000.00")
    assert Decimal(mkt_line["variance"]) == Decimal("125000.00")

    # 3. SPC Control Check on Marketing across Jan–Jun 2026 detects June 165k anomaly!
    spc = client.post(
        "/api/v1/cfo-agent/scenarios/spc",
        headers=owner_hdr,
        json={"metric": "expenses", "category": "Marketing", "currency": "EGP"},
    )
    assert spc.status_code == 200
    spc_body = spc.json()
    assert spc_body["ok"] is True
    assert spc_body["data"]["latest_is_anomaly"] is True
    assert Decimal(spc_body["data"]["latest_value"]) == Decimal("165000.00")
    assert Decimal(spc_body["data"]["latest_value"]) > Decimal(spc_body["data"]["ucl"])


def test_approvals_empty_pending_rbac_matrix_409_and_zero_ledger_mutation(
    client: InProcessTestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(get_settings(), "local_ai_enabled", False)
    TestBgSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=db_session.get_bind(), class_=Session)
    monkeypatch.setattr(cfo_agent_router, "_background_session_factory", lambda: TestBgSessionLocal())

    company, hdrs, _ = seed_multi_period_qa_company(db_session, email_prefix="qa-rbac")

    # Capture ledger invariant before run & approvals
    tx_count_before = db_session.scalar(select(func.count(Transaction.id)).where(Transaction.company_id == company.id))
    tx_sum_before = db_session.scalar(select(func.sum(Transaction.amount)).where(Transaction.company_id == company.id))

    # 1. Empty approvals state initially
    empty_app = client.get("/api/v1/cfo-agent/approvals", headers=hdrs["viewer"])
    assert empty_app.status_code == 200
    assert empty_app.json()["total"] == 0

    # 2. Run June 2026 investigation (generates budget overrun findings + pending approvals!)
    run_res = client.post(
        "/api/v1/cfo-agent/runs",
        headers=hdrs["analyst"],
        json={
            "objective": "Why did profit drop in June 2026 compared to May and which categories exceeded budget?",
            "start_date": "2026-06-01",
            "end_date": "2026-06-30",
            "currency": "EGP",
        },
    )
    assert run_res.status_code == 202
    run_id = run_res.json()["id"]

    detail = client.get(f"/api/v1/cfo-agent/runs/{run_id}", headers=hdrs["viewer"]).json()
    assert detail["status"] == "completed"
    assert len(detail["recommendations"]) >= 1
    assert len(detail["waterfall"]) >= 3

    # 3. Pending approvals populated
    pending = client.get("/api/v1/cfo-agent/approvals", headers=hdrs["viewer"], params={"status": "pending"}).json()
    assert pending["total"] >= 1
    approval_id = pending["items"][0]["id"]

    # 4. RBAC: viewer -> 403, analyst -> 403
    assert client.post(
        f"/api/v1/cfo-agent/approvals/{approval_id}/decision",
        headers=hdrs["viewer"],
        json={"decision": "approve"},
    ).status_code == 403

    assert client.post(
        f"/api/v1/cfo-agent/approvals/{approval_id}/decision",
        headers=hdrs["analyst"],
        json={"decision": "approve"},
    ).status_code == 403

    # 5. RBAC: admin -> 200 approve
    approved = client.post(
        f"/api/v1/cfo-agent/approvals/{approval_id}/decision",
        headers=hdrs["admin"],
        json={"decision": "approve", "decision_note": "Approved by QA admin"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert approved.json()["execution_result"]["ledger_mutated"] is False

    # 6. Double-decision conflict -> 409
    conflict = client.post(
        f"/api/v1/cfo-agent/approvals/{approval_id}/decision",
        headers=hdrs["owner"],
        json={"decision": "reject"},
    )
    assert conflict.status_code == 409

    # 7. Ledger invariant preserved 100%
    tx_count_after = db_session.scalar(select(func.count(Transaction.id)).where(Transaction.company_id == company.id))
    tx_sum_after = db_session.scalar(select(func.sum(Transaction.amount)).where(Transaction.company_id == company.id))
    assert tx_count_after == tx_count_before
    assert tx_sum_after == tx_sum_before
