from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import Transaction
from tests.conftest import create_user_and_company


def test_strict_multi_tenant_isolation_across_endpoints(client: TestClient, db_session: Session):
    _, company_a, headers_a = create_user_and_company(db_session, "alice@tenanta.com", "Tenant Alpha", "EGP")
    _, company_b, headers_b = create_user_and_company(db_session, "bob@tenantb.com", "Tenant Beta", "EGP")

    tx_a = Transaction(
        company_id=company_a.id,
        transaction_date=date(2026, 6, 1),
        type="revenue",
        description="Confidential Alpha Contract",
        amount=Decimal("250000.00"),
        currency="EGP",
        status="posted",
        payment_status="paid",
    )
    tx_b = Transaction(
        company_id=company_b.id,
        transaction_date=date(2026, 6, 1),
        type="revenue",
        description="Confidential Beta Contract",
        amount=Decimal("99000.00"),
        currency="EGP",
        status="posted",
        payment_status="paid",
    )
    db_session.add_all([tx_a, tx_b])
    db_session.commit()

    # Tenant A sees only Tenant A
    res_a = client.get("/api/v1/analytics/overview?start_date=2026-06-01&end_date=2026-06-30", headers=headers_a)
    assert res_a.status_code == 200
    assert res_a.json()["total_revenue"] == "250000.00"

    # Tenant A cannot pass Tenant B's X-Company-Id
    cross_headers = {
        "Authorization": headers_a["Authorization"],
        "X-Company-Id": str(company_b.id),
    }
    res_forbidden = client.get("/api/v1/analytics/overview", headers=cross_headers)
    assert res_forbidden.status_code == 403

    # Tenant A cannot fetch Tenant B's transaction detail by UUID even with Tenant A's company header
    res_tx_leak = client.get(f"/api/v1/transactions/{tx_b.id}", headers=headers_a)
    assert res_tx_leak.status_code == 404

    # Tenant B's transactions list contains only Tenant B
    res_list_b = client.get("/api/v1/transactions", headers=headers_b)
    assert res_list_b.status_code == 200
    items_b = res_list_b.json()["items"]
    assert len(items_b) == 1
    assert items_b[0]["description"] == "Confidential Beta Contract"
