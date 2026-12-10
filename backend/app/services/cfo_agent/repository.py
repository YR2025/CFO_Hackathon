"""
SmartLedger Autonomous CFO Agent — SQLAlchemy Persistence Repository (Person 3).

Provides strictly tenant-scoped persistence for all 8 CFO Agent tables:
- Run creation, progress updates, cancellation, stale-run timeout handling, deletion
- Plan steps, tool calls, Boardroom agent messages & verifier audit events
- Findings (`evidence_payload` <-> `evidence_ids`), recommendations (`finding_index` -> FK)
- Approval creation and queries
- Financial Chat history
- Immutable audit logging via existing `DataManagementAuditLog`
"""
from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, delete, desc, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.attributes import flag_modified

from app.api.deps import TenantContext
from app.models.audit import DataManagementAuditLog
from app.models.base import utcnow
from app.models.cfo_agent import (
    CFOAgentAgentMessage,
    CFOAgentApproval,
    CFOAgentChatMessage,
    CFOAgentFinding,
    CFOAgentPlanStep,
    CFOAgentRecommendation,
    CFOAgentRun,
    CFOAgentToolCall,
)
from app.services.cfo_agent.contracts import (
    CONTRACT_VERSION,
    FORMULA_VERSION,
    CFOAgentRunCreateRequest,
    ChatResponse,
    PeriodWindow,
    RunResult,
)

logger = logging.getLogger("smartledger.cfo_agent.repository")

ACTIVE_RUN_STATUSES: tuple[str, ...] = ("queued", "running")
TERMINAL_RUN_STATUSES: tuple[str, ...] = ("completed", "failed", "cancelled")


class ActiveRunConflictError(RuntimeError):
    """Raised when a company already has a queued or running CFO Agent run."""


class ActiveRunDeletionError(RuntimeError):
    """Raised when attempting to delete a run that is still queued or running."""


class TerminalRunCancelError(RuntimeError):
    """Raised when attempting to cancel a run that has already completed or failed."""


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _parse_iso_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return _as_utc(value)
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return _as_utc(parsed)
        except ValueError:
            return None
    return None


def record_audit_log(
    db: Session,
    *,
    ctx: TenantContext,
    operation: str,
    details: dict[str, Any],
    status: str = "completed",
) -> DataManagementAuditLog:
    """Record an immutable audit entry in `data_management_audit_logs` (no secrets)."""
    entry = DataManagementAuditLog(
        company_id=ctx.company.id,
        company_name_snapshot=ctx.company.name,
        user_id=ctx.user.id,
        user_email_snapshot=ctx.user.email,
        operation=operation,
        status=status,
        details=details,
    )
    db.add(entry)
    return entry


def fail_stale_active_runs(
    db: Session,
    company_id: uuid.UUID,
    *,
    timeout_seconds: int,
    now: datetime | None = None,
) -> list[CFOAgentRun]:
    """
    Transition any queued/running runs for `company_id` older than `timeout_seconds`
    into `failed` with a sanitized timeout message (without modifying app lifespan).
    """
    current_time = _as_utc(now) or utcnow()
    cutoff = current_time - timedelta(seconds=max(1, int(timeout_seconds)))

    active_runs = list(
        db.scalars(
            select(CFOAgentRun).where(
                and_(
                    CFOAgentRun.company_id == company_id,
                    CFOAgentRun.status.in_(ACTIVE_RUN_STATUSES),
                )
            )
        ).all()
    )

    timed_out: list[CFOAgentRun] = []
    for run in active_runs:
        ref_time = _as_utc(run.started_at) or _as_utc(run.created_at)
        if ref_time is not None and ref_time < cutoff:
            msg = f"Run exceeded timeout limit of {timeout_seconds} seconds and was marked failed."
            run.status = "failed"
            run.error_message = msg
            run.completed_at = current_time
            if isinstance(run.result, dict):
                updated_result = dict(run.result)
                updated_result["status"] = "failed"
                updated_result["error_message"] = msg
                run.result = updated_result
                flag_modified(run, "result")
            timed_out.append(run)

    if timed_out:
        db.commit()
    return timed_out


def get_active_run(db: Session, company_id: uuid.UUID) -> CFOAgentRun | None:
    """Return the currently active (queued/running) run for a company, if any."""
    return db.scalars(
        select(CFOAgentRun).where(
            and_(
                CFOAgentRun.company_id == company_id,
                CFOAgentRun.status.in_(ACTIVE_RUN_STATUSES),
            )
        )
    ).first()


def create_run(
    db: Session,
    ctx: TenantContext,
    request: CFOAgentRunCreateRequest,
) -> CFOAgentRun:
    """
    Persist a new queued CFOAgentRun for `ctx.company.id` and log `cfo_agent_run_created`.
    Enforces the active-run partial unique index via `ActiveRunConflictError`.
    """
    decision_dict: dict[str, Any] | None = None
    if request.decision is not None:
        decision_dict = {
            "category": request.decision.category,
            "change_pct": str(request.decision.change_pct),
        }

    initial_result: dict[str, Any] = {
        "contract_version": CONTRACT_VERSION,
        "formula_version": FORMULA_VERSION,
        "status": "queued",
        "execution_mode": "deterministic_fallback",
        "model_name": None,
        "currency": request.currency,
        "period": {
            "start_date": request.start_date.isoformat(),
            "end_date": request.end_date.isoformat(),
        },
        "previous_period": None,
        "executive_summary": "",
        "steps": [],
        "tool_calls": [],
        "waterfall": [],
        "findings": [],
        "recommendations": [],
        "agents": [],
        "verifier_events": [],
        "memo": None,
        "insights": [],
        "warnings": [],
        "error_message": None,
        "elapsed_ms": 0,
    }

    run = CFOAgentRun(
        company_id=ctx.company.id,
        created_by_user_id=ctx.user.id,
        objective=request.objective,
        currency=request.currency,
        period_start=request.start_date,
        period_end=request.end_date,
        decision=decision_dict,
        status="queued",
        execution_mode="deterministic_fallback",
        step_count=0,
        tool_call_count=0,
        result=initial_result,
        cancel_requested=False,
    )
    db.add(run)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ActiveRunConflictError(
            "An active CFO Agent run is already queued or running for this company."
        ) from exc

    record_audit_log(
        db,
        ctx=ctx,
        operation="cfo_agent_run_created",
        details={
            "run_id": str(run.id),
            "currency": run.currency,
            "period_start": run.period_start.isoformat(),
            "period_end": run.period_end.isoformat(),
            "has_decision": decision_dict is not None,
        },
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ActiveRunConflictError(
            "An active CFO Agent run is already queued or running for this company."
        ) from exc

    db.refresh(run)
    return run


def get_run(
    db: Session,
    company_id: uuid.UUID,
    run_id: uuid.UUID,
    *,
    with_children: bool = True,
) -> CFOAgentRun | None:
    """Retrieve a single company-scoped run with optional eager-loaded child collections."""
    stmt = select(CFOAgentRun).where(
        and_(
            CFOAgentRun.id == run_id,
            CFOAgentRun.company_id == company_id,
        )
    )
    if with_children:
        stmt = stmt.options(
            selectinload(CFOAgentRun.plan_steps),
            selectinload(CFOAgentRun.tool_calls),
            selectinload(CFOAgentRun.agent_messages),
            selectinload(CFOAgentRun.findings),
            selectinload(CFOAgentRun.recommendations).selectinload(CFOAgentRecommendation.approval),
            selectinload(CFOAgentRun.approvals).selectinload(CFOAgentApproval.recommendation),
        )
    return db.scalars(stmt).first()


def list_runs(
    db: Session,
    company_id: uuid.UUID,
    *,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[CFOAgentRun], int]:
    """Return paginated company run history ordered newest first."""
    base_filter = CFOAgentRun.company_id == company_id
    total = int(
        db.scalar(select(func.count(CFOAgentRun.id)).where(base_filter)) or 0
    )
    offset = max(0, (page - 1) * page_size)
    rows = list(
        db.scalars(
            select(CFOAgentRun)
            .where(base_filter)
            .order_by(desc(CFOAgentRun.created_at), desc(CFOAgentRun.id))
            .offset(offset)
            .limit(page_size)
        ).all()
    )
    return rows, total


def is_cancel_requested(
    db: Session,
    company_id: uuid.UUID,
    run_id: uuid.UUID,
) -> bool:
    """Read live `cancel_requested` flag directly from DB for `should_cancel` callback."""
    db.expire_all()
    val = db.scalar(
        select(CFOAgentRun.cancel_requested).where(
            and_(
                CFOAgentRun.id == run_id,
                CFOAgentRun.company_id == company_id,
            )
        )
    )
    return bool(val)


def request_cancel_run(
    db: Session,
    company_id: uuid.UUID,
    run_id: uuid.UUID,
) -> CFOAgentRun | None:
    """
    Request cancellation on a company-owned run:
    - `queued`: transitions immediately to `cancelled` (releasing active-run lock).
    - `running`: sets `cancel_requested=True` so P1 `should_cancel()` stops cleanly.
    - `cancelled`: idempotent return.
    - `completed`/`failed`: raises `TerminalRunCancelError`.
    """
    run = get_run(db, company_id, run_id, with_children=False)
    if run is None:
        return None
    if run.status in ("completed", "failed"):
        raise TerminalRunCancelError(
            f"Cannot cancel run in terminal status '{run.status}'."
        )
    if run.status == "cancelled":
        return run

    run.cancel_requested = True
    if run.status == "queued":
        now = utcnow()
        run.status = "cancelled"
        run.completed_at = now
        if isinstance(run.result, dict):
            updated = dict(run.result)
            updated["status"] = "cancelled"
            warnings = list(updated.get("warnings") or [])
            msg = "Run cancelled before execution started."
            if msg not in warnings:
                warnings.append(msg)
            updated["warnings"] = warnings
            run.result = updated
            flag_modified(run, "result")
        run.warning_message = "Run cancelled before execution started."
    db.commit()
    db.refresh(run)
    return run


def mark_run_cancelled(
    db: Session,
    company_id: uuid.UUID,
    run_id: uuid.UUID,
    *,
    reason: str = "Run cancelled upon user request.",
) -> CFOAgentRun | None:
    """Transition a run cleanly to `cancelled` and persist cancellation warning."""
    run = get_run(db, company_id, run_id, with_children=False)
    if run is None:
        return None
    now = utcnow()
    run.status = "cancelled"
    run.cancel_requested = True
    run.completed_at = run.completed_at or now
    run.warning_message = reason
    if isinstance(run.result, dict):
        updated = dict(run.result)
        updated["status"] = "cancelled"
        warnings = list(updated.get("warnings") or [])
        if reason not in warnings:
            warnings.append(reason)
        updated["warnings"] = warnings
        run.result = updated
        flag_modified(run, "result")
    db.commit()
    db.refresh(run)
    return run


def mark_run_running(
    db: Session,
    company_id: uuid.UUID,
    run_id: uuid.UUID,
) -> CFOAgentRun | None:
    """Transition a queued run to running before invoking the runtime."""
    run = get_run(db, company_id, run_id, with_children=False)
    if run is None:
        return None
    if run.status == "queued":
        now = utcnow()
        run.status = "running"
        run.started_at = run.started_at or now
        if isinstance(run.result, dict):
            updated = dict(run.result)
            updated["status"] = "running"
            run.result = updated
            flag_modified(run, "result")
        db.commit()
        db.refresh(run)
    return run


def apply_progress_event(
    db: Session,
    company_id: uuid.UUID,
    run_id: uuid.UUID,
    event: dict[str, Any],
) -> None:
    """
    Persist incremental progress emitted by P1 `run_agent(..., on_progress=...)`
    into `cfo_agent_runs`, `cfo_agent_plan_steps`, and `cfo_agent_tool_calls`
    so frontend polling sees live execution state.
    """
    run = get_run(db, company_id, run_id, with_children=False)
    if run is None:
        return

    event_type = str(event.get("event_type") or "")
    event_ts = _parse_iso_datetime(event.get("timestamp")) or utcnow()
    result_snapshot: dict[str, Any] = dict(run.result) if isinstance(run.result, dict) else {}

    if event_type == "run_started":
        run.status = "running"
        run.started_at = run.started_at or event_ts
        result_snapshot["status"] = "running"

    elif event_type in ("step_started", "step_completed", "step_failed"):
        step_index = int(event.get("step_index") or 0)
        step_title = str(event.get("step_title") or f"Step {step_index}")
        step_status = str(
            event.get("step_status")
            or (
                "running"
                if event_type == "step_started"
                else ("completed" if event_type == "step_completed" else "failed")
            )
        )
        rationale = str(event.get("message") or "") or None

        step_row = db.scalars(
            select(CFOAgentPlanStep).where(
                and_(
                    CFOAgentPlanStep.company_id == company_id,
                    CFOAgentPlanStep.run_id == run_id,
                    CFOAgentPlanStep.step_index == step_index,
                )
            )
        ).first()

        if step_row is None:
            step_row = CFOAgentPlanStep(
                company_id=company_id,
                run_id=run_id,
                step_index=step_index,
                title=step_title[:255],
                status=step_status,
                rationale=rationale,
                started_at=event_ts if step_status == "running" else None,
                completed_at=event_ts if step_status in ("completed", "failed", "skipped") else None,
            )
            db.add(step_row)
        else:
            step_row.title = step_title[:255]
            step_row.status = step_status
            if rationale:
                step_row.rationale = rationale
            if step_status == "running" and step_row.started_at is None:
                step_row.started_at = event_ts
            if step_status in ("completed", "failed", "skipped"):
                step_row.completed_at = event_ts

        db.flush()
        all_steps = list(
            db.scalars(
                select(CFOAgentPlanStep)
                .where(
                    and_(
                        CFOAgentPlanStep.company_id == company_id,
                        CFOAgentPlanStep.run_id == run_id,
                    )
                )
                .order_by(CFOAgentPlanStep.step_index)
            ).all()
        )
        run.step_count = len(all_steps)
        result_snapshot["steps"] = [
            {
                "step_index": s.step_index,
                "title": s.title,
                "status": s.status,
                "rationale": s.rationale,
                "started_at": s.started_at.isoformat() if s.started_at else None,
                "completed_at": s.completed_at.isoformat() if s.completed_at else None,
            }
            for s in all_steps
        ]

    elif event_type == "tool_called":
        tc = event.get("tool_call")
        if isinstance(tc, dict) and tc.get("evidence_id"):
            evidence_id = str(tc["evidence_id"])
            existing_tc = db.scalars(
                select(CFOAgentToolCall).where(
                    and_(
                        CFOAgentToolCall.company_id == company_id,
                        CFOAgentToolCall.run_id == run_id,
                        CFOAgentToolCall.evidence_id == evidence_id,
                    )
                )
            ).first()
            if existing_tc is None:
                tc_row = CFOAgentToolCall(
                    company_id=company_id,
                    run_id=run_id,
                    step_index=int(tc.get("step_index") or event.get("step_index") or 0),
                    evidence_id=evidence_id,
                    tool_name=str(tc.get("tool_name") or ""),
                    input_payload=dict(tc.get("input_payload") or {}),
                    output_summary=str(tc.get("output_summary") or ""),
                    output_payload=dict(tc.get("output_payload") or {}),
                    ok=bool(tc.get("ok", True)),
                    error_code=tc.get("error_code"),
                    error_message=tc.get("error_message"),
                    elapsed_ms=int(tc.get("elapsed_ms") or 0),
                    evidence_items=list(tc.get("evidence") or []),
                    warnings=list(tc.get("warnings") or []),
                )
                db.add(tc_row)
            else:
                existing_tc.output_summary = str(tc.get("output_summary") or "")
                existing_tc.output_payload = dict(tc.get("output_payload") or {})
                existing_tc.ok = bool(tc.get("ok", True))
                existing_tc.error_code = tc.get("error_code")
                existing_tc.error_message = tc.get("error_message")
                existing_tc.elapsed_ms = int(tc.get("elapsed_ms") or 0)
                existing_tc.evidence_items = list(tc.get("evidence") or [])
                existing_tc.warnings = list(tc.get("warnings") or [])

            db.flush()
            existing_list = list(result_snapshot.get("tool_calls") or [])
            replaced = False
            for idx, item in enumerate(existing_list):
                if isinstance(item, dict) and item.get("evidence_id") == evidence_id:
                    existing_list[idx] = tc
                    replaced = True
                    break
            if not replaced:
                existing_list.append(tc)
            result_snapshot["tool_calls"] = existing_list
            run.tool_call_count = len(existing_list)

    elif event_type == "run_cancelled":
        run.status = "cancelled"
        run.cancel_requested = True
        run.completed_at = run.completed_at or event_ts
        result_snapshot["status"] = "cancelled"

    elif event_type == "run_failed":
        run.status = "failed"
        run.error_message = str(event.get("message") or run.error_message or "Run failed.")[:500]
        run.completed_at = run.completed_at or event_ts
        result_snapshot["status"] = "failed"
        result_snapshot["error_message"] = run.error_message

    elif event_type in ("boardroom_update", "verifier_event"):
        msg = str(event.get("message") or "").strip()
        if msg:
            notes = list(result_snapshot.get("warnings") or [])
            if event_type == "verifier_event" and msg not in notes:
                notes.append(msg)
                result_snapshot["warnings"] = notes

    run.result = result_snapshot
    flag_modified(run, "result")
    db.commit()


def persist_run_result(
    db: Session,
    company_id: uuid.UUID,
    run_id: uuid.UUID,
    run_result: RunResult,
) -> CFOAgentRun | None:
    """
    Persist final `RunResult` into `cfo_agent_runs` and all normalized child tables:
    `plan_steps`, `tool_calls`, `agent_messages`, `findings`, `recommendations`, `approvals`.
    Preserves `output_payload`, `warnings`, `evidence_ids`, and `finding_index -> finding_id` FK.
    """
    run = get_run(db, company_id, run_id, with_children=False)
    if run is None:
        return None

    now = utcnow()
    serialized = run_result.model_dump(mode="json")

    run.status = run_result.status
    run.execution_mode = run_result.execution_mode
    run.model_name = run_result.model_name
    run.step_count = len(run_result.steps)
    run.tool_call_count = len(run_result.tool_calls)
    run.executive_summary = run_result.executive_summary
    run.result = serialized
    flag_modified(run, "result")
    run.error_message = run_result.error_message
    run.warning_message = "; ".join(run_result.warnings) if run_result.warnings else None
    run.started_at = run.started_at or now
    run.completed_at = now

    # Clear incremental progress child rows before writing authoritative final rows
    db.execute(delete(CFOAgentApproval).where(CFOAgentApproval.run_id == run_id))
    db.execute(delete(CFOAgentRecommendation).where(CFOAgentRecommendation.run_id == run_id))
    db.execute(delete(CFOAgentFinding).where(CFOAgentFinding.run_id == run_id))
    db.execute(delete(CFOAgentAgentMessage).where(CFOAgentAgentMessage.run_id == run_id))
    db.execute(delete(CFOAgentToolCall).where(CFOAgentToolCall.run_id == run_id))
    db.execute(delete(CFOAgentPlanStep).where(CFOAgentPlanStep.run_id == run_id))
    db.flush()

    # 1. Plan steps
    for step in run_result.steps:
        db.add(
            CFOAgentPlanStep(
                company_id=company_id,
                run_id=run_id,
                step_index=step.step_index,
                title=step.title[:255],
                status=step.status,
                rationale=step.rationale,
                started_at=_as_utc(step.started_at),
                completed_at=_as_utc(step.completed_at),
            )
        )

    # 2. Tool calls (preserve output_payload, evidence, and warnings intact)
    tool_calls_by_eid: dict[str, dict[str, Any]] = {}
    for tc in run_result.tool_calls:
        tc_dump = tc.model_dump(mode="json")
        tool_calls_by_eid[tc.evidence_id] = tc_dump
        db.add(
            CFOAgentToolCall(
                company_id=company_id,
                run_id=run_id,
                step_index=tc.step_index,
                evidence_id=tc.evidence_id,
                tool_name=tc.tool_name,
                input_payload=tc_dump.get("input_payload") or {},
                output_summary=tc.output_summary,
                output_payload=tc_dump.get("output_payload") or {},
                ok=tc.ok,
                error_code=tc.error_code,
                error_message=tc.error_message,
                elapsed_ms=tc.elapsed_ms,
                evidence_items=tc_dump.get("evidence") or [],
                warnings=list(tc.warnings),
            )
        )

    # 3. Boardroom agent messages & verifier events
    remaining_verifier_events = list(run_result.verifier_events)
    for claim in run_result.agents:
        matched_ve = None
        for idx, ve in enumerate(remaining_verifier_events):
            if ve.role == claim.role:
                matched_ve = remaining_verifier_events.pop(idx)
                break
        db.add(
            CFOAgentAgentMessage(
                company_id=company_id,
                run_id=run_id,
                role=claim.role,
                round_no=claim.round,
                decision=claim.decision,
                stance=claim.stance,
                claim=claim.claim,
                confidence=Decimal(str(round(claim.confidence, 4))),
                objection_to_me=claim.objection_to_me,
                evidence_ids=list(claim.evidence_ids),
                accepted=claim.accepted,
                original_text=matched_ve.original_text if matched_ve else None,
                rejection_errors=list(matched_ve.errors) if matched_ve else None,
                replaced_text=matched_ve.replaced_with if matched_ve else None,
            )
        )

    for ve in remaining_verifier_events:
        db.add(
            CFOAgentAgentMessage(
                company_id=company_id,
                run_id=run_id,
                role=ve.role[:32],
                round_no=1,
                decision="verifier_audit",
                stance="caution",
                claim=ve.replaced_with,
                confidence=Decimal("0.0000"),
                objection_to_me="",
                evidence_ids=[],
                accepted=False,
                original_text=ve.original_text,
                rejection_errors=list(ve.errors),
                replaced_text=ve.replaced_with,
            )
        )

    # 4. Findings (store {"evidence_ids": [...], "items": [...]} per Conflict #3)
    persisted_findings: list[CFOAgentFinding] = []
    for finding in run_result.findings:
        evidence_items_payload = [
            {
                "evidence_id": eid,
                "tool_name": tool_calls_by_eid[eid]["tool_name"],
                "summary": tool_calls_by_eid[eid]["output_summary"],
            }
            for eid in finding.evidence_ids
            if eid in tool_calls_by_eid
        ]
        f_row = CFOAgentFinding(
            company_id=company_id,
            run_id=run_id,
            severity=finding.severity,
            category=finding.category[:120],
            title=finding.title[:300],
            detail=finding.detail,
            currency=finding.currency,
            period_start=finding.period_start,
            period_end=finding.period_end,
            evidence_payload={
                "evidence_ids": list(finding.evidence_ids),
                "items": evidence_items_payload,
            },
        )
        db.add(f_row)
        persisted_findings.append(f_row)

    db.flush()

    # 5. Recommendations (map finding_index -> persisted CFOAgentFinding.id) & Approvals
    for rec in run_result.recommendations:
        linked_finding_id: uuid.UUID | None = None
        if rec.finding_index is not None and 0 <= rec.finding_index < len(persisted_findings):
            linked_finding_id = persisted_findings[rec.finding_index].id

        rec_row = CFOAgentRecommendation(
            company_id=company_id,
            run_id=run_id,
            finding_id=linked_finding_id,
            priority=rec.priority,
            action_type=rec.action_type[:80],
            title=rec.title[:300],
            rationale=rec.rationale,
            requires_approval=rec.requires_approval,
            proposed_payload=dict(rec.proposed_payload or {}),
            status="pending_approval" if rec.requires_approval else "proposed",
        )
        db.add(rec_row)
        db.flush()

        if rec.requires_approval:
            db.add(
                CFOAgentApproval(
                    company_id=company_id,
                    run_id=run_id,
                    recommendation_id=rec_row.id,
                    status="pending",
                    requested_by_user_id=run.created_by_user_id,
                )
            )

    db.commit()
    return get_run(db, company_id, run_id, with_children=True)


def mark_run_failed(
    db: Session,
    company_id: uuid.UUID,
    run_id: uuid.UUID,
    *,
    error_message: str,
) -> CFOAgentRun | None:
    """Safely transition a run to `failed` on unexpected runtime exceptions."""
    run = get_run(db, company_id, run_id, with_children=False)
    if run is None:
        return None
    sanitized = (error_message or "CFO Agent run failed unexpectedly.").strip()[:500]
    now = utcnow()
    run.status = "failed"
    run.error_message = sanitized
    run.completed_at = now
    if isinstance(run.result, dict):
        updated = dict(run.result)
        updated["status"] = "failed"
        updated["error_message"] = sanitized
        run.result = updated
        flag_modified(run, "result")
    db.commit()
    db.refresh(run)
    return run


def delete_run(
    db: Session,
    company_id: uuid.UUID,
    run_id: uuid.UUID,
) -> bool:
    """
    Safely delete a company-owned run and cascade child tables.
    Raises `ActiveRunDeletionError` if the run is still `queued` or `running`.
    Returns `False` if the run does not exist for `company_id`.
    """
    run = get_run(db, company_id, run_id, with_children=False)
    if run is None:
        return False
    if run.status in ACTIVE_RUN_STATUSES:
        raise ActiveRunDeletionError(
            "Cannot delete an active run while it is queued or running. Cancel it first."
        )
    db.delete(run)
    db.commit()
    return True


def get_evidence_for_run(
    db: Session,
    company_id: uuid.UUID,
    run_id: uuid.UUID,
    evidence_id: str,
) -> CFOAgentToolCall | None:
    """Retrieve a single company-scoped evidence tool call record (`E1..En`)."""
    normalized_eid = evidence_id.strip().upper()
    return db.scalars(
        select(CFOAgentToolCall).where(
            and_(
                CFOAgentToolCall.company_id == company_id,
                CFOAgentToolCall.run_id == run_id,
                CFOAgentToolCall.evidence_id == normalized_eid,
            )
        )
    ).first()


def list_approvals(
    db: Session,
    company_id: uuid.UUID,
    *,
    status_filter: str | None = None,
    run_id: uuid.UUID | None = None,
    page: int = 1,
    page_size: int = 50,
) -> tuple[list[CFOAgentApproval], int]:
    """List company-scoped approvals with optional status/run filters and eager-loaded recommendation."""
    conditions = [CFOAgentApproval.company_id == company_id]
    if status_filter:
        conditions.append(CFOAgentApproval.status == status_filter)
    if run_id is not None:
        conditions.append(CFOAgentApproval.run_id == run_id)

    where_clause = and_(*conditions)
    total = int(db.scalar(select(func.count(CFOAgentApproval.id)).where(where_clause)) or 0)
    offset = max(0, (page - 1) * page_size)
    rows = list(
        db.scalars(
            select(CFOAgentApproval)
            .where(where_clause)
            .options(selectinload(CFOAgentApproval.recommendation))
            .order_by(desc(CFOAgentApproval.created_at), desc(CFOAgentApproval.id))
            .offset(offset)
            .limit(page_size)
        ).all()
    )
    return rows, total


def get_approval(
    db: Session,
    company_id: uuid.UUID,
    approval_id: uuid.UUID,
) -> CFOAgentApproval | None:
    """Retrieve a single company-scoped approval record with its recommendation."""
    return db.scalars(
        select(CFOAgentApproval)
        .where(
            and_(
                CFOAgentApproval.id == approval_id,
                CFOAgentApproval.company_id == company_id,
            )
        )
        .options(
            selectinload(CFOAgentApproval.recommendation),
            selectinload(CFOAgentApproval.run),
        )
    ).first()


def create_chat_message(
    db: Session,
    ctx: TenantContext,
    *,
    question: str,
    period: PeriodWindow,
    currency: str,
    response: ChatResponse,
) -> CFOAgentChatMessage:
    """Persist a Financial Chat Q&A turn scoped to `ctx.company.id`."""
    row = CFOAgentChatMessage(
        company_id=ctx.company.id,
        user_id=ctx.user.id,
        question=question,
        question_type=response.question_type,
        answer=response.answer,
        evidence_ids=list(response.evidence_ids),
        abstained=response.abstained,
        missing=list(response.missing),
        currency=currency,
        period_start=period.start_date,
        period_end=period.end_date,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def list_chat_history(
    db: Session,
    company_id: uuid.UUID,
    *,
    page: int = 1,
    page_size: int = 50,
) -> tuple[list[CFOAgentChatMessage], int]:
    """Return paginated company chat history ordered newest first."""
    base_filter = CFOAgentChatMessage.company_id == company_id
    total = int(
        db.scalar(select(func.count(CFOAgentChatMessage.id)).where(base_filter)) or 0
    )
    offset = max(0, (page - 1) * page_size)
    rows = list(
        db.scalars(
            select(CFOAgentChatMessage)
            .where(base_filter)
            .order_by(desc(CFOAgentChatMessage.created_at), desc(CFOAgentChatMessage.id))
            .offset(offset)
            .limit(page_size)
        ).all()
    )
    return rows, total
