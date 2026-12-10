import type {
  AIDataPrepResponse,
  AIErrorExplainResponse,
  AIImportSummaryResponse,
  BackupSummaryItem,
  BudgetSummaryRecord,
  BudgetVsActualResponse,
  CashFlowAnalyticsResponse,
  Category,
  Company,
  DataManagementOperationResponse,
  DataManagementSummary,
  DataSource,
  DatasetTypeInfo,
  Department,
  ExpenseAnalyticsResponse,
  FilePreviewResponse,
  FileUploadResponse,
  ImportConfirmResponse,
  ImportErrorItem,
  ImportJob,
  ImportRollbackResponse,
  LocalAIConfigResponse,
  LocalAIHealthResponse,
  LookupEntity,
  MappingProfile,
  OverviewResponse,
  ReportResponse,
  ReportType,
  RevenueAnalyticsResponse,
  SqlTableInfo,
  SqlTablePreviewResponse,
  SqlTestResponse,
  TokenResponse,
  TransactionDetailResponse,
  TransactionListResponse,
  TransformOptions,
  UserProfile,
} from "../types/api";

const API_BASE =
  (import.meta as { env?: Record<string, string | undefined> }).env?.VITE_API_BASE_URL ||
  "http://localhost:8001/api/v1";

const safeStorage: Storage | null = typeof localStorage !== "undefined" ? localStorage : null;

export function getApiBaseUrl(): string {
  return API_BASE;
}

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
    this.detail = detail;
  }
}

export function formatApiErrorDetail(body: unknown, status: number): string {
  const fallback = `Request failed (${status})`;
  if (!body || typeof body !== "object") {
    return typeof body === "string" && body.trim() ? body.trim() : fallback;
  }

  const record = body as Record<string, unknown>;
  const rawDetail = "detail" in record ? record.detail : body;

  if (typeof rawDetail === "string") {
    return rawDetail.trim() || fallback;
  }

  if (Array.isArray(rawDetail)) {
    const messages = rawDetail
      .map((entry) => {
        if (typeof entry === "string") return entry.trim();
        if (entry && typeof entry === "object") {
          const item = entry as Record<string, unknown>;
          const rawMsg = typeof item.msg === "string" ? item.msg.trim() : "";
          if (!rawMsg) return "";
          const loc = Array.isArray(item.loc)
            ? item.loc
                .filter((part) => part !== "body" && part !== "query" && part !== "path")
                .map((part) => String(part))
                .join(".")
            : "";
          return loc ? `${loc}: ${rawMsg}` : rawMsg;
        }
        return "";
      })
      .filter(Boolean);
    return messages.length > 0 ? messages.join("; ") : fallback;
  }

  if (rawDetail && typeof rawDetail === "object") {
    const detailObj = rawDetail as Record<string, unknown>;
    if (typeof detailObj.message === "string" && detailObj.message.trim()) {
      return detailObj.message.trim();
    }
  }

  return fallback;
}

let authToken: string | null = safeStorage?.getItem("sl_token") ?? null;
let activeCompanyId: string | null = safeStorage?.getItem("sl_company_id") ?? null;

export function setApiAuthToken(token: string | null) {
  authToken = token;
  if (token) {
    safeStorage?.setItem("sl_token", token);
  } else {
    safeStorage?.removeItem("sl_token");
  }
}

export function getApiAuthToken(): string | null {
  return authToken;
}

export function setApiCompanyId(companyId: string | null) {
  activeCompanyId = companyId;
  if (companyId) {
    safeStorage?.setItem("sl_company_id", companyId);
  } else {
    safeStorage?.removeItem("sl_company_id");
  }
}

export function getApiCompanyId(): string | null {
  return activeCompanyId;
}

function buildQuery(params?: Record<string, string | number | boolean | null | undefined>): string {
  if (!params) return "";
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") {
      sp.set(k, String(v));
    }
  });
  const s = sp.toString();
  return s ? `?${s}` : "";
}

async function request<T>(
  path: string,
  options: RequestInit & { includeCompany?: boolean } = {}
): Promise<T> {
  const { includeCompany = true, headers: extraHeaders, ...rest } = options;
  const headers: Record<string, string> = {
    ...(extraHeaders as Record<string, string>),
  };
  if (authToken) {
    headers["Authorization"] = `Bearer ${authToken}`;
  }
  if (includeCompany && activeCompanyId) {
    headers["X-Company-Id"] = activeCompanyId;
  }
  if (!(rest.body instanceof FormData) && rest.body !== undefined && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...rest,
    headers,
  });

  if (res.status === 204) {
    return undefined as unknown as T;
  }

  const contentType = res.headers.get("content-type") || "";
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    if (contentType.includes("application/json")) {
      try {
        const body = await res.json();
        detail = formatApiErrorDetail(body, res.status);
      } catch {
        // ignore parse failure
      }
    } else {
      detail = (await res.text()) || detail;
    }
    throw new ApiError(res.status, detail);
  }

  return res.json() as Promise<T>;
}

export const api = {
  // Auth
  login: (email: string, password: string) =>
    request<TokenResponse>("/auth/login", {
      method: "POST",
      includeCompany: false,
      body: JSON.stringify({ email, password }),
    }),

  register: (payload: {
    email: string;
    full_name: string;
    password: string;
    company_name?: string;
    base_currency?: string;
  }) =>
    request<TokenResponse>("/auth/register", {
      method: "POST",
      includeCompany: false,
      body: JSON.stringify(payload),
    }),

  demoLogin: () =>
    request<TokenResponse>("/auth/demo-login", {
      method: "POST",
      includeCompany: false,
    }),

  getMe: () => request<UserProfile>("/auth/me", { includeCompany: false }),

  updateMe: (payload: { full_name?: string; job_title?: string }) =>
    request<UserProfile>("/auth/me", {
      method: "PATCH",
      includeCompany: false,
      body: JSON.stringify(payload),
    }),

  // Companies & Settings
  listCompanies: () => request<Company[]>("/companies", { includeCompany: false }),

  createCompany: (payload: {
    name: string;
    base_currency: string;
    fiscal_year_start_month: number;
    industry?: string;
    country?: string;
    tax_id?: string;
  }) =>
    request<Company>("/companies", {
      method: "POST",
      includeCompany: false,
      body: JSON.stringify(payload),
    }),

  getCompanySettings: () => request<Company>("/settings/company"),

  updateCompanySettings: (payload: Partial<Company>) =>
    request<Company>("/settings/company", {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  listDepartments: () => request<Department[]>("/settings/departments"),
  createDepartment: (payload: { name: string; code?: string }) =>
    request<Department>("/settings/departments", { method: "POST", body: JSON.stringify(payload) }),
  deleteDepartment: (id: string) =>
    request<void>(`/settings/departments/${id}`, { method: "DELETE" }),

  listCategories: (type?: string) =>
    request<Category[]>(`/settings/categories${buildQuery({ type })}`),
  createCategory: (payload: {
    name: string;
    type: "revenue" | "expense";
    classification: "operating" | "non_operating";
    code?: string;
  }) => request<Category>("/settings/categories", { method: "POST", body: JSON.stringify(payload) }),
  deleteCategory: (id: string) =>
    request<void>(`/settings/categories/${id}`, { method: "DELETE" }),

  listCustomers: () => request<LookupEntity[]>("/settings/customers"),
  listVendors: () => request<LookupEntity[]>("/settings/vendors"),

  listBudgets: () => request<BudgetSummaryRecord[]>("/budgets"),
  createBudget: (payload: {
    name: string;
    fiscal_year: number;
    period_type: "monthly" | "quarterly" | "annual";
    currency: string;
    status: "draft" | "active" | "archived";
    lines: Array<{
      department_id?: string | null;
      category_id?: string | null;
      line_type: "revenue" | "expense";
      period_start: string;
      period_end: string;
      planned_amount: string;
      notes?: string;
    }>;
  }) => request<BudgetSummaryRecord>("/budgets", { method: "POST", body: JSON.stringify(payload) }),

  // Analytics
  getOverview: (params: { start_date: string; end_date: string; currency?: string }) =>
    request<OverviewResponse>(`/analytics/overview${buildQuery(params)}`),

  getRevenueAnalytics: (params: {
    start_date: string;
    end_date: string;
    currency?: string;
    customer_id?: string;
    category_id?: string;
    department_id?: string;
  }) => request<RevenueAnalyticsResponse>(`/analytics/revenue${buildQuery(params)}`),

  getExpenseAnalytics: (params: {
    start_date: string;
    end_date: string;
    currency?: string;
    vendor_id?: string;
    category_id?: string;
    department_id?: string;
  }) => request<ExpenseAnalyticsResponse>(`/analytics/expenses${buildQuery(params)}`),

  getCashFlowAnalytics: (params: {
    start_date: string;
    end_date: string;
    currency?: string;
    direction?: string;
    category?: string;
  }) => request<CashFlowAnalyticsResponse>(`/analytics/cash-flow${buildQuery(params)}`),

  getBudgetVsActual: (params: {
    start_date: string;
    end_date: string;
    currency?: string;
    budget_id?: string;
  }) => request<BudgetVsActualResponse>(`/analytics/budget-vs-actual${buildQuery(params)}`),

  // Transactions
  listTransactions: (params: Record<string, string | number | undefined>) =>
    request<TransactionListResponse>(`/transactions${buildQuery(params)}`),

  getTransactionDetail: (id: string) => request<TransactionDetailResponse>(`/transactions/${id}`),

  // Data Sources & Imports
  listDataSources: () => request<DataSource[]>("/data-sources"),
  deleteDataSource: (id: string) => request<void>(`/data-sources/${id}`, { method: "DELETE" }),
  listImportJobs: (sourceId?: string) =>
    request<ImportJob[]>(`/imports/jobs${buildQuery({ source_id: sourceId })}`),
  listImportJobErrors: (jobId: string) =>
    request<ImportErrorItem[]>(`/imports/jobs/${jobId}/errors`),

  listDatasetTypes: () => request<DatasetTypeInfo[]>("/imports/dataset-types"),

  listMappingProfiles: (datasetType?: string) =>
    request<MappingProfile[]>(`/imports/mapping-profiles${buildQuery({ dataset_type: datasetType })}`),

  createMappingProfile: (payload: {
    name: string;
    dataset_type: string;
    column_mapping: Record<string, string>;
    transform_options?: TransformOptions | null;
  }) => request<MappingProfile>("/imports/mapping-profiles", { method: "POST", body: JSON.stringify(payload) }),

  updateMappingProfile: (
    profileId: string,
    payload: {
      name?: string;
      dataset_type?: string;
      column_mapping?: Record<string, string>;
      transform_options?: TransformOptions | null;
    }
  ) =>
    request<MappingProfile>(`/imports/mapping-profiles/${profileId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  deleteMappingProfile: (profileId: string) =>
    request<void>(`/imports/mapping-profiles/${profileId}`, { method: "DELETE" }),

  rollbackImportJob: (jobId: string, forceSkipModified = false) =>
    request<ImportRollbackResponse>(`/imports/jobs/${jobId}/rollback`, {
      method: "POST",
      body: JSON.stringify({ force_skip_modified: forceSkipModified }),
    }),

  downloadTemplate: async (datasetType: string) => {
    const headers: Record<string, string> = {};
    if (authToken) headers["Authorization"] = `Bearer ${authToken}`;
    if (activeCompanyId) headers["X-Company-Id"] = activeCompanyId;
    const res = await fetch(`${API_BASE}/imports/templates/${datasetType}`, { headers });
    if (!res.ok) throw new ApiError(res.status, `Template download failed (${res.status})`);
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `smartledger_template_${datasetType}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },

  downloadJobErrorsCsv: async (jobId: string) => {
    const headers: Record<string, string> = {};
    if (authToken) headers["Authorization"] = `Bearer ${authToken}`;
    if (activeCompanyId) headers["X-Company-Id"] = activeCompanyId;
    const res = await fetch(`${API_BASE}/imports/jobs/${jobId}/errors/export`, { headers });
    if (!res.ok) throw new ApiError(res.status, `Rejected rows export failed (${res.status})`);
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `rejected_rows_${jobId}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },

  downloadPreviewRejectedCsv: async (
    jobId: string,
    payload: {
      sheet_name?: string | null;
      dataset_type: string;
      column_mapping: Record<string, string>;
      default_currency?: string;
      transform_options?: TransformOptions | null;
    }
  ) => {
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    if (authToken) headers["Authorization"] = `Bearer ${authToken}`;
    if (activeCompanyId) headers["X-Company-Id"] = activeCompanyId;
    const res = await fetch(`${API_BASE}/imports/${jobId}/preview/rejected-export`, {
      method: "POST",
      headers,
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new ApiError(res.status, `Rejected rows export failed (${res.status})`);
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `preview_issues_${jobId}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },

  uploadImportFile: (
    file: File,
    sourceName: string,
    datasetType = "auto",
    dataSourceId?: string
  ) => {
    const fd = new FormData();
    fd.append("file", file);
    if (sourceName.trim()) fd.append("source_name", sourceName.trim());
    if (dataSourceId) fd.append("data_source_id", dataSourceId);
    fd.append("dataset_type", datasetType);
    return request<FileUploadResponse>("/imports/upload", { method: "POST", body: fd });
  },

  inspectImportSheet: (
    jobId: string,
    payload: { sheet_name?: string | null; target_entity?: string; dataset_type?: string }
  ) =>
    request<FileUploadResponse>(`/imports/${jobId}/inspect`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  previewFileImport: (
    jobId: string,
    payload: {
      sheet_name?: string | null;
      target_entity?: string;
      dataset_type?: string;
      column_mapping: Record<string, string>;
      default_currency?: string;
      transform_options?: TransformOptions | null;
    }
  ) =>
    request<FilePreviewResponse>(`/imports/${jobId}/preview`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  confirmFileImport: (
    jobId: string,
    payload: {
      confirm: boolean;
      acknowledge_warnings?: boolean;
      sheet_name?: string | null;
      target_entity?: string;
      dataset_type?: string;
      column_mapping: Record<string, string>;
      default_currency?: string;
      transform_options?: TransformOptions | null;
    }
  ) =>
    request<ImportConfirmResponse>(`/imports/${jobId}/confirm`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // SQL Connectors
  testSqlConnection: (payload: {
    name: string;
    source_type: "postgresql" | "mysql";
    host: string;
    port: number;
    database: string;
    username: string;
    password: string;
    ssl_mode: string;
  }) => request<SqlTestResponse>("/data-sources/sql/test", { method: "POST", body: JSON.stringify(payload) }),

  createSqlSource: (payload: {
    name: string;
    source_type: "postgresql" | "mysql";
    host: string;
    port: number;
    database: string;
    username: string;
    password: string;
    ssl_mode: string;
  }) => request<DataSource>("/data-sources/sql", { method: "POST", body: JSON.stringify(payload) }),

  discoverSqlSchemas: (sourceId: string) =>
    request<{ data_source_id: string; source_type: string; tables: SqlTableInfo[] }>(
      `/data-sources/${sourceId}/sql/schemas`
    ),

  previewSqlTable: (
    sourceId: string,
    payload: { schema_name: string; table_name: string; limit?: number },
    targetEntity = "transactions"
  ) =>
    request<SqlTablePreviewResponse>(
      `/data-sources/${sourceId}/sql/preview${buildQuery({ target_entity: targetEntity })}`,
      { method: "POST", body: JSON.stringify(payload) }
    ),

  saveSqlMapping: (
    sourceId: string,
    payload: {
      schema_name: string;
      table_name: string;
      target_entity: "transactions" | "cash_flow_entries";
      column_mapping: Record<string, string>;
      sync_cursor_column?: string | null;
      default_currency?: string;
    }
  ) =>
    request<DataSource>(`/data-sources/${sourceId}/sql/mapping`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  triggerSqlSync: (sourceId: string) =>
    request<ImportConfirmResponse>(`/data-sources/${sourceId}/sql/sync`, { method: "POST" }),

  // Reports
  getReportPreview: (
    reportType: ReportType,
    params: { start_date: string; end_date: string; currency?: string }
  ) => request<ReportResponse>(`/reports/${reportType}${buildQuery(params)}`),

  downloadReport: async (
    reportType: ReportType,
    format: "csv" | "pdf",
    params: { start_date: string; end_date: string; currency?: string }
  ) => {
    const headers: Record<string, string> = {};
    if (authToken) headers["Authorization"] = `Bearer ${authToken}`;
    if (activeCompanyId) headers["X-Company-Id"] = activeCompanyId;
    const url = `${API_BASE}/reports/${reportType}/export${buildQuery({ ...params, format })}`;
    const res = await fetch(url, { headers });
    if (!res.ok) {
      throw new ApiError(res.status, `Export failed (${res.status})`);
    }
    const blob = await res.blob();
    const disposition = res.headers.get("content-disposition") || "";
    const match = disposition.match(/filename="([^"]+)"/);
    const filename = match ? match[1] : `smartledger_${reportType}.${format}`;
    const objectUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = objectUrl;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(objectUrl);
  },

  // Data Management & Safe Workspace Clearing
  getDataManagementSummary: () => request<DataManagementSummary>("/data-management/summary"),

  createManualBackup: () =>
    request<BackupSummaryItem>("/data-management/backup", { method: "POST" }),

  clearFinancialData: (payload: { confirm: boolean; confirmation_text: string }) =>
    request<DataManagementOperationResponse>("/data-management/clear-financial-data", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  resetDemoData: (payload: { confirm: boolean; confirmation_text: string }) =>
    request<DataManagementOperationResponse>("/data-management/reset-demo-data", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  fullWorkspaceReset: (payload: {
    confirm: boolean;
    confirmation_text: string;
    password: string;
  }) =>
    request<DataManagementOperationResponse>("/data-management/full-workspace-reset", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // Local AI & Model Management (Ollama - Strictly Local)
  getLocalAIConfig: () => request<LocalAIConfigResponse>("/local-ai/config"),

  updateLocalAIConfig: (payload: {
    enabled?: boolean;
    provider?: "ollama";
    base_url?: string;
    model_name?: string;
    timeout_seconds?: number;
    num_ctx?: number;
    num_predict?: number;
    keep_alive?: string;
    max_sample_rows?: number;
    notes?: string;
  }) =>
    request<LocalAIConfigResponse>("/local-ai/config", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  getLocalAIHealth: () => request<LocalAIHealthResponse>("/local-ai/health"),

  testLocalAIConnection: () =>
    request<LocalAIHealthResponse>("/local-ai/test-connection", { method: "POST" }),

  assistImportWithLocalAI: (jobId: string, params?: { dataset_type?: string; sheet_name?: string | null }) =>
    request<AIDataPrepResponse>(
      `/local-ai/imports/${jobId}/assist${buildQuery({
        dataset_type: params?.dataset_type,
        sheet_name: params?.sheet_name || undefined,
      })}`,
      { method: "POST" }
    ),

  rejectAISuggestions: (jobId: string) =>
    request<{ import_job_id: string; user_status: string; confirmed_column_mapping_preserved: boolean }>(
      `/local-ai/imports/${jobId}/reject-suggestions`,
      { method: "POST" }
    ),

  explainImportErrors: (jobId: string, errors: ImportErrorItem[]) =>
    request<AIErrorExplainResponse>(`/local-ai/imports/${jobId}/explain-errors`, {
      method: "POST",
      body: JSON.stringify({ errors }),
    }),

  generateImportSummary: (jobId: string) =>
    request<AIImportSummaryResponse>(`/local-ai/imports/${jobId}/summary`, { method: "POST" }),
};
