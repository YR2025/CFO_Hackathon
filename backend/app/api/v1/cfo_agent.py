"""
SmartLedger Autonomous CFO Agent — Canonical REST API Router (Person 3).

Canonical endpoints under `/api/v1/cfo-agent`:
1.  GET    /tools
2.  POST   /runs
3.  GET    /runs
4.  GET    /runs/{run_id}
5.  POST   /runs/{run_id}/cancel
6.  DELETE /runs/{run_id}
7.  GET    /runs/{run_id}/evidence/{evidence_id}
8.  POST   /chat
9.  GET    /chat/history
10. POST   /scenarios/{type}
11. GET    /insights
12. GET    /approvals
13. POST   /approvals/{approval_id}/decision
"""
from __future__ import annotations

import calendar
import logging
import uuid
from datetime import date
from typing import Any, Callable, Literal

from fastapi import APIRouter, BackgroundTasks, Body, Depends, HTTPException, Query, Response, status
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.api.deps import TenantContext, get_tenant_context, require_admin_role, require_write_role
from app.core.config import get_settings
from app.core.database import SessionLocal, get_db
from app.models.cfo_agent import CFOAgentApproval, CFOAgentRun
from app.models.company import Company, CompanyMembership, User
from app.schemas.cfo_agent import (
    CFOAgentApprovalDecisionRequest,
    CFOAgentApprovalItem,
    CFOAgentApprovalListResponse,
    CFOAgentChatHistoryItem,
    CFOAgentChatHistoryResponse,
    CFOAgentChatRequest,
    CFOAgentEvidenceDetailResponse,
    CFOAgentInsightsResponse,
    CFOAgentRecommendationDetail,
    CFOAgentRunDetail,
    CFOAgentRunListResponse,
    CFOAgentRunSummary,
    CFOAgentToolDescriptor,
)
from app.services.cfo_agent import (
    answer_chat,
    approval_service,
    build_insights,
    repository as repo,
    run_agent,
)
from app.services.cfo_agent.contracts import (
    CONTRACT_VERSION,
    FORMULA_VERSION,
    SCENARIO_TOOL_ALIASES,
    AgentClaim,
    Assumption,
    CFOAgentRunCreateRequest,
    ChatResponse,
    Fact,
    Finding,
    Memo,
    PeriodWindow,
    PlanStep,
    ToolCallRecord,
    ToolEvidence,
    ToolResult,
    VerifierEvent,
    WaterfallItem,
)
from app.services.cfo_agent.tool_registry import get_tool_registry, resolve_scenario_tool_name
from app.services.data_management import get_running_jobs_for_company

logger = logging.getLogger("smartledger.cfo_agent.api")

router = APIRouter(prefix="/cfo-agent", tags=["CFO Agent"])

# In-memory per-user chat concurrency guard (v1.2 BE-13 / SEC-12)
_ACTIVE_CHAT_USERS: set[uuid.UUID] = set()

# Session factory hook (overridable cleanly in isolated tests while defaulting to fresh SessionLocal)
_background_session_factory: Callable[[], Session] = SessionLocal


def get_background_session_factory() -> Callable[[], Session]:
    return _background_session_factory


def _rebuild_tenant_context(
    db: Session,
    *,
    company_id: uuid.UUID,
    user_id: uuid.UUID,
) -> TenantContext:
    """Safely reload User, Company, and CompanyMembership inside a fresh background Session."""
    user = db.get(User, user_id)
    company = db.get(Company, company_id)
    membership = db.scalars(
        select(CompanyMembership).where(
            and_(
                CompanyMembership.company_id == company_id,
                CompanyMembership.user_id == user_id,
            )
        )
    ).first()
    if user is None or company is None or membership is None:
        raise RuntimeError("Unable to reconstruct authenticated TenantContext for background run.")
    return TenantContext(user=user, company=company, membership=membership)


def _execute_run_in_background(
    *,
    run_id: uuid.UUID,
    company_id: uuid.UUID,
    user_id: uuid.UUID,
    request_payload: dict[str, Any],
) -> None:
    """
    Execute a CFO Agent run via real P1 `run_agent(...)` inside FastAPI BackgroundTasks
    using a fresh `SessionLocal()`. Never reuses the request-scoped SQLAlchemy Session.
    """
    session_factory = get_background_session_factory()
    bg_db = session_factory()
    try:
        ctx = _rebuild_tenant_context(bg_db, company_id=company_id, user_id=user_id)
        run_request = CFOAgentRunCreateRequest.model_validate(request_payload)

        # Recheck execution boundaries before launching P1 runtime
        existing_run = repo.get_run(bg_db, company_id, run_id, with_children=False)
        if existing_run is None:
            return
        if existing_run.status == "cancelled" or existing_run.cancel_requested:
            if existing_run.status != "cancelled":
                repo.mark_run_cancelled(
                    bg_db,
                    company_id,
                    run_id,
                    reason="Run cancelled before execution started.",
                )
            return

        import_reasons = get_running_jobs_for_company(bg_db, company_id)
        if import_reasons:
            repo.mark_run_failed(
                bg_db,
                company_id,
                run_id,
                error_message="Aborted before execution because a data import or synchronization is active.",
            )
            return

        repo.mark_run_running(bg_db, company_id, run_id)

        def _on_progress(event: dict[str, Any]) -> None:
            try:
                repo.apply_progress_event(bg_db, company_id, run_id, event)
            except Exception:
                bg_db.rollback()
                logger.exception("Failed to persist progress event for run_id=%s", run_id)

        def _should_cancel() -> bool:
            return repo.is_cancel_requested(bg_db, company_id, run_id)

        result = run_agent(
            bg_db,
            ctx,
            run_request,
            on_progress=_on_progress,
            should_cancel=_should_cancel,
        )
        repo.persist_run_result(bg_db, company_id, run_id, result)
    except Exception:
        bg_db.rollback()
        logger.exception("CFO Agent background run failed for run_id=%s company_id=%s", run_id, company_id)
        try:
            repo.mark_run_failed(
                bg_db,
                company_id,
                run_id,
                error_message="CFO Agent execution failed unexpectedly. Check server logs for diagnostics.",
            )
        except Exception:
            bg_db.rollback()
            logger.exception("Failed to mark run_id=%s as failed after background error", run_id)
    except BaseException:
        bg_db.rollback()
        try:
            repo.mark_run_failed(
                bg_db,
                company_id,
                run_id,
                error_message="CFO Agent execution was interrupted during server shutdown.",
            )
        except Exception:
            bg_db.rollback()
        raise
    finally:
        bg_db.close()


def _serialize_approval(row: CFOAgentApproval) -> CFOAgentApprovalItem:
    rec = row.recommendation
    return CFOAgentApprovalItem(
        id=row.id,
        run_id=row.run_id,
        recommendation_id=row.recommendation_id,
        action_type=rec.action_type if rec is not None else "",
        title=rec.title if rec is not None else "",
        rationale=rec.rationale if rec is not None else "",
        priority=rec.priority if rec is not None else "medium",
        status=row.status,  # type: ignore[arg-type]
        proposed_payload=dict(rec.proposed_payload or {}) if rec is not None else {},
        requested_by_user_id=row.requested_by_user_id,
        decided_by_user_id=row.decided_by_user_id,
        decision_note=row.decision_note,
        decided_at=row.decided_at,
        executed_at=row.executed_at,
        execution_result=row.execution_result,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _serialize_run_summary(run: CFOAgentRun) -> CFOAgentRunSummary:
    return CFOAgentRunSummary(
        id=run.id,
        company_id=run.company_id,
        created_by_user_id=run.created_by_user_id,
        objective=run.objective,
        currency=run.currency,
        period_start=run.period_start,
        period_end=run.period_end,
        decision=run.decision,
        status=run.status,  # type: ignore[arg-type]
        execution_mode=run.execution_mode,  # type: ignore[arg-type]
        model_name=run.model_name,
        step_count=run.step_count,
        tool_call_count=run.tool_call_count,
        executive_summary=run.executive_summary,
        error_message=run.error_message,
        warning_message=run.warning_message,
        cancel_requested=run.cancel_requested,
        started_at=run.started_at,
        completed_at=run.completed_at,
        created_at=run.created_at,
        updated_at=run.updated_at,
    )


def _serialize_run_detail(run: CFOAgentRun) -> CFOAgentRunDetail:
    raw_result = run.result if isinstance(run.result, dict) else {}

    period = PeriodWindow(start_date=run.period_start, end_date=run.period_end)
    prev_period_raw = raw_result.get("previous_period")
    previous_period = (
        PeriodWindow.model_validate(prev_period_raw)
        if isinstance(prev_period_raw, dict)
        else None
    )

    if run.plan_steps:
        steps = [
            PlanStep(
                step_index=s.step_index,
                title=s.title,
                status=s.status,  # type: ignore[arg-type]
                rationale=s.rationale,
                started_at=s.started_at,
                completed_at=s.completed_at,
            )
            for s in run.plan_steps
        ]
    else:
        steps = [PlanStep.model_validate(s) for s in (raw_result.get("steps") or [])]

    if run.tool_calls:
        tool_calls = [
            ToolCallRecord(
                evidence_id=tc.evidence_id,
                step_index=tc.step_index,
                tool_name=tc.tool_name,
                input_payload=dict(tc.input_payload or {}),
                output_summary=tc.output_summary,
                output_payload=dict(tc.output_payload or {}),
                ok=tc.ok,
                error_code=tc.error_code,
                error_message=tc.error_message,
                elapsed_ms=tc.elapsed_ms,
                evidence=list(tc.evidence_items or []),
                warnings=list(tc.warnings or []),
            )
            for tc in run.tool_calls
        ]
    else:
        tool_calls = [ToolCallRecord.model_validate(tc) for tc in (raw_result.get("tool_calls") or [])]

    if run.findings:
        findings = [
            Finding(
                severity=f.severity,  # type: ignore[arg-type]
                category=f.category,
                title=f.title,
                detail=f.detail,
                currency=f.currency,
                period_start=f.period_start,
                period_end=f.period_end,
                evidence_ids=list((f.evidence_payload or {}).get("evidence_ids") or []),
            )
            for f in run.findings
        ]
    else:
        findings = [Finding.model_validate(f) for f in (raw_result.get("findings") or [])]

    finding_index_by_id = {f.id: idx for idx, f in enumerate(run.findings)}
    if run.recommendations:
        recommendations = [
            CFOAgentRecommendationDetail(
                id=r.id,
                finding_id=r.finding_id,
                finding_index=finding_index_by_id.get(r.finding_id) if r.finding_id else None,
                priority=r.priority,  # type: ignore[arg-type]
                action_type=r.action_type,
                title=r.title,
                rationale=r.rationale,
                requires_approval=r.requires_approval,
                proposed_payload=dict(r.proposed_payload or {}),
                status=r.status,  # type: ignore[arg-type]
                approval_id=r.approval.id if r.approval is not None else None,
            )
            for r in run.recommendations
        ]
    else:
        recommendations = [
            CFOAgentRecommendationDetail.model_validate(r)
            for r in (raw_result.get("recommendations") or [])
        ]

    approvals = [_serialize_approval(a) for a in run.approvals]

    raw_agents_by_key: dict[tuple[str, int], dict[str, Any]] = {}
    for ra in raw_result.get("agents") or []:
        if isinstance(ra, dict) and ra.get("role"):
            raw_agents_by_key[(str(ra["role"]), int(ra.get("round") or 1))] = ra

    if run.agent_messages:
        agents = []
        for m in run.agent_messages:
            if m.role not in ("cfo", "growth", "risk", "operations") or m.decision == "verifier_audit":
                continue
            extra = raw_agents_by_key.get((m.role, m.round_no), {})
            agents.append(
                AgentClaim(
                    role=m.role,  # type: ignore[arg-type]
                    decision=m.decision,
                    round=m.round_no,
                    stance=m.stance,  # type: ignore[arg-type]
                    claim=m.claim,
                    claim_rendered=extra.get("claim_rendered"),
                    fact_keys=list(extra.get("fact_keys") or []),
                    responds_to=extra.get("responds_to"),
                    confidence=float(m.confidence),
                    objection_to_me=m.objection_to_me,
                    evidence_ids=list(m.evidence_ids or []),
                    accepted=m.accepted,
                )
            )
    else:
        agents = [AgentClaim.model_validate(a) for a in (raw_result.get("agents") or [])]

    verifier_events = [VerifierEvent.model_validate(v) for v in (raw_result.get("verifier_events") or [])]
    if not verifier_events and run.agent_messages:
        verifier_events = [
            VerifierEvent(
                role=m.role,
                original_text=m.original_text,
                errors=list(m.rejection_errors or []),
                replaced_with=m.replaced_text or m.claim,
            )
            for m in run.agent_messages
            if m.original_text is not None
        ]

    waterfall = [WaterfallItem.model_validate(w) for w in (raw_result.get("waterfall") or [])]
    facts = [Fact.model_validate(f) for f in (raw_result.get("facts") or [])]
    assumptions = [Assumption.model_validate(a) for a in (raw_result.get("assumptions") or [])]
    memo_raw = raw_result.get("memo")
    memo = Memo.model_validate(memo_raw) if isinstance(memo_raw, dict) else None
    insights = [Finding.model_validate(i) for i in (raw_result.get("insights") or [])]
    warnings = list(raw_result.get("warnings") or [])

    return CFOAgentRunDetail(
        **_serialize_run_summary(run).model_dump(),
        contract_version=str(raw_result.get("contract_version") or CONTRACT_VERSION),
        formula_version=str(raw_result.get("formula_version") or FORMULA_VERSION),
        fallback_reason=raw_result.get("fallback_reason"),
        period=period,
        previous_period=previous_period,
        steps=steps,
        tool_calls=tool_calls,
        facts=facts,
        assumptions=assumptions,
        waterfall=waterfall,
        findings=findings,
        recommendations=recommendations,
        approvals=approvals,
        agents=agents,
        verifier_events=verifier_events,
        memo=memo,
        insights=insights,
        warnings=warnings,
        elapsed_ms=int(raw_result.get("elapsed_ms") or 0),
        result=raw_result or None,
    )


@router.get("/tools", response_model=list[CFOAgentToolDescriptor])
def list_registered_tools(
    _ctx: TenantContext = Depends(get_tenant_context),
):
    """Return all 21 registered canonical tools and their Pydantic JSON schemas."""
    return get_tool_registry().list()


@router.post("/runs", response_model=CFOAgentRunSummary, status_code=status.HTTP_202_ACCEPTED)
def start_agent_run(
    payload: CFOAgentRunCreateRequest,
    background_tasks: BackgroundTasks,
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    """Validate and launch a new CFO Agent run for the authenticated tenant company."""
    settings = get_settings()

    import_reasons = get_running_jobs_for_company(db, ctx.company.id)
    if import_reasons:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "Cannot start CFO Agent run while a data import or synchronization is active.",
                "reasons": import_reasons,
            },
        )

    repo.fail_stale_active_runs(
        db,
        ctx.company.id,
        timeout_seconds=settings.cfo_agent_run_timeout_seconds,
    )

    effective_request = payload
    if payload.demo_plant_wrong_number and not settings.cfo_agent_demo_mode:
        effective_request = payload.model_copy(update={"demo_plant_wrong_number": False})

    try:
        run = repo.create_run(db, ctx, effective_request)
    except repo.ActiveRunConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    background_tasks.add_task(
        _execute_run_in_background,
        run_id=run.id,
        company_id=ctx.company.id,
        user_id=ctx.user.id,
        request_payload=effective_request.model_dump(mode="json"),
    )
    return _serialize_run_summary(run)


@router.get("/runs", response_model=CFOAgentRunListResponse)
def list_agent_runs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Return paginated CFO Agent run history for the authenticated company."""
    runs, total = repo.list_runs(db, ctx.company.id, page=page, page_size=page_size)
    return CFOAgentRunListResponse(
        items=[_serialize_run_summary(r) for r in runs],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/runs/{run_id}", response_model=CFOAgentRunDetail)
def get_agent_run(
    run_id: uuid.UUID,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Return full run detail including timeline steps, tool calls, findings, recommendations, approvals, and memo."""
    settings = get_settings()
    repo.fail_stale_active_runs(
        db,
        ctx.company.id,
        timeout_seconds=settings.cfo_agent_run_timeout_seconds,
    )
    run = repo.get_run(db, ctx.company.id, run_id, with_children=True)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="CFO Agent run not found.",
        )
    return _serialize_run_detail(run)


@router.post("/runs/{run_id}/cancel", response_model=CFOAgentRunSummary)
def cancel_agent_run(
    run_id: uuid.UUID,
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    """Request safe cooperative cancellation of a queued or running CFO Agent run."""
    try:
        run = repo.request_cancel_run(db, ctx.company.id, run_id)
    except repo.TerminalRunCancelError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="CFO Agent run not found.",
        )
    return _serialize_run_summary(run)


@router.delete("/runs/{run_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_agent_run(
    run_id: uuid.UUID,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """Safely delete a completed, failed, or cancelled CFO Agent run and its child records."""
    try:
        deleted = repo.delete_run(db, ctx.company.id, run_id)
    except repo.ActiveRunDeletionError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="CFO Agent run not found.",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/approvals", response_model=CFOAgentApprovalListResponse)
def list_company_approvals(
    status_filter: Literal["pending", "approved", "rejected"] | None = Query(default=None, alias="status"),
    run_id: uuid.UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """List company-scoped human-in-the-loop approvals with optional status/run filters."""
    items, total = repo.list_approvals(
        db,
        ctx.company.id,
        status_filter=status_filter,
        run_id=run_id,
        page=page,
        page_size=page_size,
    )
    return CFOAgentApprovalListResponse(
        items=[_serialize_approval(a) for a in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/approvals/{approval_id}/decision", response_model=CFOAgentApprovalItem)
def decide_company_approval(
    approval_id: uuid.UUID,
    payload: CFOAgentApprovalDecisionRequest,
    ctx: TenantContext = Depends(require_admin_role),
    db: Session = Depends(get_db),
):
    """
    Atomically approve or reject a pending CFO Agent recommendation (`admin`/`owner` only).
    Executes only explicitly allowlisted, non-ledger actions.
    """
    try:
        approval = approval_service.decide_approval(
            db,
            ctx=ctx,
            approval_id=approval_id,
            decision=payload.decision,
            decision_note=payload.decision_note,
        )
    except approval_service.ApprovalNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except approval_service.ApprovalAlreadyDecidedError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except approval_service.UnsupportedApprovalActionError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return _serialize_approval(approval)


@router.get("/runs/{run_id}/evidence/{evidence_id}", response_model=CFOAgentEvidenceDetailResponse)
def get_run_evidence_detail(
    run_id: uuid.UUID,
    evidence_id: str,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Retrieve original persisted tool call evidence payload and metadata for `E1..En`."""
    run = repo.get_run(db, ctx.company.id, run_id, with_children=False)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="CFO Agent run not found.",
        )

    tc = repo.get_evidence_for_run(db, ctx.company.id, run_id, evidence_id)
    if tc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evidence item not found for this run.",
        )

    evidence_items = [ToolEvidence.model_validate(item) for item in (tc.evidence_items or [])]
    return CFOAgentEvidenceDetailResponse(
        run_id=tc.run_id,
        evidence_id=tc.evidence_id,
        step_index=tc.step_index,
        tool_name=tc.tool_name,
        input_payload=dict(tc.input_payload or {}),
        output_summary=tc.output_summary,
        output_payload=dict(tc.output_payload or {}),
        ok=tc.ok,
        error_code=tc.error_code,
        error_message=tc.error_message,
        elapsed_ms=tc.elapsed_ms,
        evidence=evidence_items,
        warnings=list(tc.warnings or []),
        created_at=tc.created_at,
    )


@router.post("/chat", response_model=ChatResponse)
def post_cfo_chat(
    payload: CFOAgentChatRequest,
    ctx: TenantContext = Depends(require_write_role),
    db: Session = Depends(get_db),
):
    """Answer a Financial Chat question via P1 `answer_chat` and persist the turn."""
    if ctx.user.id in _ACTIVE_CHAT_USERS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="لديك طلب محادثة قيد التنفيذ بالفعل، يرجى الانتظار حتى ينتهي.",
        )
    _ACTIVE_CHAT_USERS.add(ctx.user.id)
    try:
        period = PeriodWindow(start_date=payload.start_date, end_date=payload.end_date)
        chat_response = answer_chat(
            db,
            ctx,
            payload.question,
            period,
            currency=payload.currency,
            agent=payload.agent,
        )
        repo.create_chat_message(
            db,
            ctx,
            question=payload.question,
            period=period,
            currency=payload.currency,
            response=chat_response,
        )
        return chat_response
    finally:
        _ACTIVE_CHAT_USERS.discard(ctx.user.id)


@router.get("/chat/history", response_model=CFOAgentChatHistoryResponse)
def get_cfo_chat_history(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Return paginated, tenant-scoped Financial Chat history ordered newest first."""
    rows, total = repo.list_chat_history(db, ctx.company.id, page=page, page_size=page_size)
    return CFOAgentChatHistoryResponse(
        items=[CFOAgentChatHistoryItem.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


def _resolve_insights_period_and_currency(
    ctx: TenantContext,
    *,
    start_date: date | None,
    end_date: date | None,
    currency: str | None,
) -> tuple[PeriodWindow, str]:
    today = date.today()
    last_day = calendar.monthrange(today.year, today.month)[1]
    resolved_start = start_date or date(today.year, today.month, 1)
    resolved_end = end_date or date(today.year, today.month, last_day)

    if resolved_end < resolved_start:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="end_date must be greater than or equal to start_date.",
        )
    if (resolved_end - resolved_start).days > 366:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Reporting window cannot exceed 366 days.",
        )

    raw_ccy = (currency or ctx.company.base_currency or "EGP").strip().upper()
    if len(raw_ccy) != 3 or not raw_ccy.isalpha():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="currency must be a 3-letter ISO code.",
        )
    return PeriodWindow(start_date=resolved_start, end_date=resolved_end), raw_ccy


@router.get("/insights", response_model=CFOAgentInsightsResponse)
def get_proactive_insights(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    currency: str | None = Query(default=None, min_length=3, max_length=3),
    lang: Literal["en", "ar"] | None = Query(default=None),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Return up to 3 proactive deterministic financial insights via P1 `build_insights`."""
    period, selected_currency = _resolve_insights_period_and_currency(
        ctx,
        start_date=start_date,
        end_date=end_date,
        currency=currency,
    )
    insights = build_insights(db, ctx, period, currency=selected_currency, language=lang)
    warnings: list[str] = []
    if not insights:
        warnings.append("No posted financial data available for the requested period and currency.")

    return CFOAgentInsightsResponse(
        currency=selected_currency,
        period=period,
        result_type="actual",
        insights=insights,
        warnings=warnings,
        assumptions=[
            "Insights are computed deterministically from posted ledger transactions and budgets.",
        ],
    )


@router.post("/scenarios/{scenario_type}", response_model=ToolResult)
def run_scenario_tool(
    scenario_type: str,
    payload: dict[str, Any] = Body(default_factory=dict),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """
    Execute a read-only Scenario Lab tool directly through P2 `ToolRegistry` (no LLM).
    Supports slugs (`lp`, `spc`, `roi`) and canonical scenario tool names.
    Rejects `simulate_change` and unknown scenario types with HTTP 400.
    """
    registry = get_tool_registry()
    supported_types = sorted(
        slug for slug, canonical_name in SCENARIO_TOOL_ALIASES.items() if registry.has(canonical_name)
    )
    canonical = resolve_scenario_tool_name(scenario_type)
    if canonical is None or not registry.has(canonical):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error_code": "unsupported_scenario_type",
                "message": f"Unsupported scenario type '{scenario_type}'.",
                "supported_types": supported_types,
            },
        )

    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Scenario payload must be a JSON object.",
        )

    if "company_id" in payload:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="company_id is derived from TenantContext and must not be provided in scenario payloads.",
        )

    return registry.execute_tool(db, ctx, canonical, payload)

