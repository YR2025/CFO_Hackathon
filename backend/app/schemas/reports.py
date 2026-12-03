from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel

ReportType = Literal[
    "profit_and_loss",
    "revenue",
    "expenses",
    "cash_flow",
    "budget_variance",
]


class ReportLine(BaseModel):
    section: str
    label: str
    amount: str | None = None
    budget: str | None = None
    variance: str | None = None
    variance_pct: str | None = None
    notes: str | None = None


class ReportResponse(BaseModel):
    report_type: ReportType
    title: str
    company_id: uuid.UUID
    company_name: str
    is_demo: bool
    currency: str
    start_date: date
    end_date: date
    generated_at: datetime
    summary: dict[str, Any]
    lines: list[ReportLine]
    methodology_notes: list[str]
