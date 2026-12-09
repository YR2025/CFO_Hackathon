"""Calendar-aware period alignment and deterministic Phase A investigation planner."""
from __future__ import annotations

import calendar
from datetime import date, timedelta

from app.services.cfo_agent.contracts import (
    CFOAgentRunCreateRequest,
    PeriodWindow,
    PlanStep,
)


def _last_day_of_month(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


def compute_previous_period(period: PeriodWindow) -> PeriodWindow:
    """
    Calendar-aware previous period resolution (P1 spec):
    - Full calendar month (e.g., 2026-12-01..2026-12-31) -> full previous month (2026-11-01..2026-11-30).
    - Full calendar quarter (e.g., Q4 2026-10-01..2026-12-31) -> full previous quarter (2026-07-01..2026-09-30).
    - Custom window of N days -> immediately preceding window of exact length N days.
    """
    s, e = period.start_date, period.end_date

    # 1. Full calendar month
    if (
        s.year == e.year
        and s.month == e.month
        and s.day == 1
        and e.day == _last_day_of_month(e.year, e.month)
    ):
        prev_year = s.year if s.month > 1 else s.year - 1
        prev_month = s.month - 1 if s.month > 1 else 12
        return PeriodWindow(
            start_date=date(prev_year, prev_month, 1),
            end_date=date(prev_year, prev_month, _last_day_of_month(prev_year, prev_month)),
        )

    # 2. Full calendar quarter
    quarter_starts = {1: 3, 4: 6, 7: 9, 10: 12}
    if (
        s.year == e.year
        and s.day == 1
        and s.month in quarter_starts
        and e.month == quarter_starts[s.month]
        and e.day == _last_day_of_month(e.year, e.month)
    ):
        if s.month == 1:
            return PeriodWindow(start_date=date(s.year - 1, 10, 1), end_date=date(s.year - 1, 12, 31))
        prev_start_month = s.month - 3
        prev_end_month = s.month - 1
        return PeriodWindow(
            start_date=date(s.year, prev_start_month, 1),
            end_date=date(s.year, prev_end_month, _last_day_of_month(s.year, prev_end_month)),
        )

    # 3. Custom length window
    span_days = (e - s).days + 1
    prev_end = s - timedelta(days=1)
    prev_start = prev_end - timedelta(days=span_days - 1)
    return PeriodWindow(start_date=prev_start, end_date=prev_end)


def build_phase_a_plan(
    request: CFOAgentRunCreateRequest,
    previous_period: PeriodWindow,
) -> list[PlanStep]:
    """Create the bounded deterministic execution plan for the run."""
    steps: list[PlanStep] = [
        PlanStep(
            step_index=1,
            title="Executive Overview & Period Baseline",
            rationale=f"Inspect {request.currency} totals for {request.start_date}..{request.end_date}.",
        ),
        PlanStep(
            step_index=2,
            title="Period Comparison, Expense Mix, Budget Variance & Waterfall",
            rationale=(
                f"Compare {request.start_date}..{request.end_date} against "
                f"{previous_period.start_date}..{previous_period.end_date} and compute profit bridge."
            ),
        ),
    ]
    next_idx = 3
    if request.decision is not None:
        steps.append(
            PlanStep(
                step_index=next_idx,
                title=f"Simulate Decision ({request.decision.category} {request.decision.change_pct}%)",
                rationale="Compute deterministic direct profit impact and record assumptions.",
            )
        )
        next_idx += 1

    steps.append(
        PlanStep(
            step_index=next_idx,
            title="Bounded Autonomous Investigation & Findings Synthesis",
            rationale="Run bounded local-AI tool refinement (or deterministic fallback) and synthesize recommendations.",
        )
    )
    next_idx += 1

    steps.append(
        PlanStep(
            step_index=next_idx,
            title="Sequential Multi-Agent Boardroom & Pure-Code Evidence Verification",
            rationale="Run CFO -> Growth -> Risk -> Operations -> Moderator sequentially and verify every numerical claim.",
        )
    )
    return steps
