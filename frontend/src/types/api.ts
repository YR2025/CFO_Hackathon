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
  dataset_type?: string | null;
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
  reconciliation_summary?: ImportReconciliationSummary | null;
  created_at: string;
}

export interface ImportErrorItem {
  id?: string | null;
  row_number: number;
  source_row_id: string | null;
  field_name: string | null;
  severity?: "warning" | "error";
  error_code: string;
  error_message: string;
  suggested_correction?: string | null;
  raw_row_data: Record<string, unknown> | null;
}

export interface TargetFieldMeta {
  key: string;
  label: string;
  required: boolean;
  type: string;
}

export interface DatasetFieldSchema {
  key: string;
  label: string;
  required: boolean;
  type: string;
  description: string;
  enum_values: string[];
}

export interface DatasetTypeInfo {
  key: string;
  label: string;
  description: string;
  destination_entity: string;
  implemented: boolean;
  supports_debit_credit: boolean;
  supports_reconciliation: boolean;
  fields: DatasetFieldSchema[];
}

export interface ColumnProfile {
  name: string;
  inferred_type: string;
  non_null_count: number;
  null_count: number;
  sample_values: unknown[];
}

export interface DatasetClassificationSuggestion {
  dataset_type: string;
  label: string;
  confidence: number;
  supported: boolean;
  reasons: string[];
}

export interface FileInspectionReport {
  file_type: "excel" | "csv";
  sheets: string[];
  selected_sheet: string | null;
  total_rows_detected: number;
  empty_rows_detected: number;
  duplicate_headers: string[];
  column_profiles: ColumnProfile[];
  detected_date_formats: string[];
  recommended_date_format: string | null;
  date_format_ambiguous: boolean;
  detected_decimal_separator: string | null;
  detected_thousand_separator: string | null;
  number_format_ambiguous: boolean;
  detected_currencies: string[];
  requires_explicit_currency: boolean;
  dataset_suggestions: DatasetClassificationSuggestion[];
}

export interface MappingCandidate {
  source_column: string;
  confidence: number;
  reason: string;
}

export interface FieldMappingConfidence {
  target_field: string;
  label: string;
  required: boolean;
  source_column: string | null;
  confidence: number;
  confidence_level: "high" | "medium" | "low" | "unmapped";
  needs_confirmation: boolean;
  reason: string;
  candidates: MappingCandidate[];
}

export interface TransformOptions {
  date_format:
    | "auto"
    | "YYYY-MM-DD"
    | "DD/MM/YYYY"
    | "MM/DD/YYYY"
    | "DD-MM-YYYY"
    | "MM-DD-YYYY"
    | "YYYY/MM/DD";
  decimal_separator: "auto" | "." | ",";
  thousand_separator: "auto" | "," | "." | " " | "";
  default_currency: string | null;
  negative_handling: "reject" | "convert_type" | "allow_signed";
  duplicate_policy: "skip" | "flag_warning" | "error";
  budget_name: string | null;
  fiscal_year: number | null;
  budget_period_type: "monthly" | "quarterly" | "annual";
}

export interface ImportReconciliationSummary {
  total_source_rows: number;
  valid_rows: number;
  warning_rows: number;
  error_rows: number;
  duplicate_rows: number;
  importable_rows: number;
  currencies: string[];
  source_total_by_currency: Record<string, string>;
  accepted_total_by_currency: Record<string, string>;
  rejected_invalid_by_currency: Record<string, string>;
  rejected_duplicate_by_currency: Record<string, string>;
  rounding_delta_by_currency: Record<string, string>;
  unexplained_difference_by_currency: Record<string, string>;
  source_total_amount: string | null;
  accepted_total_amount: string | null;
  unexplained_difference: string | null;
  requires_explicit_acknowledgment: boolean;
  acknowledgment_reasons: string[];
}

export interface MappingProfile {
  id: string;
  company_id: string;
  name: string;
  dataset_type: string;
  column_mapping: Record<string, string>;
  transform_options: Partial<TransformOptions> | null;
  created_at: string;
  updated_at: string;
}

export interface ImportRollbackResponse {
  import_job_id: string;
  dataset_type: string;
  status: string;
  deleted_records: number;
  deleted_related_cash_entries: number;
  skipped_protected_records: number;
  protected_reasons: string[];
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
  dataset_type: string;
  inspection?: FileInspectionReport | null;
  mapping_suggestions?: FieldMappingConfidence[];
  requires_mapping_confirmation?: boolean;
}

export interface PreviewRowResult {
  row_number: number;
  status: "valid" | "warning" | "invalid" | "duplicate";
  severity?: "valid" | "warning" | "error";
  can_import?: boolean;
  is_duplicate?: boolean;
  source_row_id: string | null;
  original_row?: Record<string, unknown> | null;
  normalized: Record<string, unknown> | null;
  errors: ImportErrorItem[];
}

export interface FilePreviewResponse {
  import_job_id: string;
  target_entity: string;
  dataset_type: string;
  total_rows: number;
  valid_rows: number;
  warning_rows: number;
  invalid_rows: number;
  duplicate_rows: number;
  preview_rows: PreviewRowResult[];
  errors: ImportErrorItem[];
  can_confirm: boolean;
  reconciliation?: ImportReconciliationSummary | null;
  requires_acknowledgment?: boolean;
}

export interface ImportConfirmResponse {
  import_job_id: string;
  data_source_id: string;
  dataset_type?: string;
  status: string;
  total_rows: number;
  rows_imported: number;
  warning_rows?: number;
  rows_rejected: number;
  duplicate_rows: number;
  error_count: number;
  errors: ImportErrorItem[];
  reconciliation?: ImportReconciliationSummary | null;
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

// --- Part 1: Data Management & Dashboard Clearing ---

export interface BackupSummaryItem {
  filename: string;
  path: string;
  size_bytes: number;
  created_at: string;
  operation: string | null;
}

export interface DataManagementAuditItem {
  id: string;
  company_id: string | null;
  company_name_snapshot: string;
  user_email_snapshot: string;
  operation: string;
  status: string;
  backup_path: string | null;
  deleted_counts: Record<string, number> | null;
  preserved_counts: Record<string, number> | null;
  details: Record<string, unknown> | null;
  created_at: string;
}

export interface DataManagementSummary {
  company_id: string;
  company_name: string;
  is_demo: boolean;
  active_jobs_running: number;
  active_job_reasons: string[];
  financial_counts: Record<string, number>;
  configuration_counts: Record<string, number>;
  clear_financial_confirmation_phrase: string;
  reset_demo_confirmation_phrase: string;
  full_reset_confirmation_phrase: string;
  recent_backups: BackupSummaryItem[];
  audit_logs: DataManagementAuditItem[];
}

export interface DataManagementOperationResponse {
  operation: string;
  status: string;
  company_id: string;
  company_name: string;
  backup_filename: string | null;
  backup_path: string | null;
  backup_size_bytes: number;
  deleted_counts: Record<string, number>;
  preserved_counts: Record<string, number>;
  restored_counts: Record<string, number>;
  audit_log_id: string;
  message: string;
}

// --- Parts 2 & 4: Local AI Data Preparation & Model Management ---

export interface LocalAIHardwareProfile {
  name: string;
  target_hardware: string;
  recommended_model: string;
  estimated_ram_gb: string;
  num_ctx: number;
  num_predict: number;
  max_concurrency: number;
  notes: string;
}

export interface LocalAIConfigResponse {
  deployment_mode: string;
  enabled: boolean;
  required_on_startup: boolean;
  provider: string;
  base_url: string;
  model_name: string;
  timeout_seconds: number;
  max_concurrency: number;
  num_ctx: number;
  num_predict: number;
  keep_alive: string;
  max_sample_rows: number;
  allow_private_lan: boolean;
  notes: string | null;
  recommended_profiles: LocalAIHardwareProfile[];
  provisioning_instructions: string[];
  offline_import_instructions: string[];
}

export interface LocalAIModelInfo {
  name: string;
  size_bytes: number | null;
  modified_at: string | null;
  parameter_size: string | null;
  quantization_level: string | null;
}

export interface LocalAIHealthResponse {
  deployment_mode: string;
  enabled: boolean;
  provider: string;
  base_url: string;
  configured_model: string;
  reachable: boolean;
  model_available: boolean;
  status: "ready" | "disabled" | "unreachable" | "model_missing" | "privacy_blocked";
  latency_ms: number | null;
  installed_models: LocalAIModelInfo[];
  message: string;
}

export interface AIColumnSuggestion {
  target_field: string;
  source_column: string | null;
  confidence: number;
  explanation: string;
  is_ambiguous: boolean;
}

export interface AIFormatHint {
  likely_date_format: string | null;
  date_is_ambiguous: boolean;
  likely_decimal_separator: string | null;
  likely_thousand_separator: string | null;
  likely_currency: string | null;
  currency_is_ambiguous: boolean;
  explanation: string;
}

export interface AICategorySuggestion {
  raw_value: string;
  suggested_category: string;
  suggested_classification: "operating" | "non_operating";
  confidence: number;
  explanation: string;
}

export interface AICleaningRecommendation {
  field_name: string;
  recommendation: string;
  safe_deterministic_rule: string;
  requires_user_confirmation: boolean;
}

export interface AIDataPrepResponse {
  import_job_id: string;
  dataset_type: string;
  ai_used: boolean;
  fallback_to_rules_used: boolean;
  provider: string;
  model_name: string;
  elapsed_ms: number;
  sample_rows_sent: number;
  warning_message: string | null;
  suggested_dataset_type: string | null;
  dataset_confidence: number | null;
  dataset_explanation: string | null;
  ai_suggested_mapping: Record<string, string>;
  column_suggestions: AIColumnSuggestion[];
  format_hint: AIFormatHint | null;
  category_suggestions: AICategorySuggestion[];
  cleaning_recommendations: AICleaningRecommendation[];
  safety_guarantees: string[];
}

export interface AIErrorExplanationItem {
  error_code: string;
  field_name: string | null;
  plain_english_explanation: string;
  recommended_fix: string;
}

export interface AIErrorExplainResponse {
  import_job_id: string;
  ai_used: boolean;
  provider: string;
  model_name: string;
  elapsed_ms: number;
  warning_message: string | null;
  explanations: AIErrorExplanationItem[];
}

export interface AIImportSummaryResponse {
  import_job_id: string;
  ai_used: boolean;
  provider: string;
  model_name: string;
  elapsed_ms: number;
  warning_message: string | null;
  headline: string;
  bullets: string[];
  cautions: string[];
}

// --- P4: Autonomous CFO Agent (Contracts v1.1 & P3 REST API Schemas) ---

export type CFOAgentRunStatus = "queued" | "running" | "completed" | "failed" | "cancelled";

export type CFOAgentPlanStepStatus = "pending" | "running" | "completed" | "skipped" | "failed";

export type CFOAgentExecutionMode = "local_ai" | "deterministic_fallback";

export type CFOAgentResultType = "actual" | "estimated" | "simulated";

export type CFOAgentDisplayClassification = CFOAgentResultType | "unclassified";

export type CFOAgentSeverity = "info" | "low" | "medium" | "high" | "critical";

export type CFOAgentPriority = "low" | "medium" | "high" | "critical";

export type CFOAgentRole = "cfo" | "growth" | "risk" | "operations";

export type CFOAgentStance = "support" | "oppose" | "caution" | "alternative";

export type CFOAgentChatQuestionType = "descriptive" | "diagnostic" | "prescriptive";

export type CFOAgentApprovalStatus = "pending" | "approved" | "rejected";

export type CFOAgentRecommendationStatus =
  | "proposed"
  | "pending_approval"
  | "approved"
  | "rejected";

export type CFOAgentScenarioType =
  | "what_if"
  | "monte_carlo"
  | "forecast"
  | "lp"
  | "sensitivity"
  | "pareto"
  | "spc"
  | "roi";

export type CFOAgentChatAgent = "auto" | CFOAgentRole;

export interface Fact {
  key: string;
  label: string;
  label_ar?: string;
  label_en?: string;
  value: string | null;
  kind: "money" | "pct" | "count" | "ratio" | "category" | "date";
  currency: string | null;
  period_start: string | null;
  period_end: string | null;
  evidence_id: string;
  data_path: string;
  source?: "data" | "assumption" | "user";
  is_ranking?: boolean;
}

export interface TextSpan {
  start: number;
  end: number;
  fact_key: string;
  evidence_id: string;
}

export interface RenderedText {
  template: string;
  text: string;
  spans: TextSpan[];
}

export interface Assumption {
  name: string;
  label?: string;
  label_ar?: string;
  label_en?: string;
  value: string;
  source: "default" | "user" | "data" | "data_estimate";
  reliable?: boolean | null;
  note: string;
}

export interface CoefficientPoint {
  rho: string;
  label?: string;
  revenue_delta: string;
  profit_delta: string;
  evidence_id: string;
}

export interface DrillDownItem {
  level: "metric" | "category" | "vendor" | "department" | "customer" | "transaction";
  label: string;
  previous?: string | null;
  current?: string | null;
  delta?: string | null;
  share_of_change_pct?: string | null;
  evidence_id: string;
  record_ids: string[];
}

export interface PeriodWindow {
  start_date: string;
  end_date: string;
}

export interface ToolEvidence {
  source_type: string;
  label: string;
  record_ids: string[];
  metrics: Record<string, unknown>;
}

export interface ToolResult {
  tool_name: string;
  ok: boolean;
  currency: string | null;
  period: PeriodWindow | null;
  summary: string;
  data: Record<string, unknown>;
  evidence: ToolEvidence[];
  warnings: string[];
  error_code: string | null;
  error_message: string | null;
}

export interface PlanStep {
  step_index: number;
  title: string;
  status: CFOAgentPlanStepStatus;
  rationale: string | null;
  started_at: string | null;
  completed_at: string | null;
}

export interface ToolCallRecord {
  evidence_id: string;
  step_index: number;
  tool_name: string;
  input_payload: Record<string, unknown>;
  output_summary: string;
  output_payload: Record<string, unknown>;
  ok: boolean;
  error_code: string | null;
  error_message: string | null;
  elapsed_ms: number;
  evidence: ToolEvidence[];
  warnings: string[];
}

export interface WaterfallItem {
  label: string;
  type: "start" | "delta" | "end";
  value: string;
  evidence_id: string | null;
}

export interface Finding {
  severity: CFOAgentSeverity;
  category: string;
  title: string;
  detail: string;
  detail_rendered?: RenderedText | null;
  fact_keys?: string[];
  currency: string;
  period_start: string;
  period_end: string;
  evidence_ids: string[];
}

export interface Recommendation {
  priority: CFOAgentPriority;
  action_type: string;
  title: string;
  rationale: string;
  rationale_rendered?: RenderedText | null;
  fact_keys?: string[];
  requires_approval: boolean;
  proposed_payload: Record<string, unknown>;
  finding_index: number | null;
}

export interface CFOAgentRecommendationDetail extends Recommendation {
  id: string | null;
  finding_id: string | null;
  status: CFOAgentRecommendationStatus;
  approval_id: string | null;
}

export interface AgentClaim {
  role: CFOAgentRole;
  decision: string;
  round: number;
  stance: CFOAgentStance;
  claim: string;
  claim_rendered?: RenderedText | null;
  fact_keys?: string[];
  responds_to?: string | null;
  confidence: number;
  objection_to_me: string;
  evidence_ids: string[];
  accepted: boolean;
}

export interface VerifierEvent {
  role: string;
  original_text: string;
  errors: string[];
  replaced_with: string;
}

export interface Memo {
  recommendation: string;
  recommendation_rendered?: RenderedText | null;
  agreed: string[];
  disagreements: string[];
  assumptions: string[];
  assumptions_detail?: Assumption[];
  structured_assumptions?: Assumption[];
  coefficient_scan?: CoefficientPoint[];
  breakeven_coefficient?: string | null;
  evidence_ids: string[];
  confidence: number;
  consensus_pct: number;
}

export interface DecisionSpec {
  category: string;
  change_pct: number | string;
}

export interface CFOAgentToolDescriptor {
  name: string;
  description: string;
  parameters: Record<string, unknown>;
}

export interface CFOAgentRunCreateRequest {
  objective: string;
  start_date: string;
  end_date: string;
  currency: string;
  allow_deterministic_fallback?: boolean;
  decision?: DecisionSpec | null;
  revenue_coefficient?: number | string | null;
  mode?: "boardroom" | "single_agent";
  demo_plant_wrong_number?: boolean;
}

export interface CFOAgentRunSummary {
  id: string;
  company_id: string;
  created_by_user_id: string | null;
  objective: string;
  currency: string;
  period_start: string;
  period_end: string;
  decision: Record<string, unknown> | null;
  status: CFOAgentRunStatus;
  execution_mode: CFOAgentExecutionMode;
  model_name: string | null;
  step_count: number;
  tool_call_count: number;
  executive_summary: string | null;
  error_message: string | null;
  warning_message: string | null;
  cancel_requested: boolean;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface CFOAgentRunListResponse {
  items: CFOAgentRunSummary[];
  total: number;
  page: number;
  page_size: number;
}

export interface CFOAgentApprovalItem {
  id: string;
  run_id: string;
  recommendation_id: string;
  action_type: string;
  title: string;
  rationale: string;
  priority: string;
  status: CFOAgentApprovalStatus;
  proposed_payload: Record<string, unknown>;
  requested_by_user_id: string | null;
  decided_by_user_id: string | null;
  decision_note: string | null;
  decided_at: string | null;
  executed_at: string | null;
  execution_result: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
}

export interface CFOAgentApprovalListResponse {
  items: CFOAgentApprovalItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface CFOAgentApprovalDecisionRequest {
  decision: "approve" | "reject";
  decision_note?: string | null;
}

export interface CFOAgentRunDetail extends CFOAgentRunSummary {
  contract_version: string;
  formula_version: string;
  fallback_reason?: string | null;
  period: PeriodWindow;
  previous_period: PeriodWindow | null;
  steps: PlanStep[];
  tool_calls: ToolCallRecord[];
  facts?: Fact[];
  assumptions?: Assumption[];
  waterfall: WaterfallItem[];
  findings: Finding[];
  recommendations: CFOAgentRecommendationDetail[];
  approvals: CFOAgentApprovalItem[];
  agents: AgentClaim[];
  verifier_events: VerifierEvent[];
  memo: Memo | null;
  insights: Finding[];
  warnings: string[];
  elapsed_ms: number;
  result: Record<string, unknown> | null;
}

export interface CFOAgentEvidenceDetailResponse {
  run_id: string;
  evidence_id: string;
  step_index: number;
  tool_name: string;
  input_payload: Record<string, unknown>;
  output_summary: string;
  output_payload: Record<string, unknown>;
  ok: boolean;
  error_code: string | null;
  error_message: string | null;
  elapsed_ms: number;
  evidence: ToolEvidence[];
  warnings: string[];
  created_at: string;
}

export interface CFOAgentChatRequest {
  question: string;
  start_date: string;
  end_date: string;
  currency: string;
  agent?: CFOAgentChatAgent;
  run_id?: string | null;
}

export interface ChatResponse {
  answer: string;
  answer_rendered?: RenderedText | null;
  role?: string | null;
  question_type: CFOAgentChatQuestionType;
  evidence_ids: string[];
  evidence: ToolEvidence[];
  drill_down?: DrillDownItem[];
  recommendations?: Recommendation[];
  facts?: Fact[];
  abstained: boolean;
  missing: string[];
  warnings: string[];
}

export interface CFOAgentChatHistoryItem {
  id: string;
  company_id: string;
  user_id: string | null;
  question: string;
  question_type: CFOAgentChatQuestionType;
  answer: string;
  evidence_ids: string[];
  abstained: boolean;
  missing: string[];
  currency: string;
  period_start: string;
  period_end: string;
  created_at: string;
}

export interface CFOAgentChatHistoryResponse {
  items: CFOAgentChatHistoryItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface CFOAgentInsightsResponse {
  currency: string;
  period: PeriodWindow;
  result_type: CFOAgentResultType;
  insights: Finding[];
  warnings: string[];
  assumptions: string[];
}

export interface MonteCarloResultData {
  result_type?: CFOAgentResultType;
  currency?: string;
  n?: number;
  seed?: number;
  target?: string;
  target_source?: "data" | "user";
  sigma_mode?: "all_changes" | "excluding_last" | "user";
  median?: string;
  p5?: string;
  p95?: string;
  prob_below_target?: string;
  prob_below_target_pct?: string;
}

// Scenario Lab strongly typed request payloads (matching tool_schemas.py, extra="forbid", zero company_id)

export interface WhatIfScenarioRequest {
  start_date?: string;
  end_date?: string;
  currency?: string;
  revenue_growth_pct?: number;
  marketing_change_pct?: number;
  salaries_change_pct?: number;
  other_expenses_change_pct?: number;
  revenue_coefficient?: number;
  baseline_revenue?: number;
  baseline_marketing?: number;
  baseline_salaries?: number;
  baseline_other_expenses?: number;
}

export interface MonteCarloScenarioRequest {
  start_date?: string;
  end_date?: string;
  currency?: string;
  revenue_mean?: number;
  revenue_sd?: number;
  expense_mean?: number;
  expense_sd?: number;
  target?: number;
  n?: number;
  seed?: number;
}

export interface ForecastScenarioRequest {
  metric?: "revenue" | "expenses" | "net_profit";
  horizon?: number;
  alpha?: number;
  beta?: number;
  series?: number[];
  labels?: string[];
  start_date?: string;
  end_date?: string;
  currency?: string;
}

export interface BudgetChannelInput {
  name: string;
  return_per_unit: number;
  low: number;
  high: number;
}

export interface BudgetOptimizeScenarioRequest {
  total?: number;
  channels?: BudgetChannelInput[];
  currency?: string;
  start_date?: string;
  end_date?: string;
}

export interface SensitivityScenarioRequest {
  start_date?: string;
  end_date?: string;
  currency?: string;
  delta_pct?: number;
  revenue_coefficient?: number;
  baseline_revenue?: number;
  baseline_marketing?: number;
  baseline_salaries?: number;
  baseline_other_expenses?: number;
}

export interface ParetoScenarioRequest {
  start_date: string;
  end_date: string;
  currency?: string;
  metric?: "expenses" | "revenue";
  dimension?: "category" | "department" | "vendor" | "customer";
  threshold_pct?: number;
  top_n?: number;
}

export interface SpcCheckScenarioRequest {
  metric?: "expenses" | "revenue" | "net_profit";
  category?: string;
  series?: number[];
  labels?: string[];
  start_date?: string;
  end_date?: string;
  currency?: string;
}

export interface RoiAnalysisScenarioRequest {
  channel?: string;
  return_coefficient?: number;
  spend_override?: number;
  start_date?: string;
  end_date?: string;
  currency?: string;
}

export type ScenarioRequestPayloadMap = {
  what_if: WhatIfScenarioRequest;
  monte_carlo: MonteCarloScenarioRequest;
  forecast: ForecastScenarioRequest;
  lp: BudgetOptimizeScenarioRequest;
  sensitivity: SensitivityScenarioRequest;
  pareto: ParetoScenarioRequest;
  spc: SpcCheckScenarioRequest;
  roi: RoiAnalysisScenarioRequest;
};
