"""
SmartLedger Financial Accuracy Audit — Import Reconciliation Tests.

Verifies row-count reconciliation (source = accepted + rejected), monetary reconciliation
(source totals vs DB totals with explicit explanation of every rejected/duplicate/non-posted row),
CSV vs Excel workbook parity, and idempotent re-import behavior.
"""
from __future__ import annotations

import csv
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CashFlowEntry, DataSource, ImportErrorRecord, ImportJob, Transaction
from app.services.analytics import FinancialAnalyticsService
from app.services.importer import execute_transactional_import, load_rows_from_file
from tests.golden_helpers import (
    GOLDEN_TX_CSV,
    load_expected_results,
    seed_golden_company,
)


def test_csv_import_row_count_and_monetary_reconciliation(db_session: Session):
    ctx = seed_golden_company(
        db_session,
        email="recon_csv@audit.test",
        include_standalone_cash_flow=True,
    )
    co = ctx["company"]
    exp_tx = load_expected_results()["reconciliation"]["transactions_import"]
    exp_cf = load_expected_results()["reconciliation"]["cash_flow_import"]

    # 1. Transactions CSV row count reconciliation: source == accepted + invalid + duplicate
    tx_job = ctx["tx_job"]
    assert tx_job.total_rows == exp_tx["source_total_rows"]
    assert tx_job.rows_imported == exp_tx["valid_rows"]
    assert tx_job.duplicate_rows == exp_tx["duplicate_rows"]
    assert tx_job.rows_rejected == exp_tx["rejected_rows"]
    assert tx_job.rows_imported + tx_job.rows_rejected == tx_job.total_rows
    assert tx_job.summary_metadata["cash_entries_generated"] == exp_tx["auto_generated_cash_entries"]

    # 2. Every rejected row is explicitly accounted for in import_errors with exact error_code
    db_errs = list(
        db_session.scalars(
            select(ImportErrorRecord)
            .where(ImportErrorRecord.import_job_id == tx_job.id)
            .order_by(ImportErrorRecord.row_number.asc())
        ).all()
    )
    actual_err_map = {str(e.row_number): e.error_code for e in db_errs}
    assert actual_err_map == exp_tx["error_codes_by_row"]

    # 3. Monetary reconciliation: Source CSV valid rows == Imported DB transactions
    with GOLDEN_TX_CSV.open("r", encoding="utf-8", newline="") as f:
        source_rows = list(csv.DictReader(f))
    assert len(source_rows) == exp_tx["source_total_rows"]

    db_txs = list(db_session.scalars(select(Transaction).where(Transaction.company_id == co.id)).all())
    assert len(db_txs) == exp_tx["valid_rows"]

    db_egp_all = sum((Decimal(str(t.amount)) for t in db_txs if t.currency == "EGP"), Decimal("0.00"))
    db_egp_posted = sum(
        (Decimal(str(t.amount)) for t in db_txs if t.currency == "EGP" and t.status == "posted"), Decimal("0.00")
    )
    db_egp_non_posted = sum(
        (Decimal(str(t.amount)) for t in db_txs if t.currency == "EGP" and t.status != "posted"), Decimal("0.00")
    )
    db_usd = sum((Decimal(str(t.amount)) for t in db_txs if t.currency == "USD"), Decimal("0.00"))
    db_eur = sum((Decimal(str(t.amount)) for t in db_txs if t.currency == "EUR"), Decimal("0.00"))

    assert f"{db_egp_all:.2f}" == exp_tx["accepted_egp_gross_sum_all_statuses"]
    assert f"{db_egp_posted:.2f}" == exp_tx["accepted_egp_posted_sum_all_types"]
    assert f"{db_egp_non_posted:.2f}" == exp_tx["accepted_egp_non_posted_sum"]
    assert db_egp_posted + db_egp_non_posted == db_egp_all
    assert f"{db_usd:.2f}" == exp_tx["accepted_usd_posted_sum"]
    assert f"{db_eur:.2f}" == exp_tx["accepted_eur_posted_sum"]

    # 4. Explain every difference between raw source numeric total and DB imported total
    rejected_row_nums = {int(k) for k in exp_tx["error_codes_by_row"].keys()}
    rejected_dup_sum = sum(
        (
            Decimal(source_rows[r - 1]["amount"]).quantize(Decimal("0.01"), ROUND_HALF_UP)
            for r in rejected_row_nums
            if exp_tx["error_codes_by_row"][str(r)] == "DUPLICATE_RECORD"
        ),
        Decimal("0.00"),
    )
    rejected_inv_sum = sum(
        (
            Decimal(source_rows[r - 1]["amount"]).quantize(Decimal("0.01"), ROUND_HALF_UP)
            for r in rejected_row_nums
            if exp_tx["error_codes_by_row"][str(r)] != "DUPLICATE_RECORD"
        ),
        Decimal("0.00"),
    )
    assert f"{rejected_dup_sum:.2f}" == exp_tx["rejected_duplicate_sum_egp"]
    assert f"{rejected_inv_sum:.2f}" == exp_tx["rejected_invalid_rows_numeric_sum"]

    source_gross_all = sum(
        (Decimal(r["amount"]).quantize(Decimal("0.01"), ROUND_HALF_UP) for r in source_rows),
        Decimal("0.00"),
    )
    db_gross_all = db_egp_all + db_usd + db_eur
    assert source_gross_all - rejected_dup_sum - rejected_inv_sum == db_gross_all

    # 5. Standalone Cash Flow CSV reconciliation
    cf_job = ctx["cf_job"]
    assert cf_job.total_rows == exp_cf["source_total_rows"]
    assert cf_job.rows_imported == exp_cf["valid_rows"]
    assert cf_job.duplicate_rows == exp_cf["duplicate_rows"]
    assert cf_job.rows_rejected == exp_cf["rejected_rows"]


def test_excel_multisheet_import_reconciles_identically_to_csv(db_session: Session):
    ctx_csv = seed_golden_company(
        db_session,
        email="parity_csv@audit.test",
        company_name="Parity CSV Co",
        include_cash_account_opening=True,
        include_standalone_cash_flow=True,
        use_excel=False,
    )
    ctx_xlsx = seed_golden_company(
        db_session,
        email="parity_xlsx@audit.test",
        company_name="Parity XLSX Co",
        include_cash_account_opening=True,
        include_standalone_cash_flow=True,
        use_excel=True,
    )

    assert ctx_xlsx["tx_job"].rows_imported == ctx_csv["tx_job"].rows_imported
    assert ctx_xlsx["tx_job"].rows_rejected == ctx_csv["tx_job"].rows_rejected
    assert ctx_xlsx["cf_job"].rows_imported == ctx_csv["cf_job"].rows_imported

    ov_csv = FinancialAnalyticsService.get_overview(
        db_session, ctx_csv["company"], date(2026, 1, 1), date(2026, 6, 30), "EGP"
    )
    ov_xlsx = FinancialAnalyticsService.get_overview(
        db_session, ctx_xlsx["company"], date(2026, 1, 1), date(2026, 6, 30), "EGP"
    )

    for metric in (
        "total_revenue",
        "operating_revenue",
        "non_operating_revenue",
        "total_expenses",
        "operating_expenses",
        "non_operating_expenses",
        "operating_profit",
        "net_profit",
        "profit_margin_pct",
        "total_adjustments",
        "cash_balance",
        "accounts_receivable",
        "accounts_payable",
    ):
        assert getattr(ov_xlsx, metric) == getattr(ov_csv, metric), f"Excel vs CSV mismatch on {metric}"


def test_reimporting_same_file_to_same_source_is_idempotent(db_session: Session):
    ctx = seed_golden_company(db_session, email="idemp@audit.test")
    co = ctx["company"]

    ov_before = FinancialAnalyticsService.get_overview(db_session, co, date(2026, 1, 1), date(2026, 6, 30), "EGP")
    tx_count_before = len(db_session.scalars(select(Transaction).where(Transaction.company_id == co.id)).all())
    cf_count_before = len(db_session.scalars(select(CashFlowEntry).where(CashFlowEntry.company_id == co.id)).all())

    # Re-import exact same Golden CSV into the SAME data_source
    raw_rows = load_rows_from_file(GOLDEN_TX_CSV, "csv")
    job2 = ImportJob(
        company_id=co.id,
        data_source_id=ctx["tx_source"].id,
        job_type="file_upload",
        target_entity="transactions",
        status="uploaded",
        original_filename=GOLDEN_TX_CSV.name,
        column_mapping=ctx["tx_mapping"],
    )
    db_session.add(job2)
    db_session.flush()
    job2, _ = execute_transactional_import(
        db_session, co, ctx["tx_source"], job2, raw_rows, ctx["tx_mapping"], target_entity="transactions"
    )

    assert job2.rows_imported == 0
    assert job2.duplicate_rows == 26  # 25 already in DB + 1 intra-file repeat
    assert job2.summary_metadata["cash_entries_generated"] == 0

    tx_count_after = len(db_session.scalars(select(Transaction).where(Transaction.company_id == co.id)).all())
    cf_count_after = len(db_session.scalars(select(CashFlowEntry).where(CashFlowEntry.company_id == co.id)).all())
    ov_after = FinancialAnalyticsService.get_overview(db_session, co, date(2026, 1, 1), date(2026, 6, 30), "EGP")

    assert tx_count_after == tx_count_before
    assert cf_count_after == cf_count_before
    assert ov_after.total_revenue == ov_before.total_revenue
    assert ov_after.net_profit == ov_before.net_profit
    assert ov_after.cash_balance == ov_before.cash_balance


def test_audit_reimporting_same_file_via_new_data_source_does_not_duplicate_financials(db_session: Session):
    """
    Strict audit check: In FileImportWizard.tsx, uploading the same CSV a second time creates
    a new DataSource (it does not pass data_source_id). Financial totals for a company must NOT
    double if a user accidentally re-uploads the exact same CSV with identical external_ids.
    """
    ctx = seed_golden_company(db_session, email="cross_src_dup@audit.test")
    co = ctx["company"]
    ov_before = FinancialAnalyticsService.get_overview(db_session, co, date(2026, 1, 1), date(2026, 6, 30), "EGP")

    # Simulate a second upload via FileImportWizard (new DataSource)
    second_ds = DataSource(company_id=co.id, name="Second Upload Same File", source_type="csv", status="configured")
    db_session.add(second_ds)
    db_session.flush()
    job2 = ImportJob(
        company_id=co.id,
        data_source_id=second_ds.id,
        job_type="file_upload",
        target_entity="transactions",
        status="uploaded",
        original_filename=GOLDEN_TX_CSV.name,
        column_mapping=ctx["tx_mapping"],
    )
    db_session.add(job2)
    db_session.flush()

    raw_rows = load_rows_from_file(GOLDEN_TX_CSV, "csv")
    execute_transactional_import(
        db_session, co, second_ds, job2, raw_rows, ctx["tx_mapping"], target_entity="transactions"
    )

    ov_after = FinancialAnalyticsService.get_overview(db_session, co, date(2026, 1, 1), date(2026, 6, 30), "EGP")
    assert ov_after.total_revenue == ov_before.total_revenue, (
        f"AUDIT FINDING: Re-uploading the identical CSV into a new DataSource doubled company revenue "
        f"({ov_before.total_revenue} -> {ov_after.total_revenue}) because deduplication is source-scoped "
        f"rather than company-scoped."
    )
