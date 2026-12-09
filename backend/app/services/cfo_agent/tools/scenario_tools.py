"""
Deterministic Scenario & Operations-Research tools (pure Python, zero extra dependencies).

M2: `simulate_change`
M3: `budget_optimize`, `monte_carlo`, `what_if`, `sensitivity`, `roi_analysis`
"""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.services.analytics import FinancialAnalyticsService, HUNDRED, ZERO, d_quant, d_str, pct_str
from app.services.cfo_agent.contracts import PeriodWindow, ToolEvidence, ToolResult
from app.services.cfo_agent.tool_registry import ToolRegistry
from app.services.cfo_agent.tool_schemas import SimulateChangeArgs


def simulate_change_tool(
    db: Session,
    ctx: TenantContext,
    args: SimulateChangeArgs,
) -> ToolResult:
    """
    Simulate a percentage change to an expense category (or department) on real baseline data.

    Formulas (Decimal, ROUND_HALF_UP):
      expense_delta   = baseline_spend * (change_pct / 100)
      direct_savings  = -expense_delta
      revenue_impact  = expense_delta * revenue_coefficient
      projected_profit = baseline_profit + direct_savings + revenue_impact
    """
    selected_currency = (args.currency or ctx.company.base_currency).upper()
    period = PeriodWindow(start_date=args.start_date, end_date=args.end_date)

    ov = FinancialAnalyticsService.get_overview(
        db=db,
        company=ctx.company,
        start_date=args.start_date,
        end_date=args.end_date,
        currency=selected_currency,
    )
    exp = FinancialAnalyticsService.get_expense_analytics(
        db=db,
        company=ctx.company,
        start_date=args.start_date,
        end_date=args.end_date,
        currency=selected_currency,
    )

    needle = args.category.strip().lower()
    matched = next((item for item in exp.by_category if item.name.strip().lower() == needle), None)
    matched_dim = "category"
    if matched is None:
        matched = next((item for item in exp.by_department if item.name.strip().lower() == needle), None)
        matched_dim = "department"

    if matched is None:
        return ToolResult(
            tool_name="simulate_change",
            ok=False,
            currency=selected_currency,
            period=period,
            error_code="category_not_found",
            error_message=(
                f"Expense category or department '{args.category}' not found in {selected_currency} "
                f"for {args.start_date.isoformat()} to {args.end_date.isoformat()}."
            ),
        )

    baseline_spend = d_quant(Decimal(matched.amount))
    baseline_revenue = d_quant(Decimal(ov.total_revenue))
    baseline_expenses = d_quant(Decimal(ov.total_expenses))
    baseline_profit = d_quant(Decimal(ov.net_profit))

    change_pct = d_quant(args.change_pct)
    rev_coeff = d_quant(args.revenue_coefficient)

    expense_delta = d_quant(baseline_spend * (change_pct / HUNDRED))
    new_category_spend = d_quant(baseline_spend + expense_delta)
    direct_savings = d_quant(-expense_delta)
    revenue_impact = d_quant(expense_delta * rev_coeff)
    projected_revenue = d_quant(baseline_revenue + revenue_impact)
    projected_expenses = d_quant(baseline_expenses + expense_delta)
    projected_profit = d_quant(baseline_profit + direct_savings + revenue_impact)
    net_profit_impact = d_quant(projected_profit - baseline_profit)
    profit_impact_pct = pct_str(net_profit_impact, baseline_profit)

    warnings: list[str] = [
        f"SIMULATED OUTPUT — Assumption: revenue_coefficient = {d_str(rev_coeff)} "
        "(0.00 models direct cost change with zero modeled revenue elasticity; non-zero values "
        "assume linear revenue sensitivity and are illustrative, not observed fact)."
    ]
    if ov.currency_warning:
        warnings.append(ov.currency_warning)
    if profit_impact_pct is None:
        warnings.append("Profit impact percentage is null because baseline net profit is 0.00.")

    data = {
        "result_type": "simulated",
        "currency": selected_currency,
        "dimension": matched_dim,
        "category": matched.name,
        "change_pct": d_str(change_pct),
        "revenue_coefficient": d_str(rev_coeff),
        "baseline_category_spend": d_str(baseline_spend),
        "projected_category_spend": d_str(new_category_spend),
        "expense_delta": d_str(expense_delta),
        "direct_savings": d_str(direct_savings),
        "revenue_impact": d_str(revenue_impact),
        "baseline_revenue": d_str(baseline_revenue),
        "projected_revenue": d_str(projected_revenue),
        "baseline_expenses": d_str(baseline_expenses),
        "projected_expenses": d_str(projected_expenses),
        "baseline_profit": d_str(baseline_profit),
        "projected_profit": d_str(projected_profit),
        "net_profit_impact": d_str(net_profit_impact),
        "profit_impact_pct": profit_impact_pct,
    }

    summary = (
        f"Simulated {matched.name} {d_str(change_pct)}% ({selected_currency}, "
        f"revenue_coefficient={d_str(rev_coeff)}): baseline {d_str(baseline_spend)}, "
        f"direct savings {d_str(direct_savings)}, revenue impact {d_str(revenue_impact)}, "
        f"projected profit {d_str(projected_profit)} (vs baseline {d_str(baseline_profit)})."
    )

    return ToolResult(
        tool_name="simulate_change",
        ok=True,
        currency=selected_currency,
        period=period,
        summary=summary,
        data=data,
        evidence=[
            ToolEvidence(
                source_type="scenario_simulation",
                label=f"Simulate {matched.name} {d_str(change_pct)}% ({selected_currency})",
                record_ids=[],
                metrics={
                    "baseline_category_spend": d_str(baseline_spend),
                    "expense_delta": d_str(expense_delta),
                    "direct_savings": d_str(direct_savings),
                    "revenue_coefficient": d_str(rev_coeff),
                    "revenue_impact": d_str(revenue_impact),
                    "baseline_profit": d_str(baseline_profit),
                    "projected_profit": d_str(projected_profit),
                    "net_profit_impact": d_str(net_profit_impact),
                },
            )
        ],
        warnings=warnings,
    )


def register_scenario_tools(registry: ToolRegistry) -> None:
    registry.register(
        name="simulate_change",
        description=(
            "Simulate a percentage change to an expense category/department using real "
            "FinancialAnalyticsService baselines and an explicitly disclosed revenue_coefficient."
        ),
        input_schema=SimulateChangeArgs,
        handler=simulate_change_tool,
    )
