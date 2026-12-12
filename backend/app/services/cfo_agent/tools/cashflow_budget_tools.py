"""
Read-only Budget Variance & Cash Flow tools wrapping `FinancialAnalyticsService`.
"""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.schemas.analytics import BudgetDimensionVariance
from app.services.analytics import FinancialAnalyticsService, d_quant
from app.services.cfo_agent.contracts import PeriodWindow, ToolEvidence, ToolResult
from app.services.cfo_agent.tool_registry import ToolRegistry
from app.services.cfo_agent.tool_schemas import BudgetVarianceArgs, CashFlowAnalysisArgs


def get_cash_flow_analysis_tool(
    db: Session,
    ctx: TenantContext,
    args: CashFlowAnalysisArgs,
) -> ToolResult:
    """Return actual cash flow strictly from cash account opening balances + posted CashFlowEntry rows."""
    selected_currency = (args.currency or ctx.company.base_currency).upper()
    period = PeriodWindow(start_date=args.start_date, end_date=args.end_date)

    cf = FinancialAnalyticsService.get_cash_flow_analytics(
        db=db,
        company=ctx.company,
        start_date=args.start_date,
        end_date=args.end_date,
        currency=selected_currency,
        direction=args.direction,
        category=args.category,
    )

    warnings: list[str] = []
    if not cf.has_data:
        warnings.append(
            f"No posted cash flow entries or non-zero cash opening balances found for {cf.currency} "
            f"between {args.start_date.isoformat()} and {args.end_date.isoformat()}."
        )
    other_currencies = [c for c in cf.available_currencies if c != cf.currency]
    if other_currencies:
        warnings.append(
            f"Strict currency isolation active: cash flow reflects {cf.currency} only "
            f"(other available company currencies: {', '.join(other_currencies)})."
        )

    top_entries = [
        {
            "id": str(e.id),
            "entry_date": e.entry_date.isoformat(),
            "direction": e.direction,
            "amount": e.amount,
            "currency": e.currency,
            "category": e.category,
            "description": e.description[:180],
            "account_name": e.account_name,
            "counterparty_name": e.counterparty_name,
            "related_transaction_id": str(e.related_transaction_id) if e.related_transaction_id else None,
            "source_name": e.source_name,
        }
        for e in cf.entries[: args.top_n]
    ]

    data = {
        "has_data": cf.has_data,
        "available": cf.has_data,
        "currency": cf.currency,
        "opening_balance": cf.opening_balance,
        "cash_inflows": cf.cash_inflows,
        "total_inflows": cf.cash_inflows,
        "cash_outflows": cf.cash_outflows,
        "total_outflows": cf.cash_outflows,
        "net_cash_flow": cf.net_cash_flow,
        "closing_balance": cf.closing_balance,
        "recognized_revenue_in_period": cf.recognized_revenue_in_period,
        "recognized_expenses_in_period": cf.recognized_expenses_in_period,
        "methodology_note": cf.methodology_note,
        "total_entries": cf.total_entries,
        "by_category": [
            {
                "name": item.name,
                "direction": item.classification,
                "amount": item.amount,
                "share_pct": item.share_pct,
                "entry_count": item.transaction_count,
            }
            for item in cf.by_category[: args.top_n]
        ],
        "trend": [
            {
                "period": pt.period,
                "inflows": pt.inflows,
                "outflows": pt.outflows,
                "net_cash_flow": pt.net_cash_flow,
                "ending_balance": pt.ending_balance,
            }
            for pt in cf.trend[-12:]
        ],
        "recent_entries": top_entries,
    }

    summary = (
        f"Cash flow analysis ({cf.currency}, {args.start_date.isoformat()} to "
        f"{args.end_date.isoformat()}): opening {cf.opening_balance}, inflows {cf.cash_inflows}, "
        f"outflows {cf.cash_outflows}, net cash flow {cf.net_cash_flow}, "
        f"closing balance {cf.closing_balance} (separate from accrual revenue "
        f"{cf.recognized_revenue_in_period} / expenses {cf.recognized_expenses_in_period})."
    )

    return ToolResult(
        tool_name="get_cash_flow_analysis",
        ok=True,
        currency=cf.currency,
        period=period,
        summary=summary,
        data=data,
        evidence=[
            ToolEvidence(
                source_type="analytics_cash_flow",
                label=f"Cash Flow Analysis ({cf.currency}, {args.start_date.isoformat()} to {args.end_date.isoformat()})",
                record_ids=[str(e.id) for e in cf.entries[: args.top_n]],
                metrics={
                    "opening_balance": cf.opening_balance,
                    "cash_inflows": cf.cash_inflows,
                    "cash_outflows": cf.cash_outflows,
                    "net_cash_flow": cf.net_cash_flow,
                    "closing_balance": cf.closing_balance,
                    "recognized_revenue_in_period": cf.recognized_revenue_in_period,
                    "recognized_expenses_in_period": cf.recognized_expenses_in_period,
                },
            )
        ],
        warnings=warnings,
    )


def _serialize_variance_line(row: BudgetDimensionVariance, dim_key: str) -> dict[str, object]:
    return {
        dim_key: row.name,
        "id": row.id,
        "line_type": row.line_type,
        "budget": row.budgeted,
        "actual": row.actual,
        "variance": row.variance,
        "variance_pct": row.variance_pct,
        "status": row.status,
        "favorable": row.status in ("favorable", "on_target"),
    }


def _sort_by_abs_variance(rows: list[BudgetDimensionVariance]) -> list[BudgetDimensionVariance]:
    return sorted(
        rows,
        key=lambda r: abs(d_quant(Decimal(r.variance))),
        reverse=True,
    )


def get_budget_variance_tool(
    db: Session,
    ctx: TenantContext,
    args: BudgetVarianceArgs,
) -> ToolResult:
    """Return deterministic budget vs. actual variance by category and department."""
    selected_currency = (args.currency or ctx.company.base_currency).upper()
    period = PeriodWindow(start_date=args.start_date, end_date=args.end_date)

    bva = FinancialAnalyticsService.get_budget_vs_actual(
        db=db,
        company=ctx.company,
        start_date=args.start_date,
        end_date=args.end_date,
        currency=selected_currency,
    )

    warnings: list[str] = []
    if not bva.has_budget and bva.missing_budget_message:
        warnings.append(bva.missing_budget_message)
    if bva.has_budget and bva.expense_variance_pct is None:
        warnings.append("Expense variance percentage is null because budgeted expenses equal 0.00.")

    cat_rows_sorted = _sort_by_abs_variance(bva.by_category)
    dept_rows_sorted = _sort_by_abs_variance(bva.by_department)

    expense_cat_lines = [
        _serialize_variance_line(r, "category")
        for r in cat_rows_sorted
        if r.line_type == "expense"
    ][: args.top_n]
    all_cat_lines = [_serialize_variance_line(r, "category") for r in cat_rows_sorted][: args.top_n]
    dept_lines = [_serialize_variance_line(r, "department") for r in dept_rows_sorted][: args.top_n]

    # Prefer expense category lines for `lines` when present (matches P1 synthesizer & Boardroom expectations)
    primary_lines = expense_cat_lines if expense_cat_lines else all_cat_lines

    data: dict[str, object] = {
        "has_budget": bva.has_budget,
        "budget_id": str(bva.budget_id) if bva.budget_id else None,
        "budget_name": bva.budget_name,
        "currency": bva.currency,
        "budgeted_revenue": bva.budgeted_revenue,
        "actual_revenue": bva.actual_revenue,
        "revenue_variance": bva.revenue_variance,
        "revenue_variance_pct": bva.revenue_variance_pct,
        "budgeted_expenses": bva.budgeted_expenses,
        "actual_expenses": bva.actual_expenses,
        "expense_variance": bva.expense_variance,
        "expense_variance_pct": bva.expense_variance_pct,
        "budgeted_profit": bva.budgeted_profit,
        "actual_profit": bva.actual_profit,
        "profit_variance": bva.profit_variance,
        "profit_variance_pct": bva.profit_variance_pct,
        "lines": primary_lines,
    }
    if args.dimension in ("category", "all"):
        data["by_category"] = all_cat_lines
    if args.dimension in ("department", "all"):
        data["by_department"] = dept_lines

    metrics: dict[str, object] = {
        "budgeted_revenue": bva.budgeted_revenue,
        "actual_revenue": bva.actual_revenue,
        "revenue_variance": bva.revenue_variance,
        "budgeted_expenses": bva.budgeted_expenses,
        "actual_expenses": bva.actual_expenses,
        "expense_variance": bva.expense_variance,
        "expense_variance_pct": bva.expense_variance_pct,
        "budgeted_profit": bva.budgeted_profit,
        "actual_profit": bva.actual_profit,
        "profit_variance": bva.profit_variance,
    }
    for row in cat_rows_sorted[: args.top_n]:
        if row.line_type == "expense":
            metrics[f"{row.name}_actual"] = row.actual
            metrics[f"{row.name}_budget"] = row.budgeted
            metrics[f"{row.name}_variance"] = row.variance

    if bva.has_budget:
        summary = (
            f"Budget variance ({bva.currency}, {args.start_date.isoformat()} to "
            f"{args.end_date.isoformat()}): actual expenses {bva.actual_expenses} vs "
            f"budget {bva.budgeted_expenses} (variance {bva.expense_variance}, "
            f"{bva.expense_variance_pct or 'N/A'}%); actual profit {bva.actual_profit} vs "
            f"budget {bva.budgeted_profit}."
        )
    else:
        summary = (
            f"No active budget found for {bva.currency} covering {args.start_date.isoformat()} "
            f"to {args.end_date.isoformat()} (actual expenses {bva.actual_expenses}, "
            f"actual revenue {bva.actual_revenue})."
        )

    return ToolResult(
        tool_name="get_budget_variance",
        ok=True,
        currency=bva.currency,
        period=period,
        summary=summary,
        data=data,
        evidence=[
            ToolEvidence(
                source_type="budget_vs_actual",
                label=f"Budget vs Actual ({bva.currency}, {args.start_date.isoformat()} to {args.end_date.isoformat()})",
                record_ids=[str(bva.budget_id)] if bva.budget_id else [],
                metrics=metrics,
            )
        ],
        warnings=warnings,
    )


def register_cashflow_budget_tools(registry: ToolRegistry) -> None:
    registry.register(
        name="get_cash_flow_analysis",
        description=(
            "Return deterministic actual cash flow (opening balance + posted CashFlowEntry inflows "
            "and outflows) strictly separated from accrual revenue/expenses."
        ),
        input_schema=CashFlowAnalysisArgs,
        handler=get_cash_flow_analysis_tool,
    )
    registry.register(
        name="get_budget_variance",
        description=(
            "Compare deterministic posted actuals against the active company budget "
            "for a single currency and period, returning total and category/department variances."
        ),
        input_schema=BudgetVarianceArgs,
        handler=get_budget_variance_tool,
    )
