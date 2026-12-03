from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import analytics, auth, companies, data_sources, reports, transactions
from app.core.config import get_settings
from app.core.database import SessionLocal, engine
from app.core.logging import configure_logging
from app.models import Base
from app.services.demo_seed import seed_demo_environment
from app.services.importer import backfill_cash_entries_for_transactions

settings = get_settings()
configure_logging(settings.log_level)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Ensure schema exists for local quick-start; production deployments should run `alembic upgrade head`.
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        if settings.auto_seed_demo:
            seed_demo_environment(db)
        backfill_cash_entries_for_transactions(db)
    yield


app = FastAPI(
    title="SmartLedger Financial Intelligence API",
    description=(
        "Phase 1 Deterministic Financial Data Platform API. "
        "Provides normalized multi-tenant ledger storage, Excel/CSV ingestion, "
        "read-only external PostgreSQL/MySQL connectors, deterministic Decimal KPI analytics, "
        "and auditable CSV/PDF financial reporting. Strictly zero AI features in Phase 1."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["System"])
def health_check():
    return {
        "status": "ok",
        "service": settings.app_name,
        "phase": 1,
        "deterministic_only": True,
    }


prefix = settings.api_v1_prefix
app.include_router(auth.router, prefix=prefix)
app.include_router(companies.router, prefix=prefix)
app.include_router(analytics.router, prefix=prefix)
app.include_router(transactions.router, prefix=prefix)
app.include_router(data_sources.router, prefix=prefix)
app.include_router(reports.router, prefix=prefix)
