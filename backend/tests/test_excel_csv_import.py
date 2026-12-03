from __future__ import annotations

import io
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from datetime import date
from decimal import Decimal

from app.models import CashFlowEntry, DataSource, ImportErrorRecord, ImportJob, Transaction
from app.services.analytics import FinancialAnalyticsService
from app.services.importer import backfill_cash_entries_for_transactions, execute_transactional_import
from tests.conftest import create_user_and_company


def test_csv_import_validation_invalid_rows_and_duplicate_prevention(client: TestClient, db_session: Session):
    _, company, headers = create_user_and_company(db_session, "imp@example.com", "Import Corp", "EGP")

    csv_content = (
        "source_row_id,transaction_date,type,description,amount,currency,category,department\n"
        "ROW-1,2026-07-01,revenue,Valid SaaS Invoice,15000.50,EGP,Subscriptions,Sales\n"
        "ROW-2,not-a-date,revenue,Bad Date Row,1000.00,EGP,Subscriptions,Sales\n"
        "ROW-3,2026-07-02,expense,Negative Amount,-500.00,EGP,Cloud,Eng\n"
        "ROW-1,2026-07-01,revenue,Duplicate Intra-File,15000.50,EGP,Subscriptions,Sales\n"
        "ROW-4,2026-07-03,expense,Valid Cloud Bill,4200.00,EGP,Cloud,Eng\n"
    ).encode("utf-8")

    # 1. Upload
    up = client.post(
        "/api/v1/imports/upload",
        headers=headers,
        files={"file": ("ledger.csv", csv_content, "text/csv")},
        data={"source_name": "CSV ERP Dump", "target_entity": "transactions"},
    )
    assert up.status_code == 201, up.text
    up_body = up.json()
    job_id = up_body["import_job_id"]
    source_id = up_body["data_source_id"]
    mapping = up_body["suggested_mapping"]

    # 2. Preview & Validate
    prev = client.post(
        f"/api/v1/imports/{job_id}/preview",
        headers=headers,
        json={"target_entity": "transactions", "column_mapping": mapping, "default_currency": "EGP"},
    )
    assert prev.status_code == 200
    pbody = prev.json()
    assert pbody["total_rows"] == 5
    assert pbody["valid_rows"] == 2
    assert pbody["invalid_rows"] == 2
    assert pbody["duplicate_rows"] == 1
    assert pbody["can_confirm"] is True

    # 3. Confirm without confirm=true must fail
    reject_unconfirmed = client.post(
        f"/api/v1/imports/{job_id}/confirm",
        headers=headers,
        json={"confirm": False, "target_entity": "transactions", "column_mapping": mapping},
    )
    assert reject_unconfirmed.status_code == 400

    # 4. Confirm import
    conf = client.post(
        f"/api/v1/imports/{job_id}/confirm",
        headers=headers,
        json={"confirm": True, "target_entity": "transactions", "column_mapping": mapping},
    )
    assert conf.status_code == 200
    cbody = conf.json()
    assert cbody["rows_imported"] == 2
    assert cbody["rows_rejected"] == 3
    assert cbody["duplicate_rows"] == 1
    assert cbody["status"] == "completed_with_errors"

    # Verify errors persisted in import_errors
    errs_res = client.get(f"/api/v1/imports/jobs/{job_id}/errors", headers=headers)
    assert errs_res.status_code == 200
    assert len(errs_res.json()) >= 3

    # 5. Re-uploading identical rows to the SAME data_source_id must detect 100% duplicates
    up2 = client.post(
        "/api/v1/imports/upload",
        headers=headers,
        files={"file": ("ledger_repeat.csv", csv_content, "text/csv")},
        data={"data_source_id": source_id, "target_entity": "transactions"},
    )
    assert up2.status_code == 201
    job2_id = up2.json()["import_job_id"]

    prev2 = client.post(
        f"/api/v1/imports/{job2_id}/preview",
        headers=headers,
        json={"target_entity": "transactions", "column_mapping": mapping},
    )
    assert prev2.status_code == 200
    assert prev2.json()["valid_rows"] == 0
    assert prev2.json()["duplicate_rows"] == 3  # ROW-1 (twice) + ROW-4 already in DB


def test_excel_multisheet_inspection_and_import(client: TestClient, db_session: Session):
    _, _, headers = create_user_and_company(db_session, "xlsx@example.com", "Excel Corp", "EGP")

    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = "Summary"
    ws1.append(["Note"])
    ws1.append(["Ignore this sheet"])

    ws2 = wb.create_sheet("Transactions_Q3")
    ws2.append(["external_id", "date", "type", "description", "amount", "currency"])
    ws2.append(["XLS-1", "2026-08-10", "revenue", "Excel Revenue Row", "32500.75", "EGP"])
    ws2.append(["XLS-2", "2026-08-15", "expense", "Excel Expense Row", "8100.25", "EGP"])

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)

    up = client.post(
        "/api/v1/imports/upload",
        headers=headers,
        files={
            "file": (
                "q3_books.xlsx",
                buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        data={"source_name": "Q3 Workbook", "target_entity": "transactions"},
    )
    assert up.status_code == 201
    body = up.json()
    assert body["sheets"] == ["Summary", "Transactions_Q3"]
    job_id = body["import_job_id"]

    # Switch to Transactions_Q3 sheet
    insp = client.post(
        f"/api/v1/imports/{job_id}/inspect",
        headers=headers,
        json={"sheet_name": "Transactions_Q3", "target_entity": "transactions"},
    )
    assert insp.status_code == 200
    ibody = insp.json()
    assert ibody["selected_sheet"] == "Transactions_Q3"
    assert ibody["total_rows_detected"] == 2
    mapping = ibody["suggested_mapping"]

    conf = client.post(
        f"/api/v1/imports/{job_id}/confirm",
        headers=headers,
        json={
            "confirm": True,
            "sheet_name": "Transactions_Q3",
            "target_entity": "transactions",
            "column_mapping": mapping,
        },
    )
    assert conf.status_code == 200
    assert conf.json()["rows_imported"] == 2


def test_transactional_import_rollback_leaves_zero_partial_rows(db_session: Session):
    user, company, _ = create_user_and_company(db_session, "rb@example.com", "Rollback Corp", "EGP")

    ds = DataSource(company_id=company.id, name="Rollback Source", source_type="csv", status="configured")
    db_session.add(ds)
    db_session.flush()

    job = ImportJob(
        company_id=company.id,
        data_source_id=ds.id,
        job_type="file_upload",
        target_entity="transactions",
        status="previewed",
        created_by_user_id=user.id,
    )
    db_session.add(job)
    db_session.commit()

    raw_rows = [
        {"date": "2026-09-01", "type": "revenue", "description": "Row 1", "amount": "1000.00", "id": "R1"},
        {"date": "2026-09-02", "type": "revenue", "description": "Row 2", "amount": "2000.00", "id": "R2"},
    ]
    mapping = {
        "transaction_date": "date",
        "type": "type",
        "description": "description",
        "amount": "amount",
        "source_row_id": "id",
    }

    def fail_on_second(idx: int, _rec: dict):
        if idx == 1:
            raise RuntimeError("Simulated database failure mid-batch")

    with pytest.raises(RuntimeError, match="Simulated database failure"):
        execute_transactional_import(
            db=db_session,
            company=company,
            data_source=ds,
            import_job=job,
            raw_rows=raw_rows,
            column_mapping=mapping,
            fail_on_db_hook=fail_on_second,
        )

    # Zero transactions committed (atomic rollback)
    txs = db_session.scalars(select(Transaction).where(Transaction.company_id == company.id)).all()
    assert len(txs) == 0

    db_session.refresh(job)
    assert job.status == "rolled_back"
    assert job.rows_imported == 0

    errs = db_session.scalars(select(ImportErrorRecord).where(ImportErrorRecord.import_job_id == job.id)).all()
    assert len(errs) == 1
    assert errs[0].error_code == "TRANSACTION_ROLLBACK"


def test_csv_import_generates_idempotent_cash_entries_and_cumulative_balance(
    client: TestClient, db_session: Session
):
    _, company, headers = create_user_and_company(db_session, "cashimp@example.com", "CashImport Corp", "EGP")

    csv_content = (
        "external_id,transaction_date,type,description,amount,currency,category,department,status,payment_status,outstanding_amount,classification\n"
        "EXT-01,2025-11-10,revenue,2025 Paid Sale,50000.00,EGP,Product Sales,Sales,posted,paid,0.00,operating\n"
        "EXT-02,2025-12-05,expense,2025 Paid Rent,15000.00,EGP,Rent,Operations,posted,paid,0.00,operating\n"
        "EXT-03,2026-02-10,revenue,2026 Paid Sale,20000.00,EGP,Product Sales,Sales,posted,paid,0.00,operating\n"
        "EXT-04,2026-03-12,revenue,2026 Partial Sale,10000.00,EGP,Product Sales,Sales,posted,partially_paid,4000.00,operating\n"
        "EXT-05,2026-04-01,revenue,2026 Unpaid Sale,8000.00,EGP,Product Sales,Sales,posted,unpaid,8000.00,operating\n"
        "EXT-06,2026-05-05,expense,2026 Paid Expense,9000.00,EGP,COGS,Operations,posted,paid,0.00,operating\n"
        "EXT-07,2026-06-15,expense,2026 Partial Expense,5000.00,EGP,COGS,Operations,posted,partially_paid,2000.00,operating\n"
        "EXT-08,2026-06-20,revenue,2026 Draft Sale,99999.00,EGP,Product Sales,Sales,draft,paid,0.00,operating\n"
        "EXT-09,2026-06-22,expense,2026 Void Expense,7777.00,EGP,COGS,Operations,void,paid,0.00,operating\n"
        "EXT-10,2026-07-01,adjustment,2026 Posted Adjustment,2500.00,EGP,Sales Adjustments,Sales,posted,paid,0.00,operating\n"
        "EXT-11,2026-07-10,revenue,2026 USD Paid Sale,4000.00,USD,Product Sales,Sales,posted,paid,0.00,operating\n"
    ).encode("utf-8")

    up = client.post(
        "/api/v1/imports/upload",
        headers=headers,
        files={"file": ("cash_ledger.csv", csv_content, "text/csv")},
        data={"source_name": "Ledger With Payments", "target_entity": "transactions"},
    )
    assert up.status_code == 201, up.text
    job_id = up.json()["import_job_id"]
    source_id = up.json()["data_source_id"]
    mapping = up.json()["suggested_mapping"]

    conf = client.post(
        f"/api/v1/imports/{job_id}/confirm",
        headers=headers,
        json={"confirm": True, "target_entity": "transactions", "column_mapping": mapping},
    )
    assert conf.status_code == 200, conf.text
    assert conf.json()["rows_imported"] == 11

    # Exactly 7 posted revenue/expense rows with paid_amount > 0 (6 EGP + 1 USD)
    cf_entries = db_session.scalars(select(CashFlowEntry).where(CashFlowEntry.company_id == company.id)).all()
    assert len(cf_entries) == 7

    # Overview EGP cumulative cash balance as of 2026-12-31 = (50k - 15k) + (20k + 6k) - (9k + 3k) = 49,000.00
    ov_egp = FinancialAnalyticsService.get_overview(db_session, company, date(2026, 1, 1), date(2026, 12, 31), "EGP")
    assert ov_egp.cash_balance == "49000.00"

    # Cash Flow analytics verifies opening balance (2025) + 2026 net cash flow = closing balance
    cf_egp = FinancialAnalyticsService.get_cash_flow_analytics(
        db_session, company, date(2026, 1, 1), date(2026, 12, 31), "EGP"
    )
    assert cf_egp.opening_balance == "35000.00"
    assert cf_egp.cash_inflows == "26000.00"
    assert cf_egp.cash_outflows == "12000.00"
    assert cf_egp.net_cash_flow == "14000.00"
    assert cf_egp.closing_balance == "49000.00"

    # Strict currency isolation: USD cash balance is strictly 4000.00
    ov_usd = FinancialAnalyticsService.get_overview(db_session, company, date(2026, 1, 1), date(2026, 12, 31), "USD")
    assert ov_usd.cash_balance == "4000.00"

    # Re-importing the exact same CSV to the same data_source_id must remain 100% idempotent (0 new cash entries)
    up2 = client.post(
        "/api/v1/imports/upload",
        headers=headers,
        files={"file": ("cash_ledger_repeat.csv", csv_content, "text/csv")},
        data={"data_source_id": source_id, "target_entity": "transactions"},
    )
    assert up2.status_code == 201
    job2_id = up2.json()["import_job_id"]
    conf2 = client.post(
        f"/api/v1/imports/{job2_id}/confirm",
        headers=headers,
        json={"confirm": True, "target_entity": "transactions", "column_mapping": mapping},
    )
    assert conf2.status_code == 200
    assert conf2.json()["rows_imported"] == 0
    assert conf2.json()["duplicate_rows"] == 11

    # Running backfill after import must also create 0 duplicates
    assert backfill_cash_entries_for_transactions(db_session, company_id=company.id) == 0
    cf_entries_after = db_session.scalars(select(CashFlowEntry).where(CashFlowEntry.company_id == company.id)).all()
    assert len(cf_entries_after) == 7


def test_backfill_cash_entries_for_existing_imported_transactions(client: TestClient, db_session: Session):
    _, company, headers = create_user_and_company(db_session, "bf@example.com", "Backfill Corp", "EGP")
    ds = DataSource(company_id=company.id, name="Legacy CSV", source_type="csv", status="active")
    db_session.add(ds)
    db_session.flush()

    db_session.add_all(
        [
            Transaction(
                company_id=company.id,
                transaction_date=date(2025, 10, 1),
                type="revenue",
                description="Prior year paid revenue",
                amount=Decimal("10000.00"),
                outstanding_amount=Decimal("0.00"),
                currency="EGP",
                source_id=ds.id,
                source_row_id="LEG-1",
                deduplication_key="leg-key-1",
                status="posted",
                payment_status="paid",
            ),
            Transaction(
                company_id=company.id,
                transaction_date=date(2026, 2, 1),
                type="expense",
                description="2026 partially paid expense",
                amount=Decimal("4000.00"),
                outstanding_amount=Decimal("1500.00"),
                currency="EGP",
                source_id=ds.id,
                source_row_id="LEG-2",
                deduplication_key="leg-key-2",
                status="posted",
                payment_status="partially_paid",
            ),
            Transaction(
                company_id=company.id,
                transaction_date=date(2026, 3, 1),
                type="revenue",
                description="2026 unpaid revenue",
                amount=Decimal("7000.00"),
                outstanding_amount=Decimal("7000.00"),
                currency="EGP",
                source_id=ds.id,
                source_row_id="LEG-3",
                deduplication_key="leg-key-3",
                status="posted",
                payment_status="unpaid",
            ),
        ]
    )
    db_session.commit()

    # Before backfill, cash balance is 0.00
    ov_before = FinancialAnalyticsService.get_overview(db_session, company, date(2026, 1, 1), date(2026, 12, 31), "EGP")
    assert ov_before.cash_balance == "0.00"

    # Trigger backfill endpoint
    res = client.post("/api/v1/data-sources/backfill-cash-entries", headers=headers)
    assert res.status_code == 200
    assert res.json()["cash_entries_created"] == 2

    # Second call is idempotent
    res2 = client.post("/api/v1/data-sources/backfill-cash-entries", headers=headers)
    assert res2.status_code == 200
    assert res2.json()["cash_entries_created"] == 0

    # Cumulative cash balance = 10,000.00 - 2,500.00 = 7,500.00
    ov_after = FinancialAnalyticsService.get_overview(db_session, company, date(2026, 1, 1), date(2026, 12, 31), "EGP")
    assert ov_after.cash_balance == "7500.00"
