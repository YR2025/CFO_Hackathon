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


def build_deterministic_agent_claim(
    *,
    role: BoardroomRoleName,
    decision_label: str,
    round_no: int,
    currency: str,
    period: PeriodWindow,
    tool_calls: list[ToolCallRecord],
    decision: DecisionSpec | None = None,
) -> AgentClaim:
    """
    Build a 100% evidence-backed deterministic Boardroom claim for `role`.
    Used directly in `deterministic_fallback` mode and as the verified replacement
    template whenever `verifier.py` rejects an unverified LLM claim.
    """
    target_cat = decision.category if decision else "Marketing"
    variance_tc = _find_tool(tool_calls, "get_budget_variance")
    waterfall_tc = _find_tool(tool_calls, "get_waterfall")
    sim_tc = _find_tool(tool_calls, "simulate_change")
    rev_cmp_tc = _find_compare(tool_calls, "revenue")
    overview_tc = _find_tool(tool_calls, "get_executive_overview")

    # Extract verified category budget stats
    cat_actual: Decimal | None = None
    cat_budget: Decimal | None = None
    cat_variance: Decimal | None = None
    if variance_tc is not None:
        for line in variance_tc.output_payload.get("lines") or []:
            if isinstance(line, dict) and str(line.get("category", "")).lower() == target_cat.lower():
                cat_actual = _dec(line.get("actual"))
                cat_budget = _dec(line.get("budget"))
                cat_variance = _dec(line.get("variance"))
                break

    rev_delta = _dec(rev_cmp_tc.output_payload.get("delta")) if rev_cmp_tc else None
    sim_savings = _dec(sim_tc.output_payload.get("direct_savings")) if sim_tc else None
    sim_proj = _dec(sim_tc.output_payload.get("projected_profit")) if sim_tc else None

    if role == "cfo":
        ev_ids = [tc.evidence_id for tc in (variance_tc, waterfall_tc, sim_tc) if tc is not None]
        if not ev_ids and overview_tc:
            ev_ids = [overview_tc.evidence_id]
        over_budget = cat_variance is not None and cat_variance > Decimal("0")
        stance: Literal["support", "oppose", "caution", "alternative"] = "support" if over_budget else "caution"
        if cat_actual is not None and cat_budget is not None and cat_variance is not None:
            claim = (
                f"أؤيد ضبط إنفاق {target_cat} للفترة {period.start_date}..{period.end_date} ({currency}): "
                f"الإنفاق الفعلي {_fmt(cat_actual)} مقابل الموازنة {_fmt(cat_budget)} (انحراف +{_fmt(cat_variance)} {currency})."
            )
            if sim_savings is not None and sim_proj is not None:
                claim += f" الأثر المباشر المتوقع {_fmt(sim_savings)} {currency} ليرتفع الربح إلى {_fmt(sim_proj)} {currency}."
        else:
            claim = f"أوصي بضبط انحرافات المصروفات والالتزام بالموازنة خلال {period.start_date}..{period.end_date} ({currency})."
        return AgentClaim(
            role="cfo",
            decision=decision_label,
            round=round_no,
            stance=stance,
            claim=claim,
            confidence=0.84,
            objection_to_me="قد يؤدي الخفض الفوري دون فصل القنوات عالية العائد إلى تباطؤ الإيرادات إذا كان معامل الحساسية غير صفري.",
            evidence_ids=ev_ids,
            accepted=True,
        )

    if role == "growth":
        ev_ids = [tc.evidence_id for tc in (rev_cmp_tc, variance_tc, sim_tc) if tc is not None]
        if not ev_ids and overview_tc:
            ev_ids = [overview_tc.evidence_id]
        rev_grew = rev_delta is not None and rev_delta > Decimal("0")
        stance = "oppose" if rev_grew else "caution"
        if rev_delta is not None and cat_actual is not None:
            claim = (
                f"أتحفظ على الخفض الشامل في {target_cat} ({_fmt(cat_actual)} {currency}) خلال {period.start_date}..{period.end_date}، "
                f"لأن الإيرادات نمت بمقدار +{_fmt(rev_delta)} {currency} ولم يُقَس معامل مرونة الإيراد تجريبيًا."
            )
        elif rev_delta is not None:
            claim = f"أتحفظ على خفض الإنفاق التجاري لأن الإيرادات ارتفعت بمقدار +{_fmt(rev_delta)} {currency}."
        else:
            claim = f"أوصي بمراجعة أثر أي خفض على نمو الإيرادات خلال {period.start_date}..{period.end_date} ({currency})."
        return AgentClaim(
            role="growth",
            decision=decision_label,
            round=round_no,
            stance=stance,
            claim=claim,
            confidence=0.76,
            objection_to_me="استمرار تجاوز الموازنة يضغط على صافي الربح حتى مع نمو الإيرادات.",
            evidence_ids=ev_ids,
            accepted=True,
        )

    if role == "risk":
        ev_ids = [tc.evidence_id for tc in (sim_tc, variance_tc, overview_tc) if tc is not None]
        rev_coeff = sim_tc.output_payload.get("revenue_coefficient", "0.00") if sim_tc else "0.00"
        if sim_savings is not None:
            claim = (
                f"تنبيه مخاطر ({currency}): محاكاة الوفر المباشر {_fmt(sim_savings)} {currency} تفترض revenue_coefficient = {rev_coeff}؛ "
                "أي حساسية سلبية للإيراد ستقلّص صافي الفائدة ويجب اختبار سيناريو متشائم قبل الاعتماد."
            )
        else:
            claim = (
                f"تنبيه مخاطر للفترة {period.start_date}..{period.end_date} ({currency}): "
                "يجب اختبار حساسية الإيرادات والسيولة قبل تنفيذ أي خفض دائم."
            )
        return AgentClaim(
            role="risk",
            decision=decision_label,
            round=round_no,
            stance="caution",
            claim=claim,
            confidence=0.80,
            objection_to_me="التأخر المفرط في معالجة الانحراف قد يكرر نفس التجاوز في الشهر القادم.",
            evidence_ids=ev_ids,
            accepted=True,
        )

    # operations
    ev_ids = [tc.evidence_id for tc in (variance_tc, waterfall_tc) if tc is not None]
    if not ev_ids and overview_tc:
        ev_ids = [overview_tc.evidence_id]
    tot_var = _dec(variance_tc.output_payload.get("expense_variance")) if variance_tc else None
    if tot_var is not None and cat_variance is not None:
        claim = (
            f"أقترح بديلاً تشغيليًا أكثر دقة ({currency}): إعادة توزيع الميزانية وتقليص الهدر في {target_cat} "
            f"(انحراف +{_fmt(cat_variance)} ضمن إجمالي انحراف +{_fmt(tot_var)} {currency}) بدلاً من خفض موحّد."
        )
    else:
        claim = (
            f"أقترح بديلاً تشغيليًا يستهدف البنود الأقل كفاءة وإعادة التوزيع بدلاً من خفض أفقي "
            f"للفترة {period.start_date}..{period.end_date} ({currency})."
        )
    return AgentClaim(
        role="operations",
        decision=decision_label,
        round=round_no,
        stance="alternative",
        claim=claim,
        confidence=0.81,
        objection_to_me="إعادة التوزيع التشغيلي تستغرق وقتًا أطول للتنفيذ مقارنة بقرار خفض فوري.",
        evidence_ids=ev_ids,
        accepted=True,
    )
