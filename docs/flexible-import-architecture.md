# SmartLedger – Flexible Financial Data Import Engine Architecture

## 1. Overview & Design Principles

The SmartLedger Flexible Financial Data Import Engine upgrades the existing CSV/Excel ingestion workflow into a multi-dataset, audit-grade financial ingestion pipeline while preserving 100% backward compatibility with existing transaction imports, SQL read-only connectors, and financial analytics services.

### Core Invariants
1. **Strict Dataset Classification (Zero Silent Fallback):** Never assume every uploaded file contains financial transactions. All 10 financial dataset types are registered in a centralized schema registry; unsupported/planned dataset types are detected, clearly surfaced, and **blocked from falling back to `transactions`** (`UnsupportedDatasetTypeError` → HTTP 400).
2. **Deterministic Decimal Arithmetic:** All monetary values are parsed and quantized using Python `Decimal` with `ROUND_HALF_UP` to 2 decimal places (`Decimal("0.01")`). Floating-point arithmetic is never used for financial amounts or reconciliation totals.
3. **Never Guess Ambiguous Financial Inputs:**
   - Ambiguous slash/dash dates (e.g., `03/04/2026` where both day and month ≤ 12) are **refused** under `date_format="auto"` (`AMBIGUOUS_DATE_FORMAT`) until the user explicitly selects `DD/MM/YYYY` or `MM/DD/YYYY`.
   - Missing currencies under flexible `transform_options` (when `default_currency` is unset) are **rejected** (`MISSING_CURRENCY`) rather than silently assuming the company's base currency.
   - Missing required financial values are never inferred or fabricated.
4. **Non-Destructive Duplicate Protection:** Idempotency is enforced via deterministic source-scoped deduplication keys (and `external_id` when available). Distinct rows sharing only a date and amount are **never** auto-merged; instead they raise a `POTENTIAL_DUPLICATE_REVIEW` warning for human review.
5. **Reconciliation & Explicit Acknowledgment:** Every preview and completed import calculates exact per-currency source totals, accepted totals, rejected-invalid totals, rejected-duplicate totals, rounding deltas, and unexplained differences. When warnings, rejections, duplicates, or rounding deltas exist, explicit user acknowledgment (`acknowledge_warnings=true`) is enforced at the API boundary.
6. **Batch-Scoped Safe Rollback:** Every imported record is tagged with `import_job_id` and `source_id`. Rolling back an import batch refuses (HTTP 409) to delete any record that was modified after import (`updated_at > completed_at`) or referenced externally (e.g., an imported `Account` referenced by a later `Transaction` or `CashFlowEntry`), unless the user explicitly chooses `force_skip_modified=true` to preserve protected records while rolling back unmodified ones.

---

## 2. End-to-End Ingestion Pipeline

```mermaid
flowchart LR
    A["1. Upload CSV/XLSX"] --> B["2. Intelligent Inspection"]
    B --> C["3. Dataset Classification"]
    C --> D["4. Sheet Selection"]
    D --> E["5. Auto Column Mapping & Profiles"]
    E --> F["6. Transformation Rules"]
    F --> G["7. 3-Tier Row Validation & Preview"]
    G --> H["8. Per-Currency Reconciliation"]
    H --> I["9. Transactional Persistence & Audit"]
    I --> J["Safe Batch Rollback / Error Export"]
```

### Backend Module Layout (`backend/app/services/import_engine/`)

| Module | Responsibility |
| --- | --- |
| [`registry.py`](file:///f:/SmartLedger/backend/app/services/import_engine/registry.py) | Centralized 10-type `DATASET_REGISTRY`, field definitions, aliases, data types, validation metadata, and strict `assert_dataset_supported()` guard. |
| [`inspector.py`](file:///f:/SmartLedger/backend/app/services/import_engine/inspector.py) | Multi-sheet CSV/XLSX parser, empty row & duplicate header detector, column type profiler, date/decimal/thousand separator & ambiguity detector, currency detector, and ranked dataset classifier. |
| [`mapper.py`](file:///f:/SmartLedger/backend/app/services/import_engine/mapper.py) | Automatic column mapper combining exact aliases, header synonyms, data-type compatibility, and sample value patterns; emits per-field confidence (`high` / `medium` / `low` / `unmapped`) and `requires_mapping_confirmation`. |
| [`transformer.py`](file:///f:/SmartLedger/backend/app/services/import_engine/transformer.py) | Strict `Decimal` parser (US, European `1.234,56`, space separators, currency symbols, parenthesized negatives `(250.00)`), strict date parser (`auto`, ISO, DMY, MDY), ISO currency normalizer, whitespace/reference cleaners, boolean parser, and budget period end resolver. |
| [`validator.py`](file:///f:/SmartLedger/backend/app/services/import_engine/validator.py) | 3-tier row validator (`valid` / `warning` / `invalid` + `duplicate`), Debit/Credit normalization, negative amount handling, near-duplicate review warnings, per-currency `ImportReconciliationSummary` builder, and rejected-rows CSV exporter. |
| [`persistence.py`](file:///f:/SmartLedger/backend/app/services/import_engine/persistence.py) | Transactional (`begin_nested`) batch persistence for `transactions` (+ idempotent cash settlements for paid posted rows), `bank_statements`, `budgets`, and `chart_of_accounts`, plus `rollback_import_job()` with `RollbackProtectedError`. |

---

## 3. Dataset Schema Registry

All 10 dataset types are declared in [`registry.py`](file:///f:/SmartLedger/backend/app/services/import_engine/registry.py):

| Dataset Key | Destination Entity | Status | Key Required Fields |
| --- | --- | --- | --- |
| `transactions` | `transactions` (+ auto `cash_flow_entries` for paid posted rows) | **Implemented** | `transaction_date`, `description`, `amount` (or `debit`/`credit`), `type` (or inferred from Debit/Credit) |
| `bank_statements` (alias `cash_flow_entries`) | `cash_flow_entries` | **Implemented** | `entry_date`, `description`, `amount` (or `debit`/`credit`), `direction` (or inferred from Debit/Credit / negative sign) |
| `budgets` | `budgets` + `budget_lines` | **Implemented** | `period_start`, `line_type`, `planned_amount` (optional `budget_name`, `fiscal_year`, `period_end`, `department`, `category`) |
| `chart_of_accounts` | `accounts` | **Implemented** | `code`, `name`, `account_type` (`asset`, `liability`, `equity`, `revenue`, `expense`) |
| `sales_invoices` | `sales_invoices` | Registered (Planned) | `invoice_number`, `invoice_date`, `customer_name`, `total_amount` |
| `purchase_bills` | `purchase_bills` | Registered (Planned) | `bill_number`, `bill_date`, `vendor_name`, `total_amount` |
| `customers` | `customers` | Registered (Planned) | `name` |
| `vendors` | `vendors` | Registered (Planned) | `name` |
| `departments` | `departments` | Registered (Planned) | `name` |
| `products_services` | `products_services` | Registered (Planned) | `name` |

### Extensibility Path for `sales_invoices` and `purchase_bills` (No Major Refactoring)
Because `sales_invoices` and `purchase_bills` are already registered in `DATASET_REGISTRY` with full field schemas, header aliases, and classifier weights:
1. Add SQLAlchemy ORM models (e.g., `SalesInvoice`, `PurchaseBill`) with `company_id`, `source_id`, `import_job_id`, `source_row_id`, `deduplication_key`, and `updated_at` via an Alembic migration.
2. Add validation branches in `validator.py` (following the existing `bank_statements` / `budgets` / `chart_of_accounts` blocks) and persistence + rollback branches in `persistence.py`.
3. Flip `implemented=True` in `registry.py` and add sample CSV templates + end-to-end pytest tests.
4. No changes are required to file inspection, column mapping, mapping profiles, reconciliation math, API routing, or the 9-step frontend wizard.

---

## 4. Database Schema Extensions & Migration

Migration [`20261208_0002_flexible_import_engine.py`](file:///f:/SmartLedger/backend/alembic/versions/20261208_0002_flexible_import_engine.py) (chained from `20261201_0001`) plus automatic local SQLite column reconciliation in [`main.py`](file:///f:/SmartLedger/backend/app/main.py):

- **New table `import_mapping_profiles`:** Tenant-scoped reusable mapping templates (`company_id`, `name` unique per company, `dataset_type`, `column_mapping` JSON, `transform_options` JSON, `created_by_user_id`, timestamps).
- **`import_jobs` extensions:** `dataset_type` (`VARCHAR(60)`, default `'transactions'`), `transform_options` (JSON), `reconciliation_summary` (JSON).
- **`import_error_records` extensions:** `severity` (`'error'` | `'warning'`), `suggested_correction` (`TEXT`).
- **Batch lineage for safe rollback:**
  - `accounts`: nullable `source_id`, `import_job_id`, `source_row_id`, `raw_metadata`.
  - `budgets`: nullable `source_id`, `import_job_id`.
  - `budget_lines`: nullable `source_id`, `import_job_id`, `source_row_id`, `deduplication_key`, `raw_metadata`.

---

## 5. Reconciliation Invariant

For every currency $c$ present in an import file:

$$\text{UnexplainedDifference}_c = \text{SourceTotal}_c - \left(\text{AcceptedTotal}_c + \text{RejectedInvalidTotal}_c + \text{RejectedDuplicateTotal}_c + \text{RoundingDelta}_c\right)$$

- All terms are accumulated in exact `Decimal` precision and serialized as 2-decimal strings per currency (never summing mixed currencies without per-currency breakdown).
- Rows whose currency is missing (when no explicit `default_currency` is configured) are isolated under the `"UNKNOWN"` bucket in rejected totals so they never contaminate any valid ISO currency bucket.
- `requires_explicit_acknowledgment` is automatically set to `True` whenever any warnings, invalid rows, duplicate rows, rounding deltas, or non-zero unexplained differences exist.

---

## 6. API Surface (`backend/app/api/v1/data_sources.py`)

| Endpoint | Purpose |
| --- | --- |
| `GET /api/v1/imports/dataset-types` | Lists all 10 registered dataset schemas, fields, and `implemented` flags. |
| `GET /api/v1/imports/templates/{dataset_type}` | Downloads deterministic sample CSV template for supported dataset types. |
| `GET/POST/PUT/DELETE /api/v1/imports/mapping-profiles` | Tenant-isolated CRUD for reusable mapping & transformation profiles. |
| `POST /api/v1/imports/upload` | Uploads CSV/XLSX, runs intelligent inspection, auto-classifies (`dataset_type=auto`) or validates explicit type, returns mapping suggestions with confidence. Backward-compatible with legacy `target_entity`. |
| `POST /api/v1/imports/{job_id}/inspect` | Re-inspects a selected Excel worksheet and/or switched dataset type. |
| `POST /api/v1/imports/{job_id}/preview` | Runs 3-tier validation, duplicate detection, and per-currency reconciliation without mutating ledger tables. |
| `POST /api/v1/imports/{job_id}/preview/rejected-export` | Streams downloadable CSV of preview errors/warnings with original columns and suggested corrections. |
| `POST /api/v1/imports/{job_id}/confirm` | Enforces `confirm=true` and `acknowledge_warnings=true` (when required), executes transactional persistence, stores reconciliation summary & audit errors. |
| `GET /api/v1/imports/jobs/{job_id}/errors/export` | Streams downloadable CSV of persisted audit errors/warnings for any completed job. |
| `POST /api/v1/imports/jobs/{job_id}/rollback` | Safely rolls back an import batch, protecting modified or externally referenced records (HTTP 409 unless `force_skip_modified=true`). |

---

## 7. Frontend 9-Step Progressive-Disclosure Import Wizard

[`FileImportWizard.tsx`](file:///f:/SmartLedger/frontend/src/components/imports/FileImportWizard.tsx) implements a focused, step-by-step wizard integrated into [`DataSourcesPage.tsx`](file:///f:/SmartLedger/frontend/src/pages/DataSourcesPage.tsx):

1. **Upload** — Drag/select CSV/XLSX, optional target data source for idempotent re-imports, and one-click sample template downloads.
2. **Dataset Type** — Displays intelligent auto-detection banner with confidence score; allows selecting any of the 4 supported datasets while clearly flagging planned types as unsupported (no fallback).
3. **Sheet Selection** — Multi-sheet Excel selector with instant re-inspection and duplicate-header/empty-row warnings.
4. **Column Mapping** — Per-field confidence badges (`high` / `medium` / `low` / `unmapped`), live sample value preview, manual overrides, and Mapping Profile load/save/delete controls.
5. **Transformation Rules** — Explicit date format (highlighting ambiguity warnings), decimal & thousand separators, negative handling mode, optional explicit default currency, and budget period controls.
6. **Validation & Preview** — 3-tier counts (`Valid`, `Warnings`, `Errors`, `Duplicates`), filter tabs, original vs normalized values, deterministic suggested corrections, and pre-import Rejected Rows CSV export.
7. **Reconciliation** — Per-currency reconciliation table verifying `Source = Accepted + Rejected + Duplicates + Rounding` with `Unexplained Difference` indicator.
8. **Confirmation** — Mandatory explicit acknowledgment checkbox whenever warnings, rejections, duplicates, or rounding deltas exist.
9. **Completion Report** — Persisted batch summary, post-import per-currency reconciliation, Download Audit Errors CSV, and Safe Rollback trigger (also accessible anytime from the Data Sources Import History table).
