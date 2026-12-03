# SmartLedger Deterministic KPI Definitions

All calculations in SmartLedger Phase 1 are implemented in `backend/app/services/analytics.py` using `decimal.Decimal` quantized to `0.01` (`ROUND_HALF_UP`) and isolated strictly to a single reporting currency and company tenant.

| KPI | Formula | Rules & Traceability |
|---|---|---|
| **Total Revenue** | `SUM(transactions.amount)` where `type = 'revenue'` and `status = 'posted'` | Filtered to `[start_date, end_date]` and selected `currency`. Draft/void/pending entries excluded. |
| **Total Expenses** | `SUM(transactions.amount)` where `type = 'expense'` and `status = 'posted'` | Includes both `operating` and `non_operating` posted expenses. |
| **Operating Profit** | `Operating Revenue - Operating Expenses` | Uses explicit `categories.classification` (falling back to `transactions.operating_classification`). Non-operating items (e.g., interest, corporate tax) are excluded. |
| **Net Profit** | `Total Revenue - Total Expenses` | Includes all posted operating and non-operating revenue and expenses. |
| **Net Profit Margin (%)** | `(Net Profit / Total Revenue) * 100` | Returns `null` (`N/A` in UI) when `Total Revenue == 0.00`. |
| **Opening Cash Balance** | `SUM(cash accounts opening_balance) + SUM(prior posted inflows) - SUM(prior posted outflows)` | Strictly uses `accounts` (`sub_type = 'cash'`) and `cash_flow_entries` with `entry_date < start_date`. |
| **Net Cash Flow** | `Cash Inflows - Cash Outflows` | Computed exclusively from posted `cash_flow_entries` within `[start_date, end_date]`. Never derived from recognized revenue/expenses. |
| **Closing Cash Balance** | `Opening Cash Balance + Net Cash Flow` | Exact cash reconciliation as of `end_date`. |
| **Accounts Receivable (AR)** | `SUM(outstanding_amount)` for posted `revenue` transactions with `payment_status IN ('unpaid', 'partially_paid')` and `transaction_date <= end_date` | Traced directly to open customer receivables. |
| **Accounts Payable (AP)** | `SUM(outstanding_amount)` for posted `expense` transactions with `payment_status IN ('unpaid', 'partially_paid')` and `transaction_date <= end_date` | Traced directly to open vendor obligations. |
| **Budget Variance** | `Actual - Budget` (`Variance % = ((Actual - Budget) / Budget) * 100`) | Returns `null` for `Variance %` when `Budget == 0.00`. Missing budget periods/dimensions are explicitly flagged. |
