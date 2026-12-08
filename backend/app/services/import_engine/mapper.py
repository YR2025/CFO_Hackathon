from __future__ import annotations

import re
from typing import Any

from app.schemas.ingestion import ColumnProfile, FieldMappingConfidence, MappingCandidate
from app.services.import_engine.registry import FieldSpec, get_dataset_schema

HIGH_CONFIDENCE_THRESHOLD = 0.85
MEDIUM_CONFIDENCE_THRESHOLD = 0.60


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.strip().lower()).strip("_")


def _tokens(text: str) -> set[str]:
    return {t for t in _norm(text).split("_") if t}


def _type_compatibility_score(field_type: str, col_type: str) -> tuple[float, str]:
    if col_type == "empty":
        return -0.10, "column appears empty"
    if field_type == "date":
        return (0.18, "date type match") if col_type == "date" else (-0.25, f"type mismatch ({col_type})")
    if field_type == "decimal":
        return (0.15, "numeric type match") if col_type in ("decimal", "integer") else (-0.25, f"type mismatch ({col_type})")
    if field_type == "integer":
        return (0.15, "integer type match") if col_type == "integer" else (-0.15, f"type mismatch ({col_type})")
    if field_type == "currency":
        return (0.20, "ISO currency values detected") if col_type == "currency" else (-0.10, f"non-currency ({col_type})")
    if field_type == "boolean":
        return (0.15, "boolean values detected") if col_type == "boolean" else (0.0, "")
    if field_type == "enum":
        return (0.05, "text/enum compatible") if col_type == "string" else (-0.15, f"type mismatch ({col_type})")
    return (0.05, "string compatible") if col_type in ("string", "integer") else (0.0, "")


def _sample_pattern_boost(field: FieldSpec, samples: list[Any]) -> tuple[float, str]:
    if not samples:
        return 0.0, ""
    lowered = {str(v).strip().lower() for v in samples if v is not None}
    if not lowered:
        return 0.0, ""

    if field.enum_values:
        enum_set = set(field.enum_values)
        # Extended aliases for enum value matching
        alias_map = {
            "revenue": {"revenue", "income", "sale", "sales"},
            "expense": {"expense", "cost", "bill"},
            "adjustment": {"adjustment"},
            "inflow": {"inflow", "in", "credit", "cr", "receipt", "deposit"},
            "outflow": {"outflow", "out", "debit", "dr", "payment", "withdrawal", "disbursement"},
        }
        expanded = set(enum_set)
        for ev in enum_set:
            expanded |= alias_map.get(ev, set())
        overlap = lowered & expanded
        if overlap and len(overlap) / len(lowered) >= 0.6:
            return 0.25, f"sample values match {field.key} enum"
        if field.key in ("type", "direction", "account_type", "line_type") and not overlap:
            return -0.20, "sample values do not match expected enum"

    if field.key == "code" and all(re.fullmatch(r"[A-Za-z0-9\-_.]{2,20}", str(v).strip()) for v in samples):
        return 0.10, "account code pattern"
    return 0.0, ""


def score_field_to_column(
    field: FieldSpec,
    col_name: str,
    profile: ColumnProfile | None,
) -> tuple[float, str]:
    nc = _norm(col_name)
    reasons: list[str] = []
    base = 0.0

    if nc == field.key:
        base = 0.96
        reasons.append("exact field name match")
    elif nc in field.synonyms:
        idx = field.synonyms.index(nc)
        base = max(0.84, 0.94 - idx * 0.015)
        reasons.append(f"exact synonym '{nc}'")
    else:
        col_toks = _tokens(col_name)
        best_jaccard = 0.0
        for syn in (field.key, *field.synonyms):
            syn_toks = _tokens(syn)
            if not syn_toks or not col_toks:
                continue
            inter = len(col_toks & syn_toks)
            union = len(col_toks | syn_toks)
            j = inter / union
            if syn in nc or nc in syn:
                j = max(j, 0.65)
            best_jaccard = max(best_jaccard, j)
        if best_jaccard >= 0.5:
            base = 0.55 + (best_jaccard - 0.5) * 0.55
            reasons.append("partial header alias match")

    if profile is not None:
        t_delta, t_reason = _type_compatibility_score(field.type, profile.inferred_type)
        p_delta, p_reason = _sample_pattern_boost(field, profile.sample_values)
        if base == 0.0 and p_delta >= 0.20 and t_delta > 0:
            base = 0.55
        if base > 0:
            base += t_delta + p_delta
            if t_reason and t_delta != 0:
                reasons.append(t_reason)
            if p_reason and p_delta != 0:
                reasons.append(p_reason)

    score = round(min(0.99, max(0.0, base)), 2)
    return score, "; ".join(reasons)


def compute_column_mapping_suggestions(
    columns: list[str],
    dataset_type: str = "transactions",
    profiles: list[ColumnProfile] | None = None,
) -> tuple[dict[str, str], list[FieldMappingConfidence], bool]:
    """
    Compute automatic column mappings with confidence scores and ambiguity flags.
    Returns (flat_mapping, detailed_suggestions, requires_mapping_confirmation).
    """
    schema = get_dataset_schema(dataset_type)
    profile_map = {p.name: p for p in (profiles or [])}

    # Build full score matrix
    field_candidates: dict[str, list[MappingCandidate]] = {}
    all_pairs: list[tuple[float, str, str, str]] = []

    for f in schema.fields:
        cands: list[MappingCandidate] = []
        for col in columns:
            sc, reason = score_field_to_column(f, col, profile_map.get(col))
            if sc >= 0.40:
                cands.append(MappingCandidate(source_column=col, confidence=sc, reason=reason))
                all_pairs.append((sc, f.key, col, reason))
        cands.sort(key=lambda c: c.confidence, reverse=True)
        field_candidates[f.key] = cands[:3]

    # Greedy 1-to-1 assignment by highest score
    all_pairs.sort(key=lambda item: item[0], reverse=True)
    assigned_fields: dict[str, tuple[str, float, str]] = {}
    used_columns: set[str] = set()

    for sc, fkey, col, reason in all_pairs:
        if sc < MEDIUM_CONFIDENCE_THRESHOLD:
            continue
        if fkey in assigned_fields or col in used_columns:
            continue
        assigned_fields[fkey] = (col, sc, reason)
        used_columns.add(col)

    flat_mapping: dict[str, str] = {}
    detailed: list[FieldMappingConfidence] = []
    requires_confirmation = False

    for f in schema.fields:
        cands = field_candidates.get(f.key, [])
        if f.key in assigned_fields:
            col, sc, reason = assigned_fields[f.key]
            flat_mapping[f.key] = col
            if sc >= HIGH_CONFIDENCE_THRESHOLD:
                level = "high"
            elif sc >= MEDIUM_CONFIDENCE_THRESHOLD:
                level = "medium"
            else:
                level = "low"

            # Ambiguous if second candidate is within 0.08 of the chosen candidate
            is_ambiguous = len(cands) >= 2 and (cands[0].confidence - cands[1].confidence) <= 0.08
            needs_conf = level != "high" or is_ambiguous
            if needs_conf:
                requires_confirmation = True
                if is_ambiguous and "ambiguous" not in reason.lower():
                    reason = f"{reason}; close alternative '{cands[1].source_column}'"
            detailed.append(
                FieldMappingConfidence(
                    target_field=f.key,
                    label=f.label,
                    required=f.required,
                    source_column=col,
                    confidence=sc,
                    confidence_level=level,  # type: ignore[arg-type]
                    needs_confirmation=needs_conf,
                    reason=reason,
                    candidates=cands,
                )
            )
        else:
            needs_conf = f.required
            if f.required:
                requires_confirmation = True
            detailed.append(
                FieldMappingConfidence(
                    target_field=f.key,
                    label=f.label,
                    required=f.required,
                    source_column=None,
                    confidence=0.0,
                    confidence_level="unmapped",
                    needs_confirmation=needs_conf,
                    reason="Required field not automatically matched" if f.required else "Optional field unmapped",
                    candidates=cands,
                )
            )

    # Dataset-specific amount/debit+credit requirement check
    if schema.supports_debit_credit:
        has_amount = "amount" in flat_mapping
        has_dc = "debit" in flat_mapping or "credit" in flat_mapping
        if not has_amount and not has_dc:
            requires_confirmation = True

    return flat_mapping, detailed, requires_confirmation
