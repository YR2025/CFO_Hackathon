"""
Pure-code Deterministic Evidence Verifier for SmartLedger CFO Agent.

Never calls an LLM to verify LLM output.
Responsibilities:
- Extracts Arabic/English numbers with scaling (`ألف`/`k` x1,000, `مليون`/`M` x1,000,000, `%`/`٪`).
- Excludes dates, evidence tags (E1..En), round/step counters, and numbers quoted from the prompt.
- Verifies every financial number against authoritative tool values from cited `evidence_ids`
  using half-last-visible-digit tolerance.
- Rejects fake/missing `evidence_ids` or ungrounded numbers, logs immutable `VerifierEvent`
  BEFORE replacing text with a verified deterministic template.
- Supports `demo_plant_wrong_number` ONLY when `cfo_agent_demo_mode=True`.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import re
from typing import Any

from app.services.cfo_agent.contracts import (
    AgentClaim,
    Memo,
    ToolCallRecord,
    VerifierEvent,
)

_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬−", "0123456789.,-")

# Strip dates (YYYY-MM-DD, DD/MM/YYYY, YYYY-MM), evidence IDs (E1..E99), and round tags before numeric scan.
_DATE_ISO_RE = re.compile(r"\b20\d{2}[-/]\d{1,2}(?:[-/]\d{1,2})?\b")
_DATE_DMY_RE = re.compile(r"\b\d{1,2}/\d{1,2}/20\d{2}\b")
_YEAR_RE = re.compile(r"\b20\d{2}\b")
_EVIDENCE_TAG_RE = re.compile(r"\bE\d+\b", re.IGNORECASE)
_ROUND_TAG_RE = re.compile(r"(?:الجولة|round|step|الخطوة)\s*\d+", re.IGNORECASE)

# Match numbers with optional sign, thousands commas, decimal part, and optional scale/percent suffix.
_NUMBER_TOKEN_RE = re.compile(
    r"(?P<sign>[+-])?\s*(?P<num>\d{1,3}(?:,\d{3})+|\d+)(?:\.(?P<dec>\d+))?\s*(?P<unit>%|٪|ألف|الاف|آلاف|مليون|k|K|M)?(?![A-Za-z0-9_])"
)


def normalize_arabic_numerals(text: str) -> str:
    return (text or "").translate(_ARABIC_DIGITS)


def extract_numeric_claims(text: str, *, ignored_numbers: set[Decimal] | None = None) -> list[tuple[str, Decimal, Decimal]]:
    """
    Extract financial numbers from Arabic/English text.
    Returns list of `(raw_token, scaled_value, tolerance)` tuples.
    Tolerance = half of the last visible digit (e.g., `24.8` -> `0.05`, `214 ألف` -> `500`, `61,000` -> `0.5`).
    """
    norm = normalize_arabic_numerals(text)
    cleaned = _DATE_ISO_RE.sub(" ", norm)
    cleaned = _DATE_DMY_RE.sub(" ", cleaned)
    cleaned = _YEAR_RE.sub(" ", cleaned)
    cleaned = _EVIDENCE_TAG_RE.sub(" ", cleaned)
    cleaned = _ROUND_TAG_RE.sub(" ", cleaned)

    ignore = ignored_numbers or set()
    extracted: list[tuple[str, Decimal, Decimal]] = []

    for match in _NUMBER_TOKEN_RE.finditer(cleaned):
        raw_num = match.group("num").replace(",", "")
        dec_part = match.group("dec") or ""
        unit = (match.group("unit") or "").strip()
        sign = -1 if match.group("sign") == "-" else 1

        num_str = f"{raw_num}.{dec_part}" if dec_part else raw_num
        try:
            base_val = Decimal(num_str)
        except InvalidOperation:
            continue

        scale = Decimal("1")
        if unit in ("ألف", "الاف", "آلاف", "k", "K"):
            scale = Decimal("1000")
        elif unit in ("مليون", "M"):
            scale = Decimal("1000000")

        scaled = base_val * scale * Decimal(sign)

        # Skip small pure ordinal counts (e.g., "3 فئات" or "1") only when unscaled & integer <= 10 without %
        # Wait: keep percentage values like 15% and any value >= 10 or scaled; skip tiny counts like 1,2,3 unless %
        if scale == Decimal("1") and not dec_part and unit not in ("%", "٪") and abs(base_val) <= Decimal("5"):
            continue

        # Skip explicit prompt numbers (e.g., 15% from "cut Marketing 15%?")
        if any(abs(abs(scaled) - abs(ign)) <= Decimal("0.01") for ign in ignore):
            continue

        # Half of last visible digit tolerance
        dec_places = len(dec_part)
        half_ulp = Decimal("0.5") * (Decimal("10") ** (-dec_places)) * scale
        tolerance = max(half_ulp, Decimal("0.01"))
        extracted.append((match.group(0).strip(), scaled, tolerance))

    return extracted


def _collect_authoritative_numbers(obj: Any, bucket: set[Decimal]) -> None:
    """Recursively gather authoritative Decimal numbers from tool `data` and `evidence.metrics`."""
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float, Decimal)):
        try:
            val = Decimal(str(obj))
            bucket.add(val)
            bucket.add(abs(val))
        except InvalidOperation:
            return
        return
    if isinstance(obj, str):
        s = obj.strip().replace(",", "")
        if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", s):
            try:
                val = Decimal(s)
                bucket.add(val)
                bucket.add(abs(val))
            except InvalidOperation:
                pass
        return
    if isinstance(obj, list):
        for item in obj:
            _collect_authoritative_numbers(item, bucket)
        return
    if isinstance(obj, dict):
        for v in obj.values():
            _collect_authoritative_numbers(v, bucket)


def gather_evidence_numbers(
    evidence_ids: list[str],
    evidence_map: dict[str, ToolCallRecord],
) -> tuple[set[Decimal], list[str]]:
    """Return `(authoritative_numbers, missing_evidence_ids)` for the cited IDs."""
    missing: list[str] = []
    numbers: set[Decimal] = set()
    for eid in evidence_ids:
        rec = evidence_map.get(eid)
        if rec is None or not rec.ok:
            missing.append(eid)
            continue
        _collect_authoritative_numbers(rec.output_payload, numbers)
        for ev in rec.evidence:
            _collect_authoritative_numbers(ev.metrics, numbers)
    return numbers, missing


def verify_text_against_evidence(
    *,
    text: str,
    evidence_ids: list[str],
    evidence_map: dict[str, ToolCallRecord],
    ignored_numbers: set[Decimal] | None = None,
) -> tuple[bool, list[str]]:
    """
    Pure-code verification of all numeric claims inside `text`.
    Returns `(is_valid, list_of_errors)`.
    """
    errors: list[str] = []
    auth_numbers, missing_ids = gather_evidence_numbers(evidence_ids, evidence_map)
    for mid in missing_ids:
        errors.append(f"Cited evidence_id '{mid}' does not exist or failed execution.")

    numeric_mentions = extract_numeric_claims(text, ignored_numbers=ignored_numbers)
    if numeric_mentions and not evidence_ids:
        errors.append("Numerical claim provided without any cited evidence_ids.")

    for raw_tok, val, tol in numeric_mentions:
        matched = False
        for ref in auth_numbers:
            if abs(val - ref) <= tol or abs(abs(val) - abs(ref)) <= tol:
                matched = True
                break
        if not matched:
            errors.append(
                f"Unverified number '{raw_tok}' (value={val}, tolerance=±{tol}) not supported by cited evidence {evidence_ids}."
            )

    return len(errors) == 0, errors


def maybe_plant_demo_wrong_number(
    claim: AgentClaim,
    *,
    demo_mode_enabled: bool,
    plant_requested: bool,
) -> AgentClaim:
    """
    Controlled demo trigger: injects an intentional wrong number (241 instead of 214)
    into Growth's claim ONLY when both `cfo_agent_demo_mode=True` AND `demo_plant_wrong_number=True`.
    If demo mode is off, silently ignores the request with zero error.
    """
    if not (demo_mode_enabled and plant_requested):
        return claim
    if claim.role != "growth":
        return claim
    updated_text = claim.claim
    if "214,000" in updated_text:
        updated_text = updated_text.replace("214,000", "241,000", 1)
    elif "214" in updated_text:
        updated_text = updated_text.replace("214", "241", 1)
    else:
        updated_text = f"{updated_text} (مصروف التسويق المزعوم 241,000.00)"
    return claim.model_copy(update={"claim": updated_text})


def verify_and_sanitize_claim(
    claim: AgentClaim,
    *,
    evidence_map: dict[str, ToolCallRecord],
    fallback_text: str,
    fallback_evidence_ids: list[str],
    verifier_events: list[VerifierEvent],
    ignored_numbers: set[Decimal] | None = None,
) -> AgentClaim:
    """Verify an AgentClaim; if invalid, log VerifierEvent before replacing with deterministic template."""
    ok, errors = verify_text_against_evidence(
        text=claim.claim,
        evidence_ids=claim.evidence_ids,
        evidence_map=evidence_map,
        ignored_numbers=ignored_numbers,
    )
    if ok:
        return claim.model_copy(update={"accepted": True})

    # Log immutable VerifierEvent BEFORE replacement
    verifier_events.append(
        VerifierEvent(
            role=claim.role,
            original_text=claim.claim,
            errors=errors,
            replaced_with=fallback_text,
        )
    )
    return claim.model_copy(
        update={
            "accepted": False,
            "claim": fallback_text,
            "evidence_ids": fallback_evidence_ids,
        }
    )


def verify_memo(
    memo: Memo,
    *,
    evidence_map: dict[str, ToolCallRecord],
    fallback_recommendation: str,
    verifier_events: list[VerifierEvent],
    ignored_numbers: set[Decimal] | None = None,
) -> Memo:
    """Verify the Moderator's final Memo recommendation and log VerifierEvent if rejected."""
    ok, errors = verify_text_against_evidence(
        text=memo.recommendation,
        evidence_ids=memo.evidence_ids,
        evidence_map=evidence_map,
        ignored_numbers=ignored_numbers,
    )
    if ok:
        return memo

    verifier_events.append(
        VerifierEvent(
            role="moderator",
            original_text=memo.recommendation,
            errors=errors,
            replaced_with=fallback_recommendation,
        )
    )
    return memo.model_copy(update={"recommendation": fallback_recommendation})
