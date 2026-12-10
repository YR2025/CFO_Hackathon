"""Deterministic evidence-backed findings, recommendations, waterfall, and summary synthesizer."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from app.services.cfo_agent.contracts import (
    DecisionSpec,
    Finding,
    PeriodWindow,
    Recommendation,
    ToolCallRecord,
    WaterfallItem,
)
from app.services.cfo_agent.language import LanguageCode


def _to_dec(val: Any) -> Decimal | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        return Decimal(str(val).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        return None


def _fmt(val: Decimal) -> str:
    return f"{val:,.2f}"


def extract_waterfall_items(tool_calls: list[ToolCallRecord]) -> tuple[list[WaterfallItem], str | None]:
    """Extract WaterfallItem bars from the `get_waterfall` tool result."""
    for tc in reversed(tool_calls):
        if tc.tool_name == "get_waterfall" and tc.ok:
            raw_items = tc.output_payload.get("items") or []
            items: list[WaterfallItem] = []
            for raw in raw_items:
                if not isinstance(raw, dict):
                    continue
                item_type = str(raw.get("type", "delta"))
                if item_type not in ("start", "delta", "end"):
                    item_type = "delta"
                items.append(
                    WaterfallItem(
                        label=str(raw.get("label", "")),
                        type=item_type,  # type: ignore[arg-type]
                        value=str(raw.get("value", "0.00")),
                        evidence_id=tc.evidence_id,
                    )
                )
            return items, tc.evidence_id
    return [], None


def _find_tool(tool_calls: list[ToolCallRecord], name: str) -> ToolCallRecord | None:
    for tc in reversed(tool_calls):
        if tc.tool_name == name and tc.ok:
            return tc
    return None


def _find_all_tools(tool_calls: list[ToolCallRecord], name: str) -> list[ToolCallRecord]:
    return [tc for tc in tool_calls if tc.tool_name == name and tc.ok]


def _collect_incompleteness_notes(tool_calls: list[ToolCallRecord]) -> list[str]:
    notes: list[str] = []
    for tc in tool_calls:
        if not tc.ok:
            continue
        payload = tc.output_payload or {}
        if payload.get("truncated") is True:
            trunc_details = payload.get("truncation_details") or {}
            omitted_fields = trunc_details.get("omitted_fields") or {}
            if omitted_fields:
                detail_str = ", ".join(
                    f"{k} ({v.get('omitted')}/{v.get('total')} omitted)"
                    for k, v in omitted_fields.items()
                    if isinstance(v, dict)
                )
                notes.append(f"[{tc.evidence_id}] {tc.tool_name}: {detail_str}")
            else:
                notes.append(f"[{tc.evidence_id}] {tc.tool_name}: compacted to output limit")
        elif payload.get("is_partial") is True:
            returned = payload.get("returned_count", len(payload.get("items") or []))
            total = payload.get("total", returned)
            notes.append(f"[{tc.evidence_id}] {tc.tool_name}: showing {returned} of {total} rows (partial page)")
        elif any("incomplete" in w.lower() or "compacted" in w.lower() for w in tc.warnings):
            notes.append(f"[{tc.evidence_id}] {tc.tool_name}: partial/compacted output")
    return notes


def synthesize_findings_and_recommendations(
    *,
    currency: str,
    period: PeriodWindow,
    previous_period: PeriodWindow | None,
    tool_calls: list[ToolCallRecord],
    waterfall: list[WaterfallItem],
    decision: DecisionSpec | None = None,
    scenario_clarification_needed: bool = False,
    language: LanguageCode = "en",
) -> tuple[list[Finding], list[Recommendation], str]:
    """
    Generate strictly evidence-backed Findings, actionable Recommendations (with
    requires_approval=True), and a deterministic executive summary grounded across
    all executed financial tools. Supports consistent English ('en') and Arabic ('ar') output.
    """
    is_ar = language == "ar"
    findings: list[Finding] = []
    recommendations: list[Recommendation] = []

    overview_tc = _find_tool(tool_calls, "get_executive_overview")
    pnl_tc = _find_tool(tool_calls, "get_pnl_summary")
    cash_tc = _find_tool(tool_calls, "get_cash_flow_analysis")
    waterfall_tc = _find_tool(tool_calls, "get_waterfall")
    variance_tc = _find_tool(tool_calls, "get_budget_variance")
    sim_tc = _find_tool(tool_calls, "simulate_change")
    what_if_tc = _find_tool(tool_calls, "what_if")
    sens_tc = _find_tool(tool_calls, "sensitivity")
    forecast_tc = _find_tool(tool_calls, "forecast")
    mc_tc = _find_tool(tool_calls, "monte_carlo")
    spc_tc = _find_tool(tool_calls, "spc_check")
    tx_tc = _find_tool(tool_calls, "search_transactions")
    quality_tc = _find_tool(tool_calls, "inspect_data_quality")
    cmp_tcs = _find_all_tools(tool_calls, "compare_periods")
    failed_tcs = [tc for tc in tool_calls if not tc.ok]
    incomplete_notes = _collect_incompleteness_notes(tool_calls)

    # 1. Cash Flow vs Accrual Profit analysis (strictly separated)
    if cash_tc is not None:
        net_cf = _to_dec(cash_tc.output_payload.get("net_cash_flow"))
        opening_cb = _to_dec(cash_tc.output_payload.get("opening_balance"))
        closing_cb = _to_dec(cash_tc.output_payload.get("closing_balance"))
        inflows = _to_dec(cash_tc.output_payload.get("cash_inflows"))
        outflows = _to_dec(cash_tc.output_payload.get("cash_outflows"))
        rec_rev = _to_dec(cash_tc.output_payload.get("recognized_revenue_in_period"))
        net_prof = _to_dec(
            (pnl_tc.output_payload.get("net_profit") if pnl_tc else None)
            or (overview_tc.output_payload.get("net_profit") if overview_tc else None)
        )
        ar_val = _to_dec(overview_tc.output_payload.get("accounts_receivable")) if overview_tc else None

        cf_ev_ids = [cash_tc.evidence_id]
        if pnl_tc is not None:
            cf_ev_ids.append(pnl_tc.evidence_id)
        elif overview_tc is not None:
            cf_ev_ids.append(overview_tc.evidence_id)

        if net_cf is not None and inflows is not None and outflows is not None and closing_cb is not None:
            is_divergence = net_prof is not None and net_prof > Decimal("0") and net_cf < Decimal("0")
            if is_ar:
                ar_clause = (
                    f" بينما تبلغ الذمم المدينة غير المحصّلة {_fmt(ar_val)} {currency}."
                    if ar_val is not None and ar_val > Decimal("0")
                    else ""
                )
                prof_clause = (
                    f" مقابل صافي ربح استحقاقي {_fmt(net_prof)} {currency}"
                    if net_prof is not None
                    else ""
                )
                rec_rev_clause = (
                    f" (الإيرادات المعترف بها {_fmt(rec_rev)} {currency} مقابل تحصيل نقدي {_fmt(inflows)} {currency})"
                    if rec_rev is not None
                    else ""
                )
                title = (
                    f"فجوة بين الربح الاستحقاقي والتدفق النقدي ({currency})"
                    if is_divergence
                    else f"تحليل التدفق النقدي والسيولة ({currency})"
                )
                detail = (
                    f"خلال الفترة {period.start_date} إلى {period.end_date} ({currency})، "
                    f"بلغ صافي التدفق النقدي {_fmt(net_cf)} {currency}{prof_clause}؛ "
                    f"التدفقات الداخلة {_fmt(inflows)} والخارجة {_fmt(outflows)} {currency} "
                    f"والرصيد النقدي الختامي {_fmt(closing_cb)} {currency}"
                    f"{' (الرصيد الافتتاحي ' + _fmt(opening_cb) + ' ' + currency + ')' if opening_cb is not None else ''}"
                    f"{rec_rev_clause}.{ar_clause}"
                )
            else:
                ar_clause = (
                    f" Uncollected accounts receivable stand at {_fmt(ar_val)} {currency}."
                    if ar_val is not None and ar_val > Decimal("0")
                    else ""
                )
                prof_clause = (
                    f" vs accrual net profit of {_fmt(net_prof)} {currency}"
                    if net_prof is not None
                    else ""
                )
                rec_rev_clause = (
                    f" (recognized revenue {_fmt(rec_rev)} {currency} vs cash collections {_fmt(inflows)} {currency})"
                    if rec_rev is not None
                    else ""
                )
                title = (
                    f"Accrual Profit vs Cash Flow Divergence ({currency})"
                    if is_divergence
                    else f"Cash Flow & Liquidity Analysis ({currency})"
                )
                detail = (
                    f"During {period.start_date} to {period.end_date} ({currency}), "
                    f"net cash flow was {_fmt(net_cf)} {currency}{prof_clause}; "
                    f"cash inflows were {_fmt(inflows)} and outflows were {_fmt(outflows)} {currency}, "
                    f"ending with a closing cash balance of {_fmt(closing_cb)} {currency}"
                    f"{' (opening balance ' + _fmt(opening_cb) + ' ' + currency + ')' if opening_cb is not None else ''}"
                    f"{rec_rev_clause}.{ar_clause}"
                )
            findings.append(
                Finding(
                    severity="high" if is_divergence or closing_cb < Decimal("0") else "info",
                    category="cash_flow",
                    title=title,
                    detail=detail,
                    currency=currency,
                    period_start=period.start_date,
                    period_end=period.end_date,
                    evidence_ids=cf_ev_ids,
                )
            )
            if is_divergence:
                recommendations.append(
                    Recommendation(
                        priority="high",
                        action_type="flag_transactions_for_review",
                        title=(
                            f"مراجعة تحصيل الذمم المدينة وفجوة السيولة ({currency})"
                            if is_ar
                            else f"Review Receivables Collection & Liquidity Gap ({currency})"
                        ),
                        rationale=(
                            (
                                f"صافي التدفق النقدي سلبي ({_fmt(net_cf)} {currency}) رغم تحقق ربح استحقاقي "
                                f"({_fmt(net_prof or Decimal('0'))} {currency})، ما يستدعي متابعة الفواتير غير المحصّلة."
                            )
                            if is_ar
                            else (
                                f"Net cash flow is negative ({_fmt(net_cf)} {currency}) despite positive accrual profit "
                                f"({_fmt(net_prof or Decimal('0'))} {currency}), warranting review of uncollected receivables."
                            )
                        ),
                        requires_approval=True,
                        proposed_payload={
                            "net_cash_flow": str(net_cf),
                            "closing_balance": str(closing_cb),
                            "accounts_receivable": str(ar_val) if ar_val is not None else None,
                            "currency": currency,
                        },
                        finding_index=len(findings) - 1,
                    )
                )

    # 2. Top 3 negative profit contributors from Waterfall (strictly grounded in tool data)
    negative_deltas: list[tuple[WaterfallItem, Decimal]] = []
    for item in waterfall:
        if item.type == "delta" and item.label.lower() != "revenue":
            d_val = _to_dec(item.value)
            if d_val is not None and d_val < Decimal("0"):
                negative_deltas.append((item, d_val))
    negative_deltas.sort(key=lambda pair: pair[1])

    budget_lines_by_cat: dict[str, dict[str, Any]] = {}
    if variance_tc is not None:
        for line in variance_tc.output_payload.get("lines") or []:
            if isinstance(line, dict) and line.get("category"):
                budget_lines_by_cat[str(line["category"]).lower()] = line

    covered_categories: set[str] = set()
    for rank, (wf_item, delta_val) in enumerate(negative_deltas[:3]):
        covered_categories.add(wf_item.label.lower())
        ev_ids: list[str] = []
        if waterfall_tc:
            ev_ids.append(waterfall_tc.evidence_id)
        b_line = budget_lines_by_cat.get(wf_item.label.lower())
        extra_budget_note = ""
        if b_line and variance_tc:
            ev_ids.append(variance_tc.evidence_id)
            b_var = _to_dec(b_line.get("variance"))
            b_act = _to_dec(b_line.get("actual"))
            b_bud = _to_dec(b_line.get("budget"))
            if b_var is not None and b_act is not None and b_bud is not None and b_var > 0:
                if is_ar:
                    extra_budget_note = (
                        f" كما تجاوز المصروف الفعلي ({_fmt(b_act)} {currency}) الموازنة ({_fmt(b_bud)} {currency}) "
                        f"بانحراف +{_fmt(b_var)} {currency}."
                    )
                else:
                    extra_budget_note = (
                        f" Actual spend ({_fmt(b_act)} {currency}) also exceeded budget ({_fmt(b_bud)} {currency}) "
                        f"by +{_fmt(b_var)} {currency}."
                    )

        severity = "high" if rank == 0 else "medium"
        findings.append(
            Finding(
                severity=severity,  # type: ignore[arg-type]
                category=wf_item.label,
                title=(
                    f"مساهم سلبي رئيسي في تراجع الربح: {wf_item.label} ({currency})"
                    if is_ar
                    else f"Key Negative Profit Driver: {wf_item.label} ({currency})"
                ),
                detail=(
                    (
                        f"خلال الفترة {period.start_date} إلى {period.end_date} ({currency})، "
                        f"أثّرت فئة {wf_item.label} سلبيًا على صافي الربح بمقدار {_fmt(delta_val)} {currency}."
                        f"{extra_budget_note}"
                    )
                    if is_ar
                    else (
                        f"During {period.start_date} to {period.end_date} ({currency}), "
                        f"{wf_item.label} negatively impacted net profit by {_fmt(delta_val)} {currency}."
                        f"{extra_budget_note}"
                    )
                ),
                currency=currency,
                period_start=period.start_date,
                period_end=period.end_date,
                evidence_ids=ev_ids,
            )
        )
        finding_idx = len(findings) - 1

        if b_line and (_to_dec(b_line.get("variance")) or Decimal("0")) > 0:
            action_type = "create_budget_alert" if rank == 0 else "review_vendor_contract"
            if is_ar:
                rec_title = (
                    f"وضع تنبيه سقف موازنة ومراجعة مصروفات {wf_item.label} ({currency})"
                    if action_type == "create_budget_alert"
                    else f"مراجعة عقود وفواتير مورّدي فئة {wf_item.label} ({currency})"
                )
                rec_rationale = (
                    f"فئة {wf_item.label} تجاوزت الموازنة المعتمدة للفترة {period.start_date}..{period.end_date} "
                    f"مع أثر سلبي {_fmt(delta_val)} {currency} على الربح."
                )
            else:
                rec_title = (
                    f"Set Budget Cap Alert & Review {wf_item.label} Spend ({currency})"
                    if action_type == "create_budget_alert"
                    else f"Review Vendor Contracts & Invoices for {wf_item.label} ({currency})"
                )
                rec_rationale = (
                    f"{wf_item.label} exceeded approved budget during {period.start_date}..{period.end_date} "
                    f"with a {_fmt(delta_val)} {currency} impact on profit."
                )
            recommendations.append(
                Recommendation(
                    priority="high" if rank == 0 else "medium",
                    action_type=action_type,
                    title=rec_title,
                    rationale=rec_rationale,
                    requires_approval=True,
                    proposed_payload={
                        "category": wf_item.label,
                        "currency": currency,
                        "period_start": str(period.start_date),
                        "period_end": str(period.end_date),
                        "budget_cap": b_line.get("budget"),
                        "observed_actual": b_line.get("actual"),
                    },
                    finding_index=finding_idx,
                )
            )

    # 3. Direct Budget Variance findings (when waterfall wasn't run or missed an over-budget category)
    if variance_tc is not None and variance_tc.output_payload.get("has_budget"):
        over_budget_lines: list[tuple[str, Decimal, Decimal, Decimal]] = []
        for line in variance_tc.output_payload.get("lines") or []:
            if not isinstance(line, dict) or not line.get("category"):
                continue
            cat_name = str(line["category"])
            b_var = _to_dec(line.get("variance"))
            b_act = _to_dec(line.get("actual"))
            b_bud = _to_dec(line.get("budget"))
            if b_var is not None and b_act is not None and b_bud is not None and b_var > 0:
                over_budget_lines.append((cat_name, b_var, b_act, b_bud))
        over_budget_lines.sort(key=lambda item: item[1], reverse=True)

        for rank, (cat_name, b_var, b_act, b_bud) in enumerate(over_budget_lines[:3]):
            if cat_name.lower() in covered_categories:
                continue
            covered_categories.add(cat_name.lower())
            findings.append(
                Finding(
                    severity="high" if rank == 0 else "medium",
                    category=cat_name,
                    title=(
                        f"تجاوز الموازنة في فئة {cat_name} ({currency})"
                        if is_ar
                        else f"Budget Overrun in {cat_name} ({currency})"
                    ),
                    detail=(
                        (
                            f"خلال الفترة {period.start_date} إلى {period.end_date} ({currency})، "
                            f"تجاوز المصروف الفعلي لفئة {cat_name} ({_fmt(b_act)} {currency}) الموازنة "
                            f"({_fmt(b_bud)} {currency}) بانحراف +{_fmt(b_var)} {currency}."
                        )
                        if is_ar
                        else (
                            f"During {period.start_date} to {period.end_date} ({currency}), "
                            f"actual {cat_name} spend ({_fmt(b_act)} {currency}) exceeded budget "
                            f"({_fmt(b_bud)} {currency}) by +{_fmt(b_var)} {currency}."
                        )
                    ),
                    currency=currency,
                    period_start=period.start_date,
                    period_end=period.end_date,
                    evidence_ids=[variance_tc.evidence_id],
                )
            )
            action_type = "create_budget_alert" if rank == 0 else "review_vendor_contract"
            if is_ar:
                rec_title = (
                    f"وضع تنبيه سقف موازنة ومراجعة مصروفات {cat_name} ({currency})"
                    if action_type == "create_budget_alert"
                    else f"مراجعة عقود وفواتير مورّدي فئة {cat_name} ({currency})"
                )
                rec_rationale = (
                    f"فئة {cat_name} تجاوزت الموازنة بمقدار +{_fmt(b_var)} {currency} "
                    f"خلال الفترة {period.start_date}..{period.end_date}."
                )
            else:
                rec_title = (
                    f"Set Budget Cap Alert & Review {cat_name} Spend ({currency})"
                    if action_type == "create_budget_alert"
                    else f"Review Vendor Contracts for {cat_name} ({currency})"
                )
                rec_rationale = (
                    f"{cat_name} exceeded budget by +{_fmt(b_var)} {currency} "
                    f"during {period.start_date}..{period.end_date}."
                )
            recommendations.append(
                Recommendation(
                    priority="high" if rank == 0 else "medium",
                    action_type=action_type,
                    title=rec_title,
                    rationale=rec_rationale,
                    requires_approval=True,
                    proposed_payload={
                        "category": cat_name,
                        "currency": currency,
                        "period_start": str(period.start_date),
                        "period_end": str(period.end_date),
                        "budget_cap": f"{b_bud:.2f}",
                        "observed_actual": f"{b_act:.2f}",
                    },
                    finding_index=len(findings) - 1,
                )
            )

        if not over_budget_lines:
            tot_var = _to_dec(variance_tc.output_payload.get("expense_variance"))
            tot_act = _to_dec(variance_tc.output_payload.get("actual_expenses"))
            tot_bud = _to_dec(variance_tc.output_payload.get("budgeted_expenses"))
            if tot_var is not None and tot_act is not None and tot_bud is not None:
                findings.append(
                    Finding(
                        severity="info",
                        category="budget_variance",
                        title=(
                            f"المصروفات ضمن حدود الموازنة ({currency})"
                            if is_ar
                            else f"Expenses Within Budget ({currency})"
                        ),
                        detail=(
                            (
                                f"بلغت المصروفات الفعلية {_fmt(tot_act)} {currency} مقابل موازنة {_fmt(tot_bud)} {currency} "
                                f"بانحراف {_fmt(tot_var)} {currency} خلال {period.start_date}..{period.end_date}."
                            )
                            if is_ar
                            else (
                                f"Actual expenses were {_fmt(tot_act)} {currency} against budget {_fmt(tot_bud)} {currency} "
                                f"(variance {_fmt(tot_var)} {currency}) during {period.start_date}..{period.end_date}."
                            )
                        ),
                        currency=currency,
                        period_start=period.start_date,
                        period_end=period.end_date,
                        evidence_ids=[variance_tc.evidence_id],
                    )
                )

    # 4. Category-level Period Comparison findings
    category_cmp_tc: ToolCallRecord | None = None
    for cmp_tc in cmp_tcs:
        scope = str(cmp_tc.output_payload.get("metric_scope", ""))
        if scope.lower() in ("revenue", "expenses", "profit", "operating_profit", ""):
            continue
        category_cmp_tc = cmp_tc
        val_a = _to_dec(cmp_tc.output_payload.get("period_a_value"))
        val_b = _to_dec(cmp_tc.output_payload.get("period_b_value"))
        delta = _to_dec(cmp_tc.output_payload.get("delta"))
        delta_pct = cmp_tc.output_payload.get("delta_pct")
        if scope.lower() not in covered_categories and val_a is not None and val_b is not None and delta is not None:
            pct_note = f" ({delta_pct}%)" if delta_pct is not None else ""
            findings.append(
                Finding(
                    severity="high" if delta > Decimal("0") else "info",
                    category=scope,
                    title=(
                        f"أكبر تغير في فئة المصروفات: {scope} ({currency})"
                        if is_ar
                        else f"Largest Category Expense Change: {scope} ({currency})"
                    ),
                    detail=(
                        (
                            f"ارتفع إنفاق فئة {scope} من {_fmt(val_a)} إلى {_fmt(val_b)} {currency} "
                            f"بزيادة {_fmt(delta)} {currency}{pct_note} مقارنة بالفترة السابقة."
                        )
                        if is_ar
                        else (
                            f"{scope} spend changed from {_fmt(val_a)} to {_fmt(val_b)} {currency} "
                            f"(delta {_fmt(delta)} {currency}{pct_note}) compared to the prior period."
                        )
                    ),
                    currency=currency,
                    period_start=period.start_date,
                    period_end=period.end_date,
                    evidence_ids=[cmp_tc.evidence_id],
                )
            )
            covered_categories.add(scope.lower())

    # 5. Forecast (Holt Linear Trend — explicitly marked ESTIMATED)
    if forecast_tc is not None:
        fc_rows = forecast_tc.output_payload.get("forecasts") or []
        fc_metric = str(forecast_tc.output_payload.get("metric", "revenue"))
        if isinstance(fc_rows, list) and fc_rows:
            fc_parts: list[str] = []
            for row in fc_rows[:6]:
                if isinstance(row, dict) and row.get("period") and row.get("forecast"):
                    f_val = _to_dec(row.get("forecast"))
                    lo_val = _to_dec(row.get("ci80_low"))
                    hi_val = _to_dec(row.get("ci80_high"))
                    if f_val is not None and lo_val is not None and hi_val is not None:
                        fc_parts.append(
                            f"{row['period']}: {_fmt(f_val)} (CI80: {_fmt(lo_val)}..{_fmt(hi_val)})"
                        )
            if fc_parts:
                findings.append(
                    Finding(
                        severity="info",
                        category=f"forecast_{fc_metric}",
                        title=(
                            f"توقع تقديري (ESTIMATED) لـ {fc_metric} للفترات القادمة ({currency})"
                            if is_ar
                            else f"Holt Trend Forecast (ESTIMATED) for {fc_metric} ({currency})"
                        ),
                        detail=(
                            (
                                f"تقدير نموذج Holt للاتجاه الخطي (alpha={forecast_tc.output_payload.get('alpha', '0.5')}, "
                                f"beta={forecast_tc.output_payload.get('beta', '0.3')}) لـ {fc_metric} ({currency}): "
                                + "؛ ".join(fc_parts)
                                + ". مخرجات تقديرية وليست أرقامًا فعلية."
                            )
                            if is_ar
                            else (
                                f"Holt linear trend estimate (alpha={forecast_tc.output_payload.get('alpha', '0.5')}, "
                                f"beta={forecast_tc.output_payload.get('beta', '0.3')}) for {fc_metric} ({currency}): "
                                + "; ".join(fc_parts)
                                + ". Modeled estimates, not actual historical figures."
                            )
                        ),
                        currency=currency,
                        period_start=period.start_date,
                        period_end=period.end_date,
                        evidence_ids=[forecast_tc.evidence_id],
                    )
                )

    # 6. Monte Carlo Risk Simulation (explicitly marked SIMULATED)
    if mc_tc is not None:
        mc_med = _to_dec(mc_tc.output_payload.get("median"))
        mc_p5 = _to_dec(mc_tc.output_payload.get("p5"))
        mc_p95 = _to_dec(mc_tc.output_payload.get("p95"))
        mc_target = _to_dec(mc_tc.output_payload.get("target"))
        mc_prob_pct = _to_dec(mc_tc.output_payload.get("prob_below_target_pct"))
        if mc_med is not None and mc_p5 is not None and mc_p95 is not None and mc_prob_pct is not None:
            findings.append(
                Finding(
                    severity="medium" if mc_prob_pct >= Decimal("40") else "info",
                    category="risk_monte_carlo",
                    title=(
                        f"محاكاة مخاطر الربح Monte Carlo (SIMULATED) ({currency})"
                        if is_ar
                        else f"Monte Carlo Profit Risk Simulation (SIMULATED) ({currency})"
                    ),
                    detail=(
                        (
                            f"محاكاة Monte Carlo (n={mc_tc.output_payload.get('n', 5000)}, seed={mc_tc.output_payload.get('seed', 42)}): "
                            f"الوسيط {_fmt(mc_med)} {currency}، النطاق P5..P95 بين {_fmt(mc_p5)} و {_fmt(mc_p95)} {currency}، "
                            f"واحتمال الهبوط دون الهدف ({_fmt(mc_target or mc_med)} {currency}) هو {mc_prob_pct:.2f}%."
                        )
                        if is_ar
                        else (
                            f"Monte Carlo simulation (n={mc_tc.output_payload.get('n', 5000)}, seed={mc_tc.output_payload.get('seed', 42)}): "
                            f"median {_fmt(mc_med)} {currency}, P5..P95 range {_fmt(mc_p5)} to {_fmt(mc_p95)} {currency}, "
                            f"and probability below target ({_fmt(mc_target or mc_med)} {currency}) is {mc_prob_pct:.2f}%."
                        )
                    ),
                    currency=currency,
                    period_start=period.start_date,
                    period_end=period.end_date,
                    evidence_ids=[mc_tc.evidence_id],
                )
            )

    # 7. Decision Simulation (`simulate_change`, from structured decision OR natural language)
    if sim_tc is not None:
        sim_cat = str(sim_tc.output_payload.get("category") or (decision.category if decision else ""))
        sim_pct = str(sim_tc.output_payload.get("change_pct") or (decision.change_pct if decision else ""))
        sav = _to_dec(sim_tc.output_payload.get("direct_savings"))
        proj = _to_dec(sim_tc.output_payload.get("projected_profit"))
        base_spend = _to_dec(sim_tc.output_payload.get("baseline_category_spend"))
        rev_coeff = sim_tc.output_payload.get("revenue_coefficient", "0.00")
        if sim_cat and sav is not None and proj is not None and base_spend is not None:
            findings.append(
                Finding(
                    severity="info",
                    category=sim_cat,
                    title=(
                        f"محاكاة تعديل {sim_cat} بنسبة {sim_pct}% ({currency})"
                        if is_ar
                        else f"Simulated {sim_cat} Adjustment ({sim_pct}%) ({currency})"
                    ),
                    detail=(
                        (
                            f"عند تعديل إنفاق {sim_cat} ({_fmt(base_spend)} {currency}) بنسبة {sim_pct}% "
                            f"يكون الأثر المباشر {_fmt(sav)} {currency} ويصل الربح المتوقع إلى {_fmt(proj)} {currency} "
                            f"(افتراض revenue_coefficient = {rev_coeff})."
                        )
                        if is_ar
                        else (
                            f"Adjusting {sim_cat} spend ({_fmt(base_spend)} {currency}) by {sim_pct}% "
                            f"yields a direct impact of {_fmt(sav)} {currency} and projected profit of {_fmt(proj)} {currency} "
                            f"(assuming revenue_coefficient = {rev_coeff})."
                        )
                    ),
                    currency=currency,
                    period_start=period.start_date,
                    period_end=period.end_date,
                    evidence_ids=[sim_tc.evidence_id],
                )
            )
            recommendations.append(
                Recommendation(
                    priority="medium",
                    action_type="export_audit_pack",
                    title=(
                        f"تجهيز حزمة تدقيق قبل اعتماد قرار {sim_cat} ({currency})"
                        if is_ar
                        else f"Prepare Audit Pack Before Approving {sim_cat} Change ({currency})"
                    ),
                    rationale=(
                        (
                            f"توثيق أثر القرار المباشر ({_fmt(sav)} {currency}) والافتراضات (revenue_coefficient={rev_coeff}) "
                            "للمراجعة الإدارية قبل التنفيذ."
                        )
                        if is_ar
                        else (
                            f"Document the direct decision impact ({_fmt(sav)} {currency}) and assumptions (revenue_coefficient={rev_coeff}) "
                            "for management review prior to execution."
                        )
                    ),
                    requires_approval=True,
                    proposed_payload={
                        "category": sim_cat,
                        "change_pct": sim_pct,
                        "currency": currency,
                    },
                    finding_index=len(findings) - 1,
                )
            )

    # 8. What-If Multi-Lever Scenario (`what_if`)
    if what_if_tc is not None:
        wi_base = _to_dec(what_if_tc.output_payload.get("baseline_profit"))
        wi_proj = _to_dec(what_if_tc.output_payload.get("projected_profit"))
        wi_delta = _to_dec(what_if_tc.output_payload.get("profit_delta"))
        rho_val = (what_if_tc.output_payload.get("assumptions") or {}).get("revenue_coefficient_rho", "1.60")
        if wi_base is not None and wi_proj is not None and wi_delta is not None:
            findings.append(
                Finding(
                    severity="info",
                    category="what_if_scenario",
                    title=(
                        f"سيناريو ماذا لو (What-If, rho={rho_val}) ({currency})"
                        if is_ar
                        else f"What-If Scenario (SIMULATED, rho={rho_val}) ({currency})"
                    ),
                    detail=(
                        (
                            f"بافتراض معامل مرونة إيرادات rho = {rho_val} (افتراض نمذجة غير مقاس تجريبيًا)، "
                            f"يتغير صافي الربح المتوقع من {_fmt(wi_base)} إلى {_fmt(wi_proj)} {currency} "
                            f"(أثر صافي {_fmt(wi_delta)} {currency})."
                        )
                        if is_ar
                        else (
                            f"Assuming modeled revenue elasticity rho = {rho_val} (not empirically measured), "
                            f"projected profit moves from {_fmt(wi_base)} to {_fmt(wi_proj)} {currency} "
                            f"(net delta {_fmt(wi_delta)} {currency})."
                        )
                    ),
                    currency=currency,
                    period_start=period.start_date,
                    period_end=period.end_date,
                    evidence_ids=[what_if_tc.evidence_id],
                )
            )

    # 9. General Sensitivity Analysis
    if sens_tc is not None:
        factors = sens_tc.output_payload.get("factors") or []
        top_factor = factors[0] if isinstance(factors, list) and factors and isinstance(factors[0], dict) else None
        if is_ar:
            clar_note = (
                " لم يتم تحديد فئة مصروفات محددة في السؤال؛ يرجى تحديد الفئة المطلوبة لمحاكاة دقيقة."
                if scenario_clarification_needed
                else ""
            )
        else:
            clar_note = (
                " No specific expense category was provided in the prompt; please specify a category for a targeted simulation."
                if scenario_clarification_needed
                else ""
            )
        if top_factor:
            findings.append(
                Finding(
                    severity="info",
                    category="sensitivity_analysis",
                    title=(
                        f"تحليل الحساسية العام للمتغيرات المالية ({currency})"
                        if is_ar
                        else f"Financial Sensitivity Analysis (SIMULATED) ({currency})"
                    ),
                    detail=(
                        (
                            f"أكثر عامل مؤثر في حساسية صافي الربح هو {top_factor.get('factor')} "
                            f"(مدى التأثير {top_factor.get('impact_range')} {currency}).{clar_note}"
                        )
                        if is_ar
                        else (
                            f"The highest-impact profit sensitivity driver is {top_factor.get('factor')} "
                            f"(total swing {top_factor.get('impact_range')} {currency}).{clar_note}"
                        )
                    ),
                    currency=currency,
                    period_start=period.start_date,
                    period_end=period.end_date,
                    evidence_ids=[sens_tc.evidence_id],
                )
            )

    # 10. SPC Anomaly Detection (`spc_check`)
    if spc_tc is not None:
        subj = str(spc_tc.output_payload.get("subject", "expenses"))
        latest_val = _to_dec(spc_tc.output_payload.get("latest_value"))
        ucl_val = _to_dec(spc_tc.output_payload.get("ucl"))
        mean_val = _to_dec(spc_tc.output_payload.get("mean"))
        is_anom = bool(spc_tc.output_payload.get("latest_is_anomaly"))
        if latest_val is not None and ucl_val is not None and mean_val is not None:
            if is_ar:
                spc_title = (
                    f"رصد شذوذ إحصائي (SPC) في فئة {subj} ({currency})"
                    if is_anom
                    else f"فحص الضبط الإحصائي (SPC) لفئة {subj} ({currency})"
                )
                spc_detail = (
                    f"بلغت القيمة الأحدث لفئة {subj} {_fmt(latest_val)} {currency} مقارنة بالمتوسط التاريخي "
                    f"{_fmt(mean_val)} والحد الأعلى للتحكم UCL {_fmt(ucl_val)} {currency} "
                    f"({'خارج حدود التحكم الإحصائي' if is_anom else 'ضمن حدود التحكم'})."
                )
            else:
                spc_title = (
                    f"Statistical Anomaly Detected (SPC) in {subj} ({currency})"
                    if is_anom
                    else f"SPC Control Check for {subj} ({currency})"
                )
                spc_detail = (
                    f"Latest {subj} value is {_fmt(latest_val)} {currency} vs historical mean "
                    f"{_fmt(mean_val)} and upper control limit UCL {_fmt(ucl_val)} {currency} "
                    f"({'outside statistical control bounds' if is_anom else 'within statistical control bounds'})."
                )
            findings.append(
                Finding(
                    severity="high" if is_anom else "info",
                    category=subj,
                    title=spc_title,
                    detail=spc_detail,
                    currency=currency,
                    period_start=period.start_date,
                    period_end=period.end_date,
                    evidence_ids=[spc_tc.evidence_id],
                )
            )

    # 11. Transaction Search Drill-Down (`search_transactions`)
    if tx_tc is not None:
        tx_items = tx_tc.output_payload.get("items") or []
        tx_total = int(tx_tc.output_payload.get("total", len(tx_items)))
        tx_sum = _to_dec(tx_tc.output_payload.get("total_amount_in_filter"))
        tx_is_partial = bool(tx_tc.output_payload.get("is_partial") or tx_tc.output_payload.get("truncated"))
        if tx_total > 0 and tx_sum is not None:
            top_tx_strs: list[str] = []
            tx_ids: list[str] = []
            for row in tx_items[:3]:
                if isinstance(row, dict):
                    amt_d = _to_dec(row.get("amount"))
                    desc = str(row.get("description") or row.get("category_name") or "Transaction")[:80]
                    tdate = str(row.get("transaction_date") or "")
                    if amt_d is not None:
                        top_tx_strs.append(f"{tdate} {desc} ({_fmt(amt_d)} {currency})")
                    if row.get("id"):
                        tx_ids.append(str(row["id"]))
            tx_cat = str(tx_tc.input_payload.get("category") or "transactions")
            if is_ar:
                partial_note = (
                    f" (عرض جزئي: {len(tx_items)} من إجمالي {tx_total} معاملة؛ الإجمالي {_fmt(tx_sum)} يشمل جميع المعاملات المطابقة)."
                    if tx_is_partial
                    else "."
                )
                tx_title = f"المعاملات المفسّرة للمصروف ({tx_cat}, {currency})"
                tx_detail = (
                    f"تم رصد {tx_total} معاملة مطابقة بإجمالي {_fmt(tx_sum)} {currency}"
                    + (f"؛ أبرزها: {'؛ '.join(top_tx_strs)}" if top_tx_strs else "")
                    + partial_note
                )
            else:
                partial_note = (
                    f" (partial sample: {len(tx_items)} of {tx_total} matching transactions; total {_fmt(tx_sum)} reflects all matches)."
                    if tx_is_partial
                    else "."
                )
                tx_title = f"Supporting Expense Transactions ({tx_cat}, {currency})"
                tx_detail = (
                    f"Found {tx_total} matching transactions totaling {_fmt(tx_sum)} {currency}"
                    + (f"; top items: {'; '.join(top_tx_strs)}" if top_tx_strs else "")
                    + partial_note
                )
            findings.append(
                Finding(
                    severity="medium",
                    category=tx_cat,
                    title=tx_title,
                    detail=tx_detail,
                    currency=currency,
                    period_start=period.start_date,
                    period_end=period.end_date,
                    evidence_ids=[tx_tc.evidence_id],
                )
            )
            if tx_ids:
                recommendations.append(
                    Recommendation(
                        priority="medium",
                        action_type="flag_transactions_for_review",
                        title=(
                            f"تمييز أكبر معاملات {tx_cat} للمراجعة ({currency})"
                            if is_ar
                            else f"Flag Top {tx_cat} Transactions for Review ({currency})"
                        ),
                        rationale=(
                            f"مراجعة أبرز {len(tx_ids)} معاملة ذات قيمة مرتفعة ضمن إجمالي {_fmt(tx_sum)} {currency}."
                            if is_ar
                            else f"Review the top {len(tx_ids)} high-value transactions within the {_fmt(tx_sum)} {currency} total."
                        ),
                        requires_approval=True,
                        proposed_payload={
                            "category": tx_cat,
                            "transaction_ids": tx_ids,
                            "currency": currency,
                        },
                        finding_index=len(findings) - 1,
                    )
                )

    # 12. Data quality warning recommendation (if non-posted transactions exist)
    if quality_tc is not None:
        non_posted = int(quality_tc.output_payload.get("draft_count", 0)) + int(
            quality_tc.output_payload.get("pending_count", 0)
        )
        if non_posted > 0:
            recommendations.append(
                Recommendation(
                    priority="low",
                    action_type="flag_transactions_for_review",
                    title=(
                        "تمييز المعاملات غير المرحلة للمراجعة المحاسبية"
                        if is_ar
                        else "Flag Unposted Transactions for Accounting Review"
                    ),
                    rationale=(
                        f"تم رصد {non_posted} معاملة غير مرحلة (draft/pending) قد تؤثر على اكتمال التقرير."
                        if is_ar
                        else f"Detected {non_posted} unposted (draft/pending) transactions that may affect report completeness."
                    ),
                    requires_approval=True,
                    proposed_payload={"non_posted_count": non_posted, "currency": currency},
                    finding_index=None,
                )
            )

    # 13. Deterministic Executive Summary (strictly grounded in ALL executed tool evidence)
    summary_parts: list[str] = []
    if overview_tc is not None:
        rev = _to_dec(overview_tc.output_payload.get("total_revenue"))
        exp = _to_dec(overview_tc.output_payload.get("total_expenses"))
        prof = _to_dec(overview_tc.output_payload.get("net_profit"))
        if rev is not None and exp is not None and prof is not None:
            if is_ar:
                summary_parts.append(
                    f"ملخص الفترة {period.start_date} إلى {period.end_date} ({currency}) [{overview_tc.evidence_id}]: "
                    f"الإيرادات {_fmt(rev)}، المصروفات {_fmt(exp)}، صافي الربح {_fmt(prof)} {currency}."
                )
            else:
                summary_parts.append(
                    f"Period summary for {period.start_date} to {period.end_date} ({currency}) [{overview_tc.evidence_id}]: "
                    f"Revenue {_fmt(rev)}, Expenses {_fmt(exp)}, Net Profit {_fmt(prof)} {currency}."
                )
    if cash_tc is not None:
        net_cf = _to_dec(cash_tc.output_payload.get("net_cash_flow"))
        closing_cb = _to_dec(cash_tc.output_payload.get("closing_balance"))
        if net_cf is not None and closing_cb is not None:
            pnl_tag = f" [{pnl_tc.evidence_id}]" if pnl_tc is not None else ""
            if is_ar:
                summary_parts.append(
                    f"التدفق النقدي الصافي {_fmt(net_cf)} {currency} والرصيد الختامي {_fmt(closing_cb)} {currency} "
                    f"[{cash_tc.evidence_id}]{pnl_tag}."
                )
            else:
                summary_parts.append(
                    f"Net cash flow was {_fmt(net_cf)} {currency} with closing cash balance {_fmt(closing_cb)} {currency} "
                    f"[{cash_tc.evidence_id}]{pnl_tag}."
                )
    if negative_deltas and waterfall_tc is not None:
        top_item, top_val = negative_deltas[0]
        if is_ar:
            summary_parts.append(
                f"السبب الجذري الأول لتراجع الربح هو {top_item.label} بأثر {_fmt(top_val)} {currency} [{waterfall_tc.evidence_id}]."
            )
        else:
            summary_parts.append(
                f"Top negative profit driver is {top_item.label} at {_fmt(top_val)} {currency} [{waterfall_tc.evidence_id}]."
            )
    elif category_cmp_tc is not None:
        scope = str(category_cmp_tc.output_payload.get("metric_scope", ""))
        delta = _to_dec(category_cmp_tc.output_payload.get("delta"))
        if scope and delta is not None:
            if is_ar:
                summary_parts.append(
                    f"أكبر زيادة في المصروفات كانت في فئة {scope} بمقدار {_fmt(delta)} {currency} [{category_cmp_tc.evidence_id}]."
                )
            else:
                summary_parts.append(
                    f"Largest expense increase was in {scope} by {_fmt(delta)} {currency} [{category_cmp_tc.evidence_id}]."
                )
    if variance_tc is not None:
        tot_var = _to_dec(variance_tc.output_payload.get("expense_variance"))
        if tot_var is not None and tot_var > 0:
            if is_ar:
                summary_parts.append(
                    f"إجمالي انحراف المصروفات عن الموازنة +{_fmt(tot_var)} {currency} [{variance_tc.evidence_id}]."
                )
            else:
                summary_parts.append(
                    f"Total expense variance vs budget is +{_fmt(tot_var)} {currency} [{variance_tc.evidence_id}]."
                )
    if forecast_tc is not None:
        fc_rows = forecast_tc.output_payload.get("forecasts") or []
        if isinstance(fc_rows, list) and fc_rows and isinstance(fc_rows[0], dict):
            f0 = _to_dec(fc_rows[0].get("forecast"))
            f_last = _to_dec(fc_rows[-1].get("forecast")) if isinstance(fc_rows[-1], dict) else None
            if f0 is not None:
                horizon_n = len(fc_rows)
                if is_ar:
                    end_clause = (
                        f" وصولاً إلى {_fmt(f_last)} في {fc_rows[-1].get('period')}"
                        if f_last is not None and horizon_n > 1
                        else ""
                    )
                    summary_parts.append(
                        f"التوقع التقديري (ESTIMATED) لـ {horizon_n} فترات يبدأ بـ {_fmt(f0)} {currency} "
                        f"في {fc_rows[0].get('period')}{end_clause} [{forecast_tc.evidence_id}]."
                    )
                else:
                    end_clause = (
                        f" reaching {_fmt(f_last)} in {fc_rows[-1].get('period')}"
                        if f_last is not None and horizon_n > 1
                        else ""
                    )
                    summary_parts.append(
                        f"ESTIMATED {horizon_n}-period forecast starts at {_fmt(f0)} {currency} "
                        f"in {fc_rows[0].get('period')}{end_clause} [{forecast_tc.evidence_id}]."
                    )
    if mc_tc is not None:
        mc_med = _to_dec(mc_tc.output_payload.get("median"))
        mc_prob = _to_dec(mc_tc.output_payload.get("prob_below_target_pct"))
        if mc_med is not None and mc_prob is not None:
            if is_ar:
                summary_parts.append(
                    f"محاكاة المخاطر Monte Carlo (SIMULATED): الوسيط {_fmt(mc_med)} {currency} "
                    f"واحتمال الهبوط دون الهدف {mc_prob:.2f}% [{mc_tc.evidence_id}]."
                )
            else:
                summary_parts.append(
                    f"Monte Carlo risk simulation (SIMULATED): median {_fmt(mc_med)} {currency} "
                    f"with {mc_prob:.2f}% probability below target [{mc_tc.evidence_id}]."
                )
    if sim_tc is not None:
        sim_cat = str(sim_tc.output_payload.get("category", ""))
        sim_pct = str(sim_tc.output_payload.get("change_pct", ""))
        sav = _to_dec(sim_tc.output_payload.get("direct_savings"))
        proj = _to_dec(sim_tc.output_payload.get("projected_profit"))
        if sim_cat and sav is not None and proj is not None:
            if is_ar:
                summary_parts.append(
                    f"محاكاة تعديل {sim_cat} ({sim_pct}%): الأثر المباشر {_fmt(sav)} {currency} "
                    f"والربح المتوقع {_fmt(proj)} {currency} [{sim_tc.evidence_id}]."
                )
            else:
                summary_parts.append(
                    f"Simulated {sim_cat} adjustment ({sim_pct}%): direct impact {_fmt(sav)} {currency} "
                    f"and projected profit {_fmt(proj)} {currency} [{sim_tc.evidence_id}]."
                )
    if what_if_tc is not None:
        wi_proj = _to_dec(what_if_tc.output_payload.get("projected_profit"))
        if wi_proj is not None:
            if is_ar:
                summary_parts.append(
                    f"سيناريو What-If (مع مرونة الإيراد): الربح المتوقع {_fmt(wi_proj)} {currency} [{what_if_tc.evidence_id}]."
                )
            else:
                summary_parts.append(
                    f"What-If scenario (with revenue elasticity): projected profit {_fmt(wi_proj)} {currency} [{what_if_tc.evidence_id}]."
                )
    if tx_tc is not None:
        tx_total = int(tx_tc.output_payload.get("total", 0))
        tx_sum = _to_dec(tx_tc.output_payload.get("total_amount_in_filter"))
        if tx_total > 0 and tx_sum is not None:
            if is_ar:
                summary_parts.append(
                    f"تم فحص {tx_total} معاملة مطابقة بإجمالي {_fmt(tx_sum)} {currency} [{tx_tc.evidence_id}]."
                )
            else:
                summary_parts.append(
                    f"Reviewed {tx_total} matching transactions totaling {_fmt(tx_sum)} {currency} [{tx_tc.evidence_id}]."
                )
    if scenario_clarification_needed:
        summary_parts.append(
            "ملاحظة: لم تُحدد فئة مصروفات معينة للسيناريو، لذا لم تُفترض فئة عشوائية؛ يرجى تحديد الفئة المطلوبة."
            if is_ar
            else "Note: No specific expense category was specified for the scenario, so no default was assumed; please specify a target category."
        )
    if incomplete_notes:
        if is_ar:
            summary_parts.append(
                "تنبيه اكتمال البيانات (INCOMPLETE EVIDENCE): بعض مخرجات الأدوات جزئية أو مختصرة ("
                + "؛ ".join(incomplete_notes[:3])
                + ")؛ تم الحفاظ على الإجماليات لكن يجب عدم اعتبار القوائم الجزئية شاملة لكل السجلات."
            )
        else:
            summary_parts.append(
                "INCOMPLETE EVIDENCE notice: some tool outputs are partial or compacted ("
                + "; ".join(incomplete_notes[:3])
                + "); totals are preserved, but partial lists do not contain every record."
            )
    if failed_tcs:
        failed_desc = ", ".join(f"{tc.tool_name} ({tc.error_code or 'error'})" for tc in failed_tcs[:3])
        summary_parts.append(
            f"تنبيه: تعذّر تنفيذ بعض الأدوات ({failed_desc}) وتم استبعادها من الاستنتاجات."
            if is_ar
            else f"Notice: some tools could not execute ({failed_desc}) and were excluded from conclusions."
        )

    if not summary_parts:
        summary_parts.append(
            f"تم تنفيذ التحقيق المالي الحتمي للفترة {period.start_date} إلى {period.end_date} ({currency})."
            if is_ar
            else f"Deterministic financial investigation completed for {period.start_date} to {period.end_date} ({currency})."
        )

    return findings, recommendations, " ".join(summary_parts)
