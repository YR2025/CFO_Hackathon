from __future__ import annotations

import csv
import hashlib
import io
import uuid
from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.models import Account, BudgetLine, CashFlowEntry, Company, Transaction
from app.schemas.ingestion import (
    ImportErrorItem,
    ImportReconciliationSummary,
    PreviewRowResult,
    TransformOptions,
)
from app.services.import_engine.registry import assert_dataset_supported, normalize_dataset_type
from app.services.import_engine.transformer import (
    QUANT,
    ZERO,
    default_period_end,
    is_empty,
    normalize_currency,
    normalize_reference,
    normalize_whitespace,
    parse_boolean_strict,
    parse_date_strict,
    parse_decimal_strict,
)

VALID_TX_TYPES = {
    "revenue": "revenue",
    "income": "revenue",
    "sale": "revenue",
    "sales": "revenue",
    "expense": "expense",
    "cost": "expense",
    "bill": "expense",
    "adjustment": "adjustment",
}

VALID_CF_DIRECTIONS = {
    "inflow": "inflow",
    "in": "inflow",
    "receipt": "inflow",
    "credit": "inflow",
    "cr": "inflow",
    "deposit": "inflow",
    "outflow": "outflow",
    "out": "outflow",
    "payment": "outflow",
    "disbursement": "outflow",
    "debit": "outflow",
    "dr": "outflow",
    "withdrawal": "outflow",
}

VALID_ACCOUNT_TYPES = {
    "asset": "asset",
    "assets": "asset",
    "liability": "liability",
    "liabilities": "liability",
    "equity": "equity",
    "capital": "equity",
    "revenue": "revenue",
    "income": "revenue",
    "expense": "expense",
    "expenses": "expense",
    "cost": "expense",
}

VALID_BUDGET_LINE_TYPES = {
    "revenue": "revenue",
    "income": "revenue",
    "sales": "revenue",
    "expense": "expense",
    "expenses": "expense",
    "cost": "expense",
}

VALID_STATUSES = {"posted", "draft", "void", "pending"}
VALID_CF_STATUSES = {"posted", "void", "pending"}
VALID_PAYMENT_STATUSES = {"unpaid", "partially_paid", "paid", "not_applicable"}
VALID_CLASSIFICATIONS = {"operating", "non_operating"}


def compute_flexible_dedup_key(
    dataset_type: str,
    source_row_id: str | None,
    normalized: dict[str, Any],
) -> str:
    """
    Deterministic deduplication key compatible with existing SmartLedger transaction & cash flow hashes.
    Never deduplicates solely on date + amount — includes entity type, currency, reference, and description
    when no explicit external_id (source_row_id) is provided.
    """
    # Preserve exact legacy key prefix for transactions & bank_statements (cash_flow_entries)
    legacy_entity = "cash_flow_entries" if dataset_type == "bank_statements" else dataset_type
    if source_row_id:
        raw = f"{legacy_entity}|rowid|{source_row_id.strip()}"
    elif dataset_type == "bank_statements":
        raw = "|".join(
            [
                "cf",
                str(normalized.get("entry_date", "")),
                str(normalized.get("direction", "")),
                str(normalized.get("amount", "")),
                str(normalized.get("currency", "")),
                str(normalized.get("reference_number") or ""),
                str(normalized.get("description", "")).lower(),
            ]
        )
    elif dataset_type == "budgets":
        raw = "|".join(
            [
                "bgt",
                str(normalized.get("budget_name", "")).lower(),
                str(normalized.get("fiscal_year", "")),
                str(normalized.get("period_start", "")),
                str(normalized.get("period_end", "")),
                str(normalized.get("line_type", "")),
                str(normalized.get("department") or "").lower(),
                str(normalized.get("category") or "").lower(),
                str(normalized.get("planned_amount", "")),
                str(normalized.get("currency", "")),
            ]
        )
    elif dataset_type == "chart_of_accounts":
        raw = f"coa|code|{str(normalized.get('code', '')).strip().upper()}"
    else:
        raw = "|".join(
            [
                "tx",
                str(normalized.get("transaction_date", "")),
                str(normalized.get("type", "")),
                str(normalized.get("amount", "")),
                str(normalized.get("currency", "")),
                str(normalized.get("reference_number") or ""),
                str(normalized.get("description", "")).lower(),
            ]
        )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:64]


def _load_existing_dedup_keys(
    db: Session,
    company_id: uuid.UUID,
    data_source_id: uuid.UUID,
    dataset_type: str,
) -> tuple[set[str], set[str]]:
    """Return (existing_source_keys, existing_account_codes_upper)."""
    if dataset_type == "bank_statements":
        keys = set(
            db.scalars(
                select(CashFlowEntry.deduplication_key).where(
                    and_(
                        CashFlowEntry.company_id == company_id,
                        CashFlowEntry.source_id == data_source_id,
                        CashFlowEntry.deduplication_key.is_not(None),
                    )
                )
            ).all()
        )
        return keys, set()
    if dataset_type == "budgets":
        keys = set(
            db.scalars(
                select(BudgetLine.deduplication_key).where(
                    and_(
                        BudgetLine.company_id == company_id,
                        BudgetLine.source_id == data_source_id,
                        BudgetLine.deduplication_key.is_not(None),
                    )
                )
            ).all()
        )
        return keys, set()
    if dataset_type == "chart_of_accounts":
        codes = {
            c.strip().upper()
            for c in db.scalars(select(Account.code).where(Account.company_id == company_id)).all()
            if c
        }
        return set(), codes
    # transactions
    keys = set(
        db.scalars(
            select(Transaction.deduplication_key).where(
                and_(
                    Transaction.company_id == company_id,
                    Transaction.source_id == data_source_id,
                    Transaction.deduplication_key.is_not(None),
                )
            )
        ).all()
    )
    return keys, set()


def _resolve_debit_credit_or_amount(
    get_mapped,
    raw_row: dict[str, Any],
    opts: TransformOptions,
    dataset_type: str,
    add_issue,
) -> tuple[Decimal | None, Decimal | None, str | None]:
    """
    Resolve (exact_raw_decimal, quantized_decimal, inferred_direction_or_type)
    from either mapped 'amount' OR mapped 'debit'/'credit' columns.
    """
    raw_amt_val = get_mapped(raw_row, "amount")
    raw_debit_val = get_mapped(raw_row, "debit")
    raw_credit_val = get_mapped(raw_row, "credit")

    has_dc_values = not is_empty(raw_debit_val) or not is_empty(raw_credit_val)
    if is_empty(raw_amt_val) and has_dc_values:
        d_raw, d_q, d_err = (ZERO, ZERO, None) if is_empty(raw_debit_val) else parse_decimal_strict(
            raw_debit_val, opts.decimal_separator, opts.thousand_separator
        )
        c_raw, c_q, c_err = (ZERO, ZERO, None) if is_empty(raw_credit_val) else parse_decimal_strict(
            raw_credit_val, opts.decimal_separator, opts.thousand_separator
        )
        if d_err:
            add_issue("debit", "error", d_err, f"Invalid debit value '{raw_debit_val}'.", "Use a valid decimal number.")
            return None, None, None
        if c_err:
            add_issue("credit", "error", c_err, f"Invalid credit value '{raw_credit_val}'.", "Use a valid decimal number.")
            return None, None, None
        assert d_raw is not None and c_raw is not None and d_q is not None and c_q is not None
        if d_q < ZERO or c_q < ZERO:
            add_issue("debit", "error", "NEGATIVE_DEBIT_CREDIT", "Debit and Credit columns must be non-negative.", "Use positive numbers in Debit/Credit columns.")
            return None, None, None
        if d_q > ZERO and c_q > ZERO:
            add_issue("debit", "error", "BOTH_DEBIT_AND_CREDIT", "Both Debit and Credit are non-zero on the same row.", "Split into two rows or clear one side.")
            return None, None, None
        if d_q == ZERO and c_q == ZERO:
            add_issue("amount", "error", "MISSING_AMOUNT", "Both Debit and Credit are empty or zero.", "Provide a non-zero Debit or Credit amount.")
            return None, None, None
        if d_q > ZERO:
            inferred = "outflow" if dataset_type == "bank_statements" else "expense"
            return d_raw, d_q, inferred
        inferred = "inflow" if dataset_type == "bank_statements" else "revenue"
        return c_raw, c_q, inferred

    raw_dec, q_dec, amt_err = parse_decimal_strict(
        raw_amt_val, opts.decimal_separator, opts.thousand_separator
    )
    if amt_err:
        add_issue(
            "amount",
            "error",
            "INVALID_AMOUNT",
            f"Missing or non-numeric amount '{raw_amt_val}'.",
            "Provide a valid numeric value matching the selected decimal separator.",
        )
        return None, None, None
    return raw_dec, q_dec, None


def validate_dataset_rows(
    db: Session,
    company: Company,
    data_source_id: uuid.UUID,
    raw_rows: list[dict[str, Any]],
    column_mapping: dict[str, str],
    dataset_type: str = "transactions",
    default_currency: str | None = None,
    transform_options: TransformOptions | None = None,
) -> tuple[list[PreviewRowResult], list[dict[str, Any]], list[ImportErrorItem], ImportReconciliationSummary]:
    """
    Reusable validation, transformation, duplicate detection, and reconciliation pipeline
    supporting Transactions, Bank Statements, Budgets, and Chart of Accounts.
    Returns (preview_results, importable_normalized_records, all_issues, reconciliation_summary).
    """
    resolved_type = normalize_dataset_type(dataset_type)
    assert_dataset_supported(resolved_type)

    opts = transform_options or TransformOptions()
    if transform_options is not None:
        # Never silently assume a currency in flexible mode when user left default_currency unset
        raw_fb = opts.default_currency or default_currency
        fallback_currency: str | None = raw_fb.strip().upper() if raw_fb and raw_fb.strip() else None
    else:
        fallback_currency = (default_currency or company.base_currency).upper()
    existing_keys, existing_acct_codes = _load_existing_dedup_keys(db, company.id, data_source_id, resolved_type)

    seen_in_batch: set[str] = set()
    seen_acct_codes_batch: set[str] = set()
    # Track (date, amount, currency) for near-duplicate warning review (never auto-merged!)
    seen_date_amt_review: dict[tuple[str, str, str], int] = {}

    preview_results: list[PreviewRowResult] = []
    importable_records: list[dict[str, Any]] = []
    all_issues: list[ImportErrorItem] = []

    # Reconciliation accumulators per currency
    src_total_ccy: dict[str, Decimal] = defaultdict(lambda: ZERO)
    acc_total_ccy: dict[str, Decimal] = defaultdict(lambda: ZERO)
    rej_inv_ccy: dict[str, Decimal] = defaultdict(lambda: ZERO)
    rej_dup_ccy: dict[str, Decimal] = defaultdict(lambda: ZERO)
    round_delta_ccy: dict[str, Decimal] = defaultdict(lambda: ZERO)

    valid_count = 0
    warning_count = 0
    error_count = 0
    duplicate_count = 0

    def get_mapped(row: dict[str, Any], target_key: str) -> Any:
        src_col = column_mapping.get(target_key)
        if not src_col:
            return None
        return row.get(src_col)

    for idx, raw_row in enumerate(raw_rows, start=1):
        row_issues: list[ImportErrorItem] = []
        source_row_id = normalize_whitespace(get_mapped(raw_row, "source_row_id"))

        def add_issue(
            field: str,
            severity: str,
            code: str,
            msg: str,
            suggestion: str | None = None,
        ) -> None:
            row_issues.append(
                ImportErrorItem(
                    row_number=idx,
                    source_row_id=source_row_id,
                    field_name=field,
                    severity="warning" if severity == "warning" else "error",
                    error_code=code,
                    error_message=msg,
                    suggested_correction=suggestion,
                    raw_row_data=raw_row,
                )
            )

        row_raw_amount: Decimal | None = None
        row_quant_amount: Decimal | None = None
        row_currency: str = fallback_currency or "UNKNOWN"
        normalized: dict[str, Any] | None = None
        review_sig: tuple[str, str, str] | None = None

        def check_currency(raw_ccy: Any) -> str | None:
            curr, ccy_err = normalize_currency(raw_ccy, fallback_currency)
            if ccy_err == "MISSING_CURRENCY":
                add_issue(
                    "currency",
                    "error",
                    "MISSING_CURRENCY",
                    "Currency is missing and no explicit default currency was configured.",
                    f"Provide a 3-letter ISO code or explicitly set Default Currency (e.g. '{company.base_currency}').",
                )
                return None
            if ccy_err or curr is None:
                add_issue(
                    "currency",
                    "error",
                    "INVALID_CURRENCY",
                    f"Currency '{raw_ccy}' must be a 3-letter ISO code.",
                    f"Use '{fallback_currency or company.base_currency}'.",
                )
                return None
            return curr

        # ---------------- BANK STATEMENTS (cash_flow_entries) ----------------
        if resolved_type == "bank_statements":
            dt, dt_err = parse_date_strict(get_mapped(raw_row, "entry_date"), opts.date_format)
            if dt_err == "AMBIGUOUS_DATE_FORMAT":
                add_issue(
                    "entry_date",
                    "error",
                    "AMBIGUOUS_DATE_FORMAT",
                    f"Ambiguous date '{get_mapped(raw_row, 'entry_date')}' could be DD/MM/YYYY or MM/DD/YYYY.",
                    "Select an explicit Date Format in Transformation Settings.",
                )
            elif dt is None:
                add_issue("entry_date", "error", "INVALID_DATE", "Missing or invalid cash movement date.", "Use YYYY-MM-DD or match your selected date format.")

            raw_dec, q_dec, dc_dir = _resolve_debit_credit_or_amount(get_mapped, raw_row, opts, resolved_type, add_issue)
            raw_dir = normalize_whitespace(get_mapped(raw_row, "direction"))
            direction = VALID_CF_DIRECTIONS.get(raw_dir.lower()) if raw_dir else dc_dir

            if raw_dec is not None and q_dec is not None:
                if q_dec < ZERO:
                    if opts.negative_handling in ("convert_type", "allow_signed"):
                        direction = "outflow"
                        raw_dec = abs(raw_dec)
                        q_dec = abs(q_dec)
                        add_issue(
                            "amount",
                            "warning",
                            "NEGATIVE_CONVERTED_OUTFLOW",
                            "Negative bank statement amount converted to positive outflow.",
                            f"Stored as outflow {q_dec:.2f}",
                        )
                    else:
                        add_issue(
                            "amount",
                            "error",
                            "NEGATIVE_AMOUNT",
                            "Amount must be non-negative; specify outflow in direction or enable negative conversion.",
                            "Enable 'Convert Negative Signs' in Transformation Settings or use Debit/Credit columns.",
                        )
                elif q_dec > ZERO and direction is None and opts.negative_handling in ("convert_type", "allow_signed"):
                    direction = "inflow"
                if raw_dec != q_dec and q_dec >= ZERO:
                    add_issue(
                        "amount",
                        "warning",
                        "AMOUNT_ROUNDED",
                        f"Amount {raw_dec} rounded to 2 decimal places ({q_dec:.2f}, ROUND_HALF_UP).",
                        f"{q_dec:.2f}",
                    )
                row_raw_amount = raw_dec
                row_quant_amount = q_dec

            if direction is None:
                add_issue(
                    "direction",
                    "error",
                    "INVALID_DIRECTION",
                    f"Invalid or missing direction '{raw_dir}'. Expected inflow or outflow (or Debit/Credit columns).",
                    "Map Direction or separate Debit/Credit columns.",
                )

            desc = normalize_whitespace(get_mapped(raw_row, "description"))
            if not desc:
                add_issue("description", "error", "MISSING_DESCRIPTION", "Description is required.", "Provide a narration or payee description.")

            curr = check_currency(get_mapped(raw_row, "currency"))
            if curr is not None:
                row_currency = curr

            status = (normalize_whitespace(get_mapped(raw_row, "status")) or "posted").lower()
            if status not in VALID_CF_STATUSES:
                add_issue("status", "error", "INVALID_STATUS", f"Status '{status}' must be posted, pending, or void.", "Use 'posted'.")

            has_errors = any(i.severity == "error" for i in row_issues)
            if not has_errors and dt is not None and q_dec is not None and direction is not None and desc is not None:
                normalized = {
                    "row_number": idx,
                    "entry_date": dt.isoformat(),
                    "direction": direction,
                    "amount": f"{q_dec:.2f}",
                    "currency": row_currency,
                    "category": (normalize_whitespace(get_mapped(raw_row, "category")) or "operating").lower(),
                    "description": desc,
                    "payment_method": normalize_whitespace(get_mapped(raw_row, "payment_method")),
                    "reference_number": normalize_reference(get_mapped(raw_row, "reference_number")),
                    "account_code": normalize_whitespace(get_mapped(raw_row, "account_code")),
                    "customer": normalize_whitespace(get_mapped(raw_row, "customer")),
                    "vendor": normalize_whitespace(get_mapped(raw_row, "vendor")),
                    "status": status,
                    "source_row_id": source_row_id or f"row-{idx}",
                    "raw_row": raw_row,
                }
                review_sig = (dt.isoformat(), f"{q_dec:.2f}", row_currency)

        # ---------------- BUDGETS (budgets + budget_lines) ----------------
        elif resolved_type == "budgets":
            p_start, ps_err = parse_date_strict(get_mapped(raw_row, "period_start"), opts.date_format)
            if ps_err == "AMBIGUOUS_DATE_FORMAT":
                add_issue("period_start", "error", "AMBIGUOUS_DATE_FORMAT", f"Ambiguous period start date '{get_mapped(raw_row, 'period_start')}'.", "Select an explicit Date Format.")
            elif p_start is None:
                add_issue("period_start", "error", "INVALID_DATE", "Missing or invalid budget period_start date.", "Use YYYY-MM-DD.")

            raw_pe = get_mapped(raw_row, "period_end")
            if is_empty(raw_pe):
                p_end = default_period_end(p_start, opts.budget_period_type) if p_start else None
            else:
                p_end, pe_err = parse_date_strict(raw_pe, opts.date_format)
                if pe_err == "AMBIGUOUS_DATE_FORMAT":
                    add_issue("period_end", "error", "AMBIGUOUS_DATE_FORMAT", f"Ambiguous period end date '{raw_pe}'.", "Select an explicit Date Format.")
                elif p_end is None:
                    add_issue("period_end", "error", "INVALID_DATE", "Invalid budget period_end date.", "Use YYYY-MM-DD.")

            if p_start and p_end and p_end < p_start:
                add_issue("period_end", "error", "INVALID_PERIOD_RANGE", "period_end cannot precede period_start.", f"Set period_end >= {p_start.isoformat()}.")

            raw_lt = normalize_whitespace(get_mapped(raw_row, "line_type"))
            line_type = VALID_BUDGET_LINE_TYPES.get(raw_lt.lower()) if raw_lt else None
            if line_type is None:
                add_issue("line_type", "error", "INVALID_LINE_TYPE", f"Invalid line_type '{raw_lt}'. Expected revenue or expense.", "Use 'revenue' or 'expense'.")

            raw_dec, q_dec, amt_err = parse_decimal_strict(
                get_mapped(raw_row, "planned_amount"), opts.decimal_separator, opts.thousand_separator
            )
            if amt_err or raw_dec is None or q_dec is None:
                add_issue("planned_amount", "error", "INVALID_AMOUNT", "Missing or non-numeric planned_amount.", "Provide a non-negative decimal.")
            elif q_dec < ZERO:
                add_issue("planned_amount", "error", "NEGATIVE_AMOUNT", "Budget planned_amount must be non-negative.", "Use a non-negative planned amount.")
            else:
                if raw_dec != q_dec:
                    add_issue("planned_amount", "warning", "AMOUNT_ROUNDED", f"Planned amount {raw_dec} rounded to {q_dec:.2f}.", f"{q_dec:.2f}")
                row_raw_amount = raw_dec
                row_quant_amount = q_dec

            curr = check_currency(get_mapped(raw_row, "currency"))
            if curr is not None:
                row_currency = curr

            raw_fy = normalize_whitespace(get_mapped(raw_row, "fiscal_year"))
            fiscal_year: int | None = opts.fiscal_year
            if raw_fy:
                try:
                    fiscal_year = int(Decimal(raw_fy))
                except Exception:
                    add_issue("fiscal_year", "error", "INVALID_FISCAL_YEAR", f"Invalid fiscal_year '{raw_fy}'.", "Use a 4-digit year e.g. 2026.")
            elif fiscal_year is None and p_start is not None:
                fiscal_year = p_start.year

            budget_name = (
                normalize_whitespace(get_mapped(raw_row, "budget_name"))
                or opts.budget_name
                or (f"FY {fiscal_year} Imported Budget ({row_currency})" if fiscal_year else f"Imported Budget ({row_currency})")
            )

            has_errors = any(i.severity == "error" for i in row_issues)
            if not has_errors and p_start and p_end and line_type and q_dec is not None and fiscal_year is not None:
                normalized = {
                    "row_number": idx,
                    "budget_name": budget_name,
                    "fiscal_year": fiscal_year,
                    "period_type": opts.budget_period_type,
                    "period_start": p_start.isoformat(),
                    "period_end": p_end.isoformat(),
                    "line_type": line_type,
                    "planned_amount": f"{q_dec:.2f}",
                    "currency": row_currency,
                    "department": normalize_whitespace(get_mapped(raw_row, "department")),
                    "category": normalize_whitespace(get_mapped(raw_row, "category")),
                    "notes": normalize_whitespace(get_mapped(raw_row, "notes")),
                    "source_row_id": source_row_id or f"row-{idx}",
                    "raw_row": raw_row,
                }

        # ---------------- CHART OF ACCOUNTS (accounts) ----------------
        elif resolved_type == "chart_of_accounts":
            code = normalize_whitespace(get_mapped(raw_row, "code"))
            if not code:
                add_issue("code", "error", "MISSING_ACCOUNT_CODE", "Account code is required.", "Provide a unique account code e.g. 1010.")
            elif len(code) > 40:
                add_issue("code", "error", "ACCOUNT_CODE_TOO_LONG", "Account code must be 40 characters or fewer.")

            name = normalize_whitespace(get_mapped(raw_row, "name"))
            if not name:
                add_issue("name", "error", "MISSING_ACCOUNT_NAME", "Account name is required.")

            raw_at = normalize_whitespace(get_mapped(raw_row, "account_type"))
            acct_type = VALID_ACCOUNT_TYPES.get(raw_at.lower()) if raw_at else None
            if acct_type is None:
                add_issue(
                    "account_type",
                    "error",
                    "INVALID_ACCOUNT_TYPE",
                    f"Invalid account_type '{raw_at}'. Expected asset, liability, equity, revenue, or expense.",
                    "Use one of: asset, liability, equity, revenue, expense.",
                )

            curr = check_currency(get_mapped(raw_row, "currency"))
            if curr is not None:
                row_currency = curr

            raw_ob = get_mapped(raw_row, "opening_balance")
            if is_empty(raw_ob):
                raw_dec, q_dec = ZERO, ZERO
            else:
                raw_dec, q_dec, ob_err = parse_decimal_strict(raw_ob, opts.decimal_separator, opts.thousand_separator)
                if ob_err or raw_dec is None or q_dec is None:
                    add_issue("opening_balance", "error", "INVALID_AMOUNT", f"Invalid opening_balance '{raw_ob}'.", "Provide a valid decimal number.")
                elif raw_dec != q_dec:
                    add_issue("opening_balance", "warning", "AMOUNT_ROUNDED", f"Opening balance {raw_dec} rounded to {q_dec:.2f}.", f"{q_dec:.2f}")
            if raw_dec is not None and q_dec is not None:
                row_raw_amount = raw_dec
                row_quant_amount = q_dec

            is_active, bool_err = parse_boolean_strict(get_mapped(raw_row, "is_active"), default=True)
            if bool_err or is_active is None:
                add_issue("is_active", "error", "INVALID_BOOLEAN", f"Invalid is_active flag '{get_mapped(raw_row, 'is_active')}'.", "Use true or false.")

            has_errors = any(i.severity == "error" for i in row_issues)
            if not has_errors and code and name and acct_type and q_dec is not None and is_active is not None:
                normalized = {
                    "row_number": idx,
                    "code": code,
                    "name": name,
                    "account_type": acct_type,
                    "sub_type": normalize_whitespace(get_mapped(raw_row, "sub_type")),
                    "currency": row_currency,
                    "opening_balance": f"{q_dec:.2f}",
                    "is_active": is_active,
                    "source_row_id": source_row_id or f"row-{idx}",
                    "raw_row": raw_row,
                }

        # ---------------- FINANCIAL TRANSACTIONS (transactions) ----------------
        else:
            dt, dt_err = parse_date_strict(get_mapped(raw_row, "transaction_date"), opts.date_format)
            if dt_err == "AMBIGUOUS_DATE_FORMAT":
                add_issue(
                    "transaction_date",
                    "error",
                    "AMBIGUOUS_DATE_FORMAT",
                    f"Ambiguous date '{get_mapped(raw_row, 'transaction_date')}' could be DD/MM/YYYY or MM/DD/YYYY.",
                    "Select an explicit Date Format in Transformation Settings.",
                )
            elif dt is None:
                add_issue("transaction_date", "error", "INVALID_DATE", "Missing or invalid transaction date.", "Use YYYY-MM-DD or select matching date format.")

            raw_dec, q_dec, dc_type = _resolve_debit_credit_or_amount(get_mapped, raw_row, opts, resolved_type, add_issue)
            raw_type = normalize_whitespace(get_mapped(raw_row, "type"))
            tx_type = VALID_TX_TYPES.get(raw_type.lower()) if raw_type else dc_type

            if raw_dec is not None and q_dec is not None:
                if q_dec < ZERO:
                    if opts.negative_handling == "convert_type":
                        raw_dec = abs(raw_dec)
                        q_dec = abs(q_dec)
                        if tx_type == "revenue":
                            tx_type = "adjustment"
                            add_issue("amount", "warning", "NEGATIVE_CONVERTED_TYPE", "Negative revenue converted to positive adjustment.", f"Stored as adjustment {q_dec:.2f}")
                        else:
                            tx_type = tx_type or "expense"
                            add_issue("amount", "warning", "NEGATIVE_CONVERTED_TYPE", f"Negative amount normalized to positive {tx_type}.", f"{q_dec:.2f}")
                    else:
                        add_issue(
                            "amount",
                            "error",
                            "NEGATIVE_AMOUNT",
                            "Amount must be non-negative; classify expenses via type='expense'.",
                            "Use a non-negative amount or select negative conversion in Transformation Settings.",
                        )
                elif raw_dec != q_dec:
                    add_issue("amount", "warning", "AMOUNT_ROUNDED", f"Amount {raw_dec} rounded to 2 decimals ({q_dec:.2f}, ROUND_HALF_UP).", f"{q_dec:.2f}")
                row_raw_amount = raw_dec
                row_quant_amount = q_dec

            if tx_type is None:
                add_issue("type", "error", "INVALID_TYPE", f"Invalid transaction type '{raw_type}'. Expected revenue, expense, or adjustment.", "Use 'revenue', 'expense', or 'adjustment'.")

            desc = normalize_whitespace(get_mapped(raw_row, "description"))
            if not desc:
                add_issue("description", "error", "MISSING_DESCRIPTION", "Description is required.", "Provide a transaction description.")

            curr = check_currency(get_mapped(raw_row, "currency"))
            if curr is not None:
                row_currency = curr

            status = (normalize_whitespace(get_mapped(raw_row, "status")) or "posted").lower()
            if status not in VALID_STATUSES:
                add_issue("status", "error", "INVALID_STATUS", f"Invalid status '{status}'.", "Use posted, draft, pending, or void.")

            pay_status = (normalize_whitespace(get_mapped(raw_row, "payment_status")) or "unpaid").lower()
            if pay_status not in VALID_PAYMENT_STATUSES:
                add_issue("payment_status", "error", "INVALID_PAYMENT_STATUS", f"Invalid payment_status '{pay_status}'.", "Use paid, unpaid, partially_paid, or not_applicable.")

            op_cls = (normalize_whitespace(get_mapped(raw_row, "operating_classification")) or "operating").lower()
            if op_cls not in VALID_CLASSIFICATIONS:
                add_issue("operating_classification", "error", "INVALID_CLASSIFICATION", f"Invalid operating_classification '{op_cls}'.", "Use operating or non_operating.")

            out_raw = get_mapped(raw_row, "outstanding_amount")
            if is_empty(out_raw):
                out_amt = ZERO if pay_status in ("paid", "not_applicable") else (q_dec if (q_dec and q_dec >= ZERO) else ZERO)
            else:
                _, out_q, out_err = parse_decimal_strict(out_raw, opts.decimal_separator, opts.thousand_separator)
                if out_err or out_q is None or out_q < ZERO:
                    add_issue("outstanding_amount", "error", "INVALID_OUTSTANDING_AMOUNT", "Outstanding amount must be a non-negative decimal.", "Provide a value >= 0.00.")
                    out_amt = ZERO
                else:
                    out_amt = out_q
                    if q_dec is not None and q_dec >= ZERO and out_amt > q_dec:
                        add_issue(
                            "outstanding_amount",
                            "error",
                            "OUTSTANDING_EXCEEDS_AMOUNT",
                            f"Outstanding amount ({out_amt:.2f}) exceeds transaction amount ({q_dec:.2f}).",
                            f"Set outstanding_amount <= {q_dec:.2f}.",
                        )
                    elif pay_status == "paid" and out_amt > ZERO:
                        add_issue(
                            "outstanding_amount",
                            "warning",
                            "PAID_NONZERO_OUTSTANDING",
                            f"Row marked payment_status='paid' has non-zero outstanding_amount ({out_amt:.2f}); normalized to 0.00.",
                            "0.00",
                        )
                        out_amt = ZERO

            has_errors = any(i.severity == "error" for i in row_issues)
            if not has_errors and dt is not None and tx_type is not None and desc is not None and q_dec is not None:
                normalized = {
                    "row_number": idx,
                    "transaction_date": dt.isoformat(),
                    "type": tx_type,
                    "description": desc,
                    "amount": f"{q_dec:.2f}",
                    "outstanding_amount": f"{out_amt:.2f}",
                    "currency": row_currency,
                    "category": normalize_whitespace(get_mapped(raw_row, "category")),
                    "department": normalize_whitespace(get_mapped(raw_row, "department")),
                    "customer": normalize_whitespace(get_mapped(raw_row, "customer")),
                    "vendor": normalize_whitespace(get_mapped(raw_row, "vendor")),
                    "product_or_service": normalize_whitespace(get_mapped(raw_row, "product_or_service")),
                    "status": status,
                    "payment_status": pay_status,
                    "operating_classification": op_cls,
                    "reference_number": normalize_reference(get_mapped(raw_row, "reference_number")),
                    "source_row_id": source_row_id or f"row-{idx}",
                    "raw_row": raw_row,
                }
                review_sig = (dt.isoformat(), f"{q_dec:.2f}", row_currency)

        # Accumulate source monetary total whenever a numeric amount was parseable
        if row_raw_amount is not None:
            src_total_ccy[row_currency] += row_raw_amount

        # Check error status before duplicate check
        if any(i.severity == "error" for i in row_issues) or normalized is None:
            error_count += 1
            if row_raw_amount is not None:
                rej_inv_ccy[row_currency] += row_raw_amount
            all_issues.extend(row_issues)
            preview_results.append(
                PreviewRowResult(
                    row_number=idx,
                    status="invalid",
                    severity="error",
                    can_import=False,
                    is_duplicate=False,
                    source_row_id=source_row_id,
                    original_row=raw_row,
                    normalized=None,
                    errors=row_issues,
                )
            )
            continue

        # Duplicate detection (source-scoped + external_id + account code uniqueness)
        dedup_key = compute_flexible_dedup_key(resolved_type, source_row_id, normalized)
        normalized["deduplication_key"] = dedup_key

        is_dup = False
        dup_reason = ""
        if resolved_type == "chart_of_accounts":
            acct_code_up = normalized["code"].strip().upper()
            if acct_code_up in existing_acct_codes:
                is_dup = True
                dup_reason = f"Account code '{normalized['code']}' already exists in this company's Chart of Accounts."
            elif acct_code_up in seen_acct_codes_batch:
                is_dup = True
                dup_reason = f"Duplicate account code '{normalized['code']}' repeated within this import batch."
        else:
            if dedup_key in existing_keys:
                is_dup = True
                dup_reason = "Duplicate record already imported from this data source."
            elif dedup_key in seen_in_batch:
                is_dup = True
                dup_reason = "Duplicate record repeated within the same import batch."

        if is_dup:
            duplicate_count += 1
            if row_raw_amount is not None:
                rej_dup_ccy[row_currency] += row_raw_amount
            dup_err = ImportErrorItem(
                row_number=idx,
                source_row_id=normalized["source_row_id"],
                field_name="code" if resolved_type == "chart_of_accounts" else "source_row_id",
                severity="error",
                error_code="DUPLICATE_RECORD",
                error_message=dup_reason,
                suggested_correction="Remove duplicate row or verify external ID.",
                raw_row_data=raw_row,
            )
            row_issues.append(dup_err)
            all_issues.extend(row_issues)
            preview_results.append(
                PreviewRowResult(
                    row_number=idx,
                    status="duplicate",
                    severity="error",
                    can_import=False,
                    is_duplicate=True,
                    source_row_id=normalized["source_row_id"],
                    original_row=raw_row,
                    normalized={k: v for k, v in normalized.items() if k != "raw_row"},
                    errors=row_issues,
                )
            )
            continue

        # Near-duplicate review warning (same date + amount + currency, distinct external_id/description — NEVER auto-merged!)
        if review_sig is not None and review_sig in seen_date_amt_review:
            prev_row_num = seen_date_amt_review[review_sig]
            add_issue(
                "amount",
                "warning",
                "POTENTIAL_DUPLICATE_REVIEW",
                f"Matches date and amount of row #{prev_row_num} ({review_sig[0]}, {review_sig[2]} {review_sig[1]}); kept as separate record for review (not auto-merged).",
                "Verify this is an intentionally distinct entry.",
            )
        elif review_sig is not None:
            seen_date_amt_review[review_sig] = idx

        seen_in_batch.add(dedup_key)
        if resolved_type == "chart_of_accounts":
            seen_acct_codes_batch.add(normalized["code"].strip().upper())

        if row_quant_amount is not None and row_raw_amount is not None:
            acc_total_ccy[row_currency] += row_quant_amount
            round_delta_ccy[row_currency] += row_quant_amount - row_raw_amount

        importable_records.append(normalized)
        has_warnings = any(i.severity == "warning" for i in row_issues)
        if has_warnings:
            warning_count += 1
            all_issues.extend(row_issues)
        else:
            valid_count += 1

        preview_results.append(
            PreviewRowResult(
                row_number=idx,
                status="warning" if has_warnings else "valid",
                severity="warning" if has_warnings else "valid",
                can_import=True,
                is_duplicate=False,
                source_row_id=normalized["source_row_id"],
                original_row=raw_row,
                normalized={k: v for k, v in normalized.items() if k != "raw_row"},
                errors=row_issues,
            )
        )

    # Build strict per-currency Import Reconciliation Summary
    all_ccys = sorted(set(src_total_ccy.keys()) | set(acc_total_ccy.keys()))
    src_map: dict[str, str] = {}
    acc_map: dict[str, str] = {}
    rej_inv_map: dict[str, str] = {}
    rej_dup_map: dict[str, str] = {}
    rnd_map: dict[str, str] = {}
    unexp_map: dict[str, str] = {}
    any_unexplained = False
    any_rounding = False

    for ccy in all_ccys:
        s_val = src_total_ccy[ccy]
        a_val = acc_total_ccy[ccy]
        ri_val = rej_inv_ccy[ccy]
        rd_val = rej_dup_ccy[ccy]
        rnd_val = round_delta_ccy[ccy]
        # Identity: source_total + rounding_delta - accepted_total - rejected_invalid - rejected_duplicate == 0
        unexp = (s_val + rnd_val - a_val - ri_val - rd_val).quantize(QUANT, rounding=ROUND_HALF_UP)
        src_map[ccy] = f"{s_val.quantize(QUANT, rounding=ROUND_HALF_UP):.2f}"
        acc_map[ccy] = f"{a_val.quantize(QUANT, rounding=ROUND_HALF_UP):.2f}"
        rej_inv_map[ccy] = f"{ri_val.quantize(QUANT, rounding=ROUND_HALF_UP):.2f}"
        rej_dup_map[ccy] = f"{rd_val.quantize(QUANT, rounding=ROUND_HALF_UP):.2f}"
        rnd_map[ccy] = f"{rnd_val.quantize(QUANT, rounding=ROUND_HALF_UP):.2f}"
        unexp_map[ccy] = f"{unexp:.2f}"
        if unexp != ZERO:
            any_unexplained = True
        if rnd_val != ZERO:
            any_rounding = True

    ack_reasons: list[str] = []
    if warning_count > 0:
        ack_reasons.append(f"{warning_count} row(s) have validation warnings.")
    if error_count > 0:
        ack_reasons.append(f"{error_count} invalid row(s) will be rejected and excluded from totals.")
    if duplicate_count > 0:
        ack_reasons.append(f"{duplicate_count} duplicate row(s) will be skipped.")
    if any_rounding:
        ack_reasons.append("Sub-cent values were rounded to 2 decimal places (ROUND_HALF_UP).")
    if any_unexplained:
        ack_reasons.append("Non-zero unexplained reconciliation difference detected.")

    single_ccy = all_ccys[0] if len(all_ccys) == 1 else None
    reconciliation = ImportReconciliationSummary(
        total_source_rows=len(raw_rows),
        valid_rows=valid_count,
        warning_rows=warning_count,
        error_rows=error_count,
        duplicate_rows=duplicate_count,
        importable_rows=len(importable_records),
        currencies=all_ccys,
        source_total_by_currency=src_map,
        accepted_total_by_currency=acc_map,
        rejected_invalid_by_currency=rej_inv_map,
        rejected_duplicate_by_currency=rej_dup_map,
        rounding_delta_by_currency=rnd_map,
        unexplained_difference_by_currency=unexp_map,
        source_total_amount=src_map[single_ccy] if single_ccy else None,
        accepted_total_amount=acc_map[single_ccy] if single_ccy else None,
        unexplained_difference=unexp_map[single_ccy] if single_ccy else None,
        requires_explicit_acknowledgment=len(ack_reasons) > 0,
        acknowledgment_reasons=ack_reasons,
    )

    return preview_results, importable_records, all_issues, reconciliation


def export_rejected_rows_csv(errors: list[ImportErrorItem]) -> bytes:
    """Serialize rejected/flagged import rows with original values and error reasons into CSV bytes."""
    raw_keys: list[str] = []
    seen_keys: set[str] = set()
    for err in errors:
        if isinstance(err.raw_row_data, dict):
            for k in err.raw_row_data.keys():
                if k not in seen_keys:
                    seen_keys.add(k)
                    raw_keys.append(k)

    buf = io.StringIO()
    writer = csv.writer(buf)
    header = [
        "row_number",
        "severity",
        "error_code",
        "field_name",
        "error_message",
        "suggested_correction",
        *raw_keys,
    ]
    writer.writerow(header)
    for err in errors:
        raw = err.raw_row_data if isinstance(err.raw_row_data, dict) else {}
        writer.writerow(
            [
                err.row_number,
                err.severity,
                err.error_code,
                err.field_name or "",
                err.error_message,
                err.suggested_correction or "",
                *[raw.get(k, "") if raw.get(k) is not None else "" for k in raw_keys],
            ]
        )
    return buf.getvalue().encode("utf-8-sig")
