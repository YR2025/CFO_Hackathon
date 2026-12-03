from __future__ import annotations

import csv
import io
from datetime import date, datetime, timezone
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.models import Company
from app.schemas.reports import ReportLine, ReportResponse, ReportType
from app.services.analytics import FinancialAnalyticsService, d_str


def build_report(
    db: Session,
    company: Company,
    report_type: ReportType,
    start_date: date,
    end_date: date,
    currency: str | None = None,
) -> ReportResponse:
    selected_currency = (currency or company.base_currency).upper()
    generated_at = datetime.now(timezone.utc)
    lines: list[ReportLine] = []
    summary: dict[str, Any] = {}
    notes: list[str] = [
        f"Currency isolated strictly to {selected_currency}. No mixed-currency aggregation performed.",
        f"Data classification: {'DEMO DATASET' if company.is_demo else 'IMPORTED COMPANY DATA'}.",
        "All calculations are deterministic Decimal aggregations traced to posted ledger records.",
    ]

    if report_type == "profit_and_loss":
        title = "Profit & Loss Summary"
        overview = FinancialAnalyticsService.get_overview(db, company, start_date, end_date, selected_currency)
        rev = FinancialAnalyticsService.get_revenue_analytics(db, company, start_date, end_date, selected_currency)
        exp = FinancialAnalyticsService.get_expense_analytics(db, company, start_date, end_date, selected_currency)
        adj_total, adj_count, adj_by_category = FinancialAnalyticsService.get_adjustment_breakdown(
            db, company, start_date, end_date, selected_currency
        )

        summary = {
            "total_revenue": overview.total_revenue,
            "operating_revenue": overview.operating_revenue,
            "non_operating_revenue": overview.non_operating_revenue,
            "total_expenses": overview.total_expenses,
            "operating_expenses": overview.operating_expenses,
            "non_operating_expenses": overview.non_operating_expenses,
            "net_non_operating": overview.net_non_operating,
            "operating_profit": overview.operating_profit,
            "total_adjustments": d_str(adj_total),
            "adjustments_count": adj_count,
            "net_profit": overview.net_profit,
            "profit_margin_pct": overview.profit_margin_pct,
            "operating_margin_pct": overview.operating_margin_pct,
        }

        # 1. Operating Revenue
        for cat in rev.by_category:
            if (cat.classification or "operating") == "operating":
                lines.append(
                    ReportLine(
                        section="Operating Revenue",
                        label=cat.name,
                        amount=cat.amount,
                        notes=f"operating ({cat.transaction_count} txns)",
                    )
                )
        lines.append(
            ReportLine(
                section="Operating Revenue",
                label="Total Operating Revenue",
                amount=overview.operating_revenue,
            )
        )

        # 2. Operating Expenses
        for cat in exp.by_category:
            if (cat.classification or "operating") == "operating":
                lines.append(
                    ReportLine(
                        section="Operating Expenses",
                        label=cat.name,
                        amount=cat.amount,
                        notes=f"operating ({cat.transaction_count} txns)",
                    )
                )
        lines.append(
            ReportLine(
                section="Operating Expenses",
                label="Total Operating Expenses",
                amount=overview.operating_expenses,
            )
        )

        # 3. Operating Profit
        lines.append(
            ReportLine(
                section="Profitability",
                label="Operating Profit",
                amount=overview.operating_profit,
                notes=(
                    f"Operating Margin: {overview.operating_margin_pct + '%' if overview.operating_margin_pct is not None else 'N/A'}"
                ),
            )
        )

        # 4. Non-Operating Income
        for cat in rev.by_category:
            if cat.classification == "non_operating":
                lines.append(
                    ReportLine(
                        section="Non-Operating Income",
                        label=cat.name,
                        amount=cat.amount,
                        notes=f"non_operating ({cat.transaction_count} txns)",
                    )
                )
        lines.append(
            ReportLine(
                section="Non-Operating Income",
                label="Total Non-Operating Income",
                amount=overview.non_operating_revenue,
            )
        )

        # 5. Non-Operating Expenses
        for cat in exp.by_category:
            if cat.classification == "non_operating":
                lines.append(
                    ReportLine(
                        section="Non-Operating Expenses",
                        label=cat.name,
                        amount=cat.amount,
                        notes=f"non_operating ({cat.transaction_count} txns)",
                    )
                )
        lines.append(
            ReportLine(
                section="Non-Operating Expenses",
                label="Total Non-Operating Expenses",
                amount=overview.non_operating_expenses,
            )
        )

        # 6. Net Profit & Net Margin
        lines.append(
            ReportLine(
                section="Profitability",
                label="Net Profit",
                amount=overview.net_profit,
                notes=f"Net Margin: {overview.profit_margin_pct + '%' if overview.profit_margin_pct is not None else 'N/A'}",
            )
        )

        # 7. Adjustments (Dedicated Reconciliation Section below Net Profit)
        for cat in adj_by_category:
            lines.append(
                ReportLine(
                    section="Adjustments",
                    label=cat.name,
                    amount=cat.amount,
                    notes=f"{cat.classification or 'operating'} ({cat.transaction_count} txns)",
                )
            )
        lines.append(
            ReportLine(
                section="Adjustments",
                label="Total Adjustments",
                amount=d_str(adj_total),
                notes=f"{adj_count} posted txns (reconciliation memo; excluded from Net Profit)",
            )
        )

        notes.append(
            "Operating Profit equals Total Operating Revenue minus Total Operating Expenses, excluding all non_operating income and expenses."
        )
        notes.append(
            "Net Profit equals Operating Profit plus Non-Operating Income minus Non-Operating Expenses "
            "(matching Total Revenue minus Total Expenses on the Executive Overview)."
        )
        notes.append(
            "Posted adjustment transactions (type='adjustment') are reported in the Adjustments reconciliation section "
            "below Net Profit and are excluded from Net Profit and Net Margin because ledger adjustment entries store "
            "unsigned positive amounts without a debit/credit sign. Both this P&L report and the Executive Overview "
            "Net Profit KPI apply this identical convention."
        )

    elif report_type == "revenue":
        title = "Revenue Report"
        rev = FinancialAnalyticsService.get_revenue_analytics(db, company, start_date, end_date, selected_currency)
        summary = {
            "total_revenue": rev.total_revenue,
            "operating_revenue": rev.operating_revenue,
            "non_operating_revenue": rev.non_operating_revenue,
            "transaction_count": rev.transaction_count,
            "average_invoice_value": rev.average_invoice_value,
            "outstanding_receivables": rev.outstanding_receivables,
        }
        for item in rev.by_customer:
            lines.append(
                ReportLine(
                    section="By Customer",
                    label=item.name,
                    amount=item.amount,
                    notes=f"{item.share_pct or '0.00'}% share | {item.transaction_count} txns",
                )
            )
        for item in rev.by_department:
            lines.append(
                ReportLine(
                    section="By Department",
                    label=item.name,
                    amount=item.amount,
                    notes=f"{item.share_pct or '0.00'}% share | {item.transaction_count} txns",
                )
            )
        for item in rev.by_product_service:
            lines.append(
                ReportLine(
                    section="By Product / Service",
                    label=item.name,
                    amount=item.amount,
                    notes=f"{item.share_pct or '0.00'}% share | {item.transaction_count} txns",
                )
            )

    elif report_type == "expenses":
        title = "Expense Report"
        exp = FinancialAnalyticsService.get_expense_analytics(db, company, start_date, end_date, selected_currency)
        summary = {
            "total_expenses": exp.total_expenses,
            "operating_expenses": exp.operating_expenses,
            "non_operating_expenses": exp.non_operating_expenses,
            "transaction_count": exp.transaction_count,
            "average_expense_value": exp.average_expense_value,
            "outstanding_payables": exp.outstanding_payables,
        }
        for item in exp.by_department:
            lines.append(
                ReportLine(
                    section="By Department",
                    label=item.name,
                    amount=item.amount,
                    notes=f"{item.share_pct or '0.00'}% share | {item.transaction_count} txns",
                )
            )
        for item in exp.by_category:
            lines.append(
                ReportLine(
                    section="By Category",
                    label=item.name,
                    amount=item.amount,
                    notes=f"{item.classification or 'operating'} | {item.share_pct or '0.00'}% share",
                )
            )
        for item in exp.by_vendor:
            lines.append(
                ReportLine(
                    section="By Vendor",
                    label=item.name,
                    amount=item.amount,
                    notes=f"{item.share_pct or '0.00'}% share | {item.transaction_count} txns",
                )
            )

    elif report_type == "cash_flow":
        title = "Cash Flow Report"
        cf = FinancialAnalyticsService.get_cash_flow_analytics(db, company, start_date, end_date, selected_currency)
        summary = {
            "opening_balance": cf.opening_balance,
            "cash_inflows": cf.cash_inflows,
            "cash_outflows": cf.cash_outflows,
            "net_cash_flow": cf.net_cash_flow,
            "closing_balance": cf.closing_balance,
            "total_entries": cf.total_entries,
        }
        lines.append(ReportLine(section="Summary", label="Opening Cash Balance", amount=cf.opening_balance))
        lines.append(ReportLine(section="Summary", label="Total Cash Inflows", amount=cf.cash_inflows))
        lines.append(ReportLine(section="Summary", label="Total Cash Outflows", amount=cf.cash_outflows))
        lines.append(ReportLine(section="Summary", label="Net Cash Flow", amount=cf.net_cash_flow))
        lines.append(ReportLine(section="Summary", label="Closing Cash Balance", amount=cf.closing_balance))
        for item in cf.by_category:
            lines.append(
                ReportLine(
                    section=f"Cash Movements ({item.classification or 'all'})",
                    label=item.name.title(),
                    amount=item.amount,
                    notes=f"{item.transaction_count} entries",
                )
            )
        notes.append(cf.methodology_note)

    else:  # budget_variance
        title = "Budget Variance Report"
        bva = FinancialAnalyticsService.get_budget_vs_actual(db, company, start_date, end_date, selected_currency)
        summary = {
            "has_budget": bva.has_budget,
            "budget_name": bva.budget_name,
            "budgeted_revenue": bva.budgeted_revenue,
            "actual_revenue": bva.actual_revenue,
            "revenue_variance": bva.revenue_variance,
            "budgeted_expenses": bva.budgeted_expenses,
            "actual_expenses": bva.actual_expenses,
            "expense_variance": bva.expense_variance,
            "budgeted_profit": bva.budgeted_profit,
            "actual_profit": bva.actual_profit,
            "profit_variance": bva.profit_variance,
        }
        lines.append(
            ReportLine(
                section="Executive Summary",
                label="Revenue",
                amount=bva.actual_revenue,
                budget=bva.budgeted_revenue,
                variance=bva.revenue_variance,
                variance_pct=bva.revenue_variance_pct,
            )
        )
        lines.append(
            ReportLine(
                section="Executive Summary",
                label="Expenses",
                amount=bva.actual_expenses,
                budget=bva.budgeted_expenses,
                variance=bva.expense_variance,
                variance_pct=bva.expense_variance_pct,
            )
        )
        lines.append(
            ReportLine(
                section="Executive Summary",
                label="Net Profit",
                amount=bva.actual_profit,
                budget=bva.budgeted_profit,
                variance=bva.profit_variance,
                variance_pct=bva.profit_variance_pct,
            )
        )
        for row in bva.by_department:
            lines.append(
                ReportLine(
                    section=f"Department ({row.line_type})",
                    label=row.name,
                    amount=row.actual,
                    budget=row.budgeted,
                    variance=row.variance,
                    variance_pct=row.variance_pct,
                    notes=row.status,
                )
            )
        for row in bva.by_category:
            lines.append(
                ReportLine(
                    section=f"Category ({row.line_type})",
                    label=row.name,
                    amount=row.actual,
                    budget=row.budgeted,
                    variance=row.variance,
                    variance_pct=row.variance_pct,
                    notes=row.status,
                )
            )
        if bva.missing_budget_message:
            notes.append(bva.missing_budget_message)

    return ReportResponse(
        report_type=report_type,
        title=title,
        company_id=company.id,
        company_name=company.name,
        is_demo=company.is_demo,
        currency=selected_currency,
        start_date=start_date,
        end_date=end_date,
        generated_at=generated_at,
        summary=summary,
        lines=lines,
        methodology_notes=notes,
    )


def render_report_csv(report: ReportResponse) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["SmartLedger Financial Report", report.title])
    writer.writerow(["Company", report.company_name])
    writer.writerow(["Data Mode", "DEMO DATA" if report.is_demo else "IMPORTED DATA"])
    writer.writerow(["Period", f"{report.start_date.isoformat()} to {report.end_date.isoformat()}"])
    writer.writerow(["Currency", report.currency])
    writer.writerow(["Generated At (UTC)", report.generated_at.strftime("%Y-%m-%d %H:%M:%S UTC")])
    writer.writerow([])

    if report.report_type == "budget_variance":
        writer.writerow(["Section", "Line Item", f"Budget ({report.currency})", f"Actual ({report.currency})", f"Variance ({report.currency})", "Variance %", "Status / Notes"])
        for line in report.lines:
            writer.writerow([
                line.section,
                line.label,
                line.budget or "",
                line.amount or "",
                line.variance or "",
                f"{line.variance_pct}%" if line.variance_pct is not None else "N/A",
                line.notes or "",
            ])
    else:
        writer.writerow(["Section", "Line Item", f"Amount ({report.currency})", "Notes"])
        for line in report.lines:
            writer.writerow([line.section, line.label, line.amount or "", line.notes or ""])

    writer.writerow([])
    writer.writerow(["Methodology Notes"])
    for note in report.methodology_notes:
        writer.writerow([note])

    return buf.getvalue().encode("utf-8-sig")


def render_report_pdf(report: ReportResponse) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "SLTitle",
        parent=styles["Heading1"],
        fontSize=16,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=4,
    )
    meta_style = ParagraphStyle(
        "SLMeta",
        parent=styles["Normal"],
        fontSize=9,
        textColor=colors.HexColor("#475569"),
        leading=13,
    )
    note_style = ParagraphStyle(
        "SLNote",
        parent=styles["Normal"],
        fontSize=8,
        textColor=colors.HexColor("#64748B"),
        leading=11,
    )

    story = [
        Paragraph(f"SmartLedger — {report.title}", title_style),
        Paragraph(
            f"<b>Company:</b> {report.company_name} &nbsp;|&nbsp; "
            f"<b>Mode:</b> {'DEMO DATA' if report.is_demo else 'IMPORTED DATA'}<br/>"
            f"<b>Period:</b> {report.start_date.isoformat()} to {report.end_date.isoformat()} &nbsp;|&nbsp; "
            f"<b>Currency:</b> {report.currency} &nbsp;|&nbsp; "
            f"<b>Generated (UTC):</b> {report.generated_at.strftime('%Y-%m-%d %H:%M:%S UTC')}",
            meta_style,
        ),
        Spacer(1, 10),
    ]

    if report.report_type == "budget_variance":
        table_data = [
            ["Section", "Line Item", f"Budget ({report.currency})", f"Actual ({report.currency})", "Variance", "Var %", "Notes"]
        ]
        for line in report.lines:
            table_data.append([
                line.section,
                line.label,
                line.budget or "-",
                line.amount or "-",
                line.variance or "-",
                f"{line.variance_pct}%" if line.variance_pct is not None else "N/A",
                line.notes or "",
            ])
        col_widths = [34 * mm, 38 * mm, 24 * mm, 24 * mm, 22 * mm, 16 * mm, 20 * mm]
    else:
        table_data = [["Section", "Line Item", f"Amount ({report.currency})", "Notes"]]
        for line in report.lines:
            table_data.append([line.section, line.label, line.amount or "-", line.notes or ""])
        col_widths = [42 * mm, 56 * mm, 34 * mm, 46 * mm]

    tbl = Table(table_data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 8.5),
                ("FONTSIZE", (0, 1), (-1, -1), 8),
                ("ALIGN", (2, 0), (2, -1), "RIGHT"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(tbl)
    story.append(Spacer(1, 10))
    story.append(Paragraph("<b>Methodology & Audit Notes</b>", meta_style))
    for note in report.methodology_notes:
        story.append(Paragraph(f"• {note}", note_style))

    doc.build(story)
    return buf.getvalue()
