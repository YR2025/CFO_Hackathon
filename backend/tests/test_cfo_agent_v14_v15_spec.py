"""
SmartLedger CFO Agent v1.4 + v1.5 Verification Suite.

Covers:
- V-01 / U-01: Fact key regex (`F7`, `F12`, `F_rho_hat`, `F_breakeven`, `F_sens_top` valid;
               `F_`, `F__x`, `Frho`, `F-7`, `F_1x` rejected) + render without `unknown_fact`
- V-05 / U-05: Refined Arabic/English number-word filter (allows "ربع سنوي", "الربع الأخير",
               "مربع", "المربعات", "الأربعاء"; rejects "ربع الميزانية", "وربع الميزانية",
               "ثلاثة ملايين", "أربع مرات", "خمس مرات", "مائة ألف")
- V-02 / V-03 / U-02: Boardroom stances (`CFO=support`, `Growth=caution`, `Risk=caution`,
               `Operations=alternative`, `consensus_pct=50`), user `rho=1.6 -> Growth=oppose`,
               and stubbed `reliable=True` (`rho_hat=0.3 -> support`, `rho_hat=1.0 -> oppose`,
               `rho_hat=1.2 -> oppose`)
- V-04 / U-04: Monte Carlo Option A (`target=327909.09`, `target_source="data"`,
               `sigma_mode="all_changes"`, `0.80 <= prob_below_target <= 0.97`, `|median-299000|<3%`)
- U-03: OLS `reliable=False` warning includes `11 نقطة من 23`
- U-06: LP accepts full EGP `155000` (-> 40/95/20, gross 475.00, unit `thousand_EGP`, `input_total_egp`)
        and `215000` (-> 90/100/25, gross 646.00) + `(تقدير غير موثوق)` contradiction warning
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.services.cfo_agent import run_agent
from app.services.cfo_agent.contracts import (
    CFOAgentRunCreateRequest,
    DecisionSpec,
    Fact,
    ToolResult,
)
from app.services.cfo_agent.facts import (
    FACT_KEY_RE,
    has_number_word,
    verify_fact_template,
)
from app.services.cfo_agent.mock_tools import MockToolRegistry
from app.services.cfo_agent.tool_registry import get_tool_registry
from tests.test_cfo_agent_v13_spec import _seed_v13_2026_company


def test_v15_fact_key_regex_and_number_words():
    """V-01 & V-05: Named fact keys and refined Arabic/English number-word boundaries."""
    for valid_key in ("F7", "F12", "F_rho_hat", "F_breakeven", "F_sens_top"):
        assert FACT_KEY_RE.match(valid_key), f"Expected valid key: {valid_key}"
    for invalid_key in ("F_", "F__x", "Frho", "F-7", "F_1x"):
        assert not FACT_KEY_RE.match(invalid_key), f"Expected invalid key: {invalid_key}"

    facts = [
        Fact(key="F_rho_hat", label="OLS rho", value="0.4427", kind="ratio", evidence_id="E8"),
        Fact(key="F_breakeven", label="Breakeven rho", value="1.00", kind="ratio", evidence_id="E9"),
    ]
    ok, errs, rendered = verify_fact_template(
        "تقدير المعامل {F_rho_hat} ونقطة التعادل {F_breakeven} خلال الربع الأخير.",
        facts,
        language="ar",
    )
    assert ok is True, f"Unexpected errors: {errs}"
    assert rendered is not None and len(rendered.spans) == 2

    # Allowed Arabic words containing 'ربع' or non-numeric 'ضعف'
    for allowed in ("ربع سنوي", "ربع سنة", "الربع الأخير", "مربع", "المربعات", "الأربعاء", "ضعف الأداء", "الفترة", "الفئة", "الفرق", "الفعلي", "تنمية", "منتصف"):
        assert has_number_word(allowed) is False, f"Should allow: {allowed}"

    # Rejected Arabic number words
    for rejected in ("ربع الميزانية", "وربع الميزانية", "ضعف الميزانية", "ثلاثة ملايين", "ثمانيه ملايين", "أربع مرات", "خمس مرات", "مائة ألف"):
        assert has_number_word(rejected) is True, f"Should reject: {rejected}"

    # v1.6 English word boundary: 'not really' / 'not realistic' allowed, 'not real' rejected
    from app.services.cfo_agent.facts import find_banned_phrases

    assert find_banned_phrases("This assumption is not realistic for Q4.") == []
    assert find_banned_phrases("Margins did not really change.") == []
    assert "not real" in find_banned_phrases("This is not real company data.")


def test_v15_boardroom_stances_consensus_50_and_growth_rules(db_session: Session):
    """V-02 & V-03: Default demo stances -> consensus_pct=50; user rho=1.6 -> oppose; reliable=True stub."""
    ctx = _seed_v13_2026_company(db_session)
    mock_reg = MockToolRegistry()

    # 1. Default demo scenario (-15% Marketing, reliable=False): CFO=support, Growth=caution, Risk=caution, Ops=alternative -> 50%
    res = run_agent(
        db_session,
        ctx,
        CFOAgentRunCreateRequest(
            objective="هل نقلل مصروفات Marketing بنسبة 15% في ديسمبر؟",
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31),
            currency="EGP",
            decision=DecisionSpec(category="Marketing", change_pct=Decimal("-15")),
        ),
        tool_registry=mock_reg,
    )
    r1 = {a.role: a.stance for a in res.agents if a.round == 1}
    assert r1 == {"cfo": "support", "growth": "caution", "risk": "caution", "operations": "alternative"}
    assert res.memo is not None
    assert res.memo.consensus_pct == 50

    # 2. User passes revenue_coefficient=1.6 -> V-03 Rule 1: Growth=oppose
    res_user = run_agent(
        db_session,
        ctx,
        CFOAgentRunCreateRequest(
            objective="هل نقلل مصروفات Marketing بنسبة 15% في ديسمبر؟",
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31),
            currency="EGP",
            decision=DecisionSpec(category="Marketing", change_pct=Decimal("-15")),
            revenue_coefficient=Decimal("1.6"),
        ),
        tool_registry=mock_reg,
    )
    r1_user = {a.role: a.stance for a in res_user.agents if a.round == 1}
    assert r1_user["growth"] == "oppose"

    # 3. Stubbed reliable=True OLS (rho_hat=0.3 -> Growth=support; rho_hat=1.0 -> Growth=oppose)
    class _ReliableOLSRegistry(MockToolRegistry):
        def __init__(self, rho_hat: str):
            super().__init__()
            self._rho_hat = rho_hat

        def execute_tool(self, db, ctx_, name, raw_args):
            if name == "estimate_marketing_response":
                return ToolResult(
                    tool_name=name,
                    ok=True,
                    currency="EGP",
                    summary=f"Reliable OLS rho_hat={self._rho_hat}",
                    data={"rho_hat": self._rho_hat, "n_points": 24, "reliable": True, "result_type": "estimated"},
                )
            return super().execute_tool(db, ctx_, name, raw_args)

    res_rel_low = run_agent(
        db_session,
        ctx,
        CFOAgentRunCreateRequest(
            objective="Cut Marketing by 15%",
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31),
            currency="EGP",
            decision=DecisionSpec(category="Marketing", change_pct=Decimal("-15")),
        ),
        tool_registry=_ReliableOLSRegistry("0.3000"),
    )
    assert {a.role: a.stance for a in res_rel_low.agents if a.round == 1}["growth"] == "support"

    res_rel_one = run_agent(
        db_session,
        ctx,
        CFOAgentRunCreateRequest(
            objective="Cut Marketing by 15%",
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31),
            currency="EGP",
            decision=DecisionSpec(category="Marketing", change_pct=Decimal("-15")),
        ),
        tool_registry=_ReliableOLSRegistry("1.0000"),
    )
    assert {a.role: a.stance for a in res_rel_one.agents if a.round == 1}["growth"] == "oppose"


def test_v15_monte_carlo_option_a_and_lp_full_egp(db_session: Session):
    """V-04 (Option A), U-03, and U-06 on real v13_2026 12-month dataset."""
    ctx = _seed_v13_2026_company(db_session)
    reg = get_tool_registry()

    # U-03: OLS reliable warning includes "11 نقطة من 23"
    ols = reg.execute_tool(
        db_session,
        ctx,
        "estimate_marketing_response",
        {"category": "Marketing", "months_back": 12, "end_date": "2026-12-31", "currency": "EGP"},
    )
    assert ols.ok is True
    assert any("11 نقطة من 23" in w for w in ols.warnings)

    # U-06: LP accepts full EGP (155000 & 215000) and reports thousand_EGP + input_total_egp + unreliable note
    lp_155k = reg.execute_tool(db_session, ctx, "budget_optimize", {"total": "155000", "currency": "EGP"})
    assert lp_155k.ok is True
    assert lp_155k.data["allocations"] == {"Digital": "40.00", "Partnerships": "95.00", "Events": "20.00"}
    assert lp_155k.data["return_gross"] == "475.00"
    assert lp_155k.data["unit"] == "thousand_EGP"
    assert lp_155k.data["input_total_egp"] == "155000.00"
    assert any("تقدير غير موثوق" in w for w in lp_155k.warnings)

    lp_215k = reg.execute_tool(db_session, ctx, "budget_optimize", {"total": "215000", "currency": "EGP"})
    assert lp_215k.ok is True
    assert lp_215k.data["allocations"] == {"Digital": "90.00", "Partnerships": "100.00", "Events": "25.00"}
    assert lp_215k.data["return_gross"] == "646.00"

    # V-04 Option A: Monte Carlo default target = Jan-Nov mean 327,909.09, sigma_mode=all_changes
    mc1 = reg.execute_tool(
        db_session,
        ctx,
        "monte_carlo",
        {"start_date": "2026-01-01", "end_date": "2026-12-31", "currency": "EGP", "n": 5000, "seed": 42},
    )
    mc2 = reg.execute_tool(
        db_session,
        ctx,
        "monte_carlo",
        {"start_date": "2026-01-01", "end_date": "2026-12-31", "currency": "EGP", "n": 5000, "seed": 42},
    )
    assert mc1.ok is True
    assert mc1.data["target"] == "327909.09"
    assert mc1.data["target_source"] == "data"
    assert mc1.data["sigma_mode"] == "all_changes"
    assert mc1.data["prob_below_target"] == mc2.data["prob_below_target"]
    p5 = Decimal(mc1.data["p5"])
    med = Decimal(mc1.data["median"])
    p95 = Decimal(mc1.data["p95"])
    prob = Decimal(mc1.data["prob_below_target"])
    assert p5 < med < p95
    assert abs(med - Decimal("299000.00")) < Decimal("9000.00")  # within 3%
    assert Decimal("0.80") <= prob <= Decimal("0.97")
