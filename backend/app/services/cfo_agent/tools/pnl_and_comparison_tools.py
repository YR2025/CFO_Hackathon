"""
Read-only Period Comparison & P&L Summary tools wrapping `FinancialAnalyticsService` and `reports.py`.
"""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.schemas.analytics import BreakdownItem
from app.services.analytics import FinancialAnalyticsService, ZERO, d_quant, d_str, pct_str
from app.services.cfo_agent.contracts import PeriodWindow, ToolEvidence, ToolResult
from app.services.cfo_agent.tool_registry import ToolRegistry
from app.services.cfo_agent.tool_schemas import ComparePeriodsArgs


def _lookup_breakdown_amount(items: list[BreakdownItem], target: str) -> tuple[str, Decimal] | None:
    needle = target.strip().lower()
    for item in items:
        if item.name.strip().lower() == needle:
            return item.name, d_quant(Decimal(item.amount))
    return None


def compare_periods_tool(
    db: Session,
    ctx: TenantContext,
    args: ComparePeriodsArgs,
) -> ToolResult:
    """Compare a KPI or category/department between Period A (baseline) and Period B (current)."""
    selected_currency = args.currency.upper()
    period_a = PeriodWindow(start_date=args.period_a_start, end_date=args.period_a_end)
    period_b = PeriodWindow(start_date=args.period_b_start, end_date=args.period_b_end)

    scope_raw = args.metric_scope.strip()
    scope_lower = scope_raw.lower()
    warnings: list[str] = []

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

    if ov_b.currency_warning:
        warnings.append(ov_b.currency_warning)
    elif ov_a.currency_warning:
        warnings.append(ov_a.currency_warning)

    resolved_scope = scope_lower
    has_data = ov_a.has_data or ov_b.has_data

    if scope_lower in ("revenue", "total_revenue"):
        resolved_scope = "revenue"
        val_a = d_quant(Decimal(ov_a.total_revenue))
        val_b = d_quant(Decimal(ov_b.total_revenue))
    elif scope_lower in ("expenses", "expense", "total_expenses"):
        resolved_scope = "expenses"
        val_a = d_quant(Decimal(ov_a.total_expenses))
        val_b = d_quant(Decimal(ov_b.total_expenses))
    elif scope_lower in ("profit", "net_profit"):
        resolved_scope = "profit"
        val_a = d_quant(Decimal(ov_a.net_profit))
        val_b = d_quant(Decimal(ov_b.net_profit))
    elif scope_lower == "operating_profit":
        resolved_scope = "operating_profit"
        val_a = d_quant(Decimal(ov_a.operating_profit))
        val_b = d_quant(Decimal(ov_b.operating_profit))
    else:
        # Resolve category or department across Period A and Period B
        exp_a = FinancialAnalyticsService.get_expense_analytics(
            db, ctx.company, args.period_a_start, args.period_a_end, selected_currency
        )
        exp_b = FinancialAnalyticsService.get_expense_analytics(
            db, ctx.company, args.period_b_start, args.period_b_end, selected_currency
        )
        match_a = _lookup_breakdown_amount(exp_a.by_category, scope_raw)
        match_b = _lookup_breakdown_amount(exp_b.by_category, scope_raw)

        if match_a is None and match_b is None:
            match_a = _lookup_breakdown_amount(exp_a.by_department, scope_raw)
            match_b = _lookup_breakdown_amount(exp_b.by_department, scope_raw)

        if match_a is None and match_b is None:
            rev_a = FinancialAnalyticsService.get_revenue_analytics(
                db, ctx.company, args.period_a_start, args.period_a_end, selected_currency
            )
            rev_b = FinancialAnalyticsService.get_revenue_analytics(
                db, ctx.company, args.period_b_start, args.period_b_end, selected_currency
            )
            match_a = _lookup_breakdown_amount(rev_a.by_category, scope_raw)
            match_b = _lookup_breakdown_amount(rev_b.by_category, scope_raw)
            if match_a is None and match_b is None:
                match_a = _lookup_breakdown_amount(rev_a.by_department, scope_raw)
                match_b = _lookup_breakdown_amount(rev_b.by_department, scope_raw)

        if match_a is None and match_b is None:
            return ToolResult(
                tool_name="compare_periods",
                ok=False,
                currency=selected_currency,
                period=period_b,
                error_code="category_not_found",
                error_message=(
                    f"No revenue or expense category/department named '{scope_raw}' "
                    f"was found in {selected_currency} for the requested periods."
                ),
            )

        resolved_scope = (match_b[0] if match_b else match_a[0])  # type: ignore[index]
        val_a = match_a[1] if match_a is not None else ZERO
        val_b = match_b[1] if match_b is not None else ZERO
        has_data = True
        if match_a is None:
            warnings.append(
                f"'{resolved_scope}' had no posted transactions in Period A; baseline treated as 0.00."
            )
        if match_b is None:
            warnings.append(
                f"'{resolved_scope}' had no posted transactions in Period B; current period treated as 0.00."
            )

    if not has_data:
        warnings.append(
            f"No posted financial transactions found for {selected_currency} in either comparison period."
        )

    delta = d_quant(val_b - val_a)
    delta_pct = pct_str(delta, val_a)
    if delta_pct is None:
        warnings.append(
            f"Percentage change for '{resolved_scope}' is null because Period A baseline is 0.00."
        )

    data = {
        "has_data": has_data,
        "metric_scope": resolved_scope,
        "currency": selected_currency,
        "period_a": period_a.model_dump(mode="json"),
        "period_b": period_b.model_dump(mode="json"),
        "period_a_value": d_str(val_a),
        "period_b_value": d_str(val_b),
        "delta": d_str(delta),
        "delta_pct": delta_pct,
    }

    pct_display = f"{delta_pct}%" if delta_pct is not None else "N/A"
    summary = (
        f"Period comparison ({resolved_scope}, {selected_currency}): "
        f"{args.period_a_start.isoformat()}..{args.period_a_end.isoformat()} ({d_str(val_a)}) -> "
        f"{args.period_b_start.isoformat()}..{args.period_b_end.isoformat()} ({d_str(val_b)}), "
        f"delta {d_str(delta)} ({pct_display})."
    )

    return ToolResult(
        tool_name="compare_periods",
        ok=True,
        currency=selected_currency,
        period=period_b,
        summary=summary,
        data=data,
        evidence=[
            ToolEvidence(
                source_type="period_comparison",
                label=f"Period Comparison: {resolved_scope} ({selected_currency})",
                record_ids=[],
                metrics={
                    "metric_scope": resolved_scope,
                    "period_a_value": d_str(val_a),
                    "period_b_value": d_str(val_b),
                    "delta": d_str(delta),
                    "delta_pct": delta_pct,
                },
            )
        ],
        warnings=warnings,
    )


def register_pnl_and_comparison_tools(registry: ToolRegistry) -> None:
    registry.register(
        name="compare_periods",
        description=(
            "Compare revenue, expenses, net profit, operating profit, or any category/department "
            "between Period A and Period B for a single currency using FinancialAnalyticsService."
        ),
        input_schema=ComparePeriodsArgs,
        handler=compare_periods_tool,
    )
