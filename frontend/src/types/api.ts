export interface UserProfile {
  id: string;
  email: string;
  full_name: string;
  job_title: string | null;
  is_active: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: UserProfile;
}

export interface Company {
  id: string;
  name: string;
  slug: string;
  base_currency: string;
  fiscal_year_start_month: number;
  industry: string | null;
  country: string | null;
  tax_id: string | null;
  is_demo: boolean;
  role: string;
  created_at: string;
}

export interface Department {
  id: string;
  company_id: string;
  name: string;
  code: string | null;
  is_active: boolean;
}

export interface Category {
  id: string;
  company_id: string;
  name: string;
  type: "revenue" | "expense";
  classification: "operating" | "non_operating";
  code: string | null;
  is_active: boolean;
}

export interface LookupEntity {
  id: string;
  name: string;
  code: string | null;
}

export interface BudgetSummaryRecord {
  id: string;
  company_id: string;
  name: string;
  fiscal_year: number;
  period_type: string;
  currency: string;
  status: string;
  line_count: number;
  total_revenue_budget: string;
  total_expense_budget: string;
  created_at: string;
}

export interface KpiDefinition {
  key: string;
  label: string;
  formula: string;
  notes: string;
}

export interface TimeSeriesPoint {
  period: string;
  revenue: string;
  expenses: string;
  net_profit: string;
}

export interface BreakdownItem {
  id: string | null;
  name: string;
  amount: string;
  share_pct: string | null;
  transaction_count: number;
  classification: string | null;
}

export interface DataSourceFreshnessItem {
  id: string;
  name: string;
  source_type: string;
  status: string;
  last_synced_at: string | null;
  total_rows_imported: number;
  total_rows_rejected: number;
}

export interface RecentTransactionItem {
  id: string;
  transaction_date: string;
  type: string;
  description: string;
  category_name: string | null;
  department_name: string | null;
  counterparty_name: string | null;
  amount: string;
  currency: string;
  status: string;
  payment_status: string;
  source_name: string | null;
}

export interface OverviewBudgetSummary {
  has_budget: boolean;
  budget_name: string | null;
  budgeted_revenue: string;
  actual_revenue: string;
  revenue_variance: string;
  revenue_variance_pct: string | null;
  budgeted_expenses: string;
  actual_expenses: string;
  expense_variance: string;
  expense_variance_pct: string | null;
  budgeted_profit: string;
  actual_profit: string;
  profit_variance: string;
  profit_variance_pct: string | null;
}

export interface OverviewResponse {
  company_id: string;
  company_name: string;
  is_demo: boolean;
  currency: string;
  available_currencies: string[];
  currency_warning: string | null;
  start_date: string;
  end_date: string;
  has_data: boolean;
  total_revenue: string;
  operating_revenue: string;
  non_operating_revenue: string;
  total_expenses: string;
  operating_expenses: string;
  non_operating_expenses: string;
  net_non_operating: string;
  operating_profit: string;
  net_profit: string;
  total_adjustments: string;
  adjustments_count: number;
  profit_margin_pct: string | null;
  operating_margin_pct: string | null;
  cash_balance: string;
  accounts_receivable: string;
  accounts_payable: string;
  revenue_vs_expenses: TimeSeriesPoint[];
  expense_by_department: BreakdownItem[];
  budget_summary: OverviewBudgetSummary;
  recent_transactions: RecentTransactionItem[];
  data_sources: DataSourceFreshnessItem[];
  last_sync_at: string | null;
  kpi_definitions: KpiDefinition[];
}

export interface RevenueAnalyticsResponse {
  company_id: string;
  is_demo: boolean;
  currency: string;
  available_currencies: string[];
  start_date: string;
  end_date: string;
  has_data: boolean;
  total_revenue: string;
  operating_revenue: string;
  non_operating_revenue: string;
  transaction_count: number;
  average_invoice_value: string;
  collected_revenue_amount: string;
  outstanding_receivables: string;
  trend: TimeSeriesPoint[];
  by_customer: BreakdownItem[];
  by_product_service: BreakdownItem[];
  by_department: BreakdownItem[];
  by_category: BreakdownItem[];
}

export interface ExpenseAnalyticsResponse {
  company_id: string;
  is_demo: boolean;
  currency: string;
  available_currencies: string[];
  start_date: string;
  end_date: string;
  has_data: boolean;
  total_expenses: string;
  operating_expenses: string;
  non_operating_expenses: string;
  transaction_count: number;
  average_expense_value: string;
  paid_expense_amount: string;
  outstanding_payables: string;
  trend: TimeSeriesPoint[];
  by_department: BreakdownItem[];
  by_category: BreakdownItem[];
  by_vendor: BreakdownItem[];
}

export interface CashFlowTrendPoint {
  period: string;
  inflows: string;
  outflows: string;
  net_cash_flow: string;
  ending_balance: string;
}

export interface CashFlowEntryItem {
  id: string;
  entry_date: string;
  direction: "inflow" | "outflow";
  amount: string;
  currency: string;
  category: string;
  description: string;
  payment_method: string | null;
  reference_number: string | null;
  account_name: string | null;
  counterparty_name: string | null;
  related_transaction_id: string | null;
  source_name: string | null;
  source_row_id: string | null;
  status: string;
}

export interface CashFlowAnalyticsResponse {
  company_id: string;
  is_demo: boolean;
  currency: string;
  available_currencies: string[];
  start_date: string;
  end_date: string;
  has_data: boolean;
  opening_balance: string;
  cash_inflows: string;
  cash_outflows: string;
  net_cash_flow: string;
  closing_balance: string;
  recognized_revenue_in_period: string;
  recognized_expenses_in_period: string;
  methodology_note: string;
  trend: CashFlowTrendPoint[];
  by_category: BreakdownItem[];
  entries: CashFlowEntryItem[];
  total_entries: number;
}

export interface BudgetMonthlyComparison {
  period: string;
  budgeted_revenue: string;
  actual_revenue: string;
  revenue_variance: string;
  revenue_variance_pct: string | null;
  budgeted_expenses: string;
  actual_expenses: string;
  expense_variance: string;
  expense_variance_pct: string | null;
  budgeted_profit: string;
  actual_profit: string;
  profit_variance: string;
  has_budget_for_period: boolean;
}

export interface BudgetDimensionVariance {
  id: string | null;
  name: string;
  line_type: string;
  budgeted: string;
  actual: string;
  variance: string;
  variance_pct: string | null;
  status: "favorable" | "unfavorable" | "on_target" | "no_budget";
}

export interface BudgetVsActualResponse {
  company_id: string;
  is_demo: boolean;
  currency: string;
  available_currencies: string[];
  start_date: string;
  end_date: string;
  has_budget: boolean;
  budget_id: string | null;
  budget_name: string | null;
  missing_budget_message: string | null;
  budgeted_revenue: string;
  actual_revenue: string;
  revenue_variance: string;
  revenue_variance_pct: string | null;
  budgeted_expenses: string;
  actual_expenses: string;
  expense_variance: string;
  expense_variance_pct: string | null;
  budgeted_profit: string;
  actual_profit: string;
  profit_variance: string;
  profit_variance_pct: string | null;
  monthly_comparison: BudgetMonthlyComparison[];
  by_department: BudgetDimensionVariance[];
  by_category: BudgetDimensionVariance[];
}

export interface TransactionListItem {
  id: string;
  transaction_date: string;
  type: string;
  description: string;
  category_id: string | null;
  category_name: string | null;
  department_id: string | null;
  department_name: string | null;
  customer_id: string | null;
  customer_name: string | null;
  vendor_id: string | null;
  vendor_name: string | null;
  counterparty_name: string | null;
  product_or_service: string | null;
  reference_number: string | null;
  amount: string;
  outstanding_amount: string;
  currency: string;
  status: string;
  payment_status: string;
  operating_classification: string;
  source_id: string | null;
  source_name: string | null;
  source_type: string | null;
  import_job_id: string | null;
  source_row_id: string | null;
}

export interface TransactionListResponse {
  items: TransactionListItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  total_amount_in_filter: string | null;
  currencies_in_filter: string[];
}

export interface TransactionDetailResponse extends TransactionListItem {
  account_id: string | null;
  account_code: string | null;
  account_name: string | null;
  deduplication_key: string | null;
  import_job_filename: string | null;
  import_job_sheet: string | null;
  import_job_status: string | null;
  import_job_completed_at: string | null;
  raw_metadata: Record<string, unknown> | null;
  related_cash_entries: CashFlowEntryItem[];
  created_at: string;
  updated_at: string;
}

export interface DataSource {
  id: string;
  company_id: string;
  name: string;
  source_type: "excel" | "csv" | "postgresql" | "mysql";
  status: string;
  safe_config: Record<string, unknown> | null;
  table_mapping: Record<string, unknown> | null;
  sync_cursor_column: string | null;
  last_cursor_value: string | null;
  last_synced_at: string | null;
  total_rows_imported: number;
  total_rows_rejected: number;
  last_error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface ImportJob {
  id: string;
  company_id: string;
  data_source_id: string;
  data_source_name: string | null;
  job_type: string;
  target_entity: string;
  status: string;
  original_filename: string | null;
  sheet_name: string | null;
  total_rows: number;
  rows_imported: number;
  rows_rejected: number;
  duplicate_rows: number;
  error_count: number;
  started_at: string | null;
  completed_at: string | null;
  summary_metadata: Record<string, unknown> | null;
  created_at: string;
}

export interface ImportErrorItem {
  id?: string | null;
  row_number: number;
  source_row_id: string | null;
  field_name: string | null;
  error_code: string;
  error_message: string;
  raw_row_data: Record<string, unknown> | null;
}

export interface TargetFieldMeta {
  key: string;
  label: string;
  required: boolean;
  type: string;
}

export interface FileUploadResponse {
  import_job_id: string;
  data_source_id: string;
  original_filename: string;
  file_type: "excel" | "csv";
  sheets: string[];
  selected_sheet: string | null;
  columns: string[];
  sample_rows: Record<string, unknown>[];
  total_rows_detected: number;
  suggested_mapping: Record<string, string>;
  target_fields: TargetFieldMeta[];
}

export interface PreviewRowResult {
  row_number: number;
  status: "valid" | "invalid" | "duplicate";
  source_row_id: string | null;
  normalized: Record<string, unknown> | null;
  errors: ImportErrorItem[];
}

export interface FilePreviewResponse {
  import_job_id: string;
  target_entity: string;
  total_rows: number;
  valid_rows: number;
  invalid_rows: number;
  duplicate_rows: number;
  preview_rows: PreviewRowResult[];
  errors: ImportErrorItem[];
  can_confirm: boolean;
}

export interface ImportConfirmResponse {
  import_job_id: string;
  data_source_id: string;
  status: string;
  total_rows: number;
  rows_imported: number;
  rows_rejected: number;
  duplicate_rows: number;
  error_count: number;
  errors: ImportErrorItem[];
  completed_at: string | null;
}

export interface SqlTestResponse {
  ok: boolean;
  message: string;
  server_version: string | null;
  read_only_verified: boolean;
}

export interface SqlTableInfo {
  schema_name: string;
  table_name: string;
  table_type: string;
}

export interface SqlColumnInfo {
  name: string;
  data_type: string;
  is_nullable: boolean;
}

export interface SqlTablePreviewResponse {
  schema_name: string;
  table_name: string;
  columns: SqlColumnInfo[];
  sample_rows: Record<string, unknown>[];
  suggested_mapping: Record<string, string>;
  suggested_cursor_columns: string[];
}

export type ReportType =
  | "profit_and_loss"
  | "revenue"
  | "expenses"
  | "cash_flow"
  | "budget_variance";

export interface ReportLine {
  section: string;
  label: string;
  amount: string | null;
  budget: string | null;
  variance: string | null;
  variance_pct: string | null;
  notes: string | null;
}

export interface ReportResponse {
  report_type: ReportType;
  title: string;
  company_id: string;
  company_name: string;
  is_demo: boolean;
  currency: string;
  start_date: string;
  end_date: string;
  generated_at: string;
  summary: Record<string, unknown>;
  lines: ReportLine[];
  methodology_notes: string[];
}
