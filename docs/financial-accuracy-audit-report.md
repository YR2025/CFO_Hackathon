# SmartLedger — Financial Accuracy Audit Report

**Audit Date:** 2026-12-07  
**Auditor Role:** Senior Financial Systems QA Engineer, Backend Test Engineer & Software Auditor  
**Audit Scope:** SmartLedger Phase 1 Deterministic Financial Data Platform (Backend Analytics, Ingestion/Reconciliation, Database Integrity, REST API, Independent SQL & Pandas Oracles, Frontend Formatting & UI Reconciliation Contracts)  
**Constraint Compliance:** Zero architectural rewrites, zero modifications to graduation project production code or configuration files, zero weakened assertions.

---

## 1. Executive Summary & Overall Execution Results

An independent financial audit and automated verification suite was built around a hand-calculated **Golden Financial Dataset** (`32` transaction rows across 3 years, 3 currencies, 4 statuses, duplicates, refunds, and invalid records; `8` standalone bank cash-flow rows; and `10` FY2026 monthly budget lines) and cross-verified across **four independent oracles**:

1. **Manual Golden Reference Oracle** (`backend/tests/fixtures/golden/expected_results.json`)
2. **Independent Raw SQL Oracle** (`sqlalchemy.text` queries directly on database tables)
3. **Independent Pandas Decimal Oracle** (`pandas.DataFrame` exact `Decimal` aggregation directly from source CSVs)
4. **Live SmartLedger FastAPI Endpoints & Frontend Formatters**

### Actual Observed Execution Summary

| Test Suite | Command Executed | Total | Passed | Failed | Notes |
|---|---|---:|---:|---:|---|
| **Backend Existing Regression Suite** | `backend\.venv\Scripts\pytest.exe backend\tests -v --tb=short` | 26 | **26** | **0** | Zero regressions in existing tests |
| **Backend Financial Audit Suite (New)** | *(included in above pytest run, 52 total)* | 26 | **19** | **7** | 4-way oracle & core KPIs pass; 7 strict audit findings surfaced |
| **Frontend Verification Suite (New)** | `node --test frontend/tests/financial_ui_verification.test.mjs` | 7 | **4** | **3** | Formatting & chart series pass; 3 UI reconciliation defects surfaced |
| **Frontend TypeScript Check** | `npm.cmd run typecheck` (`tsc --noEmit`) | — | **Pass** | **0** | Zero TypeScript errors |
| **Combined Automated Totals** | | **59** | **49** | **10** | **All 10 failures represent real, verified codebase defects/gaps** |

> **Auditor Disclaimer on Accuracy Claims:**  
> **SmartLedger is NOT certified as 100% financially accurate**, and passing automated tests must never be interpreted as a guarantee of 100% financial accuracy. Automated tests verify conformance against deterministic arithmetic rules and curated Golden scenarios; they cannot by themselves prove compliance with IFRS/GAAP, Egyptian tax law, multi-entity consolidation rules, FX revaluation, or unmodeled source-ERP edge cases. Furthermore, **10 strict audit tests failed**, exposing concrete defects in import validation, cross-source deduplication, budget overlap handling, missing growth KPIs, and UI-to-ledger drill-down reconciliation.

---

## 2. Passed Tests (Verified Accurate Behavior)

### 2.1 Backend Passed Tests (`45 / 52` passed)
- **4-Way Independent Oracle Verification (`test_audit_api_and_independent_oracle.py`):**
  - `test_four_way_verification_api_vs_manual_vs_sql_vs_pandas` — **PASSED**: Live HTTP responses from `/analytics/overview`, `/analytics/cash-flow`, `/analytics/budget-vs-actual`, `/reports/profit_and_loss`, and CSV export matched the Manual Golden JSON, Independent Raw SQL Oracle, and Independent Pandas Decimal Oracle to the exact cent across all H1 2026 EGP metrics (`Total Revenue = 71,600.31`, `Operating Revenue = 69,100.31`, `Non-Op Income = 2,500.00`, `Total Expenses = 39,200.30`, `Operating Profit = 34,600.01`, `Net Non-Op = -2,200.00`, `Net Profit = 32,400.01`, `Net Margin = 45.25%`, `Adjustments = 2,000.75` across `2` txns, `Opening Cash = 142,000.00`, `Inflows = 57,600.11`, `Outflows = 43,700.30`, `Net Cash Flow = 13,899.81`, `Closing Cash = 155,899.81`, `AR = 31,000.20`, `AP = 15,000.00`).
  - `test_api_date_range_filtering_and_invalid_range_rejection` — **PASSED**: Verified Q1 vs Q2 switching, empty 2024 range (`has_data=False`, `"0.00"`), and HTTP `400` on `end_date < start_date`.
  - `test_posted_filtered_transactions_endpoint_reconciles_to_revenue_and_expense_kpis` — **PASSED**: When `status=posted` is explicitly provided, `/api/v1/transactions` `total_amount_in_filter` reconciles exactly to `total_revenue` (`71,600.31`) and `total_expenses` (`39,200.30`).
- **Financial KPI Unit Tests (`test_audit_kpi_calculations.py` — 7 of 9 passed):**
  - `test_golden_revenue_expenses_operating_net_profit_and_margin_h1_egp` — **PASSED**
  - `test_golden_quarterly_kpis_and_derived_revenue_expense_growth` — **PASSED** (Q1→Q2 derived growth `+20.31%` rev, `+37.57%` exp; Jan→Feb MoM `+100.00%` rev, `-33.34%` exp)
  - `test_golden_budget_variance_calculations_and_zero_budget_handling` — **PASSED** (Q1 & H1 variances exact; June zero-budget returns `variance_pct=None`; unbudgeted `Tax Provision` flagged `no_budget`)
  - `test_golden_cash_flow_opening_inflows_outflows_and_closing_balance` — **PASSED** (running monthly balances reconcile identically to closing balance)
  - `test_golden_accounts_receivable_and_payable_cumulative_vs_period_scope` — **PASSED** (verified across `2025-12-31`, `2026-03-31`, `2026-06-30`)
  - `test_golden_pnl_waterfall_exact_structure_and_totals` — **PASSED** (all 19 waterfall lines in exact accounting order)
  - `test_zero_revenue_and_negative_profit_margin_behavior` — **PASSED** (`margin = None` on zero revenue; `-150.00%` on loss)
- **Data Integrity Tests (`test_audit_data_integrity.py` — 6 of 8 passed):**
  - `test_date_boundaries_inclusive_start_end_and_year_rollover` — **PASSED** (`2025-12-31`, `2026-01-01`, `2026-06-30`, `2027-01-05`)
  - `test_strict_currency_separation_across_egp_usd_eur` — **PASSED** (zero cross-currency contamination across EGP, USD, EUR; warning banner lists `EUR, USD`)
  - `test_decimal_precision_round_half_up_and_large_monetary_values` — **PASSED** (`100.005 -> 100.01`, `100.015 -> 100.02`, `0.10 + 0.20 = 0.30`, `999,999,999,999.99` summed cleanly to `1,000,000,000,200.32`)
  - `test_database_check_and_unique_constraints_enforced` — **PASSED** (all 5 DB `IntegrityError` constraints enforced)
  - `test_empty_dataset_and_missing_optional_dimensions` — **PASSED**
  - `test_company_level_data_isolation_for_golden_datasets` — **PASSED**
- **Import Reconciliation Tests (`test_audit_reconciliation.py` — 3 of 4 passed):**
  - `test_csv_import_row_count_and_monetary_reconciliation` — **PASSED** (`32 = 25 valid + 1 duplicate + 6 invalid`; all 7 error codes matched row-by-row; exact monetary reconciliation `source_gross - 10,000.10 dup - 5,950.00 invalid == db_gross`; `14` cash settlements generated; `8 = 6 valid + 1 dup + 1 invalid` on cash flow CSV)
  - `test_excel_multisheet_import_reconciles_identically_to_csv` — **PASSED** (Excel multi-sheet workbook produces cent-identical KPIs to CSV)
  - `test_reimporting_same_file_to_same_source_is_idempotent` — **PASSED** (`0` new rows, `0` new cash entries, identical KPIs)
- **Existing Backend Regression Suite (`26 / 26` passed):**
  - `test_api_transactions_and_reports.py` (1), `test_budget_and_cashflow.py` (2), `test_currency_isolation.py` (1), `test_excel_csv_import.py` (5), `test_financial_calculations.py` (3), `test_sql_connector_security.py` (13), `test_tenant_isolation.py` (1).

### 2.2 Frontend Passed Tests (`4 / 7` passed)
- `formatCurrency` exact 2-decimal precision, thousands separators, ISO currency codes, negative & null/NaN safety — **PASSED**
- `formatSignedCurrency` explicit `+`/`-` signs before currency code (`+EGP 1,000.00`, `-EGP 3,200.00`, `-EGP 2,200.00`, `+EGP 0.00`) — **PASSED**
- `formatPercent` 2-decimal precision and `null -> "N/A"` — **PASSED**
- `toNumber` & chart series monthly aggregation matching Golden Dataset H1 totals — **PASSED**

---

## 3. Failed Tests (Confirmed Audit Findings & Defects)

Every failing test below failed intentionally because assertions were kept strict against financial correctness invariants.

| # | Severity | Test Name | Observed vs Expected Discrepancy | Root Cause in Code |
|---|---|---|---|---|
| **F-01** | **High** | `test_audit_overview_kpi_drilldown_urls_reconcile_with_parent_kpis` + Frontend `OverviewPage KPI card drill-downs` | Parent **Total Revenue** KPI = `EGP 71,600.31`; clicking card opens `/transactions` with `Filtered Sum = EGP 185,600.31` (**+114,000.00 error** from draft + void rows). | `OverviewPage.tsx:132,141` navigates to `/transactions?type=revenue&currency=...` without `status=posted`, and `TransactionsPage.tsx:25` defaults `statusFilter` to `""`. |
| **F-02** | **High** | `test_audit_ar_kpi_drilldown_reconciles_with_parent_ar_total` | Parent **Accounts Receivable** KPI = `EGP 31,000.20`; clicking card yields `Filtered Sum = EGP 133,000.20` (**+102,000.00 error**). | Three compounded mismatches: `OverviewPage.tsx:194` omits `status=posted`, `TransactionsPage.tsx:76` passes `start_date` (dropping 2025 open AR of `12,000.00`), and `transactions.py:143` sums gross `Transaction.amount` instead of `Transaction.outstanding_amount`. (Same issue affects AP card.) |
| **F-03** | **High** | `test_audit_importer_rejects_outstanding_amount_exceeding_amount` | Row with `amount = 1,000.00` and `outstanding_amount = 1,500.00` was **accepted as valid** (`valid_rows = 1`, expected `0`). | `importer.py:447-450` only checks `out_amt < 0`, missing `out_amt > amt` validation. |
| **F-04** | **High** | `test_audit_paid_status_with_nonzero_outstanding_conserves_ar_plus_cash` | Contradictory row (`amount = 1,000.00`, `payment_status = 'paid'`, `outstanding_amount = 200.00`) produced `Cash = 800.00` and `AR = 0.00` (**`EGP 200.00` vanished**; `Cash + AR = 800.00 != 1,000.00`). | `_effective_outstanding` (`analytics.py:161`) forces `0.00` for `payment_status='paid'`, while `_compute_transaction_paid_amount` (`importer.py:625`) subtracts stored `outstanding_amount` (`200.00`), and importer does not reject or normalize the contradiction. |
| **F-05** | **High** | `test_audit_reimporting_same_file_via_new_data_source_does_not_duplicate_financials` | Re-uploading the identical CSV into a new `DataSource` (default `FileImportWizard` behavior) **doubled revenue** from `71,600.31` to `143,200.62`. | Deduplication in `importer.py:311-321` and `uq_transactions_company_source_dedup` is scoped to `(company_id, source_id, deduplication_key)`, and `FileImportWizard.tsx` does not pass `data_source_id` or warn on cross-source duplicate `external_id`. |
| **F-06** | **Medium** | `test_audit_budget_overlap_proration_for_quarterly_budget_line` | Quarterly budget line (`2026-01-01..2026-03-31`, `90,000.00`) reported `budgeted_revenue = 90,000.00` (100% unprorated) when querying January (`2026-01-01..2026-01-31`). | `analytics.py:981-990` fetches all overlapping `BudgetLine` rows (`period_start <= end_date AND period_end >= start_date`) and sums full `planned_amount` into `month_key(period_start)`. |
| **F-07** | **Medium** | `test_audit_explicit_revenue_and_expense_growth_kpi_fields_present` | `OverviewResponse` lacks `revenue_growth_pct` and `expense_growth_pct` fields. | Period-over-period growth KPIs are not yet implemented in `analytics.py` or frontend KPI cards. |
| **F-08** | **Medium** | Frontend `AUDIT: RevenuePage and ExpensesPage detail tables filter status=posted` | `RevenuePage.tsx` and `ExpensesPage.tsx` fetch `listTransactions` without `status: 'posted'`. | Draft/pending/void rows render in the detail tables directly beneath posted-only Revenue/Expense KPIs. |
| **F-09** | **Low–Med** | Frontend `AUDIT: DonutBreakdownChart aggregates >6 departments into an Other bucket` | `DonutBreakdownChart` runs `items.slice(0, 6)` without an `"Other"` aggregation slice. | If a company has 7+ expense departments, visible donut shares sum to `<100%` of total expenses (same top-8 truncation in `HorizontalBreakdownChart`). |

---

## 4. Untested Functionality

The following areas were **not** exercised by live execution in this audit run and remain unverified:

1. **Live External PostgreSQL & MySQL Read-Only Connectors (`sql_connector.py`):** Only static SQL guard unit tests, allowlisted query builder tests, and credential encryption tests ran; no live remote PostgreSQL or MySQL database sync, incremental cursor resume, or network timeout handling was executed.
2. **PostgreSQL Production Engine Execution:** All pytest suites run against SQLite (`conftest.py`). PostgreSQL-specific behaviors (`Numeric(18, 2)` native SQL `SUM` precision vs SQLite float `SUM`, Alembic migration `20261201_0001_initial_schema.py` execution, concurrent row locking) were not tested against a live PostgreSQL 16 instance.
3. **Full Browser End-to-End Rendering (Playwright / Cypress):** Frontend verification tested `format.ts` execution and source-level component/drill-down contracts in Node 24, not live DOM rendering of Recharts SVG tooltips, responsive breakpoints, PDF downloads in browser, or interactive date-picker state transitions.
4. **PDF Report Visual & Text Parsing (`render_report_pdf`):** Tests verify valid `%PDF` binary headers and HTTP `200`, not extracted text accuracy or multi-page table pagination inside generated PDFs.
5. **Concurrency & High-Volume Load Testing:** Concurrent multi-user imports, simultaneous backfill invocations, and 100k+ row ledger performance were not benchmarked.
6. **Authentication Edge Cases & RBAC Matrix:** Viewer/analyst write restrictions on every ingestion/settings endpoint and JWT expiry/revocation flows were outside this financial calculation audit scope.

---

## 5. Known Limitations

- **SQLite Aggregation Type Semantics:** In `backend/app/api/v1/transactions.py:143`, `func.sum(Transaction.amount)` returns a Python `float` under SQLite before `d_quant(...)` converts it via `Decimal(str(value))`. For very large sums (`> 10^15`), SQLite float aggregation could introduce rounding error (PostgreSQL returns exact `Decimal`).
- **Ambiguous Date Parsing Order (`importer.py:168`):** `_parse_date` tests `%d/%m/%Y` before `%m/%d/%Y`, silently interpreting `"03/04/2026"` as April 3 without user locale selection.
- **Case-Sensitive Dimension Lookup Across Imports (`importer.py:537,564`):** Within one import batch, department/category caches lowercase keys, but database lookups use exact case (`Department.name == name.strip()`), so `"Sales"` and `"sales"` in separate imports create duplicate dimensions.
- **Single Active Budget Selection Across Multi-Year Ranges (`analytics.py:880`):** Selecting a date range spanning two fiscal years only loads the single latest active budget.
- **Loss-Budget `variance_pct` Sign Inversion (`analytics.py:1112`):** When `budgeted_profit < 0` (planned loss), `((actual - budget) / budget) * 100` divides by a negative denominator, inverting the variance percentage sign.

---

## 6. Financial Definitions Requiring Stakeholder Clarification

Before remediating the audit findings above, finance and product stakeholders should sign off on the following accounting policy decisions:

1. **Refunds, Credit Notes & Returns Policy:** How should refunds be represented given `transactions.amount >= 0`? Options: (a) add a signed `contra_revenue` / `credit_note` transaction type that reduces Net Revenue, or (b) add an explicit `direction` (`credit`/`debit`) on `adjustment` entries and decide whether operating adjustments impact Operating Profit & Net Profit.
2. **Adjustments Treatment on P&L:** Confirm whether `type = 'adjustment'` should remain an unsigned reconciliation memo below `Net Profit` (current implementation) or carry a debit/credit sign and flow into `Net Profit`.
3. **Revenue & Expense Growth Basis:** Define standard comparison periods (prior contiguous period of equal length vs MoM vs YoY) and display behavior when prior-period baseline is `0.00`.
4. **AR / AP Scope Across Views:** Clarify whether `RevenuePage` (`Uncollected Receivables`) and `ExpensesPage` (`Outstanding Payables`) should display cumulative `<= end_date` balances (matching Executive Overview) or remain explicitly labeled as "Period Uncollected Receivables (`start_date` to `end_date`)".
5. **Budget Overlap Pro-Rating Rule:** Define whether quarterly/annual `BudgetLine` amounts should be calendar-day pro-rated when queried over a sub-period, or restricted to matching period granularity.
6. **Cross-Source Deduplication Scope:** Confirm whether `external_id` (`source_row_id`) should be unique per company (preventing accidental double-uploads via the UI wizard) or remain per data source with an explicit UI option to append to an existing data source.

---

## 7. Audit Artifacts Inventory

| Deliverable | Path |
|---|---|
| Financial KPI Definitions Document | [docs/financial-kpi-audit-definitions.md](file:///f:/SmartLedger/docs/financial-kpi-audit-definitions.md) |
| Golden Dataset — Transactions CSV | [backend/tests/fixtures/golden/golden_transactions.csv](file:///f:/SmartLedger/backend/tests/fixtures/golden/golden_transactions.csv) |
| Golden Dataset — Cash Flow CSV | [backend/tests/fixtures/golden/golden_cash_flow.csv](file:///f:/SmartLedger/backend/tests/fixtures/golden/golden_cash_flow.csv) |
| Golden Dataset — Multi-Sheet Excel Workbook | [backend/tests/fixtures/golden/golden_dataset.xlsx](file:///f:/SmartLedger/backend/tests/fixtures/golden/golden_dataset.xlsx) |
| Golden Dataset — Budget Plan JSON | [backend/tests/fixtures/golden/golden_budgets.json](file:///f:/SmartLedger/backend/tests/fixtures/golden/golden_budgets.json) |
| Independent Expected Results Reference | [backend/tests/fixtures/golden/expected_results.json](file:///f:/SmartLedger/backend/tests/fixtures/golden/expected_results.json) |
| Golden Fixture Seeding Helper | [backend/tests/golden_helpers.py](file:///f:/SmartLedger/backend/tests/golden_helpers.py) |
| Financial KPI Unit Tests | [backend/tests/test_audit_kpi_calculations.py](file:///f:/SmartLedger/backend/tests/test_audit_kpi_calculations.py) |
| Data Integrity Tests | [backend/tests/test_audit_data_integrity.py](file:///f:/SmartLedger/backend/tests/test_audit_data_integrity.py) |
| Import Reconciliation Tests | [backend/tests/test_audit_reconciliation.py](file:///f:/SmartLedger/backend/tests/test_audit_reconciliation.py) |
| API + Independent SQL & Pandas Oracle Tests | [backend/tests/test_audit_api_and_independent_oracle.py](file:///f:/SmartLedger/backend/tests/test_audit_api_and_independent_oracle.py) |
| Frontend Verification Tests | [frontend/tests/financial_ui_verification.test.mjs](file:///f:/SmartLedger/frontend/tests/financial_ui_verification.test.mjs) |
| Financial Accuracy Audit Report | [docs/financial-accuracy-audit-report.md](file:///f:/SmartLedger/docs/financial-accuracy-audit-report.md) |
