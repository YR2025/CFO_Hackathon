import React, { useCallback, useEffect, useState } from "react";
import { Building2, Plus, Trash2 } from "lucide-react";
import { PageHeader } from "../components/layout/PageHeader";
import { DataManagementPanel } from "../components/settings/DataManagementPanel";
import { LocalAIManagementPanel } from "../components/settings/LocalAIManagementPanel";
import { Badge } from "../components/ui/Badge";
import { ErrorState, LoadingSkeleton } from "../components/ui/States";
import { useApp } from "../context/AppContext";
import { useAuth } from "../context/AuthContext";
import { api, ApiError } from "../lib/api";
import { formatCurrency } from "../lib/format";
import { tr } from "../lib/i18n";
import type { BudgetSummaryRecord, Category, Department } from "../types/api";

type SettingsTab = "company" | "departments" | "categories" | "budgets" | "data_management" | "local_ai" | "user";

export const SettingsPage: React.FC = () => {
  const { activeCompany, refreshCompanies, selectCompany, bumpDataVersion, dataVersion, language } = useApp();
  const { user, refreshUser } = useAuth();

  const [tab, setTab] = useState<SettingsTab>("company");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  // Company profile form
  const [companyName, setCompanyName] = useState("");
  const [baseCurrency, setBaseCurrency] = useState("EGP");
  const [fyMonth, setFyMonth] = useState(1);
  const [industry, setIndustry] = useState("");
  const [country, setCountry] = useState("");
  const [taxId, setTaxId] = useState("");

  // Create new company modal-like form
  const [newCoName, setNewCoName] = useState("");
  const [newCoCurrency, setNewCoCurrency] = useState("EGP");

  // Dimensions & Budgets
  const [departments, setDepartments] = useState<Department[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [budgets, setBudgets] = useState<BudgetSummaryRecord[]>([]);

  const [deptName, setDeptName] = useState("");
  const [deptCode, setDeptCode] = useState("");

  const [catName, setCatName] = useState("");
  const [catType, setCatType] = useState<"revenue" | "expense">("revenue");
  const [catClass, setCatClass] = useState<"operating" | "non_operating">("operating");

  const [budgetName, setBudgetName] = useState("");
  const [budgetYear, setBudgetYear] = useState(2026);
  const [budgetCurrency, setBudgetCurrency] = useState("EGP");
  const [budgetRevAmount, setBudgetRevAmount] = useState("500000.00");
  const [budgetExpAmount, setBudgetExpAmount] = useState("350000.00");

  // User profile
  const [fullName, setFullName] = useState(user?.full_name || "");
  const [jobTitle, setJobTitle] = useState(user?.job_title || "");

  const loadSettings = useCallback(async () => {
    if (!activeCompany) return;
    setLoading(true);
    setError(null);
    try {
      const [co, deps, cats, buds] = await Promise.all([
        api.getCompanySettings(),
        api.listDepartments(),
        api.listCategories(),
        api.listBudgets(),
      ]);
      setCompanyName(co.name);
      setBaseCurrency(co.base_currency);
      setFyMonth(co.fiscal_year_start_month);
      setIndustry(co.industry || "");
      setCountry(co.country || "");
      setTaxId(co.tax_id || "");
      setBudgetCurrency(co.base_currency);
      setDepartments(deps);
      setCategories(cats);
      setBudgets(buds);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load settings.");
    } finally {
      setLoading(false);
    }
  }, [activeCompany]);

  useEffect(() => {
    loadSettings();
  }, [loadSettings, dataVersion]);

  useEffect(() => {
    if (user) {
      setFullName(user.full_name);
      setJobTitle(user.job_title || "");
    }
  }, [user]);

  const showToast = (msg: string) => {
    setMessage(msg);
    setError(null);
    setTimeout(() => setMessage(null), 4000);
  };

  const handleSaveCompany = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.updateCompanySettings({
        name: companyName,
        base_currency: baseCurrency,
        fiscal_year_start_month: fyMonth,
        industry: industry || null,
        country: country || null,
        tax_id: taxId || null,
      });
      await refreshCompanies();
      bumpDataVersion();
      showToast("Company profile and fiscal settings saved.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to save company settings.");
    }
  };

  const handleCreateCompany = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newCoName.trim()) return;
    try {
      const created = await api.createCompany({
        name: newCoName.trim(),
        base_currency: newCoCurrency,
        fiscal_year_start_month: 1,
      });
      setNewCoName("");
      await refreshCompanies();
      selectCompany(created.id);
      showToast(`Created live company tenant '${created.name}'.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to create company.");
    }
  };

  const handleAddDepartment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!deptName.trim()) return;
    try {
      await api.createDepartment({ name: deptName.trim(), code: deptCode.trim() || undefined });
      setDeptName("");
      setDeptCode("");
      bumpDataVersion();
      showToast("Department added.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to create department.");
    }
  };

  const handleDeleteDepartment = async (id: string) => {
    try {
      await api.deleteDepartment(id);
      bumpDataVersion();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to remove department.");
    }
  };

  const handleAddCategory = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!catName.trim()) return;
    try {
      await api.createCategory({ name: catName.trim(), type: catType, classification: catClass });
      setCatName("");
      bumpDataVersion();
      showToast("Category added.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to create category.");
    }
  };

  const handleDeleteCategory = async (id: string) => {
    try {
      await api.deleteCategory(id);
      bumpDataVersion();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to remove category.");
    }
  };

  const handleCreateBudget = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!budgetName.trim()) return;
    // Generate 12 monthly budget lines split evenly across the fiscal year
    const monthlyRev = (Number(budgetRevAmount || 0) / 12).toFixed(2);
    const monthlyExp = (Number(budgetExpAmount || 0) / 12).toFixed(2);
    const lines = [];
    for (let m = 1; m <= 12; m++) {
      const mm = String(m).padStart(2, "0");
      const lastDay = new Date(budgetYear, m, 0).getDate();
      const period_start = `${budgetYear}-${mm}-01`;
      const period_end = `${budgetYear}-${mm}-${String(lastDay).padStart(2, "0")}`;
      if (Number(monthlyRev) > 0) {
        lines.push({ line_type: "revenue" as const, period_start, period_end, planned_amount: monthlyRev });
      }
      if (Number(monthlyExp) > 0) {
        lines.push({ line_type: "expense" as const, period_start, period_end, planned_amount: monthlyExp });
      }
    }
    try {
      await api.createBudget({
        name: budgetName.trim(),
        fiscal_year: budgetYear,
        period_type: "monthly",
        currency: budgetCurrency,
        status: "active",
        lines,
      });
      setBudgetName("");
      bumpDataVersion();
      showToast("Active monthly budget created.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to create budget.");
    }
  };

  const handleSaveUser = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.updateMe({ full_name: fullName, job_title: jobTitle });
      await refreshUser();
      showToast("User profile updated.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to update user profile.");
    }
  };

  return (
    <div>
      <PageHeader
        title={tr(language, "Settings & Governance", "الإعدادات والحوكمة")}
        subtitle={tr(
          language,
          "Manage company profile, fiscal year, chart categories, departments, budgets, and user preferences.",
          "إدارة ملف الشركة، السنة المالية، شجرة الفئات، الأقسام، الميزانيات، والذكاء الاصطناعي المحلي."
        )}
      />

      {message && (
        <div className="mb-4 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-medium text-emerald-900">
          {message}
        </div>
      )}
      {error && <div className="mb-4"><ErrorState message={error} onRetry={loadSettings} /></div>}

      {/* Tabs */}
      <div className="mb-6 flex flex-wrap gap-2 border-b border-slate-200 pb-3">
        {(
          [
            ["company", tr(language, "Company Profile & Tenants", "ملف الشركة والمستأجرين")],
            ["departments", tr(language, "Departments", "الأقسام")],
            ["categories", tr(language, "Revenue & Expense Categories", "فئات الإيرادات والمصروفات")],
            ["budgets", tr(language, "Budgets", "الميزانيات")],
            ["data_management", tr(language, "Data Management", "إدارة البيانات")],
            ["local_ai", tr(language, "Local AI & Models", "الذكاء الاصطناعي المحلي والنماذج")],
            ["user", tr(language, "User Settings", "إعدادات المستخدم")],
          ] as Array<[SettingsTab, string]>
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            onClick={() => setTab(id)}
            className={`rounded-lg px-3.5 py-2 text-xs font-semibold transition-colors ${
              tab === id
                ? "bg-navy-900 text-white"
                : "bg-white text-slate-600 border border-slate-200 hover:bg-slate-50"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {loading ? (
        <LoadingSkeleton rows={5} />
      ) : (
        <>
          {tab === "company" && (
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
              <form
                onSubmit={handleSaveCompany}
                className="space-y-4 rounded-xl border border-slate-200 bg-white p-6 shadow-sm lg:col-span-2 text-xs"
              >
                <h2 className="text-sm font-semibold text-slate-900">Active Company Profile</h2>
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                  <div>
                    <label className="block font-semibold text-slate-700">Company Name</label>
                    <input
                      required
                      value={companyName}
                      onChange={(e) => setCompanyName(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
                    />
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-700">Base Currency</label>
                    <select
                      value={baseCurrency}
                      onChange={(e) => setBaseCurrency(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono"
                    >
                      {["EGP", "USD", "EUR", "GBP", "SAR", "AED"].map((c) => (
                        <option key={c} value={c}>
                          {c}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-700">Fiscal Year Start Month</label>
                    <select
                      value={fyMonth}
                      onChange={(e) => setFyMonth(Number(e.target.value))}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
                    >
                      {Array.from({ length: 12 }, (_, i) => i + 1).map((m) => (
                        <option key={m} value={m}>
                          Month {m} ({new Date(2026, m - 1, 1).toLocaleString("en-US", { month: "long" })})
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-700">Industry</label>
                    <input
                      value={industry}
                      onChange={(e) => setIndustry(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
                    />
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-700">Country</label>
                    <input
                      value={country}
                      onChange={(e) => setCountry(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
                    />
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-700">Tax ID / Registration</label>
                    <input
                      value={taxId}
                      onChange={(e) => setTaxId(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono"
                    />
                  </div>
                </div>
                <div className="pt-2">
                  <button
                    type="submit"
                    className="rounded-lg bg-blue-600 px-4 py-2 font-semibold text-white hover:bg-blue-700"
                  >
                    Save Company Settings
                  </button>
                </div>
              </form>

              {/* Provision New Live Tenant */}
              <form
                onSubmit={handleCreateCompany}
                className="space-y-4 rounded-xl border border-slate-200 bg-white p-6 shadow-sm text-xs"
              >
                <div className="flex items-center gap-2">
                  <Building2 className="h-4 w-4 text-blue-600" />
                  <h2 className="text-sm font-semibold text-slate-900">Provision Live Company</h2>
                </div>
                <p className="text-slate-500">
                  Create a brand-new strictly isolated live company tenant (empty ledger ready for real data imports).
                </p>
                <div>
                  <label className="block font-semibold text-slate-700">New Company Name</label>
                  <input
                    required
                    value={newCoName}
                    onChange={(e) => setNewCoName(e.target.value)}
                    placeholder="e.g. Mediterranean Freight Co."
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
                  />
                </div>
                <div>
                  <label className="block font-semibold text-slate-700">Base Currency</label>
                  <select
                    value={newCoCurrency}
                    onChange={(e) => setNewCoCurrency(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono"
                  >
                    {["EGP", "USD", "EUR", "GBP", "SAR", "AED"].map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                </div>
                <button
                  type="submit"
                  className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-navy-900 px-4 py-2 font-semibold text-white hover:bg-navy-800"
                >
                  <Plus className="h-3.5 w-3.5" />
                  Create Company Tenant
                </button>
              </form>
            </div>
          )}

          {tab === "departments" && (
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-3 text-xs">
              <form onSubmit={handleAddDepartment} className="space-y-3 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <h2 className="text-sm font-semibold text-slate-900">Add Department</h2>
                <div>
                  <label className="block font-semibold text-slate-700">Name</label>
                  <input
                    required
                    value={deptName}
                    onChange={(e) => setDeptName(e.target.value)}
                    placeholder="e.g. Supply Chain"
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
                  />
                </div>
                <div>
                  <label className="block font-semibold text-slate-700">Code (optional)</label>
                  <input
                    value={deptCode}
                    onChange={(e) => setDeptCode(e.target.value)}
                    placeholder="e.g. SCM"
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono"
                  />
                </div>
                <button type="submit" className="rounded-lg bg-blue-600 px-4 py-2 font-semibold text-white hover:bg-blue-700">
                  Add Department
                </button>
              </form>

              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm lg:col-span-2">
                <h2 className="mb-3 text-sm font-semibold text-slate-900">Departments ({departments.length})</h2>
                <div className="divide-y divide-slate-100">
                  {departments.map((d) => (
                    <div key={d.id} className="flex items-center justify-between py-2.5">
                      <div>
                        <span className="font-semibold text-slate-800">{d.name}</span>
                        {d.code && <span className="ml-2 font-mono text-slate-400">({d.code})</span>}
                      </div>
                      <button
                        type="button"
                        onClick={() => handleDeleteDepartment(d.id)}
                        className="rounded p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          {tab === "categories" && (
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-3 text-xs">
              <form onSubmit={handleAddCategory} className="space-y-3 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <h2 className="text-sm font-semibold text-slate-900">Add Financial Category</h2>
                <div>
                  <label className="block font-semibold text-slate-700">Category Name</label>
                  <input
                    required
                    value={catName}
                    onChange={(e) => setCatName(e.target.value)}
                    placeholder="e.g. Software Licensing"
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
                  />
                </div>
                <div>
                  <label className="block font-semibold text-slate-700">Type</label>
                  <select
                    value={catType}
                    onChange={(e) => setCatType(e.target.value as "revenue" | "expense")}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
                  >
                    <option value="revenue">Revenue</option>
                    <option value="expense">Expense</option>
                  </select>
                </div>
                <div>
                  <label className="block font-semibold text-slate-700">Operating Classification</label>
                  <select
                    value={catClass}
                    onChange={(e) => setCatClass(e.target.value as "operating" | "non_operating")}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
                  >
                    <option value="operating">Operating (included in Operating Profit)</option>
                    <option value="non_operating">Non-Operating (excluded from Operating Profit)</option>
                  </select>
                </div>
                <button type="submit" className="rounded-lg bg-blue-600 px-4 py-2 font-semibold text-white hover:bg-blue-700">
                  Add Category
                </button>
              </form>

              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm lg:col-span-2">
                <h2 className="mb-3 text-sm font-semibold text-slate-900">Revenue & Expense Categories ({categories.length})</h2>
                <div className="divide-y divide-slate-100">
                  {categories.map((c) => (
                    <div key={c.id} className="flex items-center justify-between py-2.5">
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-slate-800">{c.name}</span>
                        <Badge variant={c.type === "revenue" ? "success" : "neutral"}>{c.type}</Badge>
                        <Badge variant={c.classification === "operating" ? "info" : "warning"}>
                          {c.classification}
                        </Badge>
                      </div>
                      <button
                        type="button"
                        onClick={() => handleDeleteCategory(c.id)}
                        className="rounded p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          {tab === "budgets" && (
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-3 text-xs">
              <form onSubmit={handleCreateBudget} className="space-y-3 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <h2 className="text-sm font-semibold text-slate-900">Create Annual Monthly-Split Budget</h2>
                <div>
                  <label className="block font-semibold text-slate-700">Budget Name</label>
                  <input
                    required
                    value={budgetName}
                    onChange={(e) => setBudgetName(e.target.value)}
                    placeholder="e.g. FY 2026 Base Plan"
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
                  />
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block font-semibold text-slate-700">Fiscal Year</label>
                    <input
                      type="number"
                      value={budgetYear}
                      onChange={(e) => setBudgetYear(Number(e.target.value))}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
                    />
                  </div>
                  <div>
                    <label className="block font-semibold text-slate-700">Currency</label>
                    <select
                      value={budgetCurrency}
                      onChange={(e) => setBudgetCurrency(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono"
                    >
                      {["EGP", "USD", "EUR", "GBP", "SAR", "AED"].map((c) => (
                        <option key={c} value={c}>
                          {c}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
                <div>
                  <label className="block font-semibold text-slate-700">Annual Revenue Plan</label>
                  <input
                    type="number"
                    step="0.01"
                    value={budgetRevAmount}
                    onChange={(e) => setBudgetRevAmount(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 tabular-nums"
                  />
                </div>
                <div>
                  <label className="block font-semibold text-slate-700">Annual Expense Plan</label>
                  <input
                    type="number"
                    step="0.01"
                    value={budgetExpAmount}
                    onChange={(e) => setBudgetExpAmount(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 tabular-nums"
                  />
                </div>
                <button type="submit" className="rounded-lg bg-blue-600 px-4 py-2 font-semibold text-white hover:bg-blue-700">
                  Create Budget
                </button>
              </form>

              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm lg:col-span-2">
                <h2 className="mb-3 text-sm font-semibold text-slate-900">Configured Budgets ({budgets.length})</h2>
                {budgets.length === 0 ? (
                  <p className="py-8 text-center text-slate-400">No budgets configured for this company.</p>
                ) : (
                  <div className="space-y-3">
                    {budgets.map((b) => (
                      <div key={b.id} className="rounded-lg border border-slate-200 p-4">
                        <div className="flex items-center justify-between">
                          <div className="font-semibold text-slate-900">
                            {b.name} (FY {b.fiscal_year})
                          </div>
                          <div className="flex items-center gap-2">
                            <Badge variant="info">{b.currency}</Badge>
                            <Badge variant={b.status === "active" ? "success" : "neutral"}>{b.status}</Badge>
                          </div>
                        </div>
                        <div className="mt-2 flex flex-wrap gap-6 text-slate-600 tabular-nums">
                          <span>
                            Planned Revenue: <strong className="text-slate-900">{formatCurrency(b.total_revenue_budget, b.currency)}</strong>
                          </span>
                          <span>
                            Planned Expenses: <strong className="text-slate-900">{formatCurrency(b.total_expense_budget, b.currency)}</strong>
                          </span>
                          <span>{b.line_count} budget lines</span>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}

          {tab === "data_management" && (
            <DataManagementPanel
              onDataMutated={async (msg) => {
                await refreshCompanies();
                bumpDataVersion();
                showToast(msg);
              }}
            />
          )}

          {tab === "local_ai" && (
            <LocalAIManagementPanel
              onConfigSaved={(msg) => {
                showToast(msg);
              }}
            />
          )}

          {tab === "user" && (
            <form onSubmit={handleSaveUser} className="max-w-lg space-y-4 rounded-xl border border-slate-200 bg-white p-6 shadow-sm text-xs">
              <h2 className="text-sm font-semibold text-slate-900">User Profile</h2>
              <div>
                <label className="block font-semibold text-slate-700">Email</label>
                <input disabled value={user?.email || ""} className="mt-1 w-full rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-slate-500" />
              </div>
              <div>
                <label className="block font-semibold text-slate-700">Full Name</label>
                <input
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
                />
              </div>
              <div>
                <label className="block font-semibold text-slate-700">Job Title</label>
                <input
                  value={jobTitle}
                  onChange={(e) => setJobTitle(e.target.value)}
                  placeholder="e.g. Chief Financial Officer"
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
                />
              </div>
              <button type="submit" className="rounded-lg bg-blue-600 px-4 py-2 font-semibold text-white hover:bg-blue-700">
                Save Profile
              </button>
            </form>
          )}
        </>
      )}
    </div>
  );
};
