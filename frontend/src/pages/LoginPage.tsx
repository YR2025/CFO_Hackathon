import React, { useState } from "react";
import { ShieldCheck, Database, Calculator, ArrowRight } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { ApiError, formatApiErrorDetail } from "../lib/api";

export function formatAuthError(err: unknown, fallbackMessage: string): string {
  const apiErr =
    err instanceof ApiError
      ? { status: err.status, detail: err.detail }
      : err &&
          typeof err === "object" &&
          "status" in err &&
          "detail" in err &&
          typeof (err as { status: unknown }).status === "number" &&
          typeof (err as { detail: unknown }).detail === "string"
        ? {
            status: (err as { status: number }).status,
            detail: (err as { detail: string }).detail,
          }
        : null;

  if (apiErr) {
    const raw = apiErr.detail.trim();
    if (!raw) return fallbackMessage;
    if (raw.startsWith("[") || raw.startsWith("{")) {
      try {
        const parsed = JSON.parse(raw);
        return formatApiErrorDetail({ detail: parsed }, apiErr.status);
      } catch {
        return raw;
      }
    }
    return raw;
  }
  return fallbackMessage;
}

export const LoginPage: React.FC = () => {
  const { login, register, demoLogin } = useAuth();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("cfo@smartledger.demo");
  const [password, setPassword] = useState("SmartLedgerDemo2026!");
  const [fullName, setFullName] = useState("");
  const [companyName, setCompanyName] = useState("");
  const [baseCurrency, setBaseCurrency] = useState("EGP");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      if (mode === "login") {
        await login(email, password);
      } else {
        await register({
          email,
          full_name: fullName,
          password,
          company_name: companyName || undefined,
          base_currency: baseCurrency,
        });
      }
    } catch (err) {
      setError(formatAuthError(err, "Authentication failed. Please check your credentials."));
    } finally {
      setSubmitting(false);
    }
  };

  const handleDemo = async () => {
    setError(null);
    setSubmitting(true);
    try {
      await demoLogin();
    } catch (err) {
      setError(formatAuthError(err, "Unable to launch demo environment."));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen bg-slate-50">
      {/* Left enterprise branding column */}
      <div className="hidden lg:flex lg:w-[46%] flex-col justify-between bg-navy-900 p-12 text-white">
        <div>
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-blue-600 text-base font-bold">
              SL
            </div>
            <div>
              <div className="text-lg font-bold tracking-tight">SmartLedger</div>
              <div className="text-xs text-slate-400">Enterprise Financial Data Platform · Phase 1</div>
            </div>
          </div>

          <h1 className="mt-12 text-3xl font-bold leading-tight tracking-tight">
            Deterministic financial intelligence built on auditable ledger data.
          </h1>
          <p className="mt-4 text-sm leading-relaxed text-slate-300">
            Ingest Excel, CSV, and read-only SQL databases into a normalized multi-tenant ledger. Every KPI,
            cash balance, and budget variance is computed with exact Decimal arithmetic and full row-level
            traceability.
          </p>

          <div className="mt-10 space-y-5">
            <div className="flex items-start gap-3">
              <Calculator className="mt-0.5 h-5 w-5 text-blue-400 shrink-0" />
              <div>
                <div className="text-sm font-semibold">100% Deterministic Calculations</div>
                <div className="text-xs text-slate-400">
                  Exact Decimal precision, strict currency isolation, and documented KPI formulas.
                </div>
              </div>
            </div>
            <div className="flex items-start gap-3">
              <Database className="mt-0.5 h-5 w-5 text-teal-400 shrink-0" />
              <div>
                <div className="text-sm font-semibold">Auditable Ingestion Pipelines</div>
                <div className="text-xs text-slate-400">
                  Column mapping, duplicate prevention, row-level validation, and read-only PostgreSQL/MySQL connectors.
                </div>
              </div>
            </div>
            <div className="flex items-start gap-3">
              <ShieldCheck className="mt-0.5 h-5 w-5 text-emerald-400 shrink-0" />
              <div>
                <div className="text-sm font-semibold">Strict Multi-Tenant Isolation</div>
                <div className="text-xs text-slate-400">
                  Every record is scoped by company tenant ownership with encrypted connector credentials at rest.
                </div>
              </div>
            </div>
          </div>
        </div>

        <div className="text-xs text-slate-500">
          SmartLedger Phase 1 · Strictly Deterministic Financial Core (Zero AI / LLM)
        </div>
      </div>

      {/* Right auth form */}
      <div className="flex flex-1 flex-col items-center justify-center p-6 sm:p-10">
        <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
          <div className="mb-6 flex items-center justify-between">
            <div>
              <h2 className="text-xl font-bold text-slate-900">
                {mode === "login" ? "Sign in to SmartLedger" : "Create workspace"}
              </h2>
              <p className="mt-1 text-xs text-slate-500">
                {mode === "login"
                  ? "Access your company ledgers and financial analytics."
                  : "Provision a new isolated company workspace."}
              </p>
            </div>
          </div>

          {error && (
            <div role="alert" className="mb-4 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-700">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            {mode === "register" && (
              <>
                <div>
                  <label className="block text-xs font-medium text-slate-700">Full Name</label>
                  <input
                    required
                    type="text"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="e.g. Nadia El-Sayed"
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
                  />
                </div>
                <div className="grid grid-cols-3 gap-3">
                  <div className="col-span-2">
                    <label className="block text-xs font-medium text-slate-700">Company Name</label>
                    <input
                      required
                      type="text"
                      value={companyName}
                      onChange={(e) => setCompanyName(e.target.value)}
                      placeholder="e.g. Cairo Logistics SAE"
                      className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-slate-700">Currency</label>
                    <select
                      value={baseCurrency}
                      onChange={(e) => setBaseCurrency(e.target.value)}
                      className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-2 font-mono text-sm focus:border-blue-500 focus:outline-none"
                    >
                      <option value="EGP">EGP</option>
                      <option value="USD">USD</option>
                      <option value="EUR">EUR</option>
                      <option value="SAR">SAR</option>
                      <option value="AED">AED</option>
                      <option value="GBP">GBP</option>
                    </select>
                  </div>
                </div>
              </>
            )}

            <div>
              <label className="block text-xs font-medium text-slate-700">Work Email</label>
              <input
                required
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-700">Password</label>
              <input
                required
                type="password"
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20"
              />
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full rounded-lg bg-navy-900 py-2.5 text-sm font-semibold text-white hover:bg-navy-800 disabled:opacity-50"
            >
              {submitting ? "Authenticating..." : mode === "login" ? "Sign In" : "Create Account"}
            </button>
          </form>

          <div className="my-5 flex items-center gap-3">
            <div className="h-px flex-1 bg-slate-200" />
            <span className="text-[11px] font-medium uppercase text-slate-400">or explore</span>
            <div className="h-px flex-1 bg-slate-200" />
          </div>

          <button
            type="button"
            disabled={submitting}
            onClick={handleDemo}
            className="flex w-full items-center justify-center gap-2 rounded-lg border border-amber-300 bg-amber-50 py-2.5 text-sm font-semibold text-amber-900 hover:bg-amber-100 disabled:opacity-50"
          >
            Launch Explicit Demo Workspace (EGP)
            <ArrowRight className="h-4 w-4" />
          </button>

          <div className="mt-5 text-center text-xs text-slate-500">
            {mode === "login" ? (
              <>
                Need a new company tenant?{" "}
                <button
                  type="button"
                  onClick={() => {
                    setMode("register");
                    setEmail("");
                    setPassword("");
                    setError(null);
                  }}
                  className="font-semibold text-blue-600 hover:underline"
                >
                  Create workspace
                </button>
              </>
            ) : (
              <>
                Already have an account?{" "}
                <button
                  type="button"
                  onClick={() => {
                    setMode("login");
                    setError(null);
                  }}
                  className="font-semibold text-blue-600 hover:underline"
                >
                  Sign in
                </button>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
