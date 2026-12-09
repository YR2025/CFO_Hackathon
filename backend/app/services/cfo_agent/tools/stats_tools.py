"""
Pure-Python Statistical & Forecasting tools (zero external dependencies):
- `forecast`: Holt linear trend method (alpha=0.5, beta=0.3) with approximate 80% confidence interval
- `pareto`: 80/20 concentration analysis over real expense or revenue dimensions
- `spc_check`: Individuals and Moving Range (I-MR) control chart with +/- 2.66 * MR_bar limits
"""
from __future__ import annotations

import math
import statistics
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.models import Category, Transaction
from app.services.analytics import (
    FinancialAnalyticsService,
    ZERO,
    d_quant,
    d_str,
    iter_months,
    month_key,
    pct_str,
)
from app.services.cfo_agent.contracts import PeriodWindow, ToolEvidence, ToolResult
from app.services.cfo_agent.tool_registry import ToolRegistry
from app.services.cfo_agent.tool_schemas import ForecastArgs, ParetoArgs, SpcCheckArgs

Z_CI80 = Decimal("1.2816")
IMR_FACTOR = Decimal("2.66")


def _resolve_history_window(
    db: Session,
    ctx: TenantContext,
    start_date: date | None,
    end_date: date | None,
    currency: str,
    *,
    months_back: int = 12,
) -> tuple[date, date] | None:
    if start_date and end_date:
        return start_date, end_date
    latest_date = end_date or db.scalar(
        select(func.max(Transaction.transaction_date)).where(
            Transaction.company_id == ctx.company.id,
            Transaction.currency == currency,
            Transaction.status == "posted",
        )
    )
    if latest_date is None:
        return None
    y, m = latest_date.year, latest_date.month
    total_m = y * 12 + (m - 1) - (months_back - 1)
    sy, sm = divmod(total_m, 12)
    return date(sy, sm + 1, 1), latest_date


def _next_month_labels(last_label: str | None, horizon: int) -> list[str]:
    if last_label and len(last_label) == 7 and last_label[4] == "-":
        try:
            year = int(last_label[:4])
            month = int(last_label[5:7])
            out: list[str] = []
            for _ in range(horizon):
                month += 1
                if month > 12:
                    month = 1
                    year += 1
                out.append(f"{year:04d}-{month:02d}")
            return out
        except ValueError:
            pass
    return [f"t+{h}" for h in range(1, horizon + 1)]


def forecast_tool(
    db: Session,
    ctx: TenantContext,
    args: ForecastArgs,
) -> ToolResult:
    """
    Holt linear exponential smoothing forecast (default alpha=0.5, beta=0.3) with approximate CI80:
      L_t = alpha * y_t + (1 - alpha) * (L_{t-1} + T_{t-1})
      T_t = beta * (L_t - L_{t-1}) + (1 - beta) * T_{t-1}
      y_hat_{t+h} = L_t + h * T_t
      CI80 = y_hat_{t+h} +/- 1.2816 * sigma_e * sqrt(h)
    """
    selected_currency = (args.currency or ctx.company.base_currency).upper()
    period: PeriodWindow | None = None
    warnings: list[str] = []

    if args.series is not None:
        values = [d_quant(v) for v in args.series]
        labels = (
            args.labels[: len(values)]
            if args.labels and len(args.labels) >= len(values)
            else [f"t{i + 1}" for i in range(len(values))]
        )
        source_note = "explicit caller series"
    else:
        window = _resolve_history_window(
            db, ctx, args.start_date, args.end_date, selected_currency, months_back=12
        )
        if window is None:
            return ToolResult(
                tool_name="forecast",
                ok=False,
                currency=selected_currency,
                error_code="insufficient_data",
                error_message=(
                    f"No posted monthly financial series found for {selected_currency} to forecast."
                ),
            )
        p_start, p_end = window
        period = PeriodWindow(start_date=p_start, end_date=p_end)
        ov = FinancialAnalyticsService.get_overview(db, ctx.company, p_start, p_end, selected_currency)
        if ov.currency_warning:
            warnings.append(ov.currency_warning)

        active = [
            pt
            for pt in ov.revenue_vs_expenses
            if Decimal(pt.revenue) != ZERO or Decimal(pt.expenses) != ZERO
        ]
        if len(active) < 2:
            return ToolResult(
                tool_name="forecast",
                ok=False,
                currency=selected_currency,
                period=period,
                error_code="insufficient_data",
                error_message=(
                    f"Holt forecast requires at least 2 active months of data in {selected_currency} "
                    f"(found {len(active)})."
                ),
            )
        labels = [pt.period for pt in active]
        if args.metric == "revenue":
            values = [d_quant(Decimal(pt.revenue)) for pt in active]
        elif args.metric == "expenses":
            values = [d_quant(Decimal(pt.expenses)) for pt in active]
        else:
            values = [d_quant(Decimal(pt.net_profit)) for pt in active]
        source_note = f"{len(active)} active months of posted {args.metric} history"

    alpha = float(args.alpha)
    beta = float(args.beta)
    y = [float(v) for v in values]

    # Holt linear trend initialization & recursion
    level = y[0]
    trend = y[1] - y[0]
    residuals: list[float] = []
    for t in range(1, len(y)):
        fitted = level + trend
        residuals.append(y[t] - fitted)
        prev_level = level
        level = alpha * y[t] + (1.0 - alpha) * fitted
        trend = beta * (level - prev_level) + (1.0 - beta) * trend

    sigma_e = statistics.stdev(residuals) if len(residuals) >= 2 else (abs(residuals[0]) if residuals else 0.0)
    if len(residuals) < 2:
        warnings.append(
            "Residual sample size is < 2; CI80 uncertainty band is a rough single-step approximation."
        )

    future_labels = _next_month_labels(labels[-1] if labels else None, args.horizon)
    forecasts: list[dict[str, object]] = []
    for h in range(1, args.horizon + 1):
        point = level + h * trend
        half_width = float(Z_CI80) * sigma_e * math.sqrt(h)
        point_d = d_quant(Decimal(f"{point:.4f}"))
        low_d = d_quant(Decimal(f"{point - half_width:.4f}"))
        high_d = d_quant(Decimal(f"{point + half_width:.4f}"))
        forecasts.append(
            {
                "step": h,
                "period": future_labels[h - 1],
                "forecast": d_str(point_d),
                "ci80_low": d_str(low_d),
                "ci80_high": d_str(high_d),
            }
        )

    warnings.append(
        f"ESTIMATED OUTPUT — Holt linear trend smoothing with fixed alpha={args.alpha}, "
        f"beta={args.beta} on {source_note}; CI80 (+/-1.2816 * sigma_e * sqrt(h)) is approximate."
    )

    first_fc = forecasts[0]
    summary = (
        f"Holt forecast ({args.metric}, {selected_currency}, alpha={args.alpha}, beta={args.beta}): "
        f"next period {first_fc['period']} projected at {first_fc['forecast']} "
        f"(CI80: {first_fc['ci80_low']} to {first_fc['ci80_high']})."
    )

    return ToolResult(
        tool_name="forecast",
        ok=True,
        currency=selected_currency,
        period=period,
        summary=summary,
        data={
            "result_type": "estimated",
            "method": "holt_linear_trend",
            "metric": args.metric,
            "currency": selected_currency,
            "alpha": str(args.alpha),
            "beta": str(args.beta),
            "horizon": args.horizon,
            "residual_std": d_str(Decimal(f"{sigma_e:.4f}")),
            "final_level": d_str(Decimal(f"{level:.4f}")),
            "final_trend": d_str(Decimal(f"{trend:.4f}")),
            "history": [
                {"period": lbl, "value": d_str(val)} for lbl, val in zip(labels[-12:], values[-12:])
            ],
            "forecasts": forecasts,
        },
        evidence=[
            ToolEvidence(
                source_type="holt_forecast",
                label=f"Holt Forecast ({args.metric}, {selected_currency})",
                record_ids=[],
                metrics={
                    "next_period": str(first_fc["period"]),
                    "next_forecast": str(first_fc["forecast"]),
                    "ci80_low": str(first_fc["ci80_low"]),
                    "ci80_high": str(first_fc["ci80_high"]),
                    "alpha": str(args.alpha),
                    "beta": str(args.beta),
                },
            )
        ],
        warnings=warnings,
    )


def pareto_tool(
    db: Session,
    ctx: TenantContext,
    args: ParetoArgs,
) -> ToolResult:
    """Identify cumulative 80/20 concentration across expense or revenue dimensions."""
    selected_currency = (args.currency or ctx.company.base_currency).upper()
    period = PeriodWindow(start_date=args.start_date, end_date=args.end_date)
    warnings: list[str] = []

    if args.metric == "expenses":
        exp = FinancialAnalyticsService.get_expense_analytics(
            db, ctx.company, args.start_date, args.end_date, selected_currency
        )
        total = d_quant(Decimal(exp.total_expenses))
        if args.dimension == "department":
            raw_items = exp.by_department
        elif args.dimension == "vendor":
            raw_items = exp.by_vendor
        else:
            raw_items = exp.by_category
        has_data = exp.has_data
    else:
        rev = FinancialAnalyticsService.get_revenue_analytics(
            db, ctx.company, args.start_date, args.end_date, selected_currency
        )
        total = d_quant(Decimal(rev.total_revenue))
        if args.dimension == "department":
            raw_items = rev.by_department
        elif args.dimension == "customer":
            raw_items = rev.by_customer
        else:
            raw_items = rev.by_category
        has_data = rev.has_data

    if not has_data or total == ZERO:
        warnings.append(
            f"No posted {args.metric} records found for {selected_currency} between "
            f"{args.start_date.isoformat()} and {args.end_date.isoformat()}."
        )
        return ToolResult(
            tool_name="pareto",
            ok=True,
            currency=selected_currency,
            period=period,
            summary=f"Pareto ({args.metric} by {args.dimension}, {selected_currency}): no posted data.",
            data={
                "has_data": False,
                "metric": args.metric,
                "dimension": args.dimension,
                "currency": selected_currency,
                "total": "0.00",
                "threshold_pct": d_str(args.threshold_pct),
                "vital_few_count": 0,
                "vital_few_items": [],
                "items": [],
            },
            evidence=[],
            warnings=warnings,
        )

    ranked = sorted(raw_items, key=lambda it: d_quant(Decimal(it.amount)), reverse=True)
    cum = ZERO
    items: list[dict[str, object]] = []
    vital_few: list[str] = []
    threshold_reached = False

    for idx, item in enumerate(ranked[: args.top_n], start=1):
        amt = d_quant(Decimal(item.amount))
        cum = d_quant(cum + amt)
        share = pct_str(amt, total)
        cum_pct_str = pct_str(cum, total)
        cum_pct_dec = Decimal(cum_pct_str) if cum_pct_str is not None else ZERO
        in_vital_few = not threshold_reached
        if in_vital_few:
            vital_few.append(item.name)
            if cum_pct_dec >= args.threshold_pct:
                threshold_reached = True
        items.append(
            {
                "rank": idx,
                "name": item.name,
                "amount": d_str(amt),
                "share_pct": share,
                "cumulative_pct": cum_pct_str,
                "in_vital_few": in_vital_few,
            }
        )

    vital_share = items[len(vital_few) - 1]["cumulative_pct"] if vital_few else "0.00"
    summary = (
        f"Pareto 80/20 ({args.metric} by {args.dimension}, {selected_currency}): "
        f"top {len(vital_few)} of {len(ranked)} item(s) ({', '.join(vital_few[:5])}) "
        f"account for {vital_share}% of total {d_str(total)}."
    )

    return ToolResult(
        tool_name="pareto",
        ok=True,
        currency=selected_currency,
        period=period,
        summary=summary,
        data={
            "has_data": True,
            "result_type": "actual",
            "metric": args.metric,
            "dimension": args.dimension,
            "currency": selected_currency,
            "total": d_str(total),
            "total_items": len(ranked),
            "threshold_pct": d_str(args.threshold_pct),
            "vital_few_count": len(vital_few),
            "vital_few_share_pct": vital_share,
            "vital_few_items": vital_few,
            "items": items,
        },
        evidence=[
            ToolEvidence(
                source_type="pareto",
                label=f"Pareto 80/20 ({args.metric} by {args.dimension}, {selected_currency})",
                record_ids=[],
                metrics={
                    "total": d_str(total),
                    "vital_few_count": len(vital_few),
                    "vital_few_share_pct": vital_share,
                },
            )
        ],
        warnings=warnings,
    )


def spc_check_tool(
    db: Session,
    ctx: TenantContext,
    args: SpcCheckArgs,
) -> ToolResult:
    """
    Individuals & Moving Range (I-MR) Statistical Process Control check:
      MR_i = |x_i - x_{i-1}|
      UCL  = x_bar + 2.66 * MR_bar
      LCL  = x_bar - 2.66 * MR_bar

    Control limits are computed strictly from historical months prior to the latest inspected month.
    """
    selected_currency = (args.currency or ctx.company.base_currency).upper()
    period: PeriodWindow | None = None
    warnings: list[str] = []

    if args.series is not None:
        values = [d_quant(v) for v in args.series]
        labels = (
            args.labels[: len(values)]
            if args.labels and len(args.labels) >= len(values)
            else [f"t{i + 1}" for i in range(len(values))]
        )
        subject = args.category or args.metric
    else:
        window = _resolve_history_window(
            db, ctx, args.start_date, args.end_date, selected_currency, months_back=12
        )
        if window is None:
            return ToolResult(
                tool_name="spc_check",
                ok=False,
                currency=selected_currency,
                error_code="insufficient_data",
                error_message=f"No posted monthly history found for {selected_currency} to run SPC I-MR.",
            )
        p_start, p_end = window
        period = PeriodWindow(start_date=p_start, end_date=p_end)

        if args.category:
            cat_ids = list(
                db.scalars(
                    select(Category.id).where(
                        Category.company_id == ctx.company.id,
                        func.lower(Category.name) == args.category.strip().lower(),
                    )
                ).all()
            )
            if not cat_ids:
                return ToolResult(
                    tool_name="spc_check",
                    ok=False,
                    currency=selected_currency,
                    period=period,
                    error_code="category_not_found",
                    error_message=f"Category '{args.category}' not found for company.",
                )
            txs = list(
                db.scalars(
                    select(Transaction).where(
                        Transaction.company_id == ctx.company.id,
                        Transaction.currency == selected_currency,
                        Transaction.status == "posted",
                        Transaction.category_id.in_(cat_ids),
                        Transaction.transaction_date >= p_start,
                        Transaction.transaction_date <= p_end,
                    )
                ).all()
            )
            monthly: dict[str, Decimal] = {mk: ZERO for mk in iter_months(p_start, p_end)}
            for tx in txs:
                mk = month_key(tx.transaction_date)
                if mk in monthly:
                    monthly[mk] = d_quant(monthly[mk] + d_quant(tx.amount))
            # Trim leading zero months before the series begins
            ordered_pairs = [(mk, monthly[mk]) for mk in sorted(monthly.keys())]
            first_nonzero = next((i for i, (_, v) in enumerate(ordered_pairs) if v != ZERO), None)
            if first_nonzero is None:
                ordered_pairs = []
            else:
                ordered_pairs = ordered_pairs[first_nonzero:]
            labels = [mk for mk, _ in ordered_pairs]
            values = [v for _, v in ordered_pairs]
            subject = args.category
        else:
            ov = FinancialAnalyticsService.get_overview(
                db, ctx.company, p_start, p_end, selected_currency
            )
            if ov.currency_warning:
                warnings.append(ov.currency_warning)
            active = [
                pt
                for pt in ov.revenue_vs_expenses
                if Decimal(pt.revenue) != ZERO or Decimal(pt.expenses) != ZERO
            ]
            labels = [pt.period for pt in active]
            if args.metric == "revenue":
                values = [d_quant(Decimal(pt.revenue)) for pt in active]
            elif args.metric == "expenses":
                values = [d_quant(Decimal(pt.expenses)) for pt in active]
            else:
                values = [d_quant(Decimal(pt.net_profit)) for pt in active]
            subject = args.metric

    if len(values) < 3:
        return ToolResult(
            tool_name="spc_check",
            ok=False,
            currency=selected_currency,
            period=period,
            error_code="insufficient_data",
            error_message=(
                f"SPC I-MR requires at least 3 data points (2+ prior baseline points + 1 inspected point); "
                f"found {len(values)} for '{subject}'."
            ),
        )

    # Compute I-MR baseline strictly from historical months prior to the latest inspected month
    baseline = values[:-1]
    x_bar = d_quant(sum(baseline, ZERO) / Decimal(len(baseline)))
    moving_ranges = [d_quant(abs(baseline[i] - baseline[i - 1])) for i in range(1, len(baseline))]
    mr_bar = d_quant(sum(moving_ranges, ZERO) / Decimal(len(moving_ranges)))

    ucl = d_quant(x_bar + IMR_FACTOR * mr_bar)
    lcl = d_quant(x_bar - IMR_FACTOR * mr_bar)

    points: list[dict[str, object]] = []
    anomalies: list[dict[str, object]] = []
    for idx, (lbl, val) in enumerate(zip(labels, values)):
        breach: str | None = None
        if val > ucl:
            breach = "above_ucl"
        elif val < lcl:
            breach = "below_lcl"
        pt_row = {
            "period": lbl,
            "value": d_str(val),
            "is_baseline": idx < len(values) - 1,
            "is_anomaly": breach is not None,
            "breach": breach,
        }
        points.append(pt_row)
        if breach is not None:
            anomalies.append(
                {
                    "period": lbl,
                    "subject": subject,
                    "value": d_str(val),
                    "breach": breach,
                    "limit": d_str(ucl if breach == "above_ucl" else lcl),
                    "deviation": d_str(val - (ucl if breach == "above_ucl" else lcl)),
                }
            )

    warnings.append(
        f"I-MR control limits computed from {len(baseline)} prior baseline observation(s) using "
        f"x_bar +/- 2.66 * MR_bar (x_bar={d_str(x_bar)}, MR_bar={d_str(mr_bar)})."
    )

    latest_lbl, latest_val = labels[-1], values[-1]
    latest_is_anomaly = any(a["period"] == latest_lbl for a in anomalies)
    summary = (
        f"SPC I-MR check ({subject}, {selected_currency}): x_bar={d_str(x_bar)}, MR_bar={d_str(mr_bar)}, "
        f"LCL={d_str(lcl)}, UCL={d_str(ucl)}; latest {latest_lbl}={d_str(latest_val)} "
        f"({'OUT OF CONTROL' if latest_is_anomaly else 'within control limits'}; "
        f"{len(anomalies)} total anomaly point(s))."
    )

    return ToolResult(
        tool_name="spc_check",
        ok=True,
        currency=selected_currency,
        period=period,
        summary=summary,
        data={
            "result_type": "actual",
            "method": "i_mr_2.66",
            "subject": subject,
            "currency": selected_currency,
            "baseline_count": len(baseline),
            "mean": d_str(x_bar),
            "mr_bar": d_str(mr_bar),
            "ucl": d_str(ucl),
            "lcl": d_str(lcl),
            "latest_period": latest_lbl,
            "latest_value": d_str(latest_val),
            "latest_is_anomaly": latest_is_anomaly,
            "anomaly_count": len(anomalies),
            "anomalies": anomalies,
            "points": points[-12:],
        },
        evidence=[
            ToolEvidence(
                source_type="spc_imr",
                label=f"SPC I-MR Control Chart: {subject} ({selected_currency})",
                record_ids=[],
                metrics={
                    "mean": d_str(x_bar),
                    "mr_bar": d_str(mr_bar),
                    "ucl": d_str(ucl),
                    "lcl": d_str(lcl),
                    "latest_value": d_str(latest_val),
                    "anomaly_count": len(anomalies),
                },
            )
        ],
        warnings=warnings,
    )


def register_stats_tools(registry: ToolRegistry) -> None:
    registry.register(
        name="forecast",
        description=(
            "Forecast revenue, expenses, or net profit using pure-Python Holt linear trend "
            "smoothing (alpha=0.5, beta=0.3) with approximate 80% confidence intervals."
        ),
        input_schema=ForecastArgs,
        handler=forecast_tool,
    )
    registry.register(
        name="pareto",
        description=(
            "Compute deterministic 80/20 Pareto concentration rankings for expenses or revenue "
            "across category, department, vendor, or customer dimensions."
        ),
        input_schema=ParetoArgs,
        handler=pareto_tool,
    )
    registry.register(
        name="spc_check",
        description=(
            "Detect statistical anomalies using an Individuals & Moving Range (I-MR) control "
            "chart with +/- 2.66 * MR_bar limits computed from prior baseline periods."
        ),
        input_schema=SpcCheckArgs,
        handler=spc_check_tool,
    )
