# SmartLedger — Local-First Deterministic Financial Intelligence Platform

SmartLedger is the local-first, deterministic financial data foundation of an Autonomous CFO platform. All financial storage, validation, reconciliation, KPI computation, P&L / variance analysis, and reporting are **100% deterministic, auditable, and traceable** to underlying source records.

SmartLedger runs **strictly on local or on-premise infrastructure** with zero required cloud services and zero external AI APIs. Optional on-premise **Ollama** AI assistance is available strictly for advisory data preparation (column mapping hints, validation error explanations, and post-import summaries), while deterministic validation and `Decimal` calculations always remain the sole financial authority.

## Key Features & Principles

- **Deterministic Decimal Financial Logic**: All monetary columns use SQL `NUMERIC(18, 2)` and Python `decimal.Decimal` (`ROUND_HALF_UP`). Floating-point arithmetic is never used for financial calculations. Includes structured P&L reporting (operating profit, non-operating income, adjustments, and net profit), cash flow analytics, and budget-vs-actual variance tracking.
- **Flexible Multi-Dataset Import Engine**: 9-step progressive-disclosure Excel/CSV import wizard supporting **Transactions**, **Bank Statements**, **Budgets**, and **Chart of Accounts**, featuring multi-sheet inspection, confidence-scored column mapping, reusable mapping profiles, strict date/decimal/currency normalization, 3-tier validation (`valid` / `warning` / `invalid` + duplicate protection), per-currency reconciliation summaries, rejected-row CSV exports, and safe batch rollback with post-import modification protection.
- **Full Row-Level Traceability**: Imported transactions, cash flow entries, accounts, and budget lines store `source_id`, `import_job_id`, `source_row_id`, `deduplication_key` (where applicable), and `raw_metadata`.
- **No Silent Discards**: Invalid and duplicate rows are rejected explicitly and persisted in `import_errors` with row number, severity, field name, error code, explanation, and suggested correction.
- **Optional On-Premise Local AI (Ollama)**: Strictly localhost / private-LAN data-prep assistant using only file headers and a bounded row sample (`LOCAL_AI_MAX_SAMPLE_ROWS=5`). Enforces zero cloud endpoints, degrades cleanly to deterministic rules when disabled or unavailable, and never bypasses validation or alters financial figures.
- **Local-First Data Management & Audit Trail**: Owner/admin-protected financial data clearing, demo workspace reset (`is_demo = true` enforced), and full workspace reset with automatic redacted JSON backups (`BACKUP_DIR`), active-import concurrency locks, and persisted audit logs (`data_management_audit_logs`).
- **Strict Currency Isolation**: Default base currency is `EGP` with multi-currency support (`USD`, `EUR`, `GBP`, `SAR`, `AED`). Currencies are never mixed or summed without an explicit conversion policy.
- **Strict Multi-Tenant Isolation**: Every tenant table carries `company_id`, enforced via JWT authentication and `company_memberships` role authorization (`owner`, `admin`, `editor`, `viewer`) on every endpoint.
- **Explicit Demo vs Live Separation**: Demo data is isolated to an explicit Demo company (`is_demo = true`) with a persistent **DEMO MODE** banner. Live companies start clean with informative empty states.
- **Read-Only External SQL Security**: PostgreSQL and MySQL connectors enforce session-level read-only transactions, encrypt credentials at rest with Fernet, validate connections before saving, never expose secrets in responses or logs, and allow only catalog-verified allowlisted tables and columns.

## Tech Stack

| Layer | Technologies |
|---|---|
| **Backend** | Python 3.13 (Docker), FastAPI, Uvicorn, SQLAlchemy 2.0, Alembic, Pydantic v2 (`pydantic-settings`), `pandas`, `openpyxl`, `reportlab`, `httpx`, `cryptography` (Fernet), `PyJWT` |
| **Database & Connectors** | PostgreSQL 16 (`psycopg[binary]`), SQLite (local quick-start & tests), external read-only PostgreSQL & MySQL (`pymysql`) connectors |
| **Frontend** | Node.js 22 (Docker), React 18, TypeScript 5.6, Vite 5.4, React Router 6, Tailwind CSS 3.4, Recharts 2.13, `lucide-react` |
| **Local AI (Optional)** | Ollama (`ollama/ollama:latest`, e.g., `qwen2.5:1.5b` / `qwen2.5:3b`) via Docker Compose `--profile ai` or on-premise internal network — zero cloud AI SDKs |
| **Testing & Infrastructure** | `pytest` (backend unit, API, audit, and golden-dataset oracle suites), Node built-in test runner (`node --test`) for frontend UI verification, Docker Compose (`docker-compose.yml` & `docker-compose.prod.yml`) |

## Project Folder Structure

```text
SmartLedger/
├── .env.example                              # Local-first environment variable placeholders
├── docker-compose.yml                        # Lean 8 GB dev stack (PostgreSQL 16 + Backend + Frontend + optional --profile ai Ollama)
├── docker-compose.prod.yml                   # Air-gapped / on-premise production server stack
├── README.md
├── docs/
│   ├── api.md                                # REST API reference
│   ├── kpi-definitions.md                    # Deterministic financial KPI formulas
│   ├── financial-kpi-audit-definitions.md    # Financial KPI audit specification
│   ├── financial-accuracy-audit-report.md    # Financial accuracy audit report
│   ├── flexible-import-architecture.md       # Multi-dataset import engine architecture
│   ├── flexible-import-implementation-report.md
│   ├── local-offline-installation.md         # Local-first & air-gapped offline installation guide
│   ├── security-and-privacy.md               # Zero-cloud privacy & data sovereignty architecture
│   └── local-first-implementation-report.md
├── backend/
│   ├── Dockerfile                            # Python 3.13-slim backend image
│   ├── alembic.ini                           # Alembic migration config
│   ├── alembic/versions/                     # Migrations: 0001 initial schema, 0002 flexible import engine, 0003 data mgmt & local AI
│   ├── requirements.txt
│   ├── pytest.ini
│   ├── sample_data/
│   │   ├── sample_transactions.csv
│   │   ├── sample_cash_flow.csv
│   │   └── templates/                        # CSV templates (transactions, bank statements, budgets, chart of accounts)
│   ├── app/
│   │   ├── main.py                           # FastAPI entrypoint, routers, startup privacy/AI verification
│   │   ├── core/                             # Config, database, JWT/Fernet security, redacting logs
│   │   ├── models/                           # 18 normalized SQLAlchemy 2.0 models (incl. audit & local AI config)
│   │   ├── schemas/                          # Pydantic v2 schemas (analytics, auth, company, data_management, ingestion, reports)
│   │   ├── services/
│   │   │   ├── import_engine/                # Registry, inspector, mapper, transformer, validator, persistence/rollback
│   │   │   ├── local_ai/                     # Privacy guard, Ollama provider, schemas, advisory service
│   │   │   ├── data_management.py            # Backups, safe financial clear, demo/full reset, import locks
│   │   │   ├── analytics.py                  # Deterministic Decimal KPI & variance engine
│   │   │   ├── importer.py                   # Legacy/SQL ingestion helpers & cash entry backfill
│   │   │   ├── sql_connector.py              # Read-only PostgreSQL/MySQL connector
│   │   │   ├── reports.py                    # Financial report & PDF/CSV generator
│   │   │   └── demo_seed.py                  # Deterministic demo environment seeder
│   │   └── api/v1/                           # Auth, Companies, Analytics, Transactions, Data Sources, Data Management, Local AI, Reports
│   └── tests/
│       ├── fixtures/golden/                  # Golden CSV/XLSX/JSON audit datasets & expected results
│       └── test_*.py                         # Automated pytest suites (KPIs, audit oracles, flexible import, data mgmt, local AI, security)
└── frontend/
    ├── Dockerfile                            # Node 22-alpine frontend image
    ├── .env.example                          # Frontend VITE_API_BASE_URL placeholder
    ├── package.json
    ├── vite.config.ts
    ├── tailwind.config.js
    ├── tests/
    │   └── financial_ui_verification.test.mjs # Frontend financial UI verification tests
    └── src/
        ├── types/api.ts                      # Strongly typed API contracts
        ├── lib/                              # Typed API client and currency/date formatters
        ├── context/                          # AuthContext & AppContext (company, date range, currency)
        ├── components/
        │   ├── charts/                       # Recharts financial visualizations
        │   ├── imports/                      # FileImportWizard (9-step + optional Local AI), SqlConnectorWizard
        │   ├── layout/                       # AppShell, Sidebar, TopBar, DemoBanner, PageHeader
        │   ├── settings/                     # DataManagementPanel, LocalAIManagementPanel
        │   └── ui/                           # Badge, KpiCard, Overlays, States
        └── pages/                            # Overview, Revenue, Expenses, Cash Flow, Budget vs Actual,
                                              # Transactions, Data Sources, Reports, Settings, Login
```

## Environment Variables

Copy `.env.example` to `.env` and replace all placeholder secrets before running in production:

| Variable | Description | Default / Example |
|---|---|---|
| `APP_ENV` | Application environment (`development` / `production`) | `development` |
| `SMARTLEDGER_DEPLOYMENT_MODE` | Enforces strictly local-first policy (`local` blocks external cloud AI endpoints) | `local` |
| `POSTGRES_USER` | PostgreSQL username used by Docker Compose | `smartledger` |
| `POSTGRES_PASSWORD` | PostgreSQL password used by Docker Compose | `CHANGE_ME_STRONG_POSTGRES_PASSWORD` |
| `POSTGRES_DB` | PostgreSQL database name | `smartledger` |
| `DATABASE_URL` | SQLAlchemy DB URL (host PostgreSQL on port `5433`, or SQLite default for local quick-start) | `postgresql+psycopg://smartledger:...@127.0.0.1:5433/smartledger` |
| `JWT_SECRET_KEY` | Strong random secret (32+ chars) for signing JWT access tokens | `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `ENCRYPTION_KEY` | Valid 32-byte url-safe base64 Fernet key for SQL credentials at rest | `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| `CORS_ORIGINS` | Comma-separated allowed frontend origins | `http://localhost:5173,http://127.0.0.1:5173` |
| `UPLOAD_DIR` | Staged Excel/CSV upload directory | `./storage/uploads` |
| `BACKUP_DIR` | Local pre-destructive JSON backup directory | `./storage/backups` |
| `AUTO_SEED_DEMO` | Auto-provision explicit Demo company + empty Live company on startup (`false` in prod) | `true` |
| `LOCAL_AI_ENABLED` | Enable optional on-premise Ollama data-prep assistance | `false` (dev) / `true` (prod) |
| `LOCAL_AI_REQUIRED_ON_STARTUP` | Fail backend startup if local AI is unreachable or model is missing | `false` (dev) / `true` (prod) |
| `LOCAL_AI_PROVIDER` | Local AI runtime provider | `ollama` |
| `LOCAL_AI_BASE_URL` | Localhost or private-LAN Ollama URL (`http://ollama:11434` inside Docker) | `http://127.0.0.1:11434` |
| `LOCAL_AI_MODEL` | Installed Ollama model tag (`qwen2.5:1.5b` for 8 GB dev, `qwen2.5:3b` for prod) | `qwen2.5:1.5b` |
| `LOCAL_AI_TIMEOUT_SECONDS` | Per-request Ollama timeout in seconds | `45` |
| `LOCAL_AI_MAX_CONCURRENCY` | Maximum concurrent local AI requests | `1` |
| `LOCAL_AI_NUM_CTX` | Ollama context window tokens | `2048` |
| `LOCAL_AI_NUM_PREDICT` | Maximum Ollama output tokens | `512` |
| `LOCAL_AI_KEEP_ALIVE` | Idle unload window for Ollama model memory | `2m` |
| `LOCAL_AI_MAX_SAMPLE_ROWS` | Maximum sample rows sent alongside headers to local AI | `5` |
| `LOCAL_AI_ALLOW_PRIVATE_LAN` | Allow private RFC1918 LAN Ollama hosts in addition to localhost | `true` |
| `VITE_API_BASE_URL` | Backend API base URL used by the Vite frontend | `http://localhost:8001/api/v1` |
| `SMARTLEDGER_BIND_HOST` | Host bind address for production Compose exposed ports | `127.0.0.1` |

## Port Allocation

All dev Compose ports bind strictly to `127.0.0.1` and avoid conflicts with default ports (`8000`, `5432`):

| Service | Host Port (Dev) | Container Port | Notes |
|---|---|---|---|
| **Frontend (React/Vite)** | `127.0.0.1:5173` | `5173` | `http://localhost:5173` |
| **Backend (FastAPI)** | `127.0.0.1:8001` | `8000` | `http://localhost:8001` (`/health`, `/docs`, `/api/v1`) |
| **PostgreSQL 16** | `127.0.0.1:5433` | `5432` | Internal network only in `docker-compose.prod.yml` |
| **Ollama (Optional AI)** | `127.0.0.1:11434` | `11434` | Started only with `--profile ai` in dev; internal only in prod |

## Setup & Installation

### Prerequisites

- **Docker Compose setup:** Docker Engine & Docker Compose v2
- **Manual local development:** Python 3.11+ (3.13 used in Docker) and Node.js 20+ (22 used in Docker)

### Option A: Docker Compose (Recommended)

#### 1. Standard Lean Development Startup (Minimal RAM, AI Stopped)

```bash
cp .env.example .env
docker compose up -d --build
```

- Frontend: `http://localhost:5173`
- Backend Health Check: `http://localhost:8001/health`
- Backend API & Swagger OpenAPI Docs: `http://localhost:8001/docs`
- PostgreSQL (from host): `127.0.0.1:5433` (internal container-to-container: `postgres:5432`)

#### 2. Optional Local AI Startup (`--profile ai`)

```bash
docker compose --profile ai up -d
# Pull a lightweight quantized model once into the local Ollama volume:
docker exec -it smartledger-ollama ollama pull qwen2.5:1.5b
```

Then open **Settings → Local AI & Models**, test the Ollama connection (`http://ollama:11434` inside Docker or `http://127.0.0.1:11434` on host), and enable Local AI assistance.

#### 3. On-Premise / Offline Production Deployment

For dedicated company servers and air-gapped environments using `docker-compose.prod.yml`:

```bash
docker compose -f docker-compose.prod.yml up -d
```

See [docs/local-offline-installation.md](docs/local-offline-installation.md) for offline image/model packaging, GGUF import, and server hardware profiles.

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
1. **Nile Commerce Technologies (DEMO)** — Deterministic EGP financial data (plus USD records demonstrating strict currency isolation).
2. **Atlas Advisory Group (LIVE)** — An empty non-demo company ready for uploading `backend/sample_data/sample_transactions.csv`, `backend/sample_data/sample_cash_flow.csv`, or the templates under `backend/sample_data/templates/`.

## Running Automated Tests

Backend test suite (`pytest.ini` configures `tests/`):

```bash
cd backend
pytest
```

Frontend typecheck, UI verification tests, and production build:

```bash
cd frontend
npm run typecheck
node --test tests/financial_ui_verification.test.mjs
npm run build
```

## Documentation

- [REST API Reference](docs/api.md)
- [Deterministic KPI Definitions](docs/kpi-definitions.md)
- [Financial KPI Audit Definitions](docs/financial-kpi-audit-definitions.md) & [Accuracy Audit Report](docs/financial-accuracy-audit-report.md)
- [Flexible Import Engine Architecture](docs/flexible-import-architecture.md) & [Implementation Report](docs/flexible-import-implementation-report.md)
- [Local-First & Offline Installation Guide](docs/local-offline-installation.md)
- [Local-First Security & Privacy Architecture](docs/security-and-privacy.md)
- [Local-First Implementation Report](docs/local-first-implementation-report.md)
