from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field


class KpiDefinition(BaseModel):
    key: str
    label: str
    formula: str
    notes: str


class TimeSeriesPoint(BaseModel):
    period: str
    revenue: str = "0.00"
    expenses: str = "0.00"
    net_profit: str = "0.00"


class BreakdownItem(BaseModel):
    id: str | None = None
    name: str
    amount: str
    share_pct: str | None = None
    transaction_count: int = 0
    classification: str | None = None


class DataSourceFreshnessItem(BaseModel):
    id: uuid.UUID
    name: str
    source_type: str
    status: str
    last_synced_at: datetime | None = None
    total_rows_imported: int
    total_rows_rejected: int


class RecentTransactionItem(BaseModel):
    id: uuid.UUID
    transaction_date: date
    type: str
    description: str
    category_name: str | None = None
    department_name: str | None = None
    counterparty_name: str | None = None
    amount: str
    currency: str
    status: str
    payment_status: str
    source_name: str | None = None


class OverviewBudgetSummary(BaseModel):
    has_budget: bool
    budget_name: str | None = None
    budgeted_revenue: str = "0.00"
    actual_revenue: str = "0.00"
    revenue_variance: str = "0.00"
    revenue_variance_pct: str | None = None
    budgeted_expenses: str = "0.00"
    actual_expenses: str = "0.00"
    expense_variance: str = "0.00"
    expense_variance_pct: str | None = None
    budgeted_profit: str = "0.00"
    actual_profit: str = "0.00"
    profit_variance: str = "0.00"
    profit_variance_pct: str | None = None


class OverviewResponse(BaseModel):
    company_id: uuid.UUID
    company_name: str
    is_demo: bool
    currency: str
    available_currencies: list[str]
    currency_warning: str | None = None
    start_date: date
    end_date: date
    has_data: bool

    total_revenue: str
    operating_revenue: str
    non_operating_revenue: str = "0.00"
    total_expenses: str
    operating_expenses: str
    non_operating_expenses: str
    net_non_operating: str = "0.00"
    operating_profit: str
    net_profit: str
    total_adjustments: str = "0.00"
    adjustments_count: int = 0
    profit_margin_pct: str | None = None
    operating_margin_pct: str | None = None
    cash_balance: str
    accounts_receivable: str
    accounts_payable: str

    revenue_vs_expenses: list[TimeSeriesPoint]
    expense_by_department: list[BreakdownItem]
    budget_summary: OverviewBudgetSummary
    recent_transactions: list[RecentTransactionItem]
    data_sources: list[DataSourceFreshnessItem]
    last_sync_at: datetime | None = None
    kpi_definitions: list[KpiDefinition]


class RevenueAnalyticsResponse(BaseModel):
    company_id: uuid.UUID
    is_demo: bool
    currency: str
    available_currencies: list[str]
    start_date: date
    end_date: date
    has_data: bool

    total_revenue: str
    operating_revenue: str
    non_operating_revenue: str
    transaction_count: int
    average_invoice_value: str
    collected_revenue_amount: str
    outstanding_receivables: str

    trend: list[TimeSeriesPoint]
    by_customer: list[BreakdownItem]
    by_product_service: list[BreakdownItem]
    by_department: list[BreakdownItem]
    by_category: list[BreakdownItem]


class ExpenseAnalyticsResponse(BaseModel):
    company_id: uuid.UUID
    is_demo: bool
    currency: str
    available_currencies: list[str]
    start_date: date
    end_date: date
    has_data: bool

    total_expenses: str
    operating_expenses: str
    non_operating_expenses: str
    transaction_count: int
    average_expense_value: str
    paid_expense_amount: str
    outstanding_payables: str

    trend: list[TimeSeriesPoint]
    by_department: list[BreakdownItem]
    by_category: list[BreakdownItem]
    by_vendor: list[BreakdownItem]


class CashFlowTrendPoint(BaseModel):
    period: str
    inflows: str
    outflows: str
    net_cash_flow: str
    ending_balance: str


class CashFlowEntryItem(BaseModel):
    id: uuid.UUID
    entry_date: date
    direction: str
    amount: str
    currency: str
    category: str
    description: str
    payment_method: str | None = None
    reference_number: str | None = None
    account_name: str | None = None
    counterparty_name: str | None = None
    related_transaction_id: uuid.UUID | None = None
    source_name: str | None = None
    source_row_id: str | None = None
    status: str


class CashFlowAnalyticsResponse(BaseModel):
    company_id: uuid.UUID
    is_demo: bool
    currency: str
    available_currencies: list[str]
    start_date: date
    end_date: date
    has_data: bool

    opening_balance: str
    cash_inflows: str
    cash_outflows: str
    net_cash_flow: str
    closing_balance: str

    # Explicit comparison note: recognized accrual vs actual cash
    recognized_revenue_in_period: str
    recognized_expenses_in_period: str
    methodology_note: str

    trend: list[CashFlowTrendPoint]
    by_category: list[BreakdownItem]
    entries: list[CashFlowEntryItem]
    total_entries: int


class BudgetMonthlyComparison(BaseModel):
    period: str
    budgeted_revenue: str
    actual_revenue: str
    revenue_variance: str
    revenue_variance_pct: str | None = None
    budgeted_expenses: str
    actual_expenses: str
    expense_variance: str
    expense_variance_pct: str | None = None
    budgeted_profit: str
    actual_profit: str
    profit_variance: str
    has_budget_for_period: bool


class BudgetDimensionVariance(BaseModel):
    id: str | None = None
    name: str
    line_type: str
    budgeted: str
    actual: str
    variance: str
    variance_pct: str | None = None
    status: str  # favorable | unfavorable | on_target | no_budget


class BudgetVsActualResponse(BaseModel):
    company_id: uuid.UUID
    is_demo: bool
    currency: str
    available_currencies: list[str]
    start_date: date
    end_date: date
    has_budget: bool
    budget_id: uuid.UUID | None = None
    budget_name: str | None = None
    missing_budget_message: str | None = None

    budgeted_revenue: str
    actual_revenue: str
    revenue_variance: str
    revenue_variance_pct: str | None = None

    budgeted_expenses: str
    actual_expenses: str
    expense_variance: str
    expense_variance_pct: str | None = None

    budgeted_profit: str
    actual_profit: str
    profit_variance: str
    profit_variance_pct: str | None = None

    monthly_comparison: list[BudgetMonthlyComparison]
    by_department: list[BudgetDimensionVariance]
    by_category: list[BudgetDimensionVariance]


class TransactionListItem(BaseModel):
    id: uuid.UUID
    transaction_date: date
    type: str
    description: str
    category_id: uuid.UUID | None = None
    category_name: str | None = None
    department_id: uuid.UUID | None = None
    department_name: str | None = None
    customer_id: uuid.UUID | None = None
    customer_name: str | None = None
    vendor_id: uuid.UUID | None = None
    vendor_name: str | None = None
    counterparty_name: str | None = None
    product_or_service: str | None = None
    reference_number: str | None = None
    amount: str
    outstanding_amount: str
    currency: str
    status: str
    payment_status: str
    operating_classification: str
    source_id: uuid.UUID | None = None
    source_name: str | None = None
    source_type: str | None = None
    import_job_id: uuid.UUID | None = None
    source_row_id: str | None = None


class TransactionListResponse(BaseModel):
    items: list[TransactionListItem]
    total: int
    page: int
    page_size: int
    total_pages: int
    total_amount_in_filter: str | None = None
    currencies_in_filter: list[str] = Field(default_factory=list)


class TransactionDetailResponse(TransactionListItem):
    account_id: uuid.UUID | None = None
    account_code: str | None = None
    account_name: str | None = None
    deduplication_key: str | None = None
    import_job_filename: str | None = None
    import_job_sheet: str | None = None
    import_job_status: str | None = None
    import_job_completed_at: datetime | None = None
    raw_metadata: dict[str, Any] | None = None
    related_cash_entries: list[CashFlowEntryItem] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
