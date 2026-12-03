from __future__ import annotations

import io
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DataSource, ImportErrorRecord, ImportJob, Transaction
from app.services.importer import execute_transactional_import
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
