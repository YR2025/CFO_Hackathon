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
- `GET /reports/{report_type}/export?format=csv|pdf&start_date&end_date&currency` — Download auditable CSV or PDF report.
