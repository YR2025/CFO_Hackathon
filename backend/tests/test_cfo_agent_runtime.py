"""
P5 End-to-End Real Integration Suite: P1 Runtime + P2 ToolRegistry (`test_cfo_agent_runtime.py`).

Tests the ACTUAL merged P1 Agent Runtime executing against P2's real ToolRegistry
and real SQLAlchemy ledger data (NO MockToolRegistry).

Covers Scenarios A through H, Boardroom sequential execution, pure-code Verifier,
demo_plant_wrong_number gating, Ollama unavailable fallback, runtime limits,
cancellation, Chat, and Proactive Insights.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.core.config import get_settings
from app.models import Account, CashFlowEntry, LocalAIConfig, Transaction
from app.services.cfo_agent.chat import _TOOL_CACHE, answer_chat
from app.services.cfo_agent.contracts import (
    CFOAgentRunCreateRequest,
    DecisionSpec,
    PeriodWindow,
)
from app.services.cfo_agent.insights import build_insights
from app.services.cfo_agent.planner import compute_previous_period
from app.services.cfo_agent.runtime import resolve_tool_registry, run_agent
from app.services.cfo_agent.tool_registry import ToolRegistry
from app.services.cfo_agent.verifier import extract_numeric_claims, verify_text_against_evidence
from app.services.local_ai.provider import LocalAIInvalidOutputError, LocalAIUnavailableError
from app.services.local_ai.schemas import LocalAIConfigResponse
from tests.cfo_agent_fixtures import make_tenant_context, seed_delta_company
from tests.conftest import create_user_and_company


class _ScriptedLocalAIService:
    """Deterministic fake LocalAIService for testing Phase B & Boardroom LLM code paths without network."""

    def __init__(self, responses: list[dict[str, Any] | Exception], *, enabled: bool = True, model_name: str = "qwen2.5:1.5b") -> None:
        self._responses = list(responses)
        self._enabled = enabled
        self._model_name = model_name
        self.calls: list[dict[str, Any]] = []

    def get_effective_config(self, db: Any, company_id: Any) -> LocalAIConfigResponse:
        return LocalAIConfigResponse(
            deployment_mode="local_only",
            enabled=self._enabled,
            required_on_startup=False,
            provider="ollama",
            base_url="http://127.0.0.1:11434",
            model_name=self._model_name,
            timeout_seconds=10,
            max_concurrency=1,
            num_ctx=2048,
            num_predict=512,
            keep_alive="2m",
            max_sample_rows=5,
            allow_private_lan=True,
            notes="test stub",
            recommended_profiles=[],
            provisioning_instructions=[],
            offline_import_instructions=[],
        )

    def generate_structured_json(self, **kwargs: Any) -> tuple[dict[str, Any], int, str]:
        self.calls.append(kwargs)
        if not self._responses:
            raise LocalAIUnavailableError("No more scripted responses")
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item, 12, self._model_name


def _assert_real_registry_used() -> None:
    reg = resolve_tool_registry()
    assert isinstance(reg, ToolRegistry)
    assert len(reg.names) == 23


def test_scenario_a_executive_financial_overview_e2e(db_session: Session):
    """Scenario A: Executive Financial Overview through real P1 Runtime + P2 ToolRegistry."""
    _assert_real_registry_used()
    _user, _company, ctx = seed_delta_company(db_session)

    progress_events: list[dict[str, Any]] = []
    req = CFOAgentRunCreateRequest(
        objective="Give me a complete overview of the company's financial performance.",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
        currency="EGP",
    )
    res = run_agent(db_session, ctx, req, on_progress=progress_events.append)

    assert res.status == "completed"
    assert res.currency == "EGP"
    assert res.period == PeriodWindow(start_date=date(2026, 12, 1), end_date=date(2026, 12, 31))
    assert res.previous_period == PeriodWindow(start_date=date(2026, 11, 1), end_date=date(2026, 11, 30))

    # Real get_executive_overview executed and preserved actual Delta numbers
    ov_tc = next(tc for tc in res.tool_calls if tc.tool_name == "get_executive_overview")
    assert ov_tc.ok is True
    assert ov_tc.evidence_id == "E1"
    assert ov_tc.output_payload["total_revenue"] == "1205000.00"
    assert ov_tc.output_payload["total_expenses"] == "906000.00"
    assert ov_tc.output_payload["net_profit"] == "299000.00"
    assert len(ov_tc.evidence) >= 1

    # Executive summary cites actual tool figures & evidence ID
    assert "1,205,000.00" in res.executive_summary
    assert "906,000.00" in res.executive_summary
    assert "299,000.00" in res.executive_summary
    assert "[E1]" in res.executive_summary
    assert any(ev["event_type"] == "run_completed" for ev in progress_events)


def test_scenario_b_expense_growth_investigation_e2e(db_session: Session):
    """Scenario B: 'Why are expenses growing faster than revenue?' with real Waterfall & evidence."""
    _user, _company, ctx = seed_delta_company(db_session)

    req = CFOAgentRunCreateRequest(
        objective="Why are expenses growing faster than revenue?",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
        currency="EGP",
    )
    res = run_agent(db_session, ctx, req)

    assert res.status == "completed"
    tool_names_called = [tc.tool_name for tc in res.tool_calls]
    assert "get_executive_overview" in tool_names_called
    assert "compare_periods" in tool_names_called
    assert "get_expense_breakdown" in tool_names_called
    assert "get_budget_variance" in tool_names_called
    assert "get_waterfall" in tool_names_called
    assert all(tc.ok for tc in res.tool_calls)

    # Waterfall extracted cleanly and reconciles 353,000 -> 299,000
    assert len(res.waterfall) == 8
    wf_map = {it.label: it.value for it in res.waterfall}
    assert wf_map["Previous Profit"] == "353000.00"
    assert wf_map["Revenue"] == "35000.00"
    assert wf_map["Marketing"] == "-61000.00"
    assert wf_map["Current Profit"] == "299000.00"

    # Findings identify Marketing as #1 negative contributor with supporting evidence IDs
    assert len(res.findings) >= 3
    assert res.findings[0].category == "Marketing"
    assert res.findings[0].severity == "high"
    assert "-61,000.00" in res.findings[0].detail
    assert len(res.findings[0].evidence_ids) >= 1

    # Recommendations are linked to verified findings & require human approval
    assert len(res.recommendations) >= 2
    assert res.recommendations[0].requires_approval is True
    assert res.recommendations[0].finding_index == 0
    assert res.recommendations[0].proposed_payload["category"] == "Marketing"


def test_scenario_c_budget_variance_investigation_e2e(db_session: Session):
    """Scenario C: 'Which departments or categories are exceeding their budgets?'"""
    _user, _company, ctx = seed_delta_company(db_session)

    req = CFOAgentRunCreateRequest(
        objective="Which departments or categories are exceeding their budgets?",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
        currency="EGP",
    )
    res = run_agent(db_session, ctx, req)

    assert res.status == "completed"
    bva_tc = next(tc for tc in res.tool_calls if tc.tool_name == "get_budget_variance")
    assert bva_tc.ok is True
    assert bva_tc.output_payload["expense_variance"] == "81000.00"

    # Findings distinguish actual vs budget and cite budget variance evidence ID
    mkt_finding = next(f for f in res.findings if f.category == "Marketing")
    assert bva_tc.evidence_id in mkt_finding.evidence_ids
    assert "214,000.00" in mkt_finding.detail
    assert "155,000.00" in mkt_finding.detail
    assert "59,000.00" in mkt_finding.detail
    assert "81,000.00" in res.executive_summary


def test_scenario_d_cash_flow_investigation_phase_b_and_offline_gap(db_session: Session):
    """
    Scenario D: 'Why is the company running out of cash despite making a profit?'
    Tests:
    1. With Phase B LLM requesting `get_cash_flow_analysis`: real P2 tool executes,
       collects cash vs accrual evidence (net_profit=+400k, net_cash_flow=-150k).
    2. Documents Audit Finding #1: in offline fallback mode, Phase A does not call
       `get_cash_flow_analysis` and synthesizer does not synthesize cash-flow findings.
    """
    user, company, _ = create_user_and_company(db_session, "cash-rt@qa.local", "Cash Flow Co", "EGP")
    ctx = make_tenant_context(db_session, user, company)
    cash_acc = Account(
        company_id=company.id, code="1010", name="Bank EGP",
        account_type="asset", sub_type="cash", currency="EGP", opening_balance=Decimal("100000.00"),
    )
    db_session.add(cash_acc)
    db_session.flush()
    db_session.add(Transaction(
        company_id=company.id, transaction_date=date(2026, 12, 5), type="revenue",
        description="Unpaid enterprise invoice", amount=Decimal("600000.00"),
        outstanding_amount=Decimal("600000.00"), currency="EGP", status="posted", payment_status="unpaid",
    ))
    db_session.add(Transaction(
        company_id=company.id, transaction_date=date(2026, 12, 10), type="expense",
        description="Paid operating costs", amount=Decimal("200000.00"),
        outstanding_amount=Decimal("0.00"), currency="EGP", status="posted", payment_status="paid",
    ))
    db_session.add(CashFlowEntry(
        company_id=company.id, account_id=cash_acc.id, entry_date=date(2026, 12, 12),
        direction="inflow", amount=Decimal("50000.00"), currency="EGP",
        category="operating", description="Partial collection", status="posted",
    ))
    db_session.add(CashFlowEntry(
        company_id=company.id, account_id=cash_acc.id, entry_date=date(2026, 12, 15),
        direction="outflow", amount=Decimal("200000.00"), currency="EGP",
        category="operating", description="Vendor payout", status="posted",
    ))
    db_session.commit()

    req = CFOAgentRunCreateRequest(
        objective="Why is the company running out of cash despite making a profit?",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
        currency="EGP",
    )

    # 1. Phase B LLM selects get_cash_flow_analysis -> real P2 tool executes via ToolRegistry
    stub_ai = _ScriptedLocalAIService([
        {
            "action": "call_tool",
            "reasoning": "Inspect actual cash inflows/outflows vs accrual profit",
            "tool_name": "get_cash_flow_analysis",
            "tool_args": {"start_date": "2026-12-01", "end_date": "2026-12-31", "currency": "EGP"},
        },
        {"action": "conclude", "executive_summary": "Cash flow differs from accrual profit."},
        # Boardroom fallback after responses exhausted
    ])
    res_llm = run_agent(db_session, ctx, req, ai_service=stub_ai)
    assert res_llm.status == "completed"
    cf_tc = next((tc for tc in res_llm.tool_calls if tc.tool_name == "get_cash_flow_analysis"), None)
    assert cf_tc is not None and cf_tc.ok is True
    assert cf_tc.output_payload["net_cash_flow"] == "-150000.00"
    assert cf_tc.output_payload["recognized_revenue_in_period"] == "600000.00"

    # 2. Offline deterministic fallback — DEFECT-02 fixed: calls P&L + cash_flow and synthesizes findings
    res_offline = run_agent(db_session, ctx, req)
    assert res_offline.status == "completed"
    assert res_offline.execution_mode == "deterministic_fallback"
    offline_cf = next((tc for tc in res_offline.tool_calls if tc.tool_name == "get_cash_flow_analysis"), None)
    offline_pnl = next((tc for tc in res_offline.tool_calls if tc.tool_name == "get_pnl_summary"), None)
    assert offline_cf is not None and offline_cf.ok is True
    assert offline_pnl is not None and offline_pnl.ok is True
    assert any(f.category == "cash_flow" for f in res_offline.findings)
    assert "-150,000.00" in res_offline.executive_summary


def test_scenario_e_forecast_and_risk_phase_b_e2e(db_session: Session):
    """Scenario E: 'Forecast the next three periods and identify potential financial risks.'"""
    _user, _company, ctx = seed_delta_company(db_session)
    req = CFOAgentRunCreateRequest(
        objective="Forecast the next three periods and identify potential financial risks.",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
        currency="EGP",
    )
    stub_ai = _ScriptedLocalAIService([
        {
            "action": "call_tool",
            "reasoning": "Forecast revenue for next 3 periods using Holt linear trend",
            "tool_name": "forecast",
            "tool_args": {
                "metric": "revenue",
                "horizon": 3,
                "start_date": "2026-01-01",
                "end_date": "2026-12-31",
                "currency": "EGP",
            },
        },
        {
            "action": "call_tool",
            "reasoning": "Quantify profit downside risk with Monte Carlo",
            "tool_name": "monte_carlo",
            "tool_args": {
                "start_date": "2026-01-01",
                "end_date": "2026-12-31",
                "currency": "EGP",
                "n": 5000,
                "seed": 42,
            },
        },
    ])
    res = run_agent(db_session, ctx, req, ai_service=stub_ai)
    assert res.status == "completed"
    fc_tc = next((tc for tc in res.tool_calls if tc.tool_name == "forecast"), None)
    mc_tc = next((tc for tc in res.tool_calls if tc.tool_name == "monte_carlo"), None)
    assert fc_tc is not None and fc_tc.ok is True
    assert fc_tc.output_payload["result_type"] == "estimated"
    assert len(fc_tc.output_payload["forecasts"]) == 3
    assert any("ESTIMATED" in w for w in fc_tc.warnings)
    assert mc_tc is not None and mc_tc.ok is True
    assert mc_tc.output_payload["result_type"] == "simulated"
    assert any("SIMULATED" in w for w in mc_tc.warnings)


def test_scenario_f_simulation_structured_decision_e2e(db_session: Session):
    """Scenario F: 'What happens if we reduce marketing expenses by 15%?' with structured decision."""
    _user, _company, ctx = seed_delta_company(db_session)
    req = CFOAgentRunCreateRequest(
        objective="What happens if we reduce marketing expenses by 15%?",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
        currency="EGP",
        decision=DecisionSpec(category="Marketing", change_pct=Decimal("-15")),
    )
    res = run_agent(db_session, ctx, req)

    assert res.status == "completed"
    sim_tc = next((tc for tc in res.tool_calls if tc.tool_name == "simulate_change"), None)
    assert sim_tc is not None and sim_tc.ok is True
    assert sim_tc.output_payload["result_type"] == "simulated"
    assert sim_tc.output_payload["direct_savings"] == "32100.00"
    assert sim_tc.output_payload["projected_profit"] == "331100.00"
    assert any("SIMULATED" in w for w in res.warnings)

    # Simulation finding and export_audit_pack recommendation exist
    sim_finding = next(f for f in res.findings if f.severity == "info" and f.category == "Marketing")
    assert "32,100.00" in sim_finding.detail
    assert "331,100.00" in sim_finding.detail
    assert "revenue_coefficient" in sim_finding.detail
    assert any(r.action_type == "export_audit_pack" for r in res.recommendations)

    # Boardroom memo exposes explicit revenue_coefficient assumption
    assert res.memo is not None
    assert any("revenue_coefficient" in a for a in res.memo.assumptions)


def test_scenario_g_boardroom_sequential_and_verifier_demo_mode(db_session: Session, monkeypatch: pytest.MonkeyPatch):
    """
    Scenario G: Verify sequential Boardroom roles, evidence grounding, consensus_pct,
    and demo_plant_wrong_number gating (active ONLY when cfo_agent_demo_mode=True).
    """
    _user, _company, ctx = seed_delta_company(db_session)
    settings = get_settings()

    req = CFOAgentRunCreateRequest(
        objective="Should we cut Marketing by 15%?",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
        currency="EGP",
        decision=DecisionSpec(category="Marketing", change_pct=Decimal("-15")),
        demo_plant_wrong_number=True,
    )

    # 1. With cfo_agent_demo_mode=False -> planted wrong number MUST be ignored
    monkeypatch.setattr(settings, "cfo_agent_demo_mode", False)
    res_safe = run_agent(db_session, ctx, req)
    assert [a.role for a in res_safe.agents if a.round == 1] == ["cfo", "growth", "risk", "operations"]
    assert all(a.accepted is True for a in res_safe.agents)
    assert len(res_safe.verifier_events) == 0
    assert res_safe.memo is not None
    assert 0 < res_safe.memo.consensus_pct <= 100
    assert len(res_safe.memo.disagreements) >= 1  # CFO support vs Growth oppose vs Risk caution vs Ops alternative

    # 2. With cfo_agent_demo_mode=True -> planted wrong number (241,000 vs 214,000) MUST be caught & logged
    monkeypatch.setattr(settings, "cfo_agent_demo_mode", True)
    res_demo = run_agent(db_session, ctx, req)
    assert [a.role for a in res_demo.agents if a.round == 1] == ["cfo", "growth", "risk", "operations"]
    assert len(res_demo.verifier_events) == 1
    ev = res_demo.verifier_events[0]
    assert ev.role == "growth"
    assert "241,000" in ev.original_text
    assert "214,000" in ev.replaced_with
    assert any("241,000" in err for err in ev.errors)
    growth_claim = next(a for a in res_demo.agents if a.role == "growth")
    assert growth_claim.accepted is False
    assert "241,000" not in growth_claim.claim
    assert "214,000" in growth_claim.claim


def test_scenario_h_ollama_unavailable_real_fallback_and_controlled_failure(db_session: Session):
    """
    Scenario H: Run with real unreachable local Ollama (127.0.0.1:11434) enabled in DB config.
    Must fall back deterministically without hanging; if fallback is disallowed, must fail cleanly.
    """
    _user, company, ctx = seed_delta_company(db_session)
    db_session.add(
        LocalAIConfig(
            company_id=company.id,
            enabled=True,
            provider="ollama",
            base_url="http://127.0.0.1:11434",
            model_name="qwen2.5:1.5b",
            timeout_seconds=3,
            num_ctx=2048,
            num_predict=512,
            keep_alive="2m",
        )
    )
    db_session.commit()

    req_fallback = CFOAgentRunCreateRequest(
        objective="Why did profit drop in December?",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
        currency="EGP",
        allow_deterministic_fallback=True,
    )
    res = run_agent(db_session, ctx, req_fallback)
    assert res.status == "completed"
    assert res.execution_mode == "deterministic_fallback"
    assert any("fallback" in w.lower() for w in res.warnings)
    assert res.elapsed_ms < 15_000  # Must not hang!
    assert res.findings[0].category == "Marketing"

    # Controlled failure when allow_deterministic_fallback=False
    req_strict = CFOAgentRunCreateRequest(
        objective="Why did profit drop in December?",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
        currency="EGP",
        allow_deterministic_fallback=False,
    )
    res_fail = run_agent(db_session, ctx, req_strict)
    assert res_fail.status == "failed"
    assert res_fail.error_message is not None


def test_runtime_guardrails_cancel_retry_unknown_tool_and_calendar_periods(db_session: Session):
    _user, _company, ctx = seed_delta_company(db_session)

    # 1. Calendar-aware previous period: Dec 1..31 -> Nov 1..30 (NOT Oct 31!)
    prev = compute_previous_period(PeriodWindow(start_date=date(2026, 12, 1), end_date=date(2026, 12, 31)))
    assert prev == PeriodWindow(start_date=date(2026, 11, 1), end_date=date(2026, 11, 30))

    # 2. Cancellation during run
    calls = {"n": 0}
    def _cancel_after_two() -> bool:
        calls["n"] += 1
        return calls["n"] >= 3

    req = CFOAgentRunCreateRequest(
        objective="Investigate profit drop",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
        currency="EGP",
    )
    res_cancel = run_agent(db_session, ctx, req, should_cancel=_cancel_after_two)
    assert res_cancel.status == "cancelled"

    # 3. Phase B invalid JSON -> 1 retry -> fallback; unknown tool -> rejected
    stub_invalid = _ScriptedLocalAIService([
        LocalAIInvalidOutputError("malformed json 1"),
        LocalAIInvalidOutputError("malformed json 2"),
    ])
    res_retry = run_agent(db_session, ctx, req, ai_service=stub_invalid)
    assert res_retry.status == "completed"
    assert res_retry.execution_mode == "deterministic_fallback"
    assert len(stub_invalid.calls) == 2  # Exactly 1 retry

    stub_unknown = _ScriptedLocalAIService([
        {"action": "call_tool", "reasoning": "hack", "tool_name": "execute_raw_sql", "tool_args": {}},
        {"action": "call_tool", "reasoning": "hack2", "tool_name": "execute_raw_sql", "tool_args": {}},
    ])
    res_unk = run_agent(db_session, ctx, req, ai_service=stub_unknown)
    assert res_unk.status == "completed"
    assert not any(tc.tool_name == "execute_raw_sql" for tc in res_unk.tool_calls)


def test_verifier_scaling_and_fake_evidence_rejection(db_session: Session):
    _user, _company, ctx = seed_delta_company(db_session)
    req = CFOAgentRunCreateRequest(
        objective="Why did profit drop?",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
        currency="EGP",
    )
    res = run_agent(db_session, ctx, req)
    ev_map = {tc.evidence_id: tc for tc in res.tool_calls}
    wf_eid = next(tc.evidence_id for tc in res.tool_calls if tc.tool_name == "get_waterfall")

    # Scaling: "61 ألف" -> 61,000 ± 500 matches -61000.00 in waterfall
    ok_scaled, errs_scaled = verify_text_against_evidence(
        text="ارتفعت مصروفات التسويق بمقدار 61 ألف جنيه",
        evidence_ids=[wf_eid],
        evidence_map=ev_map,
    )
    assert ok_scaled is True and errs_scaled == []

    # Fake number rejected
    ok_bad, errs_bad = verify_text_against_evidence(
        text="بلغ انحراف التسويق 999,000 جنيه",
        evidence_ids=[wf_eid],
        evidence_map=ev_map,
    )
    assert ok_bad is False and len(errs_bad) >= 1

    # Fake evidence_id rejected
    ok_fake_eid, errs_fake_eid = verify_text_against_evidence(
        text="الربح 299,000 جنيه",
        evidence_ids=["E99"],
        evidence_map=ev_map,
    )
    assert ok_fake_eid is False and any("E99" in e for e in errs_fake_eid)

    # DEFECT-04 fixed: financial amount 2050 EGP is preserved and verified, while genuine year context is skipped
    claims_2050 = extract_numeric_claims("بلغ المصروف 2050 جنيه")
    assert len(claims_2050) == 1 and claims_2050[0][1] == Decimal("2050")
    assert extract_numeric_claims("خلال عام 2025 ارتفعت الإيرادات") == []


def test_chat_and_insights_with_real_tool_registry(db_session: Session):
    _TOOL_CACHE.clear()
    _user, _company, ctx = seed_delta_company(db_session)
    dec = PeriodWindow(start_date=date(2026, 12, 1), end_date=date(2026, 12, 31))

    # Descriptive
    c_desc = answer_chat(db_session, ctx, "ما إجمالي مصروفات ديسمبر؟", dec, "EGP")
    assert c_desc.abstained is False
    assert c_desc.question_type == "descriptive"
    assert "906000.00" in c_desc.answer
    assert len(c_desc.evidence_ids) >= 1

    # Diagnostic
    c_diag = answer_chat(db_session, ctx, "ليه الربح قل في ديسمبر؟", dec, "EGP")
    assert c_diag.abstained is False
    assert c_diag.question_type == "diagnostic"
    assert "Marketing" in c_diag.answer
    assert "-61000.00" in c_diag.answer

    # Prescriptive
    c_pres = answer_chat(db_session, ctx, "لو خفضنا التسويق 15%؟", dec, "EGP")
    assert c_pres.abstained is False
    assert c_pres.question_type == "prescriptive"
    assert "32100.00" in c_pres.answer

    # Abstention on nonexistent department
    c_abs = answer_chat(db_session, ctx, "ما رواتب قسم غير موجود؟", dec, "EGP")
    assert c_abs.abstained is True
    assert len(c_abs.missing) >= 1

    # Proactive insights (top 3 verified findings)
    insights = build_insights(db_session, ctx, dec, "EGP")
    assert len(insights) == 3
    assert insights[0].category == "Marketing"
    assert insights[1].category == "Marketing"
    assert insights[2].category == "revenue_vs_expenses"
