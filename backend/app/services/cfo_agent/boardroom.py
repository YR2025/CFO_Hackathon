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
    DecisionSpec,
    Memo,
    PeriodWindow,
    ProgressEvent,
    ToolCallRecord,
    VerifierEvent,
)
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
    consensus_pct = int(round((top_count / len(final_claims)) * 100))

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
    round_1_claims: list[AgentClaim] = []
    for role in BOARDROOM_EXECUTION_ORDER:
        if state_mgr.is_cancelled():
            break
        claim = _run_role_turn(role, round_no=1, peer_claims=round_1_claims)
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

    # Round 2 — Conditional cross-critique (only if enabled, disagreement exists, and budget permits)
    unique_stances = {c.stance for c in round_1_claims}
    if enable_round_2 and len(unique_stances) > 1 and not state_mgr.is_cancelled() and not state_mgr.is_timed_out():
        for role in BOARDROOM_EXECUTION_ORDER:
            if state_mgr.is_cancelled() or state_mgr.is_timed_out():
                break
            claim_r2 = _run_role_turn(role, round_no=2, peer_claims=round_1_claims)
            claims.append(claim_r2)

    # Moderator Memo assembled deterministically in Python code
    consensus_pct, agreed, disagreements = _compute_consensus_and_disagreements(claims, language=language)

    assumptions: list[str] = []
    sim_tc = next((tc for tc in reversed(state_mgr.state.tool_calls) if tc.tool_name == "simulate_change" and tc.ok), None)
    rev_coeff = sim_tc.output_payload.get("revenue_coefficient", "0.00") if sim_tc else "0.00"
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
        agreed=agreed,
        disagreements=disagreements,
        assumptions=assumptions,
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
