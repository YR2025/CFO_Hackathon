"""
Read-only Expense & Revenue breakdown tools wrapping `FinancialAnalyticsService`.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.schemas.analytics import BreakdownItem
from app.services.analytics import FinancialAnalyticsService
from app.services.cfo_agent.contracts import PeriodWindow, ToolEvidence, ToolResult
from app.services.cfo_agent.tool_registry import ToolRegistry
from app.services.cfo_agent.tool_schemas import ExpenseBreakdownArgs, RevenueBreakdownArgs


def _serialize_breakdown(items: list[BreakdownItem], top_n: int) -> list[dict[str, object]]:
    return [
        {
            "id": item.id,
            "name": item.name,
            "amount": item.amount,
            "share_pct": item.share_pct,
            "transaction_count": item.transaction_count,
            "classification": item.classification,
        }
        for item in items[:top_n]
    ]


def get_revenue_breakdown_tool(
    db: Session,
    ctx: TenantContext,
    args: RevenueBreakdownArgs,
) -> ToolResult:
    """Return deterministic posted revenue breakdown by category, customer, department, and product."""
    selected_currency = (args.currency or ctx.company.base_currency).upper()
    period = PeriodWindow(start_date=args.start_date, end_date=args.end_date)

    rev = FinancialAnalyticsService.get_revenue_analytics(
        db=db,
        company=ctx.company,
        start_date=args.start_date,
        end_date=args.end_date,
        currency=selected_currency,
    )

    warnings: list[str] = []
    if not rev.has_data:
        warnings.append(
            f"No posted revenue transactions found for {rev.currency} "
            f"between {args.start_date.isoformat()} and {args.end_date.isoformat()}."
        )

    other_currencies = [c for c in rev.available_currencies if c != rev.currency]
    if other_currencies:
        warnings.append(
            f"Strict currency isolation active: showing {rev.currency} only "
            f"(other available company currencies: {', '.join(other_currencies)})."
        )

    by_category = _serialize_breakdown(rev.by_category, args.top_n)
    by_customer = _serialize_breakdown(rev.by_customer, args.top_n)
    by_department = _serialize_breakdown(rev.by_department, args.top_n)
    by_product = _serialize_breakdown(rev.by_product_service, args.top_n)

    data: dict[str, object] = {
        "has_data": rev.has_data,
        "currency": rev.currency,
        "total_revenue": rev.total_revenue,
        "operating_revenue": rev.operating_revenue,
        "non_operating_revenue": rev.non_operating_revenue,
        "transaction_count": rev.transaction_count,
        "average_invoice_value": rev.average_invoice_value,
        "collected_revenue_amount": rev.collected_revenue_amount,
        "outstanding_receivables": rev.outstanding_receivables,
        "trend": [
            {"period": pt.period, "revenue": pt.revenue}
            for pt in rev.trend[-12:]
        ],
    }
    if args.dimension in ("category", "all"):
        data["by_category"] = by_category
    if args.dimension in ("customer", "all"):
        data["by_customer"] = by_customer
    if args.dimension in ("department", "all"):
        data["by_department"] = by_department
    if args.dimension in ("product", "all"):
        data["by_product_service"] = by_product

    if len(rev.by_category) > args.top_n:
        warnings.append(
            f"Revenue category breakdown truncated to top {args.top_n} of {len(rev.by_category)} categories."
        )

    metrics: dict[str, object] = {
        "total_revenue": rev.total_revenue,
        "operating_revenue": rev.operating_revenue,
        "collected_revenue_amount": rev.collected_revenue_amount,
        "outstanding_receivables": rev.outstanding_receivables,
        "transaction_count": rev.transaction_count,
    }
    for item in rev.by_category[: args.top_n]:
        metrics[item.name] = item.amount

    top_str = ", ".join(
        f"{item.name} {item.amount} ({item.share_pct or '0.00'}%)" for item in rev.by_category[:3]
    )
    summary = (
        f"Revenue breakdown ({rev.currency}, {args.start_date.isoformat()} to "
        f"{args.end_date.isoformat()}): total {rev.total_revenue} across "
        f"{rev.transaction_count} posted transactions (AR {rev.outstanding_receivables})"
        + (f"; top categories: {top_str}." if top_str else ".")
    )

    return ToolResult(
        tool_name="get_revenue_breakdown",
        ok=True,
        currency=rev.currency,
        period=period,
        summary=summary,
        data=data,
        evidence=[
            ToolEvidence(
                source_type="analytics_revenue",
                label=f"Revenue Breakdown ({rev.currency}, {args.start_date.isoformat()} to {args.end_date.isoformat()})",
                record_ids=[],
                metrics=metrics,
            )
        ],
        warnings=warnings,
    )


def get_expense_breakdown_tool(
    db: Session,
    ctx: TenantContext,
    args: ExpenseBreakdownArgs,
) -> ToolResult:
    """Return deterministic posted expense mix by category, department, and vendor."""
    selected_currency = (args.currency or ctx.company.base_currency).upper()
    period = PeriodWindow(start_date=args.start_date, end_date=args.end_date)

    exp = FinancialAnalyticsService.get_expense_analytics(
        db=db,
        company=ctx.company,
        start_date=args.start_date,
        end_date=args.end_date,
        currency=selected_currency,
    )

    warnings: list[str] = []
    if not exp.has_data:
        warnings.append(
            f"No posted expense transactions found for {exp.currency} "
            f"between {args.start_date.isoformat()} and {args.end_date.isoformat()}."
        )

    other_currencies = [c for c in exp.available_currencies if c != exp.currency]
    if other_currencies:
        warnings.append(
            f"Strict currency isolation active: showing {exp.currency} only "
            f"(other available company currencies: {', '.join(other_currencies)})."
        )

    by_category = _serialize_breakdown(exp.by_category, args.top_n)
    by_department = _serialize_breakdown(exp.by_department, args.top_n)
    by_vendor = _serialize_breakdown(exp.by_vendor, args.top_n)

    data: dict[str, object] = {
        "has_data": exp.has_data,
        "currency": exp.currency,
        "total_expenses": exp.total_expenses,
        "operating_expenses": exp.operating_expenses,
        "non_operating_expenses": exp.non_operating_expenses,
        "transaction_count": exp.transaction_count,
        "average_expense_value": exp.average_expense_value,
        "paid_expense_amount": exp.paid_expense_amount,
        "outstanding_payables": exp.outstanding_payables,
    }
    if args.dimension in ("category", "all"):
        data["by_category"] = by_category
    if args.dimension in ("department", "all"):
        data["by_department"] = by_department
    if args.dimension in ("vendor", "all"):
        data["by_vendor"] = by_vendor

    if len(exp.by_category) > args.top_n:
        warnings.append(
            f"Category breakdown truncated to top {args.top_n} of {len(exp.by_category)} categories."
        )

    metrics: dict[str, object] = {
        "total_expenses": exp.total_expenses,
        "transaction_count": exp.transaction_count,
    }
    for item in exp.by_category[: args.top_n]:
        metrics[item.name] = item.amount

    top_str = ", ".join(
        f"{item.name} {item.amount} ({item.share_pct or '0.00'}%)" for item in exp.by_category[:3]
    )
    summary = (
        f"Expense breakdown ({exp.currency}, {args.start_date.isoformat()} to "
        f"{args.end_date.isoformat()}): total {exp.total_expenses} across "
        f"{exp.transaction_count} posted transactions"
        + (f"; top categories: {top_str}." if top_str else ".")
    )

    return ToolResult(
        tool_name="get_expense_breakdown",
        ok=True,
        currency=exp.currency,
        period=period,
        summary=summary,
        data=data,
        evidence=[
            ToolEvidence(
                source_type="analytics_expenses",
                label=f"Expense Breakdown ({exp.currency}, {args.start_date.isoformat()} to {args.end_date.isoformat()})",
                record_ids=[],
                metrics=metrics,
            )
        ],
        warnings=warnings,
    )


def register_revenue_expense_tools(registry: ToolRegistry) -> None:
    registry.register(
        name="get_revenue_breakdown",
        description=(
            "Return deterministic posted revenue totals, AR/collected split, monthly trend, "
            "and top-N breakdown by category, customer, department, and product/service."
        ),
        input_schema=RevenueBreakdownArgs,
        handler=get_revenue_breakdown_tool,
    )
    registry.register(
        name="get_expense_breakdown",
        description=(
            "Return deterministic posted expense totals and top-N mix by category, "
            "department, and vendor for a single currency and date period."
        ),
        input_schema=ExpenseBreakdownArgs,
        handler=get_expense_breakdown_tool,
    )
