"""
Deterministic OLS Marketing Response Estimator (`estimate_marketing_response`, v1.3 TOOL-13).

Estimates spend-to-revenue slope `rho_hat` from monthly first differences:
    delta_revenue_t = a + rho_hat * delta_spend_t

Always tagged `result_type="estimated"` and `source="data_estimate"` (never `ACTUAL`).
Marks `reliable = (n_points >= 23) and (top_point_share <= 0.50) and (sxx > 0)`.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.models import Category, Transaction
from app.services.analytics import FinancialAnalyticsService, ZERO, d_quant, iter_months, month_key
from app.services.cfo_agent.contracts import PeriodWindow, ToolEvidence, ToolResult
from app.services.cfo_agent.tool_registry import ToolRegistry
from app.services.cfo_agent.tool_schemas import EstimateMarketingResponseArgs

Q4 = Decimal("0.0001")


def _q4(val: Decimal) -> Decimal:
    return val.quantize(Q4, rounding=ROUND_HALF_UP)


def estimate_marketing_response_tool(
    db: Session,
    ctx: TenantContext,
    args: EstimateMarketingResponseArgs,
) -> ToolResult:
    """Estimate correlational spend-to-revenue slope (rho_hat) via OLS on monthly changes."""
    selected_currency = (args.currency or ctx.company.base_currency).upper()
    cat_name = args.category.strip()
    cat_lower = cat_name.lower()

    latest_date = args.end_date or db.scalar(
        select(func.max(Transaction.transaction_date)).where(
            Transaction.company_id == ctx.company.id,
            Transaction.currency == selected_currency,
            Transaction.status == "posted",
        )
    )
    if latest_date is None:
        return ToolResult(
            tool_name="estimate_marketing_response",
            ok=False,
            currency=selected_currency,
            error_code="insufficient_history",
            error_message=f"No posted transactions found for {selected_currency}.",
        )

    y, m = latest_date.year, latest_date.month
    total_m = y * 12 + (m - 1) - (args.months_back - 1)
    sy, sm = divmod(total_m, 12)
    p_start = date(sy, sm + 1, 1)
    p_end = latest_date
    period = PeriodWindow(start_date=p_start, end_date=p_end)

    months = iter_months(p_start, p_end)
    ov = FinancialAnalyticsService.get_overview(db, ctx.company, p_start, p_end, selected_currency)
    rev_by_month: dict[str, Decimal] = {
        pt.period: d_quant(Decimal(pt.revenue)) for pt in ov.revenue_vs_expenses
    }

    tx_rows = db.execute(
        select(Transaction.transaction_date, Transaction.amount)
        .join(Category, Transaction.category_id == Category.id)
        .where(
            and_(
                Transaction.company_id == ctx.company.id,
                Transaction.currency == selected_currency,
                Transaction.status == "posted",
                Transaction.type == "expense",
                func.lower(Category.name) == cat_lower,
                Transaction.transaction_date >= p_start,
                Transaction.transaction_date <= p_end,
            )
        )
    ).all()

    spend_by_month: dict[str, Decimal] = {mk: ZERO for mk in months}
    for dt, amt in tx_rows:
        mk = month_key(dt)
        if mk in spend_by_month:
            spend_by_month[mk] = d_quant(spend_by_month[mk] + d_quant(amt))

    active_months = [
        mk for mk in months if rev_by_month.get(mk, ZERO) != ZERO or spend_by_month.get(mk, ZERO) != ZERO
    ]
    if len(active_months) < 3:
        return ToolResult(
            tool_name="estimate_marketing_response",
            ok=False,
            currency=selected_currency,
            period=period,
            error_code="insufficient_history",
            error_message=(
                f"OLS estimation requires at least 3 active months of data in {selected_currency} "
                f"(found {len(active_months)})."
            ),
        )

    dx = [
        spend_by_month[active_months[i]] - spend_by_month[active_months[i - 1]]
        for i in range(1, len(active_months))
    ]
    dy = [
        rev_by_month.get(active_months[i], ZERO) - rev_by_month.get(active_months[i - 1], ZERO)
        for i in range(1, len(active_months))
    ]
    n_points = len(dx)
    mean_x = sum(dx, ZERO) / Decimal(n_points)
    mean_y = sum(dy, ZERO) / Decimal(n_points)

    sq_devs = [(x - mean_x) ** 2 for x in dx]
    sxx = sum(sq_devs, ZERO)
    sxy = sum(((x - mean_x) * (y_val - mean_y) for x, y_val in zip(dx, dy)), ZERO)

    warnings: list[str] = [
        "Correlational OLS estimate only, not causal; revenue may be driven by seasonality or other factors. (تقدير ارتباطي وليس سببيًا؛ الإيراد قد يتأثر بعوامل أخرى.)",
    ]

    if sxx == ZERO:
        rho_hat_str: str | None = None
        rho_hat_exact_str: str | None = None
        top_point_share_str = "0.0000"
        reliable = False
        warnings.append("Zero spend variance across monthly differences; OLS slope cannot be computed.")
    else:
        rho_exact = sxy / sxx
        rho_hat = _q4(rho_exact)
        top_share = _q4(max(sq_devs) / sxx)
        rho_hat_str = f"{rho_hat:.4f}"
        rho_hat_exact_str = str(rho_exact)
        top_point_share_str = f"{top_share:.4f}"
        reliable = (n_points >= 23) and (top_share <= Decimal("0.50")) and (sxx > ZERO)

    if dx[-1] != ZERO:
        naive_last_str: str | None = f"{_q4(dy[-1] / dx[-1]):.4f}"
    else:
        naive_last_str = None

    if not reliable:
        warnings.append(
            f"Unreliable estimate ({n_points} of 23 required points; top_point_share={top_point_share_str}). "
            f"تقدير غير موثوق ({n_points} نقطة من 23 نقطة مطلوبة؛ نسبة أعلى نقطة {top_point_share_str})."
        )

    summary = (
        f"Estimated {cat_name} spend-to-revenue OLS slope ({selected_currency}, {n_points} monthly deltas): "
        f"rho_hat={rho_hat_str}, naive_last_ratio={naive_last_str}, top_point_share={top_point_share_str}, "
        f"reliable={reliable}."
    )

    return ToolResult(
        tool_name="estimate_marketing_response",
        ok=True,
        currency=selected_currency,
        period=period,
        summary=summary,
        data={
            "result_type": "estimated",
            "source": "data_estimate",
            "category": cat_name,
            "rho_hat": rho_hat_str,
            "rho_hat_exact": rho_hat_exact_str,
            "n_points": n_points,
            "naive_last_ratio": naive_last_str,
            "top_point_share": top_point_share_str,
            "reliable": reliable,
            "months": active_months,
            "assumptions": [
                {
                    "name": "rho_hat",
                    "label": f"{cat_name} Spend-to-Revenue OLS Estimate (rho_hat)",
                    "label_ar": f"تقدير أثر {cat_name} على الإيراد من البيانات (ρ̂)",
                    "label_en": f"{cat_name} Spend-to-Revenue OLS Estimate (rho_hat)",
                    "value": rho_hat_str or "N/A",
                    "source": "data_estimate",
                    "reliable": reliable,
                    "note": "Correlational OLS on monthly first differences; not causal.",
                }
            ],
        },
        evidence=[
            ToolEvidence(
                source_type="marketing_response_ols",
                label=f"OLS Spend-to-Revenue Estimate: {cat_name} ({selected_currency})",
                record_ids=[],
                metrics={
                    "rho_hat": rho_hat_str,
                    "n_points": n_points,
                    "naive_last_ratio": naive_last_str,
                    "top_point_share": top_point_share_str,
                    "reliable": reliable,
                },
            )
        ],
        warnings=warnings,
    )


def register_marketing_response_tools(registry: ToolRegistry) -> None:
    registry.register(
        name="estimate_marketing_response",
        description=(
            "Estimate correlational spend-to-revenue slope (rho_hat) via OLS on monthly first differences "
            "with leverage check (`top_point_share`) and explicit reliability flag (never causal)."
        ),
        input_schema=EstimateMarketingResponseArgs,
        handler=estimate_marketing_response_tool,
    )
