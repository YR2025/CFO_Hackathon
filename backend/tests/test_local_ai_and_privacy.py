"""
Automated tests for Parts 2, 3, 4 & 5 – Local AI Data Preparation, Privacy, & Safety:
  - Ollama unavailable / stopped (graceful fallback, dashboard remains usable)
  - SMARTLEDGER_DEPLOYMENT_MODE=local startup failure when required AI is unavailable (zero cloud fallback)
  - Invalid model response & invalid JSON output handling
  - Low-confidence & ambiguous column mapping with hallucination filtering
  - Small sample row cap (full uploaded file is NEVER sent to LLM)
  - AI suggestions stored separately from user-confirmed column_mapping
  - AI timeout handling
  - User rejection of AI suggestions
  - Validation error explanation & import summary (AI + deterministic fallback)
  - AI cannot bypass deterministic financial validation
  - Privacy: cloud AI URLs blocked, local/private LAN URLs allowed, zero cloud AI SDKs in requirements.txt
"""
from __future__ import annotations

from pathlib import Path
from typing import Any
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import ImportJob
from app.services.local_ai import (
    LocalAIInvalidOutputError,
    LocalAIProvider,
    LocalAIService,
    LocalAITimeoutError,
    LocalAIUnavailableError,
    LocalPrivacyViolationError,
    validate_local_ai_url,
)
from app.services.local_ai.schemas import LocalAIModelInfo
from tests.conftest import create_user_and_company


class StubLocalProvider(LocalAIProvider):
    """Deterministic in-memory provider stub for testing Ollama responses without external calls."""

    provider_name = "ollama"

    def __init__(
        self,
        *,
        reachable: bool = True,
        model_available: bool = True,
        json_response: dict[str, Any] | None = None,
        exc: Exception | None = None,
    ):
        self.reachable = reachable
        self.model_available = model_available
        self.json_response = json_response or {}
        self.exc = exc
        self.captured_prompts: list[str] = []

    def check_health(self, base_url, model_name, timeout_seconds=5, deployment_mode="local", allow_private_lan=True):
        validate_local_ai_url(base_url, deployment_mode=deployment_mode, allow_private_lan=allow_private_lan)
        models = [LocalAIModelInfo(name=model_name, parameter_size="1.5B", quantization_level="Q4_K_M")] if self.model_available else []
        msg = "Stub ready" if (self.reachable and self.model_available) else "Stub unreachable"
        return self.reachable, self.model_available, 12 if self.reachable else None, models, msg

    def generate_json(self, **kwargs):
        validate_local_ai_url(
            kwargs["base_url"],
            deployment_mode=kwargs.get("deployment_mode", "local"),
            allow_private_lan=kwargs.get("allow_private_lan", True),
        )
        self.captured_prompts.append(kwargs["user_prompt"])
        if self.exc is not None:
            raise self.exc
        return self.json_response, 42


def _patch_ai_service(monkeypatch: pytest.MonkeyPatch, provider: LocalAIProvider):
    svc = LocalAIService(provider=provider)
    monkeypatch.setattr("app.api.v1.local_ai.get_local_ai_service", lambda: svc)
    return svc


def _upload_cryptic_csv(client: TestClient, headers: dict[str, str], rows: int = 25) -> tuple[str, dict[str, Any]]:
    lines = ["col_dt,col_memo,col_val,col_kind,col_ccy"]
    for i in range(1, rows + 1):
        lines.append(f"03/04/2026,Cryptic Vendor Invoice #{i},{100 + i}.50,expense,EGP")
    csv_bytes = ("\n".join(lines) + "\n").encode("utf-8")
    up = client.post(
        "/api/v1/imports/upload",
        headers=headers,
        files={"file": ("cryptic_batch.csv", csv_bytes, "text/csv")},
        data={"dataset_type": "transactions"},
    )
    assert up.status_code == 201, up.text
    return up.json()["import_job_id"], up.json()


def test_privacy_blocks_all_cloud_ai_urls_and_no_cloud_sdks_in_requirements(client: TestClient, db_session: Session):
    _, _, hdr = create_user_and_company(db_session, "priv@smartledger.io", "Privacy Co", "EGP")

    # 1. Verify requirements.txt has ZERO cloud AI SDK dependencies
    req_path = Path(__file__).resolve().parents[1] / "requirements.txt"
    req_text = req_path.read_text(encoding="utf-8").lower()
    for forbidden in ("openai", "anthropic", "google-generativeai", "google-genai", "cohere", "mistralai", "boto3", "azure-ai"):
        assert forbidden not in req_text, f"Forbidden cloud AI dependency found in requirements.txt: {forbidden}"

    # 2. Cloud & public URLs strictly rejected via privacy validator AND API endpoint
    for bad_url in (
        "https://api.openai.com/v1",
        "https://api.anthropic.com",
        "https://generativelanguage.googleapis.com",
        "https://openrouter.ai/api",
        "https://public-ai-server.example.com",
    ):
        with pytest.raises(LocalPrivacyViolationError):
            validate_local_ai_url(bad_url, deployment_mode="local")
        r = client.put("/api/v1/local-ai/config", headers=hdr, json={"base_url": bad_url})
        assert r.status_code == 400, f"Expected 400 for {bad_url}, got {r.status_code}"

    # 3. Localhost, Docker internal DNS, and RFC-1918 private LAN IPs allowed
    for good_url in (
        "http://127.0.0.1:11434",
        "http://localhost:11434",
        "http://ollama:11434",
        "http://192.168.1.50:11434",
        "http://10.0.10.20:11434",
    ):
        r = client.put("/api/v1/local-ai/config", headers=hdr, json={"base_url": good_url, "model_name": "qwen2.5:1.5b"})
        assert r.status_code == 200, f"Expected 200 for {good_url}, got {r.text}"


def test_local_mode_fails_clearly_on_startup_when_required_ai_is_unavailable(monkeypatch: pytest.MonkeyPatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "smartledger_deployment_mode", "local")
    monkeypatch.setattr(settings, "local_ai_enabled", True)
    monkeypatch.setattr(settings, "local_ai_required_on_startup", True)

    svc = LocalAIService(provider=StubLocalProvider(reachable=False, model_available=False))
    with pytest.raises(RuntimeError) as exc_info:
        svc.verify_startup_requirements()
    assert "SMARTLEDGER_DEPLOYMENT_MODE=local" in str(exc_info.value)
    assert "NEVER fall back" in str(exc_info.value)


def test_ollama_unavailable_timeout_and_invalid_json_degrade_gracefully_without_crash(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(get_settings(), "local_ai_enabled", True)
    _, _, hdr = create_user_and_company(db_session, "deg@smartledger.io", "Degrade Co", "EGP")
    # Enable Local AI for company
    assert client.put("/api/v1/local-ai/config", headers=hdr, json={"enabled": True, "model_name": "qwen2.5:1.5b"}).status_code == 200
    job_id, _ = _upload_cryptic_csv(client, hdr, rows=5)

    # 1. Ollama unreachable
    _patch_ai_service(monkeypatch, StubLocalProvider(reachable=False, exc=LocalAIUnavailableError("Connection refused")))
    r1 = client.post(f"/api/v1/local-ai/imports/{job_id}/assist", headers=hdr)
    assert r1.status_code == 200
    assert r1.json()["ai_used"] is False
    assert r1.json()["fallback_to_rules_used"] is True
    assert "Connection refused" in r1.json()["warning_message"]

    # 2. AI Timeout
    _patch_ai_service(monkeypatch, StubLocalProvider(exc=LocalAITimeoutError("Timed out after 45s")))
    r2 = client.post(f"/api/v1/local-ai/imports/{job_id}/assist", headers=hdr)
    assert r2.status_code == 200
    assert r2.json()["ai_used"] is False
    assert "Timed out" in r2.json()["warning_message"]

    # 3. Invalid JSON output from model
    _patch_ai_service(monkeypatch, StubLocalProvider(exc=LocalAIInvalidOutputError("Model returned invalid JSON")))
    r3 = client.post(f"/api/v1/local-ai/imports/{job_id}/assist", headers=hdr)
    assert r3.status_code == 200
    assert r3.json()["ai_used"] is False
    assert "invalid JSON" in r3.json()["warning_message"]

    # 4. Schema-violating response (confidence out of bounds)
    _patch_ai_service(monkeypatch, StubLocalProvider(json_response={"dataset_confidence": 999.0}))
    r4 = client.post(f"/api/v1/local-ai/imports/{job_id}/assist", headers=hdr)
    assert r4.status_code == 200
    assert r4.json()["ai_used"] is False

    # Dashboard overview remains 100% operational while AI is unavailable!
    ov = client.get(
        "/api/v1/analytics/overview",
        headers=hdr,
        params={"start_date": "2026-01-01", "end_date": "2026-12-31", "currency": "EGP"},
    )
    assert ov.status_code == 200


def test_ai_mapping_sample_cap_separate_storage_hallucination_filter_rejection_and_validation_authority(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(get_settings(), "local_ai_enabled", True)
    _, _, hdr = create_user_and_company(db_session, "ai_ok@smartledger.io", "AI Prep Co", "EGP")
    assert client.put(
        "/api/v1/local-ai/config",
        headers=hdr,
        json={"enabled": True, "model_name": "qwen2.5:1.5b", "max_sample_rows": 3},
    ).status_code == 200

    # Upload 25-row CSV with cryptic headers & ambiguous 03/04/2026 dates
    job_id, _ = _upload_cryptic_csv(client, hdr, rows=25)

    stub = StubLocalProvider(
        json_response={
            "suggested_dataset_type": "transactions",
            "dataset_confidence": 0.92,
            "dataset_explanation": "Expense rows with date, memo, value, kind, and ISO currency.",
            "column_mappings": [
                {"target_field": "transaction_date", "source_column": "col_dt", "confidence": 0.88, "explanation": "Date column", "is_ambiguous": True},
                {"target_field": "description", "source_column": "col_memo", "confidence": 0.91, "explanation": "Memo description", "is_ambiguous": False},
                {"target_field": "amount", "source_column": "col_val", "confidence": 0.90, "explanation": "Numeric monetary value", "is_ambiguous": False},
                {"target_field": "type", "source_column": "col_kind", "confidence": 0.85, "explanation": "Transaction kind", "is_ambiguous": False},
                {"target_field": "currency", "source_column": "col_ccy", "confidence": 0.95, "explanation": "ISO currency code", "is_ambiguous": False},
                # Hallucinated non-existent source column & non-existent target field MUST be stripped!
                {"target_field": "category", "source_column": "HALLUCINATED_COL", "confidence": 0.99, "explanation": "Bad", "is_ambiguous": False},
                {"target_field": "invented_target", "source_column": "col_memo", "confidence": 0.99, "explanation": "Bad", "is_ambiguous": False},
            ],
            "format_hint": {
                "likely_date_format": None,
                "date_is_ambiguous": True,
                "likely_decimal_separator": ".",
                "likely_thousand_separator": ",",
                "likely_currency": "EGP",
                "currency_is_ambiguous": False,
                "explanation": "03/04/2026 could be DD/MM/YYYY or MM/DD/YYYY; user confirmation required.",
            },
            "category_suggestions": [
                {"raw_value": "Cryptic Vendor Invoice #1", "suggested_category": "Vendor Services", "suggested_classification": "operating", "confidence": 0.72, "explanation": "Operating vendor bill"}
            ],
            "cleaning_recommendations": [
                {"field_name": "transaction_date", "recommendation": "Confirm DD/MM/YYYY vs MM/DD/YYYY explicitly before import.", "safe_deterministic_rule": "explicit_date_format", "requires_user_confirmation": True}
            ],
        }
    )
    _patch_ai_service(monkeypatch, stub)

    res = client.post(f"/api/v1/local-ai/imports/{job_id}/assist", headers=hdr)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ai_used"] is True
    assert body["sample_rows_sent"] == 3  # Strictly capped to max_sample_rows=3 (NOT all 25 rows!)
    assert "Cryptic Vendor Invoice #25" not in stub.captured_prompts[0]
    # Hallucinated columns/targets filtered out!
    assert "category" not in body["ai_suggested_mapping"]
    assert "invented_target" not in body["ai_suggested_mapping"]
    assert body["ai_suggested_mapping"]["amount"] == "col_val"

    # Stored SEPARATELY in ImportJob.ai_suggested_mapping; job.column_mapping was NOT overwritten by AI!
    job_db = db_session.get(ImportJob, uuid.UUID(job_id))
    assert job_db is not None
    assert job_db.ai_suggested_mapping == body["ai_suggested_mapping"]
    assert job_db.column_mapping != job_db.ai_suggested_mapping
    assert "amount" not in (job_db.column_mapping or {})
    assert "transaction_date" not in (job_db.column_mapping or {})

    # User rejection preserves confirmed column_mapping and logs rejected status
    rej = client.post(f"/api/v1/local-ai/imports/{job_id}/reject-suggestions", headers=hdr)
    assert rej.status_code == 200
    assert rej.json()["user_status"] == "rejected"
    db_session.refresh(job_db)
    assert job_db.ai_assistance_metadata["user_status"] == "rejected"

    # AI suggestions CANNOT bypass deterministic validation: ambiguous date 03/04/2026 still rejected in auto mode!
    prev = client.post(
        f"/api/v1/imports/{job_id}/preview",
        headers=hdr,
        json={
            "dataset_type": "transactions",
            "column_mapping": body["ai_suggested_mapping"],
            "transform_options": {"date_format": "auto", "decimal_separator": ".", "default_currency": "EGP"},
        },
    )
    assert prev.status_code == 200
    assert prev.json()["invalid_rows"] == 25
    assert prev.json()["errors"][0]["error_code"] == "AMBIGUOUS_DATE_FORMAT"

    # Error explanation & import summary endpoints work cleanly
    exp_stub = StubLocalProvider(
        json_response={
            "explanations": [
                {
                    "error_code": "AMBIGUOUS_DATE_FORMAT",
                    "field_name": "transaction_date",
                    "plain_english_explanation": "03/04/2026 can mean either April 3 or March 4.",
                    "recommended_fix": "Select DD/MM/YYYY or MM/DD/YYYY explicitly in Transformation Settings.",
                }
            ]
        }
    )
    _patch_ai_service(monkeypatch, exp_stub)
    exp = client.post(
        f"/api/v1/local-ai/imports/{job_id}/explain-errors",
        headers=hdr,
        json={"errors": prev.json()["errors"][:3]},
    )
    assert exp.status_code == 200
    assert exp.json()["ai_used"] is True
    assert exp.json()["explanations"][0]["error_code"] == "AMBIGUOUS_DATE_FORMAT"

    sum_stub = StubLocalProvider(
        json_response={
            "headline": "25 rows evaluated with ambiguous dates requiring format confirmation.",
            "bullets": ["25 source rows inspected"],
            "cautions": ["Select an explicit date format before confirming import."],
        }
    )
    _patch_ai_service(monkeypatch, sum_stub)
    summ = client.post(f"/api/v1/local-ai/imports/{job_id}/summary", headers=hdr)
    assert summ.status_code == 200
    assert summ.json()["ai_used"] is True


class _CountingFailProvider(LocalAIProvider):
    """Provider spy that fails loudly if ANY outbound probe or LLM call is attempted."""

    provider_name = "ollama"

    def __init__(self, *, unavailable: bool = True):
        self.health_calls = 0
        self.generate_calls = 0
        self.unavailable = unavailable

    def check_health(self, base_url, model_name, timeout_seconds=5, deployment_mode="local", allow_private_lan=True):
        self.health_calls += 1
        if self.unavailable:
            return False, False, None, [], f"Local Ollama at {base_url} is unavailable (ConnectError)."
        return True, True, 10, [LocalAIModelInfo(name=model_name)], "Ready"

    def generate_json(self, **kwargs):
        self.generate_calls += 1
        raise LocalAIUnavailableError("Ollama unavailable")


def test_p5_008_local_ai_precedence_env_hard_disable_overrides_db_and_prevents_outbound_calls(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    """
    Covers Phase 4 (P5-008) precedence matrix:
    1. Env disabled + DB enabled -> effective disabled, health='disabled' (NOT 'unreachable'), 0 outbound calls, DB row intact.
    2. Env disabled + DB disabled -> effective disabled, health='disabled', 0 outbound calls.
    3. Env enabled + DB disabled -> effective disabled (tenant opt-out), health='disabled', 0 outbound calls.
    4. Env enabled + DB enabled + Ollama unavailable -> health='unreachable', deterministic fallback works.
    5. CFO Agent runtime & chat make ZERO outbound LLM calls when env hard-disables Local AI.
    """
    from datetime import date
    from sqlalchemy import select
    from app.api.deps import TenantContext
    from app.models import CompanyMembership, LocalAIConfig
    from app.services.cfo_agent.chat import answer_chat
    from app.services.cfo_agent.contracts import CFOAgentRunCreateRequest, PeriodWindow
    from app.services.cfo_agent.runtime import run_agent
    from tests.cfo_agent_fixtures import seed_delta_company

    owner, company, _ = seed_delta_company(db_session, email="p5-008@smartledger.io")
    membership = db_session.scalars(
        select(CompanyMembership).where(
            CompanyMembership.company_id == company.id,
            CompanyMembership.user_id == owner.id,
        )
    ).first()
    assert membership is not None
    ctx = TenantContext(user=owner, company=company, membership=membership)
    from app.core.security import create_access_token
    hdr = {
        "Authorization": f"Bearer {create_access_token(str(owner.id), {'email': owner.email})}",
        "X-Company-Id": str(company.id),
    }

    # Seed persisted DB row with enabled=True and docker hostname (reproducing live PostgreSQL state)
    db_row = LocalAIConfig(
        company_id=company.id,
        enabled=True,
        provider="ollama",
        base_url="http://ollama:11434",
        model_name="qwen2.5:1.5b",
        timeout_seconds=45,
        num_ctx=2048,
        num_predict=512,
        keep_alive="2m",
        max_sample_rows=5,
    )
    db_session.add(db_row)
    db_session.commit()

    spy = _CountingFailProvider(unavailable=True)
    svc = _patch_ai_service(monkeypatch, spy)

    # Case 1: Env disabled + DB enabled -> HARD OVERRIDE disabled, ZERO outbound calls, DB row untouched
    monkeypatch.setattr(get_settings(), "local_ai_enabled", False)
    cfg_res = client.get("/api/v1/local-ai/config", headers=hdr)
    assert cfg_res.status_code == 200
    assert cfg_res.json()["enabled"] is False

    health_res = client.get("/api/v1/local-ai/health", headers=hdr)
    assert health_res.status_code == 200
    h = health_res.json()
    assert h["enabled"] is False
    assert h["status"] == "disabled"
    assert h["reachable"] is False
    assert spy.health_calls == 0

    # Existing DB row was NOT silently rewritten
    db_session.refresh(db_row)
    assert db_row.enabled is True
    assert db_row.base_url == "http://ollama:11434"

    # Attempting to re-enable via PUT /local-ai/config & POST /local-ai/test-connection STILL cannot override LOCAL_AI_ENABLED=false
    put_res = client.put(
        "/api/v1/local-ai/config",
        headers=hdr,
        json={"enabled": True, "model_name": "qwen2.5:1.5b"},
    )
    assert put_res.status_code == 200
    assert put_res.json()["enabled"] is False

    test_res = client.post("/api/v1/local-ai/test-connection", headers=hdr)
    assert test_res.status_code == 200
    assert test_res.json()["enabled"] is False
    assert test_res.json()["status"] == "disabled"
    assert spy.health_calls == 0

    with pytest.raises(LocalAIUnavailableError):
        svc.generate_structured_json(
            db=db_session,
            company_id=company.id,
            system_prompt="test",
            user_prompt="test",
        )
    assert spy.generate_calls == 0

    # CFO Agent run & chat make ZERO outbound LLM calls and succeed deterministically
    run_res = run_agent(
        db_session,
        ctx,
        CFOAgentRunCreateRequest(
            objective="Analyze December 2026 revenue and expenses",
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31),
            currency="EGP",
        ),
        ai_service=svc,
    )
    assert run_res.status == "completed"
    assert run_res.execution_mode == "deterministic_fallback"
    assert spy.generate_calls == 0

    chat_res = answer_chat(
        db_session,
        ctx,
        "What was net profit in December?",
        PeriodWindow(start_date=date(2026, 12, 1), end_date=date(2026, 12, 31)),
        "EGP",
        ai_service=svc,
    )
    assert not chat_res.abstained
    assert spy.generate_calls == 0

    # Case 2: Env disabled + DB disabled -> disabled, 0 outbound calls
    db_row.enabled = False
    db_session.commit()
    h2 = client.get("/api/v1/local-ai/health", headers=hdr).json()
    assert h2["enabled"] is False
    assert h2["status"] == "disabled"
    assert spy.health_calls == 0

    # Case 3: Env enabled + DB disabled -> tenant opt-out keeps disabled, 0 outbound calls
    monkeypatch.setattr(get_settings(), "local_ai_enabled", True)
    h3 = client.get("/api/v1/local-ai/health", headers=hdr).json()
    assert h3["enabled"] is False
    assert h3["status"] == "disabled"
    assert spy.health_calls == 0

    # Case 4: Env enabled + DB enabled + Ollama unavailable -> health='unreachable', deterministic fallback works
    db_row.enabled = True
    db_session.commit()
    h4 = client.get("/api/v1/local-ai/health", headers=hdr).json()
    assert h4["enabled"] is True
    assert h4["status"] == "unreachable"
    assert spy.health_calls == 1
    run_res_fb = run_agent(
        db_session,
        ctx,
        CFOAgentRunCreateRequest(
            objective="Analyze December 2026 profit",
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31),
            currency="EGP",
        ),
        ai_service=svc,
    )
    assert run_res_fb.status == "completed"
    assert run_res_fb.execution_mode == "deterministic_fallback"
