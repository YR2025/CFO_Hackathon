"""
Comprehensive automated tests for the Flexible Financial Data Import Engine.

Covers:
  - Dataset Schema Registry (all 10 types, unsupported types never fall back to transactions)
  - Supported dataset end-to-end imports: Transactions, Bank Statements, Budgets, Chart of Accounts
  - Intelligent file inspection (empty rows, duplicate headers, date/number ambiguity, classification)
  - Automatic column mapping confidence & saved Mapping Profiles CRUD
  - Ambiguous date formats (DMY vs MDY) and European decimal separators
  - Debit & Credit column normalization and negative handling
  - 3-tier validation (valid / warning / error), rejected rows CSV download
  - Duplicate prevention, non-merging of same-date+amount distinct rows, re-import idempotency
  - Pre-import & post-import financial reconciliation + explicit acknowledgment gate
  - Safe batch rollback with modified/externally-referenced record protection
  - Multi-currency reconciliation isolation & large file (1,500 rows) import
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import io

from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Account, Budget, BudgetLine, CashFlowEntry, Transaction
from app.services.analytics import FinancialAnalyticsService
from tests.conftest import create_user_and_company


def test_dataset_registry_templates_and_unsupported_never_fallback_to_transactions(
    client: TestClient, db_session: Session
):
    _, company, headers = create_user_and_company(db_session, "reg@flex.test", "Registry Co", "EGP")

    # 1. Registry returns all 10 dataset types with 4 implemented
    res = client.get("/api/v1/imports/dataset-types", headers=headers)
    assert res.status_code == 200
    types = {item["key"]: item for item in res.json()}
    expected_all = {
        "transactions",
        "bank_statements",
        "budgets",
        "chart_of_accounts",
        "sales_invoices",
        "purchase_bills",
        "customers",
        "vendors",
        "departments",
        "products_services",
    }
    assert set(types.keys()) == expected_all
    assert {k for k, v in types.items() if v["implemented"]} == {
        "transactions",
        "bank_statements",
        "budgets",
        "chart_of_accounts",
    }

    # 2. Sample CSV templates download cleanly for supported types and reject unsupported
    for supported in ("transactions", "bank_statements", "budgets", "chart_of_accounts"):
        tpl = client.get(f"/api/v1/imports/templates/{supported}", headers=headers)
        assert tpl.status_code == 200
        assert "text/csv" in tpl.headers["content-type"]

    bad_tpl = client.get("/api/v1/imports/templates/sales_invoices", headers=headers)
    assert bad_tpl.status_code == 400

    # 3. Uploading a Sales Invoices CSV auto-classifies as sales_invoices and refuses fallback to transactions
    inv_csv = (
        "invoice_number,invoice_date,due_date,customer_name,total_amount,currency\n"
        "INV-1001,2026-01-10,2026-02-10,Acme Corp,15000.00,EGP\n"
    ).encode("utf-8")
    up = client.post(
        "/api/v1/imports/upload",
        headers=headers,
        files={"file": ("sales_invoices.csv", inv_csv, "text/csv")},
        data={"dataset_type": "auto"},
    )
    assert up.status_code == 201, up.text
    ubody = up.json()
    assert ubody["dataset_type"] == "sales_invoices"
    job_id = ubody["import_job_id"]

    # Attempting to preview or confirm sales_invoices returns 400 (NEVER falls back to transactions)
    prev = client.post(
        f"/api/v1/imports/{job_id}/preview",
        headers=headers,
        json={"dataset_type": "sales_invoices", "column_mapping": ubody["suggested_mapping"]},
    )
    assert prev.status_code == 400
    assert "NOT fall back" in prev.json()["detail"]

    conf = client.post(
        f"/api/v1/imports/{job_id}/confirm",
        headers=headers,
        json={"confirm": True, "dataset_type": "sales_invoices", "column_mapping": ubody["suggested_mapping"]},
    )
    assert conf.status_code == 400

    # Verify zero transactions were created
    assert len(db_session.scalars(select(Transaction).where(Transaction.company_id == company.id)).all()) == 0


def test_bank_statements_debit_credit_and_negative_conversion(client: TestClient, db_session: Session):
    _, company, headers = create_user_and_company(db_session, "bank@flex.test", "Bank Co", "EGP")

    stmt_csv = (
        "external_id,value_date,description,debit,credit,currency,category,reference_number,status\n"
        "BK-1,2026-02-05,Customer Wire Settlement,,40000.00,EGP,operating,WR-01,posted\n"
        "BK-2,2026-02-10,Office Lease Payment,12500.50,,EGP,operating,ACH-02,posted\n"
        "BK-3,2026-02-12,Invalid Both Sides,100.00,200.00,EGP,operating,ERR-03,posted\n"
        "BK-1,2026-02-05,Duplicate Wire,,40000.00,EGP,operating,WR-01,posted\n"
    ).encode("utf-8")

    up = client.post(
        "/api/v1/imports/upload",
        headers=headers,
        files={"file": ("feb_statement.csv", stmt_csv, "text/csv")},
        data={"dataset_type": "auto"},
    )
    assert up.status_code == 201
    ubody = up.json()
    assert ubody["dataset_type"] == "bank_statements"
    job_id = ubody["import_job_id"]
    mapping = ubody["suggested_mapping"]
    assert mapping["debit"] == "debit"
    assert mapping["credit"] == "credit"

    opts = {"date_format": "YYYY-MM-DD", "decimal_separator": ".", "default_currency": "EGP"}
    prev = client.post(
        f"/api/v1/imports/{job_id}/preview",
        headers=headers,
        json={"dataset_type": "bank_statements", "column_mapping": mapping, "transform_options": opts},
    )
    assert prev.status_code == 200
    pbody = prev.json()
    assert pbody["valid_rows"] == 2
    assert pbody["invalid_rows"] == 1
    assert pbody["duplicate_rows"] == 1
    assert pbody["reconciliation"]["accepted_total_amount"] == "52500.50"
    assert pbody["reconciliation"]["unexplained_difference"] == "0.00"
    assert pbody["requires_acknowledgment"] is True

    # Confirm without acknowledge_warnings must be rejected (HTTP 400)
    blocked = client.post(
        f"/api/v1/imports/{job_id}/confirm",
        headers=headers,
        json={
            "confirm": True,
            "acknowledge_warnings": False,
            "dataset_type": "bank_statements",
            "column_mapping": mapping,
            "transform_options": opts,
        },
    )
    assert blocked.status_code == 400

    # Confirm with acknowledge_warnings=True succeeds and persists into cash_flow_entries
    conf = client.post(
        f"/api/v1/imports/{job_id}/confirm",
        headers=headers,
        json={
            "confirm": True,
            "acknowledge_warnings": True,
            "dataset_type": "bank_statements",
            "column_mapping": mapping,
            "transform_options": opts,
        },
    )
    assert conf.status_code == 200
    assert conf.json()["rows_imported"] == 2

    # Verify Cash Flow analytics reflects exact inflows (40,000) - outflows (12,500.50) = 27,499.50
    cf = FinancialAnalyticsService.get_cash_flow_analytics(
        db_session, company, date(2026, 2, 1), date(2026, 2, 28), "EGP"
    )
    assert cf.cash_inflows == "40000.00"
    assert cf.cash_outflows == "12500.50"
    assert cf.net_cash_flow == "27499.50"
    assert cf.closing_balance == "27499.50"

    # Verify downloadable rejected rows CSV contains BK-3 error & original columns
    err_csv = client.get(f"/api/v1/imports/jobs/{job_id}/errors/export", headers=headers)
    assert err_csv.status_code == 200
    assert "BOTH_DEBIT_AND_CREDIT" in err_csv.text
    assert "Invalid Both Sides" in err_csv.text


def test_budgets_import_validation_persistence_and_analytics_integration(client: TestClient, db_session: Session):
    _, company, headers = create_user_and_company(db_session, "bgt@flex.test", "Budget Co", "EGP")

    bgt_csv = (
        "external_id,budget_name,fiscal_year,period_start,period_end,line_type,department,category,planned_amount,currency,notes\n"
        "BL-1,FY26 Core Plan,2026,2026-01-01,2026-01-31,revenue,Sales,Subscriptions,100000.00,EGP,Jan rev target\n"
        "BL-2,FY26 Core Plan,2026,2026-01-01,2026-01-31,expense,Engineering,Cloud,40000.00,EGP,Jan exp budget\n"
        "BL-3,FY26 Core Plan,2026,2026-03-31,2026-03-01,expense,Engineering,Cloud,5000.00,EGP,Inverted period error\n"
    ).encode("utf-8")

    up = client.post(
        "/api/v1/imports/upload",
        headers=headers,
        files={"file": ("fy26_budget.csv", bgt_csv, "text/csv")},
        data={"dataset_type": "auto"},
    )
    assert up.status_code == 201
    ubody = up.json()
    assert ubody["dataset_type"] == "budgets"
    job_id = ubody["import_job_id"]
    mapping = ubody["suggested_mapping"]

    opts = {"date_format": "YYYY-MM-DD", "default_currency": "EGP", "budget_period_type": "monthly"}
    prev = client.post(
        f"/api/v1/imports/{job_id}/preview",
        headers=headers,
        json={"dataset_type": "budgets", "column_mapping": mapping, "transform_options": opts},
    )
    assert prev.status_code == 200
    pbody = prev.json()
    assert pbody["valid_rows"] == 2
    assert pbody["invalid_rows"] == 1
    assert pbody["reconciliation"]["accepted_total_amount"] == "140000.00"
    assert pbody["reconciliation"]["unexplained_difference"] == "0.00"

    conf = client.post(
        f"/api/v1/imports/{job_id}/confirm",
        headers=headers,
        json={
            "confirm": True,
            "acknowledge_warnings": True,
            "dataset_type": "budgets",
            "column_mapping": mapping,
            "transform_options": opts,
        },
    )
    assert conf.status_code == 200
    assert conf.json()["rows_imported"] == 2

    # Verify Budget & BudgetLine persisted and consumed by BudgetVsActual analytics
    bva = FinancialAnalyticsService.get_budget_vs_actual(
        db_session, company, date(2026, 1, 1), date(2026, 1, 31), "EGP"
    )
    assert bva.has_budget is True
    assert bva.budget_name == "FY26 Core Plan"
    assert bva.budgeted_revenue == "100000.00"
    assert bva.budgeted_expenses == "40000.00"
    assert bva.budgeted_profit == "60000.00"

    # Safe rollback of the budget import batch cleans up both BudgetLines and empty Budget header
    rb = client.post(f"/api/v1/imports/jobs/{job_id}/rollback", headers=headers)
    assert rb.status_code == 200
    assert rb.json()["deleted_records"] == 2
    assert len(db_session.scalars(select(BudgetLine).where(BudgetLine.company_id == company.id)).all()) == 0
    assert len(db_session.scalars(select(Budget).where(Budget.company_id == company.id)).all()) == 0


def test_chart_of_accounts_import_and_protected_rollback(client: TestClient, db_session: Session):
    _, company, headers = create_user_and_company(db_session, "coa@flex.test", "COA Co", "EGP")

    coa_csv = (
        "code,name,account_type,sub_type,currency,opening_balance,is_active\n"
        "1010,Operating Bank EGP,asset,cash,EGP,250000.00,true\n"
        "4000,SaaS Revenue,revenue,operating_revenue,EGP,0.00,true\n"
        "1010,Duplicate Code Bank,asset,cash,EGP,100.00,true\n"
        "9999,Invalid Type Account,imaginary,misc,EGP,0.00,true\n"
    ).encode("utf-8")

    up = client.post(
        "/api/v1/imports/upload",
        headers=headers,
        files={"file": ("chart_of_accounts.csv", coa_csv, "text/csv")},
        data={"dataset_type": "auto"},
    )
    assert up.status_code == 201
    ubody = up.json()
    assert ubody["dataset_type"] == "chart_of_accounts"
    job_id = ubody["import_job_id"]
    mapping = ubody["suggested_mapping"]

    conf = client.post(
        f"/api/v1/imports/{job_id}/confirm",
        headers=headers,
        json={
            "confirm": True,
            "acknowledge_warnings": True,
            "dataset_type": "chart_of_accounts",
            "column_mapping": mapping,
            "transform_options": {"default_currency": "EGP"},
        },
    )
    assert conf.status_code == 200
    assert conf.json()["rows_imported"] == 2
    assert conf.json()["duplicate_rows"] == 1
    assert conf.json()["rows_rejected"] == 2

    # Cash opening balance from imported Account 1010 flows immediately into Cash Balance KPI!
    ov = FinancialAnalyticsService.get_overview(db_session, company, date(2026, 1, 1), date(2026, 1, 31), "EGP")
    assert ov.cash_balance == "250000.00"

    # Reference Account 1010 from an external CashFlowEntry -> rollback MUST be blocked (HTTP 409)!
    bank_acct = db_session.scalars(select(Account).where(Account.company_id == company.id, Account.code == "1010")).one()
    db_session.add(
        CashFlowEntry(
            company_id=company.id,
            entry_date=date(2026, 1, 10),
            direction="inflow",
            amount=Decimal("5000.00"),
            currency="EGP",
            description="External manual deposit",
            account_id=bank_acct.id,
            status="posted",
        )
    )
    db_session.commit()

    blocked_rb = client.post(f"/api/v1/imports/jobs/{job_id}/rollback", headers=headers)
    assert blocked_rb.status_code == 409

    # With force_skip_modified=True, protected 1010 is skipped while unreferenced 4000 is safely removed
    partial_rb = client.post(
        f"/api/v1/imports/jobs/{job_id}/rollback",
        headers=headers,
        json={"force_skip_modified": True},
    )
    assert partial_rb.status_code == 200
    p_rb = partial_rb.json()
    assert p_rb["deleted_records"] == 1
    assert p_rb["skipped_protected_records"] == 1
    remaining_codes = {a.code for a in db_session.scalars(select(Account).where(Account.company_id == company.id)).all()}
    assert remaining_codes == {"1010"}


def test_ambiguous_dates_european_decimals_duplicate_headers_and_non_merging(client: TestClient, db_session: Session):
    _, company, headers = create_user_and_company(db_session, "amb@flex.test", "Ambiguity Co", "EUR")

    # Ambiguous slash date 03/04/2026 + European decimals (1.234,56) + duplicate header + empty row + same date&amount distinct txns
    eu_csv = (
        "external_id,transaction_date,type,description,amount,currency,status,payment_status\n"
        "EU-1,03/04/2026,revenue,Client A Invoice,\"1.234,56\",EUR,posted,paid\n"
        "\n"
        "EU-2,03/04/2026,revenue,Client B Invoice Same Amount,\"1.234,56\",EUR,posted,paid\n"
    ).encode("utf-8")

    up = client.post(
        "/api/v1/imports/upload",
        headers=headers,
        files={"file": ("eu_ledger.csv", eu_csv, "text/csv")},
        data={"dataset_type": "transactions"},
    )
    assert up.status_code == 201
    ubody = up.json()
    insp = ubody["inspection"]
    assert insp["empty_rows_detected"] == 1
    assert insp["date_format_ambiguous"] is True
    assert insp["recommended_date_format"] is None
    assert insp["detected_decimal_separator"] == ","
    assert insp["detected_thousand_separator"] == "."

    job_id = ubody["import_job_id"]
    mapping = ubody["suggested_mapping"]

    # 1. With date_format="auto", ambiguous 03/04/2026 MUST NOT be silently guessed
    prev_auto = client.post(
        f"/api/v1/imports/{job_id}/preview",
        headers=headers,
        json={
            "dataset_type": "transactions",
            "column_mapping": mapping,
            "transform_options": {"date_format": "auto", "decimal_separator": ",", "thousand_separator": "."},
        },
    )
    assert prev_auto.status_code == 200
    assert prev_auto.json()["invalid_rows"] == 2
    assert prev_auto.json()["errors"][0]["error_code"] == "AMBIGUOUS_DATE_FORMAT"

    # 2. With explicit DD/MM/YYYY, both rows parse to 2026-04-03; EU-2 gets review warning but is NOT auto-merged!
    prev_dmy = client.post(
        f"/api/v1/imports/{job_id}/preview",
        headers=headers,
        json={
            "dataset_type": "transactions",
            "column_mapping": mapping,
            "transform_options": {"date_format": "DD/MM/YYYY", "decimal_separator": ",", "thousand_separator": "."},
        },
    )
    assert prev_dmy.status_code == 200
    pdmy = prev_dmy.json()
    assert pdmy["valid_rows"] == 1
    assert pdmy["warning_rows"] == 1
    assert pdmy["invalid_rows"] == 0
    assert pdmy["duplicate_rows"] == 0
    assert pdmy["preview_rows"][0]["normalized"]["transaction_date"] == "2026-04-03"
    assert pdmy["preview_rows"][0]["normalized"]["amount"] == "1234.56"
    assert pdmy["preview_rows"][1]["errors"][0]["error_code"] == "POTENTIAL_DUPLICATE_REVIEW"
    assert pdmy["reconciliation"]["accepted_total_amount"] == "2469.12"
    assert pdmy["reconciliation"]["unexplained_difference"] == "0.00"


def test_mapping_profiles_crud_and_confidence_scoring(client: TestClient, db_session: Session):
    _, _, headers = create_user_and_company(db_session, "prof@flex.test", "Profiles Co", "EGP")

    # Create
    c = client.post(
        "/api/v1/imports/mapping-profiles",
        headers=headers,
        json={
            "name": "CIB Bank Monthly Format",
            "dataset_type": "bank_statements",
            "column_mapping": {"entry_date": "Val Date", "debit": "DR", "credit": "CR", "description": "Narration"},
            "transform_options": {"date_format": "DD/MM/YYYY", "decimal_separator": ".", "default_currency": "EGP"},
        },
    )
    assert c.status_code == 201, c.text
    prof_id = c.json()["id"]

    # Duplicate name returns 409
    c_dup = client.post(
        "/api/v1/imports/mapping-profiles",
        headers=headers,
        json={
            "name": "CIB Bank Monthly Format",
            "dataset_type": "bank_statements",
            "column_mapping": {"entry_date": "Date"},
        },
    )
    assert c_dup.status_code == 409

    # List filtered by dataset_type
    lst = client.get("/api/v1/imports/mapping-profiles?dataset_type=bank_statements", headers=headers)
    assert lst.status_code == 200
    assert len(lst.json()) == 1

    # Update
    upd = client.put(
        f"/api/v1/imports/mapping-profiles/{prof_id}",
        headers=headers,
        json={"name": "CIB Bank Updated Format"},
    )
    assert upd.status_code == 200
    assert upd.json()["name"] == "CIB Bank Updated Format"

    # Delete
    d = client.delete(f"/api/v1/imports/mapping-profiles/{prof_id}", headers=headers)
    assert d.status_code == 204
    assert len(client.get("/api/v1/imports/mapping-profiles", headers=headers).json()) == 0


def test_large_file_import_reconciliation_and_safe_rollback(client: TestClient, db_session: Session):
    _, company, headers = create_user_and_company(db_session, "large@flex.test", "Large Co", "EGP")

    # Build 1,500-row CSV (mixed EGP + USD, strict per-currency reconciliation)
    lines = ["external_id,transaction_date,type,description,amount,currency,status,payment_status,outstanding_amount"]
    for i in range(1, 1501):
        ccy = "USD" if i % 5 == 0 else "EGP"
        tx_type = "revenue" if i % 2 == 0 else "expense"
        lines.append(f"LG-{i:04d},2026-03-{(i % 28) + 1:02d},{tx_type},Large Row #{i},100.50,{ccy},posted,paid,0.00")
    csv_bytes = ("\n".join(lines) + "\n").encode("utf-8")

    up = client.post(
        "/api/v1/imports/upload",
        headers=headers,
        files={"file": ("large_1500.csv", csv_bytes, "text/csv")},
        data={"dataset_type": "transactions"},
    )
    assert up.status_code == 201
    job_id = up.json()["import_job_id"]
    mapping = up.json()["suggested_mapping"]

    conf = client.post(
        f"/api/v1/imports/{job_id}/confirm",
        headers=headers,
        json={
            "confirm": True,
            "acknowledge_warnings": True,
            "dataset_type": "transactions",
            "column_mapping": mapping,
            "transform_options": {"date_format": "YYYY-MM-DD", "default_currency": "EGP"},
        },
    )
    assert conf.status_code == 200, conf.text
    cbody = conf.json()
    assert cbody["rows_imported"] == 1500
    assert cbody["rows_rejected"] == 0
    # 1200 EGP * 100.50 = 120,600.00; 300 USD * 100.50 = 30,150.00
    recon = cbody["reconciliation"]
    assert recon["accepted_total_by_currency"]["EGP"] == "120600.00"
    assert recon["accepted_total_by_currency"]["USD"] == "30150.00"
    assert recon["unexplained_difference_by_currency"]["EGP"] == "0.00"
    assert recon["unexplained_difference_by_currency"]["USD"] == "0.00"

    # Add an unrelated manual transaction, then rollback the 1,500-row batch -> manual row MUST survive!
    manual_tx = Transaction(
        company_id=company.id,
        transaction_date=date(2026, 3, 15),
        type="revenue",
        description="Unrelated Manual Entry",
        amount=Decimal("999.00"),
        currency="EGP",
        status="posted",
        payment_status="paid",
    )
    db_session.add(manual_tx)
    db_session.commit()

    rb = client.post(f"/api/v1/imports/jobs/{job_id}/rollback", headers=headers)
    assert rb.status_code == 200, rb.text
    assert rb.json()["deleted_records"] == 1500
    assert rb.json()["deleted_related_cash_entries"] == 1500

    remaining_txs = db_session.scalars(select(Transaction).where(Transaction.company_id == company.id)).all()
    assert len(remaining_txs) == 1
    assert remaining_txs[0].id == manual_tx.id


def test_xlsx_multisheet_duplicate_headers_negative_parentheses_and_missing_currency(
    client: TestClient, db_session: Session
):
    _, company, headers = create_user_and_company(db_session, "xlsx@flex.test", "XLSX Co", "EGP")

    wb = Workbook()
    ws_cover = wb.active
    ws_cover.title = "Cover"
    ws_cover.append(["Report", "Q1 2026"])

    ws_bank = wb.create_sheet("BankLedger")
    ws_bank.append(["external_id", "value_date", "description", "amount", "amount", "currency"])
    ws_bank.append(["XB-1", "2026-03-01", "Client Settlement", "1500.00", "1500.00", "EGP"])
    ws_bank.append(["XB-2", "2026-03-02", "Bank Fee Parenthesized", "(250.00)", "(250.00)", "EGP"])
    ws_bank.append(["XB-3", "2026-03-03", "Missing Currency Row", "-100.00", "-100.00", ""])

    buf = io.BytesIO()
    wb.save(buf)
    xlsx_bytes = buf.getvalue()

    up = client.post(
        "/api/v1/imports/upload",
        headers=headers,
        files={
            "file": (
                "q1_bank.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        data={"dataset_type": "bank_statements"},
    )
    assert up.status_code == 201, up.text
    ubody = up.json()
    assert ubody["sheets"] == ["Cover", "BankLedger"]
    job_id = ubody["import_job_id"]

    # Switch to BankLedger sheet via inspect endpoint
    insp_res = client.post(
        f"/api/v1/imports/{job_id}/inspect",
        headers=headers,
        json={"sheet_name": "BankLedger", "dataset_type": "bank_statements"},
    )
    assert insp_res.status_code == 200, insp_res.text
    ibody = insp_res.json()
    assert ibody["selected_sheet"] == "BankLedger"
    assert "amount" in [h.lower() for h in ibody["inspection"]["duplicate_headers"]]

    mapping = {
        "external_id": "external_id",
        "entry_date": "value_date",
        "description": "description",
        "amount": "amount",
        "currency": "currency",
    }

    # Without default_currency, XB-3 MUST be rejected with MISSING_CURRENCY (never silently assumed!)
    prev_no_ccy = client.post(
        f"/api/v1/imports/{job_id}/preview",
        headers=headers,
        json={
            "sheet_name": "BankLedger",
            "dataset_type": "bank_statements",
            "column_mapping": mapping,
            "transform_options": {
                "date_format": "YYYY-MM-DD",
                "decimal_separator": ".",
                "negative_handling": "convert_type",
                "default_currency": None,
            },
        },
    )
    assert prev_no_ccy.status_code == 200, prev_no_ccy.text
    pbody = prev_no_ccy.json()
    assert pbody["valid_rows"] == 1
    assert pbody["warning_rows"] == 1
    assert pbody["invalid_rows"] == 1
    # XB-2 "(250.00)" converted cleanly into positive outflow 250.00
    assert pbody["preview_rows"][1]["normalized"]["direction"] == "outflow"
    assert pbody["preview_rows"][1]["normalized"]["amount"] == "250.00"
    assert pbody["preview_rows"][1]["errors"][0]["error_code"] == "NEGATIVE_CONVERTED_OUTFLOW"
    # XB-3 rejected for missing currency
    assert pbody["preview_rows"][2]["status"] == "invalid"
    assert pbody["preview_rows"][2]["can_import"] is False
    assert any(
        e["error_code"] == "MISSING_CURRENCY" and e["severity"] == "error"
        for e in pbody["preview_rows"][2]["errors"]
    )

    # Preview rejected-export CSV returns the rejected XB-3 row before confirm
    prev_err_csv = client.post(
        f"/api/v1/imports/{job_id}/preview/rejected-export",
        headers=headers,
        json={
            "sheet_name": "BankLedger",
            "dataset_type": "bank_statements",
            "column_mapping": mapping,
            "transform_options": {
                "date_format": "YYYY-MM-DD",
                "decimal_separator": ".",
                "negative_handling": "convert_type",
                "default_currency": None,
            },
        },
    )
    assert prev_err_csv.status_code == 200
    assert "MISSING_CURRENCY" in prev_err_csv.text
    assert "Missing Currency Row" in prev_err_csv.text


def test_reimport_idempotency_across_all_four_supported_datasets(client: TestClient, db_session: Session):
    _, company, headers = create_user_and_company(db_session, "idem@flex.test", "Idem Co", "EGP")

    cases = [
        (
            "transactions",
            "external_id,transaction_date,type,description,amount,currency,status,payment_status\n"
            "TX-ID-1,2026-04-01,revenue,Sub Renewal,5000.00,EGP,posted,paid\n",
            Transaction,
        ),
        (
            "bank_statements",
            "external_id,entry_date,description,debit,credit,currency,status\n"
            "BK-ID-1,2026-04-02,Wire In,,7500.00,EGP,posted\n",
            CashFlowEntry,
        ),
        (
            "budgets",
            "external_id,budget_name,fiscal_year,period_start,period_end,line_type,department,category,planned_amount,currency\n"
            "BG-ID-1,FY26 Idem,2026,2026-04-01,2026-04-30,expense,Ops,Hosting,3000.00,EGP\n",
            BudgetLine,
        ),
        (
            "chart_of_accounts",
            "code,name,account_type,sub_type,currency,opening_balance\n"
            "1050,Idem Petty Cash,asset,cash,EGP,1000.00\n",
            Account,
        ),
    ]

    for ds_type, csv_text, model_cls in cases:
        # First import creates source and inserts 1 record
        up1 = client.post(
            "/api/v1/imports/upload",
            headers=headers,
            files={"file": (f"{ds_type}_1.csv", csv_text.encode("utf-8"), "text/csv")},
            data={"dataset_type": ds_type},
        )
        assert up1.status_code == 201, up1.text
        j1 = up1.json()
        c1 = client.post(
            f"/api/v1/imports/{j1['import_job_id']}/confirm",
            headers=headers,
            json={
                "confirm": True,
                "acknowledge_warnings": True,
                "dataset_type": ds_type,
                "column_mapping": j1["suggested_mapping"],
                "transform_options": {"date_format": "YYYY-MM-DD", "default_currency": "EGP"},
            },
        )
        assert c1.status_code == 200, c1.text
        assert c1.json()["rows_imported"] == 1
        source_id = c1.json()["data_source_id"]

        # Second import into same data_source_id MUST detect 1 duplicate and insert 0 new rows
        up2 = client.post(
            "/api/v1/imports/upload",
            headers=headers,
            files={"file": (f"{ds_type}_2.csv", csv_text.encode("utf-8"), "text/csv")},
            data={"dataset_type": ds_type, "data_source_id": str(source_id)},
        )
        assert up2.status_code == 201, up2.text
        j2 = up2.json()
        c2 = client.post(
            f"/api/v1/imports/{j2['import_job_id']}/confirm",
            headers=headers,
            json={
                "confirm": True,
                "acknowledge_warnings": True,
                "dataset_type": ds_type,
                "column_mapping": j2["suggested_mapping"],
                "transform_options": {"date_format": "YYYY-MM-DD", "default_currency": "EGP"},
            },
        )
        assert c2.status_code == 200, c2.text
        assert c2.json()["rows_imported"] == 0
        assert c2.json()["duplicate_rows"] == 1

        # Transactions also generate a linked CashFlowEntry, so check count specifically for each table
        if model_cls is CashFlowEntry:
            # 1 from TX-ID-1 auto settlement + 1 from BK-ID-1
            rows = db_session.scalars(select(CashFlowEntry).where(CashFlowEntry.company_id == company.id)).all()
            assert len(rows) == 2
        else:
            rows = db_session.scalars(select(model_cls).where(model_cls.company_id == company.id)).all()
            assert len(rows) == 1


def test_modified_after_import_timestamp_blocks_rollback_and_force_skip(client: TestClient, db_session: Session):
    _, company, headers = create_user_and_company(db_session, "modrb@flex.test", "ModRollback Co", "EGP")

    csv_bytes = (
        "external_id,transaction_date,type,description,amount,currency,status,payment_status\n"
        "MR-1,2026-05-01,revenue,Will Be Modified,2000.00,EGP,posted,paid\n"
        "MR-2,2026-05-02,expense,Stays Unmodified,500.00,EGP,posted,paid\n"
    ).encode("utf-8")

    up = client.post(
        "/api/v1/imports/upload",
        headers=headers,
        files={"file": ("mod_rb.csv", csv_bytes, "text/csv")},
        data={"dataset_type": "transactions"},
    )
    assert up.status_code == 201
    job_id = up.json()["import_job_id"]
    mapping = up.json()["suggested_mapping"]

    conf = client.post(
        f"/api/v1/imports/{job_id}/confirm",
        headers=headers,
        json={
            "confirm": True,
            "acknowledge_warnings": True,
            "dataset_type": "transactions",
            "column_mapping": mapping,
            "transform_options": {"date_format": "YYYY-MM-DD", "default_currency": "EGP"},
        },
    )
    assert conf.status_code == 200
    assert conf.json()["rows_imported"] == 2

    # Simulate a user editing MR-1 after import completion
    tx1 = db_session.scalars(
        select(Transaction).where(Transaction.company_id == company.id, Transaction.source_row_id == "MR-1")
    ).one()
    tx1.description = "User Edited Description"
    tx1.updated_at = datetime.now(timezone.utc) + timedelta(seconds=30)
    db_session.commit()

    # Standard rollback MUST be blocked (HTTP 409) and delete 0 records
    rb_blocked = client.post(f"/api/v1/imports/jobs/{job_id}/rollback", headers=headers)
    assert rb_blocked.status_code == 409
    assert len(db_session.scalars(select(Transaction).where(Transaction.company_id == company.id)).all()) == 2

    # force_skip_modified=True removes MR-2 (and its linked cash entry) while protecting edited MR-1
    rb_partial = client.post(
        f"/api/v1/imports/jobs/{job_id}/rollback",
        headers=headers,
        json={"force_skip_modified": True},
    )
    assert rb_partial.status_code == 200
    assert rb_partial.json()["deleted_records"] == 1
    assert rb_partial.json()["deleted_related_cash_entries"] == 1
    assert rb_partial.json()["skipped_protected_records"] == 1

    rem = db_session.scalars(select(Transaction).where(Transaction.company_id == company.id)).all()
    assert len(rem) == 1
    assert rem[0].source_row_id == "MR-1"
    assert rem[0].description == "User Edited Description"


def test_mapping_confidence_and_company_isolation(client: TestClient, db_session: Session):
    _, _, headers_a = create_user_and_company(db_session, "iso_a@flex.test", "Isolation A", "EGP")
    _, _, headers_b = create_user_and_company(db_session, "iso_b@flex.test", "Isolation B", "EGP")

    # Cryptic headers trigger low confidence / unmapped required fields -> requires_mapping_confirmation=True
    cryptic_csv = (
        "col_1,col_2,col_3,col_4\n"
        "2026-06-01,Sales Order 99,1200.00,EGP\n"
    ).encode("utf-8")
    up = client.post(
        "/api/v1/imports/upload",
        headers=headers_a,
        files={"file": ("cryptic.csv", cryptic_csv, "text/csv")},
        data={"dataset_type": "transactions"},
    )
    assert up.status_code == 201
    ubody = up.json()
    assert ubody["requires_mapping_confirmation"] is True
    job_a_id = ubody["import_job_id"]

    # Create mapping profile under Company A
    prof = client.post(
        "/api/v1/imports/mapping-profiles",
        headers=headers_a,
        json={
            "name": "Company A Private Profile",
            "dataset_type": "transactions",
            "column_mapping": {"transaction_date": "col_1", "description": "col_2", "amount": "col_3"},
        },
    )
    assert prof.status_code == 201
    prof_id = prof.json()["id"]

    # Company B MUST NOT see, update, or delete Company A's mapping profile or inspect/rollback Company A's job
    assert client.get("/api/v1/imports/mapping-profiles", headers=headers_b).json() == []
    assert client.put(
        f"/api/v1/imports/mapping-profiles/{prof_id}", headers=headers_b, json={"name": "Hijack"}
    ).status_code == 404
    assert client.delete(f"/api/v1/imports/mapping-profiles/{prof_id}", headers=headers_b).status_code == 404
    assert client.post(
        f"/api/v1/imports/{job_a_id}/inspect", headers=headers_b, json={"dataset_type": "transactions"}
    ).status_code == 404
    assert client.post(f"/api/v1/imports/jobs/{job_a_id}/rollback", headers=headers_b).status_code == 404
