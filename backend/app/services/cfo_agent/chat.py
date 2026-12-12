"""
Financial Chat entrypoint (`answer_chat`) with rule classification, 30s tool cache,
explicit abstention for missing departments/data, and pure-code Evidence Verifier.
"""
from __future__ import annotations

from decimal import Decimal
import json
import re
import time
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.core.config import get_settings
from app.services.cfo_agent.contracts import (
    ChatResponse,
    DrillDownItem,
    Fact,
    PeriodWindow,
    Recommendation,
    ToolCallRecord,
    ToolEvidence,
    ToolRegistryProtocol,
    ToolResult,
)
from app.services.cfo_agent.facts import build_rendered_from_plain_text, extract_facts_from_tool_call
from app.services.cfo_agent.language import LanguageCode, detect_language
from app.services.cfo_agent.planner import (
    ARABIC_CATEGORY_ALIASES,
    compute_previous_period,
    parse_signed_change_pct,
    resolve_category_from_text,
)
from app.services.cfo_agent.prompts import build_compact_evidence_digest, build_system_prompt, wrap_untrusted_text
from app.services.cfo_agent.protocol import ProtocolFallbackRequired, invoke_local_llm_structured
from app.services.cfo_agent.runtime import resolve_tool_registry
from app.services.cfo_agent.verifier import extract_numeric_claims, verify_text_against_evidence
from app.services.local_ai.service import LocalAIService, get_local_ai_service

_CACHE_TTL_SECONDS = 30.0
_TOOL_CACHE: dict[str, tuple[float, ToolResult]] = {}


class _LLMChatOutput(BaseModel):
    answer: str = Field(min_length=2, max_length=1000)
    evidence_ids: list[str] = Field(default_factory=list)
    abstain: bool = False
    missing: list[str] = Field(default_factory=list)


def _cached_tool_call(
    registry: ToolRegistryProtocol,
    db: Session | None,
    ctx: TenantContext,
    name: str,
    args: dict[str, Any],
) -> ToolResult:
    cache_key = json.dumps(
        {"company_id": str(ctx.company.id), "tool": name, "args": args},
        sort_keys=True,
        default=str,
    )
    now = time.monotonic()
    cached = _TOOL_CACHE.get(cache_key)
    if cached is not None and (now - cached[0]) <= _CACHE_TTL_SECONDS:
        return cached[1]
    res = registry.execute_tool(db, ctx, name, args)
    if res.ok:
        _TOOL_CACHE[cache_key] = (now, res)
    return res


def _has_keyword_boundary(text: str, keywords: tuple[str, ...]) -> bool:
    for kw in keywords:
        if re.search(rf"(?<![\w\u0600-\u06FF]){re.escape(kw)}(?![\w\u0600-\u06FF])", text):
            return True
    return False


def classify_question(question: str) -> Literal["descriptive", "diagnostic", "prescriptive"]:
    """Deterministic keyword classification before any LLM call (word-boundary safe for AR/EN)."""
    q = (question or "").strip().lower()
    prescriptive_kw = ("نقلل", "نخفض", "نزود", "نقترح", "أفضل", "توصي", "لو خفضنا", "cut", "reduce", "should we", "what if", "optimize", "recommend")
    diagnostic_kw = ("ليه", "لماذا", "سبب", "تراجع", "انخفض", "زاد", "انحراف", "why", "cause", "drop", "driver", "variance")
    if _has_keyword_boundary(q, prescriptive_kw):
        return "prescriptive"
    if _has_keyword_boundary(q, diagnostic_kw):
        return "diagnostic"
    return "descriptive"


def _detect_missing_entity_request(question: str, available_names: set[str]) -> str | None:
    """Detect explicit references to nonexistent departments/entities so Chat abstains cleanly."""
    q_lower = (question or "").lower()
    explicit_missing_phrases = (
        "قسم غير موجود",
        "غير موجود",
        "nonexistent",
        "unknown department",
        "missing department",
        "عدد الموظفين",
        "headcount",
        "crypto",
    )
    for phrase in explicit_missing_phrases:
        if phrase in q_lower:
            return phrase

    # Check "قسم <word>" or "department <word>" against known company dimensions
    m_ar = re.search(r"قسم\s+([\u0600-\u06FFa-zA-Z0-9_-]{2,30})", question)
    if m_ar:
        token = m_ar.group(1).strip()
        mapped_exists = any(
            en_key in available_names and token in ar_terms
            for en_key, ar_terms in ARABIC_CATEGORY_ALIASES.items()
        )
        if token.lower() not in available_names and not mapped_exists:
            return f"قسم '{token}'"

    m_en = re.search(r"department\s+([a-zA-Z0-9_-]{2,30})", question, re.IGNORECASE)
    if m_en:
        token = m_en.group(1).strip()
        if token.lower() not in available_names:
            return f"department '{token}'"

    return None


def _resolve_chat_role(
    question: str,
    q_type: Literal["descriptive", "diagnostic", "prescriptive"],
    requested_agent: Literal["auto", "cfo", "growth", "risk", "operations"],
) -> Literal["cfo", "growth", "risk", "operations"]:
    if requested_agent != "auto":
        return requested_agent
    ql = (question or "").lower()
    if any(k in ql for k in ("risk", "monte", "prob", "مخاطر", "احتمال", "حساسية")):
        return "risk"
    if any(k in ql for k in ("revenue", "growth", "sales", "إيراد", "مبيعات", "نمو")):
        return "growth"
    if any(k in ql for k in ("waste", "vendor", "operations", "هدر", "تشغيل", "مورد", "تكلفة")):
        return "operations"
    return "cfo"


def answer_chat(
    db: Session | None,
    ctx: TenantContext,
    question: str,
    period: PeriodWindow,
    currency: str = "EGP",
    *,
    agent: Literal["auto", "cfo", "growth", "risk", "operations"] = "auto",
    tool_registry: ToolRegistryProtocol | None = None,
    ai_service: LocalAIService | None = None,
) -> ChatResponse:
    """Answer a financial question using deterministic tools, optional local LLM phrasing, and Verifier."""
    ccy = (currency or getattr(ctx.company, "base_currency", "EGP")).upper()
    lang: LanguageCode = detect_language(question)
    registry = resolve_tool_registry(tool_registry)
    local_ai = ai_service or get_local_ai_service()
    q_type = classify_question(question)
    active_role = _resolve_chat_role(question, q_type, agent)
    prev_period = compute_previous_period(period)

    # 1. Check company dimensions & missing-entity abstention first
    dim_res = _cached_tool_call(registry, db, ctx, "get_company_dimensions", {"currency": ccy})
    known_dims: set[str] = set()
    if dim_res.ok:
        for key in ("departments", "categories", "accounts"):
            for item in dim_res.data.get(key) or []:
                known_dims.add(str(item).lower())

    missing_entity = _detect_missing_entity_request(question, known_dims)
    if missing_entity is not None:
        abstain_msg = (
            f"لا توجد بيانات كافية للإجابة عن {missing_entity} للفترة {period.start_date}..{period.end_date} ({ccy})."
            if lang == "ar"
            else f"Insufficient data to answer about {missing_entity} for {period.start_date}..{period.end_date} ({ccy})."
        )
        return ChatResponse(
            answer=abstain_msg,
            question_type=q_type,
            evidence_ids=[],
            evidence=[],
            abstained=True,
            missing=[missing_entity],
            warnings=["Abstained: requested department or dimension does not exist in company records."],
        )

    # 2. Execute relevant deterministic tools based on question type
    tool_calls: list[ToolCallRecord] = []
    evidence_map: dict[str, ToolCallRecord] = {}
    all_evidence: list[ToolEvidence] = []
    warnings: list[str] = []

    def _run(name: str, args: dict[str, Any]) -> ToolCallRecord:
        res = _cached_tool_call(registry, db, ctx, name, args)
        eid = f"E{len(tool_calls) + 1}"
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
        tool_calls.append(rec)
        evidence_map[eid] = rec
        if res.ok:
            all_evidence.extend(res.evidence)
        warnings.extend(res.warnings)
        return rec

    ov_rec = _run(
        "get_executive_overview",
        {"start_date": str(period.start_date), "end_date": str(period.end_date), "currency": ccy},
    )
    if not ov_rec.ok or ov_rec.output_payload.get("has_data") is False:
        no_data_msg = (
            f"لا توجد بيانات كافية للفترة {period.start_date} إلى {period.end_date} بالعملة {ccy}."
            if lang == "ar"
            else f"Insufficient posted financial data for {period.start_date} to {period.end_date} in {ccy}."
        )
        return ChatResponse(
            answer=no_data_msg,
            question_type=q_type,
            evidence_ids=[],
            evidence=[],
            abstained=True,
            missing=[f"posted transactions for {period.start_date}..{period.end_date} ({ccy})"],
            warnings=warnings or ["No posted financial data available."],
        )

    exp_rec = _run(
        "get_expense_breakdown",
        {"start_date": str(period.start_date), "end_date": str(period.end_date), "currency": ccy},
    )

    wf_rec: ToolCallRecord | None = None
    var_rec: ToolCallRecord | None = None
    sim_rec: ToolCallRecord | None = None

    if q_type in ("diagnostic", "prescriptive"):
        var_rec = _run(
            "get_budget_variance",
            {"start_date": str(period.start_date), "end_date": str(period.end_date), "currency": ccy},
        )
        wf_rec = _run(
            "get_waterfall",
            {
                "period_a_start": str(prev_period.start_date),
                "period_a_end": str(prev_period.end_date),
                "period_b_start": str(period.start_date),
                "period_b_end": str(period.end_date),
                "currency": ccy,
            },
        )

    sim_target_cat: str | None = None
    if q_type == "prescriptive":
        available_cats: list[str] = []
        if dim_res.ok:
            for key in ("expense_categories", "departments", "categories"):
                for item in dim_res.data.get(key) or []:
                    available_cats.append(str(item))
        if exp_rec.ok:
            for key in ("by_category", "by_department"):
                for item in exp_rec.output_payload.get(key) or []:
                    if isinstance(item, dict) and item.get("name"):
                        available_cats.append(str(item["name"]))

        sim_target_cat = resolve_category_from_text(question, available_cats)
        if sim_target_cat is not None:
            signed_pct, direction = parse_signed_change_pct(question)
            pct_val = str(signed_pct) if signed_pct is not None else ("15" if direction > 0 else "-15")
            sim_rec = _run(
                "simulate_change",
                {
                    "category": sim_target_cat,
                    "change_pct": pct_val,
                    "start_date": str(period.start_date),
                    "end_date": str(period.end_date),
                    "currency": ccy,
                    "revenue_coefficient": "0.00",
                },
            )
        else:
            warnings.append(
                "No specific expense category was mentioned in the prescriptive question; did not assume a default category."
            )

    # 3. Deterministic verified answer template
    ev_ids = [tc.evidence_id for tc in tool_calls if tc.ok]
    rev = ov_rec.output_payload.get("total_revenue", "0.00")
    exp = ov_rec.output_payload.get("total_expenses", "0.00")
    prof = ov_rec.output_payload.get("net_profit", "0.00")

    if q_type == "descriptive":
        if lang == "ar":
            det_answer = (
                f"للفترة {period.start_date} إلى {period.end_date} ({ccy}): "
                f"إجمالي الإيرادات {rev}، إجمالي المصروفات {exp}، وصافي الربح {prof} {ccy} [{ov_rec.evidence_id}]."
            )
        else:
            det_answer = (
                f"For {period.start_date} to {period.end_date} ({ccy}): "
                f"total revenue is {rev}, total expenses are {exp}, and net profit is {prof} {ccy} [{ov_rec.evidence_id}]."
            )
    elif q_type == "diagnostic":
        top_driver_text = ""
        if wf_rec and wf_rec.ok:
            deltas = [
                it for it in (wf_rec.output_payload.get("items") or [])
                if isinstance(it, dict) and it.get("type") == "delta" and str(it.get("label", "")).lower() != "revenue"
            ]
            if deltas:
                top_d = min(deltas, key=lambda d: Decimal(str(d.get("value", "0"))))
                if lang == "ar":
                    top_driver_text = f" السبب الرئيسي لتراجع الربح هو {top_d['label']} بأثر {top_d['value']} {ccy} [{wf_rec.evidence_id}]."
                else:
                    top_driver_text = f" The primary negative profit driver is {top_d['label']} with an impact of {top_d['value']} {ccy} [{wf_rec.evidence_id}]."
        var_text = ""
        if var_rec and var_rec.ok and var_rec.output_payload.get("expense_variance"):
            if lang == "ar":
                var_text = f" انحراف المصروفات عن الموازنة {var_rec.output_payload['expense_variance']} {ccy} [{var_rec.evidence_id}]."
            else:
                var_text = f" Expense variance vs budget is {var_rec.output_payload['expense_variance']} {ccy} [{var_rec.evidence_id}]."
        if lang == "ar":
            det_answer = (
                f"تحليل الفترة {period.start_date}..{period.end_date} ({ccy}): "
                f"صافي الربح {prof} {ccy} [{ov_rec.evidence_id}].{top_driver_text}{var_text}"
            )
        else:
            det_answer = (
                f"Analysis for {period.start_date}..{period.end_date} ({ccy}): "
                f"net profit is {prof} {ccy} [{ov_rec.evidence_id}].{top_driver_text}{var_text}"
            )
    else:
        if sim_rec and sim_rec.ok:
            sav = sim_rec.output_payload.get("direct_savings", "0.00")
            proj = sim_rec.output_payload.get("projected_profit", prof)
            sim_cat_name = sim_rec.output_payload.get("category", sim_target_cat or "")
            if lang == "ar":
                det_answer = (
                    f"محاكاة تعديل {sim_cat_name} للفترة {period.start_date}..{period.end_date} ({ccy}): "
                    f"الأثر المباشر {sav} {ccy} ليصل الربح المتوقع إلى {proj} {ccy} "
                    f"(افتراض revenue_coefficient = 0.00) [{sim_rec.evidence_id}]."
                )
            else:
                det_answer = (
                    f"Simulated adjustment for {sim_cat_name} during {period.start_date}..{period.end_date} ({ccy}): "
                    f"direct impact is {sav} {ccy}, resulting in projected profit of {proj} {ccy} "
                    f"(assuming revenue_coefficient = 0.00) [{sim_rec.evidence_id}]."
                )
        elif sim_target_cat is None:
            avail_names = [
                str(item["name"])
                for item in (exp_rec.output_payload.get("by_category") or [])
                if isinstance(item, dict) and item.get("name")
            ][:6]
            if lang == "ar":
                cats_hint = f" الفئات المتاحة: {', '.join(avail_names)}." if avail_names else ""
                det_answer = (
                    f"صافي الربح الحالي للفترة {period.start_date}..{period.end_date} ({ccy}) هو {prof} {ccy} [{ov_rec.evidence_id}]. "
                    f"يرجى تحديد فئة المصروفات المستهدفة لتشغيل محاكاة دقيقة دون افتراض فئة تلقائيًا.{cats_hint}"
                )
            else:
                cats_hint = f" Available categories: {', '.join(avail_names)}." if avail_names else ""
                det_answer = (
                    f"Current net profit for {period.start_date}..{period.end_date} ({ccy}) is {prof} {ccy} [{ov_rec.evidence_id}]. "
                    f"Please specify a target expense category to run an exact simulation without assuming a default.{cats_hint}"
                )
        else:
            if lang == "ar":
                det_answer = f"صافي الربح الحالي للفترة {period.start_date}..{period.end_date} ({ccy}) هو {prof} {ccy} [{ov_rec.evidence_id}]."
            else:
                det_answer = f"Current net profit for {period.start_date}..{period.end_date} ({ccy}) is {prof} {ccy} [{ov_rec.evidence_id}]."

    final_answer = det_answer
    final_ev_ids = ev_ids

    # 4. Optional local LLM phrasing (strictly verified by verifier.py)
    settings = get_settings()
    ignored_nums = {abs(val) for _tok, val, _tol in extract_numeric_claims(question)}
    try:
        cfg = local_ai.get_effective_config(db, ctx.company.id)
        if cfg.enabled:
            answer_schema_hint = (
                "Concise Arabic answer citing only verified numbers"
                if lang == "ar"
                else "Concise English answer citing only verified numbers"
            )
            prompt = json.dumps(
                {
                    "question": wrap_untrusted_text(question, max_len=200),
                    "question_type": q_type,
                    "currency": ccy,
                    "language": lang,
                    "period": {"start_date": str(period.start_date), "end_date": str(period.end_date)},
                    "evidence": json.loads(build_compact_evidence_digest(tool_calls, max_chars=1500)),
                    "required_json_schema": {
                        "answer": answer_schema_hint,
                        "evidence_ids": ev_ids,
                        "abstain": False,
                        "missing": [],
                    },
                },
                ensure_ascii=False,
            )
            parsed, _ms, _model = invoke_local_llm_structured(
                ai_service=local_ai,
                db=db,
                company_id=ctx.company.id,
                system_prompt=build_system_prompt(lang),
                user_prompt=prompt,
                response_model=_LLMChatOutput,
                timeout_seconds=settings.cfo_agent_llm_call_timeout_seconds,
            )
            if parsed.abstain:
                llm_abstain_msg = (
                    "لا توجد بيانات كافية للإجابة على هذا السؤال."
                    if lang == "ar"
                    else "Insufficient financial data to answer this question."
                )
                return ChatResponse(
                    answer=llm_abstain_msg,
                    question_type=q_type,
                    evidence_ids=[],
                    evidence=[],
                    abstained=True,
                    missing=parsed.missing or ["missing data"],
                    warnings=warnings,
                )
            cited = parsed.evidence_ids or ev_ids
            ok, _errs = verify_text_against_evidence(
                text=parsed.answer,
                evidence_ids=cited,
                evidence_map=evidence_map,
                ignored_numbers=ignored_nums,
            )
            if ok:
                final_answer = parsed.answer
                final_ev_ids = cited
            else:
                warnings.append("Verifier replaced unverified LLM chat phrasing with deterministic verified answer.")
    except (ProtocolFallbackRequired, Exception):
        warnings.append("Local AI unavailable for chat phrasing; returned verified deterministic answer.")

    # Build v1.2 structured Facts, diagnostic 4-level drill_down, and RenderedText
    chat_facts: list[Fact] = []
    for tc in tool_calls:
        if tc.ok:
            chat_facts.extend(
                extract_facts_from_tool_call(
                    tc,
                    start_index=len(chat_facts) + 1,
                    currency=ccy,
                    period_start=period.start_date,
                    period_end=period.end_date,
                )
            )

    drill_down: list[DrillDownItem] = []
    chat_recs: list[Recommendation] = []
    if q_type == "diagnostic":
        # Level 1: metric (from overview / compare_periods / waterfall)
        wf_tc = next((tc for tc in tool_calls if tc.tool_name == "get_waterfall" and tc.ok), None)
        if wf_tc:
            drill_down.append(
                DrillDownItem(
                    level="metric",
                    label="Net Profit" if lang == "en" else "صافي الربح",
                    previous=str(wf_tc.output_payload.get("start_profit") or ""),
                    current=str(wf_tc.output_payload.get("end_profit") or ""),
                    delta=str(wf_tc.output_payload.get("net_change") or ""),
                    evidence_id=wf_tc.evidence_id,
                )
            )
            top_neg = wf_tc.output_payload.get("top_negative_contributor")
            if not isinstance(top_neg, dict) or not top_neg.get("label"):
                wf_items = wf_tc.output_payload.get("items") or []
                neg_deltas = [
                    it
                    for it in wf_items
                    if isinstance(it, dict)
                    and it.get("type") == "delta"
                    and str(it.get("label") or "").lower() != "revenue"
                    and Decimal(str(it.get("value") or "0")) < Decimal("0")
                ]
                if neg_deltas:
                    top_neg = min(neg_deltas, key=lambda it: Decimal(str(it.get("value") or "0")))
            top_cat = str(top_neg.get("label")) if isinstance(top_neg, dict) and top_neg.get("label") else None
            if top_cat:
                drill_down.append(
                    DrillDownItem(
                        level="category",
                        label=top_cat,
                        delta=str(top_neg.get("value") or ""),
                        evidence_id=wf_tc.evidence_id,
                    )
                )
                # Level 3: vendor drivers via get_change_drivers
                drv_tc = _run(
                    "get_change_drivers",
                    {
                        "period_a_start": str(prev_period.start_date),
                        "period_a_end": str(prev_period.end_date),
                        "period_b_start": str(period.start_date),
                        "period_b_end": str(period.end_date),
                        "currency": ccy,
                        "metric": "expenses",
                        "category": top_cat,
                        "group_by": "vendor",
                        "top_n": 5,
                    },
                )
                if drv_tc.ok:
                    chat_facts.extend(
                        extract_facts_from_tool_call(
                            drv_tc,
                            start_index=len(chat_facts) + 1,
                            currency=ccy,
                            period_start=period.start_date,
                            period_end=period.end_date,
                        )
                    )
                    if drv_tc.evidence_id not in final_ev_ids:
                        final_ev_ids.append(drv_tc.evidence_id)
                    for item in (drv_tc.output_payload.get("items") or [])[:3]:
                        if isinstance(item, dict):
                            drill_down.append(
                                DrillDownItem(
                                    level="vendor",
                                    label=str(item.get("label") or ""),
                                    previous=str(item.get("previous") or ""),
                                    current=str(item.get("current") or ""),
                                    delta=str(item.get("delta") or ""),
                                    share_of_change_pct=(
                                        str(item["share_of_change_pct"])
                                        if item.get("share_of_change_pct") is not None
                                        else None
                                    ),
                                    evidence_id=drv_tc.evidence_id,
                                    record_ids=list(item.get("record_ids") or [])[:5],
                                )
                            )
                            if (
                                item.get("share_of_change_pct") is not None
                                and Decimal(str(item["share_of_change_pct"])) >= Decimal("50")
                                and not chat_recs
                            ):
                                chat_recs.append(
                                    Recommendation(
                                        priority="high",
                                        action_type="review_vendor_contract",
                                        title=f"Review vendor spend increase: {item.get('label')}",
                                        rationale=(
                                            f"{item.get('label')} accounted for {item.get('share_of_change_pct')}% "
                                            f"({item.get('delta')} {ccy}) of the {top_cat} increase."
                                        ),
                                        requires_approval=True,
                                        proposed_payload={
                                            "vendor": item.get("label"),
                                            "category": top_cat,
                                            "delta": item.get("delta"),
                                            "currency": ccy,
                                        },
                                    )
                                )
                # Level 4: top 5 transactions in that category
                tx_tc = _run(
                    "search_transactions",
                    {
                        "start_date": str(period.start_date),
                        "end_date": str(period.end_date),
                        "currency": ccy,
                        "type": "expense",
                        "category": top_cat,
                        "sort_by": "amount",
                        "sort_dir": "desc",
                        "page_size": 5,
                    },
                )
                if tx_tc.ok:
                    if tx_tc.evidence_id not in final_ev_ids:
                        final_ev_ids.append(tx_tc.evidence_id)
                    for row in (tx_tc.output_payload.get("items") or [])[:5]:
                        if isinstance(row, dict):
                            drill_down.append(
                                DrillDownItem(
                                    level="transaction",
                                    label=str(row.get("description") or row.get("vendor_name") or row.get("id") or ""),
                                    current=str(row.get("amount") or ""),
                                    evidence_id=tx_tc.evidence_id,
                                    record_ids=[str(row["id"])] if row.get("id") else [],
                                )
                            )

    rendered_ans = build_rendered_from_plain_text(final_answer, chat_facts)
    return ChatResponse(
        answer=final_answer,
        answer_rendered=rendered_ans,
        role=active_role,
        question_type=q_type,
        evidence_ids=final_ev_ids,
        evidence=all_evidence,
        drill_down=drill_down,
        recommendations=chat_recs,
        facts=chat_facts,
        abstained=False,
        missing=[],
        warnings=list(dict.fromkeys(warnings)),
    )
