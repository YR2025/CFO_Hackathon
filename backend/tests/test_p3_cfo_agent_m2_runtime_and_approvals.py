"""
Person 3 (M2) — Real P1 Runtime Integration, Background Session, Concurrency/Import Guard,
Cancellation, RBAC, Tenant Isolation (IDOR), and Safe Zero-Ledger-Mutation Approval Tests.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1 import cfo_agent as cfo_agent_router
from app.core.config import get_settings
from app.core.security import create_access_token, hash_password
from app.models import (
    Account,
    Budget,
    BudgetLine,
    CashFlowEntry,
    CFOAgentApproval,
    CFOAgentFinding,
    CFOAgentPlanStep,
    CFOAgentRecommendation,
    CFOAgentRun,
    CFOAgentToolCall,
    Company,
    CompanyMembership,
    DataManagementAuditLog,
    Transaction,
    User,
)
from app.services.cfo_agent import approval_service, repository as repo
from app.services.cfo_agent.contracts import (
    CFOAgentRunCreateRequest,
    PeriodWindow,
    RunResult,
)
from app.services.data_management import company_import_guard
from tests.cfo_agent_fixtures import seed_delta_company
from tests.conftest import InProcessTestClient, create_user_and_company


def _bind_bg_session(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> list[Session]:
    """Configure router to create fresh background SQLAlchemy sessions bound to the test DB."""
    TestBgSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=db_session.get_bind(),
        class_=Session,
    )
    opened: list[Session] = []

    def _factory() -> Session:
        s = TestBgSessionLocal()
        opened.append(s)
        return s

    monkeypatch.setattr(cfo_agent_router, "_background_session_factory", _factory)
    return opened


def _add_member_headers(
    db: Session,
    *,
    company: Company,
    email: str,
    role: str,
) -> tuple[User, dict[str, str]]:
    user = User(
        email=email,
        full_name=f"{role.title()} User",
        password_hash=hash_password("TestPass123!"),
        is_active=True,
    )
    db.add(user)
    db.flush()
    db.add(CompanyMembership(company_id=company.id, user_id=user.id, role=role))
    db.commit()
    db.refresh(user)
    token = create_access_token(str(user.id), {"email": user.email})
    return user, {"Authorization": f"Bearer {token}", "X-Company-Id": str(company.id)}


def _ledger_snapshot(db: Session, company_id: uuid.UUID) -> dict[str, Any]:
    """Capture row counts and SHA-256 content digests of all financial ledger tables."""
    tx_rows = [
        (
            str(r.id),
            str(r.company_id),
            r.transaction_date.isoformat(),
            r.type,
            str(r.amount),
            r.currency,
            r.status,
            r.description,
        )
        for r in db.scalars(
            select(Transaction).where(Transaction.company_id == company_id).order_by(Transaction.id)
        ).all()
    ]
    cf_rows = [
        (
            str(r.id),
            str(r.company_id),
            r.entry_date.isoformat(),
            r.direction,
            str(r.amount),
            r.currency,
            r.status,
        )
        for r in db.scalars(
            select(CashFlowEntry).where(CashFlowEntry.company_id == company_id).order_by(CashFlowEntry.id)
        ).all()
    ]
    acct_rows = [
        (str(r.id), str(r.company_id), r.code, r.name, str(r.opening_balance), r.currency)
        for r in db.scalars(
            select(Account).where(Account.company_id == company_id).order_by(Account.id)
        ).all()
    ]
    budget_rows = [
        (str(r.id), str(r.company_id), r.name, r.fiscal_year, r.currency, r.status)
        for r in db.scalars(
            select(Budget).where(Budget.company_id == company_id).order_by(Budget.id)
        ).all()
    ]
    bl_rows = [
        (
            str(r.id),
            str(r.budget_id),
            r.line_type,
            r.period_start.isoformat(),
            r.period_end.isoformat(),
            str(r.planned_amount),
        )
        for r in db.scalars(
            select(BudgetLine).where(BudgetLine.company_id == company_id).order_by(BudgetLine.id)
        ).all()
    ]
    payload = {
        "transactions": tx_rows,
        "cash_flow_entries": cf_rows,
        "accounts": acct_rows,
        "budgets": budget_rows,
        "budget_lines": bl_rows,
    }
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()
    return {
        "counts": {k: len(v) for k, v in payload.items()},
        "digest": digest,
    }


def test_real_p1_runtime_integration_fresh_session_and_full_persistence(
    client: InProcessTestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    """
    Verify real P1 `run_agent` executes inside BackgroundTasks with a fresh closed Session,
    rebuilt TenantContext, persisted steps/tool_calls/boardroom/findings/recommendations/approvals,
    and deterministic Delta financial results.
    """
    opened_sessions = _bind_bg_session(db_session, monkeypatch)
    owner, company, _ctx = seed_delta_company(db_session, email="p3-m2-delta@example.com")
    token = create_access_token(str(owner.id), {"email": owner.email})
    headers = {"Authorization": f"Bearer {token}", "X-Company-Id": str(company.id)}

    # Spy on real P1 run_agent signature & execution without mocking it out
    captured_calls: list[dict[str, Any]] = []
    real_run_agent = cfo_agent_router.run_agent

    def _spy_run_agent(db, ctx, request, on_progress=None, should_cancel=None, **kwargs):
        captured_calls.append(
            {
                "db_id": id(db),
                "is_request_session": db is db_session,
                "company_id": ctx.company.id,
                "user_id": ctx.user.id,
                "role": ctx.membership.role,
                "has_on_progress": callable(on_progress),
                "has_should_cancel": callable(should_cancel),
            }
        )
        return real_run_agent(
            db,
            ctx,
            request,
            on_progress=on_progress,
            should_cancel=should_cancel,
            **kwargs,
        )

    monkeypatch.setattr(cfo_agent_router, "run_agent", _spy_run_agent)

    res = client.post(
        "/api/v1/cfo-agent/runs",
        headers=headers,
        json={
            "objective": "Why did profit drop in December and should we cut Marketing by 15%?",
            "start_date": "2026-12-01",
            "end_date": "2026-12-31",
            "currency": "EGP",
            "decision": {"category": "Marketing", "change_pct": -15},
        },
    )
    assert res.status_code == 202
    run_id = res.json()["id"]

    # Fresh session check
    assert len(opened_sessions) == 1
    assert len(captured_calls) == 1
    assert captured_calls[0]["is_request_session"] is False
    assert captured_calls[0]["company_id"] == company.id
    assert captured_calls[0]["user_id"] == owner.id
    assert captured_calls[0]["role"] == "owner"
    assert captured_calls[0]["has_on_progress"] is True
    assert captured_calls[0]["has_should_cancel"] is True

    detail_res = client.get(f"/api/v1/cfo-agent/runs/{run_id}", headers=headers)
    assert detail_res.status_code == 200
    detail = detail_res.json()

    assert detail["status"] == "completed"
    assert detail["execution_mode"] == "deterministic_fallback"
    assert detail["step_count"] >= 3
    assert detail["tool_call_count"] >= 3
    assert len(detail["steps"]) == detail["step_count"]
    assert all(s["status"] == "completed" for s in detail["steps"])
    assert len(detail["tool_calls"]) == detail["tool_call_count"]
    assert any(tc["tool_name"] == "get_waterfall" for tc in detail["tool_calls"])
    assert len(detail["waterfall"]) >= 3
    assert len(detail["findings"]) >= 1
    assert any("Marketing" in f["category"] for f in detail["findings"])
    assert len(detail["recommendations"]) >= 1
    assert len(detail["approvals"]) >= 1
    assert all(a["status"] == "pending" for a in detail["approvals"])
    assert len([a for a in detail["agents"] if a["round"] == 1]) == 4
    assert detail["memo"] is not None
    assert "32100.00" in detail["memo"]["recommendation"] or "32,100.00" in detail["memo"]["recommendation"]
    assert any("revenue_coefficient" in a for a in detail["memo"]["assumptions"])
    assert any("Marketing" in ag["decision"] or "Marketing" in ag["claim"] for ag in detail["agents"])

    # Verify normalized DB child tables match API detail
    run_uuid = uuid.UUID(run_id)
    assert len(db_session.scalars(select(CFOAgentPlanStep).where(CFOAgentPlanStep.run_id == run_uuid)).all()) >= 3
    assert len(db_session.scalars(select(CFOAgentToolCall).where(CFOAgentToolCall.run_id == run_uuid)).all()) >= 3
    assert len(db_session.scalars(select(CFOAgentFinding).where(CFOAgentFinding.run_id == run_uuid)).all()) >= 1
    assert len(db_session.scalars(select(CFOAgentRecommendation).where(CFOAgentRecommendation.run_id == run_uuid)).all()) >= 1
    assert len(db_session.scalars(select(CFOAgentApproval).where(CFOAgentApproval.run_id == run_uuid)).all()) >= 1


def test_incremental_progress_persistence_during_execution(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    """Verify `on_progress` commits incremental steps and tool calls mid-run so polling observes live progress."""
    _bind_bg_session(db_session, monkeypatch)
    owner, company, _ = seed_delta_company(db_session, email="p3-m2-prog@example.com")
    req = CFOAgentRunCreateRequest(
        objective="Why did profit drop?",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
        currency="EGP",
    )
    membership = db_session.scalars(
        select(CompanyMembership).where(
            CompanyMembership.company_id == company.id,
            CompanyMembership.user_id == owner.id,
        )
    ).first()
    assert membership is not None
    from app.api.deps import TenantContext

    run = repo.create_run(db_session, TenantContext(user=owner, company=company, membership=membership), req)

    observed_mid_run: list[tuple[int, int, str]] = []

    def _progress_checking_runtime(db, ctx, request, on_progress=None, should_cancel=None, **_kwargs):
        assert on_progress is not None
        on_progress({"event_type": "run_started", "status": "running", "step_index": 0, "message": "started"})
        on_progress(
            {
                "event_type": "step_started",
                "status": "running",
                "step_index": 1,
                "step_title": "Step 1",
                "step_status": "running",
                "message": "Fetching overview",
            }
        )
        on_progress(
            {
                "event_type": "tool_called",
                "status": "running",
                "step_index": 1,
                "tool_call": {
                    "evidence_id": "E1",
                    "step_index": 1,
                    "tool_name": "get_executive_overview",
                    "input_payload": {"currency": "EGP"},
                    "output_summary": "Overview ok",
                    "output_payload": {"net_profit": "299000.00"},
                    "ok": True,
                    "elapsed_ms": 5,
                    "evidence": [],
                    "warnings": [],
                },
            }
        )
        # Inspect DB via a separate reader session while run is still in-flight
        ReaderSession = sessionmaker(bind=db_session.get_bind(), class_=Session)
        with ReaderSession() as reader:
            live_run = repo.get_run(reader, company.id, run.id, with_children=True)
            assert live_run is not None
            observed_mid_run.append((len(live_run.plan_steps), len(live_run.tool_calls), live_run.status))

        return RunResult(
            status="completed",
            execution_mode="deterministic_fallback",
            currency="EGP",
            period=PeriodWindow(start_date=date(2026, 12, 1), end_date=date(2026, 12, 31)),
            executive_summary="Done",
            elapsed_ms=10,
        )

    monkeypatch.setattr(cfo_agent_router, "run_agent", _progress_checking_runtime)
    cfo_agent_router._execute_run_in_background(
        run_id=run.id,
        company_id=company.id,
        user_id=owner.id,
        request_payload=req.model_dump(mode="json"),
    )

    assert observed_mid_run == [(1, 1, "running")]


def test_cancellation_queued_running_and_terminal_409(
    client: InProcessTestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    """
    Verify:
    1. Cancelling a `queued` run transitions immediately to `cancelled` and background skips execution.
    2. Cancelling an in-flight `running` run causes `should_cancel()` -> True and persists `cancelled`.
    3. Cancelling a `completed` run returns 409 Conflict.
    """
    _bind_bg_session(db_session, monkeypatch)
    owner, company, headers = create_user_and_company(db_session, "p3-m2-cancel@example.com", "CancelCo")

    # 1. Queued run cancellation before background runs
    req = CFOAgentRunCreateRequest(
        objective="Why did profit drop?",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
        currency="EGP",
    )
    membership = db_session.scalars(
        select(CompanyMembership).where(
            CompanyMembership.company_id == company.id,
            CompanyMembership.user_id == owner.id,
        )
    ).first()
    assert membership is not None
    from app.api.deps import TenantContext

    queued_run = repo.create_run(db_session, TenantContext(user=owner, company=company, membership=membership), req)
    cancel_res = client.post(f"/api/v1/cfo-agent/runs/{queued_run.id}/cancel", headers=headers)
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "cancelled"
    assert cancel_res.json()["cancel_requested"] is True

    # Background worker must exit immediately without calling run_agent
    called = False

    def _never_called(*_args, **_kwargs):
        nonlocal called
        called = True
        raise AssertionError("run_agent should not execute for a pre-cancelled run.")

    monkeypatch.setattr(cfo_agent_router, "run_agent", _never_called)
    cfo_agent_router._execute_run_in_background(
        run_id=queued_run.id,
        company_id=company.id,
        user_id=owner.id,
        request_payload=req.model_dump(mode="json"),
    )
    assert called is False

    # 2. In-flight running cancellation via real P1 should_cancel()
    running_run = repo.create_run(db_session, TenantContext(user=owner, company=company, membership=membership), req)
    real_run_agent = cfo_agent_router.run_agent

    def _cancel_midway_runtime(db, ctx, request, on_progress=None, should_cancel=None, **kwargs):
        # Simulate analyst clicking Cancel while Phase A is running
        client.post(f"/api/v1/cfo-agent/runs/{running_run.id}/cancel", headers=headers)
        assert should_cancel is not None and should_cancel() is True
        return real_run_agent(
            db,
            ctx,
            request,
            on_progress=on_progress,
            should_cancel=should_cancel,
            **kwargs,
        )

    monkeypatch.setattr(cfo_agent_router, "run_agent", _cancel_midway_runtime)
    cfo_agent_router._execute_run_in_background(
        run_id=running_run.id,
        company_id=company.id,
        user_id=owner.id,
        request_payload=req.model_dump(mode="json"),
    )
    detail = client.get(f"/api/v1/cfo-agent/runs/{running_run.id}", headers=headers).json()
    assert detail["status"] == "cancelled"

    # 3. Terminal run cancellation -> 409 Conflict
    completed_run = repo.create_run(db_session, TenantContext(user=owner, company=company, membership=membership), req)
    repo.persist_run_result(
        db_session,
        company.id,
        completed_run.id,
        RunResult(
            status="completed",
            execution_mode="deterministic_fallback",
            currency="EGP",
            period=PeriodWindow(start_date=date(2026, 12, 1), end_date=date(2026, 12, 31)),
            executive_summary="Completed",
        ),
    )
    term_res = client.post(f"/api/v1/cfo-agent/runs/{completed_run.id}/cancel", headers=headers)
    assert term_res.status_code == 409


def test_runtime_exception_marks_run_failed_without_leaking_secrets(
    client: InProcessTestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    """Verify runtime exceptions transition the run to `failed` with a sanitized message and unblock future runs."""
    _bind_bg_session(db_session, monkeypatch)
    _, _, headers = create_user_and_company(db_session, "p3-m2-fail@example.com", "FailCo")

    def _boom(*_args, **_kwargs):
        raise RuntimeError("SECRET_DB_PASSWORD=supersecret_token_xyz")

    monkeypatch.setattr(cfo_agent_router, "run_agent", _boom)
    res = client.post(
        "/api/v1/cfo-agent/runs",
        headers=headers,
        json={
            "objective": "Analyze Q4 profit drop",
            "start_date": "2026-12-01",
            "end_date": "2026-12-31",
            "currency": "EGP",
        },
    )
    assert res.status_code == 202
    run_id = res.json()["id"]

    detail = client.get(f"/api/v1/cfo-agent/runs/{run_id}", headers=headers).json()
    assert detail["status"] == "failed"
    assert detail["error_message"] is not None
    assert "supersecret" not in detail["error_message"]
    assert "SECRET_DB_PASSWORD" not in detail["error_message"]


def test_concurrency_import_guard_and_stale_run_timeout(
    client: InProcessTestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    """Verify 409 on active run, 409 on active import guard, and stale-run timeout transition to failed."""
    _bind_bg_session(db_session, monkeypatch)
    owner, company, headers = create_user_and_company(db_session, "p3-m2-lock@example.com", "LockCo")

    # 1. Active import guard blocks POST /runs with 409
    with company_import_guard(company.id):
        imp_res = client.post(
            "/api/v1/cfo-agent/runs",
            headers=headers,
            json={
                "objective": "Check expenses",
                "start_date": "2026-12-01",
                "end_date": "2026-12-31",
                "currency": "EGP",
            },
        )
        assert imp_res.status_code == 409
        assert "import" in imp_res.json()["detail"]["message"].lower()

    # 2. Existing active run blocks second POST /runs with 409
    active_run = CFOAgentRun(
        company_id=company.id,
        created_by_user_id=owner.id,
        objective="Currently running",
        currency="EGP",
        period_start=date(2026, 12, 1),
        period_end=date(2026, 12, 31),
        status="running",
        started_at=datetime.now(timezone.utc),
    )
    db_session.add(active_run)
    db_session.commit()

    dup_res = client.post(
        "/api/v1/cfo-agent/runs",
        headers=headers,
        json={
            "objective": "Concurrent run should fail",
            "start_date": "2026-12-01",
            "end_date": "2026-12-31",
            "currency": "EGP",
        },
    )
    assert dup_res.status_code == 409

    # 3. Stale running run exceeding timeout transitions to `failed` on GET /runs/{id}
    settings = get_settings()
    monkeypatch.setattr(settings, "cfo_agent_run_timeout_seconds", 60)
    active_run.started_at = datetime.now(timezone.utc) - timedelta(seconds=120)
    db_session.commit()

    stale_detail = client.get(f"/api/v1/cfo-agent/runs/{active_run.id}", headers=headers)
    assert stale_detail.status_code == 200
    assert stale_detail.json()["status"] == "failed"
    assert "timeout" in stale_detail.json()["error_message"].lower()

    # Subsequent run is now unblocked
    monkeypatch.setattr(
        cfo_agent_router,
        "run_agent",
        lambda db, ctx, req, on_progress=None, should_cancel=None: RunResult(
            status="completed",
            execution_mode="deterministic_fallback",
            currency=req.currency,
            period=PeriodWindow(start_date=req.start_date, end_date=req.end_date),
            executive_summary="Unblocked after stale timeout",
        ),
    )
    next_res = client.post(
        "/api/v1/cfo-agent/runs",
        headers=headers,
        json={
            "objective": "New run after timeout",
            "start_date": "2026-12-01",
            "end_date": "2026-12-31",
            "currency": "EGP",
        },
    )
    assert next_res.status_code == 202


def test_rbac_and_cross_tenant_idor_protection(
    client: InProcessTestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    """Verify Viewer/Analyst/Admin/Owner RBAC and 404 cross-tenant isolation across M2 endpoints."""
    _bind_bg_session(db_session, monkeypatch)
    owner_a, company_a, _ = seed_delta_company(db_session, email="p3-m2-rbac-owner@example.com")
    owner_headers = {
        "Authorization": f"Bearer {create_access_token(str(owner_a.id), {'email': owner_a.email})}",
        "X-Company-Id": str(company_a.id),
    }
    _, viewer_headers = _add_member_headers(
        db_session, company=company_a, email="p3-m2-viewer@example.com", role="viewer"
    )
    _, analyst_headers = _add_member_headers(
        db_session, company=company_a, email="p3-m2-analyst@example.com", role="analyst"
    )
    _, admin_headers = _add_member_headers(
        db_session, company=company_a, email="p3-m2-admin@example.com", role="admin"
    )

    _, company_b, headers_b = create_user_and_company(db_session, "p3-m2-other@example.com", "OtherTenant")

    # Viewer cannot start a run (403)
    v_start = client.post(
        "/api/v1/cfo-agent/runs",
        headers=viewer_headers,
        json={
            "objective": "Why did profit drop?",
            "start_date": "2026-12-01",
            "end_date": "2026-12-31",
            "currency": "EGP",
        },
    )
    assert v_start.status_code == 403

    # Analyst can start a run (202) even if untrusted company_id is injected in body -> uses TenantContext
    a_start = client.post(
        "/api/v1/cfo-agent/runs",
        headers=analyst_headers,
        json={
            "company_id": str(company_b.id),
            "objective": "Why did profit drop in December?",
            "start_date": "2026-12-01",
            "end_date": "2026-12-31",
            "currency": "EGP",
        },
    )
    assert a_start.status_code == 202
    run_id = a_start.json()["id"]
    assert a_start.json()["company_id"] == str(company_a.id)

    # Viewer CAN read /tools, /runs, /runs/{id}, /approvals
    assert client.get("/api/v1/cfo-agent/tools", headers=viewer_headers).status_code == 200
    assert client.get("/api/v1/cfo-agent/runs", headers=viewer_headers).status_code == 200
    assert client.get(f"/api/v1/cfo-agent/runs/{run_id}", headers=viewer_headers).status_code == 200
    approvals_res = client.get("/api/v1/cfo-agent/approvals", headers=viewer_headers)
    assert approvals_res.status_code == 200
    approvals = approvals_res.json()["items"]
    assert len(approvals) >= 1
    approval_id = approvals[0]["id"]

    # Viewer cannot cancel, delete, or decide approval (403)
    assert client.post(f"/api/v1/cfo-agent/runs/{run_id}/cancel", headers=viewer_headers).status_code == 403
    assert client.delete(f"/api/v1/cfo-agent/runs/{run_id}", headers=viewer_headers).status_code == 403
    assert (
        client.post(
            f"/api/v1/cfo-agent/approvals/{approval_id}/decision",
            headers=viewer_headers,
            json={"decision": "approve"},
        ).status_code
        == 403
    )

    # Analyst cannot delete run or decide approval (403)
    assert client.delete(f"/api/v1/cfo-agent/runs/{run_id}", headers=analyst_headers).status_code == 403
    assert (
        client.post(
            f"/api/v1/cfo-agent/approvals/{approval_id}/decision",
            headers=analyst_headers,
            json={"decision": "approve"},
        ).status_code
        == 403
    )

    # Cross-tenant IDOR attempts -> 404 Not Found
    assert client.get(f"/api/v1/cfo-agent/runs/{run_id}", headers=headers_b).status_code == 404
    assert client.post(f"/api/v1/cfo-agent/runs/{run_id}/cancel", headers=headers_b).status_code == 404
    assert client.delete(f"/api/v1/cfo-agent/runs/{run_id}", headers=headers_b).status_code == 404
    assert (
        client.post(
            f"/api/v1/cfo-agent/approvals/{approval_id}/decision",
            headers=headers_b,
            json={"decision": "approve"},
        ).status_code
        == 404
    )

    # Unauthorized X-Company-Id header -> 403
    bad_company_headers = {
        "Authorization": owner_headers["Authorization"],
        "X-Company-Id": str(company_b.id),
    }
    assert client.get("/api/v1/cfo-agent/runs", headers=bad_company_headers).status_code == 403

    # Admin can decide approval and delete completed run (204)
    dec_res = client.post(
        f"/api/v1/cfo-agent/approvals/{approval_id}/decision",
        headers=admin_headers,
        json={"decision": "approve", "decision_note": "Approved by admin"},
    )
    assert dec_res.status_code == 200
    assert dec_res.json()["status"] == "approved"

    # Active run deletion returns 409
    active_run = CFOAgentRun(
        company_id=company_a.id,
        created_by_user_id=owner_a.id,
        objective="Active",
        currency="EGP",
        period_start=date(2026, 12, 1),
        period_end=date(2026, 12, 31),
        status="running",
    )
    db_session.add(active_run)
    db_session.commit()
    assert client.delete(f"/api/v1/cfo-agent/runs/{active_run.id}", headers=admin_headers).status_code == 409

    # Completed run deletion succeeds (204) and cascades child rows
    assert client.delete(f"/api/v1/cfo-agent/runs/{run_id}", headers=owner_headers).status_code == 204
    assert client.get(f"/api/v1/cfo-agent/runs/{run_id}", headers=owner_headers).status_code == 404


def test_safe_approval_allowlist_duplicate_409_and_zero_ledger_mutation(
    client: InProcessTestClient,
    db_session: Session,
):
    """
    Verify:
    - All 5 allowlisted action_types execute safely and record execution_result + audit logs.
    - Rejection records reason without execution.
    - Non-allowlisted action_types fail with 400 and remain pending.
    - Repeated decisions fail with 409 Conflict.
    - Financial ledger tables (transactions, cash_flow_entries, accounts, budgets, budget_lines)
      have ZERO rows added, modified, or deleted (proven via exact counts & SHA-256 snapshot).
    """
    owner, company, _ = seed_delta_company(db_session, email="p3-m2-safe-app@example.com")
    headers = {
        "Authorization": f"Bearer {create_access_token(str(owner.id), {'email': owner.email})}",
        "X-Company-Id": str(company.id),
    }

    before_snapshot = _ledger_snapshot(db_session, company.id)
    assert before_snapshot["counts"]["transactions"] > 0
    assert before_snapshot["counts"]["budgets"] > 0

    sample_tx_id = db_session.scalar(
        select(Transaction.id).where(Transaction.company_id == company.id).limit(1)
    )
    assert sample_tx_id is not None

    run = CFOAgentRun(
        company_id=company.id,
        created_by_user_id=owner.id,
        objective="Approval safety matrix",
        currency="EGP",
        period_start=date(2026, 12, 1),
        period_end=date(2026, 12, 31),
        status="completed",
        executive_summary="Completed",
    )
    db_session.add(run)
    db_session.flush()

    action_specs: list[tuple[str, dict[str, Any]]] = [
        ("flag_transactions_for_review", {"transaction_ids": [str(sample_tx_id)], "category": "Marketing"}),
        ("create_budget_alert", {"category": "Marketing", "budget_cap": "155000.00", "currency": "EGP"}),
        ("export_audit_pack", {"scope": "december_2026"}),
        ("review_vendor_contract", {"vendor": "Marketing Agency", "target_cut_pct": "-15"}),
        ("propose_adjustment", {"category": "Marketing", "amount": "-32100.00"}),
        ("review_vendor_contract", {"vendor": "Reject Me"}),
        ("mutate_ledger_sql", {"sql": "DELETE FROM transactions"}),
    ]

    approval_ids: dict[str, uuid.UUID] = {}
    for idx, (action_type, payload) in enumerate(action_specs):
        rec = CFOAgentRecommendation(
            company_id=company.id,
            run_id=run.id,
            priority="high",
            action_type=action_type,
            title=f"Rec {idx}: {action_type}",
            rationale="Safety verification",
            requires_approval=True,
            proposed_payload=payload,
            status="pending_approval",
        )
        db_session.add(rec)
        db_session.flush()
        app_row = CFOAgentApproval(
            company_id=company.id,
            run_id=run.id,
            recommendation_id=rec.id,
            status="pending",
            requested_by_user_id=owner.id,
        )
        db_session.add(app_row)
        db_session.flush()
        key = f"{action_type}_{idx}"
        approval_ids[key] = app_row.id

    db_session.commit()

    # Approve all 5 allowlisted actions
    for idx in range(5):
        action_type = action_specs[idx][0]
        aid = approval_ids[f"{action_type}_{idx}"]
        res = client.post(
            f"/api/v1/cfo-agent/approvals/{aid}/decision",
            headers=headers,
            json={"decision": "approve", "decision_note": f"Approved {action_type}"},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "approved"
        assert body["executed_at"] is not None
        assert body["execution_result"]["ledger_mutated"] is False
        assert body["execution_result"]["action_type"] == action_type

    # Duplicate decision on already-approved record -> 409 Conflict
    dup_app_id = approval_ids["create_budget_alert_1"]
    dup_res = client.post(
        f"/api/v1/cfo-agent/approvals/{dup_app_id}/decision",
        headers=headers,
        json={"decision": "reject", "decision_note": "Too late"},
    )
    assert dup_res.status_code == 409

    # Reject action
    rej_id = approval_ids["review_vendor_contract_5"]
    rej_res = client.post(
        f"/api/v1/cfo-agent/approvals/{rej_id}/decision",
        headers=headers,
        json={"decision": "reject", "decision_note": "Not needed"},
    )
    assert rej_res.status_code == 200
    assert rej_res.json()["status"] == "rejected"
    assert rej_res.json()["execution_result"] is None

    # Disallowed action_type -> 400 Bad Request and stays pending
    bad_id = approval_ids["mutate_ledger_sql_6"]
    bad_res = client.post(
        f"/api/v1/cfo-agent/approvals/{bad_id}/decision",
        headers=headers,
        json={"decision": "approve"},
    )
    assert bad_res.status_code == 400
    assert db_session.get(CFOAgentApproval, bad_id).status == "pending"  # type: ignore[union-attr]

    # Verify audit logs recorded 6 decisions (5 approved + 1 rejected)
    audits = list(
        db_session.scalars(
            select(DataManagementAuditLog).where(
                DataManagementAuditLog.company_id == company.id,
                DataManagementAuditLog.operation == "cfo_agent_approval_decided",
            )
        ).all()
    )
    assert len(audits) == 6
    assert all(a.details is not None and a.details.get("ledger_mutated") is False for a in audits)

    # CRITICAL PROOF: Zero ledger mutation before vs after all approvals
    db_session.expire_all()
    after_snapshot = _ledger_snapshot(db_session, company.id)
    assert after_snapshot == before_snapshot
