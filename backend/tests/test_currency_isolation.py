from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models import Transaction
from app.services.analytics import FinancialAnalyticsService
from tests.conftest import create_user_and_company


def test_strict_currency_isolation_never_mixes_egp_and_usd(db_session: Session):
    _, company, _ = create_user_and_company(db_session, "fx@example.com", "MultiCurrency Co", "EGP")

    db_session.add_all(
        [
            Transaction(
                company_id=company.id,
                transaction_date=date(2026, 5, 10),
                type="revenue",
                description="Local EGP sale",
                amount=Decimal("100000.00"),
                currency="EGP",
                status="posted",
                payment_status="paid",
            ),
            Transaction(
                company_id=company.id,
                transaction_date=date(2026, 5, 12),
                type="revenue",
                description="Export USD sale",
                amount=Decimal("5000.00"),
                currency="USD",
                status="posted",
                payment_status="paid",
            ),
            Transaction(
                company_id=company.id,
                transaction_date=date(2026, 5, 15),
                type="expense",
                description="USD cloud vendor",
                amount=Decimal("1200.00"),
                currency="USD",
                status="posted",
                payment_status="paid",
            ),
        ]
    )
    db_session.commit()

    egp_ov = FinancialAnalyticsService.get_overview(db_session, company, date(2026, 5, 1), date(2026, 5, 31), "EGP")
    assert egp_ov.currency == "EGP"
    assert egp_ov.total_revenue == "100000.00"
    assert egp_ov.total_expenses == "0.00"
    assert egp_ov.currency_warning is not None
    assert "USD" in egp_ov.currency_warning
    assert set(egp_ov.available_currencies) >= {"EGP", "USD"}

    usd_ov = FinancialAnalyticsService.get_overview(db_session, company, date(2026, 5, 1), date(2026, 5, 31), "USD")
    assert usd_ov.currency == "USD"
    assert usd_ov.total_revenue == "5000.00"
    assert usd_ov.total_expenses == "1200.00"
    assert usd_ov.net_profit == "3800.00"
