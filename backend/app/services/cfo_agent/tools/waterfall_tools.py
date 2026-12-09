"""
Deterministic Profit Bridge Waterfall tool (`get_waterfall`).

Reconciles Period A net profit -> Period B net profit via:
- Start: Period A Net Profit
- Delta 1: Revenue change (`rev_b - rev_a`)
- Expense Deltas: `-(exp_b[dim] - exp_a[dim])` ordered most negative first
- End: Period B Net Profit

Guarantees `abs(start + sum(deltas) - end) <= Decimal("0.01")`.
"""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.schemas.analytics import BreakdownItem
from app.services.analytics import FinancialAnalyticsService, ZERO, d_quant, d_str
from app.services.cfo_agent.contracts import PeriodWindow, ToolEvidence, ToolResult
from app.services.cfo_agent.tool_registry import ToolRegistry
from app.services.cfo_agent.tool_schemas import WaterfallArgs

RECONCILIATION_TOLERANCE = Decimal("0.01")


def _to_amount_map(items: list[BreakdownItem]) -> dict[str, Decimal]:
    result: dict[str, Decimal] = {}
    for item in items:
        name = item.name.strip() or "Uncategorized"
        result[name] = d_quant(result.get(name, ZERO) + d_quant(Decimal(item.amount)))
    return result


def get_waterfall_tool(
    db: Session,
    ctx: TenantContext,
    args: WaterfallArgs,
) -> ToolResult:
    """Build a reconciled profit bridge waterfall from Period A to Period B."""
    selected_currency = args.currency.upper()
    period_a = PeriodWindow(start_date=args.period_a_start, end_date=args.period_a_end)
    period_b = PeriodWindow(start_date=args.period_b_start, end_date=args.period_b_end)

    ov_a = FinancialAnalyticsService.get_overview(
        db=db,
        company=ctx.company,
        start_date=args.period_a_start,
        end_date=args.period_a_end,
        currency=selected_currency,
    )
    ov_b = FinancialAnalyticsService.get_overview(
        db=db,
        company=ctx.company,
        start_date=args.period_b_start,
        end_date=args.period_b_end,
        currency=selected_currency,
    )
    exp_a = FinancialAnalyticsService.get_expense_analytics(
        db=db,
        company=ctx.company,
        start_date=args.period_a_start,
        end_date=args.period_a_end,
        currency=selected_currency,
    )
    exp_b = FinancialAnalyticsService.get_expense_analytics(
        db=db,
        company=ctx.company,
        start_date=args.period_b_start,
        end_date=args.period_b_end,
        currency=selected_currency,
    )

    warnings: list[str] = []
    if ov_b.currency_warning:
        warnings.append(ov_b.currency_warning)
    elif ov_a.currency_warning:
        warnings.append(ov_a.currency_warning)

    has_data = ov_a.has_data or ov_b.has_data
    if not has_data:
        warnings.append(
            f"No posted financial transactions found for {selected_currency} in either period."
        )

    start_profit = d_quant(Decimal(ov_a.net_profit))
    end_profit = d_quant(Decimal(ov_b.net_profit))
    rev_a = d_quant(Decimal(ov_a.total_revenue))
    rev_b = d_quant(Decimal(ov_b.total_revenue))
    rev_delta = d_quant(rev_b - rev_a)

    if args.dimension == "department":
        map_a = _to_amount_map(exp_a.by_department)
        map_b = _to_amount_map(exp_b.by_department)
    else:
        map_a = _to_amount_map(exp_a.by_category)
        map_b = _to_amount_map(exp_b.by_category)

    all_dims = sorted(set(map_a.keys()) | set(map_b.keys()))
    dim_deltas: list[tuple[str, Decimal]] = []
    for dim_name in all_dims:
        # Expense increase hurts profit -> negative contribution to profit bridge
        contribution = d_quant(-(map_b.get(dim_name, ZERO) - map_a.get(dim_name, ZERO)))
        dim_deltas.append((dim_name, contribution))

    # Order most negative profit contribution first (tie-break alphabetically for determinism)
    dim_deltas.sort(key=lambda pair: (pair[1], pair[0]))

    # Compact if there are more expense dimensions than max_bars while preserving exact reconciliation
    max_expense_bars = max(1, args.max_bars - 3)  # reserve start, Revenue, end
    if len(dim_deltas) > max_expense_bars:
        # Keep the largest-magnitude drivers (prioritizing negative drivers) and roll up the rest
        ranked_by_impact = sorted(dim_deltas, key=lambda pair: (-abs(pair[1]), pair[1], pair[0]))
        kept = ranked_by_impact[: max_expense_bars - 1]
        rolled = ranked_by_impact[max_expense_bars - 1 :]
        other_delta = d_quant(sum((val for _, val in rolled), ZERO))
        kept.sort(key=lambda pair: (pair[1], pair[0]))
        dim_deltas = kept + [("Other Expenses", other_delta)]
        warnings.append(
            f"Grouped {len(rolled)} smaller expense {args.dimension}s into 'Other Expenses' "
            "to keep the waterfall compact while preserving exact reconciliation."
        )

    deltas_sum = d_quant(rev_delta + sum((val for _, val in dim_deltas), ZERO))
    reconciled_end = d_quant(start_profit + deltas_sum)
    reconciliation_diff = d_quant(end_profit - reconciled_end)

    if abs(reconciliation_diff) > RECONCILIATION_TOLERANCE:
        return ToolResult(
            tool_name="get_waterfall",
            ok=False,
            currency=selected_currency,
            period=period_b,
            error_code="reconciliation_error",
            error_message=(
                f"Profit waterfall failed reconciliation within +/-{RECONCILIATION_TOLERANCE}: "
                f"start ({d_str(start_profit)}) + deltas ({d_str(deltas_sum)}) = "
                f"{d_str(reconciled_end)} != end ({d_str(end_profit)})."
            ),
        )

    items: list[dict[str, str]] = [
        {"label": "Previous Profit", "type": "start", "value": d_str(start_profit)},
        {"label": "Revenue", "type": "delta", "value": d_str(rev_delta)},
        *[
            {"label": dim_name, "type": "delta", "value": d_str(contrib)}
            for dim_name, contrib in dim_deltas
        ],
        {"label": "Current Profit", "type": "end", "value": d_str(end_profit)},
    ]

    profit_delta = d_quant(end_profit - start_profit)
    metrics: dict[str, object] = {
        "start_profit": d_str(start_profit),
        "end_profit": d_str(end_profit),
        "profit_delta": d_str(profit_delta),
        "Revenue": d_str(rev_delta),
        "reconciliation_diff": d_str(reconciliation_diff),
    }
    for dim_name, contrib in dim_deltas:
        metrics[dim_name] = d_str(contrib)

    top_neg = next(((n, v) for n, v in dim_deltas if v < ZERO), None)
    driver_note = (
        f"; largest negative expense driver: {top_neg[0]} ({d_str(top_neg[1])})"
        if top_neg is not None
        else ""
    )
    summary = (
        f"Profit waterfall ({selected_currency}, {args.period_a_start.isoformat()}..{args.period_a_end.isoformat()} "
        f"-> {args.period_b_start.isoformat()}..{args.period_b_end.isoformat()}): "
        f"{d_str(start_profit)} -> {d_str(end_profit)} (net change {d_str(profit_delta)}, "
        f"Revenue {d_str(rev_delta)}{driver_note})."
    )

    return ToolResult(
        tool_name="get_waterfall",
        ok=True,
        currency=selected_currency,
        period=period_b,
        summary=summary,
        data={
            "has_data": has_data,
            "currency": selected_currency,
            "dimension": args.dimension,
            "period_a": period_a.model_dump(mode="json"),
            "period_b": period_b.model_dump(mode="json"),
            "start_profit": d_str(start_profit),
            "end_profit": d_str(end_profit),
            "profit_delta": d_str(profit_delta),
            "revenue_delta": d_str(rev_delta),
            "reconciled": True,
            "reconciliation_diff": d_str(reconciliation_diff),
            "items": items,
        },
        evidence=[
            ToolEvidence(
                source_type="profit_waterfall",
                label=(
                    f"Profit Waterfall ({selected_currency}, "
                    f"{args.period_a_start.isoformat()}..{args.period_a_end.isoformat()} vs "
                    f"{args.period_b_start.isoformat()}..{args.period_b_end.isoformat()})"
                ),
                record_ids=[],
                metrics=metrics,
            )
        ],
        warnings=warnings,
    )


def register_waterfall_tools(registry: ToolRegistry) -> None:
    registry.register(
        name="get_waterfall",
        description=(
            "Compute a reconciled net-profit bridge waterfall between Period A and Period B "
            "(Previous Profit + Revenue delta + Expense category/department deltas = Current Profit "
            "within +/-0.01)."
        ),
        input_schema=WaterfallArgs,
        handler=get_waterfall_tool,
    )
