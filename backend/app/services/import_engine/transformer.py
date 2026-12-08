from __future__ import annotations

import calendar
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

import pandas as pd

QUANT = Decimal("0.01")
ZERO = Decimal("0.00")

DATE_FORMAT_STRPTIME: dict[str, str] = {
    "YYYY-MM-DD": "%Y-%m-%d",
    "YYYY/MM/DD": "%Y/%m/%d",
    "DD/MM/YYYY": "%d/%m/%Y",
    "MM/DD/YYYY": "%m/%d/%Y",
    "DD-MM-YYYY": "%d-%m-%Y",
    "MM-DD-YYYY": "%m-%d-%Y",
}

ISO_DATE_RE = re.compile(r"^(\d{4})([/-])(\d{1,2})\2(\d{1,2})(?:[ T]\d{2}:\d{2}(?::\d{2})?)?$")
DMY_OR_MDY_RE = re.compile(r"^(\d{1,2})([/-])(\d{1,2})\2(\d{4})$")

CURRENCY_ALIASES: dict[str, str] = {
    "$": "USD",
    "US$": "USD",
    "USD$": "USD",
    "€": "EUR",
    "£": "GBP",
    "LE": "EGP",
    "L.E.": "EGP",
    "E£": "EGP",
}

CURRENCY_PREFIX_STRIP_RE = re.compile(
    r"^(EGP|USD|EUR|GBP|SAR|AED|KWD|QAR|BHD|OMR|JOD|CAD|AUD|CHF|LE|L\.E\.|US\$|E£|\$|€|£)\s*",
    re.IGNORECASE,
)
CURRENCY_SUFFIX_STRIP_RE = re.compile(
    r"\s*(EGP|USD|EUR|GBP|SAR|AED|KWD|QAR|BHD|OMR|JOD|CAD|AUD|CHF|LE|L\.E\.|\$|€|£)$",
    re.IGNORECASE,
)


def is_empty(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, float) and pd.isna(val):
        return True
    if isinstance(val, str) and val.strip() == "":
        return True
    return False


def normalize_whitespace(val: Any) -> str | None:
    if is_empty(val):
        return None
    cleaned = re.sub(r"\s+", " ", str(val).strip())
    return cleaned or None


def normalize_reference(val: Any) -> str | None:
    cleaned = normalize_whitespace(val)
    if not cleaned:
        return None
    return cleaned.strip()


def normalize_currency(val: Any, fallback_currency: str | None = None) -> tuple[str | None, str | None]:
    """Return (iso_currency_3, error_code)."""
    cleaned = normalize_whitespace(val)
    if not cleaned:
        if fallback_currency:
            fb = fallback_currency.strip().upper()
            if re.fullmatch(r"[A-Z]{3}", fb):
                return fb, None
        return None, "MISSING_CURRENCY"

    up = cleaned.upper()
    if up in CURRENCY_ALIASES:
        return CURRENCY_ALIASES[up], None
    if cleaned in CURRENCY_ALIASES:
        return CURRENCY_ALIASES[cleaned], None
    if re.fullmatch(r"[A-Z]{3}", up):
        return up, None
    return None, "INVALID_CURRENCY"


def parse_date_strict(val: Any, date_format: str = "auto") -> tuple[date | None, str | None]:
    """
    Deterministically parse a date value.
    Returns (parsed_date, error_code).
    When date_format == 'auto', refuses to guess ambiguous DD/MM/YYYY vs MM/DD/YYYY dates
    where both parts are <= 12, returning (None, 'AMBIGUOUS_DATE_FORMAT').
    """
    if is_empty(val):
        return None, "MISSING_DATE"
    if isinstance(val, pd.Timestamp):
        if pd.isna(val):
            return None, "MISSING_DATE"
        return val.date(), None
    if isinstance(val, datetime):
        return val.date(), None
    if isinstance(val, date):
        return val, None

    text = str(val).strip()
    if date_format != "auto" and date_format in DATE_FORMAT_STRPTIME:
        fmt = DATE_FORMAT_STRPTIME[date_format]
        # Allow optional time suffix if ISO
        candidate = text[:10] if len(text) >= 10 and date_format.startswith("YYYY") else text
        try:
            return datetime.strptime(candidate, fmt).date(), None
        except ValueError:
            return None, "INVALID_DATE"

    # Auto mode: unambiguous ISO first
    m_iso = ISO_DATE_RE.match(text)
    if m_iso:
        y, mo, d = int(m_iso.group(1)), int(m_iso.group(3)), int(m_iso.group(4))
        try:
            return date(y, mo, d), None
        except ValueError:
            return None, "INVALID_DATE"

    # Auto mode: slash or dash DMY / MDY
    m_amb = DMY_OR_MDY_RE.match(text)
    if m_amb:
        p1, p2, y = int(m_amb.group(1)), int(m_amb.group(3)), int(m_amb.group(4))
        if p1 > 12 and 1 <= p2 <= 12:
            try:
                return date(y, p2, p1), None
            except ValueError:
                return None, "INVALID_DATE"
        if p2 > 12 and 1 <= p1 <= 12:
            try:
                return date(y, p1, p2), None
            except ValueError:
                return None, "INVALID_DATE"
        if 1 <= p1 <= 12 and 1 <= p2 <= 12:
            if p1 == p2:
                # e.g. 05/05/2026 is identical in both DMY and MDY!
                return date(y, p1, p2), None
            return None, "AMBIGUOUS_DATE_FORMAT"
        return None, "INVALID_DATE"

    # Named month formats (unambiguous like '15-Jan-2026' or 'Jan 15, 2026')
    for fmt in ("%d-%b-%Y", "%d %b %Y", "%b %d, %Y", "%d-%B-%Y", "%B %d, %Y"):
        try:
            return datetime.strptime(text, fmt).date(), None
        except ValueError:
            continue

    return None, "INVALID_DATE"


def parse_decimal_strict(
    val: Any,
    decimal_separator: str = "auto",
    thousand_separator: str = "auto",
) -> tuple[Decimal | None, Decimal | None, str | None]:
    """
    Parse monetary amount strictly into Decimal.
    Returns (exact_raw_decimal, quantized_2dp_decimal, error_code).
    Supports parenthesized negatives '(1,250.50)', currency prefixes/suffixes,
    US (1,234.56) and European (1.234,56 / 1 234,56 / 1234,56) formats.
    """
    if is_empty(val):
        return None, None, "MISSING_AMOUNT"
    if isinstance(val, Decimal):
        if val.is_nan() or val.is_infinite():
            return None, None, "INVALID_AMOUNT"
        return val, val.quantize(QUANT, rounding=ROUND_HALF_UP), None
    if isinstance(val, (int, float)):
        if isinstance(val, float) and pd.isna(val):
            return None, None, "MISSING_AMOUNT"
        dec = Decimal(str(val))
        return dec, dec.quantize(QUANT, rounding=ROUND_HALF_UP), None

    text = str(val).strip()
    is_negative = False
    if text.startswith("(") and text.endswith(")"):
        is_negative = True
        text = text[1:-1].strip()

    if text.startswith("-"):
        is_negative = True
        text = text[1:].strip()
    elif text.startswith("+"):
        text = text[1:].strip()

    text = CURRENCY_PREFIX_STRIP_RE.sub("", text)
    text = CURRENCY_SUFFIX_STRIP_RE.sub("", text)
    text = text.strip()
    # Handle sign placed after currency prefix e.g. 'EGP -500.00'
    if text.startswith("-"):
        is_negative = True
        text = text[1:].strip()

    if not text:
        return None, None, "INVALID_AMOUNT"

    # Normalize spaces used as thousand separators (including NBSP)
    text = text.replace("\u00a0", " ")

    cleaned: str
    if decimal_separator == ",":
        # Comma is decimal separator; strip dots and spaces as thousand separators
        if thousand_separator in (".", "auto"):
            text = text.replace(".", "")
        if thousand_separator in (" ", "auto"):
            text = text.replace(" ", "")
        cleaned = text.replace(",", ".")
    elif decimal_separator == ".":
        # Dot is decimal separator; strip commas and spaces as thousand separators
        if thousand_separator in (",", "auto"):
            text = text.replace(",", "")
        if thousand_separator in (" ", "auto"):
            text = text.replace(" ", "")
        cleaned = text
    else:
        # Auto-detect separator per string deterministically
        compact = text.replace(" ", "")
        has_dot = "." in compact
        has_comma = "," in compact
        if has_dot and has_comma:
            # Whichever appears last is the decimal separator
            if compact.rfind(",") > compact.rfind("."):
                cleaned = compact.replace(".", "").replace(",", ".")
            else:
                cleaned = compact.replace(",", "")
        elif has_comma and not has_dot:
            parts = compact.split(",")
            if len(parts) == 2 and 1 <= len(parts[1]) <= 2:
                # e.g. 1250,75 -> EU decimal comma
                cleaned = f"{parts[0]}.{parts[1]}"
            elif all(len(p) == 3 for p in parts[1:]) and len(parts[0]) <= 3:
                # e.g. 1,500 or 1,250,000 -> thousand separator
                cleaned = compact.replace(",", "")
            else:
                return None, None, "INVALID_AMOUNT"
        else:
            cleaned = compact

    try:
        raw_dec = Decimal(cleaned)
        if raw_dec.is_nan() or raw_dec.is_infinite():
            return None, None, "INVALID_AMOUNT"
        if is_negative:
            raw_dec = -raw_dec
        quantized = raw_dec.quantize(QUANT, rounding=ROUND_HALF_UP)
        return raw_dec, quantized, None
    except (InvalidOperation, ValueError):
        return None, None, "INVALID_AMOUNT"


def parse_boolean_strict(val: Any, default: bool = True) -> tuple[bool | None, str | None]:
    if is_empty(val):
        return default, None
    if isinstance(val, bool):
        return val, None
    s = str(val).strip().lower()
    if s in ("true", "yes", "y", "1", "active", "enabled"):
        return True, None
    if s in ("false", "no", "n", "0", "inactive", "disabled"):
        return False, None
    return None, "INVALID_BOOLEAN"


def default_period_end(period_start: date, period_type: str = "monthly") -> date:
    if period_type == "annual":
        return date(period_start.year, 12, 31)
    if period_type == "quarterly":
        end_month = min(12, period_start.month + 2)
        last_day = calendar.monthrange(period_start.year, end_month)[1]
        return date(period_start.year, end_month, last_day)
    last_day = calendar.monthrange(period_start.year, period_start.month)[1]
    return date(period_start.year, period_start.month, last_day)
