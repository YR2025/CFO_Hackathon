# SmartLedger — Financial KPI Definitions & Audit Specification

**Audit Scope:** SmartLedger Phase 1 Deterministic Financial Data Platform  
**Audited Codebase Sources:**
- Backend analytics engine: `backend/app/services/analytics.py`
- Backend reporting engine: `backend/app/services/reports.py`
- Backend ingestion & cash settlement engine: `backend/app/services/importer.py`
- Backend data models: `backend/app/models/transactions.py`, `dimensions.py`, `budgets.py`
- Backend API routes: `backend/app/api/v1/analytics.py`, `reports.py`, `transactions.py`
- Frontend formatting & presentation: `frontend/src/lib/format.ts`, `frontend/src/pages/OverviewPage.tsx`, `RevenuePage.tsx`, `ExpensesPage.tsx`, `CashFlowPage.tsx`, `BudgetVsActualPage.tsx`, `ReportsPage.tsx`, `TransactionsPage.tsx`, `frontend/src/components/charts/FinancialCharts.tsx`

---

## Global Calculation Conventions

| Dimension | Actual Implementation Rule | Code Reference |
|---|---|---|
| **Numeric Precision** | Python `decimal.Decimal` quantized to `Decimal("0.01")` (`Numeric(18, 2)` in SQLAlchemy). Serialized as fixed 2-decimal strings (`"1234.56"`). | `analytics.py:41-55` |
| **Rounding Mode** | `decimal.ROUND_HALF_UP` (halfway values `.xx5` round away from zero). Applied per-row (`d_quant`), on running/final sums, and on percentage outputs (`pct_str`). | `analytics.py:46-62`, `importer.py:180-195` |
| **Tenant Isolation** | Every query filters `company_id == ctx.company.id` derived from authenticated `X-Company-Id` membership. | `analytics.py`, `api/deps.py` |
| **Currency Isolation** | Strict single-currency filtering (`currency == selected_currency.upper()`). No FX conversion and no cross-currency summation. Overview surfaces `currency_warning` if other posted currencies exist in `[start_date, end_date]`. | `analytics.py:281-306` |
| **Effective Classification** | `tx.category.classification` if `tx.category` exists and is `'operating'` or `'non_operating'`; otherwise falls back to `tx.operating_classification or 'operating'`. | `analytics.py:140-143` |
| **Effective Outstanding** | `0.00` if `payment_status in ('paid', 'not_applicable')`; else `tx.outstanding_amount` if `> 0`; else `tx.amount` if `payment_status == 'unpaid'`; else `0.00`. | `analytics.py:160-169` |
| **Default Date Range** | If omitted on API calls, defaults to current calendar year (`YYYY-01-01` to `YYYY-12-31`). `end_date < start_date` returns HTTP `400`. | `api/v1/analytics.py:24-33` |
| **Frontend Display** | `Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })` prefixed with uppercase ISO currency code (`EGP 1,234.56`). `formatSignedCurrency` places `+`/`-` before the currency code (`+EGP 31,220.89`, `-EGP 500.00`). | `frontend/src/lib/format.ts:1-27` |

---

## 1. Audited KPI Specifications

### 1.1 Total Revenue (`total_revenue`)
- **Formula:**
  $$\text{Total Revenue} = \sum_{t \in T_{\text{rev}}} \text{quant}_{0.01}(t.\text{amount})$$
- **Required DB Fields:** `transactions.company_id`, `transactions.currency`, `transactions.status`, `transactions.transaction_date`, `transactions.type`, `transactions.amount`.
- **Included:** `type = 'revenue'` AND `status = 'posted'`. Includes both `operating` and `non_operating` revenue.
- **Excluded:** `type IN ('expense', 'adjustment')`, `status IN ('draft', 'pending', 'void')`, other currencies, other companies.
- **Date Filtering:** Inclusive range: `start_date <= transaction_date <= end_date`.
- **Currency Handling:** Strictly `transactions.currency == selected_currency`.
- **Null / Zero Behavior:** Empty dataset returns `"0.00"`. `amount` is `NOT NULL` and `>= 0`.
- **Rounding:** Each row quantized to `0.01` (`ROUND_HALF_UP`), final sum quantized to `0.01`.

### 1.2 Operating Revenue (`operating_revenue`) & Non-Operating Revenue / Income (`non_operating_revenue`)
- **Formula:**
  $$\text{Operating Revenue} = \sum_{t \in T_{\text{rev}},\; \text{cls}(t)=\text{'operating'}} t.\text{amount}, \qquad \text{Non-Operating Income} = \sum_{t \in T_{\text{rev}},\; \text{cls}(t)=\text{'non\_operating'}} t.\text{amount}$$
  $$\text{Total Revenue} = \text{Operating Revenue} + \text{Non-Operating Income}$$
- **Required DB Fields:** Same as Total Revenue plus `transactions.operating_classification`, `transactions.category_id`, `categories.classification`.
- **Included / Excluded:** Posted `revenue` split deterministically by `_effective_classification(tx)`.
- **Date / Currency / Null / Rounding:** Same as Total Revenue; returns `"0.00"` when empty.

### 1.3 Total Expenses (`total_expenses`), Operating Expenses (`operating_expenses`), Non-Operating Expenses (`non_operating_expenses`)
- **Formula:**
  $$\text{Total Expenses} = \sum_{t \in T_{\text{exp}}} \text{quant}_{0.01}(t.\text{amount}) = \text{Operating Expenses} + \text{Non-Operating Expenses}$$
- **Required DB Fields:** `transactions.company_id`, `currency`, `status`, `transaction_date`, `type`, `amount`, `operating_classification`, `category_id`, `categories.classification`.
- **Included:** `type = 'expense'` AND `status = 'posted'`.
- **Excluded:** `revenue`, `adjustment`, and `draft`/`pending`/`void`.
- **Date Filtering:** Inclusive `start_date <= transaction_date <= end_date`.
- **Null / Zero / Rounding:** Returns `"0.00"` when no matching expenses; `ROUND_HALF_UP` to `0.01`.

### 1.4 Operating Profit (`operating_profit`) & Operating Margin (`operating_margin_pct`)
- **Formula:**
  $$\text{Operating Profit} = \text{Operating Revenue} - \text{Operating Expenses}$$
  $$\text{Operating Margin (\%)} = \begin{cases} \text{null} & \text{if } \text{Operating Revenue} = 0 \\ \text{quant}_{0.01}\!\left(\dfrac{\text{Operating Profit}}{\text{Operating Revenue}} \times 100\right) & \text{otherwise} \end{cases}$$
- **Required DB Fields:** Same as Operating Revenue and Operating Expenses.
- **Included / Excluded:** Excludes all `non_operating` revenue, `non_operating` expenses, and all `adjustment` transactions.
- **Null / Zero Behavior:** `operating_profit` can be negative (operating loss); `operating_margin_pct` returns `None` (`"N/A"` in UI) when `Operating Revenue == 0.00` to prevent division by zero.
- **Rounding:** `ROUND_HALF_UP` to 2 decimal places (`0.01`).

### 1.5 Net Non-Operating (`net_non_operating`)
- **Formula:**
  $$\text{Net Non-Operating} = \text{Non-Operating Income} - \text{Non-Operating Expenses}$$
- **Required DB Fields:** Posted `revenue` and `expense` transactions with effective classification `'non_operating'`.
- **UI Presentation:** Displayed in the Executive Overview Net Profit card subtitle via `formatSignedCurrency` (`Net Non-Op: +EGP X` or `Net Non-Op: -EGP X`).

### 1.6 Net Profit (`net_profit`) & Net Profit Margin (`profit_margin_pct`)
- **Formula:**
  $$\text{Net Profit} = \text{Operating Profit} + \text{Net Non-Operating} = \text{Total Revenue} - \text{Total Expenses}$$
  $$\text{Net Profit Margin (\%)} = \begin{cases} \text{null} & \text{if } \text{Total Revenue} = 0 \\ \text{quant}_{0.01}\!\left(\dfrac{\text{Net Profit}}{\text{Total Revenue}} \times 100\right) & \text{otherwise} \end{cases}$$
- **Included / Excluded:** Includes all posted `revenue` and `expense` (both operating and non-operating). **Excludes** `type = 'adjustment'` transactions (reported separately in the P&L Adjustments reconciliation section).
- **Date Filtering:** Inclusive `[start_date, end_date]`.
- **Null / Zero Behavior:** Returns `None` (`"N/A"`) for `profit_margin_pct` when `Total Revenue == 0.00`. Supports negative net profit (net loss) and negative margins.
- **Rounding:** `ROUND_HALF_UP` to `0.01`.

### 1.7 Adjustments Reconciliation (`total_adjustments`, `adjustments_count`)
- **Formula:**
  $$\text{Total Adjustments} = \sum_{t \in T_{\text{adj}}} \text{quant}_{0.01}(t.\text{amount})$$
- **Required DB Fields:** `transactions.type = 'adjustment'`, `status = 'posted'`, `currency`, `transaction_date`, `amount`, `operating_classification`, `category_id`, `raw_metadata`, `import_jobs.column_mapping`.
- **Category Resolution:** Because `categories` table has `CHECK (type IN ('revenue', 'expense'))`, imported adjustment categories are resolved from `tx.category.name` if present, else `tx.raw_metadata` via `import_job.column_mapping["category"]` or common keys (`category`, `category_name`, `account_category`), falling back to `"Uncategorized"`.
- **Accounting Treatment:** Displayed as a separate reconciliation memo section below `Net Profit` in the P&L report; **not** added to or subtracted from `Net Profit` because `transactions.amount >= 0` stores unsigned magnitudes without a debit/credit sign.

### 1.8 Cash Flow KPIs (`opening_balance`, `cash_inflows`, `cash_outflows`, `net_cash_flow`, `closing_balance` / `cash_balance`)
- **Formulas:**
  $$\text{Base Opening} = \sum_{\substack{a \in \text{accounts} \\ a.\text{sub\_type}=\text{'cash'},\; a.\text{is\_active}=\text{true}}} a.\text{opening\_balance}$$
  $$\text{Prior Net} = \sum_{\substack{c \in C_{\text{posted}} \\ c.\text{entry\_date} < \text{start\_date} \\ c.\text{direction}=\text{'inflow'}}} c.\text{amount} \;-\; \sum_{\substack{c \in C_{\text{posted}} \\ c.\text{entry\_date} < \text{start\_date} \\ c.\text{direction}=\text{'outflow'}}} c.\text{amount}$$
  $$\text{Opening Balance} = \text{Base Opening} + \text{Prior Net}$$
  $$\text{Cash Inflows} = \sum_{\substack{c \in C_{\text{posted}} \\ \text{start\_date} \le c.\text{entry\_date} \le \text{end\_date} \\ c.\text{direction}=\text{'inflow'}}} c.\text{amount}, \qquad \text{Cash Outflows} = \sum_{\substack{c \in C_{\text{posted}} \\ \text{start\_date} \le c.\text{entry\_date} \le \text{end\_date} \\ c.\text{direction}=\text{'outflow'}}} c.\text{amount}$$
  $$\text{Net Cash Flow} = \text{Cash Inflows} - \text{Cash Outflows}$$
  $$\text{Closing Cash Balance} = \text{Opening Balance} + \text{Net Cash Flow}$$
- **Required DB Fields:** `accounts` (`company_id`, `currency`, `is_active`, `sub_type`, `opening_balance`) and `cash_flow_entries` (`company_id`, `currency`, `status`, `entry_date`, `direction`, `amount`).
- **Included:** `cash_flow_entries.status = 'posted'` (both explicitly imported cash flow entries AND auto-generated settlements created during CSV/Excel/SQL import or backfill for posted `revenue`/`expense` transactions where `payment_status IN ('paid', 'partially_paid')` and `amount - outstanding_amount > 0`).
- **Excluded:** `cash_flow_entries.status IN ('pending', 'void')`, inactive cash accounts (`is_active = False`), unpaid transactions, draft/pending/void transactions, and `adjustment` transactions.
- **Date Filtering:** Prior entries strictly `< start_date`; period entries inclusively `[start_date, end_date]`; closing balance is cumulative `<= end_date`.
- **Null / Zero Behavior:** Returns `"0.00"` when no cash accounts or cash entries exist.

### 1.9 Accounts Receivable (`accounts_receivable` vs `outstanding_receivables`)
- **Overview KPI (`accounts_receivable`):**
  $$\text{AR}(\text{end\_date}) = \sum_{\substack{t \in \text{transactions} \\ t.\text{type}=\text{'revenue'},\; t.\text{status}=\text{'posted'} \\ t.\text{payment\_status} \in \{\text{'unpaid'},\text{'partially\_paid'}\} \\ t.\text{transaction\_date} \le \text{end\_date}}} \text{effective\_outstanding}(t)$$
- **Revenue Analytics KPI (`outstanding_receivables`):** Uses the **same** formula EXCEPT filtered to the period range `start_date <= transaction_date <= end_date` (plus optional customer/category/department filters).
- **Required DB Fields:** `transactions.company_id`, `currency`, `status`, `type`, `payment_status`, `transaction_date`, `amount`, `outstanding_amount`.
- **Included / Excluded:** Posted `revenue` with `payment_status IN ('unpaid', 'partially_paid')`. Excludes `paid`, `not_applicable`, `draft`, `pending`, `void`, `expense`, `adjustment`.
- **Null / Zero Behavior:** Returns `"0.00"` if no open receivables.

### 1.10 Accounts Payable (`accounts_payable` vs `outstanding_payables`)
- **Overview KPI (`accounts_payable`):**
  $$\text{AP}(\text{end\_date}) = \sum_{\substack{t \in \text{transactions} \\ t.\text{type}=\text{'expense'},\; t.\text{status}=\text{'posted'} \\ t.\text{payment\_status} \in \{\text{'unpaid'},\text{'partially\_paid'}\} \\ t.\text{transaction\_date} \le \text{end\_date}}} \text{effective\_outstanding}(t)$$
- **Expense Analytics KPI (`outstanding_payables`):** Period-scoped (`start_date <= transaction_date <= end_date`, plus optional vendor/category/department filters).
- **Included / Excluded:** Posted `expense` with `payment_status IN ('unpaid', 'partially_paid')`.

### 1.11 Budget vs Actual & Budget Variance (`revenue_variance`, `expense_variance`, `profit_variance`, `*_variance_pct`)
- **Formulas:**
  $$\text{Budgeted Revenue} = \sum_{b \in B_{\text{rev}}} b.\text{planned\_amount}, \qquad \text{Budgeted Expenses} = \sum_{b \in B_{\text{exp}}} b.\text{planned\_amount}$$
  $$\text{Budgeted Profit} = \text{Budgeted Revenue} - \text{Budgeted Expenses}$$
  $$\text{Variance} = \text{Actual} - \text{Budget}, \qquad \text{Variance \%} = \begin{cases} \text{null} & \text{if } \text{Budget} = 0 \\ \text{quant}_{0.01}\!\left(\dfrac{\text{Actual} - \text{Budget}}{\text{Budget}} \times 100\right) & \text{otherwise} \end{cases}$$
- **Favorability Status (`by_department`, `by_category`):**
  - `budget == 0` and `actual != 0` → `"no_budget"`
  - `variance == 0` → `"on_target"`
  - `line_type == 'revenue'`: `variance > 0` → `"favorable"`, else `"unfavorable"`
  - `line_type == 'expense'`: `variance < 0` → `"favorable"`, else `"unfavorable"`
- **Required DB Fields:** `budgets` (`company_id`, `currency`, `status`, `fiscal_year`), `budget_lines` (`company_id`, `budget_id`, `line_type`, `period_start`, `period_end`, `planned_amount`, `department_id`, `category_id`), and posted `transactions` in `[start_date, end_date]`.
- **Budget Selection Rule:** If `budget_id` omitted, picks the single most recent `status = 'active'` budget for `(company_id, selected_currency)` ordered by `fiscal_year DESC, created_at DESC`.
- **Date Filtering:** Fetches `budget_lines` overlapping `[start_date, end_date]` via `period_start <= end_date AND period_end >= start_date`.

### 1.12 Secondary / Derived Analytics KPIs
- **Average Invoice Value (`average_invoice_value`)**: `Total Revenue / count(posted revenue txs)` (returns `"0.00"` when count is `0`).
- **Average Expense Value (`average_expense_value`)**: `Total Expenses / count(posted expense txs)` (returns `"0.00"` when count is `0`).
- **Breakdown Share % (`share_pct`)**: `(Bucket Amount / Total) * 100`, `None` when `Total == 0`.
- **Revenue Growth / Expense Growth**: **Not currently exposed as dedicated KPI fields** in SmartLedger's backend API or frontend KPI cards. Period-over-period growth can only be derived externally from `revenue_vs_expenses` / `trend` monthly time-series points:
  $$\text{Growth \%} = \frac{\text{Period}_t - \text{Period}_{t-1}}{\text{Period}_{t-1}} \times 100 \quad (\text{undefined / null when } \text{Period}_{t-1} = 0)$$

---

## 2. Ambiguous, Inconsistent, or Potentially Misleading Financial Definitions Identified in Audit

The following ambiguities and defects were identified directly from inspecting the production code:

1. **Refunds & Negative Transactions Cannot Be Represented as Signed Ledger Entries (High)**
   - `transactions` enforces `CHECK (amount >= 0)` (`models/transactions.py:44`) and `importer.py:424` rejects negative amounts with `NEGATIVE_AMOUNT`.
   - Consequently, customer refunds, credit notes, or vendor rebates cannot be imported as negative revenue/expenses. If recorded as `type = 'adjustment'`, they are stored as unsigned positive amounts and **excluded from Total Revenue, Operating Profit, and Net Profit**. Business stakeholders must define an explicit signed refund / credit-note convention (e.g., `contra_revenue` / `credit_note` type or signed adjustment column).

2. **Revenue Growth & Expense Growth KPIs Are Absent (Medium)**
   - Despite being standard CFO dashboard metrics, neither `OverviewResponse` nor `RevenueAnalyticsResponse` / `ExpenseAnalyticsResponse` computes period-over-period (MoM, QoQ, YoY) Revenue Growth or Expense Growth.

3. **KPI Card Drill-Downs Do Not Reconcile With Parent KPI Totals (High)**
   - **Total Revenue / Total Expenses drill-downs** (`OverviewPage.tsx:132,141`) navigate to `/transactions?type=revenue&currency=...` **without `status=posted`**. Because `TransactionsPage` defaults `statusFilter` to `""` (all statuses), `Filtered Sum` includes `draft`, `pending`, and `void` transactions and will NOT equal the parent KPI card whenever non-posted entries exist.
   - **Accounts Receivable / Accounts Payable drill-downs** (`OverviewPage.tsx:194,204`) have three simultaneous reconciliation mismatches: (a) omit `status=posted`, (b) `TransactionsPage` restricts dates to `[start_date, end_date]` instead of cumulative `<= end_date`, and (c) `total_amount_in_filter` sums `Transaction.amount` (gross face value) rather than `Transaction.outstanding_amount` (unpaid balance).
   - **Operating Profit drill-down** (`OverviewPage.tsx:151`) filters `Transactions.operating_classification=operating` (ignoring `Category.classification` overrides used by `_effective_classification`), omits `status=posted`, and sums revenue + expenses + adjustments positively in `Filtered Sum`.
   - **RevenuePage & ExpensesPage detail tables** (`RevenuePage.tsx:55-64`, `ExpensesPage.tsx:55-64`) also call `api.listTransactions` without `status='posted'`, displaying draft/void/pending rows beneath posted-only KPI cards.

4. **Terminology / Scope Divergence on Receivables & Payables Across Pages (Medium)**
   - `OverviewPage` **Accounts Receivable** (`accounts_receivable`) is a **cumulative balance-sheet figure** (`transaction_date <= end_date`).
   - `RevenuePage` **Uncollected Receivables** (`outstanding_receivables`) is a **period-only figure** (`start_date <= transaction_date <= end_date`).
   - Same split exists between `OverviewPage` **Accounts Payable** (cumulative) and `ExpensesPage` **Outstanding Payables** (period-only). Without explicit scope labels on Revenue/Expenses pages, users comparing the two pages for a sub-year period (e.g., Q2) will see different totals.

5. **Payment Status vs `outstanding_amount` Inconsistency on Import (High)**
   - `importer.py:443-451` does **not** reject `outstanding_amount > amount`, allowing invalid rows where open AR/AP exceeds invoice face value.
   - If a posted CSV row has `payment_status = 'paid'` AND a non-zero `outstanding_amount` (e.g., `amount=1000, outstanding_amount=200`), `_effective_outstanding` returns `0.00` (AR = `0.00`) while `_compute_transaction_paid_amount` records `1000 - 200 = 800.00` cash inflow — causing `200.00` to vanish from both AR and Cash.
   - Conversely, if `payment_status = 'unpaid'` and CSV explicitly provides `outstanding_amount = 0.00`, the DB stores `0.00` while `_effective_outstanding` overrides it to `tx.amount`.

6. **Cross-Source Deduplication Gap on Re-Import (Medium)**
   - `validate_and_normalize_rows` deduplicates strictly by `(company_id, source_id, deduplication_key)`. Re-uploading the exact same CSV via the UI wizard (`FileImportWizard.tsx`), which creates a new `DataSource` on each upload rather than reusing an existing `data_source_id`, will **duplicate all transactions and all auto-generated cash entries**.

7. **Budget Overlap Non-Proration & Loss-Budget Variance % Sign Inversion (Medium)**
   - Overlapping multi-month `BudgetLine` records (e.g., quarterly/annual lines intersecting a 1-month query) are included at **100% of `planned_amount`** without pro-rating, and bucketed entirely into `month_key(period_start)`.
   - When `budgeted_profit < 0` (planned loss), `profit_variance_pct = ((actual - budget) / budget) * 100` divides by a negative denominator, producing a negative percentage for a favorable improvement over a budgeted loss.
   - Multi-year date ranges still select only one `active` budget (`ORDER BY fiscal_year DESC LIMIT 1`).

8. **Frontend Donut & Horizontal Breakdown Chart Top-N Truncation Without "Other" Bucket (Low–Medium)**
   - `DonutBreakdownChart` displays only `items.slice(0, 6)` (`FinancialCharts.tsx:158`) and `HorizontalBreakdownChart` displays `items.slice(0, 8)` (`FinancialCharts.tsx:107`) without aggregating remaining items into an `"Other"` slice. When a company has more than 6 departments, the visible donut slices sum to less than 100% of total expenses.
