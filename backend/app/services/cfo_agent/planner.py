"""Calendar-aware period alignment, intent classification, and deterministic Phase A planner."""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
import re
from typing import Iterable

from app.services.cfo_agent.contracts import (
    CFOAgentRunCreateRequest,
    PeriodWindow,
    PlanStep,
)

# Bilingual Arabic -> English category aliases validated strictly against actual company dimensions.
ARABIC_CATEGORY_ALIASES: dict[str, tuple[str, ...]] = {
    "marketing": ("التسويق", "تسويق", "الدعاية", "الإعلان", "الاعلان"),
    "operations": ("العمليات", "عمليات", "التشغيل", "تشغيل"),
    "salaries": ("الرواتب", "رواتب", "المرتبات", "مرتبات", "الأجور", "الاجور"),
    "admin": ("الإدارة", "الادارة", "إدارة", "ادارة", "إدارية", "ادارية"),
    "it": ("تقنية المعلومات", "تكنولوجيا المعلومات", "الأنظمة", "الانظمة"),
    "finance": ("المالية", "مالية"),
    "logistics": ("اللوجستيات", "لوجستيات", "الشحن", "شحن"),
    "sales": ("المبيعات", "مبيعات"),
    "hr": ("الموارد البشرية",),
}

_NUMBER_WORDS: dict[str, int] = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "شهر": 1,
    "شهرين": 2,
    "ثلاثة": 3,
    "ثلاث": 3,
    "أربعة": 4,
    "اربعة": 4,
    "خمسة": 5,
    "ستة": 6,
}


@dataclass(frozen=True)
class ObjectiveIntent:
    """Deterministic intent classification derived from user objective + optional structured decision."""

    intents: tuple[str, ...]
    forecast_horizon: int = 3
    forecast_metric: str = "revenue"
    scenario_change_pct: Decimal | None = None
    scenario_direction: int = -1  # -1 = decrease/cut, +1 = increase/grow
    explicit_what_if: bool = False
    wants_risk: bool = False
    wants_pnl: bool = False
    wants_budget: bool = False
    wants_cash_flow: bool = False
    wants_forecast: bool = False
    wants_scenario: bool = False
    wants_transactions: bool = False
    wants_expense_comparison: bool = False
    wants_overview: bool = False
    notes: list[str] = field(default_factory=list)


def _last_day_of_month(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


def compute_previous_period(period: PeriodWindow) -> PeriodWindow:
    """
    Calendar-aware previous period resolution (P1 spec):
    - Full calendar month (e.g., 2026-12-01..2026-12-31) -> full previous month (2026-11-01..2026-11-30).
    - Full calendar quarter (e.g., Q4 2026-10-01..2026-12-31) -> full previous quarter (2026-07-01..2026-09-30).
    - Custom window of N days -> immediately preceding window of exact length N days.
    """
    s, e = period.start_date, period.end_date

    # 1. Full calendar month
    if (
        s.year == e.year
        and s.month == e.month
        and s.day == 1
        and e.day == _last_day_of_month(e.year, e.month)
    ):
        prev_year = s.year if s.month > 1 else s.year - 1
        prev_month = s.month - 1 if s.month > 1 else 12
        return PeriodWindow(
            start_date=date(prev_year, prev_month, 1),
            end_date=date(prev_year, prev_month, _last_day_of_month(prev_year, prev_month)),
        )

    # 2. Full calendar quarter
    quarter_starts = {1: 3, 4: 6, 7: 9, 10: 12}
    if (
        s.year == e.year
        and s.day == 1
        and s.month in quarter_starts
        and e.month == quarter_starts[s.month]
        and e.day == _last_day_of_month(e.year, e.month)
    ):
        if s.month == 1:
            return PeriodWindow(start_date=date(s.year - 1, 10, 1), end_date=date(s.year - 1, 12, 31))
        prev_start_month = s.month - 3
        prev_end_month = s.month - 1
        return PeriodWindow(
            start_date=date(s.year, prev_start_month, 1),
            end_date=date(s.year, prev_end_month, _last_day_of_month(s.year, prev_end_month)),
        )

    # 3. Custom length window
    span_days = (e - s).days + 1
    prev_end = s - timedelta(days=1)
    prev_start = prev_end - timedelta(days=span_days - 1)
    return PeriodWindow(start_date=prev_start, end_date=prev_end)


def resolve_category_from_text(
    text: str,
    available_categories: Iterable[str],
) -> str | None:
    """
    Match an explicitly mentioned category/department in `text` against actual
    company dimensions (case-insensitive + Arabic alias support).
    Never invents or defaults to 'Marketing'.
    """
    raw_text = (text or "").strip()
    if not raw_text:
        return None
    q_lower = raw_text.lower()

    # Deduplicate preserving canonical casing from company dimensions, longest match first
    canonical_by_lower: dict[str, str] = {}
    for cat in available_categories:
        cleaned = str(cat or "").strip()
        if cleaned:
            canonical_by_lower.setdefault(cleaned.lower(), cleaned)

    if not canonical_by_lower:
        return None

    # 1. Exact/word-boundary match on actual company category names (longest first)
    for cat_lower in sorted(canonical_by_lower.keys(), key=len, reverse=True):
        if len(cat_lower) <= 2:
            # Short names like "IT" or "HR" require word boundaries to avoid substring collisions
            if re.search(rf"(?<![a-z0-9_]){re.escape(cat_lower)}(?![a-z0-9_])", q_lower):
                return canonical_by_lower[cat_lower]
        else:
            if re.search(rf"(?<![a-z0-9_]){re.escape(cat_lower)}(?![a-z0-9_])", q_lower):
                return canonical_by_lower[cat_lower]

    # 2. Arabic alias match ONLY when the mapped target actually exists in company dimensions
    for en_key, ar_terms in ARABIC_CATEGORY_ALIASES.items():
        if en_key in canonical_by_lower:
            for ar_term in ar_terms:
                if ar_term in raw_text:
                    return canonical_by_lower[en_key]

    return None


def parse_signed_change_pct(text: str) -> tuple[Decimal | None, int]:
    """
    Extract a percentage and direction (+1 increase, -1 decrease) from natural language.
    Returns `(signed_pct_or_None, direction_sign)`.
    """
    q = (text or "").strip().lower()
    increase_kw = (
        "increase",
        "increases",
        "increased",
        "raise",
        "grow",
        "boost",
        "expand",
        "higher",
        "add",
        "زود",
        "نزود",
        "زيادة",
        "رفع",
        "نرفع",
        "ارتفع",
        "ارتفاع",
    )
    decrease_kw = (
        "decrease",
        "decreases",
        "reduce",
        "reduces",
        "cut",
        "cuts",
        "lower",
        "trim",
        "slash",
        "drop",
        "save",
        "خفض",
        "نخفض",
        "تخفيض",
        "قلل",
        "نقلل",
        "تقليل",
        "خصم",
    )

    direction = -1
    if any(re.search(rf"(?<![a-z]){re.escape(k)}" if k.isascii() else re.escape(k), q) for k in increase_kw):
        direction = 1
    elif any(re.search(rf"(?<![a-z]){re.escape(k)}" if k.isascii() else re.escape(k), q) for k in decrease_kw):
        direction = -1

    m = re.search(r"([+-])?\s*(\d+(?:\.\d+)?)\s*(?:%|٪|percent\b|في المائة|بالمئة|بالمية)", q)
    if not m:
        return None, direction

    explicit_sign = m.group(1)
    try:
        mag = Decimal(m.group(2))
    except InvalidOperation:
        return None, direction

    if explicit_sign == "+":
        signed = mag
        direction = 1
    elif explicit_sign == "-":
        signed = -mag
        direction = -1
    else:
        signed = mag * Decimal(direction)

    # Clamp to valid tool range [-100, 500]
    if signed < Decimal("-100"):
        signed = Decimal("-100")
    elif signed > Decimal("500"):
        signed = Decimal("500")
    return signed, direction


def _parse_forecast_horizon(text: str) -> int:
    q = (text or "").lower()
    m_digit = re.search(r"(?:next|for|over|القادم[ةه]?|المقبل[ةه]?)\s+(\d{1,2})\s*(?:months?|periods?|quarters?|أشهر|شهور|فترات)", q)
    if m_digit:
        return max(1, min(12, int(m_digit.group(1))))
    m_digit2 = re.search(r"(\d{1,2})\s*(?:months?|periods?|أشهر|شهور|فترات)\s*(?:ahead|forward|forecast|القادم[ةه]?|المقبل[ةه]?)", q)
    if m_digit2:
        return max(1, min(12, int(m_digit2.group(1))))
    for word, num in _NUMBER_WORDS.items():
        if re.search(rf"(?:next|for|over)\s+{re.escape(word)}\s+(?:months?|periods?)", q) or (
            not word.isascii() and word in q
        ):
            return max(1, min(12, num))
    return 3


def classify_objective_intents(request: CFOAgentRunCreateRequest) -> ObjectiveIntent:
    """
    Deterministically classify the user's financial objective into targeted investigation
    intents so Phase A selects the exact financial tools needed without running unnecessary tools.
    """
    q = (request.objective or "").strip().lower()

    cash_kw = (
        "cash",
        "liquidity",
        "cash flow",
        "cashflow",
        "inflow",
        "outflow",
        "bank balance",
        "running out of cash",
        "سيولة",
        "السيولة",
        "نقد",
        "النقد",
        "كاش",
        "تدفق نقدي",
        "التدفقات النقدية",
    )
    budget_kw = (
        "budget",
        "exceed",
        "exceeding",
        "overrun",
        "overspend",
        "overspending",
        "variance",
        "plan vs actual",
        "موازنة",
        "الموازنة",
        "تجاوز",
        "انحراف",
    )
    forecast_kw = (
        "forecast",
        "predict",
        "projection",
        "project ",
        "next three",
        "next 3",
        "next six",
        "next 6",
        "next month",
        "next quarter",
        "upcoming",
        "توقع",
        "توقعات",
        "تنبؤ",
        "الأشهر القادمة",
        "الفترات القادمة",
    )
    risk_kw = (
        "risk",
        "risks",
        "monte carlo",
        "uncertainty",
        "downside",
        "probability",
        "volatility",
        "مخاطر",
        "المخاطر",
        "احتمال",
        "تقلب",
    )
    scenario_kw = (
        "what happens if",
        "what if",
        "what-if",
        "simulate",
        "simulation",
        "scenario",
        "should we cut",
        "should we reduce",
        "should we increase",
        "if we cut",
        "if we reduce",
        "if we increase",
        "if we lower",
        "if we raise",
        "لو خفضنا",
        "لو قللنا",
        "لو زودنا",
        "ماذا لو",
        "محاكاة",
        "سيناريو",
    )
    tx_kw = (
        "transaction",
        "transactions",
        "invoice",
        "invoices",
        "unusual",
        "anomaly",
        "anomalies",
        "outlier",
        "spike",
        "entries",
        "معاملات",
        "المعاملات",
        "فواتير",
        "غير عادي",
        "شاذ",
        "طفرة",
    )
    expense_cmp_kw = (
        "which expense",
        "expense category",
        "increased the most",
        "grew the most",
        "growing faster",
        "highest expense",
        "top expense",
        "biggest increase",
        "largest increase",
        "why did profit drop",
        "why are expenses",
        "profit drop",
        "profit declined",
        "أكثر فئة",
        "أعلى مصروف",
        "تراجع الربح",
        "انخفض الربح",
        "لماذا انخفض",
        "ليه الربح",
        "المصروفات زادت",
    )
    pnl_kw = (
        "p&l",
        "pnl",
        "profit and loss",
        "income statement",
        "profit",
        "margin",
        "قائمة الدخل",
        "الأرباح والخسائر",
        "الربح",
    )
    overview_kw = (
        "overview",
        "summary",
        "complete overview",
        "financial performance",
        "how are we doing",
        "how is the company",
        "ملخص",
        "نظرة عامة",
        "الأداء المالي",
    )

    wants_cash_flow = any(k in q for k in cash_kw)
    wants_budget = any(k in q for k in budget_kw)
    wants_forecast = any(k in q for k in forecast_kw)
    wants_risk = any(k in q for k in risk_kw)
    wants_transactions = any(k in q for k in tx_kw)
    wants_expense_comparison = any(k in q for k in expense_cmp_kw)
    wants_overview = any(k in q for k in overview_kw)

    signed_pct, direction = parse_signed_change_pct(request.objective)
    explicit_what_if = ("what if" in q) or ("what-if" in q) or ("what happens if" in q) or ("ماذا لو" in q)
    wants_scenario = (
        request.decision is not None
        or any(k in q for k in scenario_kw)
        or (signed_pct is not None and ("if " in q or "should " in q or "لو " in q))
    )
    wants_pnl = wants_cash_flow and any(k in q for k in pnl_kw)
    if "p&l" in q or "profit and loss" in q or "income statement" in q or "قائمة الدخل" in q:
        wants_pnl = True

    # Forecast metric selection
    forecast_metric = "revenue"
    if any(k in q for k in ("expense", "expenses", "cost", "spend", "مصروف", "مصاريف", "تكاليف")):
        forecast_metric = "expenses"
    elif any(k in q for k in ("profit", "margin", "ربح", "أرباح")):
        forecast_metric = "net_profit"

    horizon = _parse_forecast_horizon(request.objective) if wants_forecast else 3

    intents: list[str] = []
    if wants_cash_flow:
        intents.append("cash_flow")
    if wants_pnl:
        intents.append("pnl")
    if wants_budget:
        intents.append("budget")
    if wants_forecast:
        intents.append("forecast")
    if wants_risk:
        intents.append("risk")
    if wants_scenario:
        intents.append("scenario")
    if wants_transactions:
        intents.append("transactions")
    if wants_expense_comparison:
        intents.append("expense_comparison")
    if wants_overview or not intents:
        intents.append("overview")
        wants_overview = True

    return ObjectiveIntent(
        intents=tuple(intents),
        forecast_horizon=horizon,
        forecast_metric=forecast_metric,
        scenario_change_pct=request.decision.change_pct if request.decision is not None else signed_pct,
        scenario_direction=direction,
        explicit_what_if=explicit_what_if,
        wants_risk=wants_risk,
        wants_pnl=wants_pnl,
        wants_budget=wants_budget,
        wants_cash_flow=wants_cash_flow,
        wants_forecast=wants_forecast,
        wants_scenario=wants_scenario,
        wants_transactions=wants_transactions,
        wants_expense_comparison=wants_expense_comparison,
        wants_overview=wants_overview,
    )


def build_phase_a_plan(
    request: CFOAgentRunCreateRequest,
    previous_period: PeriodWindow,
    intent: ObjectiveIntent | None = None,
) -> list[PlanStep]:
    """Create an intent-aligned, bounded deterministic execution plan for the run."""
    plan_intent = intent or classify_objective_intents(request)

    steps: list[PlanStep] = [
        PlanStep(
            step_index=1,
            title="Executive Overview & Period Baseline",
            rationale=f"Inspect {request.currency} totals for {request.start_date}..{request.end_date}.",
        ),
    ]

    # Step 2 title & rationale reflect actual targeted investigation
    step2_parts: list[str] = []
    if plan_intent.wants_cash_flow:
        step2_parts.append("P&L & Cash Flow Analysis")
    if plan_intent.wants_budget:
        step2_parts.append("Budget Variance")
    if plan_intent.wants_expense_comparison or (
        plan_intent.wants_overview and not any(
            (plan_intent.wants_cash_flow, plan_intent.wants_budget, plan_intent.wants_forecast, plan_intent.wants_transactions, plan_intent.wants_scenario)
        )
    ):
        step2_parts.append("Expense Breakdown, Period Comparison & Profit Bridge")
    if plan_intent.wants_transactions:
        step2_parts.append("Anomaly Detection & Transaction Search")
    if plan_intent.wants_forecast or plan_intent.wants_risk:
        step2_parts.append("Forecast & Risk Modeling")

    if not step2_parts:
        step2_parts.append("Targeted Financial Investigation")

    steps.append(
        PlanStep(
            step_index=2,
            title=" & ".join(step2_parts[:3]),
            rationale=(
                f"Investigate objective intents ({', '.join(plan_intent.intents)}) for "
                f"{request.start_date}..{request.end_date} (baseline {previous_period.start_date}..{previous_period.end_date})."
            ),
        )
    )

    next_idx = 3
    if plan_intent.wants_scenario:
        if request.decision is not None:
            sim_title = f"Simulate Decision ({request.decision.category} {request.decision.change_pct}%)"
        else:
            sim_title = "Scenario & What-If Modeling"
        steps.append(
            PlanStep(
                step_index=next_idx,
                title=sim_title,
                rationale="Compute deterministic scenario impact and record explicit modeling assumptions.",
            )
        )
        next_idx += 1

    steps.append(
        PlanStep(
            step_index=next_idx,
            title="Bounded Autonomous Investigation & Findings Synthesis",
            rationale="Run bounded local-AI tool refinement (or deterministic fallback) and synthesize verified findings.",
        )
    )
    next_idx += 1

    steps.append(
        PlanStep(
            step_index=next_idx,
            title="Sequential Multi-Agent Boardroom & Pure-Code Evidence Verification",
            rationale="Run CFO -> Growth -> Risk -> Operations -> Moderator sequentially and verify every numerical claim.",
        )
    )
    return steps
