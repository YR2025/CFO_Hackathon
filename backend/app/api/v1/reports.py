from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import TenantContext, get_tenant_context
from app.core.database import get_db
from app.schemas.reports import ReportResponse, ReportType
from app.services.reports import build_report, render_report_csv, render_report_pdf

router = APIRouter(prefix="/reports", tags=["Reports & Exports"])


def _resolve_dates(start_date: date | None, end_date: date | None) -> tuple[date, date]:
    today = date.today()
    s = start_date or date(today.year, 1, 1)
    e = end_date or date(today.year, 12, 31)
    if e < s:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="end_date must be >= start_date.")
    return s, e


@router.get("/{report_type}", response_model=ReportResponse)
def get_report_preview(
    report_type: ReportType,
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    currency: str | None = Query(default=None, min_length=3, max_length=3),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    s, e = _resolve_dates(start_date, end_date)
    return build_report(db, ctx.company, report_type, s, e, currency)


@router.get("/{report_type}/export")
def export_report(
    report_type: ReportType,
    format: str = Query(default="csv", pattern="^(csv|pdf)$"),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    currency: str | None = Query(default=None, min_length=3, max_length=3),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    s, e = _resolve_dates(start_date, end_date)
    report = build_report(db, ctx.company, report_type, s, e, currency)
    filename_base = f"smartledger_{report_type}_{ctx.company.slug}_{s.isoformat()}_{e.isoformat()}_{report.currency}"

    if format == "pdf":
        pdf_bytes = render_report_pdf(report)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename_base}.pdf"'},
        )

    csv_bytes = render_report_csv(report)
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename_base}.csv"'},
    )
