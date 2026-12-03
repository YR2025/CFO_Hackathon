from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import DataSource, Transaction
from tests.conftest import create_user_and_company


def test_transactions_pagination_filters_and_report_csv_pdf_exports(client: TestClient, db_session: Session):
    _, company, headers = create_user_and_company(db_session, "rep@example.com", "Report Corp", "EGP")

    src = DataSource(company_id=company.id, name="Main Ledger CSV", source_type="csv", status="active")
    db_session.add(src)
    db_session.flush()

    for i in range(1, 31):
        db_session.add(
            Transaction(
                company_id=company.id,
                transaction_date=date(2026, 1, min(i, 28)),
                type="revenue" if i % 2 == 0 else "expense",
                description=f"Ledger Entry #{i:02d}",
                amount=Decimal(f"{i * 100}.00"),
                currency="EGP",
                source_id=src.id,
                source_row_id=f"SRC-{i:03d}",
                status="posted",
                payment_status="paid",
                deduplication_key=f"k-{i}",
            )
        )
    db_session.commit()

    # Pagination page 1
    p1 = client.get("/api/v1/transactions?page=1&page_size=10&type=revenue", headers=headers)
    assert p1.status_code == 200
    body1 = p1.json()
    assert body1["total"] == 15
    assert body1["total_pages"] == 2
    assert len(body1["items"]) == 10

    # Pagination page 2
    p2 = client.get("/api/v1/transactions?page=2&page_size=10&type=revenue", headers=headers)
    assert p2.status_code == 200
    assert len(p2.json()["items"]) == 5

    # Search filter
    s = client.get("/api/v1/transactions?search=Entry%20%2314", headers=headers)
    assert s.status_code == 200
    assert s.json()["total"] == 1
    tx_id = s.json()["items"][0]["id"]

    # Transaction detail traceability
    det = client.get(f"/api/v1/transactions/{tx_id}", headers=headers)
    assert det.status_code == 200
    assert det.json()["source_name"] == "Main Ledger CSV"
    assert det.json()["source_row_id"] == "SRC-014"

    # CSV export for Profit & Loss
    csv_res = client.get(
        "/api/v1/reports/profit_and_loss/export?format=csv&start_date=2026-01-01&end_date=2026-01-31&currency=EGP",
        headers=headers,
    )
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    assert "Profit & Loss Summary" in csv_res.text
    assert "EGP" in csv_res.text

    # PDF export for Profit & Loss
    pdf_res = client.get(
        "/api/v1/reports/profit_and_loss/export?format=pdf&start_date=2026-01-01&end_date=2026-01-31&currency=EGP",
        headers=headers,
    )
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content[:4] == b"%PDF"
