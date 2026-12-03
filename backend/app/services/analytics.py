from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.models import (
    Account,
    Budget,
    BudgetLine,
    CashFlowEntry,
    Category,
    Company,
    DataSource,
    Department,
    Transaction,
)
from app.schemas.analytics import (
    BreakdownItem,
    BudgetDimensionVariance,
    BudgetMonthlyComparison,
    BudgetVsActualResponse,
    CashFlowAnalyticsResponse,
    CashFlowEntryItem,
    CashFlowTrendPoint,
    DataSourceFreshnessItem,
    ExpenseAnalyticsResponse,
    KpiDefinition,
    OverviewBudgetSummary,
    OverviewResponse,
    RecentTransactionItem,
    RevenueAnalyticsResponse,
    TimeSeriesPoint,
)

ZERO = Decimal("0.00")
HUNDRED = Decimal("100")
QUANT = Decimal("0.01")


def d_quant(value: Decimal | int | str | None) -> Decimal:
    if value is None:
        return ZERO
    dec = value if isinstance(value, Decimal) else Decimal(str(value))
    return dec.quantize(QUANT, rounding=ROUND_HALF_UP)


def d_str(value: Decimal | None) -> str:
    return f"{d_quant(value):.2f}"


def pct_str(numerator: Decimal, denominator: Decimal) -> str | None:
    if denominator == Decimal("0") or denominator == ZERO:
        return None
    val = ((numerator / denominator) * HUNDRED).quantize(QUANT, rounding=ROUND_HALF_UP)
    return f"{val:.2f}"


def month_key(dt: date) -> str:
    return f"{dt.year:04d}-{dt.month:02d}"


def iter_months(start_date: date, end_date: date) -> list[str]:
    if end_date < start_date:
        return []
    months: list[str] = []
    year, month = start_date.year, start_date.month
    while (year, month) <= (end_date.year, end_date.month):
        months.append(f"{year:04d}-{month:02d}")
        month += 1
        if month > 12:
            month = 1
            year += 1
    return months


KPI_DEFINITIONS: list[KpiDefinition] = [
    KpiDefinition(
        key="total_revenue",
        label="Total Revenue",
        formula="SUM(transactions.amount) WHERE type='revenue' AND status='posted' AND currency=selected",
        notes="Accrual/posted revenue within the selected date range and single currency. Does not imply cash collection.",
    ),
    KpiDefinition(
        key="total_expenses",
        label="Total Expenses",
        formula="SUM(transactions.amount) WHERE type='expense' AND status='posted' AND currency=selected",
        notes="Includes both operating and non-operating posted expenses for the selected currency.",
    ),
    KpiDefinition(
        key="operating_profit",
        label="Operating Profit",
        formula="Operating Revenue - Operating Expenses",
        notes="Excludes transactions/categories explicitly classified as non_operating (e.g., interest, taxes, penalties).",
    ),
    KpiDefinition(
        key="net_profit",
        label="Net Profit",
        formula="Operating Profit + Non-Operating Income - Non-Operating Expenses",
        notes="Equals Total Revenue minus Total Expenses for posted records in the selected period and currency. Posted adjustment transactions are reported separately in the P&L Adjustments reconciliation section.",
    ),
    KpiDefinition(
        key="profit_margin_pct",
        label="Net Profit Margin (%)",
        formula="(Net Profit / Total Revenue) * 100",
        notes="Returns N/A (null) when Total Revenue is 0.00 to avoid division by zero.",
    ),
    KpiDefinition(
        key="cash_balance",
        label="Closing Cash Balance",
        formula="Opening Cash Accounts Balance + SUM(posted inflows <= end_date) - SUM(posted outflows <= end_date)",
        notes="Computed from cash account opening balances and posted cash_flow_entries (including settlements generated for paid/partially paid imported transactions).",
    ),
    KpiDefinition(
        key="accounts_receivable",
        label="Accounts Receivable (AR)",
        formula="SUM(transactions.outstanding_amount) WHERE type='revenue' AND status='posted' AND payment_status IN ('unpaid','partially_paid') AND transaction_date <= end_date",
        notes="Uncollected revenue balance traced directly to unpaid/partially paid revenue transactions.",
    ),
    KpiDefinition(
        key="accounts_payable",
        label="Accounts Payable (AP)",
        formula="SUM(transactions.outstanding_amount) WHERE type='expense' AND status='posted' AND payment_status IN ('unpaid','partially_paid') AND transaction_date <= end_date",
        notes="Unpaid vendor obligation balance traced directly to unpaid/partially paid expense transactions.",
    ),
    KpiDefinition(
        key="budget_variance",
        label="Budget Variance",
        formula="Actual - Budget; Variance % = ((Actual - Budget) / Budget) * 100",
        notes="For revenue, positive variance is favorable. For expenses, negative variance (under budget) is favorable.",
    ),
]


def _effective_classification(tx: Transaction) -> str:
    if tx.category is not None and tx.category.classification in ("operating", "non_operating"):
        return tx.category.classification
    return tx.operating_classification or "operating"


def resolve_transaction_category_name(tx: Transaction) -> str | None:
    """Resolve display category name from relational Category or raw import metadata (notably for adjustments)."""
    if tx.category is not None and tx.category.name:
        return tx.category.name
    if isinstance(tx.raw_metadata, dict):
        if tx.import_job is not None and isinstance(tx.import_job.column_mapping, dict):
            mapped_col = tx.import_job.column_mapping.get("category")
            if mapped_col:
                raw_val = tx.raw_metadata.get(mapped_col)
                if raw_val is not None and str(raw_val).strip():
                    return str(raw_val).strip()
        lowered = {str(k).strip().lower(): v for k, v in tx.raw_metadata.items()}
        for candidate in ("category", "category_name", "account_category"):
            raw_val = lowered.get(candidate)
            if raw_val is not None and str(raw_val).strip():
                return str(raw_val).strip()
    return None


def _discover_available_currencies(db: Session, company: Company) -> list[str]:
    tx_currencies = set(
        db.scalars(select(Transaction.currency).where(Transaction.company_id == company.id).distinct()).all()
    )
    cf_currencies = set(
        db.scalars(select(CashFlowEntry.currency).where(CashFlowEntry.company_id == company.id).distinct()).all()
    )
    acc_currencies = set(
        db.scalars(select(Account.currency).where(Account.company_id == company.id).distinct()).all()
    )
    all_curr = sorted(tx_currencies | cf_currencies | acc_currencies | {company.base_currency})
    return all_curr


def _effective_outstanding(tx: Transaction) -> Decimal:
    if tx.payment_status == "paid":
        return ZERO
    if tx.payment_status == "not_applicable":
        return ZERO
    if tx.outstanding_amount is not None and tx.outstanding_amount > ZERO:
        return d_quant(tx.outstanding_amount)
    if tx.payment_status == "unpaid":
        return d_quant(tx.amount)
    return ZERO


def _compute_cash_balances(
    db: Session,
    company_id: uuid.UUID,
    currency: str,
    start_date: date,
    end_date: date,
) -> tuple[Decimal, Decimal, Decimal, Decimal, Decimal, list[CashFlowEntry]]:
    """Return (opening_balance, inflows, outflows, net_cash_flow, closing_balance, period_entries)."""
    cash_accounts = db.scalars(
        select(Account).where(
            and_(
                Account.company_id == company_id,
                Account.currency == currency,
                Account.is_active.is_(True),
                Account.sub_type == "cash",
            )
        )
    ).all()
    base_opening = sum((d_quant(acc.opening_balance) for acc in cash_accounts), ZERO)

    prior_entries = db.scalars(
        select(CashFlowEntry).where(
            and_(
                CashFlowEntry.company_id == company_id,
                CashFlowEntry.currency == currency,
                CashFlowEntry.status == "posted",
                CashFlowEntry.entry_date < start_date,
            )
        )
    ).all()

    prior_net = ZERO
    for entry in prior_entries:
        amt = d_quant(entry.amount)
        if entry.direction == "inflow":
            prior_net += amt
        else:
            prior_net -= amt

    opening_balance = d_quant(base_opening + prior_net)

    period_entries = list(
        db.scalars(
            select(CashFlowEntry)
            .where(
                and_(
                    CashFlowEntry.company_id == company_id,
                    CashFlowEntry.currency == currency,
                    CashFlowEntry.status == "posted",
                    CashFlowEntry.entry_date >= start_date,
                    CashFlowEntry.entry_date <= end_date,
                )
            )
            .order_by(CashFlowEntry.entry_date.desc(), CashFlowEntry.created_at.desc())
        ).all()
    )

    inflows = ZERO
    outflows = ZERO
    for entry in period_entries:
        amt = d_quant(entry.amount)
        if entry.direction == "inflow":
            inflows += amt
        else:
            outflows += amt

    inflows = d_quant(inflows)
    outflows = d_quant(outflows)
    net_cash_flow = d_quant(inflows - outflows)
    closing_balance = d_quant(opening_balance + net_cash_flow)

    return opening_balance, inflows, outflows, net_cash_flow, closing_balance, period_entries


def _build_breakdown(
    buckets: dict[tuple[str | None, str, str | None], tuple[Decimal, int]],
    total: Decimal,
) -> list[BreakdownItem]:
    sorted_items = sorted(buckets.items(), key=lambda kv: kv[1][0], reverse=True)
    result: list[BreakdownItem] = []
    for (item_id, name, classification), (amt, cnt) in sorted_items:
        result.append(
            BreakdownItem(
                id=item_id,
                name=name,
                amount=d_str(amt),
                share_pct=pct_str(amt, total),
                transaction_count=cnt,
                classification=classification,
            )
        )
    return result


class FinancialAnalyticsService:
    """Strictly deterministic Decimal financial calculation service."""

    @staticmethod
    def get_kpi_definitions() -> list[KpiDefinition]:
        return KPI_DEFINITIONS

    @staticmethod
    def get_overview(
        db: Session,
        company: Company,
        start_date: date,
        end_date: date,
        currency: str | None = None,
    ) -> OverviewResponse:
        selected_currency = (currency or company.base_currency).upper()
        available_currencies = _discover_available_currencies(db, company)

        # Check if transactions exist in other currencies within the range (strict currency isolation warning)
        other_currencies = [
            c
            for c in db.scalars(
                select(Transaction.currency)
                .where(
                    and_(
                        Transaction.company_id == company.id,
                        Transaction.status == "posted",
                        Transaction.transaction_date >= start_date,
                        Transaction.transaction_date <= end_date,
                        Transaction.currency != selected_currency,
                    )
                )
                .distinct()
            ).all()
        ]
        currency_warning = None
        if other_currencies:
            currency_warning = (
                f"Additional posted transactions exist in {', '.join(sorted(other_currencies))}. "
                f"SmartLedger strictly isolates currencies and displays only {selected_currency} figures."
            )

        period_txs = list(
            db.scalars(
                select(Transaction)
                .where(
                    and_(
                        Transaction.company_id == company.id,
                        Transaction.currency == selected_currency,
                        Transaction.status == "posted",
                        Transaction.transaction_date >= start_date,
                        Transaction.transaction_date <= end_date,
                    )
                )
                .order_by(Transaction.transaction_date.desc(), Transaction.created_at.desc())
            ).all()
        )

        total_revenue = ZERO
        operating_revenue = ZERO
        non_operating_revenue = ZERO
        total_expenses = ZERO
        operating_expenses = ZERO
        non_operating_expenses = ZERO
        total_adjustments = ZERO
        adjustments_count = 0

        monthly_rev: dict[str, Decimal] = defaultdict(lambda: ZERO)
        monthly_exp: dict[str, Decimal] = defaultdict(lambda: ZERO)
        exp_by_dept: dict[tuple[str | None, str, str | None], tuple[Decimal, int]] = {}

        for tx in period_txs:
            amt = d_quant(tx.amount)
            mk = month_key(tx.transaction_date)
            classification = _effective_classification(tx)

            if tx.type == "revenue":
                total_revenue += amt
                monthly_rev[mk] += amt
                if classification == "operating":
                    operating_revenue += amt
                else:
                    non_operating_revenue += amt
            elif tx.type == "expense":
                total_expenses += amt
                monthly_exp[mk] += amt
                if classification == "operating":
                    operating_expenses += amt
                else:
                    non_operating_expenses += amt

                dept_id = str(tx.department_id) if tx.department_id else None
                dept_name = tx.department.name if tx.department else "Unassigned"
                key = (dept_id, dept_name, None)
                prev_amt, prev_cnt = exp_by_dept.get(key, (ZERO, 0))
                exp_by_dept[key] = (d_quant(prev_amt + amt), prev_cnt + 1)
            elif tx.type == "adjustment":
                total_adjustments += amt
                adjustments_count += 1

        total_revenue = d_quant(total_revenue)
        operating_revenue = d_quant(operating_revenue)
        non_operating_revenue = d_quant(non_operating_revenue)
        total_expenses = d_quant(total_expenses)
        operating_expenses = d_quant(operating_expenses)
        non_operating_expenses = d_quant(non_operating_expenses)
        total_adjustments = d_quant(total_adjustments)

        operating_profit = d_quant(operating_revenue - operating_expenses)
        net_non_operating = d_quant(non_operating_revenue - non_operating_expenses)
        net_profit = d_quant(operating_profit + net_non_operating)
        profit_margin_pct = pct_str(net_profit, total_revenue)
        operating_margin_pct = pct_str(operating_profit, operating_revenue)

        # Accounts Receivable & Accounts Payable as of end_date for selected currency
        open_txs = db.scalars(
            select(Transaction).where(
                and_(
                    Transaction.company_id == company.id,
                    Transaction.currency == selected_currency,
                    Transaction.status == "posted",
                    Transaction.transaction_date <= end_date,
                    Transaction.payment_status.in_(["unpaid", "partially_paid"]),
                )
            )
        ).all()

        accounts_receivable = ZERO
        accounts_payable = ZERO
        for tx in open_txs:
            outstanding = _effective_outstanding(tx)
            if tx.type == "revenue":
                accounts_receivable += outstanding
            elif tx.type == "expense":
                accounts_payable += outstanding

        accounts_receivable = d_quant(accounts_receivable)
        accounts_payable = d_quant(accounts_payable)

        # Cash balance strictly from cash accounts + cash_flow_entries
        _, _, _, _, closing_cash_balance, cf_entries = _compute_cash_balances(
            db, company.id, selected_currency, start_date, end_date
        )

        # Revenue vs Expenses series
        months = iter_months(start_date, end_date)
        rev_vs_exp: list[TimeSeriesPoint] = []
        for mk in months:
            r = d_quant(monthly_rev[mk])
            e = d_quant(monthly_exp[mk])
            rev_vs_exp.append(
                TimeSeriesPoint(
                    period=mk,
                    revenue=d_str(r),
                    expenses=d_str(e),
                    net_profit=d_str(r - e),
                )
            )

        # Budget summary
        bva = FinancialAnalyticsService.get_budget_vs_actual(
            db, company, start_date, end_date, selected_currency
        )
        budget_summary = OverviewBudgetSummary(
            has_budget=bva.has_budget,
            budget_name=bva.budget_name,
            budgeted_revenue=bva.budgeted_revenue,
            actual_revenue=bva.actual_revenue,
            revenue_variance=bva.revenue_variance,
            revenue_variance_pct=bva.revenue_variance_pct,
            budgeted_expenses=bva.budgeted_expenses,
            actual_expenses=bva.actual_expenses,
            expense_variance=bva.expense_variance,
            expense_variance_pct=bva.expense_variance_pct,
            budgeted_profit=bva.budgeted_profit,
            actual_profit=bva.actual_profit,
            profit_variance=bva.profit_variance,
            profit_variance_pct=bva.profit_variance_pct,
        )

        # Recent transactions (top 10 in selected period & currency)
        recent_transactions = [
            RecentTransactionItem(
                id=tx.id,
                transaction_date=tx.transaction_date,
                type=tx.type,
                description=tx.description,
                category_name=resolve_transaction_category_name(tx),
                department_name=tx.department.name if tx.department else None,
                counterparty_name=(
                    tx.customer.name
                    if tx.customer
                    else (tx.vendor.name if tx.vendor else None)
                ),
                amount=d_str(tx.amount),
                currency=tx.currency,
                status=tx.status,
                payment_status=tx.payment_status,
                source_name=tx.data_source.name if tx.data_source else "Manual",
            )
            for tx in period_txs[:10]
        ]

        # Data source freshness
        sources = list(
            db.scalars(
                select(DataSource)
                .where(DataSource.company_id == company.id)
                .order_by(DataSource.last_synced_at.desc().nullslast(), DataSource.created_at.desc())
            ).all()
        )
        source_items = [
            DataSourceFreshnessItem(
                id=s.id,
                name=s.name,
                source_type=s.source_type,
                status=s.status,
                last_synced_at=s.last_synced_at,
                total_rows_imported=s.total_rows_imported,
                total_rows_rejected=s.total_rows_rejected,
            )
            for s in sources
        ]
        synced_times = [s.last_synced_at for s in sources if s.last_synced_at is not None]
        last_sync_at: datetime | None = max(synced_times) if synced_times else None

        has_data = len(period_txs) > 0 or len(cf_entries) > 0

        return OverviewResponse(
            company_id=company.id,
            company_name=company.name,
            is_demo=company.is_demo,
            currency=selected_currency,
            available_currencies=available_currencies,
            currency_warning=currency_warning,
            start_date=start_date,
            end_date=end_date,
            has_data=has_data,
            total_revenue=d_str(total_revenue),
            operating_revenue=d_str(operating_revenue),
            non_operating_revenue=d_str(non_operating_revenue),
            total_expenses=d_str(total_expenses),
            operating_expenses=d_str(operating_expenses),
            non_operating_expenses=d_str(non_operating_expenses),
            net_non_operating=d_str(net_non_operating),
            operating_profit=d_str(operating_profit),
            net_profit=d_str(net_profit),
            total_adjustments=d_str(total_adjustments),
            adjustments_count=adjustments_count,
            profit_margin_pct=profit_margin_pct,
            operating_margin_pct=operating_margin_pct,
            cash_balance=d_str(closing_cash_balance),
            accounts_receivable=d_str(accounts_receivable),
            accounts_payable=d_str(accounts_payable),
            revenue_vs_expenses=rev_vs_exp,
            expense_by_department=_build_breakdown(exp_by_dept, total_expenses),
            budget_summary=budget_summary,
            recent_transactions=recent_transactions,
            data_sources=source_items,
            last_sync_at=last_sync_at,
            kpi_definitions=KPI_DEFINITIONS,
        )

    @staticmethod
    def get_adjustment_breakdown(
        db: Session,
        company: Company,
        start_date: date,
        end_date: date,
        currency: str | None = None,
    ) -> tuple[Decimal, int, list[BreakdownItem]]:
        """Return (total_adjustments, count, breakdown_by_category) for posted adjustments in period & currency."""
        selected_currency = (currency or company.base_currency).upper()
        txs = list(
            db.scalars(
                select(Transaction)
                .where(
                    and_(
                        Transaction.company_id == company.id,
                        Transaction.type == "adjustment",
                        Transaction.status == "posted",
                        Transaction.currency == selected_currency,
                        Transaction.transaction_date >= start_date,
                        Transaction.transaction_date <= end_date,
                    )
                )
                .order_by(Transaction.transaction_date.desc())
            ).all()
        )
        total = ZERO
        by_category: dict[tuple[str | None, str, str | None], tuple[Decimal, int]] = {}
        for tx in txs:
            amt = d_quant(tx.amount)
            total += amt
            cls = _effective_classification(tx)
            cat_name = resolve_transaction_category_name(tx) or "Uncategorized"
            cat_key = (str(tx.category_id) if tx.category_id else None, cat_name, cls)
            prev_amt, prev_cnt = by_category.get(cat_key, (ZERO, 0))
            by_category[cat_key] = (d_quant(prev_amt + amt), prev_cnt + 1)

        total = d_quant(total)
        return total, len(txs), _build_breakdown(by_category, total)

    @staticmethod
    def get_revenue_analytics(
        db: Session,
        company: Company,
        start_date: date,
        end_date: date,
        currency: str | None = None,
        customer_id: uuid.UUID | None = None,
        category_id: uuid.UUID | None = None,
        department_id: uuid.UUID | None = None,
    ) -> RevenueAnalyticsResponse:
        selected_currency = (currency or company.base_currency).upper()
        available_currencies = _discover_available_currencies(db, company)

        conditions = [
            Transaction.company_id == company.id,
            Transaction.type == "revenue",
            Transaction.status == "posted",
            Transaction.currency == selected_currency,
            Transaction.transaction_date >= start_date,
            Transaction.transaction_date <= end_date,
        ]
        if customer_id:
            conditions.append(Transaction.customer_id == customer_id)
        if category_id:
            conditions.append(Transaction.category_id == category_id)
        if department_id:
            conditions.append(Transaction.department_id == department_id)

        txs = list(
            db.scalars(select(Transaction).where(and_(*conditions)).order_by(Transaction.transaction_date.desc())).all()
        )

        total_rev = ZERO
        operating_rev = ZERO
        non_operating_rev = ZERO
        collected = ZERO
        outstanding = ZERO

        monthly: dict[str, Decimal] = defaultdict(lambda: ZERO)
        by_customer: dict[tuple[str | None, str, str | None], tuple[Decimal, int]] = {}
        by_product: dict[tuple[str | None, str, str | None], tuple[Decimal, int]] = {}
        by_department: dict[tuple[str | None, str, str | None], tuple[Decimal, int]] = {}
        by_category: dict[tuple[str | None, str, str | None], tuple[Decimal, int]] = {}

        for tx in txs:
            amt = d_quant(tx.amount)
            total_rev += amt
            cls = _effective_classification(tx)
            if cls == "operating":
                operating_rev += amt
            else:
                non_operating_rev += amt

            out_amt = _effective_outstanding(tx)
            outstanding += out_amt
            collected += d_quant(amt - out_amt)

            monthly[month_key(tx.transaction_date)] += amt

            # Customer
            c_key = (str(tx.customer_id) if tx.customer_id else None, tx.customer.name if tx.customer else "Unassigned", None)
            p_amt, p_cnt = by_customer.get(c_key, (ZERO, 0))
            by_customer[c_key] = (d_quant(p_amt + amt), p_cnt + 1)

            # Product/service
            prod_name = (tx.product_or_service or "").strip() or (tx.category.name if tx.category else "Unspecified")
            pr_key = (None, prod_name, None)
            p_amt, p_cnt = by_product.get(pr_key, (ZERO, 0))
            by_product[pr_key] = (d_quant(p_amt + amt), p_cnt + 1)

            # Department
            d_key = (str(tx.department_id) if tx.department_id else None, tx.department.name if tx.department else "Unassigned", None)
            p_amt, p_cnt = by_department.get(d_key, (ZERO, 0))
            by_department[d_key] = (d_quant(p_amt + amt), p_cnt + 1)

            # Category
            cat_key = (
                str(tx.category_id) if tx.category_id else None,
                tx.category.name if tx.category else "Uncategorized",
                cls,
            )
            p_amt, p_cnt = by_category.get(cat_key, (ZERO, 0))
            by_category[cat_key] = (d_quant(p_amt + amt), p_cnt + 1)

        total_rev = d_quant(total_rev)
        tx_count = len(txs)
        avg_val = d_quant(total_rev / Decimal(tx_count)) if tx_count > 0 else ZERO

        trend = [
            TimeSeriesPoint(period=mk, revenue=d_str(monthly[mk]), expenses="0.00", net_profit=d_str(monthly[mk]))
            for mk in iter_months(start_date, end_date)
        ]

        return RevenueAnalyticsResponse(
            company_id=company.id,
            is_demo=company.is_demo,
            currency=selected_currency,
            available_currencies=available_currencies,
            start_date=start_date,
            end_date=end_date,
            has_data=tx_count > 0,
            total_revenue=d_str(total_rev),
            operating_revenue=d_str(operating_rev),
            non_operating_revenue=d_str(non_operating_rev),
            transaction_count=tx_count,
            average_invoice_value=d_str(avg_val),
            collected_revenue_amount=d_str(collected),
            outstanding_receivables=d_str(outstanding),
            trend=trend,
            by_customer=_build_breakdown(by_customer, total_rev),
            by_product_service=_build_breakdown(by_product, total_rev),
            by_department=_build_breakdown(by_department, total_rev),
            by_category=_build_breakdown(by_category, total_rev),
        )

    @staticmethod
    def get_expense_analytics(
        db: Session,
        company: Company,
        start_date: date,
        end_date: date,
        currency: str | None = None,
        vendor_id: uuid.UUID | None = None,
        category_id: uuid.UUID | None = None,
        department_id: uuid.UUID | None = None,
    ) -> ExpenseAnalyticsResponse:
        selected_currency = (currency or company.base_currency).upper()
        available_currencies = _discover_available_currencies(db, company)

        conditions = [
            Transaction.company_id == company.id,
            Transaction.type == "expense",
            Transaction.status == "posted",
            Transaction.currency == selected_currency,
            Transaction.transaction_date >= start_date,
            Transaction.transaction_date <= end_date,
        ]
        if vendor_id:
            conditions.append(Transaction.vendor_id == vendor_id)
        if category_id:
            conditions.append(Transaction.category_id == category_id)
        if department_id:
            conditions.append(Transaction.department_id == department_id)

        txs = list(
            db.scalars(select(Transaction).where(and_(*conditions)).order_by(Transaction.transaction_date.desc())).all()
        )

        total_exp = ZERO
        operating_exp = ZERO
        non_operating_exp = ZERO
        paid_amt = ZERO
        outstanding = ZERO

        monthly: dict[str, Decimal] = defaultdict(lambda: ZERO)
        by_department: dict[tuple[str | None, str, str | None], tuple[Decimal, int]] = {}
        by_category: dict[tuple[str | None, str, str | None], tuple[Decimal, int]] = {}
        by_vendor: dict[tuple[str | None, str, str | None], tuple[Decimal, int]] = {}

        for tx in txs:
            amt = d_quant(tx.amount)
            total_exp += amt
            cls = _effective_classification(tx)
            if cls == "operating":
                operating_exp += amt
            else:
                non_operating_exp += amt

            out_amt = _effective_outstanding(tx)
            outstanding += out_amt
            paid_amt += d_quant(amt - out_amt)

            monthly[month_key(tx.transaction_date)] += amt

            d_key = (str(tx.department_id) if tx.department_id else None, tx.department.name if tx.department else "Unassigned", None)
            p_amt, p_cnt = by_department.get(d_key, (ZERO, 0))
            by_department[d_key] = (d_quant(p_amt + amt), p_cnt + 1)

            cat_key = (
                str(tx.category_id) if tx.category_id else None,
                tx.category.name if tx.category else "Uncategorized",
                cls,
            )
            p_amt, p_cnt = by_category.get(cat_key, (ZERO, 0))
            by_category[cat_key] = (d_quant(p_amt + amt), p_cnt + 1)

            v_key = (str(tx.vendor_id) if tx.vendor_id else None, tx.vendor.name if tx.vendor else "Unassigned", None)
            p_amt, p_cnt = by_vendor.get(v_key, (ZERO, 0))
            by_vendor[v_key] = (d_quant(p_amt + amt), p_cnt + 1)

        total_exp = d_quant(total_exp)
        tx_count = len(txs)
        avg_val = d_quant(total_exp / Decimal(tx_count)) if tx_count > 0 else ZERO

        trend = [
            TimeSeriesPoint(period=mk, revenue="0.00", expenses=d_str(monthly[mk]), net_profit=d_str(ZERO - monthly[mk]))
            for mk in iter_months(start_date, end_date)
        ]

        return ExpenseAnalyticsResponse(
            company_id=company.id,
            is_demo=company.is_demo,
            currency=selected_currency,
            available_currencies=available_currencies,
            start_date=start_date,
            end_date=end_date,
            has_data=tx_count > 0,
            total_expenses=d_str(total_exp),
            operating_expenses=d_str(operating_exp),
            non_operating_expenses=d_str(non_operating_exp),
            transaction_count=tx_count,
            average_expense_value=d_str(avg_val),
            paid_expense_amount=d_str(paid_amt),
            outstanding_payables=d_str(outstanding),
            trend=trend,
            by_department=_build_breakdown(by_department, total_exp),
            by_category=_build_breakdown(by_category, total_exp),
            by_vendor=_build_breakdown(by_vendor, total_exp),
        )

    @staticmethod
    def get_cash_flow_analytics(
        db: Session,
        company: Company,
        start_date: date,
        end_date: date,
        currency: str | None = None,
        direction: str | None = None,
        category: str | None = None,
    ) -> CashFlowAnalyticsResponse:
        selected_currency = (currency or company.base_currency).upper()
        available_currencies = _discover_available_currencies(db, company)

        opening_bal, inflows, outflows, net_cf, closing_bal, entries = _compute_cash_balances(
            db, company.id, selected_currency, start_date, end_date
        )

        # Also fetch recognized revenue/expenses in period purely to contrast accrual vs cash
        period_txs = db.scalars(
            select(Transaction).where(
                and_(
                    Transaction.company_id == company.id,
                    Transaction.currency == selected_currency,
                    Transaction.status == "posted",
                    Transaction.transaction_date >= start_date,
                    Transaction.transaction_date <= end_date,
                )
            )
        ).all()
        rec_rev = sum((d_quant(t.amount) for t in period_txs if t.type == "revenue"), ZERO)
        rec_exp = sum((d_quant(t.amount) for t in period_txs if t.type == "expense"), ZERO)

        monthly_in: dict[str, Decimal] = defaultdict(lambda: ZERO)
        monthly_out: dict[str, Decimal] = defaultdict(lambda: ZERO)
        by_cat: dict[tuple[str | None, str, str | None], tuple[Decimal, int]] = {}

        for e in entries:
            amt = d_quant(e.amount)
            mk = month_key(e.entry_date)
            if e.direction == "inflow":
                monthly_in[mk] += amt
            else:
                monthly_out[mk] += amt
            c_key = (None, e.category, e.direction)
            prev_amt, prev_cnt = by_cat.get(c_key, (ZERO, 0))
            by_cat[c_key] = (d_quant(prev_amt + amt), prev_cnt + 1)

        trend: list[CashFlowTrendPoint] = []
        running_balance = opening_bal
        for mk in iter_months(start_date, end_date):
            m_in = d_quant(monthly_in[mk])
            m_out = d_quant(monthly_out[mk])
            m_net = d_quant(m_in - m_out)
            running_balance = d_quant(running_balance + m_net)
            trend.append(
                CashFlowTrendPoint(
                    period=mk,
                    inflows=d_str(m_in),
                    outflows=d_str(m_out),
                    net_cash_flow=d_str(m_net),
                    ending_balance=d_str(running_balance),
                )
            )

        filtered_entries = entries
        if direction in ("inflow", "outflow"):
            filtered_entries = [e for e in filtered_entries if e.direction == direction]
        if category:
            filtered_entries = [e for e in filtered_entries if e.category.lower() == category.lower()]

        entry_items = [
            CashFlowEntryItem(
                id=e.id,
                entry_date=e.entry_date,
                direction=e.direction,
                amount=d_str(e.amount),
                currency=e.currency,
                category=e.category,
                description=e.description,
                payment_method=e.payment_method,
                reference_number=e.reference_number,
                account_name=e.account.name if e.account else None,
                counterparty_name=(
                    e.customer.name
                    if e.customer
                    else (e.vendor.name if e.vendor else None)
                ),
                related_transaction_id=e.related_transaction_id,
                source_name=e.data_source.name if e.data_source else "Manual",
                source_row_id=e.source_row_id,
                status=e.status,
            )
            for e in filtered_entries
        ]

        total_abs = d_quant(inflows + outflows)

        return CashFlowAnalyticsResponse(
            company_id=company.id,
            is_demo=company.is_demo,
            currency=selected_currency,
            available_currencies=available_currencies,
            start_date=start_date,
            end_date=end_date,
            has_data=len(entries) > 0 or opening_bal != ZERO,
            opening_balance=d_str(opening_bal),
            cash_inflows=d_str(inflows),
            cash_outflows=d_str(outflows),
            net_cash_flow=d_str(net_cf),
            closing_balance=d_str(closing_bal),
            recognized_revenue_in_period=d_str(rec_rev),
            recognized_expenses_in_period=d_str(rec_exp),
            methodology_note=(
                "Cash Flow figures reflect strictly recorded cash/payment movements (cash_flow_entries) "
                "and cash account opening balances. Recognized revenue and expenses are shown separately "
                "and are never assumed to be collected or paid without explicit cash records."
            ),
            trend=trend,
            by_category=_build_breakdown(by_cat, total_abs),
            entries=entry_items,
            total_entries=len(entry_items),
        )

    @staticmethod
    def get_budget_vs_actual(
        db: Session,
        company: Company,
        start_date: date,
        end_date: date,
        currency: str | None = None,
        budget_id: uuid.UUID | None = None,
    ) -> BudgetVsActualResponse:
        selected_currency = (currency or company.base_currency).upper()
        available_currencies = _discover_available_currencies(db, company)

        # Find matching active budget for selected currency (or specified budget_id)
        budget_query = select(Budget).where(
            and_(
                Budget.company_id == company.id,
                Budget.currency == selected_currency,
            )
        )
        if budget_id:
            budget_query = budget_query.where(Budget.id == budget_id)
        else:
            budget_query = budget_query.where(Budget.status == "active").order_by(Budget.fiscal_year.desc(), Budget.created_at.desc())

        budget = db.scalars(budget_query).first()

        # Actual posted transactions in period
        actual_txs = list(
            db.scalars(
                select(Transaction).where(
                    and_(
                        Transaction.company_id == company.id,
                        Transaction.currency == selected_currency,
                        Transaction.status == "posted",
                        Transaction.transaction_date >= start_date,
                        Transaction.transaction_date <= end_date,
                    )
                )
            ).all()
        )

        act_rev_total = ZERO
        act_exp_total = ZERO
        act_monthly_rev: dict[str, Decimal] = defaultdict(lambda: ZERO)
        act_monthly_exp: dict[str, Decimal] = defaultdict(lambda: ZERO)
        act_by_dept: dict[tuple[str | None, str, str], Decimal] = defaultdict(lambda: ZERO)
        act_by_cat: dict[tuple[str | None, str, str], Decimal] = defaultdict(lambda: ZERO)

        for tx in actual_txs:
            amt = d_quant(tx.amount)
            mk = month_key(tx.transaction_date)
            dept_id = str(tx.department_id) if tx.department_id else None
            dept_name = tx.department.name if tx.department else "Unassigned"
            cat_id = str(tx.category_id) if tx.category_id else None
            cat_name = tx.category.name if tx.category else "Uncategorized"

            if tx.type == "revenue":
                act_rev_total += amt
                act_monthly_rev[mk] += amt
                act_by_dept[(dept_id, dept_name, "revenue")] += amt
                act_by_cat[(cat_id, cat_name, "revenue")] += amt
            elif tx.type == "expense":
                act_exp_total += amt
                act_monthly_exp[mk] += amt
                act_by_dept[(dept_id, dept_name, "expense")] += amt
                act_by_cat[(cat_id, cat_name, "expense")] += amt

        act_rev_total = d_quant(act_rev_total)
        act_exp_total = d_quant(act_exp_total)
        act_profit_total = d_quant(act_rev_total - act_exp_total)

        if budget is None:
            return BudgetVsActualResponse(
                company_id=company.id,
                is_demo=company.is_demo,
                currency=selected_currency,
                available_currencies=available_currencies,
                start_date=start_date,
                end_date=end_date,
                has_budget=False,
                budget_id=None,
                budget_name=None,
                missing_budget_message=(
                    f"No active budget is configured for {selected_currency} covering {start_date} to {end_date}. "
                    "Create a budget in Settings to enable variance analysis."
                ),
                budgeted_revenue=d_str(ZERO),
                actual_revenue=d_str(act_rev_total),
                revenue_variance=d_str(act_rev_total),
                revenue_variance_pct=None,
                budgeted_expenses=d_str(ZERO),
                actual_expenses=d_str(act_exp_total),
                expense_variance=d_str(act_exp_total),
                expense_variance_pct=None,
                budgeted_profit=d_str(ZERO),
                actual_profit=d_str(act_profit_total),
                profit_variance=d_str(act_profit_total),
                profit_variance_pct=None,
                monthly_comparison=[
                    BudgetMonthlyComparison(
                        period=mk,
                        budgeted_revenue="0.00",
                        actual_revenue=d_str(act_monthly_rev[mk]),
                        revenue_variance=d_str(act_monthly_rev[mk]),
                        revenue_variance_pct=None,
                        budgeted_expenses="0.00",
                        actual_expenses=d_str(act_monthly_exp[mk]),
                        expense_variance=d_str(act_monthly_exp[mk]),
                        expense_variance_pct=None,
                        budgeted_profit="0.00",
                        actual_profit=d_str(act_monthly_rev[mk] - act_monthly_exp[mk]),
                        profit_variance=d_str(act_monthly_rev[mk] - act_monthly_exp[mk]),
                        has_budget_for_period=False,
                    )
                    for mk in iter_months(start_date, end_date)
                ],
                by_department=[],
                by_category=[],
            )

        # Fetch budget lines overlapping [start_date, end_date]
        lines = list(
            db.scalars(
                select(BudgetLine).where(
                    and_(
                        BudgetLine.company_id == company.id,
                        BudgetLine.budget_id == budget.id,
                        BudgetLine.period_start <= end_date,
                        BudgetLine.period_end >= start_date,
                    )
                )
            ).all()
        )

        if not lines:
            return BudgetVsActualResponse(
                company_id=company.id,
                is_demo=company.is_demo,
                currency=selected_currency,
                available_currencies=available_currencies,
                start_date=start_date,
                end_date=end_date,
                has_budget=False,
                budget_id=budget.id,
                budget_name=budget.name,
                missing_budget_message=(
                    f"Budget '{budget.name}' has no budget lines covering {start_date} to {end_date}."
                ),
                budgeted_revenue="0.00",
                actual_revenue=d_str(act_rev_total),
                revenue_variance=d_str(act_rev_total),
                revenue_variance_pct=None,
                budgeted_expenses="0.00",
                actual_expenses=d_str(act_exp_total),
                expense_variance=d_str(act_exp_total),
                expense_variance_pct=None,
                budgeted_profit="0.00",
                actual_profit=d_str(act_profit_total),
                profit_variance=d_str(act_profit_total),
                profit_variance_pct=None,
                monthly_comparison=[],
                by_department=[],
                by_category=[],
            )

        bud_rev_total = ZERO
        bud_exp_total = ZERO
        bud_monthly_rev: dict[str, Decimal] = defaultdict(lambda: ZERO)
        bud_monthly_exp: dict[str, Decimal] = defaultdict(lambda: ZERO)
        months_with_budget: set[str] = set()
        bud_by_dept: dict[tuple[str | None, str, str], Decimal] = defaultdict(lambda: ZERO)
        bud_by_cat: dict[tuple[str | None, str, str], Decimal] = defaultdict(lambda: ZERO)

        for line in lines:
            amt = d_quant(line.planned_amount)
            mk = month_key(line.period_start)
            months_with_budget.add(mk)
            dept_id = str(line.department_id) if line.department_id else None
            dept_name = line.department.name if line.department else "Unassigned"
            cat_id = str(line.category_id) if line.category_id else None
            cat_name = line.category.name if line.category else "Uncategorized"

            if line.line_type == "revenue":
                bud_rev_total += amt
                bud_monthly_rev[mk] += amt
                bud_by_dept[(dept_id, dept_name, "revenue")] += amt
                bud_by_cat[(cat_id, cat_name, "revenue")] += amt
            elif line.line_type == "expense":
                bud_exp_total += amt
                bud_monthly_exp[mk] += amt
                bud_by_dept[(dept_id, dept_name, "expense")] += amt
                bud_by_cat[(cat_id, cat_name, "expense")] += amt

        bud_rev_total = d_quant(bud_rev_total)
        bud_exp_total = d_quant(bud_exp_total)
        bud_profit_total = d_quant(bud_rev_total - bud_exp_total)

        rev_var = d_quant(act_rev_total - bud_rev_total)
        exp_var = d_quant(act_exp_total - bud_exp_total)
        prof_var = d_quant(act_profit_total - bud_profit_total)

        monthly_comparison: list[BudgetMonthlyComparison] = []
        for mk in iter_months(start_date, end_date):
            b_r = d_quant(bud_monthly_rev[mk])
            a_r = d_quant(act_monthly_rev[mk])
            b_e = d_quant(bud_monthly_exp[mk])
            a_e = d_quant(act_monthly_exp[mk])
            b_p = d_quant(b_r - b_e)
            a_p = d_quant(a_r - a_e)
            monthly_comparison.append(
                BudgetMonthlyComparison(
                    period=mk,
                    budgeted_revenue=d_str(b_r),
                    actual_revenue=d_str(a_r),
                    revenue_variance=d_str(a_r - b_r),
                    revenue_variance_pct=pct_str(a_r - b_r, b_r),
                    budgeted_expenses=d_str(b_e),
                    actual_expenses=d_str(a_e),
                    expense_variance=d_str(a_e - b_e),
                    expense_variance_pct=pct_str(a_e - b_e, b_e),
                    budgeted_profit=d_str(b_p),
                    actual_profit=d_str(a_p),
                    profit_variance=d_str(a_p - b_p),
                    has_budget_for_period=mk in months_with_budget,
                )
            )

        def _variance_rows(
            bud_map: dict[tuple[str | None, str, str], Decimal],
            act_map: dict[tuple[str | None, str, str], Decimal],
        ) -> list[BudgetDimensionVariance]:
            all_keys = sorted(set(bud_map.keys()) | set(act_map.keys()), key=lambda x: (x[2], x[1]))
            rows: list[BudgetDimensionVariance] = []
            for key in all_keys:
                dim_id, name, line_type = key
                b = d_quant(bud_map.get(key, ZERO))
                a = d_quant(act_map.get(key, ZERO))
                v = d_quant(a - b)
                if b == ZERO and a != ZERO:
                    status = "no_budget"
                elif v == ZERO:
                    status = "on_target"
                elif line_type == "revenue":
                    status = "favorable" if v > ZERO else "unfavorable"
                else:
                    status = "favorable" if v < ZERO else "unfavorable"
                rows.append(
                    BudgetDimensionVariance(
                        id=dim_id,
                        name=name,
                        line_type=line_type,
                        budgeted=d_str(b),
                        actual=d_str(a),
                        variance=d_str(v),
                        variance_pct=pct_str(v, b),
                        status=status,
                    )
                )
            return rows

        return BudgetVsActualResponse(
            company_id=company.id,
            is_demo=company.is_demo,
            currency=selected_currency,
            available_currencies=available_currencies,
            start_date=start_date,
            end_date=end_date,
            has_budget=True,
            budget_id=budget.id,
            budget_name=budget.name,
            missing_budget_message=None,
            budgeted_revenue=d_str(bud_rev_total),
            actual_revenue=d_str(act_rev_total),
            revenue_variance=d_str(rev_var),
            revenue_variance_pct=pct_str(rev_var, bud_rev_total),
            budgeted_expenses=d_str(bud_exp_total),
            actual_expenses=d_str(act_exp_total),
            expense_variance=d_str(exp_var),
            expense_variance_pct=pct_str(exp_var, bud_exp_total),
            budgeted_profit=d_str(bud_profit_total),
            actual_profit=d_str(act_profit_total),
            profit_variance=d_str(prof_var),
            profit_variance_pct=pct_str(prof_var, bud_profit_total),
            monthly_comparison=monthly_comparison,
            by_department=_variance_rows(bud_by_dept, act_by_dept),
            by_category=_variance_rows(bud_by_cat, act_by_cat),
        )
