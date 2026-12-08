from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.models import Account, Budget, BudgetLine, Category, Company, DataSource, Department, ImportJob
from app.services.importer import (
    execute_transactional_import,
    inspect_uploaded_file,
    load_rows_from_file,
    suggest_column_mapping,
)
from tests.conftest import create_user_and_company

GOLDEN_DIR = Path(__file__).parent / "fixtures" / "golden"
GOLDEN_TX_CSV = GOLDEN_DIR / "golden_transactions.csv"
GOLDEN_CF_CSV = GOLDEN_DIR / "golden_cash_flow.csv"
GOLDEN_XLSX = GOLDEN_DIR / "golden_dataset.xlsx"
GOLDEN_BUDGETS_JSON = GOLDEN_DIR / "golden_budgets.json"
EXPECTED_RESULTS_JSON = GOLDEN_DIR / "expected_results.json"


def load_expected_results() -> dict[str, Any]:
    return json.loads(EXPECTED_RESULTS_JSON.read_text(encoding="utf-8"))


def load_golden_budgets_spec() -> dict[str, Any]:
    return json.loads(GOLDEN_BUDGETS_JSON.read_text(encoding="utf-8"))


def seed_golden_company(
    db: Session,
    email: str = "audit@golden.test",
    company_name: str = "Golden Audit Corp",
    include_standalone_cash_flow: bool = False,
    include_cash_account_opening: bool = False,
    include_budget: bool = False,
    use_excel: bool = False,
) -> dict[str, Any]:
    """
    Create an isolated company and ingest the Golden Dataset via SmartLedger's real
    importer pipeline, optionally adding the cash opening balance, standalone bank
    cash_flow_entries, and FY2026 monthly budget.
    """
    user, company, headers = create_user_and_company(db, email, company_name, "EGP")

    if include_cash_account_opening:
        budget_spec = load_golden_budgets_spec()
        db.add(
            Account(
                company_id=company.id,
                code="1010",
                name="Golden Operating Bank (EGP)",
                account_type="asset",
                sub_type="cash",
                currency="EGP",
                opening_balance=Decimal(budget_spec["cash_account_opening_egp"]),
                is_active=True,
            )
        )
        db.flush()

    tx_file = GOLDEN_XLSX if use_excel else GOLDEN_TX_CSV
    tx_type = "excel" if use_excel else "csv"
    tx_sheet = "Transactions" if use_excel else None

    tx_source = DataSource(
        company_id=company.id,
        name=f"Golden Transactions ({tx_type.upper()})",
        source_type=tx_type,
        status="configured",
    )
    db.add(tx_source)
    db.flush()

    _, _, cols, _, _ = inspect_uploaded_file(tx_file, tx_type, sheet_name=tx_sheet)
    tx_mapping = suggest_column_mapping(cols, "transactions")
    tx_job = ImportJob(
        company_id=company.id,
        data_source_id=tx_source.id,
        job_type="file_upload",
        target_entity="transactions",
        status="uploaded",
        original_filename=tx_file.name,
        sheet_name=tx_sheet,
        column_mapping=tx_mapping,
        created_by_user_id=user.id,
    )
    db.add(tx_job)
    db.flush()

    raw_tx_rows = load_rows_from_file(tx_file, tx_type, sheet_name=tx_sheet)
    tx_job, tx_errors = execute_transactional_import(
        db=db,
        company=company,
        data_source=tx_source,
        import_job=tx_job,
        raw_rows=raw_tx_rows,
        column_mapping=tx_mapping,
        target_entity="transactions",
        default_currency="EGP",
    )

    cf_source = None
    cf_job = None
    cf_errors: list[Any] = []
    if include_standalone_cash_flow:
        cf_file = GOLDEN_XLSX if use_excel else GOLDEN_CF_CSV
        cf_type = "excel" if use_excel else "csv"
        cf_sheet = "Cash_Flow_Entries" if use_excel else None

        cf_source = DataSource(
            company_id=company.id,
            name=f"Golden Bank Feed ({cf_type.upper()})",
            source_type=cf_type,
            status="configured",
        )
        db.add(cf_source)
        db.flush()

        _, _, cf_cols, _, _ = inspect_uploaded_file(cf_file, cf_type, sheet_name=cf_sheet)
        cf_mapping = suggest_column_mapping(cf_cols, "cash_flow_entries")
        cf_job = ImportJob(
            company_id=company.id,
            data_source_id=cf_source.id,
            job_type="file_upload",
            target_entity="cash_flow_entries",
            status="uploaded",
            original_filename=cf_file.name,
            sheet_name=cf_sheet,
            column_mapping=cf_mapping,
            created_by_user_id=user.id,
        )
        db.add(cf_job)
        db.flush()

        raw_cf_rows = load_rows_from_file(cf_file, cf_type, sheet_name=cf_sheet)
        cf_job, cf_errors = execute_transactional_import(
            db=db,
            company=company,
            data_source=cf_source,
            import_job=cf_job,
            raw_rows=raw_cf_rows,
            column_mapping=cf_mapping,
            target_entity="cash_flow_entries",
            default_currency="EGP",
        )

    budget = None
    if include_budget:
        spec = load_golden_budgets_spec()
        budget = Budget(
            company_id=company.id,
            name=spec["budget_name"],
            fiscal_year=spec["fiscal_year"],
            period_type=spec["period_type"],
            currency=spec["currency"],
            status=spec["status"],
        )
        db.add(budget)
        db.flush()

        for line in spec["lines"]:
            dept = db.scalars(
                select(Department).where(
                    and_(Department.company_id == company.id, Department.name == line["department"])
                )
            ).first()
            if dept is None:
                dept = Department(company_id=company.id, name=line["department"])
                db.add(dept)
                db.flush()

            cat = db.scalars(
                select(Category).where(
                    and_(
                        Category.company_id == company.id,
                        Category.name == line["category"],
                        Category.type == line["line_type"],
                    )
                )
            ).first()
            if cat is None:
                cat = Category(
                    company_id=company.id,
                    name=line["category"],
                    type=line["line_type"],
                    classification="operating",
                )
                db.add(cat)
                db.flush()

            db.add(
                BudgetLine(
                    company_id=company.id,
                    budget_id=budget.id,
                    department_id=dept.id,
                    category_id=cat.id,
                    line_type=line["line_type"],
                    period_start=date.fromisoformat(line["period_start"]),
                    period_end=date.fromisoformat(line["period_end"]),
                    planned_amount=Decimal(line["planned_amount"]),
                )
            )
        db.commit()

    return {
        "user": user,
        "company": company,
        "headers": headers,
        "tx_source": tx_source,
        "tx_job": tx_job,
        "tx_errors": tx_errors,
        "tx_mapping": tx_mapping,
        "cf_source": cf_source,
        "cf_job": cf_job,
        "cf_errors": cf_errors,
        "budget": budget,
    }
