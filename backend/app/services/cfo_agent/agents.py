"""Boardroom agent role definitions (CFO, Growth, Risk, Operations, Moderator) and verified templates."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from app.services.cfo_agent.contracts import (
    BOARDROOM_ROLE_TOOLS,
    AgentClaim,
    DecisionSpec,
    PeriodWindow,
    ToolCallRecord,
)
from app.services.cfo_agent.language import LanguageCode

BoardroomRoleName = Literal["cfo", "growth", "risk", "operations"]
BOARDROOM_EXECUTION_ORDER: tuple[BoardroomRoleName, ...] = ("cfo", "growth", "risk", "operations")


@dataclass(frozen=True)
class BoardroomAgentSpec:
    role: BoardroomRoleName
    display_name: str
    allowed_tools: tuple[str, ...]
    mandate: str


AGENT_SPECS: dict[BoardroomRoleName, BoardroomAgentSpec] = {
    "cfo": BoardroomAgentSpec(
        role="cfo",
        display_name="CFO",
        allowed_tools=BOARDROOM_ROLE_TOOLS["cfo"],
        mandate="Protect operating margin, enforce budget caps, and preserve liquidity.",
    ),
    "growth": BoardroomAgentSpec(
        role="growth",
        display_name="Growth Director",
        allowed_tools=BOARDROOM_ROLE_TOOLS["growth"],
        mandate="Evaluate revenue momentum and challenge blunt cuts that could harm demand.",
    ),
    "risk": BoardroomAgentSpec(
        role="risk",
        display_name="Risk Officer",
        allowed_tools=BOARDROOM_ROLE_TOOLS["risk"],
        mandate="Serve as devil's advocate against consensus and highlight variance/assumption risks.",
    ),
    "operations": BoardroomAgentSpec(
        role="operations",
        display_name="Operations Director",
        allowed_tools=BOARDROOM_ROLE_TOOLS["operations"],
        mandate="Propose targeted waste-reduction and reallocation alternatives with lower revenue impact.",
    ),
}


def _dec(val: Any) -> Decimal | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        return Decimal(str(val).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        return None


def _fmt(val: Decimal) -> str:
    return f"{val:,.2f}"


def _find_tool(tool_calls: list[ToolCallRecord], name: str) -> ToolCallRecord | None:
    for tc in reversed(tool_calls):
        if tc.tool_name == name and tc.ok:
            return tc
    return None


def _find_compare(tool_calls: list[ToolCallRecord], scope: str) -> ToolCallRecord | None:
    for tc in reversed(tool_calls):
        if tc.tool_name == "compare_periods" and tc.ok:
            if str(tc.output_payload.get("metric_scope", "")).lower() == scope.lower():
                return tc
    return None


def _resolve_target_category(
    tool_calls: list[ToolCallRecord],
    decision: DecisionSpec | None,
) -> str | None:
    """
    Resolve the Boardroom target category strictly from an explicit decision or
    actual financial evidence. Never assumes 'Marketing' by default.
    """
    if decision is not None and decision.category.strip():
        return decision.category.strip()

    sim_tc = _find_tool(tool_calls, "simulate_change")
    if sim_tc is not None and sim_tc.output_payload.get("category"):
        return str(sim_tc.output_payload["category"]).strip()

    waterfall_tc = _find_tool(tool_calls, "get_waterfall")
    if waterfall_tc is not None:
        negatives: list[tuple[str, Decimal]] = []
        for item in waterfall_tc.output_payload.get("items") or []:
            if (
                isinstance(item, dict)
                and item.get("type") == "delta"
                and str(item.get("label", "")).lower() != "revenue"
            ):
                d_val = _dec(item.get("value"))
                if d_val is not None and d_val < Decimal("0"):
                    negatives.append((str(item["label"]), d_val))
        if negatives:
            negatives.sort(key=lambda pair: (pair[1], pair[0]))
            return negatives[0][0]

    variance_tc = _find_tool(tool_calls, "get_budget_variance")
    if variance_tc is not None:
        overruns: list[tuple[str, Decimal]] = []
        for line in variance_tc.output_payload.get("lines") or []:
            if isinstance(line, dict) and line.get("category"):
                v_val = _dec(line.get("variance"))
                if v_val is not None and v_val > Decimal("0"):
                    overruns.append((str(line["category"]), v_val))
        if overruns:
            overruns.sort(key=lambda pair: (-pair[1], pair[0]))
            return overruns[0][0]

    exp_tc = _find_tool(tool_calls, "get_expense_breakdown")
    if exp_tc is not None:
        by_cat = exp_tc.output_payload.get("by_category") or []
        if isinstance(by_cat, list) and by_cat and isinstance(by_cat[0], dict) and by_cat[0].get("name"):
            return str(by_cat[0]["name"]).strip()

    return None


def build_deterministic_agent_claim(
    *,
    role: BoardroomRoleName,
    decision_label: str,
    round_no: int,
    currency: str,
    period: PeriodWindow,
    tool_calls: list[ToolCallRecord],
    decision: DecisionSpec | None = None,
    language: LanguageCode = "en",
) -> AgentClaim:
    """
    Build a 100% evidence-backed deterministic Boardroom claim for `role`.
    Used directly in `deterministic_fallback` mode and as the verified replacement
    template whenever `verifier.py` rejects an unverified LLM claim.
    """
    target_cat = _resolve_target_category(tool_calls, decision)
    variance_tc = _find_tool(tool_calls, "get_budget_variance")
    waterfall_tc = _find_tool(tool_calls, "get_waterfall")
    sim_tc = _find_tool(tool_calls, "simulate_change")
    cash_tc = _find_tool(tool_calls, "get_cash_flow_analysis")
    forecast_tc = _find_tool(tool_calls, "forecast")
    mc_tc = _find_tool(tool_calls, "monte_carlo")
    rev_cmp_tc = _find_compare(tool_calls, "revenue")
    overview_tc = _find_tool(tool_calls, "get_executive_overview")

    # Extract verified category budget stats ONLY when target_cat was derived from data or decision
    cat_actual: Decimal | None = None
    cat_budget: Decimal | None = None
    cat_variance: Decimal | None = None
    if target_cat is not None and variance_tc is not None:
        for line in variance_tc.output_payload.get("lines") or []:
            if isinstance(line, dict) and str(line.get("category", "")).lower() == target_cat.lower():
                cat_actual = _dec(line.get("actual"))
                cat_budget = _dec(line.get("budget"))
                cat_variance = _dec(line.get("variance"))
                break
    if cat_actual is None and sim_tc is not None and target_cat is not None:
        if str(sim_tc.output_payload.get("category", "")).lower() == target_cat.lower():
            cat_actual = _dec(sim_tc.output_payload.get("baseline_category_spend"))

    rev_delta = _dec(rev_cmp_tc.output_payload.get("delta")) if rev_cmp_tc else None
    sim_savings = _dec(sim_tc.output_payload.get("direct_savings")) if sim_tc else None
    sim_proj = _dec(sim_tc.output_payload.get("projected_profit")) if sim_tc else None
    net_cf = _dec(cash_tc.output_payload.get("net_cash_flow")) if cash_tc else None
    closing_cb = _dec(cash_tc.output_payload.get("closing_balance")) if cash_tc else None

    if role == "cfo":
        ev_ids = [tc.evidence_id for tc in (variance_tc, waterfall_tc, sim_tc, cash_tc) if tc is not None]
        if not ev_ids and overview_tc:
            ev_ids = [overview_tc.evidence_id]
        over_budget = cat_variance is not None and cat_variance > Decimal("0")
        stance: Literal["support", "oppose", "caution", "alternative"] = "support" if over_budget else "caution"
        if language == "ar":
            if target_cat and cat_actual is not None and cat_budget is not None and cat_variance is not None:
                claim = (
                    f"أؤيد ضبط إنفاق {target_cat} للفترة {period.start_date}..{period.end_date} ({currency}): "
                    f"الإنفاق الفعلي {_fmt(cat_actual)} مقابل الموازنة {_fmt(cat_budget)} (انحراف +{_fmt(cat_variance)} {currency})."
                )
                if sim_savings is not None and sim_proj is not None:
                    claim += f" الأثر المباشر المتوقع {_fmt(sim_savings)} {currency} ليرتفع الربح إلى {_fmt(sim_proj)} {currency}."
            elif net_cf is not None and closing_cb is not None:
                stance = "caution" if net_cf < Decimal("0") else "support"
                claim = (
                    f"أوصي بحماية السيولة للفترة {period.start_date}..{period.end_date} ({currency}): "
                    f"صافي التدفق النقدي {_fmt(net_cf)} والرصيد النقدي الختامي {_fmt(closing_cb)} {currency}."
                )
            else:
                claim = f"أوصي بضبط انحرافات المصروفات والالتزام بالموازنة خلال {period.start_date}..{period.end_date} ({currency})."
            objection = "قد يؤدي الخفض الفوري دون فصل القنوات عالية العائد إلى تباطؤ الإيرادات إذا كان معامل الحساسية غير صفري."
        else:
            if target_cat and cat_actual is not None and cat_budget is not None and cat_variance is not None:
                claim = (
                    f"I support tightening {target_cat} spend for {period.start_date}..{period.end_date} ({currency}): "
                    f"actual spend is {_fmt(cat_actual)} vs budget {_fmt(cat_budget)} (variance +{_fmt(cat_variance)} {currency})."
                )
                if sim_savings is not None and sim_proj is not None:
                    claim += f" Expected direct impact is {_fmt(sim_savings)} {currency}, lifting projected profit to {_fmt(sim_proj)} {currency}."
            elif net_cf is not None and closing_cb is not None:
                stance = "caution" if net_cf < Decimal("0") else "support"
                claim = (
                    f"I recommend protecting liquidity for {period.start_date}..{period.end_date} ({currency}): "
                    f"net cash flow is {_fmt(net_cf)} and closing cash balance is {_fmt(closing_cb)} {currency}."
                )
            else:
                claim = f"I recommend controlling expense variances and maintaining budget discipline for {period.start_date}..{period.end_date} ({currency})."
            objection = "An immediate across-the-board cut without separating high-ROI channels could slow revenue if revenue sensitivity is non-zero."
        return AgentClaim(
            role="cfo",
            decision=decision_label,
            round=round_no,
            stance=stance,
            claim=claim,
            confidence=0.84,
            objection_to_me=objection,
            evidence_ids=ev_ids,
            accepted=True,
        )

    if role == "growth":
        ev_ids = [tc.evidence_id for tc in (rev_cmp_tc, variance_tc, sim_tc, forecast_tc) if tc is not None]
        if not ev_ids and overview_tc:
            ev_ids = [overview_tc.evidence_id]
        rev_grew = rev_delta is not None and rev_delta > Decimal("0")
        stance = "oppose" if rev_grew else "caution"
        if language == "ar":
            if target_cat and rev_delta is not None and cat_actual is not None:
                claim = (
                    f"أتحفظ على الخفض الشامل في {target_cat} ({_fmt(cat_actual)} {currency}) خلال {period.start_date}..{period.end_date}، "
                    f"لأن الإيرادات نمت بمقدار +{_fmt(rev_delta)} {currency} ولم يُقَس معامل مرونة الإيراد تجريبيًا."
                )
            elif rev_delta is not None:
                claim = f"أتحفظ على خفض الإنفاق التجاري لأن الإيرادات ارتفعت بمقدار +{_fmt(rev_delta)} {currency}."
            else:
                claim = f"أوصي بمراجعة أثر أي تعديل مالي على نمو الإيرادات خلال {period.start_date}..{period.end_date} ({currency})."
            objection = "استمرار تجاوز الموازنة يضغط على صافي الربح حتى مع نمو الإيرادات."
        else:
            if target_cat and rev_delta is not None and cat_actual is not None:
                claim = (
                    f"I caution against a blunt cut to {target_cat} ({_fmt(cat_actual)} {currency}) during {period.start_date}..{period.end_date}, "
                    f"as revenue grew by +{_fmt(rev_delta)} {currency} and revenue elasticity has not been empirically measured."
                )
            elif rev_delta is not None:
                claim = f"I caution against cutting commercial spend because revenue grew by +{_fmt(rev_delta)} {currency}."
            else:
                claim = f"I recommend evaluating the revenue-growth impact of any financial adjustment during {period.start_date}..{period.end_date} ({currency})."
            objection = "Continued budget overruns compress net profit even while top-line revenue is growing."
        return AgentClaim(
            role="growth",
            decision=decision_label,
            round=round_no,
            stance=stance,
            claim=claim,
            confidence=0.76,
            objection_to_me=objection,
            evidence_ids=ev_ids,
            accepted=True,
        )

    if role == "risk":
        ev_ids = [tc.evidence_id for tc in (sim_tc, mc_tc, cash_tc, variance_tc, overview_tc) if tc is not None]
        rev_coeff = sim_tc.output_payload.get("revenue_coefficient", "0.00") if sim_tc else "0.00"
        if language == "ar":
            if sim_savings is not None:
                claim = (
                    f"تنبيه مخاطر ({currency}): محاكاة الأثر المباشر {_fmt(sim_savings)} {currency} تفترض revenue_coefficient = {rev_coeff}؛ "
                    "أي حساسية سلبية للإيراد ستقلّص صافي الفائدة ويجب اختبار سيناريو متشائم قبل الاعتماد."
                )
            elif net_cf is not None and net_cf < Decimal("0"):
                claim = (
                    f"تنبيه مخاطر سيولة ({currency}): صافي التدفق النقدي سلبي ({_fmt(net_cf)} {currency})، "
                    "ما يرفع مخاطر العجز النقدي قصير الأجل ما لم تُسرّع التحصيلات."
                )
            else:
                claim = (
                    f"تنبيه مخاطر للفترة {period.start_date}..{period.end_date} ({currency}): "
                    "يجب اختبار حساسية الإيرادات والسيولة قبل تنفيذ أي خفض دائم."
                )
            objection = "التأخر المفرط في معالجة الانحراف قد يكرر نفس التجاوز في الشهر القادم."
        else:
            if sim_savings is not None:
                claim = (
                    f"Risk alert ({currency}): simulated direct impact of {_fmt(sim_savings)} {currency} assumes revenue_coefficient = {rev_coeff}; "
                    "any negative revenue sensitivity would reduce net benefit, so a downside scenario should be stress-tested before approval."
                )
            elif net_cf is not None and net_cf < Decimal("0"):
                claim = (
                    f"Liquidity risk alert ({currency}): net cash flow is negative ({_fmt(net_cf)} {currency}), "
                    "elevating short-term cash shortfall risk unless collections accelerate."
                )
            else:
                claim = (
                    f"Risk alert for {period.start_date}..{period.end_date} ({currency}): "
                    "revenue and liquidity sensitivity should be tested before executing permanent cost reductions."
                )
            objection = "Delaying corrective action too long risks repeating the same budget overrun next period."
        return AgentClaim(
            role="risk",
            decision=decision_label,
            round=round_no,
            stance="caution",
            claim=claim,
            confidence=0.80,
            objection_to_me=objection,
            evidence_ids=ev_ids,
            accepted=True,
        )

    # operations
    ev_ids = [tc.evidence_id for tc in (variance_tc, waterfall_tc, cash_tc) if tc is not None]
    if not ev_ids and overview_tc:
        ev_ids = [overview_tc.evidence_id]
    tot_var = _dec(variance_tc.output_payload.get("expense_variance")) if variance_tc else None
    if language == "ar":
        if target_cat and tot_var is not None and cat_variance is not None:
            claim = (
                f"أقترح بديلاً تشغيليًا أكثر دقة ({currency}): إعادة توزيع الميزانية وتقليص الهدر في {target_cat} "
                f"(انحراف +{_fmt(cat_variance)} ضمن إجمالي انحراف +{_fmt(tot_var)} {currency}) بدلاً من خفض موحّد."
            )
        elif target_cat:
            claim = (
                f"أقترح بديلاً تشغيليًا يستهدف البنود الأقل كفاءة في {target_cat} وإعادة التوزيع بدلاً من خفض أفقي "
                f"للفترة {period.start_date}..{period.end_date} ({currency})."
            )
        else:
            claim = (
                f"أقترح بديلاً تشغيليًا يستهدف البنود الأقل كفاءة وإعادة التوزيع بدلاً من خفض أفقي "
                f"للفترة {period.start_date}..{period.end_date} ({currency})."
            )
        objection = "إعادة التوزيع التشغيلي تستغرق وقتًا أطول للتنفيذ مقارنة بقرار خفض فوري."
    else:
        if target_cat and tot_var is not None and cat_variance is not None:
            claim = (
                f"I propose a targeted operational alternative ({currency}): reallocate budget and eliminate waste in {target_cat} "
                f"(variance +{_fmt(cat_variance)} within total variance +{_fmt(tot_var)} {currency}) rather than an across-the-board cut."
            )
        elif target_cat:
            claim = (
                f"I propose an operational alternative targeting lower-efficiency spend in {target_cat} with budget reallocation instead of a flat cut "
                f"for {period.start_date}..{period.end_date} ({currency})."
            )
        else:
            claim = (
                f"I propose an operational alternative targeting lower-efficiency spend and budget reallocation instead of a flat cut "
                f"for {period.start_date}..{period.end_date} ({currency})."
            )
        objection = "Operational reallocation takes longer to execute than an immediate flat budget reduction."
    return AgentClaim(
        role="operations",
        decision=decision_label,
        round=round_no,
        stance="alternative",
        claim=claim,
        confidence=0.81,
        objection_to_me=objection,
        evidence_ids=ev_ids,
        accepted=True,
    )
