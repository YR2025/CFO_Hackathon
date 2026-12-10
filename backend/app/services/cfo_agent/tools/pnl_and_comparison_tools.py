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
from app.services.cfo_agent.tool_schemas import ComparePeriodsArgs, PnLSummaryArgs
from app.services.reports import build_report


def get_pnl_summary_tool(
    db: Session,
    ctx: TenantContext,
    args: PnLSummaryArgs,
) -> ToolResult:
    """Return deterministic Profit & Loss statement via `reports.build_report('profit_and_loss')`."""
    selected_currency = (args.currency or ctx.company.base_currency).upper()
    period = PeriodWindow(start_date=args.start_date, end_date=args.end_date)

    report = build_report(
        db=db,
        company=ctx.company,
        report_type="profit_and_loss",
        start_date=args.start_date,
        end_date=args.end_date,
        currency=selected_currency,
    )

    warnings: list[str] = []
    tot_rev = d_quant(Decimal(str(report.summary.get("total_revenue", "0.00"))))
    tot_exp = d_quant(Decimal(str(report.summary.get("total_expenses", "0.00"))))
    has_data = tot_rev != ZERO or tot_exp != ZERO or int(report.summary.get("adjustments_count", 0)) > 0
    if not has_data:
        warnings.append(
            f"No posted P&L transactions found for {report.currency} "
            f"between {args.start_date.isoformat()} and {args.end_date.isoformat()}."
        )
    if report.summary.get("profit_margin_pct") is None and has_data:
        warnings.append("Net profit margin is null because total revenue is 0.00.")

    # Preserve all total/profitability rows + up to top_n detail lines per section for compact output
    compact_lines: list[dict[str, object]] = []
    section_counts: dict[str, int] = {}
    for line in report.lines:
        is_total = line.label.startswith("Total ") or line.section == "Profitability"
        count = section_counts.get(line.section, 0)
        if is_total or count < args.top_n:
            compact_lines.append(
                {
                    "section": line.section,
                    "label": line.label,
                    "amount": line.amount,
                    "notes": line.notes,
                }
            )
            if not is_total:
                section_counts[line.section] = count + 1

    data = {
        "has_data": has_data,
        "report_type": report.report_type,
        "title": report.title,
        "currency": report.currency,
        **report.summary,
        "lines": compact_lines,
        "methodology_notes": report.methodology_notes,
    }

    summary = (
        f"P&L summary ({report.currency}, {args.start_date.isoformat()} to "
        f"{args.end_date.isoformat()}): revenue {report.summary.get('total_revenue', '0.00')}, "
        f"expenses {report.summary.get('total_expenses', '0.00')}, "
        f"operating profit {report.summary.get('operating_profit', '0.00')}, "
        f"net profit {report.summary.get('net_profit', '0.00')}."
    )

    return ToolResult(
        tool_name="get_pnl_summary",
        ok=True,
        currency=report.currency,
        period=period,
        summary=summary,
        data=data,
        evidence=[
            ToolEvidence(
                source_type="pnl_report",
                label=f"Profit & Loss Summary ({report.currency}, {args.start_date.isoformat()} to {args.end_date.isoformat()})",
                record_ids=[],
                metrics={
                    "total_revenue": report.summary.get("total_revenue"),
                    "operating_revenue": report.summary.get("operating_revenue"),
                    "total_expenses": report.summary.get("total_expenses"),
                    "operating_expenses": report.summary.get("operating_expenses"),
                    "operating_profit": report.summary.get("operating_profit"),
                    "net_profit": report.summary.get("net_profit"),
                    "profit_margin_pct": report.summary.get("profit_margin_pct"),
                    "total_adjustments": report.summary.get("total_adjustments"),
                },
            )
        ],
        warnings=warnings,
    )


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
        name="get_pnl_summary",
        description=(
            "Return deterministic Profit & Loss summary (operating revenue/expenses, operating "
            "profit, non-operating items, net profit, and adjustments reconciliation) from reports.py."
        ),
        input_schema=PnLSummaryArgs,
        handler=get_pnl_summary_tool,
    )
    registry.register(
        name="compare_periods",
        description=(
            "Compare revenue, expenses, net profit, operating profit, or any category/department "
            "between Period A and Period B for a single currency using FinancialAnalyticsService."
        ),
        input_schema=ComparePeriodsArgs,
        handler=compare_periods_tool,
    )
