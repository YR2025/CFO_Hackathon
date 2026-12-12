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
import json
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
    DecisionSpec,
    PeriodWindow,
    ProgressCallback,
    RunResult,
    ToolRegistryProtocol,
    ToolResult,
    VerifierEvent,
)
from app.services.cfo_agent.mock_tools import MockToolRegistry
from app.services.cfo_agent.facts import build_rendered_from_plain_text
from app.services.cfo_agent.language import LanguageCode, detect_language
from app.services.cfo_agent.planner import (
    build_phase_a_plan,
    classify_objective_intents,
    compute_previous_period,
    resolve_category_from_text,
)
from app.services.cfo_agent.prompts import build_phase_b_user_prompt, build_system_prompt
from app.services.cfo_agent.protocol import ProtocolFallbackRequired, invoke_local_llm_structured
from app.services.cfo_agent.state import RuntimeStateManager
from app.services.cfo_agent.synthesizer import (
    extract_waterfall_items,
    synthesize_findings_and_recommendations,
)
from app.services.cfo_agent.verifier import extract_numeric_claims, verify_text_against_evidence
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


def _pick_top_expense_increase_category(
    cur_exp_res: ToolResult | None,
    prev_exp_res: ToolResult | None,
    wf_res: ToolResult | None = None,
) -> str | None:
    """Derive the category with the largest expense increase strictly from real tool data."""
    if wf_res is not None and wf_res.ok:
        negatives: list[tuple[str, Decimal]] = []
        for item in wf_res.data.get("items") or []:
            if (
                isinstance(item, dict)
                and item.get("type") == "delta"
                and str(item.get("label", "")).lower() != "revenue"
            ):
                try:
                    val = Decimal(str(item.get("value", "0")))
                except Exception:
                    continue
                if val < Decimal("0"):
                    negatives.append((str(item["label"]), val))
        if negatives:
            negatives.sort(key=lambda pair: (pair[1], pair[0]))
            return negatives[0][0]

    if cur_exp_res is not None and cur_exp_res.ok:
        cur_map: dict[str, tuple[str, Decimal]] = {}
        for item in cur_exp_res.data.get("by_category") or []:
            if isinstance(item, dict) and item.get("name"):
                try:
                    cur_map[str(item["name"]).lower()] = (str(item["name"]), Decimal(str(item.get("amount", "0"))))
                except Exception:
                    continue

        prev_map: dict[str, Decimal] = {}
        if prev_exp_res is not None and prev_exp_res.ok:
            for item in prev_exp_res.data.get("by_category") or []:
                if isinstance(item, dict) and item.get("name"):
                    try:
                        prev_map[str(item["name"]).lower()] = Decimal(str(item.get("amount", "0")))
                    except Exception:
                        continue

        if prev_map:
            deltas: list[tuple[str, Decimal]] = []
            for k, (canon, cur_val) in cur_map.items():
                diff = cur_val - prev_map.get(k, Decimal("0"))
                if diff > Decimal("0"):
                    deltas.append((canon, diff))
            if deltas:
                deltas.sort(key=lambda pair: (-pair[1], pair[0]))
                return deltas[0][0]

        if cur_map:
            top_cat = max(cur_map.values(), key=lambda pair: pair[1])
            return top_cat[0]

    return None


def _collect_available_categories(
    cur_exp_res: ToolResult | None,
    dim_res: ToolResult | None = None,
) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()

    def _add(val: Any) -> None:
        cleaned = str(val or "").strip()
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            names.append(cleaned)

    if cur_exp_res is not None and cur_exp_res.ok:
        for key in ("by_category", "by_department"):
            for item in cur_exp_res.data.get(key) or []:
                if isinstance(item, dict):
                    _add(item.get("name"))
    if dim_res is not None and dim_res.ok:
        for key in ("expense_categories", "departments", "categories"):
            for item in dim_res.data.get(key) or []:
                _add(item)
    return names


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

    cur_period = PeriodWindow(start_date=request.start_date, end_date=request.end_date)
    prev_period = compute_previous_period(cur_period)
    intent = classify_objective_intents(request)
    response_lang: LanguageCode = detect_language(request.objective)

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
    plan_steps = build_phase_a_plan(request, prev_period, intent)
    state_mgr.register_plan(plan_steps)

    executed_signatures: dict[tuple[str, str], ToolResult] = {}

    def _call_once(step_idx: int, t_name: str, t_args: dict[str, Any]) -> ToolResult:
        sig = (t_name, json.dumps(t_args, sort_keys=True, default=str))
        if sig in executed_signatures:
            return executed_signatures[sig]
        res = _execute_and_record(
            registry=registry,
            state_mgr=state_mgr,
            db=db,
            ctx=ctx,
            step_index=step_idx,
            tool_name=t_name,
            raw_args=t_args,
        )
        executed_signatures[sig] = res
        return res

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
            state_mgr.state.fallback_reason = "disabled"
            state_mgr.add_warning("Local AI is disabled; executed in deterministic_fallback mode.")
    except Exception as exc:
        state_mgr.state.execution_mode = "deterministic_fallback"
        state_mgr.state.fallback_reason = "ollama_unavailable"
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
    overview_res = _call_once(
        1,
        "get_executive_overview",
        {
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
            if response_lang == "ar"
            else f"Insufficient posted financial data for {cur_period.start_date} to {cur_period.end_date} in {request.currency}."
        )
        state_mgr.add_warning("No posted financial data found for the selected period and currency.")
        for s in state_mgr.state.steps[1:]:
            s.status = "skipped"
        return state_mgr.mark_completed()

    # ------------------------------------------------------------------
    # PHASE A — STEP 2: Intent-Aligned Deterministic Investigation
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
    cur_period_args = {
        "start_date": str(cur_period.start_date),
        "end_date": str(cur_period.end_date),
        "currency": request.currency,
    }
    prev_period_args = {
        "start_date": str(prev_period.start_date),
        "end_date": str(prev_period.end_date),
        "currency": request.currency,
    }

    cur_exp_res: ToolResult | None = None
    prev_exp_res: ToolResult | None = None
    wf_res: ToolResult | None = None

    has_specialized_intent = any(
        (
            intent.wants_cash_flow,
            intent.wants_budget,
            intent.wants_forecast,
            intent.wants_risk,
            intent.wants_scenario,
            intent.wants_transactions,
            intent.wants_expense_comparison,
            intent.wants_pnl,
        )
    )

    # A. Cash Flow + P&L investigation
    if intent.wants_cash_flow:
        if state_mgr.is_cancelled():
            return state_mgr.mark_cancelled()
        _call_once(2, "get_pnl_summary", cur_period_args)
        if state_mgr.is_cancelled():
            return state_mgr.mark_cancelled()
        _call_once(2, "get_cash_flow_analysis", cur_period_args)
        q_lower = request.objective.lower()
        if any(tok in q_lower for tok in ("increasing", "decreasing", "growing", "drop", "change", "ارتفاع", "انخفاض")):
            if state_mgr.is_cancelled():
                return state_mgr.mark_cancelled()
            _call_once(2, "compare_periods", {**period_args_base, "metric_scope": "profit"})
    elif intent.wants_pnl:
        if state_mgr.is_cancelled():
            return state_mgr.mark_cancelled()
        _call_once(2, "get_pnl_summary", cur_period_args)

    # B. Budget Variance investigation
    if intent.wants_budget:
        if state_mgr.is_cancelled():
            return state_mgr.mark_cancelled()
        _call_once(2, "get_budget_variance", cur_period_args)

    # C. Forecast & Risk investigation (multi-month history ending at cur_period.end_date)
    if intent.wants_forecast:
        if state_mgr.is_cancelled():
            return state_mgr.mark_cancelled()
        _call_once(
            2,
            "forecast",
            {
                "metric": intent.forecast_metric,
                "horizon": intent.forecast_horizon,
                "end_date": str(cur_period.end_date),
                "currency": request.currency,
            },
        )
    if intent.wants_risk:
        if state_mgr.is_cancelled():
            return state_mgr.mark_cancelled()
        _call_once(
            2,
            "monte_carlo",
            {
                "end_date": str(cur_period.end_date),
                "currency": request.currency,
                "n": 5000,
                "seed": 42,
            },
        )

    # D. Expense Comparison / Profit Drop diagnostic investigation
    if intent.wants_expense_comparison:
        if state_mgr.is_cancelled():
            return state_mgr.mark_cancelled()
        cur_exp_res = _call_once(2, "get_expense_breakdown", cur_period_args)
        if state_mgr.is_cancelled():
            return state_mgr.mark_cancelled()
        prev_exp_res = _call_once(2, "get_expense_breakdown", prev_period_args)
        if state_mgr.is_cancelled():
            return state_mgr.mark_cancelled()
        _call_once(2, "compare_periods", {**period_args_base, "metric_scope": "expenses"})
        if state_mgr.is_cancelled():
            return state_mgr.mark_cancelled()
        wf_res = _call_once(2, "get_waterfall", period_args_base)

        q_lower = request.objective.lower()
        if any(k in q_lower for k in ("revenue", "profit", "growing faster", "drop", "declined", "ربح", "إيراد")):
            if state_mgr.is_cancelled():
                return state_mgr.mark_cancelled()
            _call_once(2, "compare_periods", {**period_args_base, "metric_scope": "revenue"})
            if state_mgr.is_cancelled():
                return state_mgr.mark_cancelled()
            _call_once(2, "get_budget_variance", cur_period_args)
        else:
            top_inc_cat = _pick_top_expense_increase_category(cur_exp_res, prev_exp_res, wf_res)
            if top_inc_cat is not None and not state_mgr.is_cancelled():
                _call_once(2, "compare_periods", {**period_args_base, "metric_scope": top_inc_cat})

    # E. Unusual Expense / Transaction Search drill-down
    if intent.wants_transactions:
        if cur_exp_res is None:
            if state_mgr.is_cancelled():
                return state_mgr.mark_cancelled()
            cur_exp_res = _call_once(2, "get_expense_breakdown", cur_period_args)
        if prev_exp_res is None:
            if state_mgr.is_cancelled():
                return state_mgr.mark_cancelled()
            prev_exp_res = _call_once(2, "get_expense_breakdown", prev_period_args)
        if wf_res is None:
            if state_mgr.is_cancelled():
                return state_mgr.mark_cancelled()
            wf_res = _call_once(2, "get_waterfall", period_args_base)

        avail_cats = _collect_available_categories(cur_exp_res)
        target_tx_cat = resolve_category_from_text(request.objective, avail_cats)
        if target_tx_cat is None:
            target_tx_cat = _pick_top_expense_increase_category(cur_exp_res, prev_exp_res, wf_res)

        if target_tx_cat is not None and not state_mgr.is_cancelled():
            _call_once(
                2,
                "spc_check",
                {
                    "category": target_tx_cat,
                    "end_date": str(cur_period.end_date),
                    "currency": request.currency,
                },
            )
            if state_mgr.is_cancelled():
                return state_mgr.mark_cancelled()
            _call_once(
                2,
                "search_transactions",
                {
                    "start_date": str(cur_period.start_date),
                    "end_date": str(cur_period.end_date),
                    "currency": request.currency,
                    "type": "expense",
                    "category": target_tx_cat,
                    "sort_by": "amount",
                    "sort_dir": "desc",
                    "page_size": 10,
                },
            )
        elif not state_mgr.is_cancelled():
            _call_once(
                2,
                "search_transactions",
                {
                    "start_date": str(cur_period.start_date),
                    "end_date": str(cur_period.end_date),
                    "currency": request.currency,
                    "type": "expense",
                    "sort_by": "amount",
                    "sort_dir": "desc",
                    "page_size": 10,
                },
            )

    # F. Context tools for structured decisions (Boardroom needs revenue delta, budget variance, waterfall)
    if intent.wants_scenario and request.decision is not None:
        if not state_mgr.is_cancelled():
            _call_once(2, "compare_periods", {**period_args_base, "metric_scope": "revenue"})
        if not state_mgr.is_cancelled():
            _call_once(2, "get_budget_variance", cur_period_args)
        if not state_mgr.is_cancelled():
            wf_res = _call_once(2, "get_waterfall", period_args_base)

    # G. General executive overview / default diagnostic baseline when no specialized intent matched
    if not has_specialized_intent:
        for t_name, t_args in (
            ("compare_periods", {**period_args_base, "metric_scope": "revenue"}),
            ("compare_periods", {**period_args_base, "metric_scope": "expenses"}),
            ("get_expense_breakdown", cur_period_args),
            ("get_expense_breakdown", prev_period_args),
            ("get_budget_variance", cur_period_args),
            ("get_waterfall", period_args_base),
        ):
            if state_mgr.is_cancelled():
                return state_mgr.mark_cancelled()
            _call_once(2, t_name, t_args)

    state_mgr.complete_step(2, f"Completed targeted investigation for intents: {', '.join(intent.intents)}.")

    next_step_idx = 3
    effective_decision: DecisionSpec | None = request.decision
    scenario_clarification_needed = False

    # ------------------------------------------------------------------
    # PHASE A — STEP 3 (Optional): Scenario / What-If / Decision Simulation
    # ------------------------------------------------------------------
    if intent.wants_scenario:
        if state_mgr.is_cancelled():
            return state_mgr.mark_cancelled()
        sim_step = next((s for s in plan_steps if s.step_index == next_step_idx), None)
        state_mgr.start_step(
            next_step_idx,
            sim_step.title if sim_step else "Scenario & Decision Simulation",
            sim_step.rationale if sim_step else None,
        )

        if request.decision is not None:
            _call_once(
                next_step_idx,
                "simulate_change",
                {
                    "category": request.decision.category,
                    "change_pct": str(request.decision.change_pct),
                    "start_date": str(cur_period.start_date),
                    "end_date": str(cur_period.end_date),
                    "currency": request.currency,
                    "revenue_coefficient": "0.00",
                },
            )
            state_mgr.complete_step(next_step_idx, "Completed deterministic decision simulation.")
        else:
            # Resolve category dynamically from actual company data — never assume Marketing!
            if cur_exp_res is None:
                cur_exp_res = _call_once(next_step_idx, "get_expense_breakdown", cur_period_args)
            avail_cats = _collect_available_categories(cur_exp_res)
            matched_cat = resolve_category_from_text(request.objective, avail_cats)

            if matched_cat is not None and intent.scenario_change_pct is not None:
                sim_pct = intent.scenario_change_pct
                _call_once(
                    next_step_idx,
                    "simulate_change",
                    {
                        "category": matched_cat,
                        "change_pct": str(sim_pct),
                        "start_date": str(cur_period.start_date),
                        "end_date": str(cur_period.end_date),
                        "currency": request.currency,
                        "revenue_coefficient": "0.00",
                    },
                )
                if Decimal("-100") <= sim_pct <= Decimal("100"):
                    effective_decision = DecisionSpec(category=matched_cat, change_pct=sim_pct)

                # When natural-language what-if asks about Marketing or Salaries, also run multi-lever what_if
                if intent.explicit_what_if and matched_cat.lower() in ("marketing", "salaries"):
                    wi_args: dict[str, Any] = {
                        "start_date": str(cur_period.start_date),
                        "end_date": str(cur_period.end_date),
                        "currency": request.currency,
                        "revenue_coefficient": "1.6",
                    }
                    if matched_cat.lower() == "marketing":
                        wi_args["marketing_change_pct"] = str(sim_pct)
                    else:
                        wi_args["salaries_change_pct"] = str(sim_pct)
                    _call_once(next_step_idx, "what_if", wi_args)

                state_mgr.complete_step(
                    next_step_idx,
                    f"Completed scenario simulation for {matched_cat} ({sim_pct}%).",
                )
            else:
                # Generic scenario without a target category: run general sensitivity, NEVER invent Marketing
                scenario_clarification_needed = True
                state_mgr.add_warning(
                    "Scenario question did not specify a target expense category; ran general sensitivity analysis instead of assuming a category."
                )
                _call_once(next_step_idx, "sensitivity", cur_period_args)
                state_mgr.complete_step(
                    next_step_idx,
                    "Ran general sensitivity analysis because no specific category was named.",
                )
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

    phase_b_conclude: AgentActionEnvelope | None = None
    if use_local_ai and state_mgr.can_call_tool() and not state_mgr.is_timed_out():
        # Bounded loop: at most remaining tool budget (cap at 2 extra turns to preserve time for Boardroom)
        max_phase_b_turns = min(2, max(0, state_mgr.state.max_tool_calls - state_mgr.state.tool_call_count))
        for _turn in range(max_phase_b_turns):
            if state_mgr.is_cancelled():
                return state_mgr.mark_cancelled()
            if state_mgr.is_timed_out() or not state_mgr.can_call_tool():
                break
            remaining_sec = settings.cfo_agent_run_timeout_seconds - (state_mgr.elapsed_ms() / 1000.0)
            if remaining_sec < settings.cfo_agent_llm_call_timeout_seconds:
                state_mgr.state.execution_mode = "deterministic_fallback"
                state_mgr.state.fallback_reason = "time_budget"
                use_local_ai = False
                state_mgr.add_warning(
                    "Remaining run time budget is below llm_call_timeout_seconds; completing deterministically."
                )
                break

            prompt = build_phase_b_user_prompt(
                objective=request.objective,
                currency=request.currency,
                start_date=str(cur_period.start_date),
                end_date=str(cur_period.end_date),
                tool_calls=state_mgr.state.tool_calls,
                remaining_steps=max(0, state_mgr.state.max_steps - state_mgr.state.step_count),
                remaining_tools=max(0, state_mgr.state.max_tool_calls - state_mgr.state.tool_call_count),
                language=response_lang,
            )
            try:
                if state_mgr.state.llm_call_count >= settings.cfo_agent_max_llm_calls:
                    state_mgr.state.execution_mode = "deterministic_fallback"
                    state_mgr.state.fallback_reason = "time_budget"
                    use_local_ai = False
                    break
                state_mgr.state.llm_call_count += 1
                envelope, _ms, model_name = invoke_local_llm_structured(
                    ai_service=local_ai,
                    db=db,
                    company_id=ctx.company.id,
                    system_prompt=build_system_prompt(response_lang),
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
                exc_low = str(exc).lower()
                if "timeout" in exc_low or "timed out" in exc_low:
                    state_mgr.state.fallback_reason = "timeout"
                elif "busy" in exc_low:
                    state_mgr.state.fallback_reason = "busy"
                elif "invalid" in exc_low or "json" in exc_low or "schema" in exc_low:
                    state_mgr.state.fallback_reason = "invalid_output"
                else:
                    state_mgr.state.fallback_reason = "ollama_unavailable"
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
                _call_once(synth_step_idx, t_name, safe_args)
            elif envelope.action == "abstain":
                missing_default = "البيانات المطلوبة" if response_lang == "ar" else "required data"
                missing_str = ", ".join(envelope.missing) if envelope.missing else missing_default
                state_mgr.add_warning(f"Model abstained due to missing data: {missing_str}")
                break
            else:
                phase_b_conclude = envelope
                break

    # Deterministic waterfall + optional get_change_drivers drill-down (v1.2 AI-08)
    waterfall_items, _wf_eid = extract_waterfall_items(state_mgr.state.tool_calls)
    top_neg_cat = _pick_top_expense_increase_category(cur_exp_res, prev_exp_res, wf_res)
    if top_neg_cat and state_mgr.can_call_tool() and not state_mgr.is_cancelled():
        _call_once(
            2,
            "get_change_drivers",
            {
                **period_args_base,
                "metric": "expenses",
                "category": top_neg_cat,
                "group_by": "vendor",
                "top_n": 5,
            },
        )
    if effective_decision is not None and state_mgr.can_call_tool() and not state_mgr.is_cancelled():
        _call_once(
            2,
            "estimate_marketing_response",
            {
                "category": effective_decision.category,
                "months_back": 12,
                "end_date": str(cur_period.end_date),
                "currency": request.currency,
            },
        )
    state_mgr.state.waterfall = waterfall_items
    findings, recommendations, exec_summary = synthesize_findings_and_recommendations(
        currency=request.currency,
        period=cur_period,
        previous_period=prev_period,
        tool_calls=state_mgr.state.tool_calls,
        waterfall=waterfall_items,
        decision=effective_decision,
        scenario_clarification_needed=scenario_clarification_needed,
        language=response_lang,
    )

    # Incorporate verified Phase B LLM `conclude` outputs instead of discarding them
    if phase_b_conclude is not None:
        all_ok_eids = [tc.evidence_id for tc in state_mgr.state.tool_calls if tc.ok]
        if phase_b_conclude.executive_summary and phase_b_conclude.executive_summary.strip():
            llm_summary = phase_b_conclude.executive_summary.strip()
            ok_sum, sum_errs = verify_text_against_evidence(
                text=llm_summary,
                evidence_ids=all_ok_eids,
                evidence_map=state_mgr.evidence_map,
                ignored_numbers=ignored_prompt_numbers,
            )
            if ok_sum:
                if llm_summary not in exec_summary:
                    exec_summary = f"{llm_summary} | {exec_summary}"
            else:
                state_mgr.state.verifier_events.append(
                    VerifierEvent(
                        role="phase_b",
                        original_text=llm_summary,
                        errors=sum_errs,
                        replaced_with=exec_summary,
                    )
                )

        existing_finding_keys = {(f.category.lower(), f.title.lower()) for f in findings}
        for llm_f in phase_b_conclude.findings:
            cited = [eid for eid in llm_f.evidence_ids if eid in state_mgr.evidence_map]
            if not cited:
                state_mgr.state.verifier_events.append(
                    VerifierEvent(
                        role="phase_b",
                        original_text=llm_f.detail,
                        errors=["Phase B finding cited no valid evidence_ids."],
                        replaced_with="DROPPED",
                    )
                )
                continue
            ok_f, f_errs = verify_text_against_evidence(
                text=llm_f.detail,
                evidence_ids=cited,
                evidence_map=state_mgr.evidence_map,
                ignored_numbers=ignored_prompt_numbers,
            )
            if ok_f:
                key = (llm_f.category.lower(), llm_f.title.lower())
                if key not in existing_finding_keys:
                    findings.append(llm_f.model_copy(update={"evidence_ids": cited}))
                    existing_finding_keys.add(key)
            else:
                state_mgr.state.verifier_events.append(
                    VerifierEvent(
                        role="phase_b",
                        original_text=llm_f.detail,
                        errors=f_errs,
                        replaced_with="DROPPED",
                    )
                )

        existing_rec_keys = {(r.action_type.lower(), r.title.lower()) for r in recommendations}
        for llm_r in phase_b_conclude.recommendations:
            rec_key = (llm_r.action_type.lower(), llm_r.title.lower())
            if rec_key not in existing_rec_keys:
                safe_idx = (
                    llm_r.finding_index
                    if llm_r.finding_index is not None and 0 <= llm_r.finding_index < len(findings)
                    else None
                )
                recommendations.append(
                    llm_r.model_copy(update={"requires_approval": True, "finding_index": safe_idx})
                )
                existing_rec_keys.add(rec_key)

    # Attach RenderedText spans & fact_keys to findings and recommendations (v1.2 FE-02)
    findings = [
        f.model_copy(
            update={
                "detail_rendered": build_rendered_from_plain_text(f.detail, state_mgr.state.facts),
                "fact_keys": list(
                    dict.fromkeys(
                        sp.fact_key
                        for sp in build_rendered_from_plain_text(f.detail, state_mgr.state.facts).spans
                    )
                ),
            }
        )
        for f in findings
    ]
    recommendations = [
        r.model_copy(
            update={
                "rationale_rendered": build_rendered_from_plain_text(r.rationale, state_mgr.state.facts),
                "fact_keys": list(
                    dict.fromkeys(
                        sp.fact_key
                        for sp in build_rendered_from_plain_text(r.rationale, state_mgr.state.facts).spans
                    )
                ),
            }
        )
        for r in recommendations
    ]

    state_mgr.state.findings = findings
    state_mgr.state.recommendations = recommendations
    state_mgr.state.executive_summary = exec_summary
    state_mgr.complete_step(synth_step_idx, f"Synthesized {len(findings)} finding(s) and {len(recommendations)} recommendation(s).")

    # Benchmark single_agent mode (AI-08): skip Boardroom & return directly
    if request.mode == "single_agent":
        state_mgr.state.insights = findings[:3]
        return state_mgr.mark_completed()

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
        decision=effective_decision,
        ignored_prompt_numbers=ignored_prompt_numbers,
        enable_round_2=(settings.cfo_agent_boardroom_llm_rounds >= 2),
        language=response_lang,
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
