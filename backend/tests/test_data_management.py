"""
Automated tests for Part 1 – Data Management & Dashboard Clearing:
  - Clear Financial Data (atomic deletion, FK order, config & audit preservation, local backup, redacted secrets)
  - Tenant Isolation across Clear Financial Data and Full Workspace Reset
  - Reset Demo Data (restores clean deterministic demo dataset; strictly blocks real companies)
  - Full Workspace Reset Safeguards (password re-auth, stronger confirmation phrase, admin/owner role check)
  - Concurrent Import / Sync Protection (DataSource.status='syncing', running ImportJob, in-process guard)
  - Dashboard analytics immediately reflect 0.00 after Clear Financial Data
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
import json
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import encrypt_json_payload
from app.models import (
    Account,
    Budget,
    BudgetLine,
    CashFlowEntry,
    Category,
    Company,
    CompanyMembership,
    DataManagementAuditLog,
    DataSource,
    Department,
    ImportJob,
    ImportMappingProfile,
    Transaction,
)
from app.services.data_management import company_import_guard
from app.services.demo_seed import DEMO_USER_EMAIL, DEMO_USER_PASSWORD, seed_demo_environment
from tests.conftest import create_user_and_company


def _seed_rich_company_data(client: TestClient, db_session: Session, company: Company, headers: dict[str, str]):
    # Department + Category + SQL DataSource with encrypted password + Mapping Profile
    dept = Department(company_id=company.id, name="Engineering", code="ENG")
    cat = Category(company_id=company.id, name="SaaS Subscriptions", type="revenue", classification="operating")
    acct = Account(
        company_id=company.id,
        code="1010",
        name="Primary Bank",
        account_type="asset",
        sub_type="cash",
        currency="EGP",
        opening_balance=Decimal("50000.00"),
    )
    sql_ds = DataSource(
        company_id=company.id,
        name="ERP Postgres Read-Only",
        source_type="postgresql",
        status="active",
        encrypted_config=encrypt_json_payload({"host": "10.0.0.5", "port": 5432, "password": "SUPER_SECRET_DB_PASSWORD"}),
        total_rows_imported=12,
    )
    db_session.add_all([dept, cat, acct, sql_ds])
    db_session.flush()

    prof = ImportMappingProfile(
        company_id=company.id,
        name="Saved Monthly Bank Map",
        dataset_type="bank_statements",
        column_mapping={"entry_date": "Date", "amount": "Amt", "description": "Memo"},
    )
    bgt = Budget(company_id=company.id, name="FY26 Plan", fiscal_year=2026, period_type="monthly", currency="EGP", status="active")
    db_session.add_all([prof, bgt])
    db_session.flush()
    db_session.add(
        BudgetLine(
            company_id=company.id,
            budget_id=bgt.id,
            department_id=dept.id,
            category_id=cat.id,
            line_type="revenue",
            period_start=date(2026, 1, 1),
            period_end=date(2026, 1, 31),
            planned_amount=Decimal("100000.00"),
        )
    )
    db_session.commit()

    # Import 2 posted paid transactions via Flexible Import Engine (creates ImportJob + Transactions + CashFlowEntries)
    csv_bytes = (
        "external_id,transaction_date,type,description,amount,currency,status,payment_status\n"
        "DM-1,2026-01-10,revenue,Enterprise Contract,30000.00,EGP,posted,paid\n"
        "DM-2,2026-01-15,expense,Cloud Hosting,5000.00,EGP,posted,paid\n"
    ).encode("utf-8")
    up = client.post(
        "/api/v1/imports/upload",
        headers=headers,
        files={"file": ("dm_seed.csv", csv_bytes, "text/csv")},
        data={"dataset_type": "transactions"},
    )
    assert up.status_code == 201
    j = up.json()
    conf = client.post(
        f"/api/v1/imports/{j['import_job_id']}/confirm",
        headers=headers,
        json={
            "confirm": True,
            "acknowledge_warnings": True,
            "dataset_type": "transactions",
            "column_mapping": j["suggested_mapping"],
            "transform_options": {"date_format": "YYYY-MM-DD", "default_currency": "EGP"},
        },
    )
    assert conf.status_code == 200
    return sql_ds


def test_clear_financial_data_preserves_config_creates_redacted_backup_and_isolates_tenants(
    client: TestClient, db_session: Session
):
    _, comp_a, hdr_a = create_user_and_company(db_session, "dm_a@smartledger.io", "Alpha Corp", "EGP")
    _, comp_b, hdr_b = create_user_and_company(db_session, "dm_b@smartledger.io", "Beta Corp", "EGP")

    _seed_rich_company_data(client, db_session, comp_a, hdr_a)
    _seed_rich_company_data(client, db_session, comp_b, hdr_b)

    # Confirm pre-clear analytics on Company A are non-zero
    ov_before = client.get(
        "/api/v1/analytics/overview",
        headers=hdr_a,
        params={"start_date": "2026-01-01", "end_date": "2026-01-31", "currency": "EGP"},
    ).json()
    assert ov_before["total_revenue"] == "30000.00"
    assert ov_before["cash_balance"] == "75000.00"  # 50000 opening + 30000 - 5000

    # Summary endpoint returns exact counts and confirmation phrase
    summ = client.get("/api/v1/data-management/summary", headers=hdr_a)
    assert summ.status_code == 200
    sbody = summ.json()
    assert sbody["financial_counts"]["transactions"] == 2
    assert sbody["financial_counts"]["cash_flow_entries"] == 2
    assert sbody["financial_counts"]["budgets"] == 1
    assert sbody["clear_financial_confirmation_phrase"] == "CLEAR Alpha Corp"

    # Wrong confirmation phrase must be rejected (HTTP 400)
    bad = client.post(
        "/api/v1/data-management/clear-financial-data",
        headers=hdr_a,
        json={"confirm": True, "confirmation_text": "WRONG PHRASE"},
    )
    assert bad.status_code == 400

    # Execute Clear Financial Data on Alpha Corp
    res = client.post(
        "/api/v1/data-management/clear-financial-data",
        headers=hdr_a,
        json={"confirm": True, "confirmation_text": "CLEAR Alpha Corp"},
    )
    assert res.status_code == 200, res.text
    rbody = res.json()
    assert rbody["deleted_counts"]["transactions"] == 2
    assert rbody["deleted_counts"]["cash_flow_entries"] == 2
    assert rbody["deleted_counts"]["budgets"] == 1
    assert rbody["deleted_counts"]["budget_lines"] == 1

    # Verify local backup file exists, contains Alpha Corp data, and REDACTS SQL password!
    backup_file = Path(rbody["backup_path"])
    assert backup_file.exists()
    backup_text = backup_file.read_text(encoding="utf-8")
    assert "SUPER_SECRET_DB_PASSWORD" not in backup_text
    backup_json = json.loads(backup_text)
    assert len(backup_json["transactions"]) == 2
    backup_file.unlink(missing_ok=True)

    # Verify Alpha Corp financial data is 0, while configuration, data sources, mapping profiles, and audit logs survive!
    assert len(db_session.scalars(select(Transaction).where(Transaction.company_id == comp_a.id)).all()) == 0
    assert len(db_session.scalars(select(CashFlowEntry).where(CashFlowEntry.company_id == comp_a.id)).all()) == 0
    assert len(db_session.scalars(select(Budget).where(Budget.company_id == comp_a.id)).all()) == 0
    assert len(db_session.scalars(select(DataSource).where(DataSource.company_id == comp_a.id)).all()) == 2
    assert len(db_session.scalars(select(ImportMappingProfile).where(ImportMappingProfile.company_id == comp_a.id)).all()) == 1
    assert len(db_session.scalars(select(Department).where(Department.company_id == comp_a.id)).all()) == 1
    assert len(db_session.scalars(select(Category).where(Category.company_id == comp_a.id)).all()) == 1
    assert len(db_session.scalars(select(ImportJob).where(ImportJob.company_id == comp_a.id)).all()) == 1
    assert len(db_session.scalars(select(DataManagementAuditLog).where(DataManagementAuditLog.company_id == comp_a.id)).all()) == 1

    # Dashboard overview immediately reflects 0.00 (including Cash Balance!)
    ov_after = client.get(
        "/api/v1/analytics/overview",
        headers=hdr_a,
        params={"start_date": "2026-01-01", "end_date": "2026-01-31", "currency": "EGP"},
    ).json()
    assert ov_after["total_revenue"] == "0.00"
    assert ov_after["total_expenses"] == "0.00"
    assert ov_after["cash_balance"] == "0.00"

    # Strict Tenant Isolation: Beta Corp MUST be 100% untouched!
    ov_b = client.get(
        "/api/v1/analytics/overview",
        headers=hdr_b,
        params={"start_date": "2026-01-01", "end_date": "2026-01-31", "currency": "EGP"},
    ).json()
    assert ov_b["total_revenue"] == "30000.00"
    assert ov_b["cash_balance"] == "75000.00"


def test_concurrent_import_or_sync_blocks_destructive_clearing(client: TestClient, db_session: Session):
    _, comp, hdr = create_user_and_company(db_session, "conc@smartledger.io", "Concurrent Co", "EGP")
    ds = _seed_rich_company_data(client, db_session, comp, hdr)

    # 1. DataSource.status == 'syncing' blocks clearing (HTTP 409)
    ds.status = "syncing"
    db_session.commit()
    r1 = client.post(
        "/api/v1/data-management/clear-financial-data",
        headers=hdr,
        json={"confirm": True, "confirmation_text": "CLEAR Concurrent Co"},
    )
    assert r1.status_code == 409
    ds.status = "active"
    db_session.commit()

    # 2. In-process active import guard blocks clearing (HTTP 409)
    with company_import_guard(comp.id):
        r2 = client.post(
            "/api/v1/data-management/clear-financial-data",
            headers=hdr,
            json={"confirm": True, "confirmation_text": "CLEAR Concurrent Co"},
        )
        assert r2.status_code == 409

    # Confirm zero transactions were deleted while blocked
    assert len(db_session.scalars(select(Transaction).where(Transaction.company_id == comp.id)).all()) == 2


def test_reset_demo_data_restores_clean_demo_and_never_touches_live_companies(client: TestClient, db_session: Session):
    user, demo_co, live_co = seed_demo_environment(db_session)
    login = client.post("/api/v1/auth/login", json={"email": DEMO_USER_EMAIL, "password": DEMO_USER_PASSWORD})
    assert login.status_code == 200
    token = login.json()["access_token"]
    hdr_demo = {"Authorization": f"Bearer {token}", "X-Company-Id": str(demo_co.id)}
    hdr_live = {"Authorization": f"Bearer {token}", "X-Company-Id": str(live_co.id)}

    # Add a real transaction to Live company
    db_session.add(
        Transaction(
            company_id=live_co.id,
            transaction_date=date(2026, 2, 1),
            type="revenue",
            description="Real Live Deal",
            amount=Decimal("8888.00"),
            currency="EGP",
            status="posted",
            payment_status="paid",
        )
    )
    # Tamper with Demo company by adding an extra bogus transaction
    demo_initial_count = len(db_session.scalars(select(Transaction).where(Transaction.company_id == demo_co.id)).all())
    db_session.add(
        Transaction(
            company_id=demo_co.id,
            transaction_date=date(2026, 2, 1),
            type="revenue",
            description="Polluted Demo Row",
            amount=Decimal("999999.00"),
            currency="EGP",
            status="posted",
            payment_status="paid",
        )
    )
    db_session.commit()

    # Attempting Reset Demo Data on LIVE company MUST fail with HTTP 400!
    live_try = client.post(
        "/api/v1/data-management/reset-demo-data",
        headers=hdr_live,
        json={"confirm": True, "confirmation_text": "RESET DEMO DATA"},
    )
    assert live_try.status_code == 400
    assert "ONLY be executed on a Demo workspace" in live_try.json()["detail"]

    # Executing Reset Demo Data on DEMO company restores clean deterministic demo dataset
    demo_reset = client.post(
        "/api/v1/data-management/reset-demo-data",
        headers=hdr_demo,
        json={"confirm": True, "confirmation_text": "RESET DEMO DATA"},
    )
    assert demo_reset.status_code == 200, demo_reset.text
    rbody = demo_reset.json()
    assert rbody["restored_counts"]["transactions"] == demo_initial_count
    Path(rbody["backup_path"]).unlink(missing_ok=True)

    # Verify Polluted Demo Row is gone AND Live company real deal is 100% untouched!
    demo_descs = {t.description for t in db_session.scalars(select(Transaction).where(Transaction.company_id == demo_co.id)).all()}
    assert "Polluted Demo Row" not in demo_descs
    live_txs = db_session.scalars(select(Transaction).where(Transaction.company_id == live_co.id)).all()
    assert len(live_txs) == 1 and live_txs[0].description == "Real Live Deal"


def test_full_workspace_reset_requires_reauth_admin_role_and_isolates_other_tenants(client: TestClient, db_session: Session):
    user_a, comp_a, hdr_a = create_user_and_company(db_session, "fwr_a@smartledger.io", "Reset Target Co", "EGP")
    _, comp_b, hdr_b = create_user_and_company(db_session, "fwr_b@smartledger.io", "Safe Bystander Co", "EGP")
    _seed_rich_company_data(client, db_session, comp_a, hdr_a)
    _seed_rich_company_data(client, db_session, comp_b, hdr_b)

    # 1. Wrong password -> HTTP 401
    bad_pw = client.post(
        "/api/v1/data-management/full-workspace-reset",
        headers=hdr_a,
        json={"confirm": True, "confirmation_text": "RESET Reset Target Co", "password": "WrongPassword!"},
    )
    assert bad_pw.status_code == 401

    # 2. Analyst role -> HTTP 403
    membership = db_session.scalars(
        select(CompanyMembership).where(CompanyMembership.company_id == comp_a.id, CompanyMembership.user_id == user_a.id)
    ).one()
    membership.role = "analyst"
    db_session.commit()
    no_perm = client.post(
        "/api/v1/data-management/full-workspace-reset",
        headers=hdr_a,
        json={"confirm": True, "confirmation_text": "RESET Reset Target Co", "password": "TestPass123!"},
    )
    assert no_perm.status_code == 403
    membership.role = "owner"
    db_session.commit()

    # 3. Valid owner + password + exact phrase succeeds, creates backup, preserves audit log & isolates Bystander Co
    ok = client.post(
        "/api/v1/data-management/full-workspace-reset",
        headers=hdr_a,
        json={"confirm": True, "confirmation_text": "RESET Reset Target Co", "password": "TestPass123!"},
    )
    assert ok.status_code == 200, ok.text
    rbody = ok.json()
    backup_file = Path(rbody["backup_path"])
    assert backup_file.exists()
    backup_file.unlink(missing_ok=True)

    # Target Co cleared down to single baseline cash account 1010; audit log preserved!
    assert len(db_session.scalars(select(Transaction).where(Transaction.company_id == comp_a.id)).all()) == 0
    assert len(db_session.scalars(select(DataSource).where(DataSource.company_id == comp_a.id)).all()) == 0
    assert len(db_session.scalars(select(ImportMappingProfile).where(ImportMappingProfile.company_id == comp_a.id)).all()) == 0
    accts_a = db_session.scalars(select(Account).where(Account.company_id == comp_a.id)).all()
    assert len(accts_a) == 1 and accts_a[0].code == "1010"
    assert len(db_session.scalars(select(DataManagementAuditLog).where(DataManagementAuditLog.company_id == comp_a.id)).all()) == 1

    # Safe Bystander Co completely untouched!
    assert len(db_session.scalars(select(Transaction).where(Transaction.company_id == comp_b.id)).all()) == 2
    assert len(db_session.scalars(select(ImportMappingProfile).where(ImportMappingProfile.company_id == comp_b.id)).all()) == 1
