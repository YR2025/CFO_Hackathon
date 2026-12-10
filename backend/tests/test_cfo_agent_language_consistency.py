"""
Phase 3 (P5-002) — Bilingual EN/AR Language Consistency Tests for CFO Agent.

Covers:
1. English investigation prompt -> English outputs across summary, findings, recommendations, Boardroom, memo.
2. Arabic investigation prompt -> Arabic outputs across summary, findings, recommendations, Boardroom, memo.
3. English chat -> English answers & abstentions.
4. Arabic chat -> Arabic answers & abstentions.
5. English insights (default & explicit lang=en).
6. Arabic insights (explicit lang=ar).
7. Mixed-language & empty/unknown language detection (deterministic, zero LLM).
8. Deterministic fallback with Local AI disabled preserves exact numbers, evidence IDs, and classifications.
"""
from __future__ import annotations

import re
from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.core.config import get_settings
from app.core.security import create_access_token
from app.models import CompanyMembership
from app.services.cfo_agent.chat import answer_chat
from app.services.cfo_agent.contracts import CFOAgentRunCreateRequest, DecisionSpec, PeriodWindow
from app.services.cfo_agent.insights import build_insights
from app.services.cfo_agent.language import detect_language
from app.services.cfo_agent.runtime import run_agent
from tests.cfo_agent_fixtures import seed_delta_company
from tests.conftest import InProcessTestClient

_ARABIC_RE = re.compile(r"[\u0600-\u06FF]")


def _ctx_for_delta(db_session: Session, email: str) -> tuple[TenantContext, dict[str, str]]:
    owner, company, _ = seed_delta_company(db_session, email=email)
    membership = db_session.scalars(
        select(CompanyMembership).where(
            CompanyMembership.company_id == company.id,
            CompanyMembership.user_id == owner.id,
        )
    ).first()
    assert membership is not None
    ctx = TenantContext(user=owner, company=company, membership=membership)
    token = create_access_token(str(owner.id), {"email": owner.email})
    headers = {"Authorization": f"Bearer {token}", "X-Company-Id": str(company.id)}
    return ctx, headers


def test_deterministic_language_detection_pure_mixed_and_default(monkeypatch: pytest.MonkeyPatch):
    assert detect_language("Why did profit drop in December 2026?") == "en"
    assert detect_language("لماذا انخفض صافي الربح في ديسمبر 2026؟") == "ar"
    # Mixed: dominant English wins
    assert detect_language("Analyze Q1 revenue and profit vs مصروفات") == "en"
    # Mixed: dominant Arabic wins
    assert detect_language("حلل إيرادات ومصروفات وصافي الربح للربع الأول ROI") == "ar"
    # Empty / numeric -> configured default
    assert detect_language("") == "en"
    assert detect_language("2026-01-01 12345") == "en"
    monkeypatch.setattr(get_settings(), "cfo_agent_default_language", "ar")
    assert detect_language("") == "ar"
    assert detect_language("12345") == "ar"


def test_english_investigation_run_is_consistently_english_in_fallback_mode(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(get_settings(), "local_ai_enabled", False)
    ctx, _ = _ctx_for_delta(db_session, "lang-en-run@example.com")

    req = CFOAgentRunCreateRequest(
        objective="Why did profit drop in December 2026 and should we cut Marketing by 15%?",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
        currency="EGP",
        decision=DecisionSpec(category="Marketing", change_pct="-15"),
    )
    res = run_agent(db_session, ctx, req)

    assert res.status == "completed"
    assert res.execution_mode == "deterministic_fallback"
    assert res.executive_summary and not _ARABIC_RE.search(res.executive_summary)
    assert len(res.findings) >= 1
    for f in res.findings:
        assert not _ARABIC_RE.search(f.title), f"Arabic leaked into EN finding title: {f.title}"
        assert not _ARABIC_RE.search(f.detail), f"Arabic leaked into EN finding detail: {f.detail}"
    for r in res.recommendations:
        assert not _ARABIC_RE.search(r.title), f"Arabic leaked into EN rec title: {r.title}"
        assert not _ARABIC_RE.search(r.rationale), f"Arabic leaked into EN rec rationale: {r.rationale}"
    assert len(res.agents) >= 4
    for a in res.agents:
        assert not _ARABIC_RE.search(a.claim), f"Arabic leaked into EN agent claim ({a.role}): {a.claim}"
        assert not _ARABIC_RE.search(a.objection_to_me), f"Arabic leaked into EN objection ({a.role})"
    assert res.memo is not None
    assert not _ARABIC_RE.search(res.memo.recommendation)
    for item in res.memo.agreed + res.memo.disagreements + res.memo.assumptions:
        assert not _ARABIC_RE.search(item), f"Arabic leaked into EN memo: {item}"


def test_arabic_investigation_run_is_consistently_arabic_with_identical_numbers(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(get_settings(), "local_ai_enabled", False)
    ctx, _ = _ctx_for_delta(db_session, "lang-ar-run@example.com")

    req_ar = CFOAgentRunCreateRequest(
        objective="لماذا انخفض صافي الربح في ديسمبر 2026 وهل نخفض التسويق 15%؟",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
        currency="EGP",
        decision=DecisionSpec(category="Marketing", change_pct="-15"),
    )
    res_ar = run_agent(db_session, ctx, req_ar)

    assert res_ar.status == "completed"
    assert res_ar.execution_mode == "deterministic_fallback"
    assert _ARABIC_RE.search(res_ar.executive_summary)
    assert len(res_ar.findings) >= 1
    assert all(_ARABIC_RE.search(f.title) and _ARABIC_RE.search(f.detail) for f in res_ar.findings)
    assert len(res_ar.agents) >= 4
    assert all(_ARABIC_RE.search(a.claim) for a in res_ar.agents)
    assert res_ar.memo is not None
    assert _ARABIC_RE.search(res_ar.memo.recommendation)
    # Verified financial numbers preserved identically
    assert "299,000.00" in res_ar.executive_summary


def test_chat_english_and_arabic_consistency_including_abstention(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(get_settings(), "local_ai_enabled", False)
    ctx, _ = _ctx_for_delta(db_session, "lang-chat@example.com")
    period = PeriodWindow(start_date=date(2026, 12, 1), end_date=date(2026, 12, 31))

    # English diagnostic + prescriptive + abstention
    en_diag = answer_chat(db_session, ctx, "Why did net profit drop in December?", period, "EGP")
    assert not en_diag.abstained
    assert not _ARABIC_RE.search(en_diag.answer)
    assert "E1" in en_diag.evidence_ids

    en_abs = answer_chat(db_session, ctx, "What is the spend of department nonexistent_xyz?", period, "EGP")
    assert en_abs.abstained
    assert not _ARABIC_RE.search(en_abs.answer)

    # Arabic diagnostic + abstention ("انخفض" must NOT falsely match prescriptive "نخفض")
    ar_diag = answer_chat(db_session, ctx, "ليه انخفض صافي الربح في ديسمبر؟", period, "EGP")
    assert not ar_diag.abstained
    assert ar_diag.question_type == "diagnostic"
    assert _ARABIC_RE.search(ar_diag.answer)
    assert "Marketing" in ar_diag.answer
    assert "-61000.00" in ar_diag.answer or "-61,000.00" in ar_diag.answer
    assert "E1" in ar_diag.evidence_ids

    ar_abs = answer_chat(db_session, ctx, "ما هي مصروفات قسم غير موجود؟", period, "EGP")
    assert ar_abs.abstained
    assert _ARABIC_RE.search(ar_abs.answer)


def test_insights_english_default_and_arabic_explicit(
    client: InProcessTestClient,
    db_session: Session,
):
    ctx, headers = _ctx_for_delta(db_session, "lang-insights@example.com")
    period = PeriodWindow(start_date=date(2026, 12, 1), end_date=date(2026, 12, 31))

    # Default insights -> English
    en_ins = build_insights(db_session, ctx, period, "EGP")
    assert len(en_ins) >= 1
    for item in en_ins:
        assert not _ARABIC_RE.search(item.title), f"Expected EN insight title, got: {item.title}"
        assert not _ARABIC_RE.search(item.detail), f"Expected EN insight detail, got: {item.detail}"

    # Explicit Arabic insights
    ar_ins = build_insights(db_session, ctx, period, "EGP", language="ar")
    assert len(ar_ins) >= 1
    for item in ar_ins:
        assert _ARABIC_RE.search(item.title)
        assert _ARABIC_RE.search(item.detail)

    # API endpoint parity: default EN & ?lang=ar
    res_en = client.get(
        "/api/v1/cfo-agent/insights",
        headers=headers,
        params={"start_date": "2026-12-01", "end_date": "2026-12-31", "currency": "EGP"},
    )
    assert res_en.status_code == 200
    assert len(res_en.json()["insights"]) >= 1
    assert not _ARABIC_RE.search(res_en.json()["insights"][0]["title"])

    res_ar = client.get(
        "/api/v1/cfo-agent/insights",
        headers=headers,
        params={"start_date": "2026-12-01", "end_date": "2026-12-31", "currency": "EGP", "lang": "ar"},
    )
    assert res_ar.status_code == 200
    assert len(res_ar.json()["insights"]) >= 1
    assert _ARABIC_RE.search(res_ar.json()["insights"][0]["title"])


def test_empty_period_investigation_and_chat_preserve_bilingual_consistency(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    """Empty-period runs and all chat modes (descriptive/prescriptive/empty) must respect EN vs AR without leakage."""
    monkeypatch.setattr(get_settings(), "local_ai_enabled", False)
    ctx, _ = _ctx_for_delta(db_session, "lang-empty@example.com")
    empty_period = PeriodWindow(start_date=date(2030, 1, 1), end_date=date(2030, 1, 31))
    dec_period = PeriodWindow(start_date=date(2026, 12, 1), end_date=date(2026, 12, 31))

    # Empty-period investigation run: EN must not leak Arabic; AR must be Arabic
    en_empty_run = run_agent(
        db_session,
        ctx,
        CFOAgentRunCreateRequest(
            objective="Analyze net profit in January 2030",
            start_date=date(2030, 1, 1),
            end_date=date(2030, 1, 31),
            currency="EGP",
        ),
    )
    assert en_empty_run.status == "completed"
    assert en_empty_run.executive_summary
    assert not _ARABIC_RE.search(en_empty_run.executive_summary), (
        f"Arabic leaked into EN empty-period summary: {en_empty_run.executive_summary}"
    )

    ar_empty_run = run_agent(
        db_session,
        ctx,
        CFOAgentRunCreateRequest(
            objective="حلل صافي الربح في يناير 2030",
            start_date=date(2030, 1, 1),
            end_date=date(2030, 1, 31),
            currency="EGP",
        ),
    )
    assert ar_empty_run.status == "completed"
    assert _ARABIC_RE.search(ar_empty_run.executive_summary)

    # Empty-period chat abstention in EN & AR
    en_empty_chat = answer_chat(db_session, ctx, "What was revenue in January 2030?", empty_period, "EGP")
    assert en_empty_chat.abstained is True
    assert not _ARABIC_RE.search(en_empty_chat.answer)

    ar_empty_chat = answer_chat(db_session, ctx, "كم كانت الإيرادات في يناير 2030؟", empty_period, "EGP")
    assert ar_empty_chat.abstained is True
    assert _ARABIC_RE.search(ar_empty_chat.answer)

    # Descriptive & prescriptive chat (targeted & unspecified category) in EN & AR
    en_desc = answer_chat(db_session, ctx, "What was total revenue in December?", dec_period, "EGP")
    assert not en_desc.abstained and not _ARABIC_RE.search(en_desc.answer)

    ar_desc = answer_chat(db_session, ctx, "كم إجمالي الإيرادات في ديسمبر؟", dec_period, "EGP")
    assert not ar_desc.abstained and _ARABIC_RE.search(ar_desc.answer)

    en_presc_cat = answer_chat(db_session, ctx, "Should we cut Marketing by 15%?", dec_period, "EGP")
    assert not en_presc_cat.abstained and not _ARABIC_RE.search(en_presc_cat.answer)

    ar_presc_cat = answer_chat(db_session, ctx, "هل نخفض التسويق 15%؟", dec_period, "EGP")
    assert not ar_presc_cat.abstained and _ARABIC_RE.search(ar_presc_cat.answer)

    en_presc_nocat = answer_chat(db_session, ctx, "Should we cut expenses by 10%?", dec_period, "EGP")
    assert not en_presc_nocat.abstained and not _ARABIC_RE.search(en_presc_nocat.answer)

    ar_presc_nocat = answer_chat(db_session, ctx, "هل نخفض المصروفات 10%؟", dec_period, "EGP")
    assert not ar_presc_nocat.abstained and _ARABIC_RE.search(ar_presc_nocat.answer)


def test_bilingual_prompt_builders_match_requested_language():
    from app.services.cfo_agent.prompts import (
        build_boardroom_role_prompt,
        build_phase_b_user_prompt,
        build_system_prompt,
    )

    assert "Write claims in English." in build_system_prompt("en")
    assert "Write claims in Arabic." in build_system_prompt("ar")

    en_phase_b = build_phase_b_user_prompt(
        objective="Analyze profit drop",
        currency="EGP",
        start_date="2026-12-01",
        end_date="2026-12-31",
        tool_calls=[],
        remaining_steps=3,
        remaining_tools=5,
        language="en",
    )
    assert "concise English summary" in en_phase_b
    assert "Arabic" not in en_phase_b

    ar_phase_b = build_phase_b_user_prompt(
        objective="حلل انخفاض الربح",
        currency="EGP",
        start_date="2026-12-01",
        end_date="2026-12-31",
        tool_calls=[],
        remaining_steps=3,
        remaining_tools=5,
        language="ar",
    )
    assert "concise Arabic summary" in ar_phase_b

    en_br = build_boardroom_role_prompt(
        role="cfo",
        decision="Cut Marketing 15%",
        round_no=1,
        currency="EGP",
        start_date="2026-12-01",
        end_date="2026-12-31",
        tool_calls=[],
        language="en",
    )
    assert "English claim" in en_br
    assert "Arabic" not in en_br

    ar_br = build_boardroom_role_prompt(
        role="cfo",
        decision="خفض التسويق 15%",
        round_no=1,
        currency="EGP",
        start_date="2026-12-01",
        end_date="2026-12-31",
        tool_calls=[],
        language="ar",
    )
    assert "Arabic claim" in ar_br
