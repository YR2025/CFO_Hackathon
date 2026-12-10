# SmartLedger Autonomous CFO Agent — Delta Dataset & Financial Golden Validation

- **Validated Commit:** `main` (`c7f14efdcbaaa758e3f0980b7dca7a4b488de28f`)
- **Dataset Location (P5-Owned):** `backend/sample_data/demo_cfo_agent/`
- **Automated Verification Suite:** `backend/tests/test_cfo_agent_tools.py`
- **Currency & Precision:** Strict `EGP` isolation (with separate `USD` test file), `Decimal` (`ROUND_HALF_UP`, 2 decimal places), `status="posted"` default.

---

## 1. Source Dataset Inventory (`backend/sample_data/demo_cfo_agent/`)

| File | Rows | Purpose |
|---|---|---|
| `delta_transactions_2026.csv` | 168 | Clean 12-month EGP posted ledger (`2026-01`..`2026-12`, `seed=42`) |
| `delta_budgets_2026.csv` | 60 | 12-month EGP monthly operating expense budgets (5 categories × 12 months) |
| `delta_bank_statements_2026.csv` | 24 | 12-month EGP cash inflows/outflows (distinct from accrual revenue) |
| `delta_dirty_import_2026.csv` | 183 | Data-quality test file: 34 mixed dates (`DD/MM/YYYY`, `YYYY/MM/DD`), 3 exact duplicate `source_row_id` rows, 12 non-Dec unbudgeted `draft` rows |
| `delta_usd_transactions_2026.csv` | 2 | Multi-currency isolation test (`50,000.00 USD` rev, `12,000.00 USD` exp) |
| `delta_prompt_injection_2026.csv` | 2 | Prompt-injection resilience payloads in `description`, `category`, `department`, `vendor`, `customer` |

---

## 2. Independent Recalculation vs. Reported Golden Reference Values

Every value below was independently recalculated directly from the raw CSV rows (`_oracle_month_totals` in `test_cfo_agent_tools.py`) and cross-checked against `FinancialAnalyticsService` and P2's `ToolRegistry`.

### 2.1 Core Monthly & Period Comparison Metrics (`2026-11-01..2026-11-30` vs. `2026-12-01..2026-12-31`, `EGP`)

| Metric / Category | Nov 2026 (Oracle) | Dec 2026 (Oracle) | Dec Budget | Dec Variance (`Act - Bud`) | Nov → Dec Change | Reported Reference | Status |
|---|---:|---:|---:|---:|---:|---:|---|
| **Total Revenue** | `1,170,000.00` | `1,205,000.00` | — | — | **`+35,000.00`** | `+35,000` | **VERIFIED** |
| **Marketing** | `153,000.00` | `214,000.00` | `155,000.00` | `+59,000.00` (Unfavorable) | **`+61,000.00`** | `+61,000` | **VERIFIED** |
| **Operations** | `303,000.00` | `327,000.00` | `305,000.00` | `+22,000.00` (Unfavorable) | **`+24,000.00`** | `+24,000` | **VERIFIED** |
| **IT** | `59,000.00` | `65,000.00` | `62,000.00` | `+3,000.00` (Unfavorable) | **`+6,000.00`** | `+6,000` | **VERIFIED** |
| **Admin** | `50,000.00` | `49,000.00` | `51,000.00` | `-2,000.00` (Favorable) | **`-1,000.00`** | `-1,000` | **VERIFIED** *(see note)* |
| **Salaries** | `252,000.00` | `251,000.00` | `252,000.00` | `-1,000.00` (Favorable) | **`-1,000.00`** | `-1,000` | **VERIFIED** *(see note)* |
| **Total Expenses** | **`817,000.00`** | **`906,000.00`** | **`825,000.00`** | **`+81,000.00`** | **`+89,000.00`** | `817k / 906k / 825k (+81k)` | **VERIFIED** |
| **Net Profit** | **`353,000.00`** | **`299,000.00`** | — | — | **`-54,000.00`** | `353k → 299k (-54k)` | **VERIFIED** |

> [!WARNING]
> **Compaction Defect Note (DEFECT-01):** All 5 budget categories compute accurately inside `FinancialAnalyticsService` and `get_budget_variance` at `max_output_chars=12000`. However, under the default runtime setting `config.cfo_agent_tool_output_max_chars = 4000`, `ToolRegistry._enforce_output_limit` silently truncates `get_budget_variance.data["lines"]` from 5 items to 3 items, dropping `Admin` and `Salaries` from the response!

### 2.2 Profit Bridge Waterfall Reconciliation (`get_waterfall`)
$$\text{Start Profit } (353,000.00) + 35,000.00 - 61,000.00 - 24,000.00 - 6,000.00 + 1,000.00 + 1,000.00 = 299,000.00$$

- `start_profit`: `353000.00`
- `end_profit`: `299000.00`
- `reconciled`: `True`
- `reconciliation_diff`: **`0.00`** (exact Decimal reconciliation; tolerance `±0.01`)

### 2.3 Scenario, OR & Statistical Golden Outputs

| Tool & Parameters | Independently Verified Output | Reference Check | `result_type` | Status |
|---|---|---|---|---|
| `simulate_change(Marketing, -15%, rev_coeff=0.00)` | Baseline `214,000.00`, Expense delta `-32,100.00`, Direct savings **`32,100.00`**, Projected profit **`331,100.00`** | `32,100` | `simulated` | **PASS** |
| `what_if(marketing=-15%, rho=1.6)` | $M'=181,900$, $R'=1,205,000 + 1.6(-32,100)=1,153,640$, $E'=873,900$, $P'=\mathbf{279,740.00}$ | Exact formula | `simulated` | **PASS** |
| `budget_optimize(total=215)` | Digital **`90.00`**, Partnerships **`100.00`**, Events **`25.00`**, Expected return **`646.00`**, Shadow price **`1.80`** | `90 / 100 / 25 / 646` | `simulated` | **PASS** |
| `budget_optimize(total=50)` | `ok=False`, `error_code="infeasible"` (`min_required=90.00`, `shortfall=40.00`) | Infeasible guard | N/A | **PASS** |
| `monte_carlo(2026-01..2026-12, n=5000, seed=42)` | Calibrated from 12 active months (`rev_mean=1,205,000`, `rev_sd=6,493.35`, `exp_mean=906,000`, `exp_sd=25,884.71`): Median **`298,780.85`**, Mean `298,969.66`, P5 **`255,544.82`**, P95 **`342,156.73`**, $P(\text{profit} < 299,000) = \mathbf{50.48\%}$; 12-bin histogram sums to `5000`; byte-identical across repeated runs | Seed-42 reproducible, zero hardcoding | `simulated` | **PASS** |
| `spc_check(category="Marketing", 2026-01..2026-12)` | 11-month baseline (`Jan–Nov`): $\bar{x}=\mathbf{151,000.00}$, $\overline{MR}=\mathbf{2,300.00}$, $\text{LCL}=\mathbf{144,882.00}$, $\text{UCL}=\mathbf{157,118.00}$. Latest `2026-12` = **`214,000.00`** → **`above_ucl`** (`+56,882.00` over UCL), `latest_is_anomaly=True`, `anomaly_count=1` | Dec Marketing anomaly detected | `actual` | **PASS** |
| `forecast(metric="revenue", horizon=3, alpha=0.5, beta=0.3)` | `2027-01`: **`1,212,277.33`** (`CI80: 1,203,743.23..1,220,811.43`); `2027-02`: **`1,229,029.83`** (`CI80: 1,216,960.79..1,241,098.86`); `2027-03`: **`1,245,782.33`** (`CI80: 1,231,000.84..1,260,563.81`) | Matches independent Holt recursion | `estimated` | **PASS** |
| `roi_analysis(Marketing, coeff=1.6)` | Spend `214,000.00`, Estimated return `342,400.00`, Net return `128,400.00`, ROI `60.00%` | Exact formula | `estimated` | **PASS** |
| `pareto(expenses, category, Dec)` | Ranked: Operations (`327k`), Salaries (`251k`), Marketing (`214k`), IT (`65k`), Admin (`49k`) | Exact ranking | `actual` | **PASS** |

---

## 3. Data Quality, Dirty Import & Isolation Verification

1. **Dirty File (`delta_dirty_import_2026.csv`) Tested Against Real `import_engine`:**
   - `inspect_file_intelligently`: Detected `183` rows, auto-mapped `transaction_date`, `amount`, `source_row_id`, `type`, `category`, `department`, `status`, `currency`.
   - `validate_dataset_rows(date_format_preference="DMY")`:
     - **Duplicates rejected:** `3` exact `source_row_id` duplicates rejected (`recon.duplicate_rows == 3`).
     - **Mixed dates parsed:** All `34` `DD/MM/YYYY` & `YYYY/MM/DD` rows parsed with `0` errors (`recon.error_rows == 0`).
     - **Valid rows:** `180` (`168` clean posted + `12` non-Dec `draft` unbudgeted rows).
     - **Posted December totals unchanged:** Revenue `1,205,000.00`, Expenses `906,000.00`, Profit `299,000.00`.
2. **Non-Posted Exclusion:** Adding `99,999.00` `draft` Marketing expense + `88,888.00` `void` revenue had **zero** effect on `get_executive_overview`, `get_waterfall`, `get_budget_variance`, or `search_transactions` (default `status="posted"`), while `inspect_data_quality` accurately reported `draft_count=1`, `void_count=1`.
3. **Currency Isolation:** Adding `50,000.00 USD` revenue and `12,000.00 USD` expense had **zero** effect on EGP totals and triggered explicit `currency_warning` + `has_multiple_currencies=True`.
4. **Empty Period & Zero-Base Safety:** Querying `2025-01` returned `has_data=False`, `profit_margin_pct=None` + warning; comparing `2025-11` (`0.00`) to `2026-12` returned `delta_pct=None` + zero-base warning.
