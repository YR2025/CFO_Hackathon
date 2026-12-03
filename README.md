# CFO_Hackathon
autonomous CFO project for hackathon competition

# SmartLedger — Phase 1 Deterministic Financial Intelligence Platform

SmartLedger is the deterministic financial data foundation of a future Autonomous CFO platform. **Phase 1 contains strictly zero AI, LLM, or autonomous agent features.** All ingestion, validation, storage, financial KPI computation, variance analysis, and reporting are 100% deterministic, auditable, and traceable to underlying source records.

## Core Architecture & Principles

- **Deterministic Decimal Financial Logic**: All monetary columns use SQL `NUMERIC(18, 2)` and Python `decimal.Decimal` (`ROUND_HALF_UP`). Floating-point arithmetic is never used for financial calculations.
- **Full Row-Level Traceability**: Every transaction and cash flow entry stores `source_id`, `import_job_id`, `source_row_id`, `deduplication_key`, and `raw_metadata`.
- **No Silent Discards**: Invalid and duplicate rows are rejected explicitly and persisted in `import_errors` with row number, field name, error code, and explanation.
- **Strict Currency Isolation**: Default base currency is `EGP` with multi-currency support (`USD`, `EUR`, `GBP`, `SAR`, `AED`). Currencies are never mixed or summed without an explicit conversion policy.
- **Strict Multi-Tenant Isolation**: Every tenant table carries `company_id`, enforced via JWT authentication and `company_memberships` authorization on every endpoint.
- **Explicit Demo vs Live Separation**: Demo data is isolated to an explicit Demo company (`is_demo = true`) with a persistent **DEMO MODE** banner. Live companies start clean with informative empty states.
- **Read-Only External SQL Security**: PostgreSQL and MySQL connectors enforce session-level read-only transactions, encrypt credentials at rest with Fernet, validate connections before saving, never expose secrets in responses or logs, and allow only catalog-verified allowlisted tables and columns.

## Project Folder Structure

```text
SmartLedger/
├── .env.example                 # Environment variable placeholders
├── docker-compose.yml           # PostgreSQL 16 + FastAPI backend + React frontend
├── README.md
├── docs/
│   ├── api.md                   # REST API reference
│   └── kpi-definitions.md       # Deterministic financial KPI formulas
├── backend/
│   ├── alembic.ini              # Alembic migration config
│   ├── alembic/versions/        # Initial 15-table PostgreSQL/SQLAlchemy schema
│   ├── requirements.txt
│   ├── pytest.ini
│   ├── sample_data/             # Sample CSV files for testing file imports
│   ├── app/
│   │   ├── main.py              # FastAPI application entrypoint
│   │   ├── core/                # Config, database, JWT/Fernet security, redacting logs
│   │   ├── models/              # 15 normalized SQLAlchemy 2.0 models
│   │   ├── schemas/             # Pydantic v2 schemas
│   │   ├── services/            # Analytics, Excel/CSV importer, SQL connector, Reports, Demo seed
│   │   └── api/v1/              # Auth, Companies/Settings, Analytics, Transactions, Data Sources, Reports
│   └── tests/                   # Automated pytest suite
└── frontend/
    ├── package.json
    ├── vite.config.ts
    ├── tailwind.config.js
    └── src/
        ├── types/api.ts         # Strongly typed API contracts
        ├── lib/                 # Typed API client and currency/date formatters
        ├── context/             # AuthContext & AppContext (company, date range, currency)
        ├── components/          # AppShell, Sidebar, TopBar, DemoBanner, KpiCard, Charts, Wizards
        └── pages/               # Overview, Revenue, Expenses, Cash Flow, Budget vs Actual,
                                 # Transactions, Data Sources, Reports, Settings, Login
```

## Environment Variables

Copy `.env.example` to `.env` and populate secrets before running in production:

| Variable | Description | Example |
|---|---|---|
| `DATABASE_URL` | PostgreSQL connection URL from host (port `5433` maps to container `5432`; inside Docker Compose the backend uses `postgres:5432`) | `postgresql+psycopg://smartledger:password@localhost:5433/smartledger` |
| `JWT_SECRET_KEY` | Strong random secret for signing JWT access tokens | `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `ENCRYPTION_KEY` | Valid 32-byte url-safe base64 Fernet key for SQL credentials at rest | `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| `CORS_ORIGINS` | Comma-separated allowed frontend origins | `http://localhost:5173,http://127.0.0.1:5173` |
| `UPLOAD_DIR` | Staged Excel/CSV file storage path | `./storage/uploads` |
| `AUTO_SEED_DEMO` | Automatically provision the explicit Demo company + empty Live company on startup (`false` in production) | `true` |
| `VITE_API_BASE_URL` | Backend API base URL used by the Vite frontend | `http://localhost:8001/api/v1` |

## Port Allocation

To avoid conflicts with other local services on default ports (`8000`, `5432`):

| Service | Host Port | Docker Container Port | URL / Connection |
|---|---|---|---|
| **Frontend (React/Vite)** | `5173` | `5173` | `http://localhost:5173` |
| **Backend (FastAPI)** | `8001` | `8000` | `http://localhost:8001` (`/health`, `/docs`, `/api/v1`) |
| **PostgreSQL 16** | `5433` | `5432` | Host: `localhost:5433` / Docker internal: `postgres:5432` |

## Local Setup Instructions

### Option A: Docker Compose (PostgreSQL 16 + Backend + Frontend)

```bash
cp .env.example .env
docker compose up --build
```

- Frontend: `http://localhost:5173`
- Backend Health Check: `http://localhost:8001/health`
- Backend API & Swagger OpenAPI Docs: `http://localhost:8001/docs`
- PostgreSQL (from host): `localhost:5433` (internal container-to-container: `postgres:5432`)

### Option B: Manual Local Development

#### 1. Backend (FastAPI + Alembic + PostgreSQL/SQLite)

```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt

# Run Alembic database migrations (uses DATABASE_URL from .env or defaults to local dev SQLite)
alembic upgrade head

# Start FastAPI server on port 8001
uvicorn app.main:app --reload --port 8001
```

Interactive OpenAPI documentation is served at `http://localhost:8001/docs` and health check at `http://localhost:8001/health`.

#### 2. Frontend (React + TypeScript + Vite)

```bash
cd frontend
cp .env.example .env   # sets VITE_API_BASE_URL=http://localhost:8001/api/v1
npm install
npm run dev
```

Open `http://localhost:5173`.

### Demo Credentials (Explicit Demo Mode)

When `AUTO_SEED_DEMO=true`, click **Launch Explicit Demo Workspace (EGP)** on the login screen, or sign in with:
- **Email**: `cfo@smartledger.demo`
- **Password**: `SmartLedgerDemo2026!`

This provisions two clearly labeled companies:
1. **Nile Commerce Technologies (DEMO)** — 12 months of deterministic EGP financial data (plus 2 USD records demonstrating currency isolation).
2. **Atlas Advisory Group (LIVE)** — An empty non-demo company ready for uploading `backend/sample_data/sample_transactions.csv` and `backend/sample_data/sample_cash_flow.csv`.

## Running Automated Tests

```bash
cd backend
pytest
```

Frontend typecheck and production build verification:

```bash
cd frontend
npm run typecheck
npm run build
```
