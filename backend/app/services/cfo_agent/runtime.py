"""
SmartLedger CFO Agent Runtime & Orchestrator (Person 1).

Primary entrypoint consumed by P3 (`backend/app/api/v1/cfo_agent.py`):
    run_agent(db, ctx, request, on_progress, should_cancel) -> RunResult

Execution flow:
1. Phase A — Deterministic calendar-aligned financial investigation (works with zero LLM).
2. Phase B — Optional bounded local Ollama tool loop (`AgentActionEnvelope`, max_steps=6,
   max_tool_calls=10, concurrency=1, 1 retry on invalid JSON, graceful deterministic fallback).
3. Synthesis — Evidence-backed Findings, actionable Recommendations (`requires_approval=True`),
   and deterministic Executive Summary.
4. Sequential Multi-Agent Boardroom (`CFO -> Growth -> Risk -> Operations -> Moderator`)
   with Pure-Code Evidence Verifier (`verifier.py`).
"""
from __future__ import annotations

from decimal import Decimal
import time
from typing import Any

from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.core.config import get_settings
from app.services.cfo_agent.boardroom import run_boardroom
from app.services.cfo_agent.contracts import (
    TOOL_NAMES_SET,
    AgentActionEnvelope,
    CancelChecker,
    CFOAgentRunCreateRequest,
    ProgressCallback,
    RunResult,
    ToolRegistryProtocol,
    ToolResult,
)
from app.services.cfo_agent.mock_tools import MockToolRegistry
from app.services.cfo_agent.planner import build_phase_a_plan, compute_previous_period
from app.services.cfo_agent.prompts import SHARED_SYSTEM_PROMPT, build_phase_b_user_prompt
from app.services.cfo_agent.protocol import ProtocolFallbackRequired, invoke_local_llm_structured
from app.services.cfo_agent.state import RuntimeStateManager
from app.services.cfo_agent.synthesizer import (
    extract_waterfall_items,
    synthesize_findings_and_recommendations,
)
from app.services.cfo_agent.verifier import extract_numeric_claims
from app.services.local_ai.service import LocalAIService, get_local_ai_service


def resolve_tool_registry(explicit: ToolRegistryProtocol | None = None) -> ToolRegistryProtocol:
    """
    Use P2's real ToolRegistry when merged into the repository; otherwise fall back
    seamlessly to contract-compliant MockToolRegistry for independent P1 development.
    """
    if explicit is not None:
        return explicit
    try:
        from app.services.cfo_agent import tool_registry as p2_registry_mod  # type: ignore[attr-defined]

        for attr in ("get_tool_registry", "get_default_tool_registry", "default_tool_registry", "tool_registry"):
            candidate = getattr(p2_registry_mod, attr, None)
            if callable(candidate):
                reg = candidate()
                if isinstance(reg, ToolRegistryProtocol):
                    return reg
            elif isinstance(candidate, ToolRegistryProtocol):
                return candidate
    except ImportError:
        pass
    return MockToolRegistry()


def _execute_and_record(
    *,
    registry: ToolRegistryProtocol,
    state_mgr: RuntimeStateManager,
    db: Session | None,
    ctx: TenantContext,
    step_index: int,
    tool_name: str,
    raw_args: dict[str, Any],
) -> ToolResult:
    if not state_mgr.can_call_tool():
        res = ToolResult(
            tool_name=tool_name,
            ok=False,
            currency=state_mgr.state.currency,
            period=state_mgr.state.period,
            error_code="tool_limit_reached",
            error_message=f"Tool call limit ({state_mgr.state.max_tool_calls}) reached.",
        )
        state_mgr.add_warning(res.error_message or "Tool limit reached.")
        return res

    # Defense in depth: strip/reject any company_id from tool arguments.
    if "company_id" in raw_args:
        res = ToolResult(
            tool_name=tool_name,
            ok=False,
            error_code="security_violation",
            error_message="company_id is injected exclusively by TenantContext.",
        )
        state_mgr.record_tool_call(
            step_index=step_index,
            tool_name=tool_name,
            input_payload={k: v for k, v in raw_args.items() if k != "company_id"},
            result=res,
            elapsed_ms=0,
        )
        return res

    t0 = time.perf_counter()
    try:
        res = registry.execute_tool(db, ctx, tool_name, raw_args)
    except Exception as exc:
        res = ToolResult(
            tool_name=tool_name,
            ok=False,
            currency=state_mgr.state.currency,
            period=state_mgr.state.period,
            error_code="tool_execution_error",
            error_message=f"Tool '{tool_name}' failed safely: {exc.__class__.__name__}",
        )
    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    state_mgr.record_tool_call(
        step_index=step_index,
        tool_name=tool_name,
        input_payload=raw_args,
        result=res,
        elapsed_ms=elapsed_ms,
    )
    return res


def _extract_prompt_numbers(request: CFOAgentRunCreateRequest) -> set[Decimal]:
    nums: set[Decimal] = set()
    for _tok, val, _tol in extract_numeric_claims(request.objective):
        nums.add(abs(val))
    if request.decision is not None:
        nums.add(abs(request.decision.change_pct))
    return nums


def run_agent(
    db: Session | None,
    ctx: TenantContext,
    request: CFOAgentRunCreateRequest,
    on_progress: ProgressCallback | None = None,
    should_cancel: CancelChecker | None = None,
    *,
    tool_registry: ToolRegistryProtocol | None = None,
    ai_service: LocalAIService | None = None,
) -> RunResult:
    """
    Execute an autonomous CFO financial investigation run for `ctx.company`.

    Guarantees:
    - TenantContext (`ctx`) is injected by backend; LLM never supplies `company_id`.
    - Works with zero LLM (`deterministic_fallback`) whenever Ollama is off/unavailable.
    - Respects `max_steps`, `max_tool_calls`, `run_timeout_seconds`, and `should_cancel`.
    """
    settings = get_settings()
    registry = resolve_tool_registry(tool_registry)
    local_ai = ai_service or get_local_ai_service()

    period = request_period = None
    period = state_period = None  # initialized below via state_mgr
    from app.services.cfo_agent.contracts import PeriodWindow

    cur_period = PeriodWindow(start_date=request.start_date, end_date=request.end_date)
    prev_period = compute_previous_period(cur_period)

    state_mgr = RuntimeStateManager(
        request=request,
        previous_period=prev_period,
        max_steps=settings.cfo_agent_max_steps,
        max_tool_calls=settings.cfo_agent_max_tool_calls,
        run_timeout_seconds=settings.cfo_agent_run_timeout_seconds,
        tool_output_max_chars=settings.cfo_agent_tool_output_max_chars,
        on_progress=on_progress,
        should_cancel=should_cancel,
    )
    plan_steps = build_phase_a_plan(request, prev_period)
    state_mgr.register_plan(plan_steps)

    # Determine whether local AI is enabled for this company
    use_local_ai = False
    try:
        cfg = local_ai.get_effective_config(db, ctx.company.id)
        if cfg.enabled:
            use_local_ai = True
            state_mgr.state.execution_mode = "local_ai"
            state_mgr.state.model_name = cfg.model_name
        else:
            state_mgr.state.execution_mode = "deterministic_fallback"
            state_mgr.add_warning("Local AI is disabled; executed in deterministic_fallback mode.")
    except Exception as exc:
        state_mgr.state.execution_mode = "deterministic_fallback"
        state_mgr.add_warning(f"Local AI configuration check failed ({exc}); using deterministic_fallback.")

    if not use_local_ai and not request.allow_deterministic_fallback:
        return state_mgr.mark_failed("Local AI is unavailable and allow_deterministic_fallback is false.")

    ignored_prompt_numbers = _extract_prompt_numbers(request)

    # ------------------------------------------------------------------
    # PHASE A — STEP 1: Executive Overview (mandatory baseline)
    # ------------------------------------------------------------------
    if state_mgr.is_cancelled():
        return state_mgr.mark_cancelled()

    state_mgr.start_step(1, plan_steps[0].title, plan_steps[0].rationale)
    overview_res = _execute_and_record(
        registry=registry,
        state_mgr=state_mgr,
        db=db,
        ctx=ctx,
        step_index=1,
        tool_name="get_executive_overview",
        raw_args={
            "start_date": str(cur_period.start_date),
            "end_date": str(cur_period.end_date),
            "currency": request.currency,
        },
    )
    if not overview_res.ok:
        err_msg = overview_res.error_message or "Executive overview failed; cannot proceed with analysis."
        state_mgr.fail_step(1, err_msg)
        return state_mgr.mark_failed(err_msg)

    state_mgr.complete_step(1, overview_res.summary)

    # Handle empty dataset cleanly without hallucinating numbers
    if overview_res.data.get("has_data") is False:
        state_mgr.state.executive_summary = (
            f"لا توجد بيانات كافية للفترة {cur_period.start_date} إلى {cur_period.end_date} بالعملة {request.currency}."
        )
        state_mgr.add_warning("No posted financial data found for the selected period and currency.")
        for s in state_mgr.state.steps[1:]:
            s.status = "skipped"
        return state_mgr.mark_completed()

    # ------------------------------------------------------------------
    # PHASE A — STEP 2: Period Comparison, Expense Breakdown, Budget Variance & Waterfall
    # ------------------------------------------------------------------
    if state_mgr.is_cancelled():
        return state_mgr.mark_cancelled()

    state_mgr.start_step(2, plan_steps[1].title, plan_steps[1].rationale)
    period_args_base = {
        "period_a_start": str(prev_period.start_date),
        "period_a_end": str(prev_period.end_date),
        "period_b_start": str(cur_period.start_date),
        "period_b_end": str(cur_period.end_date),
        "currency": request.currency,
    }
    phase_a_calls: list[tuple[str, dict[str, Any]]] = [
        ("compare_periods", {**period_args_base, "metric_scope": "revenue"}),
        ("compare_periods", {**period_args_base, "metric_scope": "expenses"}),
        (
            "get_expense_breakdown",
            {"start_date": str(cur_period.start_date), "end_date": str(cur_period.end_date), "currency": request.currency},
        ),
        (
            "get_expense_breakdown",
            {"start_date": str(prev_period.start_date), "end_date": str(prev_period.end_date), "currency": request.currency},
        ),
        (
            "get_budget_variance",
            {"start_date": str(cur_period.start_date), "end_date": str(cur_period.end_date), "currency": request.currency},
        ),
        ("get_waterfall", period_args_base),
    ]
    for t_name, t_args in phase_a_calls:
        if state_mgr.is_cancelled():
            return state_mgr.mark_cancelled()
        _execute_and_record(
            registry=registry,
            state_mgr=state_mgr,
            db=db,
            ctx=ctx,
            step_index=2,
            tool_name=t_name,
            raw_args=t_args,
        )
    state_mgr.complete_step(2, "Completed period comparisons, expense breakdown, budget variance, and profit waterfall.")

    next_step_idx = 3

    # ------------------------------------------------------------------
    # PHASE A — STEP 3 (Optional): Decision Simulation
    # ------------------------------------------------------------------
    if request.decision is not None:
        if state_mgr.is_cancelled():
            return state_mgr.mark_cancelled()
        sim_step = next((s for s in plan_steps if s.step_index == next_step_idx), None)
        state_mgr.start_step(
            next_step_idx,
            sim_step.title if sim_step else "Simulate Decision",
            sim_step.rationale if sim_step else None,
        )
        _execute_and_record(
            registry=registry,
            state_mgr=state_mgr,
            db=db,
            ctx=ctx,
            step_index=next_step_idx,
            tool_name="simulate_change",
            raw_args={
                "category": request.decision.category,
                "change_pct": str(request.decision.change_pct),
                "start_date": str(cur_period.start_date),
                "end_date": str(cur_period.end_date),
                "currency": request.currency,
                "revenue_coefficient": "0.00",
            },
        )
        state_mgr.complete_step(next_step_idx, "Completed deterministic decision simulation.")
        next_step_idx += 1

    # ------------------------------------------------------------------
    # PHASE B — Bounded Local LLM Tool Loop & Synthesis
    # ------------------------------------------------------------------
    if state_mgr.is_cancelled():
        return state_mgr.mark_cancelled()

    synth_step_idx = next_step_idx
    synth_step = next((s for s in plan_steps if s.step_index == synth_step_idx), None)
    state_mgr.start_step(
        synth_step_idx,
        synth_step.title if synth_step else "Autonomous Investigation & Synthesis",
        synth_step.rationale if synth_step else None,
    )

    if use_local_ai and state_mgr.can_call_tool() and not state_mgr.is_timed_out():
        # Bounded loop: at most remaining tool budget (cap at 2 extra turns to preserve time for Boardroom)
        max_phase_b_turns = min(2, max(0, state_mgr.state.max_tool_calls - state_mgr.state.tool_call_count))
        for _turn in range(max_phase_b_turns):
            if state_mgr.is_cancelled():
                return state_mgr.mark_cancelled()
            if state_mgr.is_timed_out() or not state_mgr.can_call_tool():
                break

            prompt = build_phase_b_user_prompt(
                objective=request.objective,
                currency=request.currency,
                start_date=str(cur_period.start_date),
                end_date=str(cur_period.end_date),
                tool_calls=state_mgr.state.tool_calls,
                remaining_steps=max(0, state_mgr.state.max_steps - state_mgr.state.step_count),
                remaining_tools=max(0, state_mgr.state.max_tool_calls - state_mgr.state.tool_call_count),
            )
            try:
                envelope, _ms, model_name = invoke_local_llm_structured(
                    ai_service=local_ai,
                    db=db,
                    company_id=ctx.company.id,
                    system_prompt=SHARED_SYSTEM_PROMPT,
                    user_prompt=prompt,
                    response_model=AgentActionEnvelope,
                    timeout_seconds=settings.cfo_agent_llm_call_timeout_seconds,
                )
                state_mgr.state.model_name = model_name
            except ProtocolFallbackRequired as exc:
                if not request.allow_deterministic_fallback:
                    state_mgr.fail_step(synth_step_idx, str(exc))
                    return state_mgr.mark_failed(str(exc))
                state_mgr.state.execution_mode = "deterministic_fallback"
                use_local_ai = False
                state_mgr.add_warning(f"Local AI unavailable/invalid in Phase B ({exc}); switched to deterministic_fallback.")
                break

            if envelope.action == "call_tool":
                t_name = envelope.tool_name or ""
                if t_name not in TOOL_NAMES_SET:
                    state_mgr.add_warning(f"Rejected unregistered LLM tool request: '{t_name}'.")
                    break
                safe_args = dict(envelope.tool_args)
                safe_args.setdefault("currency", request.currency)
                _execute_and_record(
                    registry=registry,
                    state_mgr=state_mgr,
                    db=db,
                    ctx=ctx,
                    step_index=synth_step_idx,
                    tool_name=t_name,
                    raw_args=safe_args,
                )
            elif envelope.action == "abstain":
                missing_str = ", ".join(envelope.missing) if envelope.missing else "البيانات المطلوبة"
                state_mgr.add_warning(f"Model abstained due to missing data: {missing_str}")
                break
            else:
                # conclude
                break

    # Deterministic waterfall + evidence-backed findings & recommendations
    waterfall_items, _wf_eid = extract_waterfall_items(state_mgr.state.tool_calls)
    state_mgr.state.waterfall = waterfall_items
    findings, recommendations, exec_summary = synthesize_findings_and_recommendations(
        currency=request.currency,
        period=cur_period,
        previous_period=prev_period,
        tool_calls=state_mgr.state.tool_calls,
        waterfall=waterfall_items,
        decision=request.decision,
    )
    state_mgr.state.findings = findings
    state_mgr.state.recommendations = recommendations
    state_mgr.state.executive_summary = exec_summary
    state_mgr.complete_step(synth_step_idx, f"Synthesized {len(findings)} finding(s) and {len(recommendations)} recommendation(s).")

    # ------------------------------------------------------------------
    # STEP FINAL — Sequential Multi-Agent Boardroom + Pure-Code Verifier
    # ------------------------------------------------------------------
    if state_mgr.is_cancelled():
        return state_mgr.mark_cancelled()

    boardroom_step_idx = synth_step_idx + 1
    br_step = next((s for s in plan_steps if s.step_index == boardroom_step_idx), None)
    state_mgr.start_step(
        boardroom_step_idx,
        br_step.title if br_step else "Sequential Boardroom & Verification",
        br_step.rationale if br_step else None,
    )

    claims, memo, _events = run_boardroom(
        state_mgr=state_mgr,
        db=db,
        company_id=ctx.company.id,
        ai_service=local_ai,
        use_local_ai=use_local_ai,
        decision=request.decision,
        ignored_prompt_numbers=ignored_prompt_numbers,
        enable_round_2=False,  # Round 1 mandatory; Round 2 kept optional for 8 GB latency safety
    )
    state_mgr.state.agents = claims
    state_mgr.state.memo = memo
    state_mgr.state.insights = findings[:3]
    state_mgr.complete_step(
        boardroom_step_idx,
        f"Boardroom completed (consensus={memo.consensus_pct}%, verifier_events={len(state_mgr.state.verifier_events)}).",
    )

    if state_mgr.is_cancelled():
        return state_mgr.mark_cancelled()

    return state_mgr.mark_completed()
