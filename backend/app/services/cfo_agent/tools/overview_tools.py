"""
Read-only Executive Overview financial tool wrapping `FinancialAnalyticsService.get_overview`.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.services.analytics import FinancialAnalyticsService
from app.services.cfo_agent.contracts import PeriodWindow, ToolEvidence, ToolResult
from app.services.cfo_agent.tool_registry import ToolRegistry
from app.services.cfo_agent.tool_schemas import ExecutiveOverviewArgs


def get_executive_overview_tool(
    db: Session,
    ctx: TenantContext,
    args: ExecutiveOverviewArgs,
) -> ToolResult:
    """Return deterministic executive KPIs for a single currency and date period."""
    selected_currency = (args.currency or ctx.company.base_currency).upper()
    period = PeriodWindow(start_date=args.start_date, end_date=args.end_date)

    overview = FinancialAnalyticsService.get_overview(
        db=db,
        company=ctx.company,
        start_date=args.start_date,
        end_date=args.end_date,
        currency=selected_currency,
    )

    warnings: list[str] = []
    if overview.currency_warning:
        warnings.append(overview.currency_warning)
    if not overview.has_data:
        warnings.append(
            f"No posted financial transactions or cash entries found for {overview.currency} "
            f"between {args.start_date.isoformat()} and {args.end_date.isoformat()}."
        )
    if overview.profit_margin_pct is None and overview.has_data:
        warnings.append("Net profit margin is null because total revenue is 0.00.")

    top_departments = [
        {
            "name": item.name,
            "amount": item.amount,
            "share_pct": item.share_pct,
            "transaction_count": item.transaction_count,
        }
        for item in overview.expense_by_department[:10]
    ]

    data = {
        "has_data": overview.has_data,
        "is_demo": overview.is_demo,
        "currency": overview.currency,
        "available_currencies": overview.available_currencies,
        "total_revenue": overview.total_revenue,
        "operating_revenue": overview.operating_revenue,
        "non_operating_revenue": overview.non_operating_revenue,
        "total_expenses": overview.total_expenses,
        "operating_expenses": overview.operating_expenses,
        "non_operating_expenses": overview.non_operating_expenses,
        "net_non_operating": overview.net_non_operating,
        "operating_profit": overview.operating_profit,
        "net_profit": overview.net_profit,
        "total_adjustments": overview.total_adjustments,
        "adjustments_count": overview.adjustments_count,
        "profit_margin_pct": overview.profit_margin_pct,
        "operating_margin_pct": overview.operating_margin_pct,
        "cash_balance": overview.cash_balance,
        "accounts_receivable": overview.accounts_receivable,
        "accounts_payable": overview.accounts_payable,
        "has_budget": overview.budget_summary.has_budget,
        "expense_by_department": top_departments,
    }

    evidence_metrics = {
        "total_revenue": overview.total_revenue,
        "total_expenses": overview.total_expenses,
        "operating_profit": overview.operating_profit,
        "net_profit": overview.net_profit,
        "profit_margin_pct": overview.profit_margin_pct,
        "cash_balance": overview.cash_balance,
        "accounts_receivable": overview.accounts_receivable,
        "accounts_payable": overview.accounts_payable,
    }

    record_ids = [str(tx.id) for tx in overview.recent_transactions[:10]]
    margin_display = (
        f"{overview.profit_margin_pct}%" if overview.profit_margin_pct is not None else "N/A"
    )
    summary = (
        f"Executive overview ({overview.currency}, {args.start_date.isoformat()} to "
        f"{args.end_date.isoformat()}): revenue {overview.total_revenue}, "
        f"expenses {overview.total_expenses}, operating profit {overview.operating_profit}, "
        f"net profit {overview.net_profit} (margin {margin_display}), "
        f"closing cash {overview.cash_balance}."
    )

    return ToolResult(
        tool_name="get_executive_overview",
        ok=True,
        currency=overview.currency,
        period=period,
        summary=summary,
        data=data,
        evidence=[
            ToolEvidence(
                source_type="analytics_overview",
                label=f"Executive Overview ({overview.currency}, {args.start_date.isoformat()} to {args.end_date.isoformat()})",
                record_ids=record_ids,
                metrics=evidence_metrics,
            )
        ],
        warnings=warnings,
    )


def register_overview_tools(registry: ToolRegistry) -> None:
    registry.register(
        name="get_executive_overview",
        description=(
            "Return deterministic executive financial KPIs (revenue, expenses, operating profit, "
            "net profit, margins, cash balance, AR/AP) from FinancialAnalyticsService for a single "
            "currency and reporting period."
        ),
        input_schema=ExecutiveOverviewArgs,
        handler=get_executive_overview_tool,
    )
