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
from app.services.cfo_agent.tool_schemas import BudgetVarianceArgs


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
        name="get_budget_variance",
        description=(
            "Compare deterministic posted actuals against the active company budget "
            "for a single currency and period, returning total and category/department variances."
        ),
        input_schema=BudgetVarianceArgs,
        handler=get_budget_variance_tool,
    )
