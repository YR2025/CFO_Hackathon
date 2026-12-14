##SmartLedger —- On-Premise Financial Intelligence & Autonomous CFO Agent

SmartLedger is a local-first, on-premise financial intelligence platform combining a **deterministic `Decimal` accounting & analytics core** with an **evidence-verified Autonomous CFO Agent**.

> **TL;DR** — SmartLedger is an on-premise CFO assistant built so an AI never invents a number.
> Calculations are deterministic (`Decimal`), every claim is tied to a tool-call evidence ID (`E1..En`),
> and a pure-code verifier rejects figures it cannot trace to evidence. Bilingual (EN / عربي RTL).
> No cloud AI APIs.

### Quick Demo

```bash
cp .env.example .env
docker compose up -d --build
# open http://localhost:5173 → "Launch Explicit Demo Workspace (EGP)"
```

Built for finance teams, controllers, FP&A analysts, and SMB/mid-market leadership who require strict data sovereignty, SmartLedger ingests financial records from Excel/CSV files and read-only SQL databases, computes auditable KPIs and variance bridges with zero floating-point drift, and provides bilingual (**English & Arabic**) autonomous root-cause investigations, multi-agent Boardroom analysis, Scenario Lab modeling, and safe human-in-the-loop approvals—without ever sending financial data to external cloud AI APIs.

---

## Table of Contents

- [A. Project Overview](#a-project-overview)
- [B. Main Features](#b-main-features)
- [Design Decisions & Scope](#design-decisions--scope)
- [C. Architecture](#c-architecture)
- [D. Technology Stack](#d-technology-stack)
- [E. Hardware Requirements](#e-hardware-requirements)
- [F. Local AI Configuration (Optional Ollama)](#f-local-ai-configuration-optional-ollama)
- [G. Installation and Setup](#g-installation-and-setup)
- [H. Environment Variables](#h-environment-variables)
- [I. Database and Migrations](#i-database-and-migrations)
- [J. Project Structure](#j-project-structure)
- [K. API and Testing](#k-api-and-testing)
- [L. Troubleshooting](#l-troubleshooting)
- [M. Security Notes](#m-security-notes)
- [Supporting Documentation](#supporting-documentation)

---

## A. Project Overview

### Business Problem
Finance teams frequently struggle with fragmented spreadsheets, delayed month-end variance explanations, and strict confidentiality rules that prohibit uploading ledgers to cloud LLM APIs. Generic AI chatbots hallucinate financial numbers and cannot trace claims back to posted ledger rows.

### What SmartLedger Solves
SmartLedger separates **financial truth** from **narrative reasoning**:
- Every monetary figure is stored as SQL `NUMERIC(18, 2)` and calculated deterministically in Python using `decimal.Decimal` (`ROUND_HALF_UP`).
- Every Autonomous CFO Agent claim, finding, chat reply, and Executive Report metric is backed by persisted read-only tool call evidence (`E1..En`) and checked by a **pure-code numeric Evidence Verifier**.
- The platform runs **100% locally / on-premise** via Docker Compose. Local AI (Ollama) is strictly optional—when disabled or unavailable, the entire application and CFO Agent execute deterministically with zero external network calls.

### Who It Is Designed For
- **CFOs & Executive Leadership**: Executive KPI overview, profit-bridge waterfalls, Boardroom deliberation memos, and bilingual in-app Executive Reports.
- **FP&A Analysts & Controllers**: Flexible Excel/CSV & read-only SQL ingestion, budget-vs-actual variance tracking, Scenario Lab simulations, and row-level transaction traceability.
- **Engineering & Security Teams**: Self-hosted Docker stack, strict multi-tenant RBAC, encrypted connector credentials, and zero cloud AI dependencies.

---

## B. Main Features

- **Financial Overview & Deterministic Analytics**:
  - Revenue, Expenses, Operating Profit, Net Profit, Net Profit Margin, Cash Flow (inflows, outflows, opening/closing balance strictly derived from `cash_flow_entries`), Accounts Receivable/Payable, and Budget vs Actual variance.
  - Strict single-currency isolation (`EGP`, `USD`, `EUR`, `GBP`, `SAR`, `AED`)—currencies are never mixed silently.
  - TopBar reporting period picker with isolated draft/apply state, date validation (`start <= end`), and `localStorage` persistence across navigation and reloads.
- **Flexible Multi-Dataset Ingestion & Read-Only SQL Connectors**:
  - Multi-step Excel/CSV import wizard supporting **Transactions**, **Bank Statements**, **Budgets**, and **Chart of Accounts**, with multi-sheet inspection, mapping profiles, validation tiers, duplicate protection, per-currency reconciliation, and safe batch rollback.
  - Read-only external PostgreSQL and MySQL connectors with Fernet-encrypted credentials at rest and allowlisted table/column sync.
- **Autonomous CFO Agent Workspace (`/cfo-agent`)**:
  - **Asynchronous Investigation Runs**: Bounded multi-step investigations (`POST /api/v1/cfo-agent/runs`) with live progress polling, cooperative cancellation, run history, and full child-entity persistence.
  - **Sequential Multi-Agent Boardroom**: Four specialized executive perspectives (**CFO**, **Growth Director**, **Risk Officer**, **Operations Director**) executed sequentially (`concurrency = 1`), followed by a deterministic **Moderator Memo** with code-computed `consensus_pct`, disagreements, and explicit modeling assumptions.
  - **23 Registered Read-Only Financial Tools & Evidence Drawer**: Canonical tool registry (`GET /api/v1/cfo-agent/tools`) with an expandable **Registered Financial Tools** catalog on the Dashboard and clickable `E1..En` evidence chips opening raw tool inputs, outputs, metrics, and record IDs.
  - **Evidence-Verified Bilingual CFO Chat**: Descriptive, diagnostic, and prescriptive financial Q&A in **English and Arabic**, with explicit abstention for missing departments/periods, strict evidence-backed `ACTUAL` / `ESTIMATED` / `SIMULATED` / `UNCLASSIFIED` classification badges, and persisted tenant-scoped history.
  - **Proactive Insights & Findings**: Deterministic top-3 financial insights (`GET /api/v1/cfo-agent/insights?lang=en|ar`) and severity-tagged findings linked directly to evidence.
  - **Scenario Lab (Zero LLM)**: Direct execution of 8 statistical & operations-research tools: **What-If**, **Monte Carlo** (`seed=42`, P5/Median/P95 & target probability), **Holt Linear Trend Forecast** (CI80 band), **LP Budget Optimization**, **Sensitivity Analysis**, **Pareto 80/20**, **SPC I-MR Anomaly Detection**, and **ROI Analysis**.
  - **Human-in-the-Loop Approval Workflow**: Actionable recommendations (`create_budget_alert`, `flag_transactions_for_review`, `review_vendor_contract`, `export_audit_pack`) require explicit `admin`/`owner` approval; approved actions execute only non-ledger allowlisted operations with `409 Conflict` double-decision protection.
  - **Interactive 7-Section In-App Executive Report**: Replaces legacy CFO Agent PDF generation with an interactive bilingual (**English LTR / Arabic RTL**) report covering Executive Summary, Financial Performance, Key Findings, Risk Assessment, Boardroom Analysis, Recommendations, and Assumptions & Limitations, preserving the selected language across refreshes. *(Note: Phase 1 deterministic financial statements on `/reports` continue to support CSV and PDF export.)*
- **Full-App Bilingual Support (`EN / عربي` RTL) & Polished Executive UI**:
  - Global **EN / عربي** toggle in the `TopBar` (`AppContext` + `i18n.ts` + `i18nDom.ts`) that switches the entire web interface to Arabic (`dir="rtl"`) with logical CSS alignment, colorful tone-accented `KpiCard`s, and localized CFO Agent warnings.
- **Role-Based Access Control (RBAC) & Tenant Isolation**:
  - Multi-tenant workspaces scoped by `company_id` + `X-Company-Id` header and `company_memberships` roles (`owner`, `admin`, `analyst`, `viewer`), with clean state reset on company switching.
  - Explicit **DEMO** vs **LIVE** workspace separation and safe Data Management tools (redacted backups, clear financial data, demo/full reset).

---

## Design Decisions & Scope

- **Single currency per workspace (intentional).** There is no FX conversion. Currencies are isolated (`EGP`, `USD`, `EUR`, `GBP`, `SAR`, `AED`) so figures are never mixed silently.
- **"Autonomous" means bounded and evidence-gated.** Runs are limited by `CFO_AGENT_MAX_STEPS`, `CFO_AGENT_MAX_TOOL_CALLS` and a hard timeout (`CFO_AGENT_RUN_TIMEOUT_SECONDS`). All tools are read-only; the agent never writes to the ledger.
- **Verifier scope.** The verifier checks that numbers in claims match cited tool evidence. It does not validate causal wording; causal statements are limited to what the evidence tools compute (e.g., variance bridges and waterfalls).
- **Local AI is optional.** With `LOCAL_AI_ENABLED=false` the full application, including the Boardroom, runs deterministically with zero outbound Ollama calls.

---

## C. Architecture

```mermaid
flowchart TB
    User["Finance User / Browser (EN / AR RTL)"]
    FE["Frontend: React 18 + TypeScript + Vite<br/>(Port 5173)"]
    API["Backend: FastAPI REST API + Auth/RBAC<br/>(Host Port 8001 -> Container 8000)"]

    subgraph Core["Deterministic Financial Core (Decimal)"]
        Analytics["Analytics & Variance Engine"]
        Ingest["Flexible Import Engine &<br/>Read-Only SQL Connector"]
        Reports["Phase 1 CSV/PDF Statements"]
    end

    subgraph Agent["Autonomous CFO Agent Runtime"]
        Planner["Intent Planner & Language Detector (EN/AR)"]
        Registry["23 Read-Only Financial & OR/Stats Tools"]
        Verifier["Pure-Code Numeric Evidence Verifier"]
        Synth["Deterministic Synthesizer"]
        Boardroom["Sequential Boardroom<br/>(CFO -> Growth -> Risk -> Ops -> Moderator)"]
        Approvals["Safe Non-Ledger Approval Executor"]
    end

    DB[("PostgreSQL 16<br/>SQLAlchemy 2.0 + Alembic<br/>(Host Port 5433 -> Container 5432)")]
    Ollama["Optional Local Ollama<br/>(--profile ai, Port 11434)<br/>Strictly Localhost / Internal Network"]

    User --> FE
    FE -->|JWT + X-Company-Id| API
    API --> Core
    API --> Agent
    Planner --> Registry
    Registry --> Analytics
    Registry --> DB
    Core --> DB
    Agent --> DB
    Planner -.->|"Optional phrasing only<br/>when LOCAL_AI_ENABLED=true"| Ollama
    Boardroom -.->|"Optional claim drafting<br/>strictly verified"| Ollama
    Ollama -.-> Verifier
    Verifier --> Synth
    Synth --> Boardroom
    Boardroom --> Approvals
```

### Key Architectural Guarantees
1. **Deterministic Calculations Are the Sole Authority**: All KPIs, waterfalls, forecasts, LP allocations, and Monte Carlo simulations are executed by backend Python tools using `Decimal` and deterministic algorithms—never trusted to LLM arithmetic. Every LLM-generated claim is checked by `verifier.py` against cited tool evidence (`E1..En`); unverified numbers are rejected, logged in `verifier_events`, and replaced with verified deterministic templates.
2. **Strict Tenant Isolation**: `company_id` is always injected from authenticated `TenantContext` (`JWT` + `company_memberships`). Tool payloads and API requests attempting to supply `company_id` are rejected (`400`/`422`).
3. **Zero Direct LLM Ledger Mutation**: All 23 CFO Agent tools are strictly read-only. Recommendations never alter `transactions`, `cash_flow_entries`, `accounts`, or `budgets`; approved actions execute only allowlisted non-ledger tasks (alerts, flags, review notes, JSON audit packs) with `ledger_mutated: false`.

---

## D. Technology Stack

Verified directly from `backend/Dockerfile`, `backend/requirements.txt`, `frontend/Dockerfile`, `frontend/package.json`, and `docker-compose.yml`:

| Layer | Technologies & Versions |
|---|---|
| **Backend** | Python `3.13-slim` (Docker), FastAPI `>=0.115.0`, Uvicorn `>=0.32.0`, SQLAlchemy `>=2.0.35`, Alembic `>=1.13.3`, Pydantic `>=2.9.0`, `pydantic-settings >=2.5.0`, `email-validator >=2.2.0`, `pandas >=2.2.3`, `openpyxl >=3.1.5`, `reportlab >=4.2.5` (Phase 1 statements), `httpx >=0.27.2`, `cryptography >=43.0.0` (Fernet), `PyJWT >=2.9.0` |
| **Database & Connectors** | PostgreSQL `16-alpine` (`psycopg[binary] >=3.2.0`), SQLite (local tests / quick-start fallback), external read-only PostgreSQL & MySQL (`pymysql >=1.1.1`) connectors |
| **Frontend** | Node.js `22-alpine` (Docker), React `^18.3.1`, TypeScript `^5.6.3`, Vite `^5.4.11`, React Router `^6.28.0`, Tailwind CSS `^3.4.15`, Recharts `^2.13.3`, `lucide-react ^0.460.0` |
| **Local AI (Optional)** | Ollama (`ollama/ollama:latest`, default tag `qwen2.5:1.5b` in dev / `qwen2.5:3b` in prod Compose) — zero cloud AI SDKs |
| **Testing & Infrastructure** | `pytest >=8.3.3` (backend), Node.js built-in test runner (`node --test`) + `esbuild` SSR rendering (frontend), Docker Compose v2 (`docker-compose.yml` & `docker-compose.prod.yml`) |

---

## E. Hardware Requirements

SmartLedger runs comfortably **without a GPU** and **without Ollama** in deterministic mode (`LOCAL_AI_ENABLED=false`). Hardware requirements scale depending on whether you enable Docker Compose and optional local Ollama inference:

| Component | Minimum (App Only — No Local AI) | Recommended (Normal Dev + Docker) | Recommended (With Local Ollama AI) |
|---|---|---|---|
| **CPU** | Modern 4-core CPU | Ryzen 5 / Intel Core i5 (4–6+ cores) | Modern 6–8+ core CPU (or GPU-accelerated host) |
| **RAM** | **8 GB** *(constrained dev environment; close other apps)* | **16 GB** | **16 GB–32 GB** |
| **GPU** | Not required | Not required | Optional (NVIDIA GPU improves inference latency) |
| **VRAM** | Not required | Not required | **6 GB+** helpful for small quantized models *(not a guarantee for every model)* |
| **Storage** | 10 GB free minimum | 20 GB+ free SSD | 25 GB+ free SSD (Docker images + local model weights) |
| **OS** | Windows 11 (Docker Desktop + WSL2) or Linux/macOS | Windows 11 (Docker Desktop + WSL2) or Linux | Linux (with NVIDIA Container Toolkit if using GPU) or Windows 11 + WSL2 |

### Important Resource Notes
- **Deterministic mode requires zero Ollama and zero GPU**: With `LOCAL_AI_ENABLED=false` (the default in `.env.example` and `docker-compose.yml`), Docker allocates conservative limits (`postgres`: 512 MB, `backend`: 512 MB, `frontend`: 384 MB) and all analytics, Scenario Lab tools, investigations, Boardroom synthesis, and bilingual chat run deterministically in under 1 second.
- **8 GB RAM is constrained, not recommended**: On an 8 GB host running Windows 11 + WSL2 + Docker Desktop + browser, available memory is tight—keep Ollama disabled (`docker compose up -d` without `--profile ai`) and close unnecessary applications.
- **Running Docker + PostgreSQL + Frontend + Backend + Ollama together**: Adding the optional `ollama` container (`mem_limit: 2560m` in dev Compose) increases memory pressure significantly. Local AI speed and memory usage depend on model size, quantization (e.g., Q4_K_M), context window (`LOCAL_AI_NUM_CTX`), available system RAM/VRAM, and CPU vs GPU offloading—**having 6 GB VRAM is helpful for small quantized models but does not guarantee that any specific model or context size will fit**.

---

## F. Local AI Configuration (Optional Ollama)

SmartLedger enforces a strict **zero-cloud-AI policy** (`SMARTLEDGER_DEPLOYMENT_MODE=local`). Public/cloud AI endpoints are blocked at validation time.

### Deterministic-Only Mode (Default — Zero Outbound Probes)
By default, `.env.example` and `docker-compose.yml` set:
```env
LOCAL_AI_ENABLED=false
LOCAL_AI_REQUIRED_ON_STARTUP=false
```
**Safety Precedence Rule:** Process/environment `LOCAL_AI_ENABLED=false` is a **hard server-level override**. Even if a company's database row (`local_ai_configs.enabled`) is `true`, the backend keeps effective Local AI disabled, reports `status: "disabled"`, and makes **zero outbound HTTP requests to Ollama**. Existing DB rows are never silently overwritten.

### Enabling Optional Local AI & Downloading the Model (`qwen2.5:1.5b`)

1. **Option 1 — Docker Compose `--profile ai` (Recommended for Docker):**
   Ensure `.env` exists (copied from `.env.example`), set `LOCAL_AI_ENABLED=true` and `LOCAL_AI_BASE_URL=http://ollama:11434`, then start the stack with the `ai` profile and pull the model once into the persistent `smartledger_ollama_models` volume:
   ```bash
   docker compose --profile ai up -d --build
   docker exec -it smartledger-ollama ollama pull qwen2.5:1.5b
   docker exec -it smartledger-ollama ollama list
   ```

2. **Option 2 — Host-Installed Ollama (Native Python / Local Dev):**
   - **Install Ollama:** Download and install from [https://ollama.com/download](https://ollama.com/download) (Windows, macOS, or Linux: `curl -fsSL https://ollama.com/install.sh | sh`).
   - **Pull and verify the model** (`qwen2.5:1.5b` recommended, or `qwen2.5:0.5b` for lightweight 8 GB RAM / CPU hosts):
     ```bash
     # Recommended:
     ollama pull qwen2.5:1.5b
     # Or lightweight (~400 MB) for constrained hosts:
     ollama pull qwen2.5:0.5b
     ollama list
     ```
     *(If Ollama is not already running as a background service, start it with `ollama serve` and verify `curl http://127.0.0.1:11434/api/tags`.)*
   - **Enable in `.env`:** Copy `.env.example` to `.env` in the project root (not `.env.example` alone), set:
     ```env
     LOCAL_AI_ENABLED=true
     LOCAL_AI_BASE_URL=http://127.0.0.1:11434
     LOCAL_AI_MODEL=qwen2.5:0.5b   # or qwen2.5:1.5b (must match `ollama list`)
     ```
     *(Use `LOCAL_AI_BASE_URL=http://host.docker.internal:11434` if the backend runs in Docker while Ollama runs on the host. If running without PostgreSQL locally, set `DATABASE_URL=sqlite:///./storage/smartledger_dev.db`.)*
   - **Restart the backend server** (`Ctrl + C` in the backend terminal, then re-run `uvicorn`) so it reads the updated `.env`.

3. Verify connectivity in the UI under **Settings → Local AI & Models** (`Test Ollama Connection`) or via `GET /api/v1/local-ai/health`. If Ollama later stops or times out, SmartLedger degrades gracefully to `deterministic_fallback` mode without crashing.

For air-gapped offline installation and GGUF import instructions, see [docs/local-offline-installation.md](docs/local-offline-installation.md).

---

## G. Installation and Setup

### 1. Prerequisites
- **Docker Compose setup (recommended)**: Docker Desktop (with WSL2 enabled on Windows 11) or Docker Engine + Docker Compose v2 on Linux/macOS.
- **Manual local development (optional)**: Python `3.11+` (`3.13` used in Docker) and Node.js `20+` (`22` used in Docker).

### 2. Clone the Repository
```bash
git clone https://github.com/YR2025/CFO_Hackathon.git
cd CFO_Hackathon
```

### 3. Configure `.env`
```bash
# macOS / Linux / Git Bash:
cp .env.example .env

# Windows PowerShell:
Copy-Item .env.example .env
```
Edit `.env` and replace the placeholder secrets (`POSTGRES_PASSWORD`, `JWT_SECRET_KEY`, `ENCRYPTION_KEY`) before any non-local or shared deployment. You can generate safe keys locally with Python:
```bash
python -c "import secrets; print('JWT_SECRET_KEY=' + secrets.token_urlsafe(48))"
python -c "from cryptography.fernet import Fernet; print('ENCRYPTION_KEY=' + Fernet.generate_key().decode())"
```

### 4. Start Docker Desktop / WSL2 (Windows)
Ensure Docker Desktop is running and the WSL2 backend is healthy (`docker info`).

### 5. Build and Start Services
**Standard lean startup (PostgreSQL 16 + Backend + Frontend, deterministic mode, no Ollama):**
```bash
docker compose up -d --build
```

**Optional startup with Local Ollama AI (`--profile ai`):**
```bash
docker compose --profile ai up -d --build
docker exec -it smartledger-ollama ollama pull qwen2.5:1.5b
```

**Port Allocation (all dev ports bind strictly to `127.0.0.1`; port `8000` is never used on the host):**

| Service | Container Name | Host URL / Port | Container Port |
|---|---|---|---|
| **Frontend** | `smartledger-frontend` | `http://localhost:5173` | `5173` |
| **Backend API** | `smartledger-backend` | `http://localhost:8001` | `8000` |
| **PostgreSQL 16** | `smartledger-postgres` | `127.0.0.1:5433` | `5432` |
| **Ollama (optional)** | `smartledger-ollama` | `127.0.0.1:11434` | `11434` |

### 6. Verify Health
```bash
# Check container status
docker compose ps

# Check backend health endpoint
curl http://localhost:8001/health
```
Expected response (fields may vary slightly by version):
```json
{
  "status": "ok",
  "service": "SmartLedger",
  "deployment_mode": "local",
  "local_ai_enabled": false,
  "deterministic_only": true
}
```

### 7. Access the Application & API Docs
- **Frontend Web App**: `http://localhost:5173`
- **Swagger / OpenAPI Docs**: `http://localhost:8001/docs`
- **Demo workspace** (when `AUTO_SEED_DEMO=true`): use **Launch Explicit Demo Workspace (EGP)** on the login page. Demo credentials must be changed for any shared or public deployment.

### 8. Stop Services Safely (Preserving Database Data)
```bash
docker compose down
```
> **Warning:** Do **not** pass `-v` (`docker compose down -v`), as `-v` deletes the `smartledger_pgdata` and `smartledger_ollama_models` volumes.

### 9. Run Tests
See [Section K. API and Testing](#k-api-and-testing) for exact backend, frontend, typecheck, and build commands.

### Alternative: Manual Local Development (Without Docker)
**Terminal 1 — Backend (port `8001`):**
```powershell
# Windows PowerShell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```
```bash
# macOS / Linux
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

**Terminal 2 — Frontend (port `5173`):**
```bash
cd frontend
npm install
npm run dev
```

**Restarting after editing `.env`:**
1. Click inside the running backend terminal window and press `Ctrl + C` to stop Uvicorn.
2. Re-run `python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001` (or `docker compose up -d --force-recreate backend` if using Docker).

### Unified Single-URL Serving & Instant Public Sharing (No Credit Card Required)
When `frontend/dist` is built with a relative API base URL (`VITE_API_BASE_URL=/api/v1`), FastAPI (`backend/app/main.py`) automatically serves both the React SPA and the REST API on port `8001`:
```powershell
# 1. Build frontend for unified serving (Windows PowerShell)
cd frontend
$env:VITE_API_BASE_URL="/api/v1"; npm run build

# 2. Start backend (serves both UI and /api/v1/* on http://127.0.0.1:8001)
cd ..\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001

# 3. Optional: expose publicly via Cloudflare Quick Tunnel (no account or card needed)
winget install Cloudflare.cloudflared
cloudflared tunnel --url http://127.0.0.1:8001
```
> ⚠️ **Demo use only.** The Cloudflare Quick Tunnel exposes the app to the internet and is an outbound connection, outside the on-premise guarantee. Change the demo password first, stop the tunnel when done, and never use it with real financial data.

*(A ready-to-upload 12-row demo Excel workbook is also included at `backend/sample_data/SmartLedger_Hackathon_Demo_2026.xlsx`.)*

For dedicated on-premise production servers, inspect `docker-compose.prod.yml` and [docs/local-offline-installation.md](docs/local-offline-installation.md).

---

## H. Environment Variables

Sourced from `.env.example` and `backend/app/core/config.py`:

| Variable | Purpose | Required / Optional | Safe Example Value |
|---|---|---|---|
| `APP_ENV` | Application environment (`development` / `production`) | Optional | `development` |
| `SMARTLEDGER_DEPLOYMENT_MODE` | Enforces local-first privacy policy (`local` blocks cloud AI URLs) | Optional | `local` |
| `POSTGRES_USER` | PostgreSQL username for Compose | Required (Compose) | `smartledger` |
| `POSTGRES_PASSWORD` | PostgreSQL password for Compose | Required (Prod) | `CHANGE_ME_STRONG_POSTGRES_PASSWORD` |
| `POSTGRES_DB` | PostgreSQL database name | Optional | `smartledger` |
| `DATABASE_URL` | SQLAlchemy DB URL (overridden inside Compose to `@postgres:5432`) | Required (Manual) | `postgresql+psycopg://smartledger:CHANGE_ME@127.0.0.1:5433/smartledger` |
| `JWT_SECRET_KEY` | Random 32+ char secret for signing JWT access tokens | Required (Prod) | `CHANGE_ME_AT_LEAST_32_CHARS_RANDOM_SECRET` |
| `ENCRYPTION_KEY` | 32-byte URL-safe base64 Fernet key for encrypting SQL connector credentials | Required (Prod) | `CHANGE_ME_FERNET_KEY` |
| `CORS_ORIGINS` | Comma-separated allowed frontend origins | Optional | `http://localhost:5173,http://127.0.0.1:5173` |
| `UPLOAD_DIR` | Directory for staged Excel/CSV uploads | Optional | `./storage/uploads` |
| `BACKUP_DIR` | Directory for pre-destructive JSON backups & audit packs | Optional | `./storage/backups` |
| `AUTO_SEED_DEMO` | Seed explicit Demo + empty Live companies on startup (`false` in prod) | Optional | `true` |
| `LOCAL_AI_ENABLED` | Master switch for local Ollama (`false` hard-disables all Ollama calls) | Optional | `false` |
| `LOCAL_AI_REQUIRED_ON_STARTUP` | Fail backend startup if local AI is enabled but unreachable/missing | Optional | `false` |
| `LOCAL_AI_PROVIDER` | Local AI runtime provider | Optional | `ollama` |
| `LOCAL_AI_BASE_URL` | Localhost or private-LAN Ollama URL (`http://ollama:11434` inside Docker) | Optional | `http://127.0.0.1:11434` |
| `LOCAL_AI_MODEL` | Ollama model tag to use when Local AI is enabled | Optional | `qwen2.5:1.5b` |
| `LOCAL_AI_TIMEOUT_SECONDS` | Per-request Ollama timeout (seconds) | Optional | `45` |
| `LOCAL_AI_MAX_CONCURRENCY` | Max concurrent local AI requests (`1` recommended on constrained hosts) | Optional | `1` |
| `LOCAL_AI_NUM_CTX` | Ollama context token window | Optional | `2048` |
| `LOCAL_AI_NUM_PREDICT` | Max generated tokens per Ollama call | Optional | `512` |
| `LOCAL_AI_KEEP_ALIVE` | Idle unload window for Ollama model memory | Optional | `2m` |
| `LOCAL_AI_MAX_SAMPLE_ROWS` | Max file sample rows sent for AI import assistance | Optional | `5` |
| `LOCAL_AI_ALLOW_PRIVATE_LAN` | Allow private RFC1918 LAN Ollama hosts in addition to localhost | Optional | `true` |
| `CFO_AGENT_MAX_STEPS` | Max investigation plan steps per CFO Agent run | Optional | `6` |
| `CFO_AGENT_MAX_TOOL_CALLS` | Max tool calls per CFO Agent run | Optional | `10` |
| `CFO_AGENT_RUN_TIMEOUT_SECONDS` | Hard timeout per CFO Agent run (seconds) | Optional | `120` |
| `CFO_AGENT_LLM_CALL_TIMEOUT_SECONDS` | Per-call LLM timeout inside CFO Agent (seconds) | Optional | `30` |
| `CFO_AGENT_TOOL_OUTPUT_MAX_CHARS` | Max serialized tool output size before structure-preserving compaction | Optional | `12000` |
| `CFO_AGENT_DEMO_MODE` | Enables optional `?demo=1` verifier wrong-number demonstration trigger | Optional | `false` |
| `CFO_AGENT_DEFAULT_LANGUAGE` | Default language (`en` or `ar`) when prompt/query has no explicit language | Optional | `en` |
| `VITE_API_BASE_URL` | Backend v1 API URL consumed by Vite frontend | Optional | `http://localhost:8001/api/v1` |
| `SMARTLEDGER_BIND_HOST` | Host bind IP for production Compose ports | Optional | `127.0.0.1` |

---

## I. Database and Migrations

SmartLedger uses **PostgreSQL 16** with **SQLAlchemy 2.0** (26 normalized tables) and **Alembic** migrations located in `backend/alembic/versions/`:
1. `20261201_0001_initial_schema.py` — Core multi-tenant ledger, users, memberships, dimensions, transactions, cash flow, budgets, and ingestion tables.
2. `20261208_0002_flexible_import_engine.py` — Multi-dataset import engine columns, mapping profiles, and row traceability.
3. `20261208_0003_local_first_data_mgmt_and_ai.py` — `data_management_audit_logs` and `local_ai_configs`.
4. `20261210_0004_cfo_agent_tables.py` — 8 CFO Agent tables (`cfo_agent_runs`, `cfo_agent_plan_steps`, `cfo_agent_tool_calls`, `cfo_agent_agent_messages`, `cfo_agent_findings`, `cfo_agent_recommendations`, `cfo_agent_approvals`, `cfo_agent_chat_messages`) plus active-run uniqueness guard.

### Automatic Startup Execution
`backend/Dockerfile` runs migrations automatically before starting Uvicorn:
```sh
alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### Inspecting Migration Status
```bash
# Inside running Docker backend container
docker exec smartledger-backend alembic current
docker exec smartledger-backend alembic heads
```
Both should report `20261210_0004 (head)`.

### Protecting Persistent Data
- PostgreSQL data persists in the named Docker volume `smartledger_pgdata`.
- Always stop containers with `docker compose down` (never `docker compose down -v`).
- When pulling new migrations, rebuild the backend image (`docker compose up -d --build backend`) so the container contains the latest migration scripts.

---

## J. Project Structure

```text
SmartLedger/
├── .env.example                                # Safe environment variable template
├── .gitignore                                  # Excludes .env, *.db, *.tsbuildinfo, build artifacts
├── docker-compose.yml                          # Dev stack (Postgres 5433, Backend 8001, Frontend 5173, optional --profile ai Ollama)
├── docker-compose.prod.yml                     # On-premise / air-gapped production stack
├── README.md
├── docs/
│   ├── api.md                                  # REST API reference (Phase 1 + Local AI + 13 CFO Agent endpoints)
│   ├── kpi-definitions.md                      # Canonical deterministic KPI formulas
│   ├── financial-kpi-audit-definitions.md      # Financial KPI audit spec
│   ├── financial-accuracy-audit-report.md      # Phase 1 accuracy audit report
│   ├── flexible-import-architecture.md         # Multi-dataset import engine architecture
│   ├── local-offline-installation.md           # Offline / air-gapped installation guide
│   ├── security-and-privacy.md                 # Zero-cloud privacy & data sovereignty architecture
│   ├── TEAM_PARALLEL_DEVELOPMENT_GUIDE.md      # Architecture & parallel delivery guide
│   ├── P1_agent_runtime.md ... P5_data_qa_demo.md  # CFO Agent track design & QA specs
│   └── qa/                                     # Golden results, demo runbook, integration audit & matrices
├── backend/
│   ├── Dockerfile                              # Python 3.13-slim (runs alembic upgrade head + uvicorn)
│   ├── alembic.ini
│   ├── alembic/versions/                       # Migrations 0001 -> 0004
│   ├── requirements.txt
│   ├── pytest.ini
│   ├── sample_data/                            # Sample CSVs, import templates, and Delta demo datasets
│   ├── app/
│   │   ├── main.py                             # FastAPI app, routers, CORS, /health, startup checks
│   │   ├── core/                               # config.py, database.py, security.py, logging.py
│   │   ├── models/                             # 26 SQLAlchemy 2.0 models (incl. 8 CFO Agent tables)
│   │   ├── schemas/                            # Pydantic v2 request/response contracts (incl. cfo_agent.py)
│   │   ├── api/v1/                             # auth, companies, analytics, transactions, data_sources,
│   │   │                                       # data_management, local_ai, reports, cfo_agent
│   │   └── services/
│   │       ├── analytics.py                    # Deterministic Decimal KPI & variance engine
│   │       ├── reports.py                      # Phase 1 CSV/PDF financial statement generator
│   │       ├── import_engine/                  # Multi-dataset Excel/CSV ingestion & rollback
│   │       ├── sql_connector.py                # Read-only external PostgreSQL/MySQL connector
│   │       ├── data_management.py              # Backups, safe financial clear, demo/workspace reset
│   │       ├── local_ai/                       # Privacy guard, Ollama provider, precedence service
│   │       └── cfo_agent/                      # Autonomous CFO Agent engine:
│   │           ├── runtime.py                  # Bounded investigation loop + deterministic fallback
│   │           ├── planner.py                  # Intent & period planner (calendar-aware)
│   │           ├── language.py                 # Deterministic zero-LLM EN/AR language detection
│   │           ├── verifier.py                 # Pure-code numeric & evidence verifier
│   │           ├── synthesizer.py              # Bilingual evidence-backed findings/recommendations/summary
│   │           ├── agents.py & boardroom.py    # Sequential 4-role Boardroom + Moderator Memo
│   │           ├── chat.py & insights.py       # Bilingual financial chat & proactive insights
│   │           ├── approval_service.py         # Safe allowlisted non-ledger approval execution
│   │           ├── repository.py               # Tenant-scoped CFO Agent persistence
│   │           ├── tool_registry.py            # Canonical registry of 23 read-only tools
│   │           └── tools/                      # Overview, revenue/expense, cashflow/budget, PnL,
│   │                                           # transactions, waterfall, stats, and scenario tools
│   └── tests/                                  # Pytest suites (isolated SQLite tmp_path fixtures)
└── frontend/
    ├── Dockerfile                              # Node 22-alpine (Vite dev server)
    ├── package.json
    ├── vite.config.ts
    ├── tsconfig.json
    ├── tests/                                  # *.test.mjs — CFO Agent, Executive Report, Date Picker, Auth,
    │                                           # and Phase 1 financial UI verification tests
    └── src/
        ├── App.tsx                             # Router & protected layout
        ├── types/api.ts                        # Strongly typed backend API contracts
        ├── lib/                                # api.ts (error formatting), cfoAgentApi.ts, dateRange.ts, format.ts
        ├── context/                            # AuthContext, AppContext (persisted dateRange, company, currency)
        ├── components/
        │   ├── cfo_agent/                      # AgentPlanTimeline, BoardroomPanel, ChatPanel, EvidenceDrawer,
        │   │                                   # FindingsPanel, InsightsCard, ObjectiveLauncher,
        │   │                                   # RecommendationsApprovalQueue, RegisteredToolsSummary,
        │   │                                   # ReportPreview (7-section EN/AR), RunHistoryList,
        │   │                                   # ScenarioLab, ToolCallsPanel, WaterfallChart, helpers.ts
        │   ├── charts/                         # Recharts visualizations
        │   ├── imports/                        # FileImportWizard, SqlConnectorWizard
        │   ├── layout/                         # AppShell, Sidebar, TopBar (breadcrumb + draft/apply picker), DemoBanner
        │   ├── settings/                       # DataManagementPanel, LocalAIManagementPanel
        │   └── ui/                             # Badge, KpiCard, Overlays, States
        └── pages/                              # Overview, Revenue, Expenses, CashFlow, BudgetVsActual,
                                                # Transactions, DataSources, Reports, CFOAgentPage, Settings, Login
```

---

## K. API and Testing

### API Documentation & CFO Agent Endpoints
- Interactive Swagger UI: `http://localhost:8001/docs`
- Full endpoint catalog: [docs/api.md](docs/api.md)
- **13 Active CFO Agent Endpoints** (`/api/v1/cfo-agent`):
  `GET /tools`, `POST /runs`, `GET /runs`, `GET /runs/{run_id}`, `POST /runs/{run_id}/cancel`, `DELETE /runs/{run_id}`, `GET /runs/{run_id}/evidence/{evidence_id}`, `POST /chat`, `GET /chat/history`, `POST /scenarios/{scenario_type}`, `GET /insights`, `GET /approvals`, `POST /approvals/{approval_id}/decision`.

### Running Backend Tests (Isolated SQLite — Never Touches PostgreSQL)
```bash
cd backend
pytest -v
```
To run the complete CFO Agent (including v1.2–v1.5 specs), Local AI, integration, and reporting suites specifically:
```bash
cd backend
pytest -v \
  tests/test_cfo_agent_language_consistency.py \
  tests/test_cfo_agent_runtime.py \
  tests/test_cfo_agent_security.py \
  tests/test_cfo_agent_tools.py \
  tests/test_cfo_agent_integration_repairs.py \
  tests/test_cfo_agent_v12_spec.py \
  tests/test_cfo_agent_v13_spec.py \
  tests/test_cfo_agent_v14_v15_spec.py \
  tests/test_p3_cfo_agent_db_and_migration.py \
  tests/test_p3_cfo_agent_m2_runtime_and_approvals.py \
  tests/test_p3_cfo_agent_m3_endpoints_and_report.py \
  tests/test_hackathon_qa_coverage.py \
  tests/test_local_ai_and_privacy.py \
  tests/test_api_transactions_and_reports.py
```

To run the CFO Agent benchmark script:
```powershell
# Windows PowerShell
cd backend
$env:PYTHONPATH="."; .\.venv\Scripts\python.exe scripts\run_benchmark.py

# macOS / Linux
cd backend
PYTHONPATH=. python3 scripts/run_benchmark.py
```
> **Known baseline findings.** Seven `test_audit_*` tests document open Phase 1 financial-audit findings (KPI drill-down URLs, AR drill-down, importer `outstanding_amount > amount`, paid-with-outstanding conservation, growth KPI fields, quarterly budget proration, cross-source CSV re-import deduplication). They are tracked in [docs/financial-accuracy-audit-report.md](docs/financial-accuracy-audit-report.md) and are planned fixes. All CFO Agent, Local AI, security, import, and reporting suites pass.

### Running Frontend Tests, Typecheck & Production Build
```bash
cd frontend
node --test tests/*.test.mjs
npm run typecheck
npm run build
```
> **Note:** `financial_ui_verification.test.mjs` includes 3 pre-existing Phase 1 `AUDIT FINDING` assertions (chart >6-slice aggregation and KPI drill-down `status=posted` filters) tracked alongside the backend audit findings in [docs/financial-accuracy-audit-report.md](docs/financial-accuracy-audit-report.md).

---

## L. Troubleshooting

| Symptom | Cause & Safe Fix |
|---|---|
| **Backend container unhealthy (`docker compose ps`)** | Inspect logs with `docker compose logs backend --tail=100`. Verify PostgreSQL is healthy first (`docker compose ps postgres`) and check `.env` variables (`DATABASE_URL`, `POSTGRES_PASSWORD`). |
| **Missing Alembic revision / `Can't locate revision identified by ...`** | Stale backend Docker image built from an older branch or commit. Rebuild from the current repository: `docker compose up -d --build backend`. Check revision with `docker exec smartledger-backend alembic current`. **Do not delete database volumes (`down -v`) as a routine fix.** |
| **PostgreSQL connection failure** | Ensure `smartledger-postgres` is healthy. From host tools, connect to `127.0.0.1:5433`; inside Docker containers, use hostname `postgres:5432`. Confirm `POSTGRES_USER` and `POSTGRES_PASSWORD` match the existing volume. |
| **Ollama unavailable or `Local AI: disabled`** | When `LOCAL_AI_ENABLED=false`, `status: "disabled"` is intentional and makes zero outbound calls. To enable Ollama in Docker, set `LOCAL_AI_ENABLED=true` and `LOCAL_AI_BASE_URL=http://ollama:11434`, start with `docker compose --profile ai up -d`, and pull the model (`docker exec -it smartledger-ollama ollama pull qwen2.5:1.5b`). |
| **CFO Agent run times out with Local AI on** | CPU-only hosts can exceed the run timeout (4 roles + moderator). Raise `CFO_AGENT_RUN_TIMEOUT_SECONDS` and `LOCAL_AI_TIMEOUT_SECONDS`, or keep `LOCAL_AI_ENABLED=false` (deterministic mode). |
| **Backend killed (OOM) on large uploads** | Raise `mem_limit` for `backend` in `docker-compose.yml` and re-run `docker compose up -d`. |
| **Port conflicts (`5173`, `8001`, `5433`, `11434`)** | SmartLedger avoids host ports `8000` and `5432` by default. If another service uses `5173`, `8001`, `5433`, or `11434`, stop the conflicting service or remap host ports in `docker-compose.yml` (and update `VITE_API_BASE_URL` / `CORS_ORIGINS` accordingly). |
| **Slow performance or OOM on 8 GB RAM hosts** | Run without the `--profile ai` Ollama container (`LOCAL_AI_ENABLED=false`), close heavy host apps, and ensure WSL2 memory limits in `%USERPROFILE%\.wslconfig` are balanced. |
| **Frontend cannot reach backend (CORS or network error)** | Confirm backend responds on `http://localhost:8001/health`, `VITE_API_BASE_URL=http://localhost:8001/api/v1`, and `CORS_ORIGINS` includes `http://localhost:5173,http://127.0.0.1:5173`. Rebuild/restart frontend if `.env` changed. |

---

## M. Security Notes

- **Multi-Tenant Isolation**: Every financial and CFO Agent table includes `company_id`. Requests require a valid JWT and verified `company_memberships` membership for `X-Company-Id`; cross-tenant lookups return `403` or `404`.
- **RBAC Enforcement**: `viewer` is strictly read-only; `analyst` can run investigations and send chat queries; `admin`/`owner` are required for approving/rejecting recommendations, deleting runs, modifying Local AI configuration, and running destructive Data Management operations.
- **Safe Human-in-the-Loop Approvals**: CFO Agent recommendations never directly modify ledger tables. Approved recommendations execute only allowlisted non-ledger actions and are protected against replay with `409 Conflict`.
- **Read-Only Tools & Prompt-Injection Containment**: All 23 CFO Agent tools are read-only; database/file text is wrapped in `<untrusted_data>` delimiters before optional local LLM calls, and pure-code `verifier.py` enforces numeric grounding.
- **Zero Cloud AI & Data Sovereignty**: `SMARTLEDGER_DEPLOYMENT_MODE=local` blocks public/cloud AI hosts; `LOCAL_AI_ENABLED=false` hard-disables all outbound Ollama requests.
- **Secrets Hygiene**: Never commit `.env`, database files (`*.db`), SQL connector credentials, or generated build artifacts (`*.tsbuildinfo`). Replace all `CHANGE_ME` placeholders before any shared or production deployment.

---

## Supporting Documentation

- [Autonomous CFO Agent Runbook (v1.5)](docs/RUNBOOK.md)
- [REST API Reference](docs/api.md)
- [Deterministic KPI Definitions](docs/kpi-definitions.md)
- [Financial KPI Audit Definitions](docs/financial-kpi-audit-definitions.md) & [Accuracy Audit Report](docs/financial-accuracy-audit-report.md)
- [Flexible Import Engine Architecture](docs/flexible-import-architecture.md) & [Implementation Report](docs/flexible-import-implementation-report.md)
- [Local-First & Offline Installation Guide](docs/local-offline-installation.md)
- [Security & Privacy Architecture](docs/security-and-privacy.md)
- [Autonomous CFO Agent Architecture & Parallel Delivery Guide](docs/TEAM_PARALLEL_DEVELOPMENT_GUIDE.md)
- CFO Agent Track Specs: [P1 Runtime](docs/P1_agent_runtime.md) · [P2 Tools](docs/P2_financial_tools.md) · [P3 Database & API](docs/P3_database_api.md) · [P4 Frontend](docs/P4_frontend.md) · [P5 QA & Demo](docs/P5_data_qa_demo.md)
- QA & Audit Artifacts: [Golden Results](docs/qa/DELTA_GOLDEN_RESULTS.md) · [Integration Audit](docs/qa/INTEGRATION_AUDIT.md) · [Test Matrix](docs/qa/INTEGRATION_TEST_MATRIX.md) · [P1/P2 Repair Report](docs/qa/P1_P2_REPAIR_REPORT.md) · [Demo Runbook](docs/qa/HACKATHON_DEMO_RUNBOOK.md)
