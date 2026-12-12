> **SUPERSEDED** — المرجع الحالي: v1.3 + v1.4 + v1.5 (docs/RUNBOOK.md, docs/api.md). الملف ده تاريخي.

# SmartLedger — Autonomous CFO Agent: Team Parallel Development Guide

> **Version:** `2.0` *(One-Day Hackathon Execution Edition — Replaces v1.0 10-Day Plan)*  
> **Last Updated:** `2026-12-09`  
> **Document Status:** Official Single Source of Truth for Team Coordination, Ownership, Security & Integration  
> **Repository Audited:** `SmartLedger` (`main` branch, commit `d8f76bd`, Alembic head `20261208_0003`)  
> **Target Audience:** 5-Developer Engineering Team (Persons 1–5) & AI Coding Assistants (Antigravity)  
> **Execution Window:** Wednesday Night Prep (`2026-12-09`, 22:00–23:30) + Thursday Build & Demo Day (`2026-12-10`, 09:00–23:00; **Code Freeze at 20:00**)  
> **Deployment Model:** Strictly Local-First / On-Premise Company Server (Zero Cloud AI)

---

## 1. Document Purpose, Authority, and Source Plans

This master guide is the **binding single source of truth** governing parallel development by five engineers upgrading **SmartLedger** into **SmartLedger — Autonomous CFO Agent** under an urgent one-day hackathon deadline.

### Source-of-Truth Hierarchy

| Scope | Authoritative Document |
|---|---|
| Team-wide rules, security/privacy invariants, file ownership boundaries, shared contracts, conflict resolution, Git & integration workflow, demo acceptance criteria | **`docs/TEAM_PARALLEL_DEVELOPMENT_GUIDE.md`** *(this document, v2.0)* |
| Person-specific task breakdowns, hour-by-hour execution order, algorithm details, and demo speaking slots | The five individual one-day execution plans below |

### Five Reconciled Source Plans

1. `docs/P1_agent_runtime.md` — Person 1 (`feature/agent-runtime`): Agent Runtime, Multi-Agent Boardroom, Evidence Verifier, Chat, Insights, Intake wrapper.
2. `docs/P2_financial_tools.md` — Person 2 (`feature/financial-tools`): 21-Tool Financial & Operations-Research Tool Registry.
3. `docs/P3_database_api.md` — Person 3 (`feature/agent-database-api`): 8-Table Persistence, Migration `0004`, 14-Endpoint REST API, Safe Approval Execution, PDF Report.
4. `docs/P4_frontend.md` — Person 4 (`feature/cfo-agent-frontend`): `/cfo-agent` Workspace, 14 UI Components (Boardroom, Waterfall, Evidence Drawer, Chat, Scenario Lab, Approvals, Report Preview).
5. `docs/P5_data_qa_demo.md` — Person 5 (`feature/qa-demo`): Delta Demo Dataset, 6 Automated Test Suites, 20-Question Benchmark, Proposal Fixes, 5-Minute Live Demo & Fallback.

**Retired Schedule Notice:** The previous 10-day sprint schedule from v1.0 is **permanently retired** and replaced by the consolidated one-day execution schedule in Section 16.

**Change Control Rule:** Any change to shared contracts (Section 11) or shared-file ownership (Sections 5 & 8) requires explicit **team agreement** (Primary Owner + affected consumers + Technical Lead) before merging.

---

## 2. Project Overview and Verified Current State

SmartLedger is an existing on-premise deterministic financial intelligence platform being upgraded into **SmartLedger — Autonomous CFO Agent**. Given a financial question or decision (e.g., *"Why did profit drop?"* or *"Should we cut Marketing by 15%?"*), the platform runs a deterministic investigation, orchestrates a multi-role Boardroom debate (`CFO`, `Growth`, `Risk`, `Operations`, `Moderator`), verifies every numeric claim in pure code (`Evidence Verifier`), supports interactive Financial Chat, Scenario Lab modeling (What-if, Monte Carlo, Holt Forecast, LP Budget Optimization, Pareto, SPC), safe human-in-the-loop approvals, and auditable PDF reporting.

### 2.1 Verified Technology Stack & Repository Audit Notes

Verified directly against `backend/requirements.txt`, `backend/Dockerfile`, `frontend/package.json`, `frontend/Dockerfile`, `docker-compose.yml`, `docker-compose.prod.yml`, `backend/pytest.ini`, and current source files:

| Layer | Verified Implementation in Repository | Verified Audit Facts & Critical Notes for One-Day Build |
|---|---|---|
| **Frontend** | React `18.3.1`, TypeScript `5.6.3`, Vite `5.4.11`, Tailwind CSS `3.4.15`, Recharts `2.13.3`, React Router `6.28.0`, `lucide-react` `0.460.0` (Docker: `node:22-alpine`) | Scripts in `frontend/package.json`: `dev`, `build` (`tsc -b && vite build`), `preview`, `typecheck` (`tsc --noEmit`). Frontend tests use Node's built-in `node --test`. Recharts is already installed — zero new frontend packages needed. |
| **Backend** | Python `3.13-slim` (Docker), FastAPI `>=0.115`, Uvicorn `>=0.32`, SQLAlchemy `>=2.0.35`, Pydantic `>=2.9`, `pydantic-settings` `>=2.5`, `httpx` `>=0.27.2`, `reportlab` `>=4.2.5` | No Celery/Redis queue exists. Background runs execute via FastAPI `BackgroundTasks` using a **fresh `SessionLocal()`** (never the request session).<br>**Arabic PDF Risk:** `reportlab` is installed, but Arabic glyph shaping/RTL rendering with `DejaVuSans` must be tested tonight (`22:00–23:30`); see Conflict #7 in Section 8.2. |
| **Database** | PostgreSQL `16-alpine` (`psycopg[binary]>=3.2.0`, host port `5433`), SQLite default in `config.py` & `backend/tests/conftest.py` (`PRAGMA foreign_keys=ON`) | All 8 new tables and migration `0004` **must work on both PostgreSQL 16 and SQLite**. Partial unique index on `cfo_agent_runs(company_id)` must declare both `postgresql_where` and `sqlite_where`. |
| **Migrations** | Alembic `>=1.13.3` (`backend/alembic.ini`, `backend/alembic/env.py`) | Verified repo Alembic head: **`20261208_0003`** (`0001` → `0002` → `0003`). Live PostgreSQL `alembic current` on each developer's computer: **NEEDS WORKSTATION VERIFICATION**. |
| **Financial Engine** | `FinancialAnalyticsService` (`backend/app/services/analytics.py`), `reports.build_report` (`backend/app/services/reports.py`), `Decimal` (`ROUND_HALF_UP`), `NUMERIC(18, 2)` | **Verified for P2 & P5 tonight:** `get_expense_analytics` returns **both** `by_department` and `by_category`, `get_overview` returns `expense_by_department`, and `get_budget_vs_actual` supports category/department budget lines. Naming Delta's 5 expense categories (`Marketing`, `Operations`, `IT`, `Admin`, `Salaries`) works cleanly with existing services. |
| **Audit Logging** | `DataManagementAuditLog` (`backend/app/models/audit.py`) | **Verified for P3 tonight:** `DataManagementAuditLog.operation` is `Mapped[str] = mapped_column(String(64), nullable=False)` with **no `CheckConstraint`**. P3 can record `cfo_agent_run_created` and `cfo_agent_approval_decided` directly in `data_management_audit_logs` without altering any existing table! |
| **Local AI** | `LocalAIService`, `LocalAIProvider`, `OllamaProvider`, `validate_local_ai_url` (`backend/app/services/local_ai/`) | `LocalAIService.get_effective_config(db, company_id)` checks `local_ai_configs` table first, then falls back to `.env` settings (`config.py`). `LocalAIService` does **not yet** have `generate_structured_json(...)` (P1 adds it at 09:00–10:00). `OllamaProvider` enforces `validate_local_ai_url` and `BoundedSemaphore(max_concurrency=1)`. |
| **Testing Baseline** | `pytest` (`backend/pytest.ini`), `frontend/tests/financial_ui_verification.test.mjs` | **Pre-existing known baseline failures** (per `docs/financial-accuracy-audit-report.md`): 7 backend strict-audit tests + 3 frontend audit checks. Do not confuse these with new regressions. |

### 2.2 Verified Existing Capabilities vs. Planned (Not Yet Implemented) Scope

**Already Implemented in Repository (Reuse — Do Not Rewrite):**
- `FinancialAnalyticsService` (`backend/app/services/analytics.py`): `get_kpi_definitions`, `get_overview`, `get_adjustment_breakdown`, `get_revenue_analytics`, `get_expense_analytics`, `get_cash_flow_analytics`, `get_budget_vs_actual`.
- `backend/app/services/reports.py`: `build_report` (`profit_and_loss`, `revenue`, `expenses`, `cash_flow`), `render_report_csv`, `render_report_pdf`.
- `backend/app/api/v1/transactions.py`: `list_transactions`, `get_transaction_detail` (filter logic currently inline in router).
- `backend/app/services/import_engine/*` & `backend/app/api/v1/data_sources.py`: Flexible multi-dataset import engine (`transactions`, `bank_statements`, `budgets`, `chart_of_accounts`), `ImportMappingProfile`, rollback, rejected-row export.
- `backend/app/services/local_ai/*` & `backend/app/api/v1/local_ai.py`: `LocalAIService`, `OllamaProvider`, `validate_local_ai_url`, `LocalAIConfig`.
- `backend/app/core/security.py` & `backend/app/api/deps.py`: JWT auth, PBKDF2-SHA256 (`310,000` iter), Fernet, `TenantContext`, `get_tenant_context`, `require_write_role` (`owner`/`admin`/`analyst`), `require_admin_role` (`owner`/`admin`).
- `backend/app/services/data_management.py`: `company_import_guard`, backups, reset, `DataManagementAuditLog`.

**Not Yet Implemented (Proposed in P1–P5 Plans for This One-Day Build):**
- `backend/app/services/cfo_agent/*` (contracts, runtime, planner, state, protocol, prompts, synthesizer, verifier, boardroom, agents, chat, insights, intake, tool_registry, tool_schemas, tools/*, repository, approval_service, report).
- `backend/app/models/cfo_agent.py` (8 tables), `backend/app/schemas/cfo_agent.py`, `backend/app/api/v1/cfo_agent.py` (14 endpoints), and Alembic migration `202612xx_0004_cfo_agent_tables.py`.
- `frontend/src/pages/CFOAgentPage.tsx` and 14 subcomponents under `frontend/src/components/cfo_agent/*`, plus `/cfo-agent` route & sidebar link.
- `backend/scripts/` directory (`seed_demo_company.py`, `run_benchmark.py` — verified `backend/scripts/` does not yet exist), `backend/sample_data/demo_cfo_agent/*`, `backend/tests/test_cfo_agent_*.py`, `frontend/tests/cfo_agent_ui.test.mjs`, `docs/HACKATHON_DEMO_SCENARIO.md`.

### 2.3 Fixed Hardware & Port Constraints

| Constraint | Fixed Value | Rule |
|---|---|---|
| **External Graduation Project Port** | `8000` | **NEVER TOUCH, BIND, OR INTERFERE** |
| **SmartLedger Backend Port** | `127.0.0.1:8001` (container `8000`) | Fixed — do not change |
| **SmartLedger Frontend Port** | `127.0.0.1:5173` (container `5173`) | Fixed — do not change |
| **PostgreSQL 16 Port** | `127.0.0.1:5433` (container `5432`) | Fixed — do not change |
| **Ollama Local AI Port (Optional)** | `127.0.0.1:11434` (`--profile ai`) | Fixed — localhost/private LAN only |
| **Dev Hardware Profile** | AMD Ryzen 7, 8 GB RAM (~5.9 GB usable), ~2 GB AMD VRAM, Windows 11 | Model: `qwen2.5:1.5b`, `num_ctx=2048`, `num_predict=512`, `concurrency=1`, `keep_alive=2m`. App **must work cleanly** when Ollama is stopped. |

---

## 3. Architecture Overview

```text
┌───────────────────────────────────────────────────────────────────────────────┐
│ Frontend Workspace — Person 4 (`frontend/src/pages/CFOAgentPage.tsx`)         │
│  ObjectiveLauncher · AgentPlanTimeline · ToolCallsPanel · FindingsPanel       │
│  WaterfallChart · BoardroomPanel (+ Verifier & ?demo=1) · EvidenceDrawer      │
│  RecommendationsApprovalQueue · RunHistoryList · InsightsCard · ChatPanel     │
│  ScenarioLab (What-if / Monte Carlo / Forecast / LP / Pareto / SPC) · PDF     │
└───────────────────────────────────────┬───────────────────────────────────────┘
                                        │ Bearer JWT + X-Company-Id
                                        ▼
┌───────────────────────────────────────────────────────────────────────────────┐
│ Persistence, REST API, Approvals & PDF — Person 3 (`api/v1/cfo_agent.py`)     │
│  14 endpoints under /api/v1/cfo-agent · BackgroundTasks (fresh SessionLocal)  │
│  8 additive tables (runs, plan_steps, tool_calls, agent_messages, findings,   │
│  recommendations, approvals, chat_messages) · company_import_guard (409)      │
│  Safe non-ledger Approval Execution · ReportLab PDF (`report.py`)             │
└──────────────────┬────────────────────────────────────────────┬───────────────┘
                   │ Calls P1 entrypoints                       │ Direct Scenario
                   │ run_agent / answer_chat / build_insights   │ calls (no LLM)
                   ▼                                            │
┌──────────────────────────────────────────────────────────┐    │
│ Agent Runtime, Boardroom & Verifier — Person 1           │    │
│  Phase A: Deterministic calendar-period investigation    │    │
│  Phase B: Bounded LLM tool loop (AgentActionEnvelope)    │    │
│  Boardroom: CFO → Growth → Risk → Operations → Moderator │    │
│  Verifier (pure code): numeric scaling, tolerance check, │    │
│    evidence_id check, verifier_events, template fallback │    │
│  Chat · Proactive Insights · Read-Only Intake (Optional) │    │
└──────────────┬───────────────────────────┬───────────────┘    │
               │ Compact JSON prompts      │ Validated Tool     │
               │ (<1,500 tokens, conc.=1)  │ Call + TenantCtx   │
               ▼                           ▼                    ▼
┌──────────────────────────────────┐  ┌─────────────────────────────────────────┐
│ Existing Local AI Layer (Reused) │  │ 21-Tool Registry — Person 2             │
│  LocalAIService (+ additive      │  │  tool_registry.py + tool_schemas.py     │
│  generate_structured_json)       │  │  10 Core Service Wrappers               │
│  OllamaProvider + privacy.py     │  │  11 Analytical / OR Tools (pure Python: │
│  (Zero cloud, auto fallback)     │  │  Waterfall, Simulate, Forecast, MC,     │
└──────────────────────────────────┘  │  Sensitivity, What-if, LP, ROI,         │
                                      │  Pareto, SPC, Period Compare)           │
                                      └────────────────────┬────────────────────┘
                                                           │ Calls existing
                                                           ▼
                                      ┌─────────────────────────────────────────┐
                                      │ Existing Deterministic SmartLedger Core │
                                      │  FinancialAnalyticsService · reports.py │
                                      │  Transactions/Dimensions/Import DB      │
                                      │  100% Decimal · Strict Currency Isolate │
                                      └─────────────────────────────────────────┘
```

### Feature Inclusion & Status Inventory

| Feature | Owner(s) | Status in Combined One-Day Plan |
|---|---|---|
| CFO Agent Runtime (Phase A deterministic + Phase B bounded LLM loop) | P1 | **Included — MUST HAVE** |
| Local Ollama integration (`qwen2.5:1.5b`) + Deterministic Fallback | P1 | **Included — MUST HAVE** |
| 21-Tool Financial & OR Tool Registry (10 core + 11 analytical) | P2 | **Included — Core + Waterfall + Simulate + LP + MC = MUST HAVE; others = SHOULD HAVE** |
| Multi-Agent Boardroom (CFO, Growth, Risk, Operations, Moderator) | P1, P4 | **Included — MUST HAVE** |
| Pure-Code Evidence Verifier (`verifier_events` + `?demo=1` planted error) | P1, P4 | **Included — MUST HAVE** |
| Findings, Recommendations & Safe Human Approval Workflow | P1, P3, P4 | **Included — MUST HAVE** |
| Financial Chat (`POST /chat`, `/chat/history`, abstention) | P1, P3, P4 | **Included — SHOULD HAVE** |
| Proactive Insights (`GET /insights`, top 3 verified findings) | P1, P3, P4 | **Included — SHOULD HAVE** |
| Scenario Lab (`POST /scenarios/{type}` without LLM) | P2, P3, P4 | **Included — MUST HAVE (LP, Monte Carlo, What-if); SHOULD HAVE (Forecast, Sensitivity, Pareto, SPC, ROI)** |
| PDF Executive Report (`GET /runs/{id}/report`) | P3, P4 | **Included — SHOULD HAVE** *(Arabic shaping flagged as Risk #1)* |
| Agent Run Persistence (8 tables, partial unique index, polling progress) | P3 | **Included — MUST HAVE** |
| Data Preparation / Intake wrapper (`intake.py` over `import_engine`) | P1 | **Included as OPTIONAL internal helper** *(Not wired to a new API/UI route; demo 0:30–1:15 uses existing `FileImportWizard` + `inspect_data_quality`)* |
| Delta Demo Dataset, 6 Test Suites, 20-Question Benchmark, Proposal Fixes | P5 | **Included — MUST HAVE** |

---

## 4. Team Roles and Responsibilities (Reconciled from P1–P5)

### PERSON 1 — Agent Runtime, Boardroom, Verifier & Chat (`feature/agent-runtime`)
- **Freeze Contract v1.1 Tonight (`22:00–23:30`):** Write `contracts.py` v1.1, pull `qwen2.5:1.5b`, verify `LocalAIService` config resolution, and benchmark 3 Arabic JSON calls (if >30s or weak Arabic, lock template phrasing + LLM summarization).
- **Local AI Bridge & Config:** Add `generate_structured_json(...)` to `backend/app/services/local_ai/service.py` and `cfo_agent_*` limits (`max_steps=6`, `max_tool_calls=10`, `run_timeout_seconds=120`, `llm_call_timeout_seconds=30`, `tool_output_max_chars`, `demo_mode=false`) to `backend/app/core/config.py`.
- **Execution Engine:** Build `mock_tools.py`, `runtime.py`, `planner.py`, `state.py`, `protocol.py`, `prompts.py`, `synthesizer.py` implementing Phase A (calendar-aligned deterministic investigation with `E1..En` evidence IDs, `on_progress`, `should_cancel`), Phase B (bounded LLM `AgentActionEnvelope` loop), and full `deterministic_fallback`.
- **Evidence Verifier (`verifier.py`):** Pure-code number extraction (Arabic/English digits, `%`, `ألف`/`k` ×1,000, `مليون` ×1,000,000), half-last-digit tolerance matching against cited `evidence_ids`, `verifier_events` logging before template replacement, `demo_plant_wrong_number` (active ONLY when `cfo_agent_demo_mode=true`), and memo verification.
- **Boardroom (`boardroom.py`, `agents.py`):** Sequential Round 1 (`CFO → Growth → Risk → Operations`, concurrency=1) with role-scoped tools + conditional Round 2 cross-critique; code-determined disagreement & `consensus_pct`; explicit `revenue_coefficient` in `memo.assumptions`; 1 retry on rejected claims before dropping; code-assembled verified `Memo`.
- **Chat, Insights & Intake (`chat.py`, `insights.py`, `intake.py`):** Rule-classified `answer_chat` with abstention (`abstained=true` + `missing[]`) and 30s tool cache; `build_insights` (top 3 verified insights); optional read-only `intake.py` wrapper over `import_engine`.
- **Demo Role:** Speaks `2:00–3:30` (Investigation & Boardroom) and `3:30–4:15` (Trace & Rejected Number).

### PERSON 2 — Financial Tools & OR Tool Registry (`feature/financial-tools`)
- **Tonight (`22:00–23:30`):** Inspect `FinancialAnalyticsService` signatures and confirm category/department dimension usage with P1 & P5 *(verified in Section 2.1: both `by_department` and `by_category` exist)*; receive `contracts.py` v1.1.
- **Registry & Schemas:** Build `tool_registry.py` (`register`, `list`, `execute_tool` injecting `ctx`, returning `error_code="unknown_tool"` for unregistered names, never throwing raw exceptions) and `tool_schemas.py` (Pydantic v2 `extra="forbid"`, zero `company_id` fields).
- **21 Read-Only Deterministic Tools:**
  - *10 Core Wrappers:* `get_executive_overview`, `get_revenue_breakdown`, `get_expense_breakdown`, `get_cash_flow_analysis`, `get_budget_variance`, `get_pnl_summary`, `search_transactions`, `get_transaction_detail`, `get_company_dimensions`, `inspect_data_quality`.
  - *11 Analytical / OR Tools (Pure Python — zero new libraries):* `compare_periods`, `get_waterfall` (asserts `start + deltas == end ± 0.01`), `simulate_change`, `forecast` (Holt α=0.5/β=0.3 + CI80), `monte_carlo` (`n=5000`, `seed=42`, no hardcoded outcomes), `sensitivity` (±10% ranked impact), `what_if` (explicit ρ=1.6 assumption), `budget_optimize` (greedy single-budget bounded LP → 90/100/25 & +646 return, `infeasible` guard), `roi_analysis`, `pareto` (80/20), `spc_check` (I-MR `±2.66·MR̄`).
- **Demo Role:** Speaks `4:15–4:45` (Scenario Lab: LP, Monte Carlo, What-if with P4 driving the screen).

### PERSON 3 — Database, Agent APIs, Approvals & PDF Report (`feature/agent-database-api`)
- **Tonight (`22:00–23:30`):** Verify `alembic heads == 20261208_0003`, confirm backend on `8001`, verify `DataManagementAuditLog` *(verified: unconstrained `String(64)`)*, test `reportlab` Arabic rendering with DejaVuSans, receive `contracts.py` v1.1.
- **8 Additive Tables & Migration `0004`:** Build `models/cfo_agent.py` (`cfo_agent_runs`, `cfo_agent_plan_steps`, `cfo_agent_tool_calls`, `cfo_agent_agent_messages`, `cfo_agent_findings`, `cfo_agent_recommendations`, `cfo_agent_approvals`, `cfo_agent_chat_messages`) + partial unique index on active company runs (`queued`/`running`), additive migration `202612xx_0004_cfo_agent_tables.py` tested on SQLite & PostgreSQL `5433`, and `repository.py`.
- **14 REST Endpoints (`/api/v1/cfo-agent`) & Runner Wiring:** Register router in `main.py`; start with mock runner (`11:00–13:00`), then wire `BackgroundTasks` with fresh `SessionLocal()`, rebuilt `TenantContext`, `on_progress`, `should_cancel`, `company_import_guard` (`409` on active import or concurrent run), stale-run timeout conversion (`queued`/`running` > `cfo_agent_run_timeout_seconds` → `failed` without touching `lifespan`), and audit entries.
- **Safe Approval Workflow (`approval_service.py`):** Single-transition `pending → approved | rejected` (`409` on repeat, `404` cross-tenant, `require_admin_role`), executing only safe non-ledger actions stored in `execution_result`.
- **Scenario Passthrough & PDF Report (`report.py`):** Direct registry execution for `POST /scenarios/{type}` (no LLM) and `GET /runs/{id}/report` via `reportlab`.
- **Demo Role:** Speaks `0:30–1:15` (Data Import & Data Quality using existing Flexible Import Wizard).

### PERSON 4 — Frontend & CFO Agent Workspace (`feature/cfo-agent-frontend`)
- **Tonight + `09:00–11:00`:** Append v1.1 types to `types/api.ts` and client methods to `lib/api.ts`, build `mockAgentApi.ts` with Delta numbers, add `/cfo-agent` route in `App.tsx` and nav entry in `Sidebar.tsx`, verify page renders on mock.
- **14 Modular Components (`frontend/src/components/cfo_agent/`):** `ObjectiveLauncher` (presets + cancel), `AgentPlanTimeline`, `ToolCallsPanel`, `FindingsPanel`, `EvidenceDrawer`, `WaterfallChart` (Recharts stacked base/bar in thousands), `BoardroomPanel` (4 agent cards + Memo + Verifier panel + `?demo=1` trigger), `RecommendationsApprovalQueue` (confirm modal + `execution_result`), `RunHistoryList`, `InsightsCard`, `ChatPanel` (question type, evidence buttons, abstention state), `ScenarioLab` (What-if sliders, Monte Carlo histogram, Forecast CI80, LP table, Pareto/SPC), `ReportPreview` (preview + PDF download), `mockAgentApi.ts`.
- **UX & Compliance:** Arabic `dir="auto"`, ▲▼ directional icons with colors, full-currency API values displayed in thousands on charts, RBAC UI gating (`viewer`/`analyst`/`admin|owner`), 2.5s polling with unmount cleanup, permanent disclaimer banner (*"النتائج مساعدة تحليلية وليست استشارة مالية معتمدة"*), zero edits to existing Dashboard pages, zero new npm packages.
- **Demo Role:** Speaks `1:15–2:00` (Dashboard) and drives Scenario Lab UI during `4:15–4:45` with P2.

### PERSON 5 — Data, QA, Security, Benchmark, Proposal & Demo (`feature/qa-demo`)
- **Tonight (`22:00–23:30`):** Build **Delta** 12-month EGP demo dataset (`seed=42`, `status=posted`, full EGP amounts: Nov Rev 1,170k / Exp 817k / Profit 353k; Dec Rev 1,205k / Exp 906k / Budget 825k [+81k] / Profit 299k; Marketing 153k→214k vs 155k), dirty import file (12 rows without budget in non-Dec months, 34 mixed dates, 3 duplicates, 1 Marketing outlier), tenant-isolation company, USD currency file, and prompt-injection company. Import via UI, record exact `import_engine` detections, record baseline (`7` backend / `3` frontend pre-existing failures).
- **6 Automated Test Suites:** `test_cfo_agent_tools.py` (includes contract check `registry names == TOOL_NAMES`), `test_cfo_agent_runtime.py`, `test_cfo_agent_api_and_approvals.py`, `test_cfo_agent_security.py`, `test_cfo_agent_chat_report.py`, and `frontend/tests/cfo_agent_ui.test.mjs`, plus migration verification on SQLite & PostgreSQL `5433` and 8 GB RAM/latency measurement.
- **20-Question Benchmark (`backend/scripts/run_benchmark.py`):** 6 descriptive + 6 diagnostic + 4 what-if + 4 unanswerable questions comparing **Boardroom + Verifier** vs. **single agent without Verifier** across 5 runs (`local_ai` & `deterministic_fallback`), printing actual measured metrics (never fabricated).
- **Academic Proposal Fixes (`12:00–15:00`):** Apply all supervisor/proposal corrections (team/supervisor names, numbers +81 & +109, local Ollama + React + SQLite/PostgreSQL across text AND diagrams, unify versions).
- **Demo Orchestration (`20:00–23:00`):** Build `backend/scripts/seed_demo_company.py` (API-only, no DB reset), `docs/HACKATHON_DEMO_SCENARIO.md`, backup recorded run + backup video, and run 2 full 5-minute rehearsals.
- **Demo Role:** Speaks `0:00–0:30` (Problem) and `4:45–5:00` (PDF, Benchmark Metrics & Closing).

---

## 5. Detailed File Ownership Matrix (Consolidated & Repo-Verified)

### Permission Labels

| Label | Meaning |
|---|---|
| **`CREATE/EDIT`** | Sole authorized writer for this file/directory on their feature branch. |
| **`READ ONLY`** | Allowed to inspect and import; **must never modify**. |
| **`COORDINATION REQUIRED`** | Shared file with one designated **Primary Owner**. Other developers must request edits via the Primary Owner / Technical Lead rather than editing directly. |
| **`FORBIDDEN`** | Must never be modified by this developer. |

### 5.1 New / Proposed Files *(Verified Not Yet Present in Repository)*

| File / Directory *(PROPOSED)* | Primary Owner | P1 | P2 | P3 | P4 | P5 |
|---|---|---|---|---|---|---|
| `backend/app/services/cfo_agent/__init__.py` | **P1** | `CREATE/EDIT` | `COORDINATION REQUIRED` | `COORDINATION REQUIRED` | `FORBIDDEN` | `READ ONLY` |
| `backend/app/services/cfo_agent/contracts.py` | **P1** | `CREATE/EDIT` | `COORDINATION REQUIRED` | `COORDINATION REQUIRED` | `READ ONLY` | `READ ONLY` |
| `backend/app/services/cfo_agent/{runtime,planner,state,protocol,prompts,synthesizer,mock_tools,boardroom,agents,verifier,chat,insights,intake}.py` | **P1** | `CREATE/EDIT` | `READ ONLY` | `READ ONLY` | `FORBIDDEN` | `READ ONLY` |
| `backend/app/services/cfo_agent/{tool_registry,tool_schemas}.py` | **P2** | `READ ONLY` | `CREATE/EDIT` | `READ ONLY` | `FORBIDDEN` | `READ ONLY` |
| `backend/app/services/cfo_agent/tools/{__init__,overview_tools,revenue_expense_tools,cashflow_budget_tools,pnl_and_comparison_tools,transaction_tools,dimensions_and_quality_tools,waterfall_tools,scenario_tools,stats_tools}.py` | **P2** | `READ ONLY` | `CREATE/EDIT` | `READ ONLY` | `FORBIDDEN` | `READ ONLY` |
| `backend/app/models/cfo_agent.py` | **P3** | `READ ONLY` | `READ ONLY` | `CREATE/EDIT` | `FORBIDDEN` | `READ ONLY` |
| `backend/app/schemas/cfo_agent.py` | **P3** | `READ ONLY` | `READ ONLY` | `CREATE/EDIT` | `READ ONLY` | `READ ONLY` |
| `backend/app/api/v1/cfo_agent.py` | **P3** | `READ ONLY` | `READ ONLY` | `CREATE/EDIT` | `READ ONLY` | `READ ONLY` |
| `backend/app/services/cfo_agent/{repository,approval_service,report}.py` | **P3** | `READ ONLY` | `READ ONLY` | `CREATE/EDIT` | `FORBIDDEN` | `READ ONLY` |
| `backend/alembic/versions/202612xx_0004_cfo_agent_tables.py` | **P3** | `READ ONLY` | `READ ONLY` | `CREATE/EDIT` | `FORBIDDEN` | `READ ONLY` |
| `frontend/src/pages/CFOAgentPage.tsx` | **P4** | `FORBIDDEN` | `FORBIDDEN` | `READ ONLY` | `CREATE/EDIT` | `READ ONLY` |
| `frontend/src/components/cfo_agent/{ObjectiveLauncher,AgentPlanTimeline,ToolCallsPanel,FindingsPanel,RecommendationsApprovalQueue,RunHistoryList,WaterfallChart,BoardroomPanel,EvidenceDrawer,ChatPanel,ScenarioLab,InsightsCard,ReportPreview}.tsx` & `mockAgentApi.ts` | **P4** | `FORBIDDEN` | `FORBIDDEN` | `READ ONLY` | `CREATE/EDIT` | `READ ONLY` |
| `backend/tests/test_cfo_agent_{tools,runtime,api_and_approvals,security,chat_report}.py` | **P5** | `READ ONLY` | `READ ONLY` | `READ ONLY` | `FORBIDDEN` | `CREATE/EDIT` |
| `frontend/tests/cfo_agent_ui.test.mjs` | **P5** | `FORBIDDEN` | `FORBIDDEN` | `FORBIDDEN` | `READ ONLY` | `CREATE/EDIT` |
| `backend/sample_data/demo_cfo_agent/*` | **P5** | `READ ONLY` | `READ ONLY` | `READ ONLY` | `READ ONLY` | `CREATE/EDIT` |
| `backend/scripts/{seed_demo_company,run_benchmark}.py` *(new dir)* | **P5** | `READ ONLY` | `READ ONLY` | `READ ONLY` | `READ ONLY` | `CREATE/EDIT` |
| `docs/HACKATHON_DEMO_SCENARIO.md` | **P5** | `READ ONLY` | `READ ONLY` | `READ ONLY` | `READ ONLY` | `CREATE/EDIT` |

### 5.2 Existing Shared & High-Conflict Files *(Verified in Repository)*

| Existing Repository File | Primary Owner | P1 | P2 | P3 | P4 | P5 |
|---|---|---|---|---|---|---|
| `backend/app/main.py` | **P3** | `COORDINATION REQUIRED` | `FORBIDDEN` | `CREATE/EDIT` *(router import + `include_router` only)* | `FORBIDDEN` | `READ ONLY` |
| `backend/app/models/__init__.py` | **P3** | `READ ONLY` | `READ ONLY` | `CREATE/EDIT` *(export 8 `CFOAgent*` models only)* | `FORBIDDEN` | `READ ONLY` |
| `backend/app/schemas/__init__.py` | **P3** | `READ ONLY` | `READ ONLY` | `CREATE/EDIT` *(export only)* | `FORBIDDEN` | `READ ONLY` |
| `backend/app/services/local_ai/service.py` | **P1** | `COORDINATION REQUIRED` *(additive `generate_structured_json` only; zero edits to existing methods)* | `READ ONLY` | `READ ONLY` | `FORBIDDEN` | `READ ONLY` |
| `backend/app/core/config.py` | **P1** | `COORDINATION REQUIRED` *(additive `cfo_agent_*` defaults only)* | `READ ONLY` | `COORDINATION REQUIRED` | `FORBIDDEN` | `READ ONLY` |
| `backend/tests/conftest.py` | **P5** | `COORDINATION REQUIRED` | `COORDINATION REQUIRED` | `COORDINATION REQUIRED` | `FORBIDDEN` | `CREATE/EDIT` *(additive fixtures only)* |
| `frontend/src/App.tsx` | **P4** | `FORBIDDEN` | `FORBIDDEN` | `FORBIDDEN` | `CREATE/EDIT` *(add `/cfo-agent` route inside `AppShell` only)* | `READ ONLY` |
| `frontend/src/components/layout/Sidebar.tsx` | **P4** | `FORBIDDEN` | `FORBIDDEN` | `FORBIDDEN` | `CREATE/EDIT` *(add `CFO Agent` to `NAV_ITEMS` only)* | `READ ONLY` |
| `frontend/src/types/api.ts` | **P4** | `FORBIDDEN` | `FORBIDDEN` | `READ ONLY` | `COORDINATION REQUIRED` *(append v1.1 types matching P3)* | `READ ONLY` |
| `frontend/src/lib/api.ts` | **P4** | `FORBIDDEN` | `FORBIDDEN` | `READ ONLY` | `COORDINATION REQUIRED` *(append CFO Agent methods matching P3)* | `READ ONLY` |
| `backend/requirements.txt` | **Tech Lead** | `FORBIDDEN` | `FORBIDDEN` | `COORDINATION REQUIRED` *(only if Arabic PDF needs `arabic-reshaper` + `python-bidi`)* | `FORBIDDEN` | `COORDINATION REQUIRED` |
| `frontend/package.json` & `package-lock.json` | **Tech Lead** | `FORBIDDEN` | `FORBIDDEN` | `FORBIDDEN` | `FORBIDDEN` *(zero new packages)* | `READ ONLY` |
| `docker-compose.yml`, `docker-compose.prod.yml`, `.env.example`, `frontend/.env.example` | **Tech Lead** | `COORDINATION REQUIRED` | `FORBIDDEN` | `COORDINATION REQUIRED` | `FORBIDDEN` | `COORDINATION REQUIRED` |
| `docs/TEAM_PARALLEL_DEVELOPMENT_GUIDE.md` & `docs/P1..P5_*.md` | **Tech Lead** | `READ ONLY` | `READ ONLY` | `READ ONLY` | `READ ONLY` | `READ ONLY` |

### 5.3 Existing Protected Core Files *(Strictly Locked — No Unapproved Edits)*

| Existing Repository Path | P1 | P2 | P3 | P4 | P5 |
|---|---|---|---|---|---|
| `backend/app/services/{analytics,reports,importer,sql_connector,data_management,demo_seed}.py` & `import_engine/*` | `READ ONLY` | `READ ONLY` | `READ ONLY` | `FORBIDDEN` | `READ ONLY` |
| `backend/app/services/local_ai/{privacy,provider,schemas}.py` | `READ ONLY` | `FORBIDDEN` | `READ ONLY` | `FORBIDDEN` | `READ ONLY` |
| `backend/app/api/deps.py`, `backend/app/core/{security,database,logging}.py` | `READ ONLY` | `READ ONLY` | `READ ONLY` | `FORBIDDEN` | `READ ONLY` |
| `backend/app/api/v1/{auth,companies,analytics,transactions,data_sources,data_management,local_ai,reports}.py` | `READ ONLY` | `READ ONLY` | `READ ONLY` | `READ ONLY` | `READ ONLY` |
| `backend/app/models/{base,company,dimensions,transactions,budgets,ingestion,audit}.py` | `READ ONLY` | `READ ONLY` | `READ ONLY` | `FORBIDDEN` | `READ ONLY` |
| `backend/alembic.ini`, `backend/alembic/env.py`, existing migrations (`20261201_0001`, `20261208_0002`, `20261208_0003`) | `FORBIDDEN` | `FORBIDDEN` | `FORBIDDEN` | `FORBIDDEN` | `READ ONLY` |
| Existing backend tests (`backend/tests/test_*.py` except `test_cfo_agent_*.py`) & `frontend/tests/financial_ui_verification.test.mjs` | `READ ONLY` | `READ ONLY` | `READ ONLY` | `FORBIDDEN` | `READ ONLY` *(regression only)* |
| Existing frontend pages (`Overview`, `Revenue`, `Expenses`, `CashFlow`, `BudgetVsActual`, `Transactions`, `DataSources`, `Reports`, `Settings`, `Login`) | `FORBIDDEN` | `FORBIDDEN` | `FORBIDDEN` | `FORBIDDEN` | `READ ONLY` |
| Existing frontend shared UI (`components/{ui,charts,imports,settings,layout/*}`, `context/*`, `lib/format.ts`) | `FORBIDDEN` | `FORBIDDEN` | `FORBIDDEN` | `READ ONLY` *(reuse only)* | `READ ONLY` |
| `backend/Dockerfile`, `frontend/Dockerfile`, `backend/pytest.ini`, `frontend/{vite,tailwind,postcss}.config.*`, `frontend/tsconfig.json` | `FORBIDDEN` | `FORBIDDEN` | `FORBIDDEN` | `READ ONLY` | `READ ONLY` |

---

## 6. Allowed Files Per Person (Quick Reference)

- **Person 1:** Create `backend/app/services/cfo_agent/{__init__,contracts,runtime,planner,state,protocol,prompts,synthesizer,mock_tools,boardroom,agents,verifier,chat,insights,intake}.py`. Coordinated additive edits ONLY in `backend/app/services/local_ai/service.py` (`generate_structured_json`) and `backend/app/core/config.py` (`cfo_agent_*`).
- **Person 2:** Create `backend/app/services/cfo_agent/{tool_registry,tool_schemas}.py` and `backend/app/services/cfo_agent/tools/{__init__,overview_tools,revenue_expense_tools,cashflow_budget_tools,pnl_and_comparison_tools,transaction_tools,dimensions_and_quality_tools,waterfall_tools,scenario_tools,stats_tools}.py`. Zero modifications to existing repo files.
- **Person 3:** Create `backend/app/models/cfo_agent.py`, `backend/app/schemas/cfo_agent.py`, `backend/app/api/v1/cfo_agent.py`, `backend/app/services/cfo_agent/{repository,approval_service,report}.py`, and `backend/alembic/versions/202612xx_0004_cfo_agent_tables.py`. Scoped additive edits ONLY in `backend/app/main.py` (mount router), `backend/app/models/__init__.py`, and `backend/app/schemas/__init__.py`.
- **Person 4:** Create `frontend/src/pages/CFOAgentPage.tsx` and 14 files under `frontend/src/components/cfo_agent/*`. Scoped additive edits ONLY in `frontend/src/App.tsx`, `frontend/src/components/layout/Sidebar.tsx`, `frontend/src/types/api.ts`, and `frontend/src/lib/api.ts`.
- **Person 5:** Create `backend/tests/test_cfo_agent_{tools,runtime,api_and_approvals,security,chat_report}.py`, `frontend/tests/cfo_agent_ui.test.mjs`, `backend/sample_data/demo_cfo_agent/*`, `backend/scripts/{seed_demo_company,run_benchmark}.py`, and `docs/HACKATHON_DEMO_SCENARIO.md`. Scoped additive edits ONLY in `backend/tests/conftest.py`.

---

## 7. Read-Only Files Per Person

- **Person 1:** `local_ai/{provider,privacy,schemas}.py`, `analytics.py`, `deps.py`, `import_engine/{inspector,mapper,validator}.py`, P2's `tool_registry.py`, P3's `models/cfo_agent.py`.
- **Person 2:** `analytics.py`, `reports.py`, `api/v1/transactions.py`, `models/*`, `schemas/{analytics,reports,ingestion,company}.py`, `deps.py`, P1's `contracts.py`.
- **Person 3:** `deps.py`, `security.py`, `database.py`, `models/{base,company,audit}.py`, `services/data_management.py`, P1's `contracts.py`/`runtime.py`/`chat.py`/`insights.py`, P2's `tool_registry.py`, existing migrations.
- **Person 4:** `components/ui/*`, `PageHeader`, `AppContext`, `AuthContext`, `lib/format.ts`, `DataManagementPanel`, `LocalAIManagementPanel`, P3's `schemas/cfo_agent.py` & `api/v1/cfo_agent.py`.
- **Person 5:** Entire repository (for verification, auditing, and test authoring without editing production code).

---

## 8. Shared Files, Reconciliation of Conflicts & Coordination Protocol

### 8.1 Shared-File Change Request Protocol (Urgent One-Day Rules)
1. **Never directly edit a file whose Primary Owner is another person.**
2. Post the exact 1–5 line change request in the team channel tagging the Primary Owner and Technical Lead.
3. For `contracts.py` (P1) and `types/api.ts` / `lib/api.ts` (P4): freeze v1.1 **tonight (`22:00–23:30`)** before Thursday 09:00 starts. Any mid-day change requires a quick sign-off from every affected person before pushing.
4. Keep `backend/app/services/cfo_agent/__init__.py` minimal (re-export only stable symbols from `contracts.py`) so P1, P2, and P3 never collide on package imports.

### 8.2 Reconciled Conflicts & Mismatches Found Across P1–P5

| # | Conflict / Mismatch Discovered | Conflicting Plans | Agreed Resolution (Effective Immediately) |
|---|---|---|---|
| **1** | **Scenario URL slugs vs. `TOOL_NAMES`** (`lp` vs `budget_optimize`, `spc` vs `spc_check`, `roi` vs `roi_analysis`) | P1/P2 use canonical `TOOL_NAMES` (`budget_optimize`, `spc_check`, `roi_analysis`); P3/P4 use `/scenarios/{type}` with `lp`, `spc`, `roi` | Keep canonical names in `contracts.py` (`TOOL_NAMES`) & `ToolRegistry`. P3's `POST /scenarios/{type}` maps aliases (`{"lp": "budget_optimize", "spc": "spc_check", "roi": "roi_analysis"}`) AND accepts canonical names directly. |
| **2** | **`objection_to_me` vs. `strongest_objection_to_me`** | P1 `contracts.py` & P3 DB use `objection_to_me`; P1 `prompts.py` mentions `strongest_objection_to_me` | Canonical field across contracts, DB, API, and UI is **`objection_to_me`**. P1's `protocol.py` uses Pydantic `AliasChoices("objection_to_me", "strongest_objection_to_me")` to accept either from the LLM and normalize to `objection_to_me`. |
| **3** | **`Finding.evidence_ids` vs. DB `evidence_payload` & `finding_index` vs. `finding_id`** | P1 returns `Finding.evidence_ids[]` and `Recommendation.finding_index`; P3 DB stores `evidence_payload` (JSON) and `finding_id` (UUID FK) | P3's `repository.py` stores `{"evidence_ids": [...], "items": [...]}` in `evidence_payload`, maps `finding_index` → persisted `CFOAgentFinding.id`, and serializes `evidence_ids: list[str]` in `schemas/cfo_agent.py` so P4 receives exact v1.1 shapes. |
| **4** | **`period` object vs. flat `start_date`/`end_date`** in Chat & Insights | P1 signatures: `answer_chat(db, ctx, question, period, currency)` and `build_insights(db, ctx, period, currency)`; HTTP APIs use `start_date`/`end_date` | Freeze `PeriodWindow(start_date: date, end_date: date)` in `contracts.py`. P3's HTTP endpoints accept flat `start_date`, `end_date`, `currency` and construct `PeriodWindow` when calling P1. |
| **5** | **Partial Unique Index portability (PostgreSQL vs. SQLite)** | P3 requires a partial unique index on `cfo_agent_runs(company_id)` where `status IN ('queued','running')` | Define SQLAlchemy `Index(..., unique=True, postgresql_where=text("status IN ('queued', 'running')"), sqlite_where=text("status IN ('queued', 'running')"))` in both `models/cfo_agent.py` and migration `0004`. |
| **6** | **Unwired `intake.py` module** | P1 builds `intake.py` (18:00–19:00), but neither P3 nor P4 defines a `/cfo-agent/intake` endpoint or UI panel | Mark `intake.py` as **OPTIONAL** internal helper (reusable inside `inspect_data_quality` if time permits). Demo segment `0:30–1:15` uses the already-working `FileImportWizard` + `inspect_data_quality` tool — do NOT add unplanned API/UI scope. |
| **7** | **Arabic PDF glyph shaping (`reportlab`)** | P3 notes `reportlab` + `DejaVuSans` may reverse/disconnect Arabic letters; `requirements.txt` is locked | **REQUIRES TEAM AGREEMENT TONIGHT (22:00–23:30):** P3 runs a 5-line Arabic `reportlab` test tonight. If shaping breaks, Tech Lead either approves lightweight pure-Python `arabic-reshaper` + `python-bidi` tonight, OR P3 renders PDF section headers/tables in clean English + ISO currency + verified numbers (zero garbled Arabic). |
| **8** | **P1 Schedule Overlap (`13:00–15:00` vs `13:30–15:00`) & P2 Tool Delivery** | P1's plan overlaps integration/synthesizer (`13:00–15:00`) with `verifier.py` (`13:30–15:00`), while P2 finishes `simulate_change` at `14:30` | Reconciled into **3 Integration Checkpoints** (Section 14 & 16): `13:00` (Phase A + 5 P2 core tools + P3 live runner + P4 `/runs`), `17:00` (Verifier + Boardroom + `simulate_change` + Approvals), `19:30` (Chat + Insights + OR Scenario Lab + PDF). |
| **9** | **Multiple developers writing inside `backend/app/services/cfo_agent/`** | P1 (runtime/boardroom/verifier/chat), P2 (`tool_registry`, `tool_schemas`, `tools/*`), and P3 (`repository`, `approval_service`, `report`) all create files under `services/cfo_agent/` | **Zero filename overlap!** Every developer creates ONLY their exact listed files (Section 5.1). Only P1 edits `cfo_agent/__init__.py` and `contracts.py`. |

---

## 9. FORBIDDEN ACTIONS

> **STOP AND OBEY STRICTLY.** Unless explicitly authorized in writing by the Technical Lead, **NO DEVELOPER MAY**:

- Rewrite or alter `FinancialAnalyticsService` (`backend/app/services/analytics.py`) or `backend/app/services/reports.py` or change KPI formulas.
- Duplicate financial calculations in tools or allow the LLM to compute/estimate authoritative totals, margins, variances, or cash balances.
- Modify any existing database table or edit/delete/squash existing Alembic migrations (`20261201_0001`, `20261208_0002`, `20261208_0003`).
- Drop, truncate, or reset the database, or let the CFO Agent / approval actions directly modify or delete ledger tables (`transactions`, `cash_flow_entries`, `accounts`, `budgets`, `budget_lines`).
- Modify `import_engine/*`, `importer.py`, `sql_connector.py`, `data_management.py`, `deps.py`, or `security.py`.
- Touch port **`8000`** (external graduation project) or change SmartLedger ports (`8001`, `5173`, `5433`, `11434`).
- Introduce any cloud AI SDK/endpoint (`openai`, `anthropic`, `google-genai`, `openrouter`, etc.) or weaken `validate_local_ai_url`.
- Add unapproved Python or npm dependencies (only Tech-Lead-approved `arabic-reshaper`/`python-bidi` exception if tonight's PDF test requires it).
- Edit existing Dashboard pages (`OverviewPage`, `RevenuePage`, `ExpensesPage`, `CashFlowPage`, `BudgetVsActualPage`, `TransactionsPage`, `DataSourcesPage`, `ReportsPage`, `SettingsPage`, `LoginPage`).
- Modify another developer's assigned files, overwrite another person's PR, or push directly to `main`.
- Hardcode expected demo/simulation outputs (e.g., Monte Carlo `359` or `27%`) in production code instead of computing them deterministically.
- Commit `.env`, credentials, secrets, `frontend/tsconfig.tsbuildinfo`, or ad-hoc root files.
- Execute destructive Git/Docker/DB commands (`git reset --hard`, `git clean -fd`, `git push --force`, `docker compose down -v`).

---

## 10. Mandatory Development Rules

### 10.1 Architecture & Agent Safety Rules
1. Reuse existing deterministic services (`FinancialAnalyticsService`, `reports.build_report`, `deps.py`, `LocalAIService`).
2. LLM never calculates authoritative numbers, never writes/executes SQL, and only calls tools registered in `ToolRegistry`.
3. Every tool input uses Pydantic v2 with `extra="forbid"`; every tool returns structured `ToolResult` (catching errors as `ok=False`, never leaking stack traces).
4. Backend injects `TenantContext` (`ctx.company.id`); LLM and client payloads can **never** choose or override `company_id`.
5. Hard runtime ceilings enforced via `config.py`: `cfo_agent_max_steps=6`, `cfo_agent_max_tool_calls=10`, `cfo_agent_run_timeout_seconds=120`, `cfo_agent_llm_call_timeout_seconds=30` (1 retry on malformed JSON).
6. Every numeric claim must cite an `evidence_id` (`E1..En`) and pass pure-code `verifier.py` before display.
7. Sensitive recommendations require human approval (`require_admin_role`) and only execute safe non-ledger actions stored in `execution_result`.
8. All DB/file text (`category`, `department`, `vendor`, `customer`, `notes`, `description`) is wrapped in explicit data delimiters as **untrusted data, never instructions**.

### 10.2 Local AI & Resource Rules (8 GB RAM / Windows 11)
1. All LLM calls go exclusively through `LocalAIService.generate_structured_json(...)` → `OllamaProvider.generate_json(...)` → `validate_local_ai_url(...)`.
2. Zero cloud AI APIs and zero external fallback.
3. Single-inference concurrency (`LOCAL_AI_MAX_CONCURRENCY=1`, sequential Boardroom rounds).
4. Compact prompts (`< 1,500` tokens, `num_ctx=2048`, `num_predict=512`, `keep_alive=2m`; tool tables capped to top 10 rows).
5. Full `deterministic_fallback` when Ollama is stopped/disabled/timed-out, with explicit `execution_mode="deterministic_fallback"` and `warnings[]`. Existing Dashboard remains 100% functional with AI off.

### 10.3 Financial Data Rules
1. Use Python `Decimal` serialized as 2-decimal strings (`"1234.56"`). Division-by-zero / zero-base returns `null` + warning.
2. Preserve ISO currency codes (`EGP`, `USD`, etc.) and never mix/sum currencies without an explicit FX rate.
3. Never infer cash flow from revenue minus expenses — always use `Account.opening_balance` + `CashFlowEntry`.
4. Default all financial tools to `status="posted"` (except `inspect_data_quality`).
5. Every finding, memo, chart, and PDF must display its exact `period_start`, `period_end`, and `currency`.
6. All numerical assumptions (`revenue_coefficient`, `ρ=1.6`, Holt `α`/`β`, LP return coefficients) must be declared in `warnings[]` and `memo.assumptions`.

### 10.4 Security & RBAC Rules
1. Every `/api/v1/cfo-agent/*` endpoint enforces JWT + `get_tenant_context`:
   - `viewer` (`get_tenant_context`): read runs, tools, evidence, insights, approvals, chat history, report PDF, and run read-only `/scenarios/{type}`.
   - `analyst` / `admin` / `owner` (`require_write_role`): `POST /runs`, `POST /runs/{id}/cancel`, `POST /chat`.
   - `admin` / `owner` (`require_admin_role`): `POST /approvals/{id}/decision`, `DELETE /runs/{id}`.
2. Cross-tenant IDs always return `404` (or `403` on unauthorized `X-Company-Id`).
3. Only one active (`queued`/`running`) run per company (`409 Conflict`), and `409` if `company_import_guard` indicates an active import.
4. Immutable audit entries logged on run creation and approval decisions (via `DataManagementAuditLog` + redacted structured logs).

---

## 11. Consolidated Shared Contracts (`v1.1` — Freeze Tonight 22:00–23:30)

> **Status:** **PROPOSED CONTRACTS (Not Yet Implemented).** P1 writes `backend/app/services/cfo_agent/contracts.py` tonight and circulates it to P2, P3, P4, and P5. P3 imports `RunResult`, `ChatResponse`, and sub-models directly from `contracts.py` into `backend/app/schemas/cfo_agent.py` (never redefining duplicates).

### 11.1 Core Agent & Verifier Contracts (`contracts.py` v1.1)

- **`PeriodWindow`**: `{ start_date: date, end_date: date }`
- **`PeriodArgs`**: `{ period_a_start: date, period_a_end: date, period_b_start: date, period_b_end: date, currency: str }`
- **`ToolEvidence`**: `{ source_type: str, label: str, record_ids: list[str], metrics: dict[str, str | int | None] }`
- **`ToolResult`**:
  ```json
  {
    "tool_name": "get_executive_overview",
    "ok": true,
    "currency": "EGP",
    "period": { "start_date": "2026-12-01", "end_date": "2026-12-31" },
    "summary": "Compact deterministic summary",
    "data": { "total_revenue": "1205000.00", "total_expenses": "906000.00", "net_profit": "299000.00" },
    "evidence": [{ "source_type": "analytics_overview", "label": "...", "record_ids": [], "metrics": {} }],
    "warnings": [],
    "error_code": null,
    "error_message": null
  }
  ```
- **`AgentActionEnvelope`** *(Phase B LLM JSON protocol)*:
  - `{"action": "call_tool", "reasoning": "...", "tool_name": "<in TOOL_NAMES>", "tool_args": {...}}`
  - `{"action": "conclude", "executive_summary": "...", "findings": [...], "recommendations": [...]}`
  - Abstention variant (Chat/Phase B): `{"abstain": true, "missing": ["..."]}`
- **`AgentClaim`**: `{ role: "cfo"|"growth"|"risk"|"operations", decision: str, round: int, stance: "support"|"oppose"|"caution"|"alternative", claim: str, confidence: float, objection_to_me: str, evidence_ids: list[str], accepted: bool }`
- **`VerifierEvent`**: `{ role: str, original_text: str, errors: list[str], replaced_with: str }`
- **`Finding`**: `{ severity: "info"|"low"|"medium"|"high"|"critical", category: str, title: str, detail: str, currency: str, period_start: date, period_end: date, evidence_ids: list[str] }`
- **`Recommendation`**: `{ priority: "low"|"medium"|"high"|"critical", action_type: str, title: str, rationale: str, requires_approval: bool, proposed_payload: dict, finding_index: int | None }`
- **`Memo`**: `{ recommendation: str, agreed: list[str], disagreements: list[str], assumptions: list[str], evidence_ids: list[str], confidence: float, consensus_pct: int }`
- **`WaterfallItem`**: `{ label: str, type: "start"|"delta"|"end", value: str, evidence_id: str | None }`
- **`RunResult`**: `{ formula_version: str, execution_mode: "local_ai"|"deterministic_fallback", currency: str, period: PeriodWindow, previous_period: PeriodWindow | None, steps: list, tool_calls: list (tagged E1..En), waterfall: list[WaterfallItem], findings: list[Finding], recommendations: list[Recommendation], agents: list[AgentClaim], verifier_events: list[VerifierEvent], memo: Memo | None, insights: list, warnings: list[str] }`
- **`ChatResponse`**: `{ answer: str, question_type: "descriptive"|"diagnostic"|"prescriptive", evidence_ids: list[str], evidence: list[ToolEvidence], abstained: bool, missing: list[str], warnings: list[str] }`
- **`CFOAgentRunCreateRequest`**: `{ objective: str, start_date: date, end_date: date, currency: str (len=3), allow_deterministic_fallback: bool = True, decision: { category: str, change_pct: Decimal (-100..100) } | None = None, demo_plant_wrong_number: bool = False }`

### 11.2 Agent Runtime Entrypoint Signatures (P1 → P3)

```python
def run_agent(
    db: Session,
    ctx: TenantContext,
    request: CFOAgentRunCreateRequest,
    on_progress: Callable[[dict[str, Any]], None],
    should_cancel: Callable[[], bool],
) -> RunResult: ...

def answer_chat(
    db: Session,
    ctx: TenantContext,
    question: str,
    period: PeriodWindow,
    currency: str,
) -> ChatResponse: ...

def build_insights(
    db: Session,
    ctx: TenantContext,
    period: PeriodWindow,
    currency: str,
) -> list[Finding]: ...
```

*(Note: `on_progress` receives structured step/tool updates so P3 persists progress into `cfo_agent_plan_steps`, `cfo_agent_tool_calls`, and `cfo_agent_runs.result` for live 2.5s frontend polling. Exact `on_progress` event payload keys: **REQUIRES TEAM AGREEMENT** between P1 & P3 tonight in `contracts.py`.)*

### 11.3 Financial Tool Registry Contract (P2 → P1, P3)

**Frozen `TOOL_NAMES` (21 Tools):**
- *Core Service Wrappers (10):* `get_executive_overview`, `get_revenue_breakdown`, `get_expense_breakdown`, `get_cash_flow_analysis`, `get_budget_variance`, `get_pnl_summary`, `search_transactions`, `get_transaction_detail`, `get_company_dimensions`, `inspect_data_quality`.
- *Analytical & OR Tools (11):* `compare_periods`, `get_waterfall`, `simulate_change`, `forecast`, `monte_carlo`, `sensitivity`, `what_if`, `budget_optimize`, `roi_analysis`, `pareto`, `spc_check`.

**Registry Interface:**
- `ToolRegistry.register(name, description, input_schema, handler)`
- `ToolRegistry.list() -> list[dict]` *(backs `GET /api/v1/cfo-agent/tools`)*
- `ToolRegistry.execute_tool(db: Session, ctx: TenantContext, name: str, raw_args: dict[str, Any]) -> ToolResult`
  - Unregistered tool → `ToolResult(ok=False, error_code="unknown_tool", ...)`
  - Invalid Pydantic args → `ToolResult(ok=False, error_code="invalid_args", ...)`
  - Infeasible LP → `ToolResult(ok=False, error_code="infeasible", ...)`

**Boardroom Tool Allowlists (Enforced by P1):**
- `cfo`: `get_budget_variance`, `get_waterfall`, `pareto`
- `growth`: `compare_periods`, `forecast`, `roi_analysis`, `simulate_change`
- `risk`: `monte_carlo`, `sensitivity`, `what_if`
- `operations`: `pareto`, `spc_check`, `budget_optimize`

### 11.4 Database & REST API Contract (P3 → P1, P4, P5)

**8 New Additive Tables (`models/cfo_agent.py`, migration `0004` revising `20261208_0003`):**
1. `cfo_agent_runs` *(includes partial unique index on `(company_id)` where `status IN ('queued', 'running')`)*
2. `cfo_agent_plan_steps`
3. `cfo_agent_tool_calls` *(includes `evidence_id` `E1..En`)*
4. `cfo_agent_agent_messages` *(stores Boardroom rounds + verifier `original_text`, `rejection_errors`, `replaced_text`)*
5. `cfo_agent_findings`
6. `cfo_agent_recommendations`
7. `cfo_agent_approvals` *(includes `executed_at`, `execution_result`)*
8. `cfo_agent_chat_messages`

**14 Endpoints under `/api/v1/cfo-agent`:**

| Method | Path | RBAC | Notes |
|---|---|---|---|
| `GET` | `/tools` | `get_tenant_context` | Lists registered tools & JSON schemas |
| `POST` | `/runs` | `require_write_role` | Validates objective, 3-char currency, `end >= start` (≤366d), `change_pct` (−100..100); returns `run_id` immediately; `409` if run/import active |
| `GET` | `/runs` | `get_tenant_context` | Paginated company run history |
| `GET` | `/runs/{id}` | `get_tenant_context` | Full run detail (`steps`, `tool_calls`, `findings`, `recommendations`, `approvals`, `agents`, `verifier_events`, `memo`, `waterfall`); marks stale runs `failed` |
| `POST` | `/runs/{id}/cancel` | `require_write_role` | Sets `cancel_requested=True` |
| `DELETE` | `/runs/{id}` | `require_admin_role` | Cascades delete of run and its child rows |
| `GET` | `/runs/{id}/evidence/{eid}` | `get_tenant_context` | Returns tool call inputs, summary, result & record details for `E1..En` |
| `GET` | `/runs/{id}/report` | `get_tenant_context` | Streams `application/pdf` generated by `report.py` |
| `POST` | `/chat` | `require_write_role` | Calls `answer_chat(...)`, persists to `cfo_agent_chat_messages` |
| `GET` | `/chat/history` | `get_tenant_context` | Returns company chat history |
| `POST` | `/scenarios/{type}` | `get_tenant_context` | Direct `ToolRegistry` call (no LLM); supports `forecast`, `monte_carlo`, `what_if`, `sensitivity`, `lp`/`budget_optimize`, `pareto`, `spc`/`spc_check`, `roi`/`roi_analysis` |
| `GET` | `/insights` | `get_tenant_context` | Calls `build_insights(...)` (top 3 verified insights) |
| `GET` | `/approvals` | `get_tenant_context` | Lists company approvals (`status=pending\|approved\|rejected`) |
| `POST` | `/approvals/{id}/decision` | `require_admin_role` | Atomic `pending → approved|rejected` (`409` on repeat, `404` cross-tenant); safe execution into `execution_result` |

**Safe Approval Executions (Zero Ledger Mutation):**
- `flag_transactions_for_review` → stores flagged transaction IDs in `execution_result`.
- `create_budget_alert` → stores category & threshold alert payload in `execution_result`.
- `export_audit_pack` → generates run PDF via `report.py` and saves path in `execution_result`.
- `review_vendor_contract` / `propose_adjustment` → stores structured human-review memo in `execution_result`.

### 11.5 Frontend Contract (P4)
- `frontend/src/types/api.ts` mirrors `contracts.py` v1.1 and `schemas/cfo_agent.py` verbatim (`CFOAgentRunCreateRequest`, `CFOAgentRunSummary`, `CFOAgentRunDetail`, `RunResult`, `CFOAgentApprovalItem`, `CFOAgentApprovalDecisionRequest`, `ChatResponse`, `ScenarioResult = ToolResult`).
- `frontend/src/lib/api.ts` exposes methods for all 14 endpoints above, sending Bearer JWT and `X-Company-Id` via the existing `request()` helper.
- Polling: `GET /runs/{id}` every `2.5s` while `status` is `queued` or `running`; stops immediately on `completed`/`failed`/`cancelled` and clears timers on unmount.
- `?demo=1` query flag reveals the "Inject Wrong Number" button (`demo_plant_wrong_number: true`), which backend ignores unless `cfo_agent_demo_mode=true`.

### 11.6 QA & Benchmark Contract (P5)
- **Delta Golden Ground Truth (12 months EGP, `status=posted`, `seed=42`):**
  - Nov → Dec Revenue: `1,170,000` → `1,205,000` (`+35,000`)
  - Nov → Dec Expenses: `817,000` → `906,000` (Dec Budget `825,000`, variance **`+81,000`**)
  - Nov → Dec Profit: `353,000` → `299,000` (`-54,000`)
  - Dec Waterfall deltas: `+35,000` Rev, **`-61,000` Marketing** (`153k → 214k` vs `155k` budget), `-24,000` Operations (`303k → 327k` vs `305k`), `-6,000` IT (`59k → 65k` vs `62k`), `+1,000` Admin (`50k → 49k` vs `51k`), `+1,000` Salaries (`252k → 251k` vs `252k`) → End `299,000`.
  - `simulate_change(Marketing, -15%)`: `214,000.00 × 15% = 32,100.00`.
  - `budget_optimize` (Digital 2.9 [40–90], Partnerships 3.4 [30–100], Events 1.8 [20–60], Total 215): Allocation **`90 / 100 / 25`**, Return **`+646`**, Shadow price `1.8`.
- **Contract Parity Test:** `test_cfo_agent_tools.py` asserts `set(registry.names) == set(TOOL_NAMES)`.
- **20-Question Benchmark Targets:** Numeric accuracy `≥ 98%`, unverified numbers `0`, evidence coverage `100%`, correct abstention `≥ 90%`, root-cause (`Marketing`) `≥ 90%`, analysis p50 `≤ 60s`, Boardroom `≤ 90s`. *(Always report actual measured values if any target is missed — never fabricate.)*

---

## 12. Git Workflow for Urgent One-Day Delivery

### Assigned Feature Branches (Preserved Exactly from P1–P5)
- `main` — Protected integration branch (no direct pushes).
- `feature/agent-runtime` — Person 1
- `feature/financial-tools` — Person 2
- `feature/agent-database-api` — Person 3
- `feature/cfo-agent-frontend` — Person 4
- `feature/qa-demo` — Person 5

### Fast-Track Integration Rules (Separate Workstations / Local Clones)
1. **Sync Before Coding:** Each developer pulls `main` tonight after P1 merges `contracts.py` v1.1 (`23:30`) and again after each integration checkpoint (`13:00`, `17:00`, `19:30`).
2. **Small, Frequent PRs:** Push first working slices by **11:00–13:00**; do not hold 8 hours of uncommitted work until evening.
3. **PR Review Gate (5–10 min SLA):** Technical Lead + any affected Primary Owner verify: (a) only owned files touched, (b) contract parity, (c) tests / `typecheck` pass.
4. **Shared-File Conflicts:** Resolved exclusively by the file's **Primary Owner** (Section 5.2). Never overwrite or discard another developer's changes.
5. **No Destructive Git Commands:** Never run `git push --force`, `git reset --hard`, or `git clean -fd` on shared branches.
6. **Code Freeze & Demo Tag:** Hard feature freeze at **20:00**. After P5 completes regression + 2 rehearsals, Technical Lead tags the final verified `main` commit as **`demo-v1.0-20261210`**.

---

## 13. Parallel Work and Mock Strategy (Zero Blocking)

| Person | Unblocked Immediately Using | Swap to Real Implementation At |
|---|---|---|
| **Person 1** | `mock_tools.py` (Delta numbers matching `ToolResult` & `TOOL_NAMES`) + in-memory `on_progress` callback | **13:00** (P2 5 core tools + P3 runner) → **17:00** (P2 remaining tools) |
| **Person 2** | Real existing `FinancialAnalyticsService`, `reports.py`, SQLAlchemy models + frozen `contracts.py` | Ready immediately; merges core 5 tools at **13:00**, full 21 tools by **19:30** |
| **Person 3** | Stub/mock runner behind `run_agent` signature for `POST /runs` (`11:00–13:00`) + frozen `contracts.py` | **13:00** (wires P1 real `run_agent` + `BackgroundTasks`) → **17:30** (`answer_chat`, `build_insights`) |
| **Person 4** | `mockAgentApi.ts` with Delta numbers + toggle switch (mock vs. live API) | **13:00–15:00** (live `/runs`) → **17:00** (Boardroom/Approvals) → **19:30** (Chat/Scenario Lab/PDF) |
| **Person 5** | Delta dataset, existing UI import verification, test harnesses & security payloads built from `contracts.py` | Activates each `test_cfo_agent_*.py` suite immediately as P1/P2/P3/P4 PRs land on `main` |

**Non-Negotiable Mock Rule:** Every mock (`mock_tools.py`, P3's stub runner, `mockAgentApi.ts`) must conform verbatim to `contracts.py` v1.1 so swapping mocks to real code requires zero structural rewrites.

---

## 14. Dependencies and Integration Checkpoints

| Checkpoint | Target Time (Thu Dec 10) | Must Be Merged & Working on `main` |
|---|---|---|
| **M0 — Contract Freeze** | **Wed 23:30** | P1 merges `contracts.py` v1.1 + verifies `qwen2.5:1.5b`; P3 verifies `reportlab` Arabic test; P5 shares verified Delta CSVs & baseline test counts. |
| **M1 — First Vertical Slice** | **Thu 13:00** | P1: `generate_structured_json`, `config.py`, Phase A runtime; P2: `ToolRegistry` + 5 core tools (`overview`, `compare`, `expenses`, `variance`, `waterfall`); P3: 8 tables + migration `0004` + `/tools` & `/runs` in `main.py`; P4: `/cfo-agent` shell + Launcher/Timeline/Findings/Evidence on mock → starts wiring live `/runs`. |
| **M2 — Boardroom, Verifier & Approvals** | **Thu 17:00** | P1: `synthesizer.py`, `verifier.py`, `boardroom.py`, `agents.py`, `deterministic_fallback`; P2: `simulate_change` + remaining core tools (`revenue`, `cash_flow`, `pnl`, `data_quality`, `transactions`, `dimensions`); P3: real `BackgroundTasks` runner, 409 lock, RBAC/isolation, `approval_service.py` + `/approvals`; P4: `WaterfallChart`, `BoardroomPanel` + Verifier + `?demo=1`, `RecommendationsApprovalQueue`. |
| **M3 — Chat, Scenario Lab & PDF** | **Thu 19:30** | P1: `chat.py`, `insights.py` (+ optional `intake.py`); P2: all OR/stats tools (`budget_optimize`, `monte_carlo`, `forecast`, `what_if`, `sensitivity`, `roi_analysis`, `pareto`, `spc_check`); P3: `/chat`, `/insights`, `/evidence`, `/scenarios/{type}`, `report.py` (`/report`); P4: `ChatPanel`, `ScenarioLab`, `InsightsCard`, `ReportPreview`, all error/fallback states. |
| **M4 — Code Freeze** | **Thu 20:00** | Feature freeze on `main`. Only P5-verified bug fixes allowed. |
| **M5 — Demo Ready** | **Thu 23:00** | All new tests green, zero new regressions, 20-question benchmark printed, backup recorded run + video saved, 2 full 5-minute rehearsals completed, tag `demo-v1.0-20261210` created. |

---

## 15. Definition of Done (Per Workstream)

- **Universal Gate (Every PR):** Only owned files modified; zero regressions in existing `pytest` (outside the 7 known baseline audit tests) or `frontend` (`npm run typecheck`, `npm run build`); port `8000` untouched; zero cloud AI endpoints; PR lists changed files and exact test output.
- **Person 1:** *"Why did profit drop?"* surfaces Marketing (`-61,000`) as #1 driver; *"Cut Marketing 15%?"* produces verified Boardroom `Memo` (agreement, disagreement, assumptions, confidence, `consensus_pct`); run completes cleanly with Ollama stopped (`deterministic_fallback`); planted wrong number is rejected and logged in `verifier_events`; Chat answers descriptive/diagnostic and abstains on missing departments; `test_local_ai_and_privacy.py` passes.
- **Person 2:** All 21 tools registered matching `TOOL_NAMES`; every tool matches `FinancialAnalyticsService` within `±0.01`; strict tenant & currency isolation; LP yields `90/100/25` (+646) and handles `infeasible`; Monte Carlo is reproducible for `seed=42`; zero edits to `analytics.py`/`reports.py`.
- **Person 3:** Migration `0004` upgrades cleanly on SQLite & PostgreSQL `5433`; all 14 endpoints work in `/docs` with exact RBAC (`viewer` read, `analyst+` run/chat/cancel, `admin/owner` approve/reject/delete); cross-tenant returns `404`; duplicate approval or concurrent run/import returns `409`; safe approval executions mutate zero ledger rows; PDF report downloads cleanly.
- **Person 4:** `/cfo-agent` works end-to-end against live backend (Question → Plan/Timeline → Waterfall → Boardroom/Verifier → Memo → Approval → Chat → Scenario Lab → PDF); every visible number opens `EvidenceDrawer`; `npm run typecheck` and `npm run build` pass; existing Dashboard pages untouched.
- **Person 5:** All 5 new backend test files + `cfo_agent_ui.test.mjs` pass; 20-question benchmark & 8 GB RAM/latency measured and recorded honestly; proposal fixes sent; 5-minute demo runs cleanly without developer intervention with backup run & backup video ready.

---

## 16. Consolidated One-Day Execution Timeline *(Replaces Old 10-Day Plan)*

> **Schedule Note:** Times come directly from `P1–P5` plans (`Wed Dec 9, 22:00–23:30` + `Thu Dec 10, 09:00–23:00`). P1's internal overlap (`13:00–15:00` synthesizer/integration vs `13:30–15:00` verifier) is sequenced cleanly below so `synthesizer.py` + `verifier.py` finish before `15:00` Boardroom work.

| Time | Person 1 (Runtime) | Person 2 (Tools) | Person 3 (DB & API) | Person 4 (Frontend) | Person 5 (QA & Demo) |
|---|---|---|---|---|---|
| **Wed 22:00–23:30** *(M0 Prep)* | Write & share `contracts.py` v1.1; `ollama pull qwen2.5:1.5b`; benchmark 3 Arabic JSON calls | Inspect `analytics.py` signatures; confirm category/dept dims with P1/P5; review `contracts.py` | Verify `alembic heads=0003`, port `8001`, `DataManagementAuditLog`, and Arabic `reportlab` test | Review `contracts.py` v1.1; start `types/api.ts`, `lib/api.ts`, `mockAgentApi.ts` | Generate Delta 12-mo EGP, dirty, USD, isolation & injection files; verify via UI import; record baseline |
| **Thu 09:00–10:00** | Add `generate_structured_json` (`local_ai/service.py`) + `config.py` fields; run privacy tests | Build `tool_registry.py`, `tool_schemas.py`, `PeriodArgs` | Build 8 models (`models/cfo_agent.py`) + migration `0004` | Finish types, `mockAgentApi.ts`, `/cfo-agent` route (`App.tsx`) & Sidebar link | Build `test_cfo_agent_tools.py` harness & `TOOL_NAMES` contract test |
| **Thu 10:00–11:00** | Build `mock_tools.py` (Delta values for core `TOOL_NAMES`) | Build `get_executive_overview`, `compare_periods`, `get_waterfall` | Run `alembic upgrade head` on SQLite & PostgreSQL `5433` + `repository.py` | Verify `/cfo-agent` renders cleanly on mock data | Expand tool accuracy, calendar-period & currency-isolation tests |
| **Thu 11:00–12:00** | Build `runtime.py` (Phase A + Phase B), `planner.py`, `state.py` | Finish `get_waterfall` (`start + deltas == end ± 0.01` assert) | Build `api/v1/cfo_agent.py` with stub runner (`/tools`, `POST/GET /runs`) + mount in `main.py` | Build `ObjectiveLauncher`, `AgentPlanTimeline`, `ToolCallsPanel` | Finalize core tool tests; prepare proposal fix checklist |
| **Thu 12:00–13:00** *(M1 @ 13:00)* | Build `protocol.py`, `prompts.py` (untrusted delimiters, Arabic rules) | Build `get_expense_breakdown`, `get_budget_variance`; **PR core 5 tools to `main`** | Complete stub `/runs` + `schemas/cfo_agent.py`; **PR DB + router to `main`** | Build `FindingsPanel` & `EvidenceDrawer` | Apply supervisor proposal fixes (numbers, diagrams, Ollama/React/PG) |
| **Thu 13:00–15:00** | Swap `mock_tools` → P2 `ToolRegistry`; build `synthesizer.py`, `deterministic_fallback`, and **`verifier.py`** (pure-code scaling & `verifier_events`) | `13:00–14:30`: `simulate_change`, `get_revenue_breakdown`<br>`14:30–15:00`: start `get_cash_flow_analysis` | Wire real `BackgroundTasks` (fresh `SessionLocal`, rebuilt `TenantContext`, `on_progress`, `should_cancel`) to P1 | Wire live `/runs` (`list`/`get`/`create`/`cancel`/`delete`) + 2.5s polling + mock/live toggle | Finish & send proposal (`12–15`); activate `test_cfo_agent_tools.py` & start runtime/API tests |
| **Thu 15:00–17:00** *(M2 @ 17:00)* | Build `boardroom.py` + `agents.py` (Round 1 seq + conditional Round 2, Moderator memo, verifier retry); **PR to `main`** | `15:00–16:00`: `cash_flow`, `pnl_summary`, `inspect_data_quality`<br>`16:00–17:00`: `search_transactions`, `get_transaction_detail`, `get_company_dimensions` | `15:00–16:30`: RBAC, isolation, `409` active-run/import lock, stale-run timeout, audit logs<br>`16:30–17:00`: start `approval_service.py` | Build `WaterfallChart`, `BoardroomPanel` (agents + Memo + Verifier + `?demo=1`) | Activate runtime, security & API tests; start 20-question `run_benchmark.py` |
| **Thu 17:00–18:00** | Build `chat.py` (deterministic classification, abstention, 30s cache, Verifier) | `17:00–17:30`: finish core tools PR<br>`17:30–18:00`: start `budget_optimize` (LP) | `17:00–17:30`: finish `/approvals` + `/decision` + cancel/delete<br>`17:30–18:00`: wire `/chat`, `/chat/history` | Build `RecommendationsApprovalQueue`, `RunHistoryList`, `InsightsCard` | Run RBAC, approval-transition, prompt-injection & Ollama-offline tests |
| **Thu 18:00–19:30** *(M3 @ 19:30)* | `18:00–19:00`: `insights.py` (+ optional `intake.py`)<br>`19:00–19:30`: tune `qwen2.5:1.5b` prompts & latency | `18:00–18:30`: finish `budget_optimize`, `monte_carlo`<br>`18:30–19:30`: `forecast`, `what_if`, `sensitivity`, `roi_analysis` | `18:00–18:30`: `/insights`, `/evidence/{eid}`<br>`18:30–19:30`: `/scenarios/{type}` + `report.py` (`/report`) | Build `ChatPanel` & `ScenarioLab` (What-if, MC histogram, Forecast CI80, LP, Pareto/SPC) | Run full 20-question benchmark (5 runs, `local_ai` vs `deterministic_fallback`, Boardroom vs single agent) |
| **Thu 19:30–20:00** *(M4 Freeze)* | Final Ollama-off & elapsed_ms check; prepare backup run | Finish `pareto`, `spc_check`; final PR to `main` | Verify OpenAPI `/docs` & Docker on `8001`/`5173`/`5433` | `ReportPreview`, all empty/loading/error/fallback states, `npm run typecheck && npm run build` | Run `test_cfo_agent_chat_report.py`, `cfo_agent_ui.test.mjs`, migration & 8 GB RAM check |
| **Thu 20:00–23:00** *(M5 Demo)* | **Code Freeze** — P5 bug fixes only; rehearse `2:00–4:15` | **Code Freeze** — P5 bug fixes only; rehearse `4:15–4:45` | **Code Freeze** — P5 bug fixes only; rehearse `0:30–1:15` | **Code Freeze** — P5 bug fixes only; rehearse `1:15–2:00` & `4:15–4:45` | Build `seed_demo_company.py`, `HACKATHON_DEMO_SCENARIO.md`, backup video, **2 full 5-min rehearsals**, tag `demo-v1.0-20261210` |

---

## 17. Demo Acceptance Criteria, Fallback & Delivery Risks

### 17.1 Prioritized Acceptance Matrix

| Tier | Capabilities That Must / Should Work |
|---|---|
| **`MUST HAVE`** *(Demo Blockers)* | 1. Clean Delta import via existing Flexible Import Wizard + verified Dashboard totals (`Nov 353k → Dec 299k`, Budget variance `+81k`).<br>2. Live CFO Agent run for *"Why did profit drop?"* identifying Marketing (`-61,000`) as #1 driver + Recharts Waterfall (`353k → 299k`) + clickable `EvidenceDrawer` for every number.<br>3. Live Boardroom run for *"Cut Marketing 15%?"* showing 4 agents (`CFO`, `Growth`, `Risk`, `Operations`), explicit agreement/disagreement, `revenue_coefficient` assumption, `consensus_pct`, and `Memo`.<br>4. Live Evidence Verifier rejection demo (`?demo=1` + `cfo_agent_demo_mode=true`) showing planted wrong number rejected and logged in `verifier_events`.<br>5. Safe Human-in-the-Loop Approval workflow (`pending → approved` by `admin`/`owner`, `execution_result` saved, zero ledger mutation).<br>6. Scenario Lab executing **LP Budget Optimization** (`90/100/25`, `+646`), **Monte Carlo** (`seed=42`), and **What-if** via `/scenarios/{type}`.<br>7. Full `deterministic_fallback` working cleanly when Ollama is stopped + zero cloud calls + port `8000` untouched.<br>8. Honest 20-question benchmark table (actual measured metrics) + pre-recorded backup run in `RunHistoryList` + backup video. |
| **`SHOULD HAVE`** | 1. Financial Chat (`POST /chat`) handling descriptive, diagnostic, prescriptive questions and abstaining on nonexistent departments.<br>2. Proactive `InsightsCard` (`GET /insights`, top 3 verified findings).<br>3. PDF Executive Report download (`GET /runs/{id}/report`) with period, currency, assumptions, and disclaimer.<br>4. Remaining Scenario Lab tools (`forecast` CI80, `sensitivity`, `pareto`, `spc_check`, `roi_analysis`). |
| **`OPTIONAL`** *(Cut First If Behind)* | 1. `intake.py` read-only wrapper inside `services/cfo_agent/`.<br>2. Boardroom Round 2 cross-critique when Round 1 already establishes clear multi-role disagreement.<br>3. Grouping `Admin + Salaries (+2k)` in `WaterfallChart`. |

### 17.2 Strict Non-Negotiables (What Must Never Be Faked)
- Never hardcode Monte Carlo median/probabilities, Waterfall totals, or benchmark scores.
- Never silently hide Ollama failures or route around `validate_local_ai_url` to a cloud LLM.
- Every numerical figure shown in the demo must trace to a real `ToolResult` (`E1..En`) verified against `FinancialAnalyticsService` (`±0.01`).

### 17.3 Live 5-Minute Demo Choreography & Fallback Plan
- `0:00–0:30` (**P5**): Problem framing.
- `0:30–1:15` (**P3**): Data import & data quality (only claims verified by actual `import_engine` output on the dirty file).
- `1:15–2:00` (**P4**): Existing deterministic SmartLedger Dashboard (Delta EGP figures).
- `2:00–3:30` (**P1**): *"Why did profit drop?"* → *"Cut Marketing 15%?"* + Waterfall + clickable Evidence + Boardroom Memo.
- `3:30–4:15` (**P1**): Trace + rejected planted wrong number (`verifier_events`, `?demo=1`).
- `4:15–4:45` (**P2** speaking, **P4** driving UI): Scenario Lab — LP (`90/100/25`), Monte Carlo, What-if.
- `4:45–5:00` (**P5**): PDF preview/download + actual Benchmark table + closing.
- **Fallback Ladder:** (1) If Ollama is slow (>30s) or offline on stage → run switches automatically to `deterministic_fallback` with transparent banner; (2) If live run stalls → open pre-verified run directly from `RunHistoryList`; (3) If host fails → play backup recorded video captured during `20:00–23:00` rehearsals.

### 17.4 Top Delivery Risks & Practical Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| **`qwen2.5:1.5b` slow (>30s) or weak Arabic JSON on 8 GB CPU** | Slow Boardroom / malformed JSON | P1 tests 3 Arabic calls tonight (`22:00–23:30`). If >30s or poor Arabic, lock structured templates for Arabic phrasing and use LLM strictly for compact reasoning/summarization; keep `deterministic_fallback` production-grade. |
| **Arabic RTL text broken in `reportlab` PDF** | Garbled PDF on stage | P3 tests `DejaVuSans` tonight. Either get Tech Lead sign-off tonight for `arabic-reshaper` + `python-bidi`, or emit clean English PDF headers with verified numbers & ISO currency codes. |
| **Late integration of 21 tools + 14 endpoints + 14 UI components in 11 hours** | Broken integration at 19:30 | Enforce **M1 (`13:00`)** and **M2 (`17:00`)** checkpoints strictly; prioritize `MUST HAVE` tools/components first; freeze at `20:00`. |
| **SQLite vs. PostgreSQL partial unique index mismatch** | Failing pytest or PG migration | Declare both `postgresql_where` and `sqlite_where` on `cfo_agent_runs` active-run index and test `alembic upgrade head` on both DBs at `10:00–11:00`. |

---

## 18. Reusable Antigravity Onboarding Prompt (One-Day Execution)

Every developer opens their own local clone of `SmartLedger` in Antigravity, replaces **`[X]`** (`1`–`5`), **`[PLAN_FILE]`** (`P1_agent_runtime.md` / `P2_financial_tools.md` / `P3_database_api.md` / `P4_frontend.md` / `P5_data_qa_demo.md`), and **`[BRANCH_NAME]`**, and sends:

```text
I have provided two documents:
1. `docs/TEAM_PARALLEL_DEVELOPMENT_GUIDE.md` (v2.0 — team-wide rules, file ownership, shared contracts v1.1, security/privacy, integration checkpoints)
2. `docs/[PLAN_FILE]` (my individual one-day execution plan)

You are now assigned exclusively to PERSON [X] on branch `[BRANCH_NAME]`.

Read BOTH documents completely before taking any action.
- `docs/[PLAN_FILE]` defines my exact implementation tasks and one-day schedule.
- `docs/TEAM_PARALLEL_DEVELOPMENT_GUIDE.md` defines team-wide rules, file ownership boundaries, reconciled shared contracts, and conflict resolutions.

First, inspect my current local repository (`git branch --show-current`, `git status`, `alembic` migrations, existing files, and any already-merged shared contracts) to verify its actual state.

Before editing ANY file or running ANY write/migration command, report back with:
1. My confirmed responsibilities and one-day checkpoints as PERSON [X].
2. The exact files I am allowed to create or modify (and any `COORDINATION REQUIRED` files needing Primary Owner / Tech Lead sign-off).
3. My current Git branch and working tree status.
4. Which upstream contracts/dependencies already exist in this local clone vs. are missing (and the contract-compliant mock I will use per Section 13).
5. Any shared-file conflicts, contract mismatches, or repository discrepancies detected locally.
6. My concise, demo-prioritized implementation and verification plan.
7. Explicit confirmation that I will obey all Forbidden Actions (Section 9), Mandatory Development Rules (Section 10), and File Ownership boundaries (Sections 5–8).

Strict rules:
- Do NOT assume another developer's unmerged work already exists in this local clone.
- Do NOT modify forbidden or unassigned files, and never overwrite another developer's changes.
- Report any shared-file conflict immediately before editing.
- Do NOT touch port 8000, weaken tenant isolation/RBAC, or add any cloud AI dependency/fallback.
- Prioritize a reliable, verified working demo over unnecessary refactoring or unapproved scope expansion.
- Do NOT begin editing until I approve your plan.

After approval, implement ONLY my assigned PERSON [X] tasks and report exact changed files, test results, and remaining blockers.
```

---

## 19. Change Management & Revision History

- **Contract Governance:** Any change to `contracts.py` v1.1, `TOOL_NAMES`, `/api/v1/cfo-agent/*` routes, or the 8-table schema requires explicit agreement from the Technical Lead and all affected workstream owners before merging to `main`.
- **Unplanned Bugs in Protected Files:** Never patch `READ ONLY` or `FORBIDDEN` files inside a feature branch. Report the bug with a minimal failing test to the Technical Lead for a coordinated fix PR.
- **Keep Working Trees Clean:** Never commit `.env`, secrets, `frontend/tsconfig.tsbuildinfo`, or temporary local reports.

### Change History

| Version | Date | Summary of Changes |
|---|---|---|
| `1.0` | `2026-12-09` | Initial master guide based on repository audit, 6 proposed DB tables, 10 tools, 7 endpoints, and a 10-day sprint schedule. |
| `2.0` | `2026-12-09` | Reconciled all five one-day hackathon execution plans (`docs/P1_agent_runtime.md` through `docs/P5_data_qa_demo.md`); replaced 10-day plan with Wed 22:00–Thu 23:00 schedule and 3 integration checkpoints; expanded contracts to v1.1 (21 tools, Multi-Agent Boardroom, pure-code Evidence Verifier, Chat, Insights, Scenario Lab, 8 tables, 14 endpoints, PDF report, 14 UI components, Delta dataset & 20-question benchmark); resolved 9 cross-plan conflicts/mismatches; added `MUST HAVE` / `SHOULD HAVE` / `OPTIONAL` demo acceptance criteria and updated dual-document Antigravity onboarding prompt. |
