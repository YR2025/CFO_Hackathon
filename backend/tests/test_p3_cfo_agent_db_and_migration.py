"""
Person 3 (M1) — Database Schema, Alembic Migration 0004, Repository, and API Vertical Slice Tests.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect as sa_inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import TenantContext
from app.api.v1 import cfo_agent as cfo_agent_router
from app.models import (
    CFOAgentAgentMessage,
    CFOAgentApproval,
    CFOAgentChatMessage,
    CFOAgentFinding,
    CFOAgentPlanStep,
    CFOAgentRecommendation,
    CFOAgentRun,
    CFOAgentToolCall,
    CompanyMembership,
    DataManagementAuditLog,
)
from app.services.cfo_agent import repository as repo
from app.services.cfo_agent.contracts import (
    TOOL_NAMES_SET,
    AgentClaim,
    CFOAgentRunCreateRequest,
    Finding,
    Memo,
    PeriodWindow,
    PlanStep,
    Recommendation,
    RunResult,
    ToolCallRecord,
    ToolEvidence,
    VerifierEvent,
    WaterfallItem,
)
from tests.conftest import InProcessTestClient, create_user_and_company

EXPECTED_P3_TABLES = {
    "cfo_agent_runs",
    "cfo_agent_plan_steps",
    "cfo_agent_tool_calls",
    "cfo_agent_agent_messages",
    "cfo_agent_findings",
    "cfo_agent_recommendations",
    "cfo_agent_approvals",
    "cfo_agent_chat_messages",
}


def _alembic_config_for_url(db_url: str) -> Config:
    backend_dir = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


def test_sqlite_migration_0004_upgrade_downgrade_and_active_run_index(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    """Verify full Alembic upgrade 0001->0004, downgrade 0004->0003, re-upgrade, and SQLite partial unique index."""
    db_file = tmp_path / "migration_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    from app.core.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "database_url", db_url)

    cfg = _alembic_config_for_url(db_url)
    command.upgrade(cfg, "head")

    engine = create_engine(db_url, future=True)
    try:
        tables_after_upgrade = set(sa_inspect(engine).get_table_names())
        assert EXPECTED_P3_TABLES.issubset(tables_after_upgrade)

        # Verify partial unique index enforces 1 active run per company while allowing completed runs
        SessionFactory = sessionmaker(bind=engine, class_=Session, autocommit=False, autoflush=False)
        with SessionFactory() as db:
            _, company_a, _ = create_user_and_company(db, "mig-a@example.com", "MigCo A")
            _, company_b, _ = create_user_and_company(db, "mig-b@example.com", "MigCo B")

            # Active run for Company A (queued)
            run_a1 = CFOAgentRun(
                company_id=company_a.id,
                objective="Active run 1",
                currency="EGP",
                period_start=date(2026, 12, 1),
                period_end=date(2026, 12, 31),
                status="queued",
            )
            db.add(run_a1)
            db.commit()

            # Concurrent active run for Company B MUST succeed (tenant-scoped partial unique index)
            run_b1 = CFOAgentRun(
                company_id=company_b.id,
                objective="Active run B",
                currency="EGP",
                period_start=date(2026, 12, 1),
                period_end=date(2026, 12, 31),
                status="running",
            )
            db.add(run_b1)
            db.commit()

            # Second active run for Company A MUST fail with IntegrityError
            run_a2 = CFOAgentRun(
                company_id=company_a.id,
                objective="Active run 2 conflict",
                currency="EGP",
                period_start=date(2026, 12, 1),
                period_end=date(2026, 12, 31),
                status="running",
            )
            db.add(run_a2)
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()

            # Completed runs for Company A MUST NOT conflict
            run_a_done1 = CFOAgentRun(
                company_id=company_a.id,
                objective="Completed run 1",
                currency="EGP",
                period_start=date(2026, 12, 1),
                period_end=date(2026, 12, 31),
                status="completed",
            )
            run_a_done2 = CFOAgentRun(
                company_id=company_a.id,
                objective="Completed run 2",
                currency="EGP",
                period_start=date(2026, 12, 1),
                period_end=date(2026, 12, 31),
                status="completed",
            )
            db.add_all([run_a_done1, run_a_done2])
            db.commit()
    finally:
        engine.dispose()

    # Verify clean downgrade to 20261208_0003 removes only the 8 P3 tables
    command.downgrade(cfg, "20261208_0003")
    engine2 = create_engine(db_url, future=True)
    try:
        tables_after_downgrade = set(sa_inspect(engine2).get_table_names())
        assert EXPECTED_P3_TABLES.isdisjoint(tables_after_downgrade)
        assert "transactions" in tables_after_downgrade
        assert "data_management_audit_logs" in tables_after_downgrade
    finally:
        engine2.dispose()

    # Re-upgrade to head cleanly
    command.upgrade(cfg, "head")
    engine3 = create_engine(db_url, future=True)
    try:
        assert EXPECTED_P3_TABLES.issubset(set(sa_inspect(engine3).get_table_names()))
    finally:
        engine3.dispose()


def test_repository_persists_all_child_entities_and_fks(db_session: Session):
    """Verify repository persists full RunResult across all child tables, FKs, evidence_ids, and audit log."""
    user, company, _ = create_user_and_company(db_session, "repo@example.com", "RepoCo")
    _, other_company, _ = create_user_and_company(db_session, "other@example.com", "OtherCo")
    membership = db_session.scalars(
        select(CompanyMembership).where(
            CompanyMembership.company_id == company.id,
            CompanyMembership.user_id == user.id,
        )
    ).first()
    assert membership is not None
    ctx = TenantContext(user=user, company=company, membership=membership)

    req = CFOAgentRunCreateRequest(
        objective="Why did profit drop in December?",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
        currency="EGP",
    )
    run = repo.create_run(db_session, ctx, req)
    assert run.status == "queued"

    # Second concurrent active run raises ActiveRunConflictError via DB partial unique index
    with pytest.raises(repo.ActiveRunConflictError):
        repo.create_run(db_session, ctx, req)

    # Verify audit log recorded cfo_agent_run_created
    audits = list(
        db_session.scalars(
            select(DataManagementAuditLog).where(
                DataManagementAuditLog.company_id == company.id,
                DataManagementAuditLog.operation == "cfo_agent_run_created",
            )
        ).all()
    )
    assert len(audits) == 1
    assert audits[0].details is not None
    assert audits[0].details["run_id"] == str(run.id)

    # Persist full RunResult
    now = datetime.now(timezone.utc)
    result = RunResult(
        status="completed",
        execution_mode="deterministic_fallback",
        currency="EGP",
        period=PeriodWindow(start_date=date(2026, 12, 1), end_date=date(2026, 12, 31)),
        previous_period=PeriodWindow(start_date=date(2026, 11, 1), end_date=date(2026, 11, 30)),
        executive_summary="Profit dropped by 54,000.00 EGP driven by Marketing [E1].",
        steps=[
            PlanStep(step_index=1, title="Overview", status="completed", started_at=now, completed_at=now),
        ],
        tool_calls=[
            ToolCallRecord(
                evidence_id="E1",
                step_index=1,
                tool_name="get_waterfall",
                input_payload={"currency": "EGP"},
                output_summary="Waterfall bridge Nov->Dec",
                output_payload={"start_profit": "353000.00", "end_profit": "299000.00"},
                ok=True,
                elapsed_ms=22,
                evidence=[
                    ToolEvidence(
                        source_type="waterfall",
                        label="Profit Bridge",
                        record_ids=["tx-1"],
                        metrics={"delta": "-54000.00"},
                    )
                ],
                warnings=["Sample warning preserved intact"],
            )
        ],
        waterfall=[
            WaterfallItem(label="Previous Profit", type="start", value="353000.00", evidence_id="E1"),
            WaterfallItem(label="Marketing", type="delta", value="-61000.00", evidence_id="E1"),
            WaterfallItem(label="Current Profit", type="end", value="299000.00", evidence_id="E1"),
        ],
        findings=[
            Finding(
                severity="high",
                category="Marketing",
                title="Marketing overspend",
                detail="Marketing rose by 61,000.00 EGP [E1].",
                currency="EGP",
                period_start=date(2026, 12, 1),
                period_end=date(2026, 12, 31),
                evidence_ids=["E1"],
            )
        ],
        recommendations=[
            Recommendation(
                priority="high",
                action_type="create_budget_alert",
                title="Set Marketing budget alert",
                rationale="Prevent overrun above 155,000.00 EGP.",
                requires_approval=True,
                proposed_payload={"category": "Marketing", "threshold": "155000.00", "currency": "EGP"},
                finding_index=0,
            )
        ],
        agents=[
            AgentClaim(
                role="cfo",
                decision="Cut Marketing 15%",
                round=1,
                stance="support",
                claim="Saves 32,100.00 EGP [E1].",
                confidence=0.85,
                objection_to_me="May reduce lead volume.",
                evidence_ids=["E1"],
                accepted=True,
            )
        ],
        verifier_events=[
            VerifierEvent(
                role="cfo",
                original_text="Saves 99,999.00 EGP [E1].",
                errors=["Unverified number 99,999.00"],
                replaced_with="Saves 32,100.00 EGP [E1].",
            )
        ],
        memo=Memo(
            recommendation="Cap Marketing spend at budget.",
            agreed=["Marketing exceeded budget [E1]."],
            disagreements=["Cut magnitude."],
            assumptions=["revenue_coefficient = 0.00"],
            evidence_ids=["E1"],
            confidence=0.82,
            consensus_pct=75,
        ),
        warnings=["Local AI disabled; deterministic_fallback used."],
        elapsed_ms=45,
    )

    loaded = repo.persist_run_result(db_session, company.id, run.id, result)
    assert loaded is not None
    assert loaded.status == "completed"
    assert len(loaded.plan_steps) == 1
    assert len(loaded.tool_calls) == 1
    assert loaded.tool_calls[0].warnings == ["Sample warning preserved intact"]
    assert len(loaded.agent_messages) == 1
    assert loaded.agent_messages[0].original_text == "Saves 99,999.00 EGP [E1]."
    assert len(loaded.findings) == 1
    assert loaded.findings[0].evidence_payload["evidence_ids"] == ["E1"]
    assert len(loaded.recommendations) == 1
    assert loaded.recommendations[0].finding_id == loaded.findings[0].id
    assert loaded.recommendations[0].status == "pending_approval"
    assert len(loaded.approvals) == 1
    assert loaded.approvals[0].status == "pending"
    assert loaded.approvals[0].recommendation_id == loaded.recommendations[0].id

    # Cross-tenant isolation at repository layer
    assert repo.get_run(db_session, other_company.id, run.id) is None
    assert repo.get_evidence_for_run(db_session, other_company.id, run.id, "E1") is None
    assert repo.get_evidence_for_run(db_session, company.id, run.id, "e1") is not None


def test_m1_api_vertical_slice_tools_and_runs(
    client: InProcessTestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    """Verify M1 API vertical slice: /tools (21 tools), POST/GET /runs via fresh SessionLocal, and tenant 404."""
    # Bind background task session factory to the test SQLite engine (fresh session per background task!)
    TestBgSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=db_session.get_bind(),
        class_=Session,
    )
    opened_bg_sessions: list[Session] = []

    def _fresh_test_session() -> Session:
        s = TestBgSessionLocal()
        opened_bg_sessions.append(s)
        return s

    monkeypatch.setattr(cfo_agent_router, "_background_session_factory", _fresh_test_session)

    _, company_a, headers_a = create_user_and_company(db_session, "m1-a@example.com", "M1 Co A")
    _, _, headers_b = create_user_and_company(db_session, "m1-b@example.com", "M1 Co B")

    # 1. GET /tools -> all 21 canonical tools
    tools_res = client.get("/api/v1/cfo-agent/tools", headers=headers_a)
    assert tools_res.status_code == 200
    tools_data = tools_res.json()
    assert len(tools_data) == 21
    assert {t["name"] for t in tools_data} == TOOL_NAMES_SET

    # 2. Validation check on POST /runs
    bad_res = client.post(
        "/api/v1/cfo-agent/runs",
        headers=headers_a,
        json={
            "objective": "Why?",
            "start_date": "2026-12-31",
            "end_date": "2026-12-01",
            "currency": "EGP",
        },
    )
    assert bad_res.status_code == 422

    # 3. POST /runs -> 202 Accepted + fresh background session completes stub run
    create_res = client.post(
        "/api/v1/cfo-agent/runs",
        headers=headers_a,
        json={
            "objective": "Why did profit drop in December?",
            "start_date": "2026-12-01",
            "end_date": "2026-12-31",
            "currency": "EGP",
        },
    )
    assert create_res.status_code == 202
    created = create_res.json()
    run_id = created["id"]
    assert created["company_id"] == str(company_a.id)
    assert len(opened_bg_sessions) == 1
    assert opened_bg_sessions[0] is not db_session

    # 4. GET /runs/{run_id} -> completed stub run detail
    detail_res = client.get(f"/api/v1/cfo-agent/runs/{run_id}", headers=headers_a)
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["id"] == run_id
    assert detail["status"] == "completed"
    assert detail["contract_version"] == "1.1"
    assert detail["formula_version"] == "1.1.0"
    assert len(detail["steps"]) >= 1
    assert any(s["status"] == "completed" for s in detail["steps"])

    # 5. GET /runs -> paginated run list
    list_res = client.get("/api/v1/cfo-agent/runs", headers=headers_a)
    assert list_res.status_code == 200
    listed = list_res.json()
    assert listed["total"] == 1
    assert listed["items"][0]["id"] == run_id

    # 6. Cross-tenant GET /runs/{run_id} -> 404 Not Found
    cross_res = client.get(f"/api/v1/cfo-agent/runs/{run_id}", headers=headers_b)
    assert cross_res.status_code == 404
