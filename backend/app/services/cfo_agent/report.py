"""
SmartLedger Autonomous CFO Agent — Executive PDF Report Generator (Person 3).

Generates clean, auditable executive PDF reports via installed `reportlab` using
persisted `CFOAgentRun` and normalized child records only (zero cloud services,
zero invented figures).

Arabic/Unicode safety:
- Uses clean English headers and tables per Team Guide v2.0 Section 8.2 Conflict #7.
- Escapes all untrusted XML/HTML markup (`xml.sax.saxutils.escape`) and strips
  control characters to prevent ReportLab parser errors or injection.
- Sanitizes non-Latin/Arabic character runs cleanly when no Arabic shaping engine is
  installed, preventing broken/reversed glyphs while preserving all ASCII/Latin text,
  numbers, ISO currency codes, dates, and `[E1..En]` evidence citations.
- Explicitly distinguishes ACTUAL, ESTIMATED, and SIMULATED values.
"""
from __future__ import annotations

import io
import re
from datetime import datetime, timezone
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.models.cfo_agent import CFOAgentRun
from app.models.company import Company

_SIMULATED_TOOLS: frozenset[str] = frozenset(
    {"simulate_change", "what_if", "monte_carlo", "sensitivity", "budget_optimize"}
)
_ESTIMATED_TOOLS: frozenset[str] = frozenset({"forecast", "roi_analysis"})

_NON_LATIN_RUN_RE = re.compile(r"[^\x00-\xFF]+")
_CTRL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MULTI_SPACE_RE = re.compile(r"\s{2,}")


def _safe_pdf_text(value: Any, *, max_len: int = 800, fallback: str = "-") -> str:
    """
    Sanitize untrusted text for Helvetica ReportLab Paragraph/Table rendering:
    - Strip control characters
    - Replace non-Latin/Arabic glyph runs cleanly so zero garbled text renders
    - Truncate safely for layout protection
    - XML-escape `<`, `>`, `&` for ReportLab Paragraph safety
    """
    raw = "" if value is None else str(value)
    cleaned = _CTRL_CHARS_RE.sub(" ", raw).strip()
    if not cleaned:
        return xml_escape(fallback)

    if _NON_LATIN_RUN_RE.search(cleaned):
        # Replace non-Latin runs with a clean ASCII placeholder while preserving numbers/IDs/currency
        ascii_kept = _NON_LATIN_RUN_RE.sub(" [localized-text] ", cleaned)
        ascii_kept = _MULTI_SPACE_RE.sub(" ", ascii_kept).strip()
        cleaned = ascii_kept if ascii_kept else "[localized-text]"

    if len(cleaned) > max_len:
        cleaned = cleaned[: max(16, max_len - 3)].rstrip() + "..."
    return xml_escape(cleaned)


def _classify_tool_result_type(tool_name: str, output_payload: dict[str, Any]) -> str:
    explicit = str(output_payload.get("result_type") or "").strip().lower()
    if explicit in ("actual", "estimated", "simulated"):
        return explicit.upper()
    if tool_name in _SIMULATED_TOOLS:
        return "SIMULATED"
    if tool_name in _ESTIMATED_TOOLS:
        return "ESTIMATED"
    return "ACTUAL"


def _styled_table(
    data: list[list[Any]],
    *,
    col_widths: list[float],
    header_bg: str = "#0F172A",
    right_align_cols: tuple[int, ...] = (),
) -> Table:
    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    style_cmds: list[Any] = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(header_bg)),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 8),
        ("FONTSIZE", (0, 1), (-1, -1), 7.5),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]
    for col_idx in right_align_cols:
        style_cmds.append(("ALIGN", (col_idx, 0), (col_idx, -1), "RIGHT"))
    tbl.setStyle(TableStyle(style_cmds))
    return tbl


def render_cfo_agent_run_pdf(run: CFOAgentRun, company: Company) -> bytes:
    """Render an executive PDF report from a persisted `CFOAgentRun` and its child records."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "CFOAgentTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=15,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=4,
    )
    section_style = ParagraphStyle(
        "CFOAgentSection",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=10.5,
        textColor=colors.HexColor("#1E293B"),
        spaceBefore=8,
        spaceAfter=4,
    )
    body_style = ParagraphStyle(
        "CFOAgentBody",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        textColor=colors.HexColor("#1E293B"),
        leading=12,
    )
    meta_style = ParagraphStyle(
        "CFOAgentMeta",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        textColor=colors.HexColor("#475569"),
        leading=12,
    )
    cell_style = ParagraphStyle(
        "CFOAgentCell",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.5,
        textColor=colors.HexColor("#0F172A"),
        leading=10,
    )
    disclaimer_style = ParagraphStyle(
        "CFOAgentDisclaimer",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.5,
        textColor=colors.HexColor("#475569"),
        leading=10.5,
    )

    raw_result = run.result if isinstance(run.result, dict) else {}
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    prev_period = raw_result.get("previous_period")
    prev_period_str = (
        f"{prev_period.get('start_date')} to {prev_period.get('end_date')}"
        if isinstance(prev_period, dict) and prev_period.get("start_date")
        else "N/A"
    )

    story: list[Any] = [
        Paragraph("SmartLedger Autonomous CFO Agent — Executive Report", title_style),
        Paragraph(
            f"<b>Company:</b> {_safe_pdf_text(company.name, max_len=160)} &nbsp;|&nbsp; "
            f"<b>Run ID:</b> {_safe_pdf_text(str(run.id), max_len=64)}<br/>"
            f"<b>Reporting Period:</b> {run.period_start.isoformat()} to {run.period_end.isoformat()} &nbsp;|&nbsp; "
            f"<b>Comparison Period:</b> {_safe_pdf_text(prev_period_str, max_len=64)} &nbsp;|&nbsp; "
            f"<b>Currency:</b> {_safe_pdf_text(run.currency, max_len=8)}<br/>"
            f"<b>Run Status:</b> {_safe_pdf_text(run.status.upper(), max_len=32)} &nbsp;|&nbsp; "
            f"<b>Execution Mode:</b> {_safe_pdf_text(run.execution_mode, max_len=48)} &nbsp;|&nbsp; "
            f"<b>Contract/Formula:</b> v{_safe_pdf_text(raw_result.get('contract_version') or '1.1', max_len=16)} / "
            f"{_safe_pdf_text(raw_result.get('formula_version') or '1.1.0', max_len=16)}<br/>"
            f"<b>Generated (UTC):</b> {generated_at}",
            meta_style,
        ),
        Spacer(1, 6),
        Paragraph("<b>Objective:</b> " + _safe_pdf_text(run.objective, max_len=500), body_style),
        Spacer(1, 4),
    ]

    # 1. Executive Summary
    story.append(Paragraph("1. Executive Summary", section_style))
    summary_text = run.executive_summary or raw_result.get("executive_summary") or "No executive summary recorded."
    story.append(Paragraph(_safe_pdf_text(summary_text, max_len=1500), body_style))

    # 2. Actual Profit Bridge (Waterfall)
    waterfall_items = raw_result.get("waterfall") or []
    if waterfall_items:
        story.append(Paragraph("2. Profit Bridge Waterfall [ACTUAL]", section_style))
        wf_rows: list[list[Any]] = [["Driver / Stage", "Bar Type", f"Amount ({_safe_pdf_text(run.currency, max_len=8)})", "Evidence"]]
        for item in waterfall_items:
            if not isinstance(item, dict):
                continue
            wf_rows.append(
                [
                    Paragraph(_safe_pdf_text(item.get("label"), max_len=120), cell_style),
                    _safe_pdf_text(str(item.get("type") or "").upper(), max_len=16),
                    _safe_pdf_text(item.get("value"), max_len=32),
                    _safe_pdf_text(item.get("evidence_id") or "-", max_len=16),
                ]
            )
        story.append(_styled_table(wf_rows, col_widths=[74 * mm, 26 * mm, 46 * mm, 36 * mm], right_align_cols=(2,)))

    # 3. Executed Tools & Evidence References (Actual vs Estimated vs Simulated)
    story.append(Paragraph("3. Evidence Trace & Tool Classification (ACTUAL / ESTIMATED / SIMULATED)", section_style))
    tool_calls_list = list(run.tool_calls or [])
    if tool_calls_list:
        tc_rows: list[list[Any]] = [["Evidence", "Tool", "Classification", "Status", "Summary"]]
        scenario_calls: list[Any] = []
        for tc in tool_calls_list:
            payload = tc.output_payload if isinstance(tc.output_payload, dict) else {}
            classification = _classify_tool_result_type(tc.tool_name, payload)
            if classification in ("SIMULATED", "ESTIMATED"):
                scenario_calls.append((tc, classification, payload))
            tc_rows.append(
                [
                    _safe_pdf_text(tc.evidence_id, max_len=16),
                    Paragraph(_safe_pdf_text(tc.tool_name, max_len=64), cell_style),
                    classification,
                    "OK" if tc.ok else _safe_pdf_text(tc.error_code or "ERROR", max_len=32),
                    Paragraph(_safe_pdf_text(tc.output_summary or "-", max_len=320), cell_style),
                ]
            )
        story.append(_styled_table(tc_rows, col_widths=[18 * mm, 42 * mm, 26 * mm, 18 * mm, 78 * mm]))
    else:
        scenario_calls = []
        story.append(Paragraph("No tool calls were recorded for this run.", body_style))

    # 4. Scenario & Modeled Outputs (Explicitly marked NOT ACTUAL)
    if scenario_calls:
        story.append(Paragraph("4. Scenario & Modeled Projections [SIMULATED / ESTIMATED — NOT ACTUAL]", section_style))
        sc_rows: list[list[Any]] = [["Evidence", "Scenario Tool", "Data Nature", "Key Output Summary"]]
        for tc, classification, payload in scenario_calls:
            highlights: list[str] = []
            for k in ("expected_return", "shadow_price", "median", "mean", "net_profit_impact", "new_net_profit", "roi_pct"):
                if k in payload and payload[k] is not None:
                    highlights.append(f"{k}={payload[k]}")
            detail_text = tc.output_summary or ""
            if highlights:
                detail_text = f"{detail_text} ({', '.join(highlights)})".strip()
            sc_rows.append(
                [
                    _safe_pdf_text(tc.evidence_id, max_len=16),
                    _safe_pdf_text(tc.tool_name, max_len=48),
                    f"{classification} (Modeled)",
                    Paragraph(_safe_pdf_text(detail_text, max_len=360), cell_style),
                ]
            )
        story.append(_styled_table(sc_rows, col_widths=[18 * mm, 38 * mm, 36 * mm, 90 * mm], header_bg="#334155"))

    # 5. Verified Financial Findings
    story.append(Paragraph("5. Verified Financial Findings", section_style))
    findings_list = list(run.findings or [])
    if findings_list:
        f_rows: list[list[Any]] = [["Severity", "Category", "Finding & Detail", "Evidence"]]
        for f in findings_list:
            ev_ids = list((f.evidence_payload or {}).get("evidence_ids") or [])
            f_rows.append(
                [
                    _safe_pdf_text(f.severity.upper(), max_len=16),
                    Paragraph(_safe_pdf_text(f.category, max_len=64), cell_style),
                    Paragraph(
                        f"<b>{_safe_pdf_text(f.title, max_len=180)}</b><br/>"
                        f"{_safe_pdf_text(f.detail, max_len=420)}",
                        cell_style,
                    ),
                    Paragraph(_safe_pdf_text(", ".join(ev_ids) if ev_ids else "-", max_len=64), cell_style),
                ]
            )
        story.append(_styled_table(f_rows, col_widths=[20 * mm, 30 * mm, 108 * mm, 24 * mm]))
    else:
        story.append(Paragraph("No financial findings recorded.", body_style))

    # 6. Recommendations & Human-in-the-Loop Approvals
    story.append(Paragraph("6. Recommendations & Approval Governance", section_style))
    recs_list = list(run.recommendations or [])
    if recs_list:
        r_rows: list[list[Any]] = [["Priority", "Action Type", "Recommendation", "Status"]]
        for r in recs_list:
            approval_status = r.approval.status if r.approval is not None else r.status
            r_rows.append(
                [
                    _safe_pdf_text(r.priority.upper(), max_len=16),
                    Paragraph(_safe_pdf_text(r.action_type, max_len=64), cell_style),
                    Paragraph(
                        f"<b>{_safe_pdf_text(r.title, max_len=180)}</b><br/>"
                        f"{_safe_pdf_text(r.rationale, max_len=360)}",
                        cell_style,
                    ),
                    _safe_pdf_text(str(approval_status).upper(), max_len=24),
                ]
            )
        story.append(_styled_table(r_rows, col_widths=[20 * mm, 42 * mm, 92 * mm, 28 * mm]))
    else:
        story.append(Paragraph("No recommendations recorded.", body_style))

    # 7. Multi-Agent Boardroom Memo & Evidence Verifier Audit
    memo = raw_result.get("memo")
    verifier_events = raw_result.get("verifier_events") or []
    story.append(Paragraph("7. Multi-Agent Boardroom & Pure-Code Evidence Verifier", section_style))
    if isinstance(memo, dict):
        story.append(
            Paragraph(
                f"<b>Moderator Recommendation:</b> {_safe_pdf_text(memo.get('recommendation'), max_len=600)}<br/>"
                f"<b>Consensus:</b> {_safe_pdf_text(memo.get('consensus_pct'), max_len=16)}% &nbsp;|&nbsp; "
                f"<b>Confidence:</b> {_safe_pdf_text(memo.get('confidence'), max_len=16)} &nbsp;|&nbsp; "
                f"<b>Evidence IDs:</b> {_safe_pdf_text(', '.join(memo.get('evidence_ids') or []), max_len=120)}",
                body_style,
            )
        )
        for label, items in (("Agreed", memo.get("agreed") or []), ("Disagreements", memo.get("disagreements") or [])):
            if items:
                joined = "; ".join(_safe_pdf_text(it, max_len=220) for it in items[:6])
                story.append(Paragraph(f"<b>{label}:</b> {joined}", body_style))
    else:
        story.append(Paragraph("No Boardroom memo recorded for this run.", body_style))

    accepted_count = sum(1 for m in (run.agent_messages or []) if m.accepted)
    total_claims = len(run.agent_messages or [])
    story.append(
        Paragraph(
            f"<b>Evidence Verifier Summary:</b> {accepted_count}/{total_claims} persisted agent claim(s) accepted; "
            f"{len(verifier_events)} verifier correction/rejection event(s) logged.",
            body_style,
        )
    )
    if verifier_events:
        ve_rows: list[list[Any]] = [["Role", "Rejected Text (Sanitized)", "Verifier Errors", "Replaced With"]]
        for ve in verifier_events[:10]:
            if not isinstance(ve, dict):
                continue
            ve_rows.append(
                [
                    _safe_pdf_text(ve.get("role"), max_len=24),
                    Paragraph(_safe_pdf_text(ve.get("original_text"), max_len=200), cell_style),
                    Paragraph(_safe_pdf_text("; ".join(ve.get("errors") or []), max_len=220), cell_style),
                    Paragraph(_safe_pdf_text(ve.get("replaced_with"), max_len=200), cell_style),
                ]
            )
        story.append(_styled_table(ve_rows, col_widths=[22 * mm, 52 * mm, 56 * mm, 52 * mm], header_bg="#475569"))

    # 8. Assumptions, Warnings & Disclaimer
    story.append(Paragraph("8. Assumptions, Warnings & Financial Disclaimer", section_style))
    assumptions = list(memo.get("assumptions") or []) if isinstance(memo, dict) else []
    warnings = list(raw_result.get("warnings") or [])
    if assumptions:
        for item in assumptions[:10]:
            story.append(Paragraph(f"• <b>Assumption:</b> {_safe_pdf_text(item, max_len=360)}", disclaimer_style))
    if warnings:
        for w in warnings[:12]:
            story.append(Paragraph(f"• <b>Warning:</b> {_safe_pdf_text(w, max_len=360)}", disclaimer_style))
    if not assumptions and not warnings:
        story.append(Paragraph("• No additional assumptions or runtime warnings recorded.", disclaimer_style))

    story.append(Spacer(1, 6))
    story.append(
        Paragraph(
            "<b>Disclaimer:</b> This report provides analytical decision support generated strictly on-premise "
            "from deterministic ledger calculations and bounded local models. It is NOT certified financial, "
            "tax, or legal advice. Simulated and estimated scenario metrics represent modeled projections, not "
            "actual historical ledger results.",
            disclaimer_style,
        )
    )

    doc.build(story)
    return buf.getvalue()
