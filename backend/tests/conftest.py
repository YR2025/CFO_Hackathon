from __future__ import annotations

import asyncio
import uuid
from collections.abc import Generator
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models import Base, Company, CompanyMembership, User


class InProcessTestClient:
    """Synchronous wrapper around httpx.AsyncClient + ASGITransport (pure in-memory, zero sockets)."""

    def __init__(self, asgi_app: Any):
        self._app = asgi_app

    def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        async def _run() -> httpx.Response:
            transport = httpx.ASGITransport(app=self._app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
                return await ac.request(method, url, **kwargs)

        return asyncio.run(_run())

    def get(self, url: str, **kwargs: Any) -> httpx.Response:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs: Any) -> httpx.Response:
        return self.request("POST", url, **kwargs)

    def put(self, url: str, **kwargs: Any) -> httpx.Response:
        return self.request("PUT", url, **kwargs)

    def patch(self, url: str, **kwargs: Any) -> httpx.Response:
        return self.request("PATCH", url, **kwargs)

    def delete(self, url: str, **kwargs: Any) -> httpx.Response:
        return self.request("DELETE", url, **kwargs)


@pytest.fixture()
def db_session(tmp_path: Path) -> Generator[Session, None, None]:
    db_file = tmp_path / "test_smartledger.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, class_=Session)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def client(db_session: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[InProcessTestClient, None, None]:
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    settings = get_settings()
    monkeypatch.setattr(settings, "upload_dir", str(upload_dir))
    monkeypatch.setattr(settings, "backup_dir", str(backup_dir))
    monkeypatch.setattr(settings, "auto_seed_demo", False)

    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    try:
        yield InProcessTestClient(app)
    finally:
        app.dependency_overrides.clear()


def create_user_and_company(
    db: Session,
    email: str,
    company_name: str,
    base_currency: str = "EGP",
    is_demo: bool = False,
) -> tuple[User, Company, dict[str, str]]:
    user = User(
        email=email,
        full_name=f"User {email.split('@')[0]}",
        password_hash=hash_password("TestPass123!"),
        is_active=True,
    )
    db.add(user)
    db.flush()

    company = Company(
        name=company_name,
        slug=f"{company_name.lower().replace(' ', '-')}-{uuid.uuid4().hex[:6]}",
        base_currency=base_currency,
        fiscal_year_start_month=1,
        is_demo=is_demo,
    )
    db.add(company)
    db.flush()

    db.add(CompanyMembership(company_id=company.id, user_id=user.id, role="owner"))
    db.commit()
    db.refresh(user)
    db.refresh(company)

    token = create_access_token(str(user.id), {"email": user.email})
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Company-Id": str(company.id),
    }
    return user, company, headers
