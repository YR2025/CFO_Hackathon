"""
Deterministic Change Drivers tool (`get_change_drivers`, v1.2 TOOL-03).

Drills down the period-over-period change in expenses or revenue (optionally scoped
to a category) by vendor, department, or customer, returning exact Decimal deltas,
`share_of_change_pct`, and traceable transaction `record_ids` (up to 20 per driver).
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import TenantContext
from app.models import Transaction
from app.services.analytics import ZERO, d_quant, d_str, pct_str
from app.services.cfo_agent.contracts import PeriodWindow, ToolEvidence, ToolResult
from app.services.cfo_agent.tool_registry import ToolRegistry
from app.services.cfo_agent.tool_schemas import ChangeDriversArgs

UNSPECIFIED_LABEL = "(غير محدد)"


def _resolve_group_label(tx: Transaction, group_by: str) -> str:
    if group_by == "vendor":
        name = tx.vendor.name if tx.vendor is not None else None
    elif group_by == "department":
        name = tx.department.name if tx.department is not None else None
    elif group_by == "customer":
        name = tx.customer.name if tx.customer is not None else None
    else:
        name = None
    cleaned = (name or "").strip()
    return cleaned if cleaned else UNSPECIFIED_LABEL


def get_change_drivers_tool(
    db: Session,
    ctx: TenantContext,
    args: ChangeDriversArgs,
) -> ToolResult:
    """Compute top drivers of period-over-period expense or revenue change."""
    selected_currency = args.currency.upper()
    tx_type = "expense" if args.metric == "expenses" else "revenue"
    cat_filter = (args.category or "").strip().lower() or None

    period_a = PeriodWindow(start_date=args.period_a_start, end_date=args.period_a_end)
    period_b = PeriodWindow(start_date=args.period_b_start, end_date=args.period_b_end)

    def _fetch_period(start_d, end_d) -> list[Transaction]:
        stmt = (
            select(Transaction)
            .options(
                selectinload(Transaction.category),
                selectinload(Transaction.vendor),
                selectinload(Transaction.department),
                selectinload(Transaction.customer),
            )
            .where(
                and_(
                    Transaction.company_id == ctx.company.id,
                    Transaction.currency == selected_currency,
                    Transaction.status == "posted",
                    Transaction.type == tx_type,
                    Transaction.transaction_date >= start_d,
                    Transaction.transaction_date <= end_d,
                )
            )
            .order_by(Transaction.amount.desc(), Transaction.transaction_date.desc())
        )
        rows = list(db.scalars(stmt).all())
        if cat_filter:
            rows = [
                r
                for r in rows
                if r.category is not None and (r.category.name or "").strip().lower() == cat_filter
            ]
        return rows

    rows_a = _fetch_period(args.period_a_start, args.period_a_end)
    rows_b = _fetch_period(args.period_b_start, args.period_b_end)

    prev_totals: dict[str, Decimal] = defaultdict(lambda: ZERO)
    curr_totals: dict[str, Decimal] = defaultdict(lambda: ZERO)
    record_ids_by_label: dict[str, list[str]] = defaultdict(list)

    for tx in rows_a:
        lbl = _resolve_group_label(tx, args.group_by)
        prev_totals[lbl] = d_quant(prev_totals[lbl] + d_quant(tx.amount))

    for tx in rows_b:
        lbl = _resolve_group_label(tx, args.group_by)
        curr_totals[lbl] = d_quant(curr_totals[lbl] + d_quant(tx.amount))
        if len(record_ids_by_label[lbl]) < 20:
            record_ids_by_label[lbl].append(str(tx.id))

    # Also capture Period A record_ids for labels with 0 Period B rows
    for tx in rows_a:
        lbl = _resolve_group_label(tx, args.group_by)
        if len(record_ids_by_label[lbl]) < 20 and str(tx.id) not in record_ids_by_label[lbl]:
            record_ids_by_label[lbl].append(str(tx.id))

    all_labels = sorted(set(prev_totals.keys()) | set(curr_totals.keys()))
    total_prev = d_quant(sum(prev_totals.values(), ZERO))
    total_curr = d_quant(sum(curr_totals.values(), ZERO))
    total_delta = d_quant(total_curr - total_prev)

    warnings: list[str] = []
    if not rows_a and not rows_b:
        warnings.append(
            f"No posted {args.metric} transactions found for {selected_currency}"
            + (f" in category '{args.category}'" if args.category else "")
            + "."
        )
    if total_delta == ZERO:
        warnings.append("Total period-over-period delta is 0.00; share_of_change_pct is null.")

    raw_items: list[tuple[Decimal, dict[str, Any]]] = []
    for lbl in all_labels:
        prev_val = prev_totals.get(lbl, ZERO)
        curr_val = curr_totals.get(lbl, ZERO)
        delta_val = d_quant(curr_val - prev_val)
        share_pct = pct_str(delta_val, total_delta) if total_delta != ZERO else None
        raw_items.append(
            (
                abs(delta_val),
                {
                    "label": lbl,
                    "previous": d_str(prev_val),
                    "current": d_str(curr_val),
                    "delta": d_str(delta_val),
                    "share_of_change_pct": share_pct,
                    "record_ids": record_ids_by_label.get(lbl, [])[:20],
                },
            )
        )

    raw_items.sort(key=lambda pair: (-pair[0], pair[1]["label"]))
    top_items = [item for _, item in raw_items[: args.top_n]]

    all_record_ids: list[str] = []
    for item in top_items:
        for rid in item["record_ids"]:
            if len(all_record_ids) < 20 and rid not in all_record_ids:
                all_record_ids.append(rid)

    top_label = top_items[0]["label"] if top_items else "none"
    top_delta = top_items[0]["delta"] if top_items else "0.00"
    cat_note = f" ({args.category})" if args.category else ""
    summary = (
        f"Change drivers for {args.metric}{cat_note} by {args.group_by} ({selected_currency}, "
        f"{args.period_a_start}..{args.period_a_end} -> {args.period_b_start}..{args.period_b_end}): "
        f"total delta {d_str(total_delta)}, top driver '{top_label}' ({top_delta})."
    )

    return ToolResult(
        tool_name="get_change_drivers",
        ok=True,
        currency=selected_currency,
        period=period_b,
        summary=summary,
        data={
            "metric": args.metric,
            "category": args.category,
            "group_by": args.group_by,
            "period_a": period_a.model_dump(mode="json"),
            "period_b": period_b.model_dump(mode="json"),
            "total_previous": d_str(total_prev),
            "total_current": d_str(total_curr),
            "total_delta": d_str(total_delta),
            "items": top_items,
            "top_driver": top_items[0] if top_items else None,
        },
        evidence=[
            ToolEvidence(
                source_type="analytics_change_drivers",
                label=f"Change Drivers: {args.metric}{cat_note} by {args.group_by} ({selected_currency})",
                record_ids=all_record_ids,
                metrics={
                    "total_previous": d_str(total_prev),
                    "total_current": d_str(total_curr),
                    "total_delta": d_str(total_delta),
                    "top_driver_label": top_label,
                    "top_driver_delta": top_delta,
                },
            )
        ],
        warnings=warnings,
    )


def register_change_drivers_tools(registry: ToolRegistry) -> None:
    registry.register(
        name="get_change_drivers",
        description=(
            "Drill down period-over-period change in expenses or revenue (optionally filtered by category) "
            "by vendor, department, or customer with exact deltas, share_of_change_pct, and record_ids."
        ),
        input_schema=ChangeDriversArgs,
        handler=get_change_drivers_tool,
    )
