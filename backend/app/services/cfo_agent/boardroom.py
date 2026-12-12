"""
Sequential Multi-Agent Boardroom (CFO -> Growth -> Risk -> Operations -> Moderator).

Enforces:
- Strict sequential execution (concurrency = 1) for 8 GB RAM safety.
- Round 1 mandatory; Round 2 conditional (only when disagreement exists & time/budget allows).
- Pure-code Evidence Verifier on every agent claim (1 LLM retry on rejection before fallback).
- Code-computed disagreement & `consensus_pct`.
- Explicit assumptions (including `revenue_coefficient`) and verified Moderator Memo.
"""
from __future__ import annotations

from collections import Counter
from decimal import Decimal
from typing import Any, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.services.cfo_agent.agents import (
    BOARDROOM_EXECUTION_ORDER,
    BoardroomRoleName,
    build_deterministic_agent_claim,
)
from app.services.cfo_agent.contracts import (
    AgentClaim,
    Assumption,
    CoefficientPoint,
    DecisionSpec,
    Memo,
    PeriodWindow,
    ProgressEvent,
    ToolCallRecord,
    VerifierEvent,
)
from app.services.cfo_agent.facts import build_rendered_from_plain_text
from app.services.cfo_agent.language import LanguageCode
from app.services.cfo_agent.prompts import build_boardroom_role_prompt, build_system_prompt
from app.services.cfo_agent.protocol import ProtocolFallbackRequired, invoke_local_llm_structured
from app.services.cfo_agent.state import RuntimeStateManager
from app.services.cfo_agent.verifier import (
    maybe_plant_demo_wrong_number,
    verify_and_sanitize_claim,
    verify_memo,
    verify_text_against_evidence,
)
from app.services.local_ai.service import LocalAIService


class _LLMAgentTurnOutput(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    stance: Literal["support", "oppose", "caution", "alternative"]
    claim: str = Field(min_length=4, max_length=600)
    confidence: float = Field(default=0.75, ge=0.0, le=1.0)
    objection_to_me: str = Field(
        default="",
        validation_alias=AliasChoices("objection_to_me", "strongest_objection_to_me"),
    )
    evidence_ids: list[str] = Field(default_factory=list)


def _compute_consensus_and_disagreements(
    claims: list[AgentClaim],
    *,
    language: LanguageCode = "en",
) -> tuple[int, list[str], list[str]]:
    """Compute consensus percentage and stance-based disagreements strictly in Python code."""
    if not claims:
        return 0, [], []
    # Use each role's latest round claim
    latest_by_role: dict[str, AgentClaim] = {}
    for c in claims:
        latest_by_role[c.role] = c
    final_claims = list(latest_by_role.values())

    stance_counts = Counter(c.stance for c in final_claims)
    top_stance, top_count = stance_counts.most_common(1)[0]
    # v1.5 V-02: fixed denominator 4 (Boardroom roles)
    consensus_pct = int((top_count * 100) // max(4, len(final_claims)))

    agreed: list[str] = []
    disagreements: list[str] = []

    roles_by_stance: dict[str, list[str]] = {}
    for c in final_claims:
        roles_by_stance.setdefault(c.stance, []).append(c.role.upper())

    if len(stance_counts) == 1:
        if language == "ar":
            agreed.append(f"إجماع جميع الوكلاء على موقف '{top_stance}'.")
        else:
            agreed.append(f"All Boardroom roles reached consensus on stance '{top_stance}'.")
    else:
        if language == "ar":
            agreed.append(
                f"توافق الأغلبية ({consensus_pct}%) حول معالجة انحراف المصروفات بالاعتماد على الأدلة الرقمية الموثّقة."
            )
            stance_summary = " مقابل ".join(
                f"{', '.join(roles)} ({stance})" for stance, roles in roles_by_stance.items()
            )
            disagreements.append(f"خلاف في الموقف حول القرار: {stance_summary}.")
        else:
            agreed.append(
                f"Majority alignment ({consensus_pct}%) on addressing financial variance strictly from verified evidence."
            )
            stance_summary = " vs ".join(
                f"{', '.join(roles)} ({stance})" for stance, roles in roles_by_stance.items()
            )
            disagreements.append(f"Stance divergence on the decision: {stance_summary}.")

    return consensus_pct, agreed, disagreements


def run_boardroom(
    *,
    state_mgr: RuntimeStateManager,
    db: Session | None,
    company_id: Any,
    ai_service: LocalAIService | None,
    use_local_ai: bool,
    decision: DecisionSpec | None,
    ignored_prompt_numbers: set[Decimal],
    enable_round_2: bool = False,
    language: LanguageCode = "en",
) -> tuple[list[AgentClaim], Memo, list[VerifierEvent]]:
    """Execute sequential Boardroom debate, verify every claim & Memo, and return artifacts."""
    settings = get_settings()
    period: PeriodWindow = state_mgr.state.period
    currency = state_mgr.state.currency
    if decision is not None:
        decision_label = (
            f"تعديل {decision.category} بنسبة {decision.change_pct}%"
            if language == "ar"
            else f"Adjust {decision.category} by {decision.change_pct}%"
        )
    else:
        decision_label = state_mgr.state.objective

    claims: list[AgentClaim] = []
    verifier_events: list[VerifierEvent] = state_mgr.state.verifier_events
    llm_active = use_local_ai and ai_service is not None

    def _run_role_turn(role: BoardroomRoleName, round_no: int, peer_claims: list[AgentClaim]) -> AgentClaim:
        nonlocal llm_active
        det_claim = build_deterministic_agent_claim(
            role=role,
            decision_label=decision_label,
            round_no=round_no,
            currency=currency,
            period=period,
            tool_calls=state_mgr.state.tool_calls,
            decision=decision,
            language=language,
        )

        candidate = det_claim
        if llm_active and ai_service is not None and not state_mgr.is_timed_out():
            rejection_reason: str | None = None
            for attempt in range(2):  # At most 1 retry if verifier rejects LLM claim
                remaining_sec = settings.cfo_agent_run_timeout_seconds - (state_mgr.elapsed_ms() / 1000.0)
                if remaining_sec < settings.cfo_agent_llm_call_timeout_seconds:
                    state_mgr.state.execution_mode = "deterministic_fallback"
                    state_mgr.state.fallback_reason = "time_budget"
                    state_mgr.add_warning(
                        f"Boardroom time_budget reached before {role} round {round_no}; completing deterministically."
                    )
                    llm_active = False
                    break
                if state_mgr.state.llm_call_count >= settings.cfo_agent_max_llm_calls:
                    state_mgr.state.execution_mode = "deterministic_fallback"
                    state_mgr.state.fallback_reason = "time_budget"
                    state_mgr.add_warning(
                        f"Boardroom max_llm_calls ({settings.cfo_agent_max_llm_calls}) reached; completing deterministically."
                    )
                    llm_active = False
                    break
                prompt = build_boardroom_role_prompt(
                    role=role,
                    decision=decision_label,
                    round_no=round_no,
                    currency=currency,
                    start_date=str(period.start_date),
                    end_date=str(period.end_date),
                    tool_calls=state_mgr.state.tool_calls,
                    peer_claims=peer_claims,
                    rejection_reason=rejection_reason,
                    language=language,
                )
                try:
                    state_mgr.state.llm_call_count += 1
                    parsed, _ms, model_name = invoke_local_llm_structured(
                        ai_service=ai_service,
                        db=db,
                        company_id=company_id,
                        system_prompt=build_system_prompt(language),
                        user_prompt=prompt,
                        response_model=_LLMAgentTurnOutput,
                        timeout_seconds=settings.cfo_agent_llm_call_timeout_seconds,
                    )
                    state_mgr.state.model_name = model_name
                    llm_claim = AgentClaim(
                        role=role,
                        decision=decision_label,
                        round=round_no,
                        stance=parsed.stance,
                        claim=parsed.claim,
                        confidence=parsed.confidence,
                        objection_to_me=parsed.objection_to_me or det_claim.objection_to_me,
                        evidence_ids=parsed.evidence_ids or det_claim.evidence_ids,
                        accepted=True,
                    )
                    if round_no == 1 and attempt == 0:
                        llm_claim = maybe_plant_demo_wrong_number(
                            llm_claim,
                            demo_mode_enabled=settings.cfo_agent_demo_mode,
                            plant_requested=state_mgr.state.demo_plant_wrong_number,
                        )
                    ok, errors = verify_text_against_evidence(
                        text=llm_claim.claim,
                        evidence_ids=llm_claim.evidence_ids,
                        evidence_map=state_mgr.evidence_map,
                        ignored_numbers=ignored_prompt_numbers,
                    )
                    if ok:
                        return llm_claim
                    rejection_reason = "; ".join(errors)
                    if attempt == 1:
                        # Final failure after retry -> log VerifierEvent & use verified fallback
                        return verify_and_sanitize_claim(
                            llm_claim,
                            evidence_map=state_mgr.evidence_map,
                            fallback_text=det_claim.claim,
                            fallback_evidence_ids=det_claim.evidence_ids,
                            verifier_events=verifier_events,
                            ignored_numbers=ignored_prompt_numbers,
                        )
                    # Record first rejection before retrying
                    verifier_events.append(
                        VerifierEvent(
                            role=role,
                            original_text=llm_claim.claim,
                            errors=errors,
                            replaced_with="RETRY_REQUESTED",
                        )
                    )
                except ProtocolFallbackRequired as exc:
                    state_mgr.add_warning(f"Boardroom fallback activated ({role}): {exc}")
                    state_mgr.state.execution_mode = "deterministic_fallback"
                    llm_active = False
                    break

        # Deterministic fallback path (also runs demo wrong-number planting & verifier!)
        if round_no == 1:
            candidate = maybe_plant_demo_wrong_number(
                candidate,
                demo_mode_enabled=settings.cfo_agent_demo_mode,
                plant_requested=state_mgr.state.demo_plant_wrong_number,
            )
        return verify_and_sanitize_claim(
            candidate,
            evidence_map=state_mgr.evidence_map,
            fallback_text=det_claim.claim,
            fallback_evidence_ids=det_claim.evidence_ids,
            verifier_events=verifier_events,
            ignored_numbers=ignored_prompt_numbers,
        )

    # Round 1 — Mandatory sequential execution: CFO -> Growth -> Risk -> Operations
    ols_tc = next(
        (tc for tc in reversed(state_mgr.state.tool_calls) if tc.tool_name == "estimate_marketing_response" and tc.ok),
        None,
    )
    ols_rho_str: str | None = (
        str(ols_tc.output_payload.get("rho_hat"))
        if ols_tc and ols_tc.output_payload.get("rho_hat") is not None
        else None
    )
    ols_rho_exact_str: str | None = (
        str(ols_tc.output_payload.get("rho_hat_exact"))
        if ols_tc and ols_tc.output_payload.get("rho_hat_exact") is not None
        else ols_rho_str
    )
    ols_reliable: bool | None = (
        bool(ols_tc.output_payload.get("reliable"))
        if ols_tc and "reliable" in ols_tc.output_payload
        else None
    )

    round_1_claims: list[AgentClaim] = []
    for role in BOARDROOM_EXECUTION_ORDER:
        if state_mgr.is_cancelled():
            break
        claim = _run_role_turn(role, round_no=1, peer_claims=round_1_claims)
        # v1.5 V-03 / AI-07 computed stances behind `cfo_agent_computed_stances` feature flag
        if settings.cfo_agent_computed_stances and state_mgr.state.execution_mode == "deterministic_fallback":
            if role == "growth":
                sim_tc_r1 = next(
                    (tc for tc in reversed(state_mgr.state.tool_calls) if tc.tool_name == "simulate_change" and tc.ok),
                    None,
                )
                direct_sav_r1 = (
                    Decimal(str(sim_tc_r1.output_payload.get("direct_savings") or "0"))
                    if sim_tc_r1
                    else Decimal("0")
                )
                # V-03 Rule 1: user-provided rho -> if profit impact < 0 => oppose
                if state_mgr.state.revenue_coefficient is not None:
                    user_prof_delta = direct_sav_r1 * (Decimal("1") - state_mgr.state.revenue_coefficient)
                    if user_prof_delta < Decimal("0"):
                        claim = claim.model_copy(update={"stance": "oppose"})
                    else:
                        claim = claim.model_copy(update={"stance": "support"})
                # V-03 Rule 2: reliable=False => caution
                elif ols_reliable is False:
                    claim = claim.model_copy(update={"stance": "caution"})
                # V-03 Rule 3: reliable=True -> evaluate at rho_growth (config or rho_hat)
                elif ols_reliable is True:
                    rho_g_str = settings.cfo_agent_growth_revenue_coefficient or ols_rho_str or "0"
                    rho_g = Decimal(str(rho_g_str))
                    g_prof_delta = direct_sav_r1 * (Decimal("1") - rho_g)
                    claim = claim.model_copy(
                        update={"stance": "oppose" if g_prof_delta <= Decimal("0") else "support"}
                    )
            elif role == "risk":
                peer_stances = Counter(c.stance for c in round_1_claims)
                if peer_stances:
                    maj_stance, maj_count = peer_stances.most_common(1)[0]
                    if maj_stance == "support" and maj_count >= 2:
                        claim = claim.model_copy(update={"stance": "oppose"})
                    elif maj_stance == "oppose" and maj_count >= 2:
                        claim = claim.model_copy(update={"stance": "support"})
                    else:
                        claim = claim.model_copy(update={"stance": "caution"})
        round_1_claims.append(claim)
        claims.append(claim)
        state_mgr.emit(
            ProgressEvent(
                event_type="boardroom_update",
                status="running",
                step_index=state_mgr.state.step_count,
                message=f"Boardroom Round 1 [{role.upper()}]: stance={claim.stance}, accepted={claim.accepted}",
            )
        )

    # Round 2 — Conditional cross-critique (runs in both local_ai and deterministic_fallback when stances diverge)
    unique_stances = {c.stance for c in round_1_claims}
    if enable_round_2 and len(unique_stances) > 1 and not state_mgr.is_cancelled() and not state_mgr.is_timed_out():
        r2_target_map: dict[str, str] = {
            "cfo": "growth",
            "growth": "cfo",
            "risk": "cfo",
            "operations": "cfo",
        }
        sim_tc_r2 = next((tc for tc in reversed(state_mgr.state.tool_calls) if tc.tool_name == "simulate_change" and tc.ok), None)
        drv_tc_r2 = next((tc for tc in reversed(state_mgr.state.tool_calls) if tc.tool_name == "get_change_drivers" and tc.ok), None)
        growth_rho = settings.cfo_agent_growth_revenue_coefficient or ols_rho_str or "1.00"
        r1_by_role = {c.role: c for c in round_1_claims}
        for role in BOARDROOM_EXECUTION_ORDER:
            if state_mgr.is_cancelled() or state_mgr.is_timed_out():
                break
            claim_r2 = _run_role_turn(role, round_no=2, peer_claims=round_1_claims)
            if settings.cfo_agent_computed_stances and state_mgr.state.execution_mode == "deterministic_fallback" and role in r1_by_role:
                claim_r2 = claim_r2.model_copy(update={"stance": r1_by_role[role].stance})
            target_role = r2_target_map.get(role, "cfo")
            if state_mgr.state.execution_mode == "deterministic_fallback":
                if role == "cfo":
                    rebuttal = (
                        f"ردًا على Growth: معامل {growth_rho} افتراض غير مستمد من بيانات الشركة، ونقطة التعادل عند معامل 1.00."
                        if language == "ar"
                        else f"Response to Growth: revenue_coefficient={growth_rho} is an explicit assumption rather than ledger fact; breakeven occurs at rho=1.00."
                    )
                elif role == "growth":
                    rebuttal = (
                        f"ردًا على CFO: عند افتراض معامل أثر الإيراد {growth_rho}، قد يؤدي الخفض الموحّد إلى تقليص صافي الربح."
                        if language == "ar"
                        else f"Response to CFO: under assumed revenue_coefficient={growth_rho}, a flat spend cut can reduce net profit."
                    )
                elif role == "risk":
                    rebuttal = (
                        "ردًا على المجلس: النتيجة النهائية شديدة الحساسية لمعامل أثر الإيراد مقارنةً بأي متغير آخر؛ يُوصى بالتحقق التدريجي."
                        if language == "ar"
                        else "Response to Boardroom: net profit outcome is highly sensitive to revenue_coefficient; phased execution reduces downside risk."
                    )
                else:
                    top_drv = (drv_tc_r2.output_payload.get("top_driver") or {}) if drv_tc_r2 else {}
                    if top_drv.get("label") and top_drv.get("delta"):
                        rebuttal = (
                            f"ردًا على المجلس: بديل أقل أثرًا يتمثل في مراجعة زيادة المورد {top_drv['label']} بقيمة {top_drv['delta']} {currency} بدلاً من الخفض الشامل."
                            if language == "ar"
                            else f"Response to Boardroom: lower-impact alternative is addressing top vendor increase {top_drv['label']} ({top_drv['delta']} {currency}) instead of a flat cut."
                        )
                    else:
                        rebuttal = claim_r2.claim
                # Only use rebuttal if it passes verifier cleanly; otherwise keep verified claim_r2
                eids_r2 = list(claim_r2.evidence_ids)
                if drv_tc_r2 and drv_tc_r2.evidence_id not in eids_r2:
                    eids_r2.append(drv_tc_r2.evidence_id)
                if sim_tc_r2 and sim_tc_r2.evidence_id not in eids_r2:
                    eids_r2.append(sim_tc_r2.evidence_id)
                ok_reb, _ = verify_text_against_evidence(
                    text=rebuttal,
                    evidence_ids=eids_r2,
                    evidence_map=state_mgr.evidence_map,
                    ignored_numbers=ignored_prompt_numbers | {Decimal("1"), Decimal("1.00"), Decimal(growth_rho)},
                )
                if ok_reb:
                    claim_r2 = claim_r2.model_copy(
                        update={"claim": rebuttal, "evidence_ids": eids_r2, "responds_to": target_role}
                    )
                else:
                    claim_r2 = claim_r2.model_copy(update={"responds_to": target_role})
            else:
                claim_r2 = claim_r2.model_copy(update={"responds_to": target_role})
            claims.append(claim_r2)
            state_mgr.emit(
                ProgressEvent(
                    event_type="boardroom_update",
                    stage="boardroom",
                    status="running",
                    step_index=state_mgr.state.step_count,
                    agent=role,
                    round=2,
                    elapsed_ms=state_mgr.elapsed_ms(),
                    message=f"Boardroom Round 2 [{role.upper()} -> {target_role.upper()}]: stance={claim_r2.stance}",
                )
            )

    # Attach RenderedText spans & fact_keys to all Boardroom claims (v1.2 FE-02)
    enriched_claims: list[AgentClaim] = []
    for c in claims:
        rendered = build_rendered_from_plain_text(c.claim, state_mgr.state.facts)
        fkeys = list(dict.fromkeys(sp.fact_key for sp in rendered.spans))
        enriched_claims.append(c.model_copy(update={"claim_rendered": rendered, "fact_keys": fkeys}))
    claims = enriched_claims

    # Moderator Memo assembled deterministically in Python code
    consensus_pct, agreed, disagreements = _compute_consensus_and_disagreements(claims, language=language)

    assumptions: list[str] = []
    structured_assumptions: list[Assumption] = []
    coefficient_scan: list[CoefficientPoint] = []
    breakeven_coefficient: str | None = None

    sim_tc = next((tc for tc in reversed(state_mgr.state.tool_calls) if tc.tool_name == "simulate_change" and tc.ok), None)
    rev_coeff = sim_tc.output_payload.get("revenue_coefficient", settings.cfo_agent_default_revenue_coefficient) if sim_tc else settings.cfo_agent_default_revenue_coefficient
    coeff_source = "user" if state_mgr.state.revenue_coefficient is not None else "default"
    structured_assumptions.append(
        Assumption(
            name="revenue_coefficient",
            label="معامل أثر الإنفاق على الإيراد (ρ)" if language == "ar" else "Spend-to-Revenue Elasticity (rho)",
            label_ar="معامل أثر الإنفاق على الإيراد (ρ)",
            label_en="Spend-to-Revenue Elasticity (rho)",
            value=str(rev_coeff),
            source=coeff_source,  # type: ignore[arg-type]
            reliable=None,
            note="Assumed revenue impact per 1.00 unit of spend change; not estimated from ledger." if language != "ar" else "معامل أثر الإيراد لكل وحدة تغير في الإنفاق؛ افتراض معلن وليس من بيانات الدفتر.",
        )
    )
    if ols_rho_str is not None:
        structured_assumptions.append(
            Assumption(
                name="rho_hat",
                label="تقدير أثر الإنفاق على الإيراد من البيانات (ρ̂)" if language == "ar" else "Data OLS Spend-to-Revenue Estimate (rho_hat)",
                label_ar="تقدير أثر الإنفاق على الإيراد من البيانات (ρ̂)",
                label_en="Data OLS Spend-to-Revenue Estimate (rho_hat)",
                value=ols_rho_str,
                source="data_estimate",
                reliable=ols_reliable,
                note="Correlational OLS estimate from monthly deltas (not causal; unreliable on short/high-leverage series).",
            )
        )

    # Coefficient scan across rho in {0, rho_hat (TOOL-13), 1.00, user_rho} when simulate_change ran
    if sim_tc and sim_tc.output_payload.get("direct_savings") is not None:
        try:
            direct_sav = Decimal(str(sim_tc.output_payload["direct_savings"]))
            scan_entries: list[tuple[Decimal, Decimal, str, str]] = [
                (Decimal("0"), Decimal("0"), "0.00", "Default (ρ=0)"),
                (Decimal("1"), Decimal("1"), "1.00", "Breakeven (ρ=1)"),
            ]
            if ols_rho_str is not None and ols_rho_exact_str is not None:
                scan_entries.append(
                    (Decimal(ols_rho_str), Decimal(ols_rho_exact_str), ols_rho_str, f"Data OLS Estimate (ρ̂={ols_rho_str})")
                )
            if settings.cfo_agent_growth_revenue_coefficient:
                g_dec = Decimal(str(settings.cfo_agent_growth_revenue_coefficient))
                scan_entries.append((g_dec, g_dec, f"{g_dec:.2f}", "Stress Scenario"))
            if state_mgr.state.revenue_coefficient is not None:
                u_dec = state_mgr.state.revenue_coefficient
                u_fmt = f"{u_dec:.4f}" if u_dec != u_dec.quantize(Decimal("0.01")) else f"{u_dec:.2f}"
                scan_entries.append((u_dec, u_dec, u_fmt, "User Input"))
            deduped: dict[Decimal, tuple[Decimal, str, str]] = {}
            for disp_val, calc_val, fmt_str, r_lbl in scan_entries:
                deduped.setdefault(disp_val, (calc_val, fmt_str, r_lbl))
            for disp_val in sorted(deduped.keys()):
                calc_val, fmt_str, r_lbl = deduped[disp_val]
                rev_delta = (-direct_sav * calc_val).quantize(Decimal("0.01"))
                prof_delta = (direct_sav + rev_delta).quantize(Decimal("0.01"))
                coefficient_scan.append(
                    CoefficientPoint(
                        rho=fmt_str,
                        label=r_lbl,
                        revenue_delta=f"{rev_delta:.2f}",
                        profit_delta=f"{prof_delta:.2f}",
                        evidence_id=sim_tc.evidence_id,
                    )
                )
            breakeven_coefficient = "1.00"
        except Exception:
            pass

    state_mgr.state.assumptions = structured_assumptions
    if language == "ar":
        assumptions.append(f"revenue_coefficient = {rev_coeff} (افتراض أثر خفض الإنفاق على الإيراد).")
        assumptions.append(f"التحليل معزول بالعملة {currency} فقط للفترة {period.start_date}..{period.end_date} (posted transactions).")
    else:
        assumptions.append(f"revenue_coefficient = {rev_coeff} (modeled revenue sensitivity to spend reduction).")
        assumptions.append(f"Analysis is strictly isolated to {currency} for {period.start_date}..{period.end_date} (posted transactions).")
    for w in state_mgr.state.warnings:
        if "Assumption" in w or "افتراض" in w:
            if w not in assumptions:
                assumptions.append(w)

    all_ev_ids: list[str] = []
    for c in claims:
        for eid in c.evidence_ids:
            if eid in state_mgr.evidence_map and eid not in all_ev_ids:
                all_ev_ids.append(eid)

    avg_conf = round(sum(c.confidence for c in claims) / len(claims), 2) if claims else 0.5
    if language == "ar":
        fallback_rec = (
            f"توصية المجلس المجمّعة للفترة {period.start_date}..{period.end_date} ({currency}): "
            "اعتماد خطة ضبط تدريجي ومستهدف للفئات المتجاوزة للموازنة مع وضع سقف إنفاق ومراجعة شهرية للأثر على الإيراد قبل أي خفض إضافي."
        )
        if sim_tc and sim_tc.output_payload.get("direct_savings") and sim_tc.output_payload.get("projected_profit"):
            sav = sim_tc.output_payload["direct_savings"]
            proj = sim_tc.output_payload["projected_profit"]
            fallback_rec = (
                f"توصية المجلس للفترة {period.start_date}..{period.end_date} ({currency}): "
                f"بدلاً من خفض موحّد غير مشروط، يُقترح تنفيذ ضبط مستهدف يحقق وفراً مباشراً يصل إلى {sav} {currency} "
                f"(ربح متوقع {proj} {currency} عند revenue_coefficient = {rev_coeff}) مع متابعة أثر الإيراد وإخضاع الإجراء لموافقة الإدارة."
            )
    else:
        fallback_rec = (
            f"Boardroom synthesis for {period.start_date}..{period.end_date} ({currency}): "
            "adopt a phased, targeted spending control plan for over-budget categories with explicit spend caps and monthly revenue-impact reviews before deeper cuts."
        )
        if sim_tc and sim_tc.output_payload.get("direct_savings") and sim_tc.output_payload.get("projected_profit"):
            sav = sim_tc.output_payload["direct_savings"]
            proj = sim_tc.output_payload["projected_profit"]
            fallback_rec = (
                f"Boardroom recommendation for {period.start_date}..{period.end_date} ({currency}): "
                f"rather than an unconditional flat cut, execute targeted spend controls achieving up to {sav} {currency} in direct impact "
                f"(projected profit {proj} {currency} at revenue_coefficient = {rev_coeff}), monitor revenue impact, and route actions for management approval."
            )

    memo = Memo(
        recommendation=fallback_rec,
        recommendation_rendered=build_rendered_from_plain_text(fallback_rec, state_mgr.state.facts),
        agreed=agreed,
        disagreements=disagreements,
        assumptions=assumptions,
        assumptions_detail=structured_assumptions,
        structured_assumptions=structured_assumptions,
        coefficient_scan=coefficient_scan,
        breakeven_coefficient=breakeven_coefficient,
        evidence_ids=all_ev_ids,
        confidence=avg_conf,
        consensus_pct=consensus_pct,
    )
    memo = verify_memo(
        memo,
        evidence_map=state_mgr.evidence_map,
        fallback_recommendation=fallback_rec,
        verifier_events=verifier_events,
        ignored_numbers=ignored_prompt_numbers,
    )
    return claims, memo, verifier_events
