"""
Deterministic Scenario & Operations-Research tools (pure Python, zero extra dependencies).

Implements:
- `simulate_change`: single-category percentage change simulation with explicit revenue_coefficient
- `budget_optimize`: bounded single-budget greedy LP (exact for single linear constraint + box bounds)
- `monte_carlo`: reproducible Gaussian profit simulation (`n=5000`, `seed=42`, no hardcoded outputs)
- `what_if`: multi-lever profit scenario (`R' = R(1+g) + rho*(M'-M)`, explicit `rho=1.6` assumption)
- `sensitivity`: +/-10% one-at-a-time tornado sensitivity ranking
- `roi_analysis`: channel ROI/ROAS analysis with explicitly disclosed return_coefficient
"""
from __future__ import annotations

import math
import random
import statistics
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.models import Transaction
from app.services.analytics import FinancialAnalyticsService, HUNDRED, ZERO, d_quant, d_str, pct_str
from app.services.cfo_agent.contracts import PeriodWindow, ToolEvidence, ToolResult
from app.services.cfo_agent.tool_registry import ToolRegistry
from app.services.cfo_agent.tool_schemas import (
    BudgetChannelSpec,
    BudgetOptimizeArgs,
    MonteCarloArgs,
    RoiAnalysisArgs,
    SensitivityArgs,
    SimulateChangeArgs,
    WhatIfArgs,
)

DEFAULT_LP_CHANNELS: tuple[BudgetChannelSpec, ...] = (
    BudgetChannelSpec(name="Digital", return_per_unit=Decimal("2.9"), low=Decimal("40"), high=Decimal("90")),
    BudgetChannelSpec(name="Partnerships", return_per_unit=Decimal("3.4"), low=Decimal("30"), high=Decimal("100")),
    BudgetChannelSpec(name="Events", return_per_unit=Decimal("1.8"), low=Decimal("20"), high=Decimal("60")),
)


def _resolve_period_from_db(
    db: Session,
    ctx: TenantContext,
    start_date: date | None,
    end_date: date | None,
    currency: str,
    *,
    default_months: int = 1,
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
    if default_months <= 1:
        s = date(latest_date.year, latest_date.month, 1)
        return s, latest_date
    # Walk back (default_months - 1) calendar months to the 1st of that month
    y, m = latest_date.year, latest_date.month
    total_m = y * 12 + (m - 1) - (default_months - 1)
    sy, sm = divmod(total_m, 12)
    return date(sy, sm + 1, 1), latest_date


def _load_what_if_baselines(
    db: Session,
    ctx: TenantContext,
    currency: str,
    start_date: date | None,
    end_date: date | None,
    *,
    baseline_revenue: Decimal | None,
    baseline_marketing: Decimal | None,
    baseline_salaries: Decimal | None,
    baseline_other_expenses: Decimal | None,
) -> tuple[Decimal, Decimal, Decimal, Decimal, PeriodWindow | None, list[str]] | None:
    """Resolve (R, M, S, O, period, notes) from explicit overrides or FinancialAnalyticsService."""
    notes: list[str] = []
    if (
        baseline_revenue is not None
        and baseline_marketing is not None
        and baseline_salaries is not None
        and baseline_other_expenses is not None
    ):
        period = PeriodWindow(start_date=start_date, end_date=end_date) if start_date and end_date else None
        notes.append("Baselines supplied explicitly by caller parameters.")
        return (
            d_quant(baseline_revenue),
            d_quant(baseline_marketing),
            d_quant(baseline_salaries),
            d_quant(baseline_other_expenses),
            period,
            notes,
        )

    resolved = _resolve_period_from_db(db, ctx, start_date, end_date, currency, default_months=1)
    if resolved is None:
        return None
    p_start, p_end = resolved
    period = PeriodWindow(start_date=p_start, end_date=p_end)

    ov = FinancialAnalyticsService.get_overview(db, ctx.company, p_start, p_end, currency)
    exp = FinancialAnalyticsService.get_expense_analytics(db, ctx.company, p_start, p_end, currency)
    if not ov.has_data:
        return None

    r_val = d_quant(baseline_revenue if baseline_revenue is not None else Decimal(ov.total_revenue))
    total_exp = d_quant(Decimal(ov.total_expenses))
    cat_map = {item.name.strip().lower(): d_quant(Decimal(item.amount)) for item in exp.by_category}
    m_val = d_quant(baseline_marketing if baseline_marketing is not None else cat_map.get("marketing", ZERO))
    s_val = d_quant(baseline_salaries if baseline_salaries is not None else cat_map.get("salaries", ZERO))
    computed_other = d_quant(max(ZERO, total_exp - m_val - s_val))
    o_val = d_quant(baseline_other_expenses if baseline_other_expenses is not None else computed_other)
    if ov.currency_warning:
        notes.append(ov.currency_warning)
    return r_val, m_val, s_val, o_val, period, notes


def _eval_what_if(
    r: Decimal,
    m: Decimal,
    s: Decimal,
    o: Decimal,
    *,
    g_pct: Decimal,
    m_pct: Decimal,
    s_pct: Decimal,
    o_pct: Decimal,
    rho: Decimal,
) -> tuple[Decimal, Decimal, Decimal, Decimal, Decimal, Decimal]:
    """
    Evaluate:
      M' = M * (1 + m)
      R' = R * (1 + g) + rho * (M' - M)
      S' = S * (1 + s)
      O' = O * (1 + o)
      E' = M' + S' + O'
      P' = R' - E'
    """
    m_new = d_quant(m * (Decimal("1") + m_pct / HUNDRED))
    s_new = d_quant(s * (Decimal("1") + s_pct / HUNDRED))
    o_new = d_quant(o * (Decimal("1") + o_pct / HUNDRED))
    r_new = d_quant(r * (Decimal("1") + g_pct / HUNDRED) + rho * (m_new - m))
    e_new = d_quant(m_new + s_new + o_new)
    p_new = d_quant(r_new - e_new)
    return r_new, m_new, s_new, o_new, e_new, p_new


def simulate_change_tool(
    db: Session,
    ctx: TenantContext,
    args: SimulateChangeArgs,
) -> ToolResult:
    """
    Simulate a percentage change to an expense category (or department) on real baseline data.

    Formulas (Decimal, ROUND_HALF_UP):
      expense_delta    = baseline_spend * (change_pct / 100)
      direct_savings   = -expense_delta
      revenue_impact   = expense_delta * revenue_coefficient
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


def budget_optimize_tool(
    db: Session,
    ctx: TenantContext,
    args: BudgetOptimizeArgs,
) -> ToolResult:
    """
    Bounded single-budget linear optimization via exact greedy marginal-return allocation.

    Mathematical validity:
    Greedy allocation sorted by descending `return_per_unit` is globally optimal for a
    single linear budget constraint (`sum(x_i) <= total`) with box bounds (`low_i <= x_i <= high_i`).
    Returns `ok=False, error_code="infeasible"` whenever `sum(low_i) > total`.
    """
    selected_currency = (args.currency or ctx.company.base_currency).upper()
    period = (
        PeriodWindow(start_date=args.start_date, end_date=args.end_date)
        if args.start_date and args.end_date
        else None
    )

    channels = list(args.channels) if args.channels is not None else list(DEFAULT_LP_CHANNELS)
    using_default_channels = args.channels is None
    raw_total = d_quant(args.total)
    # v1.5 U-06: if caller supplies full currency (e.g. 155000 or 215000), normalize to thousands
    if using_default_channels and raw_total >= Decimal("1000.00"):
        input_total_egp = raw_total
        total = d_quant(raw_total / Decimal("1000"))
    else:
        total = raw_total
        input_total_egp = d_quant(raw_total * Decimal("1000"))

    min_required = d_quant(sum((d_quant(ch.low) for ch in channels), ZERO))
    max_capacity = d_quant(sum((d_quant(ch.high) for ch in channels), ZERO))
    left = d_quant(total - min_required)

    if left < ZERO:
        return ToolResult(
            tool_name="budget_optimize",
            ok=False,
            currency=selected_currency,
            period=period,
            error_code="infeasible",
            error_message=(
                f"Infeasible constraints: sum of channel minimum bounds ({d_str(min_required)}) "
                f"exceeds total budget ({d_str(total)}) by {d_str(abs(left))}."
            ),
            data={
                "feasible": False,
                "total_budget": d_str(total),
                "min_required_budget": d_str(min_required),
                "shortfall": d_str(abs(left)),
            },
            warnings=[
                "Greedy bounded LP infeasible: reduce minimum channel bounds or increase total budget."
            ],
        )

    ranked_channels = sorted(channels, key=lambda c: c.return_per_unit, reverse=True)
    alloc: dict[str, Decimal] = {ch.name: d_quant(ch.low) for ch in channels}

    for ch in ranked_channels:
        if ch.return_per_unit <= ZERO or left <= ZERO:
            break
        room = d_quant(d_quant(ch.high) - alloc[ch.name])
        add = min(room, left)
        if add > ZERO:
            alloc[ch.name] = d_quant(alloc[ch.name] + add)
            left = d_quant(left - add)

    allocated_total = d_quant(sum(alloc.values(), ZERO))
    expected_return = d_quant(
        sum((alloc[ch.name] * ch.return_per_unit for ch in channels), ZERO)
    )

    # Right-hand shadow price of the budget constraint: marginal return of +1 additional
    # unit of budget goes to the highest-return positive channel that still has headroom
    # (`allocated < high`). Saturated upper-bound channels cannot accept additional budget.
    marginal_channel: BudgetChannelSpec | None = None
    if left == ZERO:
        for ch in ranked_channels:
            if ch.return_per_unit <= ZERO:
                break
            if alloc[ch.name] < d_quant(ch.high):
                marginal_channel = ch
                break

    shadow_price = (
        d_quant(marginal_channel.return_per_unit)
        if marginal_channel is not None
        else ZERO
    )

    warnings: list[str] = [
        "SIMULATED OUTPUT — Greedy LP is exact ONLY for a single linear budget constraint "
        "with per-channel [low, high] bounds. Return-per-unit coefficients are illustrative assumptions."
    ]
    if using_default_channels:
        warnings.append(
            "Using default illustrative marketing channel coefficients "
            "(Digital=2.9 [40-90], Partnerships=3.4 [30-100], Events=1.8 [20-60])."
        )
    # v1.3 TOOL-06 contradiction check against OLS data estimate (TOOL-13)
    try:
        min_ret = min(ch.return_per_unit for ch in channels)
        if db is not None and min_ret > Decimal("1"):
            from app.services.cfo_agent.tool_schemas import EstimateMarketingResponseArgs
            from app.services.cfo_agent.tools.marketing_response_tools import estimate_marketing_response_tool

            ols_res = estimate_marketing_response_tool(
                db,
                ctx,
                EstimateMarketingResponseArgs(category="Marketing", months_back=12, currency=selected_currency),
            )
            if ols_res.ok and ols_res.data.get("rho_hat") is not None:
                rho_hat_val = Decimal(str(ols_res.data["rho_hat"]))
                if rho_hat_val < Decimal("1"):
                    unrel_note = " (تقدير غير موثوق / unreliable estimate)" if not ols_res.data.get("reliable") else ""
                    warnings.append(
                        f"Assumption contradiction warning: entered channel returns (min={d_str(min_ret)}) "
                        f"exceed the data OLS estimate (rho_hat={ols_res.data['rho_hat']}){unrel_note}; results depend on your assumptions. "
                        f"(العوائد المُدخلة أعلى بكثير من تقدير البيانات {ols_res.data['rho_hat']}{unrel_note}؛ النتيجة تعتمد على افتراضاتك.)"
                    )
    except Exception:
        pass
    if left > ZERO:
        warnings.append(
            f"Unallocated surplus of {d_str(left)} remains because total budget ({d_str(total)}) "
            f"exceeds maximum positive-return capacity ({d_str(max_capacity)}); shadow price is 0.00."
        )
    elif marginal_channel is None:
        warnings.append(
            "All positive-return channels are at their upper bounds; additional budget beyond "
            f"{d_str(total)} yields 0.00 marginal return (shadow price is 0.00)."
        )

    channel_rows = [
        {
            "name": ch.name,
            "return_per_unit": d_str(ch.return_per_unit),
            "low": d_str(ch.low),
            "high": d_str(ch.high),
            "allocated": d_str(alloc[ch.name]),
            "expected_return": d_str(alloc[ch.name] * ch.return_per_unit),
            "binding": (
                "upper"
                if alloc[ch.name] == d_quant(ch.high)
                else ("lower" if alloc[ch.name] == d_quant(ch.low) else "marginal")
            ),
        }
        for ch in channels
    ]

    alloc_str_map = {ch.name: d_str(alloc[ch.name]) for ch in channels}
    alloc_summary = ", ".join(f"{k}: {v}" for k, v in alloc_str_map.items())
    summary = (
        f"Optimal bounded LP allocation (total {d_str(total)}, {selected_currency}): "
        f"{alloc_summary}; expected return {d_str(expected_return)}, shadow price {d_str(shadow_price)}."
    )

    return ToolResult(
        tool_name="budget_optimize",
        ok=True,
        currency=selected_currency,
        period=period,
        summary=summary,
        data={
            "result_type": "simulated",
            "feasible": True,
            "currency": selected_currency,
            "unit": f"thousand_{selected_currency}",
            "input_total_egp": d_str(input_total_egp),
            "total_budget": d_str(total),
            "allocated_total": d_str(allocated_total),
            "unallocated_budget": d_str(left),
            "unallocated": d_str(left),
            "allocations": alloc_str_map,
            "channels": channel_rows,
            "expected_return": d_str(expected_return),
            "return_gross": d_str(expected_return),
            "return_net": d_str(d_quant(expected_return - allocated_total)),
            "shadow_price": d_str(shadow_price),
            "marginal_channel": marginal_channel.name if marginal_channel else None,
            "assumptions": [
                {
                    "name": "channel_returns",
                    "label": "Channel Return-per-Unit Coefficients",
                    "value": ", ".join(f"{c.name}={d_str(c.return_per_unit)}" for c in channels),
                    "source": "user" if args.channels else "default",
                    "note": "Channel return coefficients are user/illustrative assumptions, not derived from company ledger data.",
                }
            ],
        },
        evidence=[
            ToolEvidence(
                source_type="budget_optimize",
                label=f"Bounded Single-Budget LP ({selected_currency})",
                record_ids=[],
                metrics={
                    **alloc_str_map,
                    "total_budget": d_str(total),
                    "expected_return": d_str(expected_return),
                    "shadow_price": d_str(shadow_price),
                },
            )
        ],
        warnings=warnings,
    )


def monte_carlo_tool(
    db: Session,
    ctx: TenantContext,
    args: MonteCarloArgs,
) -> ToolResult:
    """
    Reproducible Gaussian Monte Carlo profit simulation (`n=5000`, `seed=42`).

    Derives mean (latest month) and standard deviation (monthly history) from real
    `FinancialAnalyticsService` data unless explicitly parameterized. Never hardcodes outputs.
    """
    selected_currency = (args.currency or ctx.company.base_currency).upper()
    period: PeriodWindow | None = None
    warnings: list[str] = []

    if (
        args.revenue_mean is not None
        and args.revenue_sd is not None
        and args.expense_mean is not None
        and args.expense_sd is not None
    ):
        r_mean_dec = d_quant(args.revenue_mean)
        r_sd_dec = d_quant(args.revenue_sd)
        e_mean_dec = d_quant(args.expense_mean)
        e_sd_dec = d_quant(args.expense_sd)
        if args.start_date and args.end_date:
            period = PeriodWindow(start_date=args.start_date, end_date=args.end_date)
        data_source_note = "explicit caller parameters"
    else:
        resolved = _resolve_period_from_db(
            db, ctx, args.start_date, args.end_date, selected_currency, default_months=12
        )
        if resolved is None:
            return ToolResult(
                tool_name="monte_carlo",
                ok=False,
                currency=selected_currency,
                error_code="insufficient_data",
                error_message=(
                    f"No posted financial history available for {selected_currency} to calibrate "
                    "Monte Carlo parameters."
                ),
            )
        p_start, p_end = resolved
        period = PeriodWindow(start_date=p_start, end_date=p_end)
        ov = FinancialAnalyticsService.get_overview(db, ctx.company, p_start, p_end, selected_currency)
        if ov.currency_warning:
            warnings.append(ov.currency_warning)

        active_points = [
            pt
            for pt in ov.revenue_vs_expenses
            if Decimal(pt.revenue) != ZERO or Decimal(pt.expenses) != ZERO
        ]
        if len(active_points) < 2:
            return ToolResult(
                tool_name="monte_carlo",
                ok=False,
                currency=selected_currency,
                period=period,
                error_code="insufficient_data",
                error_message=(
                    f"Monte Carlo calibration requires at least 2 active months of posted data in "
                    f"{selected_currency} (found {len(active_points)}); pass explicit mean/sd parameters "
                    "or expand the date range."
                ),
            )

        revs = [float(Decimal(pt.revenue)) for pt in active_points]
        exps = [float(Decimal(pt.expenses)) for pt in active_points]

        # Latest month serves as mean; sample SD of monthly deltas (or levels if only 2 months)
        r_mean_dec = d_quant(args.revenue_mean if args.revenue_mean is not None else Decimal(active_points[-1].revenue))
        e_mean_dec = d_quant(args.expense_mean if args.expense_mean is not None else Decimal(active_points[-1].expenses))

        if args.revenue_sd is not None:
            r_sd_dec = d_quant(args.revenue_sd)
            sigma_mode = "user"
        else:
            r_diffs = [revs[i] - revs[i - 1] for i in range(1, len(revs))]
            e_diffs_all = [exps[i] - exps[i - 1] for i in range(1, len(exps))]
            from app.core.config import get_settings as _get_mc_settings

            use_robust = bool(getattr(_get_mc_settings(), "cfo_agent_mc_robust_sigma", False))
            sigma_mode = "all_changes"
            if use_robust and len(r_diffs) >= 6:
                profits_prior = [revs[i] - exps[i] for i in range(len(revs) - 1)]
                p_mean = statistics.fmean(profits_prior)
                p_mrs = [abs(profits_prior[i] - profits_prior[i - 1]) for i in range(1, len(profits_prior))]
                p_mr_bar = statistics.fmean(p_mrs) if p_mrs else 0.0
                p_lcl = p_mean - 2.66 * p_mr_bar
                p_ucl = p_mean + 2.66 * p_mr_bar
                last_profit = revs[-1] - exps[-1]
                if last_profit < p_lcl or last_profit > p_ucl:
                    r_diffs = r_diffs[:-1]
                    sigma_mode = "excluding_last"
            r_sd_val = statistics.stdev(r_diffs) if len(r_diffs) >= 2 else statistics.stdev(revs)
            r_sd_dec = d_quant(Decimal(f"{r_sd_val:.4f}"))

        if args.expense_sd is not None:
            e_sd_dec = d_quant(args.expense_sd)
        else:
            e_diffs = [exps[i] - exps[i - 1] for i in range(1, len(exps))]
            if sigma_mode == "excluding_last" and len(e_diffs) >= 3:
                e_diffs = e_diffs[:-1]
            e_sd_val = statistics.stdev(e_diffs) if len(e_diffs) >= 2 else statistics.stdev(exps)
            e_sd_dec = d_quant(Decimal(f"{e_sd_val:.4f}"))

        data_source_note = f"{len(active_points)} active months of posted ledger history"
        # v1.5 U-04: default target = mean of prior months (Jan-Nov = 327,909.09 on 12-mo data)
        if len(active_points) >= 3:
            prior_profits = [revs[i] - exps[i] for i in range(len(revs) - 1)]
            default_target_dec = d_quant(Decimal(f"{statistics.fmean(prior_profits):.4f}"))
        else:
            default_target_dec = d_quant(r_mean_dec - e_mean_dec)

    baseline_profit = d_quant(r_mean_dec - e_mean_dec)
    if "sigma_mode" not in locals():
        sigma_mode = "user"
    if "default_target_dec" not in locals():
        default_target_dec = baseline_profit
    target_source = "user" if args.target is not None else "data"
    target_dec = d_quant(args.target if args.target is not None else default_target_dec)

    # Convert Decimal -> float strictly at the simulation boundary
    r_mean_f = float(r_mean_dec)
    r_sd_f = float(r_sd_dec)
    e_mean_f = float(e_mean_dec)
    e_sd_f = float(e_sd_dec)
    target_f = float(target_dec)

    rng = random.Random(args.seed)
    n_iter = args.n
    samples = sorted(rng.gauss(r_mean_f, r_sd_f) - rng.gauss(e_mean_f, e_sd_f) for _ in range(n_iter))

    median_v = d_quant(Decimal(f"{statistics.median(samples):.4f}"))
    mean_v = d_quant(Decimal(f"{statistics.fmean(samples):.4f}"))
    p5_v = d_quant(Decimal(f"{samples[int(0.05 * n_iter)]:.4f}"))
    p25_v = d_quant(Decimal(f"{samples[int(0.25 * n_iter)]:.4f}"))
    p75_v = d_quant(Decimal(f"{samples[int(0.75 * n_iter)]:.4f}"))
    p95_v = d_quant(Decimal(f"{samples[min(n_iter - 1, int(0.95 * n_iter))]:.4f}"))
    prob_below = sum(1 for x in samples if x < target_f) / n_iter
    prob_below_dec = d_quant(Decimal(f"{prob_below:.6f}"))
    prob_below_pct = d_quant(Decimal(f"{prob_below * 100.0:.4f}"))

    # Compact 12-bin histogram for Scenario Lab visualization
    lo_edge = samples[0]
    hi_edge = samples[-1]
    bins = 12
    histogram: list[dict[str, object]] = []
    if hi_edge > lo_edge:
        width = (hi_edge - lo_edge) / bins
        counts = [0] * bins
        for val in samples:
            idx = min(bins - 1, int((val - lo_edge) / width))
            counts[idx] += 1
        for i in range(bins):
            b_start = lo_edge + i * width
            b_end = lo_edge + (i + 1) * width
            histogram.append(
                {
                    "bin_start": d_str(Decimal(f"{b_start:.4f}")),
                    "bin_end": d_str(Decimal(f"{b_end:.4f}")),
                    "count": counts[i],
                }
            )
    else:
        histogram.append(
            {
                "bin_start": d_str(Decimal(f"{lo_edge:.4f}")),
                "bin_end": d_str(Decimal(f"{hi_edge:.4f}")),
                "count": n_iter,
            }
        )

    warnings.append(
        f"SIMULATED OUTPUT — Monte Carlo (n={n_iter}, seed={args.seed}) calibrated from {data_source_note} "
        f"(sigma_mode={sigma_mode}, target={d_str(target_dec)} [{target_source}]). "
        "Probability is conditional on the displayed target."
    )
    if sigma_mode == "excluding_last":
        warnings.append(
            "Warning: prob_below_target may saturate near 1.0000 because sigma excludes the latest-month shock. "
            "(الاحتمال مشبع تقريبًا عند 1.0000 لأن σ بعد استبعاد الشهر الأخير صغير.)"
        )

    summary = (
        f"Monte Carlo profit simulation ({selected_currency}, n={n_iter}, seed={args.seed}): "
        f"median {d_str(median_v)}, P5 {d_str(p5_v)}, P95 {d_str(p95_v)}, "
        f"P(profit < {d_str(target_dec)}) = {d_str(prob_below_pct)}%."
    )

    return ToolResult(
        tool_name="monte_carlo",
        ok=True,
        currency=selected_currency,
        period=period,
        summary=summary,
        data={
            "result_type": "simulated",
            "currency": selected_currency,
            "n": n_iter,
            "seed": args.seed,
            "target": d_str(target_dec),
            "target_source": target_source,
            "sigma_mode": sigma_mode,
            "inputs": {
                "revenue_mean": d_str(r_mean_dec),
                "revenue_sd": d_str(r_sd_dec),
                "expense_mean": d_str(e_mean_dec),
                "expense_sd": d_str(e_sd_dec),
                "calibration_source": data_source_note,
            },
            "median": d_str(median_v),
            "mean": d_str(mean_v),
            "p5": d_str(p5_v),
            "p25": d_str(p25_v),
            "p75": d_str(p75_v),
            "p95": d_str(p95_v),
            "prob_below_target": d_str(prob_below_dec),
            "prob_below_target_pct": d_str(prob_below_pct),
            "histogram": histogram,
        },
        evidence=[
            ToolEvidence(
                source_type="monte_carlo",
                label=f"Monte Carlo Simulation ({selected_currency}, n={n_iter}, seed={args.seed})",
                record_ids=[],
                metrics={
                    "median": d_str(median_v),
                    "p5": d_str(p5_v),
                    "p95": d_str(p95_v),
                    "target": d_str(target_dec),
            "target_source": target_source,
            "sigma_mode": sigma_mode,
                    "prob_below_target_pct": d_str(prob_below_pct),
                },
            )
        ],
        warnings=warnings,
    )


def what_if_tool(
    db: Session,
    ctx: TenantContext,
    args: WhatIfArgs,
) -> ToolResult:
    """
    Multi-lever What-if profit model with explicitly disclosed revenue coefficient `rho` (default 1.6):
      M' = M * (1 + m)
      R' = R * (1 + g) + rho * (M' - M)
      P' = R' - (M' + S * (1 + s) + O * (1 + o))
    """
    selected_currency = (args.currency or ctx.company.base_currency).upper()
    loaded = _load_what_if_baselines(
        db,
        ctx,
        selected_currency,
        args.start_date,
        args.end_date,
        baseline_revenue=args.baseline_revenue,
        baseline_marketing=args.baseline_marketing,
        baseline_salaries=args.baseline_salaries,
        baseline_other_expenses=args.baseline_other_expenses,
    )
    if loaded is None:
        return ToolResult(
            tool_name="what_if",
            ok=False,
            currency=selected_currency,
            error_code="insufficient_data",
            error_message=(
                f"No posted baseline data found for {selected_currency}. "
                "Provide a valid reporting period with posted transactions or explicit baselines."
            ),
        )

    r_base, m_base, s_base, o_base, period, extra_notes = loaded
    e_base = d_quant(m_base + s_base + o_base)
    p_base = d_quant(r_base - e_base)
    rho = d_quant(args.revenue_coefficient)

    r_new, m_new, s_new, o_new, e_new, p_new = _eval_what_if(
        r_base,
        m_base,
        s_base,
        o_base,
        g_pct=args.revenue_growth_pct,
        m_pct=args.marketing_change_pct,
        s_pct=args.salaries_change_pct,
        o_pct=args.other_expenses_change_pct,
        rho=rho,
    )
    profit_delta = d_quant(p_new - p_base)
    revenue_delta = d_quant(r_new - r_base)
    expense_delta = d_quant(e_new - e_base)

    warnings = [
        f"SIMULATED OUTPUT — Assumed marketing-to-revenue elasticity coefficient rho = {d_str(rho)} "
        "(assumed modeling parameter, NOT an empirically observed company fact).",
        *extra_notes,
    ]
    profit_delta_pct = pct_str(profit_delta, p_base)
    if profit_delta_pct is None:
        warnings.append("Profit change percentage is null because baseline profit is 0.00.")

    summary = (
        f"What-if scenario ({selected_currency}, rho={d_str(rho)}): "
        f"revenue {d_str(r_base)} -> {d_str(r_new)}, expenses {d_str(e_base)} -> {d_str(e_new)}, "
        f"projected profit {d_str(p_new)} (delta {d_str(profit_delta)} vs baseline {d_str(p_base)})."
    )

    return ToolResult(
        tool_name="what_if",
        ok=True,
        currency=selected_currency,
        period=period,
        summary=summary,
        data={
            "result_type": "simulated",
            "currency": selected_currency,
            "assumptions": {
                "revenue_coefficient_rho": d_str(rho),
                "formula": "R' = R(1+g) + rho*(M'-M); P' = R' - (M' + S(1+s) + O(1+o))",
            },
            "inputs": {
                "revenue_growth_pct": d_str(args.revenue_growth_pct),
                "marketing_change_pct": d_str(args.marketing_change_pct),
                "salaries_change_pct": d_str(args.salaries_change_pct),
                "other_expenses_change_pct": d_str(args.other_expenses_change_pct),
                "revenue_coefficient": d_str(rho),
            },
            "baseline": {
                "revenue": d_str(r_base),
                "marketing": d_str(m_base),
                "salaries": d_str(s_base),
                "other_expenses": d_str(o_base),
                "total_expenses": d_str(e_base),
                "net_profit": d_str(p_base),
            },
            "projected": {
                "revenue": d_str(r_new),
                "marketing": d_str(m_new),
                "salaries": d_str(s_new),
                "other_expenses": d_str(o_new),
                "total_expenses": d_str(e_new),
                "net_profit": d_str(p_new),
            },
            "baseline_profit": d_str(p_base),
            "projected_profit": d_str(p_new),
            "revenue_delta": d_str(revenue_delta),
            "expense_delta": d_str(expense_delta),
            "profit_delta": d_str(profit_delta),
            "profit_delta_pct": profit_delta_pct,
        },
        evidence=[
            ToolEvidence(
                source_type="what_if",
                label=f"What-If Scenario ({selected_currency}, rho={d_str(rho)})",
                record_ids=[],
                metrics={
                    "baseline_profit": d_str(p_base),
                    "projected_profit": d_str(p_new),
                    "profit_delta": d_str(profit_delta),
                    "revenue_coefficient_rho": d_str(rho),
                },
            )
        ],
        warnings=warnings,
    )


def sensitivity_tool(
    db: Session,
    ctx: TenantContext,
    args: SensitivityArgs,
) -> ToolResult:
    """Rank net-profit sensitivity across +/-delta_pct% (default +/-10%) one-at-a-time shocks."""
    selected_currency = (args.currency or ctx.company.base_currency).upper()
    loaded = _load_what_if_baselines(
        db,
        ctx,
        selected_currency,
        args.start_date,
        args.end_date,
        baseline_revenue=args.baseline_revenue,
        baseline_marketing=args.baseline_marketing,
        baseline_salaries=args.baseline_salaries,
        baseline_other_expenses=args.baseline_other_expenses,
    )
    if loaded is None:
        return ToolResult(
            tool_name="sensitivity",
            ok=False,
            currency=selected_currency,
            error_code="insufficient_data",
            error_message=(
                f"No posted baseline data found for {selected_currency} to run sensitivity analysis."
            ),
        )

    r_base, m_base, s_base, o_base, period, extra_notes = loaded
    p_base = d_quant(r_base - (m_base + s_base + o_base))
    dp = d_quant(args.delta_pct)
    rho = d_quant(args.revenue_coefficient)

    levers = [
        ("Revenue", "g_pct"),
        ("Other Expenses", "o_pct"),
        ("Salaries", "s_pct"),
        ("Marketing", "m_pct"),
    ]
    rows: list[dict[str, object]] = []
    for label, kwarg_key in levers:
        low_kwargs = {"g_pct": ZERO, "m_pct": ZERO, "s_pct": ZERO, "o_pct": ZERO, "rho": rho}
        high_kwargs = dict(low_kwargs)
        low_kwargs[kwarg_key] = -dp
        high_kwargs[kwarg_key] = dp

        _, _, _, _, _, p_minus = _eval_what_if(r_base, m_base, s_base, o_base, **low_kwargs)
        _, _, _, _, _, p_plus = _eval_what_if(r_base, m_base, s_base, o_base, **high_kwargs)
        impact_minus = d_quant(p_minus - p_base)
        impact_plus = d_quant(p_plus - p_base)
        swing = d_quant(abs(p_plus - p_minus))
        rows.append(
            {
                "factor": label,
                "shock_pct": d_str(dp),
                "profit_at_minus_pct": d_str(p_minus),
                "profit_at_plus_pct": d_str(p_plus),
                "impact_at_minus_pct": d_str(impact_minus),
                "impact_at_plus_pct": d_str(impact_plus),
                "total_swing": d_str(swing),
                "_swing_dec": swing,
            }
        )

    rows.sort(key=lambda r: r["_swing_dec"], reverse=True)  # type: ignore[arg-type,return-value]
    ranked = [{k: v for k, v in row.items() if k != "_swing_dec"} for row in rows]
    for idx, row in enumerate(ranked, start=1):
        row["rank"] = idx

    warnings = [
        f"SIMULATED OUTPUT — One-at-a-time sensitivity under +/-{d_str(dp)}% shocks using "
        f"assumed marketing revenue_coefficient rho = {d_str(rho)}.",
        *extra_notes,
    ]
    top_factor = ranked[0]["factor"]
    top_swing = ranked[0]["total_swing"]
    summary = (
        f"Sensitivity ranking (+/-{d_str(dp)}%, {selected_currency}, rho={d_str(rho)}): "
        f"#1 profit driver is {top_factor} (total swing {top_swing} around baseline profit {d_str(p_base)})."
    )

    return ToolResult(
        tool_name="sensitivity",
        ok=True,
        currency=selected_currency,
        period=period,
        summary=summary,
        data={
            "result_type": "simulated",
            "currency": selected_currency,
            "delta_pct": d_str(dp),
            "revenue_coefficient_rho": d_str(rho),
            "baseline_profit": d_str(p_base),
            "factors": ranked,
        },
        evidence=[
            ToolEvidence(
                source_type="sensitivity",
                label=f"Sensitivity Analysis (+/-{d_str(dp)}%, {selected_currency})",
                record_ids=[],
                metrics={
                    "baseline_profit": d_str(p_base),
                    "top_driver": str(top_factor),
                    "top_swing": str(top_swing),
                    "revenue_coefficient_rho": d_str(rho),
                },
            )
        ],
        warnings=warnings,
    )


def roi_analysis_tool(
    db: Session,
    ctx: TenantContext,
    args: RoiAnalysisArgs,
) -> ToolResult:
    """Evaluate channel ROI/ROAS using actual category spend and an explicitly disclosed return_coefficient."""
    selected_currency = (args.currency or ctx.company.base_currency).upper()
    period: PeriodWindow | None = None
    warnings: list[str] = []

    if args.spend_override is not None:
        spend = d_quant(args.spend_override)
        spend_source = "caller spend_override"
        if args.start_date and args.end_date:
            period = PeriodWindow(start_date=args.start_date, end_date=args.end_date)
    else:
        resolved = _resolve_period_from_db(
            db, ctx, args.start_date, args.end_date, selected_currency, default_months=1
        )
        if resolved is None:
            return ToolResult(
                tool_name="roi_analysis",
                ok=False,
                currency=selected_currency,
                error_code="insufficient_data",
                error_message=(
                    f"No posted expense data found for {selected_currency} to measure spend for '{args.channel}'."
                ),
            )
        p_start, p_end = resolved
        period = PeriodWindow(start_date=p_start, end_date=p_end)
        exp = FinancialAnalyticsService.get_expense_analytics(
            db, ctx.company, p_start, p_end, selected_currency
        )
        needle = args.channel.strip().lower()
        matched = next((item for item in exp.by_category if item.name.strip().lower() == needle), None)
        if matched is None:
            matched = next((item for item in exp.by_department if item.name.strip().lower() == needle), None)
        if matched is None:
            return ToolResult(
                tool_name="roi_analysis",
                ok=False,
                currency=selected_currency,
                period=period,
                error_code="category_not_found",
                error_message=(
                    f"Channel/category '{args.channel}' not found in posted {selected_currency} expenses "
                    f"for {p_start.isoformat()} to {p_end.isoformat()}."
                ),
            )
        spend = d_quant(Decimal(matched.amount))
        spend_source = f"posted ledger spend ({matched.name}, {p_start.isoformat()}..{p_end.isoformat()})"

    coeff = d_quant(args.return_coefficient)
    estimated_return = d_quant(spend * coeff)
    net_return = d_quant(estimated_return - spend)
    roi_pct = pct_str(net_return, spend)

    warnings.append(
        f"ESTIMATED OUTPUT — Return coefficient ({d_str(coeff)}x) is an assumed modeling input "
        f"(not observed attribution). Spend sourced from {spend_source}."
    )
    if roi_pct is None:
        warnings.append("ROI percentage is null because channel spend is 0.00.")

    summary = (
        f"ROI analysis for {args.channel} ({selected_currency}): spend {d_str(spend)}, "
        f"assumed return coefficient {d_str(coeff)}x -> estimated return {d_str(estimated_return)}, "
        f"net return {d_str(net_return)} (ROI {roi_pct or 'N/A'}%)."
    )

    return ToolResult(
        tool_name="roi_analysis",
        ok=True,
        currency=selected_currency,
        period=period,
        summary=summary,
        data={
            "result_type": "estimated",
            "currency": selected_currency,
            "channel": args.channel,
            "spend": d_str(spend),
            "spend_source": spend_source,
            "return_coefficient": d_str(coeff),
            "estimated_return": d_str(estimated_return),
            "net_return": d_str(net_return),
            "roi_pct": roi_pct,
            "assumptions": [
                f"return_coefficient = {d_str(coeff)}x (assumed revenue/return per 1.00 unit of spend)",
                f"spend_source = {spend_source}",
            ],
        },
        evidence=[
            ToolEvidence(
                source_type="roi_analysis",
                label=f"ROI Analysis: {args.channel} ({selected_currency})",
                record_ids=[],
                metrics={
                    "spend": d_str(spend),
                    "return_coefficient": d_str(coeff),
                    "estimated_return": d_str(estimated_return),
                    "net_return": d_str(net_return),
                    "roi_pct": roi_pct,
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
    registry.register(
        name="budget_optimize",
        description=(
            "Solve a bounded single-budget allocation problem via exact greedy linear optimization "
            "with channel [low, high] bounds, expected return, shadow price, and infeasibility detection."
        ),
        input_schema=BudgetOptimizeArgs,
        handler=budget_optimize_tool,
    )
    registry.register(
        name="monte_carlo",
        description=(
            "Run a reproducible Gaussian Monte Carlo profit simulation (default n=5000, seed=42) "
            "calibrated from real monthly ledger history or explicit parameters."
        ),
        input_schema=MonteCarloArgs,
        handler=monte_carlo_tool,
    )
    registry.register(
        name="what_if",
        description=(
            "Model multi-lever profit scenarios (revenue growth, Marketing, Salaries, other expenses) "
            "with an explicitly disclosed marketing elasticity coefficient rho (default 1.6)."
        ),
        input_schema=WhatIfArgs,
        handler=what_if_tool,
    )
    registry.register(
        name="sensitivity",
        description=(
            "Rank profit drivers under +/-delta_pct% (default +/-10%) one-at-a-time shocks "
            "using the What-if model and explicitly disclosed rho assumption."
        ),
        input_schema=SensitivityArgs,
        handler=sensitivity_tool,
    )
    registry.register(
        name="roi_analysis",
        description=(
            "Estimate channel return, net return, and ROI% from real posted spend and an "
            "explicitly disclosed return_coefficient assumption."
        ),
        input_schema=RoiAnalysisArgs,
        handler=roi_analysis_tool,
    )
