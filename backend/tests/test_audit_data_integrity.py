"""
SmartLedger Financial Accuracy Audit — Data Integrity Tests.

Tests duplicate prevention, idempotency, invalid row rejection, sign conventions,
date boundaries, strict currency separation, Decimal precision, multi-tenant isolation,
database CHECK/UNIQUE constraints, missing values, empty datasets, and strict audit probes.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Budget, BudgetLine, CashFlowEntry, DataSource, ImportJob, Transaction
from app.services.analytics import FinancialAnalyticsService
from app.services.importer import (
    backfill_cash_entries_for_transactions,
    execute_transactional_import,
    validate_and_normalize_rows,
)
from tests.conftest import create_user_and_company
from tests.golden_helpers import load_expected_results, seed_golden_company


def test_date_boundaries_inclusive_start_end_and_year_rollover(db_session: Session):
    ctx = seed_golden_company(db_session, email="bounds@audit.test")
    co = ctx["company"]

    # Exact single-day boundary: 2025-12-31 (has unpaid rev 12,000 + unpaid exp 4,500)
    dec31 = FinancialAnalyticsService.get_overview(db_session, co, date(2025, 12, 31), date(2025, 12, 31), "EGP")
    assert dec31.total_revenue == "12000.00"
    assert dec31.total_expenses == "4500.00"
    assert dec31.net_profit == "7500.00"

    # Exact single-day boundary: 2026-01-01 (has paid rev 10,000.10, zero expenses)
    jan01 = FinancialAnalyticsService.get_overview(db_session, co, date(2026, 1, 1), date(2026, 1, 1), "EGP")
    assert jan01.total_revenue == "10000.10"
    assert jan01.total_expenses == "0.00"
    # Opening cash on 2026-01-01 includes 2025 net cash (32,000) + Jan 1 inflow (10,000.10) = 42,000.10
    assert jan01.cash_balance == "42000.10"

    # Exact single-day boundary: 2026-06-30 (has non-op tax expense 3,200.00)
    jun30 = FinancialAnalyticsService.get_overview(db_session, co, date(2026, 6, 30), date(2026, 6, 30), "EGP")
    assert jun30.total_revenue == "0.00"
    assert jun30.non_operating_expenses == "3200.00"

    # Future period 2027-01-01..2027-01-31 includes GLD-2027-001 (40,000.00) and excludes 2026
    jan27 = FinancialAnalyticsService.get_overview(db_session, co, date(2027, 1, 1), date(2027, 1, 31), "EGP")
    assert jan27.total_revenue == "40000.00"
    assert jan27.total_expenses == "0.00"


def test_strict_currency_separation_across_egp_usd_eur(db_session: Session):
    ctx = seed_golden_company(
        db_session,
        email="ccy@audit.test",
        include_cash_account_opening=True,
        include_standalone_cash_flow=True,
    )
    co = ctx["company"]
    periods = load_expected_results()["periods"]

    egp = FinancialAnalyticsService.get_overview(db_session, co, date(2026, 1, 1), date(2026, 6, 30), "EGP")
    usd = FinancialAnalyticsService.get_overview(db_session, co, date(2026, 1, 1), date(2026, 6, 30), "USD")
    eur = FinancialAnalyticsService.get_overview(db_session, co, date(2026, 1, 1), date(2026, 6, 30), "EUR")

    assert egp.total_revenue == periods["2026_H1_EGP"]["total_revenue"]
    assert egp.cash_balance == periods["2026_H1_EGP"]["combined_cash_flow"]["closing_balance"]
    assert egp.currency_warning is not None
    assert "USD" in egp.currency_warning and "EUR" in egp.currency_warning

    assert usd.total_revenue == periods["2026_H1_USD"]["total_revenue"]
    assert usd.total_expenses == periods["2026_H1_USD"]["total_expenses"]
    assert usd.net_profit == periods["2026_H1_USD"]["net_profit"]
    assert usd.accounts_payable == periods["2026_H1_USD"]["accounts_payable_as_of_end"]
    assert usd.cash_balance == periods["2026_H1_USD"]["combined_cash_balance"]

    assert eur.total_revenue == periods["2026_H1_EUR"]["total_revenue"]
    assert eur.total_expenses == periods["2026_H1_EUR"]["total_expenses"]
    assert eur.accounts_receivable == periods["2026_H1_EUR"]["accounts_receivable_as_of_end"]
    assert eur.cash_balance == periods["2026_H1_EUR"]["tx_only_cash_balance"]


def test_decimal_precision_round_half_up_and_large_monetary_values(db_session: Session):
    _, company, _ = create_user_and_company(db_session, "prec@audit.test", "Precision Corp", "EGP")
    ds = DataSource(company_id=company.id, name="Precision CSV", source_type="csv", status="configured")
    db_session.add(ds)
    db_session.flush()
    job = ImportJob(
        company_id=company.id,
        data_source_id=ds.id,
        job_type="file_upload",
        target_entity="transactions",
        status="uploaded",
    )
    db_session.add(job)
    db_session.flush()

    raw_rows = [
        {"id": "P1", "date": "2026-01-10", "type": "revenue", "desc": "Half-cent up 1", "amt": "100.005", "pay": "paid", "out": "0"},
        {"id": "P2", "date": "2026-01-11", "type": "revenue", "desc": "Half-cent up 2", "amt": "100.015", "pay": "paid", "out": "0"},
        {"id": "P3", "date": "2026-01-12", "type": "revenue", "desc": "Binary float trap A", "amt": "0.10", "pay": "paid", "out": "0"},
        {"id": "P4", "date": "2026-01-13", "type": "revenue", "desc": "Binary float trap B", "amt": "0.20", "pay": "paid", "out": "0"},
        {"id": "P5", "date": "2026-01-14", "type": "revenue", "desc": "Large enterprise sum", "amt": "999999999999.99", "pay": "paid", "out": "0"},
    ]
    mapping = {
        "source_row_id": "id",
        "transaction_date": "date",
        "type": "type",
        "description": "desc",
        "amount": "amt",
        "payment_status": "pay",
        "outstanding_amount": "out",
    }
    execute_transactional_import(db_session, company, ds, job, raw_rows, mapping)

    # 100.01 + 100.02 + 0.10 + 0.20 + 999999999999.99 = 1000000000200.32
    ov = FinancialAnalyticsService.get_overview(db_session, company, date(2026, 1, 1), date(2026, 1, 31), "EGP")
    assert ov.total_revenue == "1000000000200.32"
    assert ov.cash_balance == "1000000000200.32"


def test_database_check_and_unique_constraints_enforced(db_session: Session):
    _, company, _ = create_user_and_company(db_session, "const@audit.test", "Constraint Corp", "EGP")

    # 1. Negative transaction amount rejected by CHECK constraint
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(
                Transaction(
                    company_id=company.id,
                    transaction_date=date(2026, 1, 1),
                    type="revenue",
                    description="Negative amount",
                    amount=Decimal("-10.00"),
                    currency="EGP",
                )
            )
            db_session.flush()

    # 2. Invalid transaction type rejected
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(
                Transaction(
                    company_id=company.id,
                    transaction_date=date(2026, 1, 1),
                    type="transfer",
                    description="Invalid type",
                    amount=Decimal("10.00"),
                    currency="EGP",
                )
            )
            db_session.flush()

    # 3. Invalid cash flow direction rejected
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(
                CashFlowEntry(
                    company_id=company.id,
                    entry_date=date(2026, 1, 1),
                    direction="sideways",
                    amount=Decimal("10.00"),
                    currency="EGP",
                    description="Bad direction",
                )
            )
            db_session.flush()

    # 4. BudgetLine period_end < period_start rejected
    budget = Budget(company_id=company.id, name="Test", fiscal_year=2026, currency="EGP", status="active")
    db_session.add(budget)
    db_session.flush()
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(
                BudgetLine(
                    company_id=company.id,
                    budget_id=budget.id,
                    line_type="revenue",
                    period_start=date(2026, 3, 31),
                    period_end=date(2026, 3, 1),
                    planned_amount=Decimal("100.00"),
                )
            )
            db_session.flush()

    # 5. Unique (company_id, source_id, deduplication_key) enforced
    ds = DataSource(company_id=company.id, name="Unique Src", source_type="csv", status="active")
    db_session.add(ds)
    db_session.flush()
    db_session.add(
        Transaction(
            company_id=company.id,
            transaction_date=date(2026, 1, 1),
            type="revenue",
            description="First",
            amount=Decimal("50.00"),
            currency="EGP",
            source_id=ds.id,
            deduplication_key="dup-key-1",
        )
    )
    db_session.flush()
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(
                Transaction(
                    company_id=company.id,
                    transaction_date=date(2026, 1, 1),
                    type="revenue",
                    description="Duplicate",
                    amount=Decimal("50.00"),
                    currency="EGP",
                    source_id=ds.id,
                    deduplication_key="dup-key-1",
                )
            )
            db_session.flush()


def test_empty_dataset_and_missing_optional_dimensions(db_session: Session):
    _, empty_co, _ = create_user_and_company(db_session, "empty@audit.test", "Empty Co", "EGP")

    ov = FinancialAnalyticsService.get_overview(db_session, empty_co, date(2026, 1, 1), date(2026, 12, 31), "EGP")
    assert ov.has_data is False
    assert ov.total_revenue == "0.00"
    assert ov.total_expenses == "0.00"
    assert ov.operating_profit == "0.00"
    assert ov.net_profit == "0.00"
    assert ov.profit_margin_pct is None
    assert ov.operating_margin_pct is None
    assert ov.cash_balance == "0.00"
    assert ov.accounts_receivable == "0.00"
    assert ov.accounts_payable == "0.00"

    cf = FinancialAnalyticsService.get_cash_flow_analytics(
        db_session, empty_co, date(2026, 1, 1), date(2026, 12, 31), "EGP"
    )
    assert cf.has_data is False
    assert cf.closing_balance == "0.00"

    bva = FinancialAnalyticsService.get_budget_vs_actual(
        db_session, empty_co, date(2026, 1, 1), date(2026, 12, 31), "EGP"
    )
    assert bva.has_budget is False
    assert bva.missing_budget_message is not None

    # Transaction with missing department, category, customer, vendor -> falls back cleanly
    db_session.add(
        Transaction(
            company_id=empty_co.id,
            transaction_date=date(2026, 2, 10),
            type="expense",
            description="Unassigned misc expense",
            amount=Decimal("250.00"),
            currency="EGP",
            status="posted",
            payment_status="paid",
        )
    )
    db_session.commit()
    ov2 = FinancialAnalyticsService.get_overview(db_session, empty_co, date(2026, 2, 1), date(2026, 2, 28), "EGP")
    assert ov2.has_data is True
    assert ov2.expense_by_department[0].name == "Unassigned"
    assert ov2.expense_by_department[0].amount == "250.00"


def test_company_level_data_isolation_for_golden_datasets(db_session: Session):
    ctx_a = seed_golden_company(db_session, email="iso_a@audit.test", company_name="Iso Alpha")
    _, co_b, _ = create_user_and_company(db_session, "iso_b@audit.test", "Iso Beta", "EGP")
    db_session.add(
        Transaction(
            company_id=co_b.id,
            transaction_date=date(2026, 2, 1),
            type="revenue",
            description="Beta only revenue",
            amount=Decimal("777.00"),
            currency="EGP",
            status="posted",
            payment_status="paid",
        )
    )
    db_session.commit()

    # Backfill scoped to Company B must NOT touch Company A
    assert backfill_cash_entries_for_transactions(db_session, company_id=co_b.id) == 0

    ov_a = FinancialAnalyticsService.get_overview(
        db_session, ctx_a["company"], date(2026, 1, 1), date(2026, 6, 30), "EGP"
    )
    ov_b = FinancialAnalyticsService.get_overview(
        db_session, co_b, date(2026, 1, 1), date(2026, 6, 30), "EGP"
    )
    assert ov_a.total_revenue == load_expected_results()["periods"]["2026_H1_EGP"]["total_revenue"]
    assert ov_b.total_revenue == "777.00"
    assert ov_b.total_expenses == "0.00"


def test_audit_importer_rejects_outstanding_amount_exceeding_amount(db_session: Session):
    """
    Strict audit check: an invoice with amount=1000.00 and outstanding_amount=1500.00
    is financially invalid (open balance cannot exceed invoice face value) and must be rejected.
    """
    _, company, _ = create_user_and_company(db_session, "outgt@audit.test", "OutGt Corp", "EGP")
    ds = DataSource(company_id=company.id, name="OutGt CSV", source_type="csv", status="configured")
    db_session.add(ds)
    db_session.flush()

    raw_rows = [
        {
            "id": "BAD-OUT-1",
            "date": "2026-03-01",
            "type": "revenue",
            "desc": "Outstanding exceeds invoice amount",
            "amt": "1000.00",
            "pay": "partially_paid",
            "out": "1500.00",
        }
    ]
    mapping = {
        "source_row_id": "id",
        "transaction_date": "date",
        "type": "type",
        "description": "desc",
        "amount": "amt",
        "payment_status": "pay",
        "outstanding_amount": "out",
    }
    preview, valid_records, errors = validate_and_normalize_rows(db_session, company, ds.id, raw_rows, mapping)
    assert len(valid_records) == 0 and preview[0].status == "invalid", (
        "AUDIT FINDING: Importer accepted outstanding_amount (1500.00) > amount (1000.00) without validation error."
    )


def test_audit_paid_status_with_nonzero_outstanding_conserves_ar_plus_cash(db_session: Session):
    """
    Strict audit check (Money Conservation Invariant):
    For any posted revenue invoice, Cash Collected + Accounts Receivable MUST equal Invoice Amount.
    If a row has payment_status='paid' and outstanding_amount=200.00 on amount=1000.00,
    either the importer must reject the contradictory row OR AR + Cash must equal 1000.00.
    """
    _, company, _ = create_user_and_company(db_session, "conserve@audit.test", "Conserve Corp", "EGP")
    ds = DataSource(company_id=company.id, name="Conserve CSV", source_type="csv", status="configured")
    db_session.add(ds)
    db_session.flush()
    job = ImportJob(
        company_id=company.id,
        data_source_id=ds.id,
        job_type="file_upload",
        target_entity="transactions",
        status="uploaded",
    )
    db_session.add(job)
    db_session.flush()

    raw_rows = [
        {
            "id": "CONTR-1",
            "date": "2026-03-05",
            "type": "revenue",
            "desc": "Contradictory paid with 200 outstanding",
            "amt": "1000.00",
            "pay": "paid",
            "out": "200.00",
        }
    ]
    mapping = {
        "source_row_id": "id",
        "transaction_date": "date",
        "type": "type",
        "description": "desc",
        "amount": "amt",
        "payment_status": "pay",
        "outstanding_amount": "out",
    }
    job, _ = execute_transactional_import(db_session, company, ds, job, raw_rows, mapping)
    if job.rows_imported == 1:
        ov = FinancialAnalyticsService.get_overview(db_session, company, date(2026, 3, 1), date(2026, 3, 31), "EGP")
        total_accounted = Decimal(ov.cash_balance) + Decimal(ov.accounts_receivable)
        assert total_accounted == Decimal("1000.00"), (
            f"AUDIT FINDING: Money conservation violated for paid row with non-zero outstanding_amount! "
            f"Invoice=1000.00, Cash={ov.cash_balance}, AR={ov.accounts_receivable}, "
            f"Cash+AR={total_accounted} (200.00 vanished)."
        )
