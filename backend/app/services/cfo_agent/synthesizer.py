"""Deterministic evidence-backed findings, recommendations, waterfall, and summary synthesizer."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from app.services.cfo_agent.contracts import (
    DecisionSpec,
    Finding,
    PeriodWindow,
    Recommendation,
    ToolCallRecord,
    WaterfallItem,
)


def _to_dec(val: Any) -> Decimal | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        return Decimal(str(val).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        return None


def _fmt(val: Decimal) -> str:
    return f"{val:,.2f}"


def extract_waterfall_items(tool_calls: list[ToolCallRecord]) -> tuple[list[WaterfallItem], str | None]:
    """Extract WaterfallItem bars from the `get_waterfall` tool result."""
    for tc in reversed(tool_calls):
        if tc.tool_name == "get_waterfall" and tc.ok:
            raw_items = tc.output_payload.get("items") or []
            items: list[WaterfallItem] = []
            for raw in raw_items:
                if not isinstance(raw, dict):
                    continue
                item_type = str(raw.get("type", "delta"))
                if item_type not in ("start", "delta", "end"):
                    item_type = "delta"
                items.append(
                    WaterfallItem(
                        label=str(raw.get("label", "")),
                        type=item_type,  # type: ignore[arg-type]
                        value=str(raw.get("value", "0.00")),
                        evidence_id=tc.evidence_id,
                    )
                )
            return items, tc.evidence_id
    return [], None


def _find_tool(tool_calls: list[ToolCallRecord], name: str) -> ToolCallRecord | None:
    for tc in reversed(tool_calls):
        if tc.tool_name == name and tc.ok:
            return tc
    return None


def synthesize_findings_and_recommendations(
    *,
    currency: str,
    period: PeriodWindow,
    previous_period: PeriodWindow | None,
    tool_calls: list[ToolCallRecord],
    waterfall: list[WaterfallItem],
    decision: DecisionSpec | None = None,
) -> tuple[list[Finding], list[Recommendation], str]:
    """
    Generate strictly evidence-backed Findings, actionable Recommendations (with
    requires_approval=True), and a deterministic executive summary.
    """
    findings: list[Finding] = []
    recommendations: list[Recommendation] = []

    overview_tc = _find_tool(tool_calls, "get_executive_overview")
    waterfall_tc = _find_tool(tool_calls, "get_waterfall")
    variance_tc = _find_tool(tool_calls, "get_budget_variance")
    sim_tc = _find_tool(tool_calls, "simulate_change")
    quality_tc = _find_tool(tool_calls, "inspect_data_quality")

    # 1. Top 3 negative profit contributors from Waterfall (strictly grounded in tool data)
    negative_deltas: list[tuple[WaterfallItem, Decimal]] = []
    for item in waterfall:
        if item.type == "delta" and item.label.lower() != "revenue":
            d_val = _to_dec(item.value)
            if d_val is not None and d_val < Decimal("0"):
                negative_deltas.append((item, d_val))
    negative_deltas.sort(key=lambda pair: pair[1])  # Most negative first

    budget_lines_by_cat: dict[str, dict[str, Any]] = {}
    if variance_tc is not None:
        for line in variance_tc.output_payload.get("lines") or []:
            if isinstance(line, dict) and line.get("category"):
                budget_lines_by_cat[str(line["category"]).lower()] = line

    for rank, (wf_item, delta_val) in enumerate(negative_deltas[:3]):
        ev_ids: list[str] = []
        if waterfall_tc:
            ev_ids.append(waterfall_tc.evidence_id)
        b_line = budget_lines_by_cat.get(wf_item.label.lower())
        extra_budget_note = ""
        if b_line and variance_tc:
            ev_ids.append(variance_tc.evidence_id)
            b_var = _to_dec(b_line.get("variance"))
            b_act = _to_dec(b_line.get("actual"))
            b_bud = _to_dec(b_line.get("budget"))
            if b_var is not None and b_act is not None and b_bud is not None and b_var > 0:
                extra_budget_note = (
                    f" كما تجاوز المصروف الفعلي ({_fmt(b_act)} {currency}) الموازنة ({_fmt(b_bud)} {currency}) "
                    f"بانحراف +{_fmt(b_var)} {currency}."
                )

        severity = "high" if rank == 0 else "medium"
        findings.append(
            Finding(
                severity=severity,  # type: ignore[arg-type]
                category=wf_item.label,
                title=f"مساهم سلبي رئيسي في تراجع الربح: {wf_item.label} ({currency})",
                detail=(
                    f"خلال الفترة {period.start_date} إلى {period.end_date} ({currency})، "
                    f"أثّرت فئة {wf_item.label} سلبيًا على صافي الربح بمقدار {_fmt(delta_val)} {currency}."
                    f"{extra_budget_note}"
                ),
                currency=currency,
                period_start=period.start_date,
                period_end=period.end_date,
                evidence_ids=ev_ids,
            )
        )
        finding_idx = len(findings) - 1

        # Rule-based recommendation generation (requires_approval=True for actionable items)
        if b_line and (_to_dec(b_line.get("variance")) or Decimal("0")) > 0:
            action_type = "create_budget_alert" if rank == 0 else "review_vendor_contract"
            recommendations.append(
                Recommendation(
                    priority="high" if rank == 0 else "medium",
                    action_type=action_type,
                    title=(
                        f"وضع تنبيه سقف موازنة ومراجعة مصروفات {wf_item.label} ({currency})"
                        if action_type == "create_budget_alert"
                        else f"مراجعة عقود وفواتير مورّدي فئة {wf_item.label} ({currency})"
                    ),
                    rationale=(
                        f"فئة {wf_item.label} تجاوزت الموازنة المعتمدة للفترة {period.start_date}..{period.end_date} "
                        f"مع أثر سلبي {_fmt(delta_val)} {currency} على الربح."
                    ),
                    requires_approval=True,
                    proposed_payload={
                        "category": wf_item.label,
                        "currency": currency,
                        "period_start": str(period.start_date),
                        "period_end": str(period.end_date),
                        "budget_cap": b_line.get("budget"),
                        "observed_actual": b_line.get("actual"),
                    },
                    finding_index=finding_idx,
                )
            )

    # 2. Overall budget variance finding if no waterfall findings were produced
    if not findings and variance_tc is not None:
        tot_var = _to_dec(variance_tc.output_payload.get("expense_variance"))
        tot_act = _to_dec(variance_tc.output_payload.get("actual_expenses"))
        tot_bud = _to_dec(variance_tc.output_payload.get("budgeted_expenses"))
        if tot_var is not None and tot_act is not None and tot_bud is not None and tot_var > 0:
            findings.append(
                Finding(
                    severity="high",
                    category="budget_variance",
                    title=f"تجاوز إجمالي المصروفات للموازنة ({currency})",
                    detail=(
                        f"بلغت المصروفات الفعلية {_fmt(tot_act)} {currency} مقابل موازنة {_fmt(tot_bud)} {currency} "
                        f"بانحراف +{_fmt(tot_var)} {currency} خلال {period.start_date}..{period.end_date}."
                    ),
                    currency=currency,
                    period_start=period.start_date,
                    period_end=period.end_date,
                    evidence_ids=[variance_tc.evidence_id],
                )
            )

    # 3. Decision simulation finding & export_audit_pack recommendation
    if decision is not None and sim_tc is not None:
        sav = _to_dec(sim_tc.output_payload.get("direct_savings"))
        proj = _to_dec(sim_tc.output_payload.get("projected_profit"))
        base_spend = _to_dec(sim_tc.output_payload.get("baseline_category_spend"))
        rev_coeff = sim_tc.output_payload.get("revenue_coefficient", "0.00")
        if sav is not None and proj is not None and base_spend is not None:
            findings.append(
                Finding(
                    severity="info",
                    category=decision.category,
                    title=f"محاكاة تعديل {decision.category} بنسبة {decision.change_pct}% ({currency})",
                    detail=(
                        f"عند تعديل إنفاق {decision.category} ({_fmt(base_spend)} {currency}) بنسبة {decision.change_pct}% "
                        f"يكون الأثر المباشر {_fmt(sav)} {currency} ويصل الربح المتوقع إلى {_fmt(proj)} {currency} "
                        f"(افتراض revenue_coefficient = {rev_coeff})."
                    ),
                    currency=currency,
                    period_start=period.start_date,
                    period_end=period.end_date,
                    evidence_ids=[sim_tc.evidence_id],
                )
            )
            recommendations.append(
                Recommendation(
                    priority="medium",
                    action_type="export_audit_pack",
                    title=f"تجهيز حزمة تدقيق PDF قبل اعتماد قرار {decision.category} ({currency})",
                    rationale=(
                        f"توثيق أثر القرار المباشر ({_fmt(sav)} {currency}) والافتراضات (revenue_coefficient={rev_coeff}) "
                        "للمراجعة الإدارية قبل التنفيذ."
                    ),
                    requires_approval=True,
                    proposed_payload={
                        "category": decision.category,
                        "change_pct": str(decision.change_pct),
                        "currency": currency,
                    },
                    finding_index=len(findings) - 1,
                )
            )

    # 4. Data quality warning recommendation (if non-posted transactions exist)
    if quality_tc is not None:
        non_posted = int(quality_tc.output_payload.get("draft_count", 0)) + int(
            quality_tc.output_payload.get("pending_count", 0)
        )
        if non_posted > 0:
            recommendations.append(
                Recommendation(
                    priority="low",
                    action_type="flag_transactions_for_review",
                    title="تمييز المعاملات غير المرحلة للمراجعة المحاسبية",
                    rationale=f"تم رصد {non_posted} معاملة غير مرحلة (draft/pending) قد تؤثر على اكتمال التقرير.",
                    requires_approval=True,
                    proposed_payload={"non_posted_count": non_posted, "currency": currency},
                    finding_index=None,
                )
            )

    # 5. Deterministic Executive Summary (strictly grounded in tool evidence)
    summary_parts: list[str] = []
    if overview_tc is not None:
        rev = _to_dec(overview_tc.output_payload.get("total_revenue"))
        exp = _to_dec(overview_tc.output_payload.get("total_expenses"))
        prof = _to_dec(overview_tc.output_payload.get("net_profit"))
        if rev is not None and exp is not None and prof is not None:
            summary_parts.append(
                f"ملخص الفترة {period.start_date} إلى {period.end_date} ({currency}) [{overview_tc.evidence_id}]: "
                f"الإيرادات {_fmt(rev)}، المصروفات {_fmt(exp)}، صافي الربح {_fmt(prof)} {currency}."
            )
    if negative_deltas and waterfall_tc is not None:
        top_item, top_val = negative_deltas[0]
        summary_parts.append(
            f"السبب الجذري الأول لتراجع الربح هو {top_item.label} بأثر {_fmt(top_val)} {currency} [{waterfall_tc.evidence_id}]."
        )
    if variance_tc is not None:
        tot_var = _to_dec(variance_tc.output_payload.get("expense_variance"))
        if tot_var is not None and tot_var > 0:
            summary_parts.append(
                f"إجمالي انحراف المصروفات عن الموازنة +{_fmt(tot_var)} {currency} [{variance_tc.evidence_id}]."
            )
    if not summary_parts:
        summary_parts.append(
            f"تم تنفيذ التحقيق المالي الحتمي للفترة {period.start_date} إلى {period.end_date} ({currency})."
        )

    return findings, recommendations, " ".join(summary_parts)
