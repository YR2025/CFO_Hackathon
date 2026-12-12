"""
SmartLedger CFO Agent v1.2 Benchmark Runner (TEST-11).

Runs 20 realistic financial questions comparing `boardroom` vs `single_agent` modes
in deterministic_fallback, measuring real elapsed_ms, evidence coverage, and raw
ungrounded numbers (target: 0).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
import statistics
import time
import uuid

from app.api.deps import TenantContext
from app.models.company import Company, CompanyMembership, User
from app.services.cfo_agent import run_agent
from app.services.cfo_agent.contracts import CFOAgentRunCreateRequest, DecisionSpec
from app.services.cfo_agent.mock_tools import MockToolRegistry

QUESTIONS: list[tuple[str, DecisionSpec | None]] = [
    ("ما إجمالي الإيرادات والمصروفات وصافي الربح في ديسمبر؟", None),
    ("ليه الربح قل في ديسمبر مقارنة بنوفمبر؟", None),
    ("ليه مصروفات Marketing زادت في ديسمبر؟", None),
    ("هل نقلل مصروفات Marketing بنسبة 15%؟", DecisionSpec(category="Marketing", change_pct=Decimal("-15"))),
    ("ما أكبر انحراف عن الموازنة في ديسمبر؟", None),
    ("ما أثر خفض Operations بنسبة 10%؟", DecisionSpec(category="Operations", change_pct=Decimal("-10"))),
    ("قارن الإيرادات في ديسمبر مقابل نوفمبر", None),
    ("قارن المصروفات في ديسمبر مقابل نوفمبر", None),
    ("ما هو هامش صافي الربح في ديسمبر؟", None),
    ("هل توجد شذوذات إحصائية في Marketing؟", None),
    ("What drove the profit drop in December?", None),
    ("Should we cut Marketing spend by 15%?", DecisionSpec(category="Marketing", change_pct=Decimal("-15"))),
    ("Which expense category exceeded budget most?", None),
    ("What is our closing cash balance in December?", None),
    ("Compare December vs November operating profit", None),
    ("Identify top cost concentration (Pareto 80/20)", None),
    ("Forecast next 3 months revenue and profit", None),
    ("Run Monte Carlo downside profit risk check", None),
    ("What is the sensitivity of profit to a 10% swing?", None),
    ("Propose a lower-impact alternative to flat Marketing cuts", DecisionSpec(category="Marketing", change_pct=Decimal("-15"))),
]


def _make_dummy_ctx() -> TenantContext:
    cid = uuid.uuid4()
    uid = uuid.uuid4()
    user = User(id=uid, email="bench@smartledger.local", full_name="Benchmark", password_hash="x", is_active=True)
    company = Company(id=cid, name="Delta Benchmark", slug="delta-bench", base_currency="EGP", fiscal_year_start_month=1, is_demo=True)
    membership = CompanyMembership(company_id=cid, user_id=uid, role="owner")
    return TenantContext(user=user, company=company, membership=membership)


def main() -> None:
    ctx = _make_dummy_ctx()
    reg = MockToolRegistry()

    for mode in ("boardroom", "single_agent"):
        latencies: list[int] = []
        facts_counts: list[int] = []
        evidence_counts: list[int] = []
        unverified = 0

        for idx, (q, dec) in enumerate(QUESTIONS):
            # 5 repetitions for the first 3 core questions, 1 for the remaining 17
            reps = 5 if idx < 3 else 1
            for _ in range(reps):
                t0 = time.perf_counter()
                res = run_agent(
                    None,
                    ctx,
                    CFOAgentRunCreateRequest(
                        objective=q,
                        start_date=date(2026, 12, 1),
                        end_date=date(2026, 12, 31),
                        currency="EGP",
                        decision=dec,
                        mode=mode,  # type: ignore[arg-type]
                    ),
                    tool_registry=reg,
                )
                elapsed = int((time.perf_counter() - t0) * 1000)
                latencies.append(elapsed)
                facts_counts.append(len(res.facts))
                evidence_counts.append(len(res.tool_calls))
                if any(not a.accepted for a in res.agents):
                    unverified += 1

        p50 = int(statistics.median(latencies))
        p95 = int(sorted(latencies)[int(0.95 * (len(latencies) - 1))])
        print(
            f"mode={mode:12s} | runs={len(latencies):2d} | p50={p50:3d}ms | p95={p95:3d}ms | "
            f"avg_facts={statistics.mean(facts_counts):.1f} | avg_tools={statistics.mean(evidence_counts):.1f} | "
            f"unverified_claims={unverified}"
        )


if __name__ == "__main__":
    main()
