# SmartLedger REST API Documentation (v1)

Base URL: `http://localhost:8001/api/v1`  
Interactive Swagger UI: `http://localhost:8001/docs`  
OpenAPI JSON Schema: `http://localhost:8001/openapi.json`

## Authentication & Tenant Headers

All protected endpoints require:
- `Authorization: Bearer <JWT_TOKEN>`
- `X-Company-Id: <COMPANY_UUID>` (or `?company_id=<COMPANY_UUID>`) on all company-scoped endpoints. Access is verified against `company_memberships`; unauthorized company access returns `403 Forbidden`.

## Endpoints

### Authentication
- `POST /auth/register` — Register user and provision an isolated live company.
- `POST /auth/login` — Authenticate with email/password and receive JWT.
- `POST /auth/demo-login` — Provision/access explicit Demo Mode workspace.
- `GET /auth/me` — Fetch current user profile.
- `PATCH /auth/me` — Update current user profile.

### Companies, Settings & Budgets
- `GET /companies` — List companies the authenticated user belongs to.
- `POST /companies` — Provision a new isolated live company tenant.
- `GET /settings/company` / `PATCH /settings/company` — Company profile, base currency, fiscal year.
- `GET /settings/departments`, `POST /settings/departments`, `DELETE /settings/departments/{id}`
- `GET /settings/categories`, `POST /settings/categories`, `DELETE /settings/categories/{id}`
- `GET /settings/customers`, `GET /settings/vendors`
- `GET /budgets`, `POST /budgets`, `POST /budgets/{budget_id}/lines`

### Financial Analytics (Deterministic Decimal Engine)
- `GET /analytics/kpi-definitions` — Canonical formulas and audit notes for all KPIs.
- `GET /analytics/overview?start_date&end_date&currency` — Executive KPIs, Revenue vs Expenses, Expense by Department, Budget summary, Recent transactions, Data source freshness.
- `GET /analytics/revenue?start_date&end_date&currency&customer_id&category_id&department_id`
- `GET /analytics/expenses?start_date&end_date&currency&vendor_id&category_id&department_id`
- `GET /analytics/cash-flow?start_date&end_date&currency&direction&category`
- `GET /analytics/budget-vs-actual?start_date&end_date&currency&budget_id`

### Transactions & Traceability
- `GET /transactions` — Paginated, searchable, filterable ledger (`search`, `start_date`, `end_date`, `type`, `status`, `payment_status`, `operating_classification`, `currency`, `department_id`, `category_id`, `customer_id`, `vendor_id`, `source_id`, `page`, `page_size`).
- `GET /transactions/{transaction_id}` — Full audit detail including source file/SQL table, `source_row_id`, `import_job_id`, `deduplication_key`, `raw_metadata`, and linked `cash_flow_entries`.

### Data Sources, Excel/CSV Import & Read-Only SQL Connectors
- `GET /data-sources`, `DELETE /data-sources/{source_id}`
- `GET /imports/jobs`, `GET /imports/jobs/{job_id}/errors`
- `POST /imports/upload` — Upload `.xlsx`, `.xls`, or `.csv`; inspect sheets & headers.
- `POST /imports/{job_id}/inspect` — Switch Excel sheet and refresh suggested mapping.
- `POST /imports/{job_id}/preview` — Validate rows, check duplicates, preview normalized data.
- `POST /imports/{job_id}/confirm` — Requires `confirm: true`; runs transactional import & records `import_errors`.
- `POST /data-sources/sql/test` — Validate PostgreSQL or MySQL connection in read-only mode.
- `POST /data-sources/sql` — Validate, encrypt credentials at rest, and save SQL connector.
- `GET /data-sources/{source_id}/sql/schemas` — Discover schemas, tables, and views.
- `POST /data-sources/{source_id}/sql/preview` — Discover columns and sample rows.
- `PUT /data-sources/{source_id}/sql/mapping` — Save allowlisted table/column mapping and optional cursor column.
- `POST /data-sources/{source_id}/sql/sync-preview` — Preview and validate mapped SQL rows before sync.
- `POST /data-sources/{source_id}/sql/sync` — Execute incremental (cursor) or controlled full sync.

### Deterministic Reports & Exports
- `GET /reports/{report_type}` — JSON report preview (`profit_and_loss`, `revenue`, `expenses`, `cash_flow`, `budget_variance`).
- `GET /reports/{report_type}/export?format=csv|pdf&start_date&end_date&currency` — Download auditable CSV or PDF financial statement.

### Local-First Data Management & Local AI (Ollama)
- `GET /data-management/summary` — Record counts, active jobs, and backup summaries for the active company.
- `POST /data-management/clear-financial-data` — Owner/admin safe financial clear with automatic redacted backup.
- `POST /data-management/reset-demo` — Reset explicit demo workspace (`is_demo = true` enforced).
- `POST /data-management/reset-workspace` — Owner/admin full workspace reset with password confirmation and backup.
- `GET /local-ai/config`, `PUT /local-ai/config` — View/update per-company Ollama configuration (`LOCAL_AI_ENABLED=false` remains a hard server-level override).
- `GET /local-ai/health`, `POST /local-ai/test-connection` — Check Ollama status (`disabled` with zero outbound probes when disabled; `ready`/`model_missing`/`unreachable` when enabled).
- `POST /local-ai/imports/{job_id}/assist`, `POST /local-ai/imports/{job_id}/explain-errors`, `POST /local-ai/imports/{job_id}/summary` — Optional bounded-sample AI data-prep endpoints.

### Autonomous CFO Agent (13 Active Canonical Endpoints)
All endpoints live under `/api/v1/cfo-agent`, enforce JWT + `X-Company-Id` tenant isolation, and never allow the LLM to directly mutate ledger tables.

- `GET /cfo-agent/tools` — List all 21 registered read-only deterministic financial & Scenario Lab tools and their Pydantic schemas (viewer+).
- `POST /cfo-agent/runs` — Start an asynchronous CFO Agent investigation run (`202 Accepted`; analyst+; `409 Conflict` if an active run or data import is running).
- `GET /cfo-agent/runs` — Paginated run history for the active company (viewer+).
- `GET /cfo-agent/runs/{run_id}` — Full structured run detail (steps, tool calls `E1..En`, waterfall, findings, recommendations, approvals, Boardroom claims, Moderator memo, verifier events) powering the in-app 7-section Executive Report (viewer+). *(Note: legacy CFO Agent PDF export `GET /runs/{run_id}/report` was removed in favor of the interactive in-app Executive Report.)*
- `POST /cfo-agent/runs/{run_id}/cancel` — Cooperative cancellation of a queued/running investigation (analyst+).
- `DELETE /cfo-agent/runs/{run_id}` — Delete a terminal run and its child records (admin/owner).
- `GET /cfo-agent/runs/{run_id}/evidence/{evidence_id}` — Retrieve persisted raw tool call payload, metrics, and record IDs for `E1..En` (viewer+).
- `POST /cfo-agent/chat` — Evidence-verified bilingual (EN/AR) financial Q&A with explicit abstention and pure-code numeric verifier (analyst+).
- `GET /cfo-agent/chat/history` — Paginated tenant-scoped chat history (viewer+).
- `POST /cfo-agent/scenarios/{scenario_type}` — Direct zero-LLM execution of Scenario Lab tools (`what_if`, `monte_carlo`, `forecast`, `lp`/`budget_optimize`, `sensitivity`, `pareto`, `spc`/`spc_check`, `roi`/`roi_analysis`) (viewer+).
- `GET /cfo-agent/insights?start_date&end_date&currency&lang` — Up to 3 proactive deterministic financial insights (`lang=en|ar`, defaults to configured `CFO_AGENT_DEFAULT_LANGUAGE`) (viewer+).
- `GET /cfo-agent/approvals` — Paginated human-in-the-loop approval queue with optional `status` and `run_id` filters (viewer+).
- `POST /cfo-agent/approvals/{approval_id}/decision` — Atomically approve or reject a recommendation (admin/owner only; executes only allowlisted non-ledger actions; returns `409` on repeat decision).

### CFO Agent v1.3–v1.5 Additions (Additive, Backward-Compatible)
- **Registered Tools (23 total)** (`GET /cfo-agent/tools`): Includes `get_change_drivers` (period-over-period driver drill-down by vendor/department/customer with `record_ids`) and `estimate_marketing_response` (correlational OLS `rho_hat` estimate with leverage check `top_point_share` and `reliable` flag).
- **`POST /cfo-agent/runs`**: Optional `revenue_coefficient` (`0..10`, default `0`) and `mode` (`boardroom | single_agent`).
- **`GET /cfo-agent/runs/{run_id}`**: Includes `facts[]` (`F1..Fn` and named keys `F_rho_hat`, `F_breakeven`), `assumptions[]`, `fallback_reason` (`disabled | ollama_unavailable | timeout | busy | invalid_output | time_budget`), `elapsed_ms`, Round 2 `agents[].responds_to` + `claim_rendered`, and `memo.coefficient_scan[]`, `memo.breakeven_coefficient`, `memo.assumptions_detail[]`.
- **`POST /cfo-agent/chat`**: Optional `agent` (`auto | cfo | growth | risk | operations`) and `run_id`; returns `role`, `answer_rendered` (`RenderedText`: `{template, text, spans: [{start, end, fact_key, evidence_id}]}`), 4-level `drill_down[]`, `recommendations[]`, and `facts[]`; enforces per-user concurrency guard (`429`).
- **Scenario Lab (`POST /cfo-agent/scenarios/{type}`)**:
  - `lp` (`budget_optimize`): returns `unit` (`"thousand_EGP"`), `input_total_egp`, `return_gross`, `return_net`, `unallocated`, `shadow_price`, and explicit OLS contradiction warning.
  - `monte_carlo`: returns `target`, `target_source` (`"data" | "user"`), `sigma_mode` (`"all_changes" | "excluding_last"`), `median`, `p5`, `p95`, `prob_below_target`.
