from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect as sa_inspect, text

from app.api.v1 import analytics, auth, cfo_agent, companies, data_management, data_sources, local_ai, reports, transactions
from app.core.config import get_settings
from app.core.database import SessionLocal, engine
from app.core.logging import configure_logging
from app.models import Base
from app.services.demo_seed import seed_demo_environment
from app.services.importer import backfill_cash_entries_for_transactions
from app.services.local_ai import get_local_ai_service

settings = get_settings()
configure_logging(settings.log_level)


def _ensure_local_sqlite_columns() -> None:
    """Safely add new nullable columns for pre-existing local SQLite quick-start DBs."""
    if engine.dialect.name != "sqlite":
        return
    expected_additions = {
        "import_jobs": [
            ("dataset_type", "VARCHAR(40)"),
            ("ai_suggested_mapping", "JSON"),
            ("ai_assistance_metadata", "JSON"),
            ("transform_options", "JSON"),
            ("reconciliation_summary", "JSON"),
        ],
        "import_errors": [
            ("severity", "VARCHAR(16) NOT NULL DEFAULT 'error'"),
            ("suggested_correction", "TEXT"),
        ],
        "accounts": [
            ("source_id", "CHAR(32)"),
            ("import_job_id", "CHAR(32)"),
            ("source_row_id", "VARCHAR(160)"),
            ("raw_metadata", "JSON"),
        ],
        "budgets": [
            ("source_id", "CHAR(32)"),
            ("import_job_id", "CHAR(32)"),
        ],
        "budget_lines": [
            ("source_id", "CHAR(32)"),
            ("import_job_id", "CHAR(32)"),
            ("source_row_id", "VARCHAR(160)"),
            ("deduplication_key", "VARCHAR(255)"),
            ("raw_metadata", "JSON"),
        ],
    }
    inspector = sa_inspect(engine)
    existing_tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        for table_name, cols in expected_additions.items():
            if table_name not in existing_tables:
                continue
            existing_cols = {c["name"] for c in inspector.get_columns(table_name)}
            for col_name, col_ddl in cols:
                if col_name not in existing_cols:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_ddl}"))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Enforce local-first deployment policy & required local AI startup check
    get_local_ai_service().verify_startup_requirements()
    # Ensure schema exists for local quick-start; production deployments should run `alembic upgrade head`.
    Base.metadata.create_all(bind=engine)
    _ensure_local_sqlite_columns()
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
        "deployment_mode": settings.smartledger_deployment_mode,
        "local_ai_enabled": settings.local_ai_enabled,
        "deterministic_only": True,
    }


prefix = settings.api_v1_prefix
app.include_router(auth.router, prefix=prefix)
app.include_router(companies.router, prefix=prefix)
app.include_router(analytics.router, prefix=prefix)
app.include_router(transactions.router, prefix=prefix)
app.include_router(data_sources.router, prefix=prefix)
app.include_router(data_management.router, prefix=prefix)
app.include_router(local_ai.router, prefix=prefix)
app.include_router(reports.router, prefix=prefix)
app.include_router(cfo_agent.router, prefix=prefix)

# Serve built frontend SPA when available (enables single-port public tunnel or unified deployment)
from pathlib import Path as _Path
from fastapi import HTTPException as _HTTPException
from fastapi.responses import FileResponse as _FileResponse
from fastapi.staticfiles import StaticFiles as _StaticFiles

_FRONTEND_DIST = _Path(__file__).resolve().parents[2] / "frontend" / "dist"
if (_FRONTEND_DIST / "index.html").is_file():
    if (_FRONTEND_DIST / "assets").is_dir():
        app.mount("/assets", _StaticFiles(directory=str(_FRONTEND_DIST / "assets")), name="frontend-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def _serve_spa(full_path: str):
        if full_path.startswith("api/") or full_path in {"health", "docs", "openapi.json", "redoc"}:
            raise _HTTPException(status_code=404, detail="Not found")
        candidate = (_FRONTEND_DIST / full_path).resolve()
        if full_path and candidate.is_file() and _FRONTEND_DIST.resolve() in candidate.parents:
            return _FileResponse(str(candidate))
        return _FileResponse(str(_FRONTEND_DIST / "index.html"))
