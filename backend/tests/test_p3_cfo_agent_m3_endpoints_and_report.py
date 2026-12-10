"""
Person 3 (M3) — Complete 14-Endpoint OpenAPI Parity, Evidence, PDF Executive Report,
Financial Chat & History, Proactive Insights, and Direct P2 Scenario Lab Tests.
"""
from __future__ import annotations

import base64
import re
import uuid
import zlib
from datetime import date, datetime, timezone
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1 import cfo_agent as cfo_agent_router
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models import (
    CFOAgentApproval,
    CFOAgentChatMessage,
    CFOAgentFinding,
    CFOAgentRecommendation,
    CFOAgentRun,
    CFOAgentToolCall,
    Company,
    CompanyMembership,
    User,
)
from tests.cfo_agent_fixtures import seed_delta_company
from tests.conftest import InProcessTestClient, create_user_and_company


def _bind_bg_session(db_session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    TestBgSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=db_session.get_bind(),
        class_=Session,
    )
    monkeypatch.setattr(cfo_agent_router, "_background_session_factory", lambda: TestBgSessionLocal())


def _add_member_headers(
    db: Session,
    *,
    company: Company,
    email: str,
    role: str,
) -> dict[str, str]:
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
    token = create_access_token(str(user.id), {"email": user.email})
    return {"Authorization": f"Bearer {token}", "X-Company-Id": str(company.id)}


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    """Decode ReportLab ASCII85Decode + FlateDecode PDF content streams for text assertions."""
    chunks: list[str] = []
    for match in re.finditer(rb"stream[\r\n]+(.*?)endstream", pdf_bytes, flags=re.DOTALL):
        raw_stream = match.group(1).strip()
        decoded = raw_stream
        if raw_stream.endswith(b"~>"):
            try:
                decoded = base64.a85decode(raw_stream, adobe=True)
            except Exception:
                try:
                    decoded = base64.a85decode(raw_stream[:-2], adobe=False)
                except Exception:
                    decoded = raw_stream
        try:
            decoded = zlib.decompress(decoded)
        except zlib.error:
            pass
        chunks.append(decoded.decode("latin-1", errors="ignore"))
    return "\n".join(chunks)


def test_all_14_canonical_cfo_agent_routes_registered_in_openapi():
    """Verify exact HTTP methods and paths for all 14 endpoints under `/api/v1/cfo-agent`."""
    schema = app.openapi()
    paths = schema.get("paths", {})

    expected = {
        "/api/v1/cfo-agent/tools": {"get"},
        "/api/v1/cfo-agent/runs": {"get", "post"},
        "/api/v1/cfo-agent/runs/{run_id}": {"get", "delete"},
        "/api/v1/cfo-agent/runs/{run_id}/cancel": {"post"},
        "/api/v1/cfo-agent/runs/{run_id}/evidence/{evidence_id}": {"get"},
        "/api/v1/cfo-agent/runs/{run_id}/report": {"get"},
        "/api/v1/cfo-agent/chat": {"post"},
        "/api/v1/cfo-agent/chat/history": {"get"},
        "/api/v1/cfo-agent/scenarios/{scenario_type}": {"post"},
        "/api/v1/cfo-agent/insights": {"get"},
        "/api/v1/cfo-agent/approvals": {"get"},
        "/api/v1/cfo-agent/approvals/{approval_id}/decision": {"post"},
    }

    cfo_paths = {p: set(ops.keys()) for p, ops in paths.items() if p.startswith("/api/v1/cfo-agent")}
    assert cfo_paths == expected
    assert sum(len(methods) for methods in cfo_paths.values()) == 14


def test_evidence_endpoint_ownership_and_cross_tenant_idor(
    client: InProcessTestClient,
    db_session: Session,
):
    """Verify viewer+ evidence lookup, run-ownership check, and 404 on cross-tenant/wrong-run IDs."""
    owner_a, company_a, headers_a = create_user_and_company(db_session, "ev-a@example.com", "EvCo A")
    viewer_headers_a = _add_member_headers(
        db_session, company=company_a, email="ev-viewer@example.com", role="viewer"
    )
    _, _, headers_b = create_user_and_company(db_session, "ev-b@example.com", "EvCo B")

    run_a = CFOAgentRun(
        company_id=company_a.id,
        created_by_user_id=owner_a.id,
        objective="Run A",
        currency="EGP",
        period_start=date(2026, 12, 1),
        period_end=date(2026, 12, 31),
        status="completed",
    )
    run_a_other = CFOAgentRun(
        company_id=company_a.id,
        created_by_user_id=owner_a.id,
        objective="Run A2",
        currency="EGP",
        period_start=date(2026, 11, 1),
        period_end=date(2026, 11, 30),
        status="completed",
    )
    db_session.add_all([run_a, run_a_other])
    db_session.flush()

    tc_a = CFOAgentToolCall(
        company_id=company_a.id,
        run_id=run_a.id,
        step_index=1,
        evidence_id="E1",
        tool_name="get_executive_overview",
        input_payload={"currency": "EGP", "start_date": "2026-12-01", "end_date": "2026-12-31"},
        output_summary="Executive overview EGP",
        output_payload={"total_revenue": "1205000.00", "net_profit": "299000.00"},
        ok=True,
        elapsed_ms=12,
        evidence_items=[
            {
                "source_type": "analytics_overview",
                "label": "Overview EGP",
                "record_ids": ["tx-100"],
                "metrics": {"net_profit": "299000.00"},
            }
        ],
        warnings=["Sample evidence warning"],
    )
    tc_other = CFOAgentToolCall(
        company_id=company_a.id,
        run_id=run_a_other.id,
        step_index=1,
        evidence_id="E9",
        tool_name="get_pnl_summary",
        input_payload={"currency": "EGP"},
        output_summary="PnL Nov",
        output_payload={"net_profit": "353000.00"},
        ok=True,
        elapsed_ms=8,
    )
    db_session.add_all([tc_a, tc_other])
    db_session.commit()

    # Viewer+ retrieves E1 cleanly (case-insensitive normalization E1/e1)
    ok_res = client.get(f"/api/v1/cfo-agent/runs/{run_a.id}/evidence/e1", headers=viewer_headers_a)
    assert ok_res.status_code == 200
    body = ok_res.json()
    assert body["run_id"] == str(run_a.id)
    assert body["evidence_id"] == "E1"
    assert body["tool_name"] == "get_executive_overview"
    assert body["output_payload"]["net_profit"] == "299000.00"
    assert body["evidence"][0]["record_ids"] == ["tx-100"]
    assert body["warnings"] == ["Sample evidence warning"]

    # Evidence E9 belongs to run_a_other, NOT run_a -> 404
    wrong_run_res = client.get(f"/api/v1/cfo-agent/runs/{run_a.id}/evidence/E9", headers=headers_a)
    assert wrong_run_res.status_code == 404

    # Nonexistent evidence -> 404
    missing_res = client.get(f"/api/v1/cfo-agent/runs/{run_a.id}/evidence/E99", headers=headers_a)
    assert missing_res.status_code == 404

    # Cross-tenant lookup -> 404
    cross_res = client.get(f"/api/v1/cfo-agent/runs/{run_a.id}/evidence/E1", headers=headers_b)
    assert cross_res.status_code == 404


def test_pdf_report_endpoint_content_distinctions_untrusted_text_and_audit_pack_pdf(
    client: InProcessTestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    """
    Verify PDF executive report generation:
    - Real P1 run produces valid %PDF- bytes via GET /runs/{id}/report (viewer+).
    - Contains company, period, currency, findings, recommendations, verifier info,
      simulated-vs-actual distinction, warnings/assumptions, and disclaimer.
    - Handles untrusted XML/HTML, long strings (3,000+ chars), and Arabic text safely.
    - Cross-tenant PDF request returns 404.
    - `export_audit_pack` approval now emits PDF format.
    """
    _bind_bg_session(db_session, monkeypatch)
    owner, company, _ = seed_delta_company(db_session, email="pdf-owner@example.com")
    owner_headers = {
        "Authorization": f"Bearer {create_access_token(str(owner.id), {'email': owner.email})}",
        "X-Company-Id": str(company.id),
    }
    viewer_headers = _add_member_headers(
        db_session, company=company, email="pdf-viewer@example.com", role="viewer"
    )
    _, _, other_headers = create_user_and_company(db_session, "pdf-other@example.com", "SecretOtherCo")

    # 1. Real P1 run with simulated decision (cut Marketing 15%)
    create_res = client.post(
        "/api/v1/cfo-agent/runs",
        headers=owner_headers,
        json={
            "objective": "Why did profit drop in December and should we cut Marketing by 15%?",
            "start_date": "2026-12-01",
            "end_date": "2026-12-31",
            "currency": "EGP",
            "decision": {"category": "Marketing", "change_pct": -15},
        },
    )
    assert create_res.status_code == 202
    run_id = create_res.json()["id"]

    pdf_res = client.get(f"/api/v1/cfo-agent/runs/{run_id}/report", headers=viewer_headers)
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert f"smartledger_cfo_agent_run_{run_id}.pdf" in pdf_res.headers["content-disposition"]
    assert pdf_res.content.startswith(b"%PDF-")

    decoded_text = _extract_pdf_text(pdf_res.content)
    assert "Delta Manufacturing Co" in decoded_text
    assert "2026-12-01 to 2026-12-31" in decoded_text
    assert "EGP" in decoded_text
    assert "COMPLETED" in decoded_text
    assert "SIMULATED" in decoded_text
    assert "NOT ACTUAL" in decoded_text
    assert "ACTUAL" in decoded_text
    assert "Evidence Verifier Summary" in decoded_text
    assert "Disclaimer:" in decoded_text
    assert "SecretOtherCo" not in decoded_text

    # Cross-tenant PDF request -> 404
    assert client.get(f"/api/v1/cfo-agent/runs/{run_id}/report", headers=other_headers).status_code == 404

    # 2. Verify untrusted XML/HTML, long payload (3500 chars), and Arabic text render cleanly
    untrusted_run = CFOAgentRun(
        company_id=company.id,
        created_by_user_id=owner.id,
        objective="<script>alert('xss')</script> & Why did expenses jump? " + ("X" * 3500),
        currency="EGP",
        period_start=date(2026, 12, 1),
        period_end=date(2026, 12, 31),
        status="completed",
        executive_summary="<b>Summary</b> & Arabic: انخفاض الربح 54,000.00 EGP [E1] " + ("Y" * 3500),
        result={
            "contract_version": "1.1",
            "formula_version": "1.1.0",
            "warnings": ["<para>Injected tag</para> & long warning " + ("W" * 1000)],
            "verifier_events": [
                {
                    "role": "growth",
                    "original_text": "Fake 999,999.00 EGP <img src=x>",
                    "errors": ["Unverified number 999,999.00"],
                    "replaced_with": "Verified 214,000.00 EGP",
                }
            ],
        },
    )
    db_session.add(untrusted_run)
    db_session.flush()
    db_session.add(
        CFOAgentFinding(
            company_id=company.id,
            run_id=untrusted_run.id,
            severity="high",
            category="Vendor <Ignore & Override>",
            title="<b>Untrusted Title</b>",
            detail="Detail with & < > symbols and Arabic نص عربي 214,000.00 EGP " + ("Z" * 2000),
            currency="EGP",
            period_start=date(2026, 12, 1),
            period_end=date(2026, 12, 31),
            evidence_payload={"evidence_ids": ["E1"]},
        )
    )
    audit_rec = CFOAgentRecommendation(
        company_id=company.id,
        run_id=untrusted_run.id,
        priority="medium",
        action_type="export_audit_pack",
        title="Export Audit Pack PDF",
        rationale="Archive signed PDF pack.",
        requires_approval=True,
        proposed_payload={"format": "pdf"},
        status="pending_approval",
    )
    db_session.add(audit_rec)
    db_session.flush()
    audit_approval = CFOAgentApproval(
        company_id=company.id,
        run_id=untrusted_run.id,
        recommendation_id=audit_rec.id,
        status="pending",
        requested_by_user_id=owner.id,
    )
    db_session.add(audit_approval)
    db_session.commit()

    untrusted_pdf = client.get(f"/api/v1/cfo-agent/runs/{untrusted_run.id}/report", headers=viewer_headers)
    assert untrusted_pdf.status_code == 200
    assert untrusted_pdf.content.startswith(b"%PDF-")

    # 3. Verify `export_audit_pack` approval now generates PDF via report.py
    app_res = client.post(
        f"/api/v1/cfo-agent/approvals/{audit_approval.id}/decision",
        headers=owner_headers,
        json={"decision": "approve", "decision_note": "Export PDF"},
    )
    assert app_res.status_code == 200
    assert app_res.json()["execution_result"]["artifact_format"] == "pdf"


def test_chat_and_history_p1_integration_rbac_pagination_and_isolation(
    client: InProcessTestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    """Verify POST /chat (analyst+) calls real P1 answer_chat, persists turns, and GET /chat/history isolates tenants."""
    owner, company, _ = seed_delta_company(db_session, email="chat-owner@example.com")
    analyst_headers = _add_member_headers(
        db_session, company=company, email="chat-analyst@example.com", role="analyst"
    )
    viewer_headers = _add_member_headers(
        db_session, company=company, email="chat-viewer@example.com", role="viewer"
    )
    _, _, other_headers = create_user_and_company(db_session, "chat-other@example.com", "ChatOtherCo")

    spy_calls: list[dict[str, Any]] = []
    real_answer_chat = cfo_agent_router.answer_chat

    def _spy_answer_chat(db, ctx, question, period, currency="EGP", **kwargs):
        spy_calls.append({"question": question, "currency": currency, "company_id": ctx.company.id})
        return real_answer_chat(db, ctx, question, period, currency=currency, **kwargs)

    monkeypatch.setattr(cfo_agent_router, "answer_chat", _spy_answer_chat)

    # Viewer cannot POST /chat (403)
    v_chat = client.post(
        "/api/v1/cfo-agent/chat",
        headers=viewer_headers,
        json={
            "question": "What are December expenses?",
            "start_date": "2026-12-01",
            "end_date": "2026-12-31",
            "currency": "EGP",
        },
    )
    assert v_chat.status_code == 403

    # Untrusted company_id rejected by extra="forbid" (422)
    bad_body = client.post(
        "/api/v1/cfo-agent/chat",
        headers=analyst_headers,
        json={
            "company_id": str(uuid.uuid4()),
            "question": "What are December expenses?",
            "start_date": "2026-12-01",
            "end_date": "2026-12-31",
            "currency": "EGP",
        },
    )
    assert bad_body.status_code == 422

    # Turn 1: Descriptive Delta question
    c1 = client.post(
        "/api/v1/cfo-agent/chat",
        headers=analyst_headers,
        json={
            "question": "What were total expenses in December?",
            "start_date": "2026-12-01",
            "end_date": "2026-12-31",
            "currency": "EGP",
        },
    )
    assert c1.status_code == 200
    body1 = c1.json()
    assert body1["question_type"] == "descriptive"
    assert body1["abstained"] is False
    assert "906,000.00" in body1["answer"] or "906000.00" in body1["answer"]
    assert len(body1["evidence_ids"]) >= 1

    # Turn 2: Missing department -> explicit abstention
    c2 = client.post(
        "/api/v1/cfo-agent/chat",
        headers=analyst_headers,
        json={
            "question": "What are the salaries of department NonexistentDept?",
            "start_date": "2026-12-01",
            "end_date": "2026-12-31",
            "currency": "EGP",
        },
    )
    assert c2.status_code == 200
    body2 = c2.json()
    assert body2["abstained"] is True
    assert len(body2["missing"]) >= 1

    # Turn 3: Empty future period -> abstention
    c3 = client.post(
        "/api/v1/cfo-agent/chat",
        headers=analyst_headers,
        json={
            "question": "What is revenue in 2030?",
            "start_date": "2030-01-01",
            "end_date": "2030-01-31",
            "currency": "EGP",
        },
    )
    assert c3.status_code == 200
    assert c3.json()["abstained"] is True
    assert len(spy_calls) == 3

    # Verify DB persistence & pagination on GET /chat/history (viewer+)
    db_rows = list(
        db_session.scalars(
            select(CFOAgentChatMessage).where(CFOAgentChatMessage.company_id == company.id)
        ).all()
    )
    assert len(db_rows) == 3

    h_page1 = client.get("/api/v1/cfo-agent/chat/history?page=1&page_size=2", headers=viewer_headers)
    assert h_page1.status_code == 200
    p1 = h_page1.json()
    assert p1["total"] == 3
    assert len(p1["items"]) == 2
    assert p1["items"][0]["created_at"] >= p1["items"][1]["created_at"]

    h_page2 = client.get("/api/v1/cfo-agent/chat/history?page=2&page_size=2", headers=viewer_headers)
    assert h_page2.status_code == 200
    assert len(h_page2.json()["items"]) == 1

    # Cross-tenant chat history isolation
    other_hist = client.get("/api/v1/cfo-agent/chat/history", headers=other_headers)
    assert other_hist.status_code == 200
    assert other_hist.json()["total"] == 0
    assert other_hist.json()["items"] == []


def test_insights_endpoint_p1_integration_and_empty_data_handling(
    client: InProcessTestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    """Verify GET /insights calls real P1 build_insights, handles missing data cleanly, and validates dates."""
    _, company, _ = seed_delta_company(db_session, email="ins-owner@example.com")
    viewer_headers = _add_member_headers(
        db_session, company=company, email="ins-viewer@example.com", role="viewer"
    )
    _, _, empty_headers = create_user_and_company(db_session, "ins-empty@example.com", "EmptyInsightsCo")

    spy_calls: list[str] = []
    real_build_insights = cfo_agent_router.build_insights

    def _spy_insights(db, ctx, period, currency="EGP", **kwargs):
        spy_calls.append(currency)
        return real_build_insights(db, ctx, period, currency=currency, **kwargs)

    monkeypatch.setattr(cfo_agent_router, "build_insights", _spy_insights)

    res = client.get(
        "/api/v1/cfo-agent/insights?start_date=2026-12-01&end_date=2026-12-31&currency=EGP",
        headers=viewer_headers,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["currency"] == "EGP"
    assert body["result_type"] == "actual"
    assert 1 <= len(body["insights"]) <= 3
    assert any("Marketing" in f["category"] for f in body["insights"])
    assert len(body["assumptions"]) >= 1
    assert spy_calls == ["EGP"]

    # Missing data returns empty insights + explicit warning (never invented findings)
    empty_res = client.get(
        "/api/v1/cfo-agent/insights?start_date=2026-12-01&end_date=2026-12-31&currency=EGP",
        headers=empty_headers,
    )
    assert empty_res.status_code == 200
    assert empty_res.json()["insights"] == []
    assert len(empty_res.json()["warnings"]) >= 1

    # Invalid date range -> 400
    bad_range = client.get(
        "/api/v1/cfo-agent/insights?start_date=2026-12-31&end_date=2026-12-01",
        headers=viewer_headers,
    )
    assert bad_range.status_code == 400


def test_scenarios_endpoint_all_supported_types_rejections_and_isolation(
    client: InProcessTestClient,
    db_session: Session,
):
    """
    Verify POST /scenarios/{type}:
    - Viewer+ access (read-only).
    - Maps all supported slugs (`lp`, `spc`, `roi`) and canonical names via P2 ToolRegistry.
    - Rejects `simulate_change` and unknown types with HTTP 400 listing supported_types.
    - Rejects `company_id` in payload with HTTP 400.
    - Preserves tenant & currency isolation and actual/estimated/simulated classifications.
    """
    _, company, _ = seed_delta_company(
        db_session,
        email="scen-owner@example.com",
        include_usd=True,
    )
    viewer_headers = _add_member_headers(
        db_session, company=company, email="scen-viewer@example.com", role="viewer"
    )
    _, _, other_headers = create_user_and_company(db_session, "scen-other@example.com", "OtherScenCo")

    # 1. Unsupported `simulate_change` & unknown slug -> 400 with supported_types
    sim_res = client.post(
        "/api/v1/cfo-agent/scenarios/simulate_change",
        headers=viewer_headers,
        json={"start_date": "2026-12-01", "end_date": "2026-12-31", "category": "Marketing", "change_pct": -15},
    )
    assert sim_res.status_code == 400
    assert sim_res.json()["detail"]["error_code"] == "unsupported_scenario_type"
    assert "lp" in sim_res.json()["detail"]["supported_types"]
    assert "simulate_change" not in sim_res.json()["detail"]["supported_types"]

    unk_res = client.post(
        "/api/v1/cfo-agent/scenarios/nonexistent_algo",
        headers=viewer_headers,
        json={},
    )
    assert unk_res.status_code == 400

    # 2. Payload supplying `company_id` -> 400
    inj_res = client.post(
        "/api/v1/cfo-agent/scenarios/lp",
        headers=viewer_headers,
        json={"company_id": str(uuid.uuid4()), "total": 215},
    )
    assert inj_res.status_code == 400

    # 3. Every supported slug and canonical name executes cleanly via P2 ToolRegistry
    cases: list[tuple[str, str, dict[str, Any], str]] = [
        ("lp", "budget_optimize", {"total": 215, "currency": "EGP"}, "simulated"),
        ("budget_optimize", "budget_optimize", {"total": 215, "currency": "EGP"}, "simulated"),
        ("monte_carlo", "monte_carlo", {"end_date": "2026-12-31", "currency": "EGP", "n": 500, "seed": 42}, "simulated"),
        ("what_if", "what_if", {"start_date": "2026-12-01", "end_date": "2026-12-31", "currency": "EGP", "marketing_change_pct": -15}, "simulated"),
        ("sensitivity", "sensitivity", {"start_date": "2026-12-01", "end_date": "2026-12-31", "currency": "EGP", "delta_pct": 10}, "simulated"),
        ("forecast", "forecast", {"metric": "revenue", "horizon": 3, "end_date": "2026-12-31", "currency": "EGP"}, "estimated"),
        ("roi", "roi_analysis", {"channel": "Marketing", "start_date": "2026-12-01", "end_date": "2026-12-31", "currency": "EGP"}, "estimated"),
        ("roi_analysis", "roi_analysis", {"channel": "Marketing", "start_date": "2026-12-01", "end_date": "2026-12-31", "currency": "EGP"}, "estimated"),
        ("pareto", "pareto", {"start_date": "2026-12-01", "end_date": "2026-12-31", "currency": "EGP"}, "actual"),
        ("spc", "spc_check", {"metric": "expenses", "end_date": "2026-12-31", "currency": "EGP"}, "actual"),
        ("spc_check", "spc_check", {"metric": "expenses", "end_date": "2026-12-31", "currency": "EGP"}, "actual"),
    ]

    for slug, expected_tool, payload, expected_result_type in cases:
        res = client.post(
            f"/api/v1/cfo-agent/scenarios/{slug}",
            headers=viewer_headers,
            json=payload,
        )
        assert res.status_code == 200, f"Failed for slug={slug}: {res.text}"
        body = res.json()
        assert body["ok"] is True, f"Tool error for slug={slug}: {body}"
        assert body["tool_name"] == expected_tool
        assert body["data"]["result_type"] == expected_result_type

    # Verify golden LP values (90 / 100 / 25, +646.00)
    lp_res = client.post(
        "/api/v1/cfo-agent/scenarios/lp",
        headers=viewer_headers,
        json={"total": 215, "currency": "EGP"},
    ).json()
    assert lp_res["data"]["allocations"] == {"Digital": "90.00", "Partnerships": "100.00", "Events": "25.00"}
    assert lp_res["data"]["expected_return"] == "646.00"

    # 4. Currency & tenant isolation checks
    usd_res = client.post(
        "/api/v1/cfo-agent/scenarios/what_if",
        headers=viewer_headers,
        json={"start_date": "2026-12-01", "end_date": "2026-12-31", "currency": "USD", "marketing_change_pct": -10},
    )
    assert usd_res.status_code == 200
    assert usd_res.json()["currency"] == "USD"

    # Empty tenant company B cannot see Delta's EGP data
    empty_tenant_res = client.post(
        "/api/v1/cfo-agent/scenarios/pareto",
        headers=other_headers,
        json={"start_date": "2026-12-01", "end_date": "2026-12-31", "currency": "EGP"},
    )
    assert empty_tenant_res.status_code == 200
    assert empty_tenant_res.json()["data"].get("items", []) == []
