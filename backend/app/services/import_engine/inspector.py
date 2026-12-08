from __future__ import annotations

import csv
import re
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd

from app.schemas.ingestion import (
    ColumnProfile,
    DatasetClassificationSuggestion,
    FileInspectionReport,
)
from app.services.import_engine.registry import DATASET_REGISTRY

ISO_DATE_RE = re.compile(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:[ T]\d{2}:\d{2}(?::\d{2})?)?$")
SLASH_OR_DASH_DATE_RE = re.compile(r"^(\d{1,2})([/-])(\d{1,2})\2(\d{4})$")
ISO_CURRENCY_CODES = {
    "EGP", "USD", "EUR", "GBP", "SAR", "AED", "KWD", "QAR", "BHD", "OMR", "JOD", "CAD", "AUD", "CHF", "JPY", "INR", "TRY",
}
CURRENCY_SYMBOLS = {"$": "USD", "€": "EUR", "£": "GBP"}
US_NUMBER_RE = re.compile(r"^[+-]?\(?[A-Za-z$€£\s]*\d{1,3}(?:,\d{3})+\.\d+\)?$")
EU_NUMBER_RE = re.compile(r"^[+-]?\(?[A-Za-z$€£\s]*\d{1,3}(?:\.\d{3})+,\d+\)?$")
EU_SIMPLE_COMMA_DECIMAL_RE = re.compile(r"^[+-]?\(?[A-Za-z$€£\s]*\d+,\d{1,2}\)?$")
US_SIMPLE_DOT_DECIMAL_RE = re.compile(r"^[+-]?\(?[A-Za-z$€£\s]*\d+\.\d+\)?$")
AMBIGUOUS_COMMA_THREE_RE = re.compile(r"^[+-]?\(?[A-Za-z$€£\s]*\d{1,3},\d{3}\)?$")
SPACE_THOUSAND_COMMA_DEC_RE = re.compile(r"^[+-]?\(?[A-Za-z$€£\s]*\d{1,3}(?:\s\d{3})+,\d+\)?$")
INTEGER_RE = re.compile(r"^[+-]?\d+$")
BOOL_VALUES = {"true", "false", "yes", "no", "1", "0", "active", "inactive"}


def _normalize_header(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")


def _extract_raw_headers_and_empty_count(
    file_path: Path,
    file_type: str,
    sheet_name: str | None = None,
) -> tuple[list[str], str | None, list[str], int]:
    """Return (sheets, selected_sheet, raw_header_names, empty_row_count)."""
    if file_type == "excel":
        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
        try:
            sheets = list(wb.sheetnames)
            if not sheets:
                raise ValueError("Excel workbook contains no sheets.")
            chosen = sheet_name if (sheet_name and sheet_name in sheets) else sheets[0]
            ws = wb[chosen]
            rows_iter = ws.iter_rows(values_only=True)
            header_row = next(rows_iter, None)
            if header_row is None:
                return sheets, chosen, [], 0
            raw_headers = [str(c).strip() if c is not None else "" for c in header_row]
            empty_rows = 0
            for r in rows_iter:
                if all(v is None or (isinstance(v, str) and v.strip() == "") for v in r):
                    empty_rows += 1
        finally:
            wb.close()
        return sheets, chosen, raw_headers, empty_rows

    # CSV
    raw_headers: list[str] = []
    empty_rows = 0
    with file_path.open("r", encoding="utf-8-sig", errors="replace", newline="") as f:
        reader = csv.reader(f)
        first = next(reader, None)
        if first is not None:
            raw_headers = [c.strip() for c in first]
            for r in reader:
                if not r or all(c.strip() == "" for c in r):
                    empty_rows += 1
    return [], None, raw_headers, empty_rows


def _is_empty_val(v: Any) -> bool:
    if v is None:
        return True
    if isinstance(v, float) and pd.isna(v):
        return True
    if isinstance(v, str) and v.strip() == "":
        return True
    return False


def _infer_column_type(samples: list[Any]) -> str:
    if not samples:
        return "empty"
    date_hits = 0
    decimal_hits = 0
    int_hits = 0
    ccy_hits = 0
    bool_hits = 0

    for val in samples:
        if isinstance(val, (date, datetime, pd.Timestamp)):
            date_hits += 1
            continue
        s = str(val).strip()
        up = s.upper()
        if up in ISO_CURRENCY_CODES or s in CURRENCY_SYMBOLS:
            ccy_hits += 1
            continue
        if s.lower() in BOOL_VALUES:
            bool_hits += 1
        if ISO_DATE_RE.match(s) or SLASH_OR_DASH_DATE_RE.match(s):
            date_hits += 1
            continue
        if INTEGER_RE.match(s):
            int_hits += 1
            decimal_hits += 1
            continue
        if (
            US_NUMBER_RE.match(s)
            or EU_NUMBER_RE.match(s)
            or EU_SIMPLE_COMMA_DECIMAL_RE.match(s)
            or US_SIMPLE_DOT_DECIMAL_RE.match(s)
            or SPACE_THOUSAND_COMMA_DEC_RE.match(s)
            or AMBIGUOUS_COMMA_THREE_RE.match(s)
        ):
            decimal_hits += 1

    n = len(samples)
    if ccy_hits / n >= 0.7:
        return "currency"
    if date_hits / n >= 0.7:
        return "date"
    if int_hits / n >= 0.8:
        return "integer"
    if decimal_hits / n >= 0.7:
        return "decimal"
    if bool_hits / n >= 0.8:
        return "boolean"
    return "string"


def _detect_date_formats(df: pd.DataFrame, date_cols: list[str]) -> tuple[list[str], str | None, bool]:
    """
    Detect date formats across date-like columns.
    NEVER silently guesses between DD/MM/YYYY and MM/DD/YYYY when all values have both parts <= 12.
    """
    iso_dash = 0
    iso_slash = 0
    dmy_slash_certain = 0
    mdy_slash_certain = 0
    dmy_dash_certain = 0
    mdy_dash_certain = 0
    ambig_slash = 0
    ambig_dash = 0

    for col in date_cols:
        for val in df[col].dropna().head(500):
            if isinstance(val, (date, datetime, pd.Timestamp)):
                iso_dash += 1
                continue
            s = str(val).strip()
            if not s:
                continue
            if ISO_DATE_RE.match(s):
                if "-" in s[:10]:
                    iso_dash += 1
                else:
                    iso_slash += 1
                continue
            m = SLASH_OR_DASH_DATE_RE.match(s)
            if m:
                p1, sep, p2 = int(m.group(1)), m.group(2), int(m.group(3))
                if p1 > 12 and p2 <= 12:
                    if sep == "/":
                        dmy_slash_certain += 1
                    else:
                        dmy_dash_certain += 1
                elif p2 > 12 and p1 <= 12:
                    if sep == "/":
                        mdy_slash_certain += 1
                    else:
                        mdy_dash_certain += 1
                elif p1 <= 12 and p2 <= 12:
                    if sep == "/":
                        ambig_slash += 1
                    else:
                        ambig_dash += 1

    detected: list[str] = []
    if iso_dash:
        detected.append("YYYY-MM-DD")
    if iso_slash:
        detected.append("YYYY/MM/DD")
    if dmy_slash_certain:
        detected.append("DD/MM/YYYY")
    if mdy_slash_certain:
        detected.append("MM/DD/YYYY")
    if dmy_dash_certain:
        detected.append("DD-MM-YYYY")
    if mdy_dash_certain:
        detected.append("MM-DD-YYYY")

    # Ambiguous slash dates without disambiguating day > 12 evidence
    ambiguous = False
    if ambig_slash > 0 and dmy_slash_certain == 0 and mdy_slash_certain == 0:
        detected.extend(["DD/MM/YYYY", "MM/DD/YYYY"])
        ambiguous = True
    if ambig_dash > 0 and dmy_dash_certain == 0 and mdy_dash_certain == 0:
        detected.extend(["DD-MM-YYYY", "MM-DD-YYYY"])
        ambiguous = True
    # Conflicting DMY and MDY signals in same file
    if (dmy_slash_certain > 0 and mdy_slash_certain > 0) or (dmy_dash_certain > 0 and mdy_dash_certain > 0):
        ambiguous = True

    # Deduplicate preserving order
    detected = list(dict.fromkeys(detected))

    if ambiguous or len(detected) > 1:
        # Only recommend if a single unambiguous format exists
        recommended = detected[0] if (len(detected) == 1 and not ambiguous) else None
        return detected, recommended, True if (ambiguous or len(detected) > 1) else False
    if len(detected) == 1:
        return detected, detected[0], False
    return [], None, False


def _detect_number_format(df: pd.DataFrame, numeric_cols: list[str]) -> tuple[str | None, str | None, bool]:
    us_hits = 0
    eu_hits = 0
    space_eu_hits = 0
    ambig_comma_three = 0

    for col in numeric_cols:
        for val in df[col].dropna().head(500):
            s = str(val).strip()
            if not s or INTEGER_RE.match(s):
                continue
            if US_NUMBER_RE.match(s) or US_SIMPLE_DOT_DECIMAL_RE.match(s):
                us_hits += 1
            elif SPACE_THOUSAND_COMMA_DEC_RE.match(s):
                space_eu_hits += 1
            elif EU_NUMBER_RE.match(s) or EU_SIMPLE_COMMA_DECIMAL_RE.match(s):
                eu_hits += 1
            elif AMBIGUOUS_COMMA_THREE_RE.match(s):
                ambig_comma_three += 1

    if us_hits > 0 and (eu_hits > 0 or space_eu_hits > 0):
        return None, None, True
    if space_eu_hits > 0:
        return ",", " ", False
    if eu_hits > 0:
        return ",", ".", False
    if us_hits > 0:
        return ".", ",", False
    if ambig_comma_three > 0:
        # e.g. "1,234" could be US thousand 1234 or EU decimal 1.234
        return None, None, True
    return ".", ",", False


def _detect_currencies(df: pd.DataFrame, profiles: list[ColumnProfile]) -> tuple[list[str], bool]:
    ccy_cols = [
        p.name
        for p in profiles
        if p.inferred_type == "currency"
        or _normalize_header(p.name) in ("currency", "curr", "currency_code", "ccy")
    ]
    if not ccy_cols:
        return [], True

    found: set[str] = set()
    missing_rows = False
    for col in ccy_cols[:1]:
        for val in df[col].head(1000):
            if _is_empty_val(val):
                missing_rows = True
                continue
            s = str(val).strip()
            if s in CURRENCY_SYMBOLS:
                found.add(CURRENCY_SYMBOLS[s])
            else:
                up = s.upper()
                if re.fullmatch(r"[A-Z]{3}", up):
                    found.add(up)
    return sorted(found), (len(found) == 0 or missing_rows)


def classify_dataset_type(
    columns: list[str],
    profiles: list[ColumnProfile],
    sample_rows: list[dict[str, Any]],
) -> list[DatasetClassificationSuggestion]:
    """Score all registered dataset types using header signals and sample value patterns."""
    norm_cols = {_normalize_header(c): c for c in columns}
    profile_by_norm = {_normalize_header(p.name): p for p in profiles}

    # Collect sample enum value sets across string columns
    all_sample_tokens: set[str] = set()
    for p in profiles:
        if p.inferred_type == "string":
            for v in p.sample_values:
                all_sample_tokens.add(str(v).strip().lower())

    suggestions: list[DatasetClassificationSuggestion] = []
    for key, schema in DATASET_REGISTRY.items():
        score = 0.0
        reasons: list[str] = []

        # 1. Classification keyword hits
        sig_hits = [sig for sig in schema.classification_signals if sig in norm_cols]
        if sig_hits:
            score += min(0.55, len(sig_hits) * 0.16)
            reasons.append(f"Matched headers: {', '.join(sig_hits[:4])}")

        # 2. Field synonym hits (weighted higher for required fields)
        req_total = max(1, sum(1 for f in schema.fields if f.required))
        req_hits = 0
        opt_hits = 0
        for field_spec in schema.fields:
            if any(syn in norm_cols for syn in field_spec.synonyms):
                if field_spec.required:
                    req_hits += 1
                else:
                    opt_hits += 1
        score += 0.30 * (req_hits / req_total)
        score += min(0.15, opt_hits * 0.03)

        # 3. Domain-specific discriminating rules (prevent misclassifying bank/budget/COA/invoices as transactions!)
        if key == "bank_statements":
            if ("debit" in norm_cols or "withdrawal" in norm_cols) and ("credit" in norm_cols or "deposit" in norm_cols):
                score += 0.25
                reasons.append("Has Debit/Credit statement columns")
            if {"inflow", "outflow"} & all_sample_tokens:
                score += 0.20
                reasons.append("Contains inflow/outflow values")
            if "running_balance" in norm_cols or "balance" in norm_cols and "opening_balance" not in norm_cols:
                score += 0.10
        elif key == "budgets":
            if "planned_amount" in norm_cols or "budget_amount" in norm_cols or "budgeted_amount" in norm_cols:
                score += 0.30
                reasons.append("Contains planned/budget amount column")
            if "period_start" in norm_cols or "fiscal_year" in norm_cols:
                score += 0.20
                reasons.append("Contains budget period/fiscal year fields")
        elif key == "chart_of_accounts":
            if ("account_code" in norm_cols or "gl_code" in norm_cols or "code" in norm_cols) and (
                "account_type" in norm_cols or "opening_balance" in norm_cols
            ):
                score += 0.35
                reasons.append("Contains account code & type/opening balance")
            if {"asset", "liability", "equity"} & all_sample_tokens:
                score += 0.25
                reasons.append("Contains asset/liability/equity account types")
        elif key == "transactions":
            if {"revenue", "expense"} & all_sample_tokens and "planned_amount" not in norm_cols and "account_type" not in norm_cols:
                score += 0.20
                reasons.append("Contains revenue/expense transaction values")
            if "transaction_date" in norm_cols and ("amount" in norm_cols or "debit" in norm_cols):
                score += 0.15
        elif key == "sales_invoices":
            if ("invoice_number" in norm_cols or "invoice_no" in norm_cols) and "due_date" in norm_cols:
                score += 0.35
                reasons.append("Contains invoice number & due date")
        elif key == "purchase_bills":
            if ("bill_number" in norm_cols or "bill_no" in norm_cols) and "due_date" in norm_cols:
                score += 0.35
                reasons.append("Contains bill number & due date")
        elif key == "customers":
            if "customer_name" in norm_cols and "email" in norm_cols and "amount" not in norm_cols:
                score += 0.35
                reasons.append("Customer directory columns without monetary transaction amounts")
        elif key == "vendors":
            if ("vendor_name" in norm_cols or "supplier_name" in norm_cols) and "email" in norm_cols and "amount" not in norm_cols:
                score += 0.35
                reasons.append("Vendor directory columns without monetary transaction amounts")
        elif key == "products_services":
            if "sku" in norm_cols and "unit_price" in norm_cols:
                score += 0.40
                reasons.append("Contains SKU & unit price columns")

        # Penalize if profile has zero date columns for date-required types
        has_date_col = any(p.inferred_type == "date" for p in profiles)
        if key in ("transactions", "bank_statements", "budgets", "sales_invoices", "purchase_bills") and not has_date_col:
            score *= 0.65

        confidence = round(min(0.99, max(0.0, score)), 2)
        if confidence >= 0.15:
            suggestions.append(
                DatasetClassificationSuggestion(
                    dataset_type=key,
                    label=schema.label,
                    confidence=confidence,
                    supported=schema.implemented,
                    reasons=reasons or ["Header structure partial match"],
                )
            )

    suggestions.sort(key=lambda s: s.confidence, reverse=True)
    return suggestions[:5]


def inspect_file_intelligently(
    file_path: Path,
    file_type: str,
    sheet_name: str | None = None,
) -> tuple[FileInspectionReport, list[str], list[dict[str, Any]]]:
    """
    Deeply inspect a CSV or Excel file:
    - worksheets, empty rows, duplicate headers
    - column profiles & inferred data types
    - date format & ambiguity detection
    - decimal / thousand separator & ambiguity detection
    - currency detection
    - ranked dataset type classification suggestions
    Returns (inspection_report, clean_columns, sample_rows).
    """
    sheets, chosen_sheet, raw_headers, empty_rows = _extract_raw_headers_and_empty_count(
        file_path, file_type, sheet_name=sheet_name
    )

    header_counts = Counter(h for h in raw_headers if h)
    duplicate_headers = sorted([h for h, cnt in header_counts.items() if cnt > 1])

    if file_type == "excel":
        df = pd.read_excel(file_path, sheet_name=chosen_sheet or 0, dtype=object)
    else:
        df = pd.read_csv(file_path, dtype=object)

    df = df.dropna(how="all")
    columns = [str(c).strip() for c in df.columns]
    df.columns = columns

    profiles: list[ColumnProfile] = []
    date_cols: list[str] = []
    numeric_cols: list[str] = []

    for col in columns:
        series = df[col]
        non_empty = [v for v in series.tolist() if not _is_empty_val(v)]
        null_count = len(df) - len(non_empty)
        inferred = _infer_column_type(non_empty[:200])
        if inferred == "date":
            date_cols.append(col)
        elif inferred in ("decimal", "integer"):
            numeric_cols.append(col)
        # Distinct sample values serialized safely
        seen_s: list[Any] = []
        for v in non_empty[:50]:
            sv = v.isoformat() if isinstance(v, (date, datetime, pd.Timestamp)) else v
            if sv not in seen_s:
                seen_s.append(sv)
            if len(seen_s) >= 5:
                break
        profiles.append(
            ColumnProfile(
                name=col,
                inferred_type=inferred,
                non_null_count=len(non_empty),
                null_count=null_count,
                sample_values=seen_s,
            )
        )

    detected_dates, rec_date_fmt, date_ambig = _detect_date_formats(df, date_cols)
    dec_sep, thou_sep, num_ambig = _detect_number_format(df, numeric_cols)
    detected_ccys, req_explicit_ccy = _detect_currencies(df, profiles)

    sample_df = df.head(15).where(pd.notnull(df.head(15)), None)
    sample_rows = [
        {
            k: (v.isoformat() if isinstance(v, (date, datetime, pd.Timestamp)) else v)
            for k, v in row.items()
        }
        for row in sample_df.to_dict(orient="records")
    ]

    dataset_suggestions = classify_dataset_type(columns, profiles, sample_rows)

    report = FileInspectionReport(
        file_type="excel" if file_type == "excel" else "csv",
        sheets=sheets,
        selected_sheet=chosen_sheet,
        total_rows_detected=len(df),
        empty_rows_detected=empty_rows,
        duplicate_headers=duplicate_headers,
        column_profiles=profiles,
        detected_date_formats=detected_dates,
        recommended_date_format=rec_date_fmt,
        date_format_ambiguous=date_ambig,
        detected_decimal_separator=dec_sep,
        detected_thousand_separator=thou_sep,
        number_format_ambiguous=num_ambig,
        detected_currencies=detected_ccys,
        requires_explicit_currency=req_explicit_ccy,
        dataset_suggestions=dataset_suggestions,
    )
    return report, columns, sample_rows
