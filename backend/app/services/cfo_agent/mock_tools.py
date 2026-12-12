"""
Contract-compliant MockToolRegistry for Person 1 parallel development.

Implements `ToolRegistryProtocol` using exact v1.1 `TOOL_NAMES`, `ToolResult`,
and Delta demo scenario ground-truth values from Master Guide Section 11.6.
Drop-in replaceable with P2's real `ToolRegistry` without changing runtime interfaces.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import random
import statistics
from typing import Any

from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.services.cfo_agent.contracts import (
    TOOL_NAMES,
    TOOL_NAMES_SET,
    PeriodWindow,
    ToolEvidence,
    ToolResult,
)

# Delta Demo Scenario Monthly Ground Truth (full EGP, posted)
DELTA_MONTHLY: dict[tuple[int, int], dict[str, Any]] = {
    (2026, 11): {
        "revenue": Decimal("1170000.00"),
        "expenses": Decimal("817000.00"),
        "profit": Decimal("353000.00"),
        "cash_balance": Decimal("1420000.00"),
        "categories": {
            "Marketing": Decimal("153000.00"),
            "Operations": Decimal("303000.00"),
            "IT": Decimal("59000.00"),
            "Admin": Decimal("50000.00"),
            "Salaries": Decimal("252000.00"),
        },
        "budgets": {
            "Marketing": Decimal("155000.00"),
            "Operations": Decimal("305000.00"),
            "IT": Decimal("62000.00"),
            "Admin": Decimal("51000.00"),
            "Salaries": Decimal("252000.00"),
        },
    },
    (2026, 12): {
        "revenue": Decimal("1205000.00"),
        "expenses": Decimal("906000.00"),
        "profit": Decimal("299000.00"),
        "cash_balance": Decimal("1685000.00"),
        "categories": {
            "Marketing": Decimal("214000.00"),
            "Operations": Decimal("327000.00"),
            "IT": Decimal("65000.00"),
            "Admin": Decimal("49000.00"),
            "Salaries": Decimal("251000.00"),
        },
        "budgets": {
            "Marketing": Decimal("155000.00"),
            "Operations": Decimal("305000.00"),
            "IT": Decimal("62000.00"),
            "Admin": Decimal("51000.00"),
            "Salaries": Decimal("252000.00"),
        },
    },
}


def _d(val: Decimal | int | float | str) -> Decimal:
    return Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _ds(val: Decimal | int | float | str) -> str:
    return f"{_d(val):.2f}"


def _pct(num: Decimal, denom: Decimal) -> str | None:
    if denom == Decimal("0"):
        return None
    return _ds((num / denom) * Decimal("100"))


def _parse_date(val: Any, fallback: date) -> date:
    if isinstance(val, date):
        return val
    if isinstance(val, str) and val.strip():
        return date.fromisoformat(val.strip()[:10])
    return fallback


class MockToolRegistry:
    """
    Deterministic mock implementation of P2's ToolRegistry.
    Allows optional `empty_company_ids` or `failing_tools` injection for testing.
    """

    def __init__(
        self,
        *,
        empty_mode: bool = False,
        failing_tools: set[str] | None = None,
    ) -> None:
        self.empty_mode = empty_mode
        self.failing_tools = set(failing_tools or set())

    def list(self) -> list[dict[str, Any]]:
        return [
            {
                "name": name,
                "description": f"Deterministic SmartLedger financial tool: {name}",
                "parameters": {"type": "object"},
            }
            for name in TOOL_NAMES
        ]

    def execute_tool(
        self,
        db: Session | None,
        ctx: TenantContext,
        name: str,
        raw_args: dict[str, Any],
    ) -> ToolResult:
        if "company_id" in raw_args:
            return ToolResult(
                tool_name=name,
                ok=False,
                error_code="invalid_args",
                error_message="company_id is injected by TenantContext and must not appear in tool arguments.",
            )

        if name not in TOOL_NAMES_SET:
            return ToolResult(
                tool_name=name,
                ok=False,
                error_code="unknown_tool",
                error_message=f"Tool '{name}' is not registered in ToolRegistry.",
            )

        if name in self.failing_tools:
            return ToolResult(
                tool_name=name,
                ok=False,
                error_code="tool_execution_error",
                error_message=f"Simulated failure in tool '{name}'.",
            )

        currency = str(raw_args.get("currency") or getattr(ctx.company, "base_currency", "EGP")).upper()
        start_d = _parse_date(raw_args.get("start_date") or raw_args.get("period_b_start"), date(2026, 12, 1))
        end_d = _parse_date(raw_args.get("end_date") or raw_args.get("period_b_end"), date(2026, 12, 31))
        period = PeriodWindow(start_date=start_d, end_date=end_d)

        if self.empty_mode:
            return ToolResult(
                tool_name=name,
                ok=True,
                currency=currency,
                period=period,
                summary=f"No posted financial records found for {currency} in {start_d} to {end_d}.",
                data={"has_data": False, "total_revenue": "0.00", "total_expenses": "0.00", "net_profit": "0.00"},
                evidence=[],
                warnings=["No posted financial data available for the requested period and currency."],
            )

        month_data = DELTA_MONTHLY.get((end_d.year, end_d.month), DELTA_MONTHLY[(2026, 12)])
        prev_data = DELTA_MONTHLY.get((2026, 11))

        if name == "estimate_marketing_response":
            cat = str(raw_args.get("category") or "Marketing")
            return ToolResult(
                tool_name=name,
                ok=True,
                currency=currency,
                period=period,
                summary=f"Estimated {cat} OLS slope ({currency}, 11 monthly deltas): rho_hat=0.4427, naive_last_ratio=0.5738, top_point_share=0.8929, reliable=False.",
                data={
                    "result_type": "estimated",
                    "source": "data_estimate",
                    "category": cat,
                    "rho_hat": "0.4427",
                    "rho_hat_exact": str(Decimal("1500") / Decimal("3388")),
                    "n_points": 11,
                    "naive_last_ratio": "0.5738",
                    "top_point_share": "0.8929",
                    "reliable": False,
                },
                evidence=[
                    ToolEvidence(
                        source_type="marketing_response_ols",
                        label=f"OLS Spend-to-Revenue Estimate: {cat} ({currency})",
                        record_ids=[],
                        metrics={
                            "rho_hat": "0.4427",
                            "n_points": 11,
                            "naive_last_ratio": "0.5738",
                            "top_point_share": "0.8929",
                            "reliable": False,
                        },
                    )
                ],
                warnings=[
                    "Correlational OLS estimate only, not causal.",
                    "Unreliable estimate (n_points=11 < 23, top_point_share=0.8929 > 0.50).",
                ],
            )

        if name == "get_change_drivers":
            cat = str(raw_args.get("category") or "Marketing")
            group_by = str(raw_args.get("group_by") or "vendor")
            items = [
                {
                    "label": "Digital Ads Co",
                    "previous": "70000.00",
                    "current": "118000.00",
                    "delta": "48000.00",
                    "share_of_change_pct": "78.69",
                    "record_ids": ["mock-tx-da-1"],
                },
                {
                    "label": "Events Agency",
                    "previous": "45000.00",
                    "current": "58000.00",
                    "delta": "13000.00",
                    "share_of_change_pct": "21.31",
                    "record_ids": ["mock-tx-ev-1"],
                },
                {
                    "label": "Print & PR",
                    "previous": "38000.00",
                    "current": "38000.00",
                    "delta": "0.00",
                    "share_of_change_pct": "0.00",
                    "record_ids": ["mock-tx-pr-1"],
                },
            ]
            return ToolResult(
                tool_name=name,
                ok=True,
                currency=currency,
                period=period,
                summary=f"Change drivers for expenses ({cat}) by {group_by}: total delta 61000.00, top driver 'Digital Ads Co' (48000.00).",
                data={
                    "metric": str(raw_args.get("metric") or "expenses"),
                    "category": cat,
                    "group_by": group_by,
                    "total_previous": "153000.00",
                    "total_current": "214000.00",
                    "total_delta": "61000.00",
                    "items": items,
                    "top_driver": items[0],
                },
                evidence=[
                    ToolEvidence(
                        source_type="analytics_change_drivers",
                        label=f"Change Drivers: {cat} by {group_by} ({currency})",
                        record_ids=["mock-tx-da-1", "mock-tx-ev-1"],
                        metrics={
                            "total_delta": "61000.00",
                            "top_driver_label": "Digital Ads Co",
                            "top_driver_delta": "48000.00",
                        },
                    )
                ],
            )

        if name == "get_executive_overview":
            rev = month_data["revenue"]
            exp = month_data["expenses"]
            prof = month_data["profit"]
            margin = _pct(prof, rev)
            cash = month_data["cash_balance"]
            return ToolResult(
                tool_name=name,
                ok=True,
                currency=currency,
                period=period,
                summary=f"Overview ({currency}, {start_d}..{end_d}): revenue {_ds(rev)}, expenses {_ds(exp)}, net profit {_ds(prof)}.",
                data={
                    "has_data": True,
                    "total_revenue": _ds(rev),
                    "operating_revenue": _ds(rev),
                    "total_expenses": _ds(exp),
                    "operating_expenses": _ds(exp),
                    "operating_profit": _ds(prof),
                    "net_profit": _ds(prof),
                    "profit_margin_pct": margin,
                    "cash_balance": _ds(cash),
                    "accounts_receivable": "95000.00",
                    "accounts_payable": "62000.00",
                },
                evidence=[
                    ToolEvidence(
                        source_type="analytics_overview",
                        label=f"Executive Overview ({currency}, {start_d} to {end_d})",
                        record_ids=[],
                        metrics={
                            "total_revenue": _ds(rev),
                            "total_expenses": _ds(exp),
                            "net_profit": _ds(prof),
                            "profit_margin_pct": margin,
                            "cash_balance": _ds(cash),
                        },
                    )
                ],
            )

        if name == "get_revenue_breakdown":
            rev = month_data["revenue"]
            return ToolResult(
                tool_name=name,
                ok=True,
                currency=currency,
                period=period,
                summary=f"Total revenue ({currency}): {_ds(rev)}.",
                data={
                    "has_data": True,
                    "total_revenue": _ds(rev),
                    "by_category": [
                        {"name": "Product Sales", "amount": _ds(rev * Decimal("0.75")), "share_pct": "75.00"},
                        {"name": "Services", "amount": _ds(rev * Decimal("0.25")), "share_pct": "25.00"},
                    ],
                },
                evidence=[
                    ToolEvidence(
                        source_type="analytics_revenue",
                        label=f"Revenue Breakdown ({currency}, {start_d} to {end_d})",
                        metrics={"total_revenue": _ds(rev)},
                    )
                ],
            )

        if name == "get_expense_breakdown":
            exp = month_data["expenses"]
            cats = month_data["categories"]
            items = [
                {"name": k, "amount": _ds(v), "share_pct": _pct(v, exp)}
                for k, v in sorted(cats.items(), key=lambda kv: kv[1], reverse=True)
            ]
            metrics = {"total_expenses": _ds(exp), **{k: _ds(v) for k, v in cats.items()}}
            return ToolResult(
                tool_name=name,
                ok=True,
                currency=currency,
                period=period,
                summary=f"Expenses ({currency}, {start_d}..{end_d}): total {_ds(exp)}; Marketing {_ds(cats['Marketing'])}, Operations {_ds(cats['Operations'])}.",
                data={"has_data": True, "total_expenses": _ds(exp), "by_category": items},
                evidence=[
                    ToolEvidence(
                        source_type="analytics_expenses",
                        label=f"Expense Breakdown ({currency}, {start_d} to {end_d})",
                        metrics=metrics,
                    )
                ],
            )

        if name == "get_budget_variance":
            cats = month_data["categories"]
            buds = month_data["budgets"]
            tot_act = sum(cats.values(), Decimal("0.00"))
            tot_bud = sum(buds.values(), Decimal("0.00"))
            tot_var = tot_act - tot_bud
            lines = []
            metrics: dict[str, Any] = {
                "actual_expenses": _ds(tot_act),
                "budgeted_expenses": _ds(tot_bud),
                "expense_variance": _ds(tot_var),
                "expense_variance_pct": _pct(tot_var, tot_bud),
            }
            for cat in ("Marketing", "Operations", "IT", "Admin", "Salaries"):
                act = cats[cat]
                bud = buds[cat]
                var = act - bud
                lines.append({
                    "category": cat,
                    "actual": _ds(act),
                    "budget": _ds(bud),
                    "variance": _ds(var),
                    "variance_pct": _pct(var, bud),
                    "favorable": var <= 0,
                })
                metrics[f"{cat}_actual"] = _ds(act)
                metrics[f"{cat}_budget"] = _ds(bud)
                metrics[f"{cat}_variance"] = _ds(var)
            return ToolResult(
                tool_name=name,
                ok=True,
                currency=currency,
                period=period,
                summary=f"Budget variance ({currency}): actual {_ds(tot_act)} vs budget {_ds(tot_bud)} (variance +{_ds(tot_var)}).",
                data={
                    "has_budget": True,
                    "actual_expenses": _ds(tot_act),
                    "budgeted_expenses": _ds(tot_bud),
                    "expense_variance": _ds(tot_var),
                    "expense_variance_pct": _pct(tot_var, tot_bud),
                    "lines": lines,
                },
                evidence=[
                    ToolEvidence(
                        source_type="budget_vs_actual",
                        label=f"Budget Variance ({currency}, {start_d} to {end_d})",
                        metrics=metrics,
                    )
                ],
            )

        if name == "compare_periods":
            scope = str(raw_args.get("metric_scope") or "profit").lower()
            pa = prev_data
            pb = month_data
            if scope == "revenue":
                va, vb = pa["revenue"], pb["revenue"]
            elif scope == "expenses":
                va, vb = pa["expenses"], pb["expenses"]
            elif scope in ("profit", "net_profit"):
                va, vb = pa["profit"], pb["profit"]
            else:
                cat_match = next((k for k in pb["categories"] if k.lower() == scope), None)
                if cat_match is None:
                    return ToolResult(
                        tool_name=name,
                        ok=False,
                        currency=currency,
                        period=period,
                        error_code="category_not_found",
                        error_message=f"Unknown metric_scope/category '{scope}'.",
                    )
                va, vb = pa["categories"][cat_match], pb["categories"][cat_match]
            delta = vb - va
            pct = _pct(delta, va)
            return ToolResult(
                tool_name=name,
                ok=True,
                currency=currency,
                period=period,
                summary=f"Period comparison ({scope}, {currency}): {_ds(va)} -> {_ds(vb)} (delta {_ds(delta)}, {pct}%).",
                data={
                    "metric_scope": scope,
                    "period_a_value": _ds(va),
                    "period_b_value": _ds(vb),
                    "delta": _ds(delta),
                    "delta_pct": pct,
                },
                evidence=[
                    ToolEvidence(
                        source_type="period_comparison",
                        label=f"Compare {scope} ({currency})",
                        metrics={
                            "period_a_value": _ds(va),
                            "period_b_value": _ds(vb),
                            "delta": _ds(delta),
                            "delta_pct": pct,
                        },
                    )
                ],
            )

        if name == "get_waterfall":
            pa = prev_data
            pb = month_data
            rev_delta = pb["revenue"] - pa["revenue"]
            cat_deltas = [
                (cat, -(pb["categories"][cat] - pa["categories"][cat]))
                for cat in pb["categories"]
            ]
            cat_deltas.sort(key=lambda item: item[1])
            items = [
                {"label": "Previous Profit", "type": "start", "value": _ds(pa["profit"])},
                {"label": "Revenue", "type": "delta", "value": _ds(rev_delta)},
                *[{"label": cat, "type": "delta", "value": _ds(val)} for cat, val in cat_deltas],
                {"label": "Current Profit", "type": "end", "value": _ds(pb["profit"])},
            ]
            metrics = {
                "start_profit": _ds(pa["profit"]),
                "end_profit": _ds(pb["profit"]),
                "profit_delta": _ds(pb["profit"] - pa["profit"]),
                "Revenue": _ds(rev_delta),
                **{cat: _ds(val) for cat, val in cat_deltas},
            }
            return ToolResult(
                tool_name=name,
                ok=True,
                currency=currency,
                period=period,
                summary=f"Profit waterfall ({currency}): {_ds(pa['profit'])} -> {_ds(pb['profit'])}; top negative driver Marketing {_ds(cat_deltas[0][1])}.",
                data={"items": items, "start_profit": _ds(pa["profit"]), "end_profit": _ds(pb["profit"])},
                evidence=[
                    ToolEvidence(
                        source_type="profit_waterfall",
                        label=f"Profit Waterfall ({currency})",
                        metrics=metrics,
                    )
                ],
            )

        if name == "simulate_change":
            cat = str(raw_args.get("category") or "Marketing")
            change_pct = Decimal(str(raw_args.get("change_pct", "-15")))
            rev_coeff = Decimal(str(raw_args.get("revenue_coefficient", "0")))
            cat_key = next((k for k in month_data["categories"] if k.lower() == cat.lower()), None)
            if cat_key is None:
                return ToolResult(
                    tool_name=name,
                    ok=False,
                    currency=currency,
                    period=period,
                    error_code="category_not_found",
                    error_message=f"Category '{cat}' not found.",
                )
            base_cat = month_data["categories"][cat_key]
            expense_change = _d(base_cat * (change_pct / Decimal("100")))
            savings = -expense_change
            revenue_impact = _d(expense_change * rev_coeff)
            new_profit = _d(month_data["profit"] + savings + revenue_impact)
            return ToolResult(
                tool_name=name,
                ok=True,
                currency=currency,
                period=period,
                summary=f"Simulate {cat_key} {change_pct}% ({currency}): baseline {_ds(base_cat)}, impact {_ds(savings)}, new profit {_ds(new_profit)}.",
                data={
                    "category": cat_key,
                    "change_pct": _ds(change_pct),
                    "baseline_category_spend": _ds(base_cat),
                    "expense_delta": _ds(expense_change),
                    "direct_savings": _ds(savings),
                    "revenue_coefficient": _ds(rev_coeff),
                    "revenue_impact": _ds(revenue_impact),
                    "baseline_profit": _ds(month_data["profit"]),
                    "projected_profit": _ds(new_profit),
                },
                evidence=[
                    ToolEvidence(
                        source_type="scenario_simulation",
                        label=f"Simulate {cat_key} ({change_pct}%)",
                        metrics={
                            "baseline_category_spend": _ds(base_cat),
                            "direct_savings": _ds(savings),
                            "projected_profit": _ds(new_profit),
                            "revenue_coefficient": _ds(rev_coeff),
                        },
                    )
                ],
                warnings=[f"Assumption: revenue_coefficient = {_ds(rev_coeff)} (default 0 means no modeled revenue loss)."],
            )

        if name == "get_cash_flow_analysis":
            return ToolResult(
                tool_name=name,
                ok=True,
                currency=currency,
                period=period,
                summary=f"Cash flow ({currency}): closing balance {_ds(month_data['cash_balance'])}.",
                data={
                    "opening_balance": "1420000.00",
                    "total_inflows": "1150000.00",
                    "total_outflows": "885000.00",
                    "net_cash_flow": "265000.00",
                    "closing_balance": _ds(month_data["cash_balance"]),
                },
                evidence=[
                    ToolEvidence(
                        source_type="cash_flow",
                        label=f"Cash Flow ({currency}, {start_d} to {end_d})",
                        metrics={"closing_balance": _ds(month_data["cash_balance"]), "net_cash_flow": "265000.00"},
                    )
                ],
            )

        if name == "get_pnl_summary":
            return ToolResult(
                tool_name=name,
                ok=True,
                currency=currency,
                period=period,
                summary=f"P&L ({currency}): Revenue {_ds(month_data['revenue'])}, Expenses {_ds(month_data['expenses'])}, Net Profit {_ds(month_data['profit'])}.",
                data={
                    "total_revenue": _ds(month_data["revenue"]),
                    "total_expenses": _ds(month_data["expenses"]),
                    "net_profit": _ds(month_data["profit"]),
                },
                evidence=[
                    ToolEvidence(
                        source_type="pnl_report",
                        label=f"P&L Summary ({currency})",
                        metrics={"net_profit": _ds(month_data["profit"])},
                    )
                ],
            )

        if name == "get_company_dimensions":
            return ToolResult(
                tool_name=name,
                ok=True,
                currency=currency,
                period=period,
                summary="Available expense categories: Marketing, Operations, IT, Admin, Salaries.",
                data={
                    "departments": ["Marketing", "Operations", "IT", "Admin", "Finance"],
                    "categories": ["Marketing", "Operations", "IT", "Admin", "Salaries", "Product Sales", "Services"],
                    "accounts": ["Main Operating Bank"],
                },
                evidence=[ToolEvidence(source_type="dimensions", label="Company Dimensions", metrics={"category_count": 7})],
            )

        if name == "inspect_data_quality":
            return ToolResult(
                tool_name=name,
                ok=True,
                currency=currency,
                period=period,
                summary="Data quality check: 0 draft/void posted conflicts; 3 duplicate rows rejected during import.",
                data={
                    "draft_count": 0,
                    "void_count": 0,
                    "pending_count": 0,
                    "uncategorized_count": 0,
                    "duplicate_rows_rejected": 3,
                    "currencies_detected": [currency],
                },
                evidence=[ToolEvidence(source_type="data_quality", label="Data Quality Summary", metrics={"duplicate_rows_rejected": 3})],
            )

        if name in ("search_transactions", "get_transaction_detail"):
            return ToolResult(
                tool_name=name,
                ok=True,
                currency=currency,
                period=period,
                summary="Returned posted transactions matching filter.",
                data={
                    "items": [
                        {
                            "id": "tx-mkt-001",
                            "date": "2026-12-18",
                            "category": "Marketing",
                            "description": "Q4 Digital Campaign Surge",
                            "amount": "61000.00",
                            "currency": currency,
                            "status": "posted",
                        }
                    ]
                },
                evidence=[
                    ToolEvidence(
                        source_type="transactions",
                        label="Posted Transactions Sample",
                        record_ids=["tx-mkt-001"],
                        metrics={"top_transaction_amount": "61000.00"},
                    )
                ],
            )

        if name == "budget_optimize":
            channels = [
                ("Digital", Decimal("2.9"), Decimal("40"), Decimal("90")),
                ("Partnerships", Decimal("3.4"), Decimal("30"), Decimal("100")),
                ("Events", Decimal("1.8"), Decimal("20"), Decimal("60")),
            ]
            total = Decimal(str(raw_args.get("total", "215")))
            alloc = {n: lo for n, _, lo, _ in channels}
            left = total - sum(alloc.values(), Decimal("0"))
            if left < 0:
                return ToolResult(
                    tool_name=name,
                    ok=False,
                    currency=currency,
                    period=period,
                    error_code="infeasible",
                    error_message="Minimum channel bounds exceed total budget.",
                )
            for n, r, lo, hi in sorted(channels, key=lambda c: c[1], reverse=True):
                if r <= 0:
                    break
                add = min(hi - lo, left)
                alloc[n] += add
                left -= add
            ret = sum(alloc[n] * r for n, r, _, _ in channels)
            return ToolResult(
                tool_name=name,
                ok=True,
                currency=currency,
                period=period,
                summary=f"Optimal allocation: Partnerships {_ds(alloc['Partnerships'])}, Digital {_ds(alloc['Digital'])}, Events {_ds(alloc['Events'])}; expected return {_ds(ret)}.",
                data={
                    "allocations": {k: _ds(v) for k, v in alloc.items()},
                    "expected_return": _ds(ret),
                    "shadow_price": "1.80",
                },
                evidence=[
                    ToolEvidence(
                        source_type="budget_optimize",
                        label="Greedy Bounded LP Allocation",
                        metrics={"expected_return": _ds(ret), "Digital": _ds(alloc["Digital"]), "Partnerships": _ds(alloc["Partnerships"]), "Events": _ds(alloc["Events"])},
                    )
                ],
                warnings=["Greedy LP valid for single-budget constraint with channel bounds; return coefficients are illustrative assumptions."],
            )

        if name == "monte_carlo":
            n_iter = int(raw_args.get("n", 5000))
            seed = int(raw_args.get("seed", 42))
            target = float(raw_args.get("target", 320000.0))
            rng = random.Random(seed)
            r_mean, r_sd = 1205000.0, 45000.0
            e_mean, e_sd = 906000.0, 38000.0
            samples = sorted(rng.gauss(r_mean, r_sd) - rng.gauss(e_mean, e_sd) for _ in range(n_iter))
            med = statistics.median(samples)
            p5 = samples[int(0.05 * n_iter)]
            p95 = samples[int(0.95 * n_iter)]
            prob_below = sum(x < target for x in samples) / n_iter * 100.0
            return ToolResult(
                tool_name=name,
                ok=True,
                currency=currency,
                period=period,
                summary=f"Monte Carlo (n={n_iter}, seed={seed}): median {_ds(med)}, p5 {_ds(p5)}, p95 {_ds(p95)}, P(<target) {_ds(prob_below)}%.",
                data={
                    "median": _ds(med),
                    "p5": _ds(p5),
                    "p95": _ds(p95),
                    "prob_below_target_pct": _ds(prob_below),
                    "target": _ds(target),
                    "seed": seed,
                    "n": n_iter,
                },
                evidence=[
                    ToolEvidence(
                        source_type="monte_carlo",
                        label=f"Monte Carlo (seed={seed})",
                        metrics={"median": _ds(med), "p5": _ds(p5), "p95": _ds(p95), "prob_below_target_pct": _ds(prob_below)},
                    )
                ],
                warnings=["Monte Carlo assumes independent Gaussian monthly revenue and expense variation."],
            )

        if name == "pareto":
            cats = month_data["categories"]
            total_exp = sum(cats.values(), Decimal("0.00"))
            ranked = sorted(cats.items(), key=lambda kv: kv[1], reverse=True)
            cum = Decimal("0.00")
            items = []
            for k, v in ranked:
                cum += v
                items.append({"name": k, "amount": _ds(v), "share_pct": _pct(v, total_exp), "cumulative_pct": _pct(cum, total_exp)})
            return ToolResult(
                tool_name=name,
                ok=True,
                currency=currency,
                period=period,
                summary=f"Pareto 80/20 ({currency}): top 3 categories represent {items[2]['cumulative_pct']}% of expenses.",
                data={"items": items, "total": _ds(total_exp)},
                evidence=[ToolEvidence(source_type="pareto", label="Pareto 80/20", metrics={"top_3_cumulative_pct": items[2]["cumulative_pct"]})],
            )

        if name == "spc_check":
            return ToolResult(
                tool_name=name,
                ok=True,
                currency=currency,
                period=period,
                summary="SPC I-MR check: Marketing (214,000.00) breached Upper Control Limit (175,000.00).",
                data={"mean": "153000.00", "ucl": "175000.00", "lcl": "131000.00", "anomalies": [{"category": "Marketing", "value": "214000.00"}]},
                evidence=[ToolEvidence(source_type="spc_imr", label="SPC I-MR Control Limits", metrics={"ucl": "175000.00", "Marketing": "214000.00"})],
            )

        # Remaining analytical tools (forecast, sensitivity, what_if, roi_analysis)
        return ToolResult(
            tool_name=name,
            ok=True,
            currency=currency,
            period=period,
            summary=f"Deterministic analytical output for {name} ({currency}).",
            data={"baseline_profit": _ds(month_data["profit"]), "currency": currency},
            evidence=[ToolEvidence(source_type=name, label=f"{name} ({currency})", metrics={"baseline_profit": _ds(month_data["profit"])})],
            warnings=[f"Default modeling assumptions applied for {name}."],
        )
