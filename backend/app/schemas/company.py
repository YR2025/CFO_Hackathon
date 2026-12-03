from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CompanyCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    base_currency: str = Field(default="EGP", min_length=3, max_length=3)
    fiscal_year_start_month: int = Field(default=1, ge=1, le=12)
    industry: str | None = Field(default=None, max_length=120)
    country: str | None = Field(default="Egypt", max_length=80)
    tax_id: str | None = Field(default=None, max_length=80)

    @field_validator("base_currency")
    @classmethod
    def upper_currency(cls, v: str) -> str:
        return v.strip().upper()


class CompanyUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    base_currency: str | None = Field(default=None, min_length=3, max_length=3)
    fiscal_year_start_month: int | None = Field(default=None, ge=1, le=12)
    industry: str | None = Field(default=None, max_length=120)
    country: str | None = Field(default=None, max_length=80)
    tax_id: str | None = Field(default=None, max_length=80)

    @field_validator("base_currency")
    @classmethod
    def upper_currency(cls, v: str | None) -> str | None:
        return v.strip().upper() if v is not None else None


class CompanyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    base_currency: str
    fiscal_year_start_month: int
    industry: str | None = None
    country: str | None = None
    tax_id: str | None = None
    is_demo: bool
    role: str = "owner"
    created_at: datetime


class DepartmentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    code: str | None = Field(default=None, max_length=40)


class DepartmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    name: str
    code: str | None = None
    is_active: bool


class CategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    type: Literal["revenue", "expense"]
    classification: Literal["operating", "non_operating"] = "operating"
    code: str | None = Field(default=None, max_length=40)


class CategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    name: str
    type: str
    classification: str
    code: str | None = None
    is_active: bool


class BudgetLineCreate(BaseModel):
    department_id: uuid.UUID | None = None
    category_id: uuid.UUID | None = None
    line_type: Literal["revenue", "expense"]
    period_start: date
    period_end: date
    planned_amount: Decimal = Field(ge=Decimal("0"))
    notes: str | None = None


class BudgetLineResponse(BaseModel):
    id: uuid.UUID
    budget_id: uuid.UUID
    department_id: uuid.UUID | None = None
    department_name: str | None = None
    category_id: uuid.UUID | None = None
    category_name: str | None = None
    line_type: str
    period_start: date
    period_end: date
    planned_amount: str
    notes: str | None = None


class BudgetCreate(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    fiscal_year: int = Field(ge=2000, le=2100)
    period_type: Literal["monthly", "quarterly", "annual"] = "monthly"
    currency: str = Field(default="EGP", min_length=3, max_length=3)
    status: Literal["draft", "active", "archived"] = "active"
    lines: list[BudgetLineCreate] = Field(default_factory=list)

    @field_validator("currency")
    @classmethod
    def upper_currency(cls, v: str) -> str:
        return v.strip().upper()


class BudgetResponse(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    name: str
    fiscal_year: int
    period_type: str
    currency: str
    status: str
    line_count: int = 0
    total_revenue_budget: str = "0.00"
    total_expense_budget: str = "0.00"
    created_at: datetime
