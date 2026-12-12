"""
Pydantic v2 input schemas for SmartLedger CFO Agent Financial & OR Tools.

Security invariants (Master Guide v2.0, Sections 10.1 & 11.3):
- Every tool input schema sets `extra="forbid"`.
- Zero schemas accept `company_id` (always injected via `TenantContext`).
- Currency codes are strictly validated as 3-letter uppercase ISO codes.
- Transaction pagination is hard-capped at `page_size <= 25`.
"""
from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.services.cfo_agent.contracts import PeriodArgs

MAX_TOP_N = 25
DEFAULT_TOP_N = 10
MAX_TRANSACTION_PAGE_SIZE = 25
DEFAULT_TRANSACTION_PAGE_SIZE = 10


def _validate_iso_currency(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip().upper()
    if len(cleaned) != 3 or not cleaned.isalpha():
        raise ValueError("currency must be a 3-letter ISO code (e.g., EGP, USD).")
    return cleaned


class BaseToolArgs(BaseModel):
    """Strict base schema forbidding unknown fields (including company_id)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SinglePeriodArgs(BaseToolArgs):
    """Explicit single reporting date window with optional single-currency filter."""

    start_date: date
    end_date: date
    currency: str | None = Field(default=None, min_length=3, max_length=3)

    @field_validator("currency")
    @classmethod
    def _upper_currency(cls, value: str | None) -> str | None:
        return _validate_iso_currency(value)

    @model_validator(mode="after")
    def _validate_range(self) -> "SinglePeriodArgs":
        if self.end_date < self.start_date:
            raise ValueError("end_date must be greater than or equal to start_date.")
        if (self.end_date - self.start_date).days > 1830:
            raise ValueError("Date range cannot exceed 5 years (1830 days).")
        return self


class ExecutiveOverviewArgs(SinglePeriodArgs):
    """Arguments for `get_executive_overview`."""


class RevenueBreakdownArgs(SinglePeriodArgs):
    """Arguments for `get_revenue_breakdown`."""

    dimension: Literal["category", "department", "customer", "product", "all"] = "all"
    top_n: int = Field(default=DEFAULT_TOP_N, ge=1, le=MAX_TOP_N)


class ExpenseBreakdownArgs(SinglePeriodArgs):
    """Arguments for `get_expense_breakdown`."""

    dimension: Literal["category", "department", "vendor", "all"] = "all"
    top_n: int = Field(default=DEFAULT_TOP_N, ge=1, le=MAX_TOP_N)


class CashFlowAnalysisArgs(SinglePeriodArgs):
    """Arguments for `get_cash_flow_analysis`."""

    direction: Literal["inflow", "outflow"] | None = None
    category: str | None = Field(default=None, max_length=80)
    top_n: int = Field(default=DEFAULT_TOP_N, ge=1, le=MAX_TOP_N)


class BudgetVarianceArgs(SinglePeriodArgs):
    """Arguments for `get_budget_variance`."""

    dimension: Literal["category", "department", "all"] = "all"
    top_n: int = Field(default=DEFAULT_TOP_N, ge=1, le=MAX_TOP_N)


class PnLSummaryArgs(SinglePeriodArgs):
    """Arguments for `get_pnl_summary`."""

    top_n: int = Field(default=DEFAULT_TOP_N, ge=1, le=MAX_TOP_N)


class ComparePeriodsArgs(PeriodArgs):
    """Arguments for `compare_periods` (extends frozen `PeriodArgs`)."""

    metric_scope: str = Field(default="profit", min_length=1, max_length=120)

    @field_validator("metric_scope")
    @classmethod
    def _clean_scope(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("metric_scope must not be empty.")
        return cleaned


class WaterfallArgs(PeriodArgs):
    """Arguments for `get_waterfall` (extends frozen `PeriodArgs`)."""

    dimension: Literal["category", "department"] = "category"
    max_bars: int = Field(default=DEFAULT_TOP_N, ge=3, le=MAX_TOP_N)


class SearchTransactionsArgs(BaseToolArgs):
    """Arguments for `search_transactions` (defaults to status='posted', page_size <= 25)."""

    start_date: date | None = None
    end_date: date | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    type: Literal["revenue", "expense", "adjustment"] | None = None
    status: Literal["posted", "draft", "void", "pending"] = "posted"
    payment_status: Literal["unpaid", "partially_paid", "paid", "not_applicable"] | None = None
    category: str | None = Field(default=None, max_length=120)
    department: str | None = Field(default=None, max_length=120)
    search: str | None = Field(default=None, max_length=120)
    min_amount: Decimal | None = Field(default=None, ge=Decimal("0"))
    max_amount: Decimal | None = Field(default=None, ge=Decimal("0"))
    sort_by: Literal["transaction_date", "amount", "created_at"] = "amount"
    sort_dir: Literal["asc", "desc"] = "desc"
    page: int = Field(default=1, ge=1, le=100)
    page_size: int = Field(default=DEFAULT_TRANSACTION_PAGE_SIZE, ge=1, le=MAX_TRANSACTION_PAGE_SIZE)

    @field_validator("currency")
    @classmethod
    def _upper_currency(cls, value: str | None) -> str | None:
        return _validate_iso_currency(value)

    @model_validator(mode="after")
    def _validate_bounds(self) -> "SearchTransactionsArgs":
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date must be >= start_date.")
        if self.min_amount is not None and self.max_amount is not None and self.max_amount < self.min_amount:
            raise ValueError("max_amount must be >= min_amount.")
        return self


class TransactionDetailArgs(BaseToolArgs):
    """Arguments for `get_transaction_detail`."""

    transaction_id: uuid.UUID


class CompanyDimensionsArgs(BaseToolArgs):
    """Arguments for `get_company_dimensions`."""

    currency: str | None = Field(default=None, min_length=3, max_length=3)
    include_inactive: bool = False

    @field_validator("currency")
    @classmethod
    def _upper_currency(cls, value: str | None) -> str | None:
        return _validate_iso_currency(value)


class DataQualityArgs(BaseToolArgs):
    """Arguments for `inspect_data_quality`."""

    start_date: date | None = None
    end_date: date | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)

    @field_validator("currency")
    @classmethod
    def _upper_currency(cls, value: str | None) -> str | None:
        return _validate_iso_currency(value)

    @model_validator(mode="after")
    def _validate_range(self) -> "DataQualityArgs":
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date must be >= start_date.")
        return self


class SimulateChangeArgs(SinglePeriodArgs):
    """Arguments for `simulate_change`."""

    category: str = Field(min_length=1, max_length=120)
    change_pct: Decimal = Field(ge=Decimal("-100"), le=Decimal("500"))
    revenue_coefficient: Decimal = Field(default=Decimal("0"), ge=Decimal("-10"), le=Decimal("10"))


class BudgetChannelSpec(BaseToolArgs):
    """Single marketing/budget channel specification for bounded LP optimization."""

    name: str = Field(min_length=1, max_length=100)
    return_per_unit: Decimal = Field(ge=Decimal("-100"), le=Decimal("1000"))
    low: Decimal = Field(ge=Decimal("0"))
    high: Decimal = Field(ge=Decimal("0"))

    @model_validator(mode="after")
    def _validate_bounds(self) -> "BudgetChannelSpec":
        if self.high < self.low:
            raise ValueError(f"Channel '{self.name}': high ({self.high}) must be >= low ({self.low}).")
        return self


class BudgetOptimizeArgs(BaseToolArgs):
    """Arguments for `budget_optimize` (bounded single-budget greedy LP)."""

    total: Decimal = Field(default=Decimal("215"), gt=Decimal("0"))
    channels: list[BudgetChannelSpec] | None = Field(default=None, min_length=1, max_length=20)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    start_date: date | None = None
    end_date: date | None = None

    @field_validator("currency")
    @classmethod
    def _upper_currency(cls, value: str | None) -> str | None:
        return _validate_iso_currency(value)


class MonteCarloArgs(BaseToolArgs):
    """Arguments for `monte_carlo` profit simulation."""

    start_date: date | None = None
    end_date: date | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    revenue_mean: Decimal | None = Field(default=None, ge=Decimal("0"))
    revenue_sd: Decimal | None = Field(default=None, ge=Decimal("0"))
    expense_mean: Decimal | None = Field(default=None, ge=Decimal("0"))
    expense_sd: Decimal | None = Field(default=None, ge=Decimal("0"))
    target: Decimal | None = None
    n: int = Field(default=5000, ge=100, le=20000)
    seed: int = Field(default=42, ge=0, le=2_147_483_647)

    @field_validator("currency")
    @classmethod
    def _upper_currency(cls, value: str | None) -> str | None:
        return _validate_iso_currency(value)


class WhatIfArgs(BaseToolArgs):
    """Arguments for `what_if` scenario modeling with explicit rho assumption."""

    start_date: date | None = None
    end_date: date | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    revenue_growth_pct: Decimal = Field(default=Decimal("0"), ge=Decimal("-100"), le=Decimal("500"))
    marketing_change_pct: Decimal = Field(default=Decimal("0"), ge=Decimal("-100"), le=Decimal("500"))
    salaries_change_pct: Decimal = Field(default=Decimal("0"), ge=Decimal("-100"), le=Decimal("500"))
    other_expenses_change_pct: Decimal = Field(default=Decimal("0"), ge=Decimal("-100"), le=Decimal("500"))
    revenue_coefficient: Decimal = Field(default=Decimal("0"), ge=Decimal("-10"), le=Decimal("10"))
    # Optional direct numeric overrides when Scenario Lab passes explicit baselines
    baseline_revenue: Decimal | None = Field(default=None, ge=Decimal("0"))
    baseline_marketing: Decimal | None = Field(default=None, ge=Decimal("0"))
    baseline_salaries: Decimal | None = Field(default=None, ge=Decimal("0"))
    baseline_other_expenses: Decimal | None = Field(default=None, ge=Decimal("0"))

    @field_validator("currency")
    @classmethod
    def _upper_currency(cls, value: str | None) -> str | None:
        return _validate_iso_currency(value)


class SensitivityArgs(BaseToolArgs):
    """Arguments for `sensitivity` (+/-delta_pct one-at-a-time tornado ranking)."""

    start_date: date | None = None
    end_date: date | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    delta_pct: Decimal = Field(default=Decimal("10"), gt=Decimal("0"), le=Decimal("100"))
    revenue_coefficient: Decimal = Field(default=Decimal("0"), ge=Decimal("-10"), le=Decimal("10"))
    baseline_revenue: Decimal | None = Field(default=None, ge=Decimal("0"))
    baseline_marketing: Decimal | None = Field(default=None, ge=Decimal("0"))
    baseline_salaries: Decimal | None = Field(default=None, ge=Decimal("0"))
    baseline_other_expenses: Decimal | None = Field(default=None, ge=Decimal("0"))

    @field_validator("currency")
    @classmethod
    def _upper_currency(cls, value: str | None) -> str | None:
        return _validate_iso_currency(value)


class RoiAnalysisArgs(BaseToolArgs):
    """Arguments for `roi_analysis`."""

    channel: str = Field(default="Marketing", min_length=1, max_length=120)
    return_coefficient: Decimal = Field(default=Decimal("1.6"), ge=Decimal("0"), le=Decimal("100"))
    spend_override: Decimal | None = Field(default=None, gt=Decimal("0"))
    start_date: date | None = None
    end_date: date | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)

    @field_validator("currency")
    @classmethod
    def _upper_currency(cls, value: str | None) -> str | None:
        return _validate_iso_currency(value)


class ForecastArgs(BaseToolArgs):
    """Arguments for `forecast` (Holt linear trend with alpha=0.5, beta=0.3 + CI80)."""

    metric: Literal["revenue", "expenses", "net_profit"] = "revenue"
    horizon: int = Field(default=3, ge=1, le=12)
    alpha: Decimal = Field(default=Decimal("0.5"), gt=Decimal("0"), lt=Decimal("1"))
    beta: Decimal = Field(default=Decimal("0.3"), gt=Decimal("0"), lt=Decimal("1"))
    series: list[Decimal] | None = Field(default=None, min_length=2, max_length=60)
    labels: list[str] | None = None
    start_date: date | None = None
    end_date: date | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)

    @field_validator("currency")
    @classmethod
    def _upper_currency(cls, value: str | None) -> str | None:
        return _validate_iso_currency(value)


class ParetoArgs(SinglePeriodArgs):
    """Arguments for `pareto` (80/20 concentration ranking)."""

    metric: Literal["expenses", "revenue"] = "expenses"
    dimension: Literal["category", "department", "vendor", "customer"] = "category"
    threshold_pct: Decimal = Field(default=Decimal("80"), gt=Decimal("0"), le=Decimal("100"))
    top_n: int = Field(default=DEFAULT_TOP_N, ge=1, le=MAX_TOP_N)


class SpcCheckArgs(BaseToolArgs):
    """Arguments for `spc_check` (I-MR control chart: mean +/- 2.66 * MR_bar)."""

    metric: Literal["expenses", "revenue", "net_profit"] = "expenses"
    category: str | None = Field(default=None, max_length=120)
    series: list[Decimal] | None = Field(default=None, min_length=3, max_length=60)
    labels: list[str] | None = None
    start_date: date | None = None
    end_date: date | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)

    @field_validator("currency")
    @classmethod
    def _upper_currency(cls, value: str | None) -> str | None:
        return _validate_iso_currency(value)


class ChangeDriversArgs(PeriodArgs):
    """Arguments for `get_change_drivers` (v1.2 TOOL-03)."""

    metric: Literal["expenses", "revenue"] = "expenses"
    category: str | None = Field(default=None, max_length=120)
    group_by: Literal["vendor", "department", "customer"] = "vendor"
    top_n: int = Field(default=5, ge=1, le=10)


class EstimateMarketingResponseArgs(BaseToolArgs):
    """Arguments for `estimate_marketing_response` (v1.3 TOOL-13)."""

    category: str = Field(default="Marketing", min_length=1, max_length=120)
    months_back: int = Field(default=12, ge=3, le=36)
    end_date: date | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=3)

    @field_validator("currency")
    @classmethod
    def _upper_currency(cls, value: str | None) -> str | None:
        return _validate_iso_currency(value)


__all__ = [
    "MAX_TOP_N",
    "DEFAULT_TOP_N",
    "MAX_TRANSACTION_PAGE_SIZE",
    "DEFAULT_TRANSACTION_PAGE_SIZE",
    "BaseToolArgs",
    "SinglePeriodArgs",
    "PeriodArgs",
    "ExecutiveOverviewArgs",
    "RevenueBreakdownArgs",
    "ExpenseBreakdownArgs",
    "CashFlowAnalysisArgs",
    "BudgetVarianceArgs",
    "PnLSummaryArgs",
    "ComparePeriodsArgs",
    "WaterfallArgs",
    "ChangeDriversArgs",
    "EstimateMarketingResponseArgs",
    "SearchTransactionsArgs",
    "TransactionDetailArgs",
    "CompanyDimensionsArgs",
    "DataQualityArgs",
    "SimulateChangeArgs",
    "BudgetChannelSpec",
    "BudgetOptimizeArgs",
    "MonteCarloArgs",
    "WhatIfArgs",
    "SensitivityArgs",
    "RoiAnalysisArgs",
    "ForecastArgs",
    "ParetoArgs",
    "SpcCheckArgs",
]
