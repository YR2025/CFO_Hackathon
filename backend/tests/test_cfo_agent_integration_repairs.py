"""
P1/P2 Integration Repair Regression Suite (`test_cfo_agent_integration_repairs.py`).

Verifies every acceptance criterion for:
- DEFECT-01: Tool output truncation limit (12,000 chars), structure-preserving compaction,
             explicit incompleteness metadata/warnings, and Synthesizer awareness.
- DEFECT-02: Intent-driven Phase A tool selection across all 6 canonical questions,
             multi-tool synthesis, Phase B LLM `conclude` verification/incorporation,
             and explicit failure/missing-data handling.
- DEFECT-03: Removal of hardcoded "Marketing" assumptions across runtime, Boardroom,
             and Financial Chat (including companies without Marketing and generic scenarios).
- DEFECT-04: Context-aware financial number vs calendar year parsing in `verifier.py`.
- DEFECT-05: Mathematically exact LP shadow price at lower/upper/capacity boundaries.
- Stage D:   5-run deterministic stability verification.
"""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Account, Budget, BudgetLine, CashFlowEntry, Category, Department, Transaction
from app.services.cfo_agent.chat import _TOOL_CACHE, answer_chat
from app.services.cfo_agent.contracts import (
    CFOAgentRunCreateRequest,
    PeriodWindow,
)
from app.services.cfo_agent.insights import build_insights
from app.services.cfo_agent.runtime import run_agent
from app.services.cfo_agent.state import _truncate_payload
from app.services.cfo_agent.tool_registry import build_default_tool_registry, get_tool_registry
from app.services.cfo_agent.verifier import extract_numeric_claims, verify_text_against_evidence
from tests.cfo_agent_fixtures import make_tenant_context, seed_delta_company
from tests.conftest import create_user_and_company
from tests.test_cfo_agent_runtime import _ScriptedLocalAIService


def _seed_non_marketing_company(db: Session):
    """Create a company with Logistics, Payroll, and Cloud categories (NO Marketing)."""
    user, company, _ = create_user_and_company(db, "nomkt@qa.local", "Logistics Only Corp", "EGP")
    ctx = make_tenant_context(db, user, company)

    cash_acc = Account(
        company_id=company.id,
        code="1010",
        name="Main Bank EGP",
        account_type="asset",
        sub_type="cash",
        currency="EGP",
        opening_balance=Decimal("200000.00"),
    )
    db.add(cash_acc)

    cats = {}
    depts = {}
    for name in ("Logistics", "Payroll", "Cloud"):
        c = Category(company_id=company.id, name=name, type="expense")
        d = Department(company_id=company.id, name=name, code=name[:4].upper())
        db.add_all([c, d])
        db.flush()
        cats[name] = c
        depts[name] = d
    rev_cat = Category(company_id=company.id, name="Freight Revenue", type="revenue")
    db.add(rev_cat)
    db.flush()

    # 3 months of history (Oct, Nov, Dec) with Logistics spiking sharply in Dec
    monthly_data = [
        (date(2026, 10, 15), Decimal("500000.00"), Decimal("80000.00"), Decimal("150000.00"), Decimal("40000.00")),
        (date(2026, 11, 15), Decimal("520000.00"), Decimal("85000.00"), Decimal("150000.00"), Decimal("42000.00")),
        (date(2026, 12, 15), Decimal("530000.00"), Decimal("195000.00"), Decimal("152000.00"), Decimal("45000.00")),
    ]
    for dte, rev, logi, pay, cloud in monthly_data:
        db.add(Transaction(
            company_id=company.id, transaction_date=dte, type="revenue",
            description="Freight contracts", amount=rev, outstanding_amount=Decimal("0.00"),
            currency="EGP", status="posted", payment_status="paid", category_id=rev_cat.id,
        ))
        for cname, amt in (("Logistics", logi), ("Payroll", pay), ("Cloud", cloud)):
            db.add(Transaction(
                company_id=company.id, transaction_date=dte, type="expense",
                description=f"{cname} monthly spend", amount=amt, outstanding_amount=Decimal("0.00"),
                currency="EGP", status="posted", payment_status="paid",
                category_id=cats[cname].id, department_id=depts[cname].id,
            ))

    budget = Budget(
        company_id=company.id, name="FY2026 Budget", fiscal_year=2026, currency="EGP", status="active"
    )
    db.add(budget)
    db.flush()
    for cname, plan in (("Logistics", Decimal("90000.00")), ("Payroll", Decimal("155000.00")), ("Cloud", Decimal("45000.00"))):
        db.add(BudgetLine(
            company_id=company.id, budget_id=budget.id,
            period_start=date(2026, 12, 1), period_end=date(2026, 12, 31),
            line_type="expense", planned_amount=plan,
            category_id=cats[cname].id, department_id=depts[cname].id,
        ))

    db.commit()
    return user, company, ctx


def _seed_profit_up_cash_down_company(db: Session):
    """Company where accrual profit increased Nov->Dec while cash decreased."""
    user, company, _ = create_user_and_company(db, "prof-cash@qa.local", "Accrual Gap Co", "EGP")
    ctx = make_tenant_context(db, user, company)

    cash_acc = Account(
        company_id=company.id, code="1010", name="Bank EGP",
        account_type="asset", sub_type="cash", currency="EGP", opening_balance=Decimal("100000.00"),
    )
    db.add(cash_acc)
    db.flush()

    # Nov: Profit = 200k (Rev 400k, Exp 200k)
    db.add(Transaction(
        company_id=company.id, transaction_date=date(2026, 11, 10), type="revenue",
        description="Nov paid invoice", amount=Decimal("400000.00"),
        outstanding_amount=Decimal("0.00"), currency="EGP", status="posted", payment_status="paid",
    ))
    db.add(Transaction(
        company_id=company.id, transaction_date=date(2026, 11, 15), type="expense",
        description="Nov operating cost", amount=Decimal("200000.00"),
        outstanding_amount=Decimal("0.00"), currency="EGP", status="posted", payment_status="paid",
    ))
    # Dec: Profit = 400k (Rev 600k UNPAID AR, Exp 200k PAID) -> Profit increased (+200k), Cash decreased (-150k)
    db.add(Transaction(
        company_id=company.id, transaction_date=date(2026, 12, 5), type="revenue",
        description="Dec large unpaid AR invoice", amount=Decimal("600000.00"),
        outstanding_amount=Decimal("600000.00"), currency="EGP", status="posted", payment_status="unpaid",
    ))
    db.add(Transaction(
        company_id=company.id, transaction_date=date(2026, 12, 10), type="expense",
        description="Dec operating cost paid", amount=Decimal("200000.00"),
        outstanding_amount=Decimal("0.00"), currency="EGP", status="posted", payment_status="paid",
    ))
    db.add(CashFlowEntry(
        company_id=company.id, account_id=cash_acc.id, entry_date=date(2026, 12, 12),
        direction="inflow", amount=Decimal("50000.00"), currency="EGP",
        category="operating", description="Small collection", status="posted",
    ))
    db.add(CashFlowEntry(
        company_id=company.id, account_id=cash_acc.id, entry_date=date(2026, 12, 18),
        direction="outflow", amount=Decimal("200000.00"), currency="EGP",
        category="operating", description="Vendor payout", status="posted",
    ))
    db.commit()
    return user, company, ctx


# ==============================================================================
# DEFECT-01: Tool Output Truncation & Structure-Preserving Compaction
# ==============================================================================

def test_defect01_default_limit_12000_and_structure_preserving_compaction(db_session: Session):
    settings = get_settings()
    assert settings.cfo_agent_tool_output_max_chars == 12000

    _u, _c, ctx = seed_delta_company(db_session, include_usd=True, include_drafts=True)
    reg = get_tool_registry()

    # 1. Default 12k limit retains ALL 5 budget variance categories & ALL 12 cash flow months without truncation
    bva = reg.execute_tool(
        db_session, ctx, "get_budget_variance",
        {"start_date": "2026-12-01", "end_date": "2026-12-31", "currency": "EGP"},
    )
    assert bva.ok is True
    assert "truncated" not in bva.data
    assert {ln["category"] for ln in bva.data["lines"]} == {"Marketing", "Operations", "IT", "Admin", "Salaries"}

    cf = reg.execute_tool(
        db_session, ctx, "get_cash_flow_analysis",
        {"start_date": "2026-01-01", "end_date": "2026-12-31", "currency": "EGP"},
    )
    assert cf.ok is True
    assert "truncated" not in cf.data
    assert len(cf.data["trend"]) == 12

    # 2. Small output remains completely unchanged (no truncation metadata or warning)
    wf = reg.execute_tool(
        db_session, ctx, "get_waterfall",
        {
            "period_a_start": "2026-11-01", "period_a_end": "2026-11-30",
            "period_b_start": "2026-12-01", "period_b_end": "2026-12-31", "currency": "EGP",
        },
    )
    assert wf.ok is True
    assert "truncated" not in wf.data
    assert not any("incomplete" in w.lower() or "compacted" in w.lower() for w in wf.warnings)

    # 3. Tight limit on Cash Flow prioritizes trimming `recent_entries` BEFORE losing months in `trend`,
    #    explicitly marks output incomplete, and respects output-size limit.
    reg_tight = build_default_tool_registry(max_output_chars=3800)
    cf_tight = reg_tight.execute_tool(
        db_session, ctx, "get_cash_flow_analysis",
        {"start_date": "2026-01-01", "end_date": "2026-12-31", "currency": "EGP"},
    )
    assert cf_tight.ok is True
    assert len(json.dumps(cf_tight.model_dump(mode="json"), ensure_ascii=False, separators=(",", ":"))) <= 3800
    assert cf_tight.data["truncated"] is True
    assert cf_tight.data["currency"] == "EGP"
    assert cf_tight.data["net_cash_flow"] == cf.data["net_cash_flow"]
    assert cf_tight.data["closing_balance"] == cf.data["closing_balance"]
    assert len(cf_tight.data["trend"]) == 12  # All 12 months preserved because recent_entries trimmed first!
    assert "recent_entries" in cf_tight.data["truncation_details"]["omitted_fields"]
    assert any("INCOMPLETE OUTPUT" in w for w in cf_tight.warnings)

    # 4. Transaction search clearly marks partial/paginated & compacted outputs
    tx_p10 = reg.execute_tool(
        db_session, ctx, "search_transactions",
        {"start_date": "2026-01-01", "end_date": "2026-12-31", "currency": "EGP", "page_size": 10},
    )
    assert tx_p10.ok is True
    assert tx_p10.data["is_partial"] is True
    assert tx_p10.data["omitted_count"] == tx_p10.data["total"] - 10
    assert any("INCOMPLETE RESULTS" in w for w in tx_p10.warnings)

    tx_p25 = reg.execute_tool(
        db_session, ctx, "search_transactions",
        {"start_date": "2026-01-01", "end_date": "2026-12-31", "currency": "EGP", "page_size": 25},
    )
    assert tx_p25.ok is True
    assert len(json.dumps(tx_p25.model_dump(mode="json"), ensure_ascii=False, separators=(",", ":"))) <= 12000
    assert tx_p25.data["truncated"] is True
    assert tx_p25.data["total"] == 168
    assert tx_p25.data["total_amount_in_filter"] == tx_p10.data["total_amount_in_filter"]
    assert "items" in tx_p25.data["truncation_details"]["omitted_fields"]
    assert any("INCOMPLETE OUTPUT" in w for w in tx_p25.warnings)

    # 5. state._truncate_payload never collapses structured payload to {"summary_truncated": ...}
    compact_state = _truncate_payload(bva.data, 2200, tool_name="get_budget_variance")
    assert "summary_truncated" not in compact_state
    assert compact_state["truncated"] is True
    assert compact_state["currency"] == "EGP"
    assert compact_state["actual_expenses"] == "906000.00"
    assert compact_state["budgeted_expenses"] == "825000.00"
    assert compact_state["expense_variance"] == "81000.00"
    assert len(json.dumps(compact_state, ensure_ascii=False, separators=(",", ":"))) <= 2200


def test_defect01_synthesizer_flags_incomplete_evidence(db_session: Session):
    """When search_transactions returns partial/truncated results, Synthesizer explicitly notes incompleteness."""
    _u, _c, ctx = seed_delta_company(db_session)
    req = CFOAgentRunCreateRequest(
        objective="Which transactions explain this unusual expense?",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
        currency="EGP",
    )
    res = run_agent(db_session, ctx, req)
    assert res.status == "completed"
    tx_tc = next((tc for tc in res.tool_calls if tc.tool_name == "search_transactions"), None)
    assert tx_tc is not None and tx_tc.ok is True
    assert tx_tc.output_payload.get("is_partial") is True
    assert "INCOMPLETE EVIDENCE" in res.executive_summary


# ==============================================================================
# DEFECT-02: Intent-Driven Investigation, Synthesis & Phase B `conclude`
# ==============================================================================

def test_defect02_all_six_canonical_questions_select_and_use_correct_tools(db_session: Session):
    _u, _c, delta_ctx = seed_delta_company(db_session)
    _u2, _c2, cash_ctx = _seed_profit_up_cash_down_company(db_session)

    # 1. Profit increasing while cash decreasing -> P&L + Cash Flow
    r1 = run_agent(
        db_session, cash_ctx,
        CFOAgentRunCreateRequest(
            objective="Why is profit increasing while cash is decreasing?",
            start_date=date(2026, 12, 1), end_date=date(2026, 12, 31), currency="EGP",
        ),
    )
    t1 = [tc.tool_name for tc in r1.tool_calls]
    assert "get_pnl_summary" in t1
    assert "get_cash_flow_analysis" in t1
    assert "get_budget_variance" not in t1  # No unnecessary budget call
    assert any(f.category == "cash_flow" for f in r1.findings)
    assert "-150,000.00" in r1.executive_summary
    assert "400,000.00" in r1.executive_summary

    # 2. Which expense category increased the most? -> Expense Breakdown + Period Comparison
    r2 = run_agent(
        db_session, delta_ctx,
        CFOAgentRunCreateRequest(
            objective="Which expense category increased the most?",
            start_date=date(2026, 12, 1), end_date=date(2026, 12, 31), currency="EGP",
        ),
    )
    t2 = [tc.tool_name for tc in r2.tool_calls]
    assert "get_expense_breakdown" in t2
    assert "compare_periods" in t2
    assert "get_cash_flow_analysis" not in t2
    assert r2.findings[0].category == "Marketing"
    assert "Marketing" in r2.executive_summary

    # 3. Are we exceeding our budget? -> Budget Variance (no unnecessary tools)
    r3 = run_agent(
        db_session, delta_ctx,
        CFOAgentRunCreateRequest(
            objective="Are we exceeding our budget?",
            start_date=date(2026, 12, 1), end_date=date(2026, 12, 31), currency="EGP",
        ),
    )
    t3 = [tc.tool_name for tc in r3.tool_calls]
    assert "get_budget_variance" in t3
    assert len(t3) == 2  # get_executive_overview + get_budget_variance only!
    assert "81,000.00" in r3.executive_summary
    assert any(f.category == "Marketing" and "59,000.00" in f.detail for f in r3.findings)

    # 4. Forecast our next three months. -> Forecast (Holt CI80)
    r4 = run_agent(
        db_session, delta_ctx,
        CFOAgentRunCreateRequest(
            objective="Forecast our next three months.",
            start_date=date(2026, 12, 1), end_date=date(2026, 12, 31), currency="EGP",
        ),
    )
    t4 = [tc.tool_name for tc in r4.tool_calls]
    assert "forecast" in t4
    assert len(t4) == 2  # get_executive_overview + forecast only!
    fc_tc = next(tc for tc in r4.tool_calls if tc.tool_name == "forecast")
    assert fc_tc.ok is True and len(fc_tc.output_payload["forecasts"]) == 3
    assert any(f.category.startswith("forecast_") for f in r4.findings)
    assert "ESTIMATED" in r4.executive_summary
    assert "2027-01" in r4.executive_summary

    # 5. What happens if marketing expenses increase by 10%? -> Scenario / What-if tools
    r5 = run_agent(
        db_session, delta_ctx,
        CFOAgentRunCreateRequest(
            objective="What happens if marketing expenses increase by 10%?",
            start_date=date(2026, 12, 1), end_date=date(2026, 12, 31), currency="EGP",
        ),
    )
    t5 = [tc.tool_name for tc in r5.tool_calls]
    assert "simulate_change" in t5
    assert "what_if" in t5
    sim_tc = next(tc for tc in r5.tool_calls if tc.tool_name == "simulate_change")
    assert sim_tc.ok is True
    assert sim_tc.output_payload["category"] == "Marketing"
    assert sim_tc.output_payload["change_pct"] == "10.00"
    assert sim_tc.output_payload["direct_savings"] == "-21400.00"
    assert sim_tc.output_payload["projected_profit"] == "277600.00"
    assert "277,600.00" in r5.executive_summary
    assert any(f.category == "what_if_scenario" for f in r5.findings)

    # 6. Which transactions explain this unusual expense? -> Expense Analysis + Transaction Search
    r6 = run_agent(
        db_session, delta_ctx,
        CFOAgentRunCreateRequest(
            objective="Which transactions explain this unusual expense?",
            start_date=date(2026, 12, 1), end_date=date(2026, 12, 31), currency="EGP",
        ),
    )
    t6 = [tc.tool_name for tc in r6.tool_calls]
    assert "get_expense_breakdown" in t6
    assert "search_transactions" in t6
    tx_tc = next(tc for tc in r6.tool_calls if tc.tool_name == "search_transactions")
    assert tx_tc.ok is True and tx_tc.output_payload["total"] > 0
    assert any(tx_tc.evidence_id in f.evidence_ids for f in r6.findings)
    assert tx_tc.evidence_id in r6.executive_summary


def test_defect02_phase_b_conclude_verified_and_hallucination_rejected(db_session: Session):
    _u, _c, ctx = seed_delta_company(db_session)
    req = CFOAgentRunCreateRequest(
        objective="Are we exceeding our budget?",
        start_date=date(2026, 12, 1), end_date=date(2026, 12, 31), currency="EGP",
    )

    # Valid Phase B conclusion grounded in E2 budget variance (81,000.00) influences final summary & findings
    stub_valid = _ScriptedLocalAIService([
        {
            "action": "conclude",
            "executive_summary": "التجاوز الإجمالي عن الموازنة بلغ 81,000.00 جنيه [E2].",
            "findings": [
                {
                    "severity": "high",
                    "category": "budget_control",
                    "title": "انضباط الموازنة",
                    "detail": "تجاوزت المصروفات الموازنة بمقدار 81,000.00 جنيه [E2].",
                    "currency": "EGP",
                    "period_start": "2026-12-01",
                    "period_end": "2026-12-31",
                    "evidence_ids": ["E2"],
                }
            ],
            "recommendations": [],
        },
    ])
    res_ok = run_agent(db_session, ctx, req, ai_service=stub_valid)
    assert res_ok.status == "completed"
    assert "التجاوز الإجمالي عن الموازنة بلغ 81,000.00 جنيه" in res_ok.executive_summary
    assert any(f.category == "budget_control" for f in res_ok.findings)

    # Hallucinated Phase B conclusion (999,999) MUST be rejected and logged in verifier_events
    stub_halluc = _ScriptedLocalAIService([
        {
            "action": "conclude",
            "executive_summary": "التجاوز الإجمالي بلغ 999,999.00 جنيه [E2].",
            "findings": [],
            "recommendations": [],
        },
    ])
    res_rej = run_agent(db_session, ctx, req, ai_service=stub_halluc)
    assert res_rej.status == "completed"
    assert "999,999" not in res_rej.executive_summary
    assert any(ev.role == "phase_b" for ev in res_rej.verifier_events)


# ==============================================================================
# DEFECT-03: No Hardcoded Marketing Assumption
# ==============================================================================

def test_defect03_no_hardcoded_marketing_across_runtime_boardroom_and_chat(db_session: Session):
    _TOOL_CACHE.clear()
    _u, _c, nomkt_ctx = _seed_non_marketing_company(db_session)
    _u2, _c2, delta_ctx = seed_delta_company(db_session)
    dec = PeriodWindow(start_date=date(2026, 12, 1), end_date=date(2026, 12, 31))

    # 1. Highest expense increase on company without Marketing selects Logistics, never Marketing
    r_inc = run_agent(
        db_session, nomkt_ctx,
        CFOAgentRunCreateRequest(
            objective="Which expense category increased the most?",
            start_date=date(2026, 12, 1), end_date=date(2026, 12, 31), currency="EGP",
        ),
    )
    assert r_inc.status == "completed"
    assert r_inc.findings[0].category == "Logistics"
    assert "Marketing" not in r_inc.executive_summary
    assert all("Marketing" not in a.claim for a in r_inc.agents)
    assert r_inc.memo is not None and "Marketing" not in r_inc.memo.recommendation

    # 2. Insights & Chat on company without Marketing never mention Marketing
    ins = build_insights(db_session, nomkt_ctx, dec, "EGP")
    assert len(ins) >= 1 and ins[0].category == "Logistics"
    assert all(f.category != "Marketing" for f in ins)

    chat_logi = answer_chat(db_session, nomkt_ctx, "Should we reduce Logistics by 10%?", dec, "EGP")
    assert chat_logi.abstained is False
    assert "Logistics" in chat_logi.answer
    assert "19500.00" in chat_logi.answer  # 10% of 195,000 Logistics
    assert "Marketing" not in chat_logi.answer

    # 3. Chat on Delta specifying Operations simulates Operations (32,700), NOT Marketing (21,400)
    chat_ops = answer_chat(db_session, delta_ctx, "Should we reduce Operations by 10%?", dec, "EGP")
    assert chat_ops.abstained is False
    assert "Operations" in chat_ops.answer
    assert "32700.00" in chat_ops.answer

    # 4. Generic scenario question does NOT invent Marketing (runtime & chat)
    r_generic = run_agent(
        db_session, delta_ctx,
        CFOAgentRunCreateRequest(
            objective="What happens if we reduce expenses by 10%?",
            start_date=date(2026, 12, 1), end_date=date(2026, 12, 31), currency="EGP",
        ),
    )
    assert r_generic.status == "completed"
    assert not any(tc.tool_name == "simulate_change" for tc in r_generic.tool_calls)
    assert any(tc.tool_name == "sensitivity" for tc in r_generic.tool_calls)
    assert any("did not specify a target expense category" in w for w in r_generic.warnings)

    chat_generic = answer_chat(db_session, delta_ctx, "Should we reduce expenses by 10%?", dec, "EGP")
    assert chat_generic.abstained is False
    assert "simulate_change" not in str(chat_generic.evidence)
    assert any("did not assume a default category" in w for w in chat_generic.warnings)


# ==============================================================================
# DEFECT-04: Context-Aware Financial Number vs Year Parsing
# ==============================================================================

def test_defect04_financial_numbers_vs_calendar_years(db_session: Session):
    # 1. Financial amounts preserved
    assert [v for _, v, _ in extract_numeric_claims("Financial amount 2500")] == [Decimal("2500")]
    assert [v for _, v, _ in extract_numeric_claims("Financial amount 2025 EGP")] == [Decimal("2025")]
    assert [v for _, v, _ in extract_numeric_claims("بلغ المصروف 2025 جنيه")] == [Decimal("2025")]
    assert [v for _, v, _ in extract_numeric_claims("Cost 2000 and fee 2099 USD")] == [Decimal("2000"), Decimal("2099")]
    assert [v for _, v, _ in extract_numeric_claims("Amount 2024.50 EGP")] == [Decimal("2024.50")]
    assert [v for _, v, _ in extract_numeric_claims("Transaction ID 2025 for 2024 units (2025%)")] == [
        Decimal("2025"), Decimal("2024"), Decimal("2025")
    ]
    assert [v for _, v, _ in extract_numeric_claims("Ref TX-2025 amount 2025 EGP")] == [
        Decimal("2025"), Decimal("2025")
    ]

    # 2. Genuine reporting-period years still recognized & excluded
    assert extract_numeric_claims("In 2025 revenue grew") == []
    assert extract_numeric_claims("During 2024 expenses rose") == []
    assert extract_numeric_claims("FY2025 and Q4 2025 results") == []
    assert extract_numeric_claims("December 2025 performance") == []
    assert extract_numeric_claims("2025 budget performance") == []
    assert extract_numeric_claims("Reporting period 2024-2025") == []
    assert extract_numeric_claims("خلال عام 2025 وفي ديسمبر 2024") == []

    # 3. Mixed context: year skipped while amount preserved & verified
    mixed = extract_numeric_claims("In FY2025 budget variance was 2025 EGP")
    assert [v for _, v, _ in mixed] == [Decimal("2025")]

    # 4. End-to-end Verifier rejects hallucinated "2025 EGP" while accepting genuine year "in 2026"
    _u, _c, ctx = seed_delta_company(db_session)
    res = run_agent(
        db_session, ctx,
        CFOAgentRunCreateRequest(
            objective="Are we exceeding our budget?",
            start_date=date(2026, 12, 1), end_date=date(2026, 12, 31), currency="EGP",
        ),
    )
    ev_map = {tc.evidence_id: tc for tc in res.tool_calls}
    bva_eid = next(tc.evidence_id for tc in res.tool_calls if tc.tool_name == "get_budget_variance")

    ok_halluc, errs_halluc = verify_text_against_evidence(
        text="Variance was 2025 EGP", evidence_ids=[bva_eid], evidence_map=ev_map
    )
    assert ok_halluc is False and any("2025" in e for e in errs_halluc)

    ok_year, errs_year = verify_text_against_evidence(
        text="In 2026 expense variance was 81,000 EGP", evidence_ids=[bva_eid], evidence_map=ev_map
    )
    assert ok_year is True and errs_year == []


# ==============================================================================
# DEFECT-05: Budget Optimization Shadow Price Boundary Consistency
# ==============================================================================

def test_defect05_budget_optimize_shadow_price_all_boundaries(db_session: Session):
    _u, _c, ctx = seed_delta_company(db_session)
    reg = get_tool_registry()

    # Exact lower bound (total=90): next +1 goes to Partnerships (3.40)
    r90 = reg.execute_tool(db_session, ctx, "budget_optimize", {"total": "90", "currency": "EGP"})
    assert r90.ok is True
    assert r90.data["allocations"] == {"Digital": "40.00", "Partnerships": "30.00", "Events": "20.00"}
    assert r90.data["shadow_price"] == "3.40"
    assert r90.data["marginal_channel"] == "Partnerships"

    # Exact upper bound of Partnerships (total=160): next +1 goes to Digital (2.90)
    r160 = reg.execute_tool(db_session, ctx, "budget_optimize", {"total": "160", "currency": "EGP"})
    assert r160.ok is True
    assert r160.data["allocations"] == {"Digital": "40.00", "Partnerships": "100.00", "Events": "20.00"}
    assert r160.data["shadow_price"] == "2.90"
    assert r160.data["marginal_channel"] == "Digital"

    # Exact upper bound of Digital & Partnerships (total=210): next +1 MUST go to Events (1.80), NOT Digital!
    r210 = reg.execute_tool(db_session, ctx, "budget_optimize", {"total": "210", "currency": "EGP"})
    assert r210.ok is True
    assert r210.data["allocations"] == {"Digital": "90.00", "Partnerships": "100.00", "Events": "20.00"}
    assert r210.data["shadow_price"] == "1.80"
    assert r210.data["marginal_channel"] == "Events"

    # Golden interior (total=215): unchanged exact result
    r215 = reg.execute_tool(db_session, ctx, "budget_optimize", {"total": "215", "currency": "EGP"})
    assert r215.ok is True
    assert r215.data["allocations"] == {"Digital": "90.00", "Partnerships": "100.00", "Events": "25.00"}
    assert r215.data["expected_return"] == "646.00"
    assert r215.data["shadow_price"] == "1.80"
    assert r215.data["marginal_channel"] == "Events"

    # Exact max capacity (total=250): all channels at upper bound -> shadow_price = 0.00, marginal = None
    r250 = reg.execute_tool(db_session, ctx, "budget_optimize", {"total": "250", "currency": "EGP"})
    assert r250.ok is True
    assert r250.data["allocations"] == {"Digital": "90.00", "Partnerships": "100.00", "Events": "60.00"}
    assert r250.data["shadow_price"] == "0.00"
    assert r250.data["marginal_channel"] is None

    # Surplus above max capacity (total=260): unallocated=10.00, shadow_price=0.00, marginal=None
    r260 = reg.execute_tool(db_session, ctx, "budget_optimize", {"total": "260", "currency": "EGP"})
    assert r260.ok is True
    assert r260.data["unallocated_budget"] == "10.00"
    assert r260.data["shadow_price"] == "0.00"
    assert r260.data["marginal_channel"] is None

    # Verify finite-difference mathematical consistency: V*(B + 1) - V*(B) == shadow_price for every test budget
    for b_int in (90, 160, 210, 215, 250, 260):
        rb = reg.execute_tool(db_session, ctx, "budget_optimize", {"total": str(b_int), "currency": "EGP"})
        rb1 = reg.execute_tool(db_session, ctx, "budget_optimize", {"total": str(b_int + 1), "currency": "EGP"})
        assert rb.ok and rb1.ok
        # Bounds never violated
        for ch in rb.data["channels"]:
            assert Decimal(ch["low"]) <= Decimal(ch["allocated"]) <= Decimal(ch["high"])
        marginal_gain = Decimal(rb1.data["expected_return"]) - Decimal(rb.data["expected_return"])
        assert marginal_gain == Decimal(rb.data["shadow_price"])

    # Infeasible below lower bound
    r_infeas = reg.execute_tool(db_session, ctx, "budget_optimize", {"total": "50", "currency": "EGP"})
    assert r_infeas.ok is False and r_infeas.error_code == "infeasible"


# ==============================================================================
# Stage D: 5-Run Determinism & Stability
# ==============================================================================

def test_stage_d_five_run_determinism_across_core_questions(db_session: Session):
    _u, _c, delta_ctx = seed_delta_company(db_session)
    _u2, _c2, cash_ctx = _seed_profit_up_cash_down_company(db_session)

    cases = [
        (cash_ctx, "Why is profit increasing while cash is decreasing?"),
        (delta_ctx, "Which expense category increased the most?"),
        (delta_ctx, "Are we exceeding our budget?"),
        (delta_ctx, "Forecast our next three months."),
        (delta_ctx, "What happens if marketing expenses increase by 10%?"),
        (delta_ctx, "Which transactions explain this unusual expense?"),
    ]

    for ctx, objective in cases:
        snapshots = []
        for _ in range(5):
            res = run_agent(
                db_session, ctx,
                CFOAgentRunCreateRequest(
                    objective=objective,
                    start_date=date(2026, 12, 1),
                    end_date=date(2026, 12, 31),
                    currency="EGP",
                ),
            )
            assert res.status == "completed"
            snapshots.append({
                "tools": [(tc.tool_name, tc.ok, tc.output_payload) for tc in res.tool_calls],
                "findings": [f.model_dump(mode="json") for f in res.findings],
                "recommendations": [r.model_dump(mode="json") for r in res.recommendations],
                "warnings": res.warnings,
                "executive_summary": res.executive_summary,
                "memo": res.memo.model_dump(mode="json") if res.memo else None,
            })
        for run_idx in range(1, 5):
            assert snapshots[run_idx] == snapshots[0], f"Drift detected on run {run_idx + 1} for: {objective}"
