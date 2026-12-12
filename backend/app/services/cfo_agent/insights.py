"""Proactive top-3 verified financial insights builder (`build_insights`)."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.services.cfo_agent.contracts import (
    Finding,
    PeriodWindow,
    ToolCallRecord,
    ToolRegistryProtocol,
)
from app.services.cfo_agent.facts import build_rendered_from_plain_text, extract_facts_from_tool_call
from app.services.cfo_agent.language import LanguageCode, normalize_language, resolve_default_language
from app.services.cfo_agent.planner import compute_previous_period
from app.services.cfo_agent.runtime import resolve_tool_registry
from app.services.cfo_agent.verifier import verify_text_against_evidence


def _dec(val: Any) -> Decimal | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        return Decimal(str(val).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        return None


def _fmt(val: Decimal) -> str:
    return f"{val:,.2f}"


def build_insights(
    db: Session | None,
    ctx: TenantContext,
    period: PeriodWindow,
    currency: str = "EGP",
    *,
    language: LanguageCode | None = None,
    tool_registry: ToolRegistryProtocol | None = None,
) -> list[Finding]:
    """
    Build up to 3 proactive, deterministic, verifier-checked insights:
    1. Top negative profit contributor (from `get_waterfall`).
    2. Largest unfavorable budget variance (from `get_budget_variance`).
    3. Revenue vs expense trajectory relationship (from `compare_periods` + `get_executive_overview`).
    """
    ccy = (currency or getattr(ctx.company, "base_currency", "EGP")).upper()
    lang: LanguageCode = (
        normalize_language(language, fallback=resolve_default_language())
        if language is not None
        else resolve_default_language()
    )
    registry = resolve_tool_registry(tool_registry)
    prev = compute_previous_period(period)

    evidence_map: dict[str, ToolCallRecord] = {}
    counter = 0

    def _call(name: str, args: dict[str, Any]) -> ToolCallRecord:
        nonlocal counter
        counter += 1
        eid = f"E{counter}"
        res = registry.execute_tool(db, ctx, name, args)
        rec = ToolCallRecord(
            evidence_id=eid,
            step_index=1,
            tool_name=name,
            input_payload=args,
            output_summary=res.summary,
            output_payload=res.data,
            ok=res.ok,
            error_code=res.error_code,
            error_message=res.error_message,
            evidence=res.evidence,
            warnings=res.warnings,
        )
        evidence_map[eid] = rec
        return rec

    ov = _call(
        "get_executive_overview",
        {"start_date": str(period.start_date), "end_date": str(period.end_date), "currency": ccy},
    )
    if not ov.ok or ov.output_payload.get("has_data") is False:
        return []

    period_args = {
        "period_a_start": str(prev.start_date),
        "period_a_end": str(prev.end_date),
        "period_b_start": str(period.start_date),
        "period_b_end": str(period.end_date),
        "currency": ccy,
    }
    wf = _call("get_waterfall", period_args)
    var = _call(
        "get_budget_variance",
        {"start_date": str(period.start_date), "end_date": str(period.end_date), "currency": ccy},
    )
    rev_cmp = _call("compare_periods", {**period_args, "metric_scope": "revenue"})
    exp_cmp = _call("compare_periods", {**period_args, "metric_scope": "expenses"})

    insights: list[Finding] = []

    # Insight 1: Top negative profit contributor
    if wf.ok:
        negatives = [
            (str(it.get("label", "")), _dec(it.get("value")))
            for it in (wf.output_payload.get("items") or [])
            if isinstance(it, dict) and it.get("type") == "delta" and str(it.get("label", "")).lower() != "revenue"
        ]
        negatives = [(lbl, val) for lbl, val in negatives if val is not None and val < 0]
        if negatives:
            top_lbl, top_val = min(negatives, key=lambda pair: pair[1])
            if lang == "ar":
                title = f"أكبر مساهم سلبي: {top_lbl} ({ccy})"
                detail = (
                    f"أكبر مساهم سلبي في تراجع الربح خلال {period.start_date}..{period.end_date} ({ccy}) "
                    f"هو {top_lbl} بأثر {_fmt(top_val)} {ccy}."
                )
            else:
                title = f"Top Negative Profit Driver: {top_lbl} ({ccy})"
                detail = (
                    f"Largest negative profit contributor during {period.start_date}..{period.end_date} ({ccy}) "
                    f"is {top_lbl} with an impact of {_fmt(top_val)} {ccy}."
                )
            ok, _errs = verify_text_against_evidence(text=detail, evidence_ids=[wf.evidence_id], evidence_map=evidence_map)
            if ok:
                insights.append(
                    Finding(
                        severity="high",
                        category=top_lbl,
                        title=title,
                        detail=detail,
                        currency=ccy,
                        period_start=period.start_date,
                        period_end=period.end_date,
                        evidence_ids=[wf.evidence_id],
                    )
                )

    # Insight 2: Largest budget overrun
    if var.ok and var.output_payload.get("has_budget"):
        overruns = [
            (str(line.get("category", "")), _dec(line.get("variance")), _dec(line.get("actual")), _dec(line.get("budget")))
            for line in (var.output_payload.get("lines") or [])
            if isinstance(line, dict)
        ]
        overruns = [o for o in overruns if o[1] is not None and o[1] > 0 and o[2] is not None and o[3] is not None]
        if overruns:
            cat, v_amt, act, bud = max(overruns, key=lambda o: o[1])
            if lang == "ar":
                title = f"أكبر انحراف عن الموازنة: {cat} ({ccy})"
                detail = (
                    f"أكبر انحراف عن الموازنة خلال {period.start_date}..{period.end_date} ({ccy}) "
                    f"في فئة {cat}: الفعلي {_fmt(act)} مقابل الموازنة {_fmt(bud)} (انحراف +{_fmt(v_amt)} {ccy})."
                )
            else:
                title = f"Largest Budget Overrun: {cat} ({ccy})"
                detail = (
                    f"Largest budget variance during {period.start_date}..{period.end_date} ({ccy}) "
                    f"in {cat}: actual {_fmt(act)} vs budget {_fmt(bud)} (variance +{_fmt(v_amt)} {ccy})."
                )
            ok, _errs = verify_text_against_evidence(text=detail, evidence_ids=[var.evidence_id], evidence_map=evidence_map)
            if ok:
                insights.append(
                    Finding(
                        severity="high",
                        category=cat,
                        title=title,
                        detail=detail,
                        currency=ccy,
                        period_start=period.start_date,
                        period_end=period.end_date,
                        evidence_ids=[var.evidence_id],
                    )
                )

    # Insight 3: Revenue vs Expense growth divergence
    if rev_cmp.ok and exp_cmp.ok:
        r_delta = _dec(rev_cmp.output_payload.get("delta"))
        e_delta = _dec(exp_cmp.output_payload.get("delta"))
        if r_delta is not None and e_delta is not None:
            if lang == "ar":
                title = f"مقارنة نمو الإيرادات بنمو المصروفات ({ccy})"
                detail = (
                    f"مقارنة {period.start_date}..{period.end_date} بالفترة السابقة ({ccy}): "
                    f"تغير الإيرادات {_fmt(r_delta)} مقابل تغير المصروفات {_fmt(e_delta)} {ccy}."
                )
            else:
                title = f"Revenue vs Expenses Growth Comparison ({ccy})"
                detail = (
                    f"Comparing {period.start_date}..{period.end_date} to the prior period ({ccy}): "
                    f"revenue changed by {_fmt(r_delta)} vs expenses by {_fmt(e_delta)} {ccy}."
                )
            eids = [rev_cmp.evidence_id, exp_cmp.evidence_id]
            ok, _errs = verify_text_against_evidence(text=detail, evidence_ids=eids, evidence_map=evidence_map)
            if ok:
                insights.append(
                    Finding(
                        severity="medium" if e_delta > r_delta else "info",
                        category="revenue_vs_expenses",
                        title=title,
                        detail=detail,
                        currency=ccy,
                        period_start=period.start_date,
                        period_end=period.end_date,
                        evidence_ids=eids,
                    )
                )

    all_facts = []
    for rec in evidence_map.values():
        if rec.ok:
            all_facts.extend(
                extract_facts_from_tool_call(
                    rec,
                    start_index=len(all_facts) + 1,
                    currency=ccy,
                    period_start=period.start_date,
                    period_end=period.end_date,
                )
            )
    enriched = [
        item.model_copy(
            update={
                "detail_rendered": build_rendered_from_plain_text(item.detail, all_facts),
                "fact_keys": list(
                    dict.fromkeys(
                        sp.fact_key for sp in build_rendered_from_plain_text(item.detail, all_facts).spans
                    )
                ),
            }
        )
        for item in insights[:3]
    ]
    return enriched
