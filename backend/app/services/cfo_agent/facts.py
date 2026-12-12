"""
Deterministic Facts & Placeholder Rendering Engine (v1.2 AI-01).

Prevents LLMs from ever writing raw financial numbers:
- Extracts structured `Fact` objects (`F1..Fn`) from every successful `ToolCallRecord`.
- Renders `{Fn}` placeholders into formatted text + exact character `TextSpan`s (`RenderedText`).
- Strictly validates templates before rendering:
  * `unknown_fact`: placeholder `{Fn}` not in available facts
  * `raw_number`: any Arabic/Persian/Western digit `[0-9٠-٩۰-۹]` written directly in the template
  * `number_word`: Arabic/English number words ("ألف", "ستين", "thousand", "half", "percent", ...)
  * `banned_phrase`: LLM meta/disclaimer phrases ("بيانات وهمية", "غير حقيقية", "as an ai", ...)
  * `ranking_without_fact`: superlative/ranking words ("الأكبر", "top", "largest") in a sentence without a ranking Fact
  * `unknown_entity`: explicit entity mention outside company's known dimensions
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
import re
from typing import Any

from app.services.cfo_agent.contracts import Fact, RenderedText, TextSpan, ToolCallRecord

FACT_KEY_RE = re.compile(r"^F(?:[0-9]+|_[A-Za-z][A-Za-z0-9_]*)$")
_PLACEHOLDER_RE = re.compile(r"\{(F(?:[0-9]+|_[A-Za-z][A-Za-z0-9_]*))\}")
_RAW_DIGIT_RE = re.compile(r"[0-9\u0660-\u0669\u06F0-\u06F9]")

_AR_LETTER = r"\u0621-\u064A"
_AR_TASHKEEL_STRIP_RE = re.compile(r"[\u064B-\u065F\u0670]")
_AR_ALEF_NORM = str.maketrans("أإآةى", "اااهي")

_QUARTER_WORD_RE = re.compile(
    rf"(?<![{_AR_LETTER}])[وفبكل]?ربع(?!\s*(?:سنوي|السنه|سنه))(?![{_AR_LETTER}])"
)
_DOUBLE_WORD_RE = re.compile(
    rf"(?<![{_AR_LETTER}])[وفبكل]?ضعف(?!\s*(?:الاداء|المبيعات|الايراد|الايرادات|الطلب|النمو|التحصيل|الربحيه|السيوله|الهامش))(?![{_AR_LETTER}])"
)
_AR_NUMBER_WORD_RE = re.compile(
    rf"(?<![{_AR_LETTER}])[وفبكل]?("
    r"مئه|ميه|الف|الاف|مليون|ملايين|مليار|بالمائه|بالمئه|بالميه|في\s+المائه|في\s+المئه|"
    r"نصف|نص|ثلث|اضعاف|"
    r"عشره|عشرين|عشرون|ثلاثين|ثلاثون|تلاتين|اربعين|اربعون|خمسين|خمسون|ستين|ستون|سبعين|سبعون|ثمانين|ثمانون|تسعين|تسعون|"
    r"ثلاثه|اربعه|خمسه|سته|سبعه|ثمانيه|تسعه|ثلاث|اربع|خمس|سبع|ثمان|تسع"
    rf")(?![{_AR_LETTER}])"
)
_EN_NUMBER_WORD_RE = re.compile(
    r"\b(thousand|million|billion|percent|percentage|half|quarter|double|twice|dozen|"
    r"ten|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred)\b",
    re.IGNORECASE,
)


def has_number_word(text: str) -> bool:
    """Detect forbidden Arabic/English number words while allowing calendar/geometry terms (v1.7 W-11)."""
    norm = _AR_TASHKEEL_STRIP_RE.sub("", text or "").translate(_AR_ALEF_NORM).replace("مائه", "مئه")
    return bool(
        _QUARTER_WORD_RE.search(norm)
        or _DOUBLE_WORD_RE.search(norm)
        or _AR_NUMBER_WORD_RE.search(norm)
        or _EN_NUMBER_WORD_RE.search(norm)
    )

_RANKING_WORD_RE = re.compile(
    r"(?<![A-Za-z0-9_\u0600-\u06FF])("
    r"الأكبر|الاكبر|الأعلى|الاعلى|الأول|الاول|الأقل|الاقل|الأكثر|الاكثر|أهم|اهم|"
    r"top|largest|biggest|highest|lowest|first|leading"
    r")(?![A-Za-z0-9_\u0600-\u06FF])",
    re.IGNORECASE,
)

# Arabic diacritics & hamza normalization for banned phrase detection (AI-04)
_AR_TASHKEEL_RE = re.compile(r"[\u064B-\u065F\u0670]")
_AR_NORM_MAP = str.maketrans("أإآىة", "ااايه")

BANNED_PHRASES: tuple[str, ...] = (
    "غير حقيقي",
    "ليست حقيقية",
    "ليست حقيقيه",
    "بيانات وهمية",
    "بيانات افتراضية",
    "افتراضية فقط",
    "لا أستطيع الوصول",
    "ليس لدي وصول",
    "كنموذج لغوي",
    "بصفتي نموذج",
    "كذكاء اصطناعي",
    "as an ai",
    "language model",
    "hypothetical data",
    "not real",
    "fake data",
    "i cannot access",
    "i don't have access",
)


def normalize_for_phrase_check(text: str) -> str:
    cleaned = _AR_TASHKEEL_RE.sub("", text or "")
    cleaned = cleaned.translate(_AR_NORM_MAP)
    return re.sub(r"\s+", " ", cleaned).strip().lower()


_NORMALIZED_BANNED_PHRASES: tuple[str, ...] = tuple(
    normalize_for_phrase_check(p) for p in BANNED_PHRASES
)


def find_banned_phrases(text: str) -> list[str]:
    """Return any matched banned phrases (AI-04 / v1.6) with word boundaries for English phrases."""
    norm = normalize_for_phrase_check(text)
    if not norm:
        return []
    hits: list[str] = []
    for raw, norm_phrase in zip(BANNED_PHRASES, _NORMALIZED_BANNED_PHRASES):
        if norm_phrase.isascii():
            if re.search(rf"\b{re.escape(norm_phrase)}\b", norm):
                hits.append(raw)
        else:
            if norm_phrase in norm:
                hits.append(raw)
    return hits


def _parse_date_opt(val: Any) -> date | None:
    if isinstance(val, date):
        return val
    if isinstance(val, str) and len(val) >= 10:
        try:
            return date.fromisoformat(val[:10])
        except ValueError:
            return None
    return None


def _fmt_decimal_str(val: str) -> str:
    try:
        dec = Decimal(val.replace(",", "").strip())
        return f"{dec:,.2f}"
    except (InvalidOperation, ValueError, AttributeError):
        return val


def format_fact_value(fact: Fact, language: str = "ar") -> str:
    """Format a deterministic Fact value cleanly for inline rendering."""
    raw = fact.value
    if raw is None or raw == "":
        return "N/A"
    if fact.kind == "money":
        num_str = _fmt_decimal_str(raw)
        ccy = (fact.currency or "").upper()
        if language == "ar" and ccy == "EGP":
            return f"{num_str} جنيه"
        return f"{num_str} {ccy}".strip()
    if fact.kind == "pct":
        num_str = _fmt_decimal_str(raw)
        return f"{num_str}%"
    if fact.kind == "ratio":
        try:
            dec = Decimal(raw.replace(",", "").strip())
            return f"{dec:.2f}"
        except (InvalidOperation, ValueError):
            return raw
    if fact.kind == "count":
        return str(raw)
    return str(raw)


def extract_facts_from_tool_call(
    tc: ToolCallRecord,
    *,
    start_index: int = 1,
    currency: str | None = None,
    period_start: date | None = None,
    period_end: date | None = None,
) -> list[Fact]:
    """Extract deterministic Facts (`F1..Fn`) from a successful `ToolCallRecord`."""
    if not tc.ok or not isinstance(tc.output_payload, dict):
        return []

    data = tc.output_payload
    ccy = str(data.get("currency") or currency or tc.input_payload.get("currency") or "EGP").upper()
    p_start = period_start or _parse_date_opt(tc.input_payload.get("start_date") or tc.input_payload.get("period_b_start"))
    p_end = period_end or _parse_date_opt(tc.input_payload.get("end_date") or tc.input_payload.get("period_b_end"))

    facts: list[Fact] = []
    idx = start_index

    def _add(
        label: str,
        value: Any,
        kind: str,
        data_path: str,
        *,
        fact_ccy: str | None = None,
        is_ranking: bool = False,
    ) -> None:
        nonlocal idx
        if value is None or value == "":
            return
        facts.append(
            Fact(
                key=f"F{idx}",
                label=label,
                value=str(value),
                kind=kind,  # type: ignore[arg-type]
                currency=fact_ccy if kind == "money" else None,
                period_start=p_start,
                period_end=p_end,
                evidence_id=tc.evidence_id,
                data_path=data_path,
                is_ranking=is_ranking,
            )
        )
        idx += 1

    name = tc.tool_name
    if name == "get_executive_overview":
        _add("Total Revenue", data.get("total_revenue"), "money", "data.total_revenue", fact_ccy=ccy)
        _add("Total Expenses", data.get("total_expenses"), "money", "data.total_expenses", fact_ccy=ccy)
        _add("Net Profit", data.get("net_profit"), "money", "data.net_profit", fact_ccy=ccy)
        _add("Net Profit Margin", data.get("profit_margin_pct"), "pct", "data.profit_margin_pct")
        _add("Cash Balance", data.get("cash_balance"), "money", "data.cash_balance", fact_ccy=ccy)

    elif name == "compare_periods":
        metric = str(data.get("metric") or tc.input_payload.get("metric") or "metric")
        _add(f"{metric} Period A", data.get("period_a_value"), "money", "data.period_a_value", fact_ccy=ccy)
        _add(f"{metric} Period B", data.get("period_b_value"), "money", "data.period_b_value", fact_ccy=ccy)
        _add(f"{metric} Delta", data.get("delta"), "money", "data.delta", fact_ccy=ccy)
        _add(f"{metric} Delta %", data.get("delta_pct"), "pct", "data.delta_pct")

    elif name == "get_waterfall":
        _add("Waterfall Start Profit", data.get("start_profit"), "money", "data.start_profit", fact_ccy=ccy)
        _add("Waterfall End Profit", data.get("end_profit"), "money", "data.end_profit", fact_ccy=ccy)
        _add("Waterfall Net Change", data.get("net_change"), "money", "data.net_change", fact_ccy=ccy)
        top_neg = data.get("top_negative_contributor")
        if isinstance(top_neg, dict) and top_neg.get("label"):
            _add(
                "Top Negative Profit Contributor",
                top_neg.get("label"),
                "category",
                "data.top_negative_contributor.label",
                is_ranking=True,
            )
            _add(
                f"Top Negative Contributor Impact ({top_neg.get('label')})",
                top_neg.get("value"),
                "money",
                "data.top_negative_contributor.value",
                fact_ccy=ccy,
                is_ranking=True,
            )

    elif name == "get_budget_variance":
        _add("Total Budgeted Expenses", data.get("budgeted_expenses"), "money", "data.budgeted_expenses", fact_ccy=ccy)
        _add("Total Actual Expenses", data.get("actual_expenses"), "money", "data.actual_expenses", fact_ccy=ccy)
        _add("Total Expense Variance", data.get("expense_variance"), "money", "data.expense_variance", fact_ccy=ccy)
        _add("Total Expense Variance %", data.get("expense_variance_pct"), "pct", "data.expense_variance_pct")
        by_cat = data.get("by_category") or []
        if isinstance(by_cat, list) and by_cat:
            top_var = max(
                (r for r in by_cat if isinstance(r, dict) and r.get("variance") is not None),
                key=lambda r: Decimal(str(r.get("variance") or "0")),
                default=None,
            )
            if top_var:
                _add(
                    "Largest Unfavorable Budget Category",
                    top_var.get("name"),
                    "category",
                    "data.by_category[0].name",
                    is_ranking=True,
                )
                _add(
                    f"Budget Variance ({top_var.get('name')})",
                    top_var.get("variance"),
                    "money",
                    "data.by_category[0].variance",
                    fact_ccy=ccy,
                    is_ranking=True,
                )
                _add(
                    f"Budget Variance % ({top_var.get('name')})",
                    top_var.get("variance_pct"),
                    "pct",
                    "data.by_category[0].variance_pct",
                    is_ranking=True,
                )

    elif name == "get_change_drivers":
        cat = str(data.get("category") or data.get("metric") or "expenses")
        _add(f"{cat} Total Delta", data.get("total_delta"), "money", "data.total_delta", fact_ccy=ccy)
        items = data.get("items") or []
        if isinstance(items, list) and items:
            first = items[0]
            if isinstance(first, dict):
                _add(
                    f"Top Change Driver ({cat})",
                    first.get("label"),
                    "category",
                    "data.items[0].label",
                    is_ranking=True,
                )
                _add(
                    f"Top Driver Delta ({first.get('label')})",
                    first.get("delta"),
                    "money",
                    "data.items[0].delta",
                    fact_ccy=ccy,
                    is_ranking=True,
                )
                _add(
                    f"Top Driver Share % ({first.get('label')})",
                    first.get("share_of_change_pct"),
                    "pct",
                    "data.items[0].share_of_change_pct",
                    is_ranking=True,
                )

    elif name == "estimate_marketing_response":
        cat = str(data.get("category") or "Marketing")
        _add(f"{cat} OLS Response Slope (rho_hat)", data.get("rho_hat"), "ratio", "data.rho_hat")
        _add(f"{cat} Naive Last Ratio", data.get("naive_last_ratio"), "ratio", "data.naive_last_ratio")
        _add(f"{cat} Top Point Share", data.get("top_point_share"), "ratio", "data.top_point_share")
        _add(f"{cat} OLS Sample Points", data.get("n_points"), "count", "data.n_points")

    elif name == "simulate_change":
        cat = str(data.get("category") or "Category")
        _add(f"{cat} Baseline Spend", data.get("baseline_category_amount"), "money", "data.baseline_category_amount", fact_ccy=ccy)
        _add(f"{cat} Direct Savings", data.get("direct_savings"), "money", "data.direct_savings", fact_ccy=ccy)
        _add(f"{cat} Revenue Impact", data.get("revenue_impact"), "money", "data.revenue_impact", fact_ccy=ccy)
        _add(f"{cat} Net Profit Impact", data.get("net_profit_impact"), "money", "data.net_profit_impact", fact_ccy=ccy)
        _add(f"{cat} Projected Profit", data.get("projected_profit"), "money", "data.projected_profit", fact_ccy=ccy)
        _add("Revenue Coefficient (rho)", data.get("revenue_coefficient"), "ratio", "data.revenue_coefficient")

    elif name == "monte_carlo":
        _add("Monte Carlo Median Profit", data.get("median"), "money", "data.median", fact_ccy=ccy)
        _add("Monte Carlo P5 Profit", data.get("p5"), "money", "data.p5", fact_ccy=ccy)
        _add("Monte Carlo P95 Profit", data.get("p95"), "money", "data.p95", fact_ccy=ccy)
        _add("Probability Below Target %", data.get("prob_below_target_pct"), "pct", "data.prob_below_target_pct")

    elif name == "sensitivity":
        factors = data.get("factors") or data.get("items") or []
        if isinstance(factors, list) and factors and isinstance(factors[0], dict):
            top_f = factors[0]
            _add(
                "Top Sensitivity Driver",
                top_f.get("factor") or top_f.get("label") or top_f.get("name"),
                "category",
                "data.factors[0].factor",
                is_ranking=True,
            )
            _add(
                "Top Sensitivity Profit Swing",
                top_f.get("profit_delta") or top_f.get("impact") or top_f.get("upside_delta"),
                "money",
                "data.factors[0].profit_delta",
                fact_ccy=ccy,
                is_ranking=True,
            )

    elif name == "get_expense_breakdown":
        _add("Total Expenses", data.get("total_expenses"), "money", "data.total_expenses", fact_ccy=ccy)
        by_cat = data.get("by_category") or []
        if isinstance(by_cat, list) and by_cat and isinstance(by_cat[0], dict):
            _add("Top Expense Category", by_cat[0].get("name"), "category", "data.by_category[0].name", is_ranking=True)
            _add(
                f"{by_cat[0].get('name')} Spend",
                by_cat[0].get("amount"),
                "money",
                "data.by_category[0].amount",
                fact_ccy=ccy,
                is_ranking=True,
            )

    elif name == "get_revenue_breakdown":
        _add("Total Revenue", data.get("total_revenue"), "money", "data.total_revenue", fact_ccy=ccy)

    return facts


def render_fact_template(
    template: str,
    facts: list[Fact] | dict[str, Fact],
    *,
    language: str = "ar",
) -> tuple[RenderedText, list[str]]:
    """
    Replace `{Fn}` placeholders with formatted deterministic Fact values and compute exact
    `TextSpan` character offsets. Returns `(RenderedText, unknown_fact_keys)`.
    """
    fact_map: dict[str, Fact] = (
        facts if isinstance(facts, dict) else {f.key: f for f in facts}
    )
    out_parts: list[str] = []
    spans: list[TextSpan] = []
    unknown: list[str] = []
    cursor = 0
    pos = 0

    for match in _PLACEHOLDER_RE.finditer(template):
        start, end = match.span()
        key = match.group(1)
        prefix = template[cursor:start]
        out_parts.append(prefix)
        pos += len(prefix)

        fact = fact_map.get(key)
        if fact is None:
            unknown.append(key)
            raw_token = match.group(0)
            out_parts.append(raw_token)
            pos += len(raw_token)
        else:
            formatted = format_fact_value(fact, language=language)
            span_start = pos
            out_parts.append(formatted)
            pos += len(formatted)
            spans.append(
                TextSpan(
                    start=span_start,
                    end=pos,
                    fact_key=fact.key,
                    evidence_id=fact.evidence_id,
                )
            )
        cursor = end

    tail = template[cursor:]
    out_parts.append(tail)

    rendered = RenderedText(
        template=template,
        text="".join(out_parts),
        spans=spans,
    )
    return rendered, unknown


def verify_fact_template(
    template: str,
    facts: list[Fact] | dict[str, Fact],
    *,
    allowed_entities: set[str] | None = None,
    mentioned_entities: list[str] | None = None,
    language: str = "ar",
) -> tuple[bool, list[str], RenderedText | None]:
    """
    Validate an LLM or deterministic template strictly against v1.2 AI-01 & AI-04 rules.
    Returns `(passed, error_codes, rendered_text)`.
    """
    fact_map: dict[str, Fact] = (
        facts if isinstance(facts, dict) else {f.key: f for f in facts}
    )
    errors: list[str] = []

    rendered, unknown_keys = render_fact_template(template, fact_map, language=language)
    if unknown_keys:
        errors.append("unknown_fact")

    stripped = _PLACEHOLDER_RE.sub("", template)

    if _RAW_DIGIT_RE.search(stripped):
        errors.append("raw_number")

    if has_number_word(stripped):
        errors.append("number_word")

    if find_banned_phrases(template) or find_banned_phrases(rendered.text):
        errors.append("banned_phrase")

    # Ranking words must share a sentence with at least one ranking Fact placeholder
    sentences = re.split(r"[.!?\n؟؛]+", template)
    for sent in sentences:
        if not sent.strip():
            continue
        if _RANKING_WORD_RE.search(_PLACEHOLDER_RE.sub("", sent)):
            cited_keys = _PLACEHOLDER_RE.findall(sent)
            has_ranking_fact = any(
                (key in fact_map and fact_map[key].is_ranking) for key in cited_keys
            )
            if not has_ranking_fact:
                if "ranking_without_fact" not in errors:
                    errors.append("ranking_without_fact")

    # Closed-world entity verification when explicit entities are provided
    if allowed_entities is not None:
        allowed_lower = {e.strip().lower() for e in allowed_entities if e and e.strip()}
        if mentioned_entities:
            for ent in mentioned_entities:
                if ent.strip() and ent.strip().lower() not in allowed_lower:
                    if "unknown_entity" not in errors:
                        errors.append("unknown_entity")
                    break
        else:
            # Check backtick/quoted entity mentions in stripped template
            for quoted in re.findall(r"[\"'«]([^\"'»]{2,40})[\"'»]", stripped):
                q_clean = quoted.strip().lower()
                if q_clean and q_clean not in allowed_lower:
                    if "unknown_entity" not in errors:
                        errors.append("unknown_entity")
                    break

    return (len(errors) == 0), errors, (rendered if not errors else None)


def build_rendered_from_plain_text(
    text: str,
    facts: list[Fact],
) -> RenderedText:
    """
    Create a best-effort `RenderedText` with clickable `TextSpan`s for deterministic prose
    that already contains formatted Fact values (preserving backward-compatible prose).
    """
    spans: list[TextSpan] = []
    occupied: list[tuple[int, int]] = []

    for fact in facts:
        if not fact.value:
            continue
        candidates = [
            format_fact_value(fact, language="en"),
            format_fact_value(fact, language="ar"),
            _fmt_decimal_str(fact.value) if fact.kind in ("money", "pct") else fact.value,
            fact.value,
        ]
        for cand in candidates:
            if not cand or len(cand) < 2:
                continue
            start = text.find(cand)
            if start != -1:
                end = start + len(cand)
                if not any(not (end <= s or start >= e) for s, e in occupied):
                    spans.append(
                        TextSpan(
                            start=start,
                            end=end,
                            fact_key=fact.key,
                            evidence_id=fact.evidence_id,
                        )
                    )
                    occupied.append((start, end))
                break

    spans.sort(key=lambda sp: sp.start)
    return RenderedText(template=text, text=text, spans=spans)
