from __future__ import annotations

import hashlib
import re
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import (
    Account,
    CashFlowEntry,
    Category,
    Company,
    Customer,
    DataSource,
    Department,
    ImportErrorRecord,
    ImportJob,
    Transaction,
    Vendor,
)
from app.schemas.ingestion import (
    ImportErrorItem,
    PreviewRowResult,
)

TRANSACTION_TARGET_FIELDS = [
    {"key": "transaction_date", "label": "Transaction Date", "required": True, "type": "date"},
    {"key": "type", "label": "Type (revenue / expense / adjustment)", "required": True, "type": "enum"},
    {"key": "description", "label": "Description", "required": True, "type": "string"},
    {"key": "amount", "label": "Amount", "required": True, "type": "decimal"},
    {"key": "currency", "label": "Currency (3-letter ISO)", "required": False, "type": "string"},
    {"key": "category", "label": "Category", "required": False, "type": "string"},
    {"key": "department", "label": "Department", "required": False, "type": "string"},
    {"key": "customer", "label": "Customer", "required": False, "type": "string"},
    {"key": "vendor", "label": "Vendor", "required": False, "type": "string"},
    {"key": "product_or_service", "label": "Product / Service", "required": False, "type": "string"},
    {"key": "status", "label": "Status (posted / draft / pending / void)", "required": False, "type": "enum"},
    {"key": "payment_status", "label": "Payment Status (paid / unpaid / partially_paid)", "required": False, "type": "enum"},
    {"key": "outstanding_amount", "label": "Outstanding Amount", "required": False, "type": "decimal"},
    {"key": "operating_classification", "label": "Classification (operating / non_operating)", "required": False, "type": "enum"},
    {"key": "reference_number", "label": "Reference / Invoice #", "required": False, "type": "string"},
    {"key": "source_row_id", "label": "Source Row ID / External ID", "required": False, "type": "string"},
]

CASH_FLOW_TARGET_FIELDS = [
    {"key": "entry_date", "label": "Cash Movement Date", "required": True, "type": "date"},
    {"key": "direction", "label": "Direction (inflow / outflow)", "required": True, "type": "enum"},
    {"key": "amount", "label": "Amount", "required": True, "type": "decimal"},
    {"key": "description", "label": "Description", "required": True, "type": "string"},
    {"key": "currency", "label": "Currency (3-letter ISO)", "required": False, "type": "string"},
    {"key": "category", "label": "Cash Category (operating / investing / financing)", "required": False, "type": "string"},
    {"key": "payment_method", "label": "Payment Method", "required": False, "type": "string"},
    {"key": "reference_number", "label": "Reference Number", "required": False, "type": "string"},
    {"key": "account_code", "label": "Cash Account Code", "required": False, "type": "string"},
    {"key": "customer", "label": "Customer", "required": False, "type": "string"},
    {"key": "vendor", "label": "Vendor", "required": False, "type": "string"},
    {"key": "status", "label": "Status (posted / pending / void)", "required": False, "type": "enum"},
    {"key": "source_row_id", "label": "Source Row ID / External ID", "required": False, "type": "string"},
]

FIELD_SYNONYMS: dict[str, list[str]] = {
    "transaction_date": ["transaction_date", "date", "tx_date", "posting_date", "invoice_date", "entry_date"],
    "entry_date": ["entry_date", "date", "payment_date", "cash_date", "value_date", "transaction_date"],
    "type": ["type", "transaction_type", "tx_type", "kind", "entry_type"],
    "direction": ["direction", "flow_direction", "cash_direction", "type", "in_out"],
    "description": ["description", "memo", "narration", "details", "notes", "line_description"],
    "amount": ["amount", "total", "total_amount", "value", "net_amount", "gross_amount"],
    "currency": ["currency", "curr", "currency_code", "ccy"],
    "category": ["category", "category_name", "account_category", "expense_category", "revenue_category"],
    "department": ["department", "dept", "department_name", "cost_center", "division"],
    "customer": ["customer", "customer_name", "client", "client_name"],
    "vendor": ["vendor", "vendor_name", "supplier", "supplier_name"],
    "product_or_service": ["product_or_service", "product_service", "product", "service", "item", "sku"],
    "status": ["status", "posting_status", "tx_status"],
    "payment_status": ["payment_status", "paid_status", "settlement_status"],
    "outstanding_amount": ["outstanding_amount", "balance_due", "open_amount", "unpaid_amount"],
    "operating_classification": ["operating_classification", "classification", "op_class"],
    "reference_number": ["reference_number", "reference_invoice", "reference", "ref", "invoice_number", "invoice_no", "doc_no"],
    "source_row_id": ["source_row_id", "external_id", "id", "row_id", "record_id", "tx_id"],
    "payment_method": ["payment_method", "method", "channel", "bank_channel"],
    "account_code": ["account_code", "cash_account", "bank_account"],
}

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
    "outflow": "outflow",
    "out": "outflow",
    "payment": "outflow",
    "disbursement": "outflow",
    "debit": "outflow",
}

VALID_STATUSES = {"posted", "draft", "void", "pending"}
VALID_PAYMENT_STATUSES = {"unpaid", "partially_paid", "paid", "not_applicable"}
VALID_CLASSIFICATIONS = {"operating", "non_operating"}


def get_target_fields(target_entity: str) -> list[dict[str, Any]]:
    if target_entity == "cash_flow_entries":
        return CASH_FLOW_TARGET_FIELDS
    return TRANSACTION_TARGET_FIELDS


def suggest_column_mapping(columns: list[str], target_entity: str = "transactions") -> dict[str, str]:
    normalized_cols = {re.sub(r"[^a-z0-9]+", "_", c.strip().lower()).strip("_"): c for c in columns}
    mapping: dict[str, str] = {}
    for field in get_target_fields(target_entity):
        key = field["key"]
        candidates = FIELD_SYNONYMS.get(key, [key])
        for candidate in candidates:
            if candidate in normalized_cols:
                mapping[key] = normalized_cols[candidate]
                break
    return mapping


def _is_empty(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, float) and pd.isna(val):
        return True
    if isinstance(val, str) and val.strip() == "":
        return True
    return False


def _clean_str(val: Any) -> str | None:
    if _is_empty(val):
        return None
    return str(val).strip()


def _parse_date(val: Any) -> date | None:
    if _is_empty(val):
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    if isinstance(val, pd.Timestamp):
        if pd.isna(val):
            return None
        return val.date()
    text = str(val).strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    try:
        parsed = pd.to_datetime(text, errors="raise")
        return parsed.date()
    except Exception:
        return None


def _parse_decimal(val: Any) -> Decimal | None:
    if _is_empty(val):
        return None
    if isinstance(val, Decimal):
        return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    text = str(val).strip()
    # Strip currency symbols, thousands separators, spaces
    cleaned = re.sub(r"[\s,]", "", text)
    cleaned = re.sub(r"^(EGP|USD|EUR|GBP|SAR|AED|\$|€|£)", "", cleaned, flags=re.IGNORECASE)
    try:
        dec = Decimal(cleaned)
        if dec.is_nan() or dec.is_infinite():
            return None
        return dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return None


def compute_deduplication_key(
    target_entity: str,
    source_row_id: str | None,
    normalized: dict[str, Any],
) -> str:
    if source_row_id:
        raw = f"{target_entity}|rowid|{source_row_id.strip()}"
    elif target_entity == "cash_flow_entries":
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


def inspect_uploaded_file(file_path: Path, file_type: str, sheet_name: str | None = None) -> tuple[list[str], str | None, list[str], list[dict[str, Any]], int]:
    """Return (sheets, selected_sheet, columns, sample_rows, total_rows)."""
    if file_type == "excel":
        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
        try:
            sheets = list(wb.sheetnames)
        finally:
            wb.close()
        if not sheets:
            raise ValueError("Excel workbook contains no sheets.")
        chosen = sheet_name if (sheet_name and sheet_name in sheets) else sheets[0]
        df = pd.read_excel(file_path, sheet_name=chosen, dtype=object)
    else:
        sheets = []
        chosen = None
        df = pd.read_csv(file_path, dtype=object)

    df = df.dropna(how="all")
    columns = [str(c).strip() for c in df.columns]
    df.columns = columns
    sample_df = df.head(15).where(pd.notnull(df.head(15)), None)
    sample_rows = [
        {k: (v.isoformat() if isinstance(v, (date, datetime)) else v) for k, v in row.items()}
        for row in sample_df.to_dict(orient="records")
    ]
    return sheets, chosen, columns, sample_rows, len(df)


def load_rows_from_file(file_path: Path, file_type: str, sheet_name: str | None = None) -> list[dict[str, Any]]:
    if file_type == "excel":
        df = pd.read_excel(file_path, sheet_name=sheet_name or 0, dtype=object)
    else:
        df = pd.read_csv(file_path, dtype=object)
    df = df.dropna(how="all")
    df.columns = [str(c).strip() for c in df.columns]
    df = df.where(pd.notnull(df), None)
    rows: list[dict[str, Any]] = []
    for raw in df.to_dict(orient="records"):
        clean_row = {}
        for k, v in raw.items():
            if isinstance(v, (datetime, date)):
                clean_row[k] = v.isoformat()
            elif isinstance(v, pd.Timestamp):
                clean_row[k] = None if pd.isna(v) else v.isoformat()
            else:
                clean_row[k] = v
        rows.append(clean_row)
    return rows


def validate_and_normalize_rows(
    db: Session,
    company: Company,
    data_source_id: uuid.UUID,
    raw_rows: list[dict[str, Any]],
    column_mapping: dict[str, str],
    target_entity: str = "transactions",
    default_currency: str | None = None,
) -> tuple[list[PreviewRowResult], list[dict[str, Any]], list[ImportErrorItem]]:
    """
    Deterministically validate every row against schema rules and existing DB duplicates.
    Returns (preview_results, valid_normalized_records, all_errors).
    """
    fallback_currency = (default_currency or company.base_currency).upper()

    # Load existing deduplication keys for this company + source
    if target_entity == "cash_flow_entries":
        existing_keys = set(
            db.scalars(
                select(CashFlowEntry.deduplication_key).where(
                    and_(
                        CashFlowEntry.company_id == company.id,
                        CashFlowEntry.source_id == data_source_id,
                        CashFlowEntry.deduplication_key.is_not(None),
                    )
                )
            ).all()
        )
    else:
        existing_keys = set(
            db.scalars(
                select(Transaction.deduplication_key).where(
                    and_(
                        Transaction.company_id == company.id,
                        Transaction.source_id == data_source_id,
                        Transaction.deduplication_key.is_not(None),
                    )
                )
            ).all()
        )

    seen_in_batch: set[str] = set()
    preview_results: list[PreviewRowResult] = []
    valid_records: list[dict[str, Any]] = []
    all_errors: list[ImportErrorItem] = []

    def get_mapped(row: dict[str, Any], target_key: str) -> Any:
        src_col = column_mapping.get(target_key)
        if not src_col:
            return None
        return row.get(src_col)

    for idx, raw_row in enumerate(raw_rows, start=1):
        row_errors: list[ImportErrorItem] = []
        source_row_id = _clean_str(get_mapped(raw_row, "source_row_id"))

        def add_err(field: str, code: str, msg: str) -> None:
            err = ImportErrorItem(
                row_number=idx,
                source_row_id=source_row_id,
                field_name=field,
                error_code=code,
                error_message=msg,
                raw_row_data=raw_row,
            )
            row_errors.append(err)

        if target_entity == "cash_flow_entries":
            dt = _parse_date(get_mapped(raw_row, "entry_date"))
            if dt is None:
                add_err("entry_date", "INVALID_DATE", "Missing or invalid cash movement date.")

            raw_dir = _clean_str(get_mapped(raw_row, "direction"))
            direction = VALID_CF_DIRECTIONS.get(raw_dir.lower()) if raw_dir else None
            if direction is None:
                add_err("direction", "INVALID_DIRECTION", f"Invalid direction '{raw_dir}'. Expected inflow or outflow.")

            amt = _parse_decimal(get_mapped(raw_row, "amount"))
            if amt is None:
                add_err("amount", "INVALID_AMOUNT", "Missing or non-numeric amount.")
            elif amt < Decimal("0.00"):
                add_err("amount", "NEGATIVE_AMOUNT", "Amount must be non-negative; specify outflow in direction.")

            desc = _clean_str(get_mapped(raw_row, "description"))
            if not desc:
                add_err("description", "MISSING_DESCRIPTION", "Description is required.")

            curr = (_clean_str(get_mapped(raw_row, "currency")) or fallback_currency).upper()
            if not re.fullmatch(r"[A-Z]{3}", curr):
                add_err("currency", "INVALID_CURRENCY", f"Currency '{curr}' must be a 3-letter ISO code.")

            status = (_clean_str(get_mapped(raw_row, "status")) or "posted").lower()
            if status not in ("posted", "void", "pending"):
                add_err("status", "INVALID_STATUS", f"Status '{status}' must be posted, pending, or void.")

            if row_errors:
                all_errors.extend(row_errors)
                preview_results.append(
                    PreviewRowResult(
                        row_number=idx,
                        status="invalid",
                        source_row_id=source_row_id,
                        normalized=None,
                        errors=row_errors,
                    )
                )
                continue

            normalized = {
                "row_number": idx,
                "entry_date": dt.isoformat(),
                "direction": direction,
                "amount": f"{amt:.2f}",
                "currency": curr,
                "category": (_clean_str(get_mapped(raw_row, "category")) or "operating").lower(),
                "description": desc,
                "payment_method": _clean_str(get_mapped(raw_row, "payment_method")),
                "reference_number": _clean_str(get_mapped(raw_row, "reference_number")),
                "account_code": _clean_str(get_mapped(raw_row, "account_code")),
                "customer": _clean_str(get_mapped(raw_row, "customer")),
                "vendor": _clean_str(get_mapped(raw_row, "vendor")),
                "status": status,
                "source_row_id": source_row_id or f"row-{idx}",
                "raw_row": raw_row,
            }
        else:
            dt = _parse_date(get_mapped(raw_row, "transaction_date"))
            if dt is None:
                add_err("transaction_date", "INVALID_DATE", "Missing or invalid transaction date.")

            raw_type = _clean_str(get_mapped(raw_row, "type"))
            tx_type = VALID_TX_TYPES.get(raw_type.lower()) if raw_type else None
            if tx_type is None:
                add_err("type", "INVALID_TYPE", f"Invalid transaction type '{raw_type}'. Expected revenue, expense, or adjustment.")

            desc = _clean_str(get_mapped(raw_row, "description"))
            if not desc:
                add_err("description", "MISSING_DESCRIPTION", "Description is required.")

            amt = _parse_decimal(get_mapped(raw_row, "amount"))
            if amt is None:
                add_err("amount", "INVALID_AMOUNT", "Missing or non-numeric amount.")
            elif amt < Decimal("0.00"):
                add_err("amount", "NEGATIVE_AMOUNT", "Amount must be non-negative; classify expenses via type='expense'.")

            curr = (_clean_str(get_mapped(raw_row, "currency")) or fallback_currency).upper()
            if not re.fullmatch(r"[A-Z]{3}", curr):
                add_err("currency", "INVALID_CURRENCY", f"Currency '{curr}' must be a 3-letter ISO code.")

            status = (_clean_str(get_mapped(raw_row, "status")) or "posted").lower()
            if status not in VALID_STATUSES:
                add_err("status", "INVALID_STATUS", f"Invalid status '{status}'.")

            pay_status = (_clean_str(get_mapped(raw_row, "payment_status")) or "unpaid").lower()
            if pay_status not in VALID_PAYMENT_STATUSES:
                add_err("payment_status", "INVALID_PAYMENT_STATUS", f"Invalid payment_status '{pay_status}'.")

            op_cls = (_clean_str(get_mapped(raw_row, "operating_classification")) or "operating").lower()
            if op_cls not in VALID_CLASSIFICATIONS:
                add_err("operating_classification", "INVALID_CLASSIFICATION", f"Invalid operating_classification '{op_cls}'.")

            out_raw = get_mapped(raw_row, "outstanding_amount")
            if _is_empty(out_raw):
                out_amt = Decimal("0.00") if pay_status in ("paid", "not_applicable") else (amt or Decimal("0.00"))
            else:
                out_amt = _parse_decimal(out_raw)
                if out_amt is None or out_amt < Decimal("0.00"):
                    add_err("outstanding_amount", "INVALID_OUTSTANDING_AMOUNT", "Outstanding amount must be a non-negative decimal.")
                    out_amt = Decimal("0.00")

            if row_errors:
                all_errors.extend(row_errors)
                preview_results.append(
                    PreviewRowResult(
                        row_number=idx,
                        status="invalid",
                        source_row_id=source_row_id,
                        normalized=None,
                        errors=row_errors,
                    )
                )
                continue

            normalized = {
                "row_number": idx,
                "transaction_date": dt.isoformat(),
                "type": tx_type,
                "description": desc,
                "amount": f"{amt:.2f}",
                "outstanding_amount": f"{out_amt:.2f}",
                "currency": curr,
                "category": _clean_str(get_mapped(raw_row, "category")),
                "department": _clean_str(get_mapped(raw_row, "department")),
                "customer": _clean_str(get_mapped(raw_row, "customer")),
                "vendor": _clean_str(get_mapped(raw_row, "vendor")),
                "product_or_service": _clean_str(get_mapped(raw_row, "product_or_service")),
                "status": status,
                "payment_status": pay_status,
                "operating_classification": op_cls,
                "reference_number": _clean_str(get_mapped(raw_row, "reference_number")),
                "source_row_id": source_row_id or f"row-{idx}",
                "raw_row": raw_row,
            }

        dedup_key = compute_deduplication_key(target_entity, source_row_id, normalized)
        normalized["deduplication_key"] = dedup_key

        if dedup_key in existing_keys or dedup_key in seen_in_batch:
            dup_reason = (
                "Duplicate record already imported from this data source."
                if dedup_key in existing_keys
                else "Duplicate record repeated within the same import batch."
            )
            dup_err = ImportErrorItem(
                row_number=idx,
                source_row_id=normalized["source_row_id"],
                field_name="source_row_id",
                error_code="DUPLICATE_RECORD",
                error_message=dup_reason,
                raw_row_data=raw_row,
            )
            all_errors.append(dup_err)
            preview_results.append(
                PreviewRowResult(
                    row_number=idx,
                    status="duplicate",
                    source_row_id=normalized["source_row_id"],
                    normalized={k: v for k, v in normalized.items() if k != "raw_row"},
                    errors=[dup_err],
                )
            )
            continue

        seen_in_batch.add(dedup_key)
        valid_records.append(normalized)
        preview_results.append(
            PreviewRowResult(
                row_number=idx,
                status="valid",
                source_row_id=normalized["source_row_id"],
                normalized={k: v for k, v in normalized.items() if k != "raw_row"},
                errors=[],
            )
        )

    return preview_results, valid_records, all_errors


def _get_or_create_department(db: Session, company_id: uuid.UUID, name: str | None, cache: dict[str, Department]) -> Department | None:
    if not name:
        return None
    key = name.strip().lower()
    if key in cache:
        return cache[key]
    existing = db.scalars(
        select(Department).where(and_(Department.company_id == company_id, Department.name == name.strip()))
    ).first()
    if existing is None:
        existing = Department(company_id=company_id, name=name.strip())
        db.add(existing)
        db.flush()
    cache[key] = existing
    return existing


def _get_or_create_category(
    db: Session,
    company_id: uuid.UUID,
    name: str | None,
    cat_type: str,
    classification: str,
    cache: dict[tuple[str, str], Category],
) -> Category | None:
    if not name or cat_type not in ("revenue", "expense"):
        return None
    key = (name.strip().lower(), cat_type)
    if key in cache:
        return cache[key]
    existing = db.scalars(
        select(Category).where(
            and_(
                Category.company_id == company_id,
                Category.name == name.strip(),
                Category.type == cat_type,
            )
        )
    ).first()
    if existing is None:
        existing = Category(
            company_id=company_id,
            name=name.strip(),
            type=cat_type,
            classification=classification if classification in VALID_CLASSIFICATIONS else "operating",
        )
        db.add(existing)
        db.flush()
    cache[key] = existing
    return existing


def _get_or_create_customer(db: Session, company_id: uuid.UUID, name: str | None, cache: dict[str, Customer]) -> Customer | None:
    if not name:
        return None
    key = name.strip().lower()
    if key in cache:
        return cache[key]
    existing = db.scalars(
        select(Customer).where(and_(Customer.company_id == company_id, Customer.name == name.strip()))
    ).first()
    if existing is None:
        existing = Customer(company_id=company_id, name=name.strip())
        db.add(existing)
        db.flush()
    cache[key] = existing
    return existing


def _get_or_create_vendor(db: Session, company_id: uuid.UUID, name: str | None, cache: dict[str, Vendor]) -> Vendor | None:
    if not name:
        return None
    key = name.strip().lower()
    if key in cache:
        return cache[key]
    existing = db.scalars(
        select(Vendor).where(and_(Vendor.company_id == company_id, Vendor.name == name.strip()))
    ).first()
    if existing is None:
        existing = Vendor(company_id=company_id, name=name.strip())
        db.add(existing)
        db.flush()
    cache[key] = existing
    return existing


def _compute_transaction_paid_amount(tx: Transaction) -> Decimal:
    """Return the paid cash portion (amount - outstanding_amount) for posted revenue/expense transactions."""
    if tx.status != "posted" or tx.type not in ("revenue", "expense"):
        return Decimal("0.00")
    if tx.payment_status not in ("paid", "partially_paid"):
        return Decimal("0.00")
    amount = (tx.amount or Decimal("0.00")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    outstanding = (tx.outstanding_amount or Decimal("0.00")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    paid = (amount - outstanding).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return paid if paid > Decimal("0.00") else Decimal("0.00")


def _transaction_cash_dedup_key(tx: Transaction) -> str:
    if tx.deduplication_key:
        return f"txcf|{tx.deduplication_key}"[:255]
    return f"txcf|{tx.id}"[:255]


def _get_cash_account_for_currency(
    db: Session,
    company_id: uuid.UUID,
    currency: str,
    cache: dict[tuple[uuid.UUID, str], Account | None],
) -> Account | None:
    key = (company_id, currency.upper())
    if key in cache:
        return cache[key]
    acct = db.scalars(
        select(Account).where(
            and_(
                Account.company_id == company_id,
                Account.currency == currency.upper(),
                Account.sub_type == "cash",
                Account.is_active.is_(True),
            )
        )
    ).first()
    cache[key] = acct
    return acct


def _build_cash_entry_for_transaction(
    tx: Transaction,
    paid_amount: Decimal,
    cash_account: Account | None,
    cf_dedup_key: str,
) -> CashFlowEntry:
    direction = "inflow" if tx.type == "revenue" else "outflow"
    cf_category = "operating" if (tx.operating_classification or "operating") == "operating" else "non_operating"
    return CashFlowEntry(
        company_id=tx.company_id,
        entry_date=tx.transaction_date,
        direction=direction,
        amount=paid_amount,
        currency=tx.currency,
        category=cf_category,
        description=tx.description,
        payment_method="Ledger Settlement",
        reference_number=tx.reference_number,
        status="posted",
        account_id=cash_account.id if cash_account else None,
        related_transaction_id=tx.id,
        customer_id=tx.customer_id,
        vendor_id=tx.vendor_id,
        source_id=tx.source_id,
        import_job_id=tx.import_job_id,
        source_row_id=tx.source_row_id,
        deduplication_key=cf_dedup_key,
        raw_metadata={"auto_generated_from_transaction": True, "payment_status": tx.payment_status},
    )


def backfill_cash_entries_for_transactions(
    db: Session,
    company_id: uuid.UUID | None = None,
    commit: bool = True,
) -> int:
    """
    Idempotently generate CashFlowEntry records for existing imported posted transactions
    that have a positive paid portion (amount - outstanding_amount > 0) and no linked cash entry yet.
    Excludes demo_seed jobs (which create their own separate bank feed cash entries).
    """
    tx_conditions = [
        Transaction.status == "posted",
        Transaction.type.in_(["revenue", "expense"]),
        Transaction.payment_status.in_(["paid", "partially_paid"]),
        Transaction.source_id.is_not(None),
        or_(ImportJob.id.is_(None), ImportJob.job_type != "demo_seed"),
    ]
    if company_id is not None:
        tx_conditions.append(Transaction.company_id == company_id)

    txs = list(
        db.scalars(
            select(Transaction)
            .outerjoin(ImportJob, Transaction.import_job_id == ImportJob.id)
            .where(and_(*tx_conditions))
        ).all()
    )
    if not txs:
        return 0

    cf_rel_stmt = select(CashFlowEntry.related_transaction_id).where(
        CashFlowEntry.related_transaction_id.is_not(None)
    )
    cf_key_stmt = select(
        CashFlowEntry.company_id,
        CashFlowEntry.source_id,
        CashFlowEntry.deduplication_key,
    ).where(CashFlowEntry.deduplication_key.is_not(None))

    if company_id is not None:
        cf_rel_stmt = cf_rel_stmt.where(CashFlowEntry.company_id == company_id)
        cf_key_stmt = cf_key_stmt.where(CashFlowEntry.company_id == company_id)

    existing_related_tx_ids: set[uuid.UUID] = set(db.scalars(cf_rel_stmt).all())
    existing_cf_keys: set[tuple[uuid.UUID, uuid.UUID | None, str | None]] = set(
        db.execute(cf_key_stmt).all()
    )

    cash_acct_cache: dict[tuple[uuid.UUID, str], Account | None] = {}
    created = 0

    for tx in txs:
        paid_amount = _compute_transaction_paid_amount(tx)
        if paid_amount <= Decimal("0.00"):
            continue
        if tx.id in existing_related_tx_ids:
            continue
        cf_dedup_key = _transaction_cash_dedup_key(tx)
        key_tuple = (tx.company_id, tx.source_id, cf_dedup_key)
        if key_tuple in existing_cf_keys:
            continue

        cash_acct = _get_cash_account_for_currency(db, tx.company_id, tx.currency, cash_acct_cache)
        db.add(_build_cash_entry_for_transaction(tx, paid_amount, cash_acct, cf_dedup_key))
        existing_related_tx_ids.add(tx.id)
        existing_cf_keys.add(key_tuple)
        created += 1

    if created > 0:
        if commit:
            db.commit()
        else:
            db.flush()

    return created


def execute_transactional_import(
    db: Session,
    company: Company,
    data_source: DataSource,
    import_job: ImportJob,
    raw_rows: list[dict[str, Any]],
    column_mapping: dict[str, str],
    target_entity: str = "transactions",
    default_currency: str | None = None,
    fail_on_db_hook: Any | None = None,
) -> tuple[ImportJob, list[ImportErrorItem]]:
    """
    Validate and import all valid rows inside a savepoint/transaction.
    Records all rejected/duplicate rows into import_errors.
    If an unexpected DB failure occurs during insertion, rolls back all inserted rows cleanly
    and marks the import job as failed/rolled_back.
    """
    preview_results, valid_records, errors = validate_and_normalize_rows(
        db=db,
        company=company,
        data_source_id=data_source.id,
        raw_rows=raw_rows,
        column_mapping=column_mapping,
        target_entity=target_entity,
        default_currency=default_currency,
    )

    now = datetime.now(timezone.utc)
    import_job.started_at = now
    import_job.target_entity = target_entity
    import_job.column_mapping = column_mapping
    import_job.total_rows = len(raw_rows)

    duplicate_count = sum(1 for r in preview_results if r.status == "duplicate")
    invalid_count = sum(1 for r in preview_results if r.status == "invalid")

    dept_cache: dict[str, Department] = {}
    cat_cache: dict[tuple[str, str], Category] = {}
    cust_cache: dict[str, Customer] = {}
    vend_cache: dict[str, Vendor] = {}
    cash_acct_cache: dict[tuple[uuid.UUID, str], Account | None] = {}

    existing_cf_keys: set[str] = set()
    if target_entity == "transactions":
        existing_cf_keys = set(
            db.scalars(
                select(CashFlowEntry.deduplication_key).where(
                    and_(
                        CashFlowEntry.company_id == company.id,
                        CashFlowEntry.source_id == data_source.id,
                        CashFlowEntry.deduplication_key.is_not(None),
                    )
                )
            ).all()
        )

    cash_entries_generated = 0

    try:
        with db.begin_nested():
            created_transactions: list[Transaction] = []
            for idx, rec in enumerate(valid_records):
                if fail_on_db_hook is not None:
                    fail_on_db_hook(idx, rec)

                if target_entity == "cash_flow_entries":
                    customer = _get_or_create_customer(db, company.id, rec.get("customer"), cust_cache)
                    vendor = _get_or_create_vendor(db, company.id, rec.get("vendor"), vend_cache)
                    account = None
                    if rec.get("account_code"):
                        account = db.scalars(
                            select(Account).where(
                                and_(
                                    Account.company_id == company.id,
                                    Account.code == rec["account_code"],
                                )
                            )
                        ).first()
                    cf = CashFlowEntry(
                        company_id=company.id,
                        entry_date=date.fromisoformat(rec["entry_date"]),
                        direction=rec["direction"],
                        amount=Decimal(rec["amount"]),
                        currency=rec["currency"],
                        category=rec["category"],
                        description=rec["description"],
                        payment_method=rec.get("payment_method"),
                        reference_number=rec.get("reference_number"),
                        status=rec["status"],
                        account_id=account.id if account else None,
                        customer_id=customer.id if customer else None,
                        vendor_id=vendor.id if vendor else None,
                        source_id=data_source.id,
                        import_job_id=import_job.id,
                        source_row_id=rec["source_row_id"],
                        deduplication_key=rec["deduplication_key"],
                        raw_metadata=rec.get("raw_row"),
                    )
                    db.add(cf)
                else:
                    dept = _get_or_create_department(db, company.id, rec.get("department"), dept_cache)
                    cat = _get_or_create_category(
                        db,
                        company.id,
                        rec.get("category"),
                        rec["type"],
                        rec["operating_classification"],
                        cat_cache,
                    )
                    customer = _get_or_create_customer(db, company.id, rec.get("customer"), cust_cache)
                    vendor = _get_or_create_vendor(db, company.id, rec.get("vendor"), vend_cache)

                    tx = Transaction(
                        company_id=company.id,
                        transaction_date=date.fromisoformat(rec["transaction_date"]),
                        type=rec["type"],
                        description=rec["description"],
                        amount=Decimal(rec["amount"]),
                        outstanding_amount=Decimal(rec["outstanding_amount"]),
                        currency=rec["currency"],
                        category_id=cat.id if cat else None,
                        department_id=dept.id if dept else None,
                        customer_id=customer.id if customer else None,
                        vendor_id=vendor.id if vendor else None,
                        source_id=data_source.id,
                        import_job_id=import_job.id,
                        source_row_id=rec["source_row_id"],
                        status=rec["status"],
                        payment_status=rec["payment_status"],
                        operating_classification=rec["operating_classification"],
                        product_or_service=rec.get("product_or_service"),
                        reference_number=rec.get("reference_number"),
                        deduplication_key=rec["deduplication_key"],
                        raw_metadata=rec.get("raw_row"),
                    )
                    db.add(tx)
                    created_transactions.append(tx)

            db.flush()

            if target_entity == "transactions" and created_transactions:
                for tx in created_transactions:
                    paid_amount = _compute_transaction_paid_amount(tx)
                    if paid_amount <= Decimal("0.00"):
                        continue
                    cf_dedup_key = _transaction_cash_dedup_key(tx)
                    if cf_dedup_key in existing_cf_keys:
                        continue
                    cash_acct = _get_cash_account_for_currency(db, company.id, tx.currency, cash_acct_cache)
                    db.add(_build_cash_entry_for_transaction(tx, paid_amount, cash_acct, cf_dedup_key))
                    existing_cf_keys.add(cf_dedup_key)
                    cash_entries_generated += 1
                db.flush()

        # Persist explicit import errors for traceability (outside nested insert block only after success)
        for err in errors:
            db.add(
                ImportErrorRecord(
                    company_id=company.id,
                    import_job_id=import_job.id,
                    row_number=err.row_number,
                    source_row_id=err.source_row_id,
                    field_name=err.field_name,
                    error_code=err.error_code,
                    error_message=err.error_message,
                    raw_row_data=err.raw_row_data,
                )
            )

        imported_count = len(valid_records)
        rejected_count = invalid_count + duplicate_count

        import_job.rows_imported = imported_count
        import_job.rows_rejected = rejected_count
        import_job.duplicate_rows = duplicate_count
        import_job.error_count = len(errors)
        import_job.completed_at = datetime.now(timezone.utc)
        import_job.status = "completed_with_errors" if rejected_count > 0 else "completed"
        import_job.summary_metadata = {
            "valid_rows": imported_count,
            "invalid_rows": invalid_count,
            "duplicate_rows": duplicate_count,
            "cash_entries_generated": cash_entries_generated,
        }

        data_source.last_synced_at = import_job.completed_at
        data_source.total_rows_imported += imported_count
        data_source.total_rows_rejected += rejected_count
        data_source.status = "active"
        data_source.last_error_message = (
            f"{rejected_count} rows rejected during latest import." if rejected_count > 0 else None
        )

        db.commit()
        db.refresh(import_job)
        return import_job, errors

    except Exception as exc:
        # Nested savepoint was automatically rolled back; record failure cleanly
        import_job.status = "rolled_back"
        import_job.rows_imported = 0
        import_job.rows_rejected = len(raw_rows)
        import_job.error_count = 1
        import_job.completed_at = datetime.now(timezone.utc)
        import_job.summary_metadata = {"rollback_reason": str(exc)}
        data_source.status = "error"
        data_source.last_error_message = f"Import rolled back: {exc}"
        db.add(
            ImportErrorRecord(
                company_id=company.id,
                import_job_id=import_job.id,
                row_number=0,
                field_name=None,
                error_code="TRANSACTION_ROLLBACK",
                error_message=f"Import transaction rolled back: {exc}",
                raw_row_data=None,
            )
        )
        db.commit()
        db.refresh(import_job)
        raise


def save_uploaded_file(company_id: uuid.UUID, filename: str, content: bytes) -> tuple[Path, str]:
    settings = get_settings()
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise ValueError(f"File exceeds maximum allowed size of {settings.max_upload_size_mb} MB.")

    suffix = Path(filename).suffix.lower()
    if suffix in (".xlsx", ".xls"):
        file_type = "excel"
    elif suffix == ".csv":
        file_type = "csv"
    else:
        raise ValueError("Unsupported file format. Please upload .xlsx, .xls, or .csv files.")

    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", Path(filename).name)
    target_dir = settings.upload_path / str(company_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    stored_path = target_dir / f"{uuid.uuid4().hex}_{safe_name}"
    stored_path.write_bytes(content)
    return stored_path, file_type
