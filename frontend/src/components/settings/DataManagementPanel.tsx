import React, { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Archive, Database, RefreshCw, ShieldAlert, Trash2 } from "lucide-react";
import { Badge } from "../ui/Badge";
import { ErrorState, LoadingSkeleton } from "../ui/States";
import { api, ApiError } from "../../lib/api";
import type { DataManagementOperationResponse, DataManagementSummary } from "../../types/api";

interface DataManagementPanelProps {
  onDataMutated: (toastMessage: string) => void;
}

export const DataManagementPanel: React.FC<DataManagementPanelProps> = ({ onDataMutated }) => {
  const [summary, setSummary] = useState<DataManagementSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastResult, setLastResult] = useState<DataManagementOperationResponse | null>(null);

  // Operation A: Clear Financial Data
  const [clearAck, setClearAck] = useState(false);
  const [clearPhrase, setClearPhrase] = useState("");

  // Operation B: Reset Demo Data
  const [demoAck, setDemoAck] = useState(false);
  const [demoPhrase, setDemoPhrase] = useState("");

  // Operation C: Full Workspace Reset (requires password re-auth)
  const [resetAck, setResetAck] = useState(false);
  const [resetPhrase, setResetPhrase] = useState("");
  const [resetPassword, setResetPassword] = useState("");

  const loadSummary = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getDataManagementSummary();
      setSummary(data);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load Data Management summary.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadSummary();
  }, [loadSummary]);

  const handleManualBackup = async () => {
    setBusy(true);
    setError(null);
    try {
      const b = await api.createManualBackup();
      await loadSummary();
      onDataMutated(`Local backup created: ${b.filename} (${(b.size_bytes / 1024).toFixed(1)} KB)`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Backup creation failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleClearFinancial = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!summary) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.clearFinancialData({ confirm: clearAck, confirmation_text: clearPhrase });
      setLastResult(res);
      setClearAck(false);
      setClearPhrase("");
      await loadSummary();
      onDataMutated(res.message);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Clear financial data failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleResetDemo = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!summary) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.resetDemoData({ confirm: demoAck, confirmation_text: demoPhrase });
      setLastResult(res);
      setDemoAck(false);
      setDemoPhrase("");
      await loadSummary();
      onDataMutated(res.message);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Reset demo data failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleFullReset = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!summary) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.fullWorkspaceReset({
        confirm: resetAck,
        confirmation_text: resetPhrase,
        password: resetPassword,
      });
      setLastResult(res);
      setResetAck(false);
      setResetPhrase("");
      setResetPassword("");
      await loadSummary();
      onDataMutated(res.message);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Full workspace reset failed.");
    } finally {
      setBusy(false);
    }
  };

  if (loading) return <LoadingSkeleton rows={5} />;
  if (!summary) return <ErrorState message={error || "Unable to load data management."} onRetry={loadSummary} />;

  const blockedByActiveJobs = summary.active_jobs_running > 0;

  return (
    <div className="space-y-6 text-xs">
      {error && <ErrorState message={error} onRetry={loadSummary} />}

      {lastResult && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-emerald-900">
          <div className="font-semibold">{lastResult.message}</div>
          {lastResult.backup_path && (
            <div className="mt-1 font-mono text-[11px] text-emerald-800">
              Backup archived locally: {lastResult.backup_filename} ({(lastResult.backup_size_bytes / 1024).toFixed(1)} KB)
            </div>
          )}
        </div>
      )}

      {/* Workspace Snapshot & Running Job Guard */}
      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <Database className="h-4 w-4 text-navy-900" />
              <h2 className="text-sm font-semibold text-slate-900">
                Active Workspace: {summary.company_name}
              </h2>
              <Badge variant={summary.is_demo ? "info" : "success"}>
                {summary.is_demo ? "DEMO WORKSPACE" : "LIVE WORKSPACE"}
              </Badge>
            </div>
            <p className="mt-1 text-slate-500">
              Every destructive operation operates strictly on this tenant, executes atomically, writes an immutable audit log, and archives a redacted local JSON backup first.
            </p>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={handleManualBackup}
            className="inline-flex items-center gap-1.5 rounded-lg bg-navy-900 px-3.5 py-2 font-semibold text-white shadow-sm hover:bg-navy-800 disabled:opacity-60"
          >
            <Archive className="h-3.5 w-3.5" />
            Create Local Backup Now
          </button>
        </div>

        {blockedByActiveJobs && (
          <div className="mt-4 rounded-lg border border-amber-300 bg-amber-50 p-3 text-amber-900">
            <div className="flex items-center gap-1.5 font-semibold">
              <AlertTriangle className="h-4 w-4" />
              Destructive operations are temporarily locked while import/sync jobs are running:
            </div>
            <ul className="mt-1 list-disc pl-5">
              {summary.active_job_reasons.map((r, i) => (
                <li key={i}>{r}</li>
              ))}
            </ul>
          </div>
        )}

        <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
          {Object.entries(summary.financial_counts).map(([k, v], idx) => {
            const cardThemes = [
              "border-blue-200 border-s-4 border-s-blue-600 bg-blue-50/70 text-blue-950",
              "border-emerald-200 border-s-4 border-s-emerald-600 bg-emerald-50/70 text-emerald-950",
              "border-violet-200 border-s-4 border-s-violet-600 bg-violet-50/70 text-violet-950",
              "border-amber-200 border-s-4 border-s-amber-600 bg-amber-50/70 text-amber-950",
            ];
            const theme = cardThemes[idx % cardThemes.length];
            return (
              <div key={k} className={`rounded-xl border p-3.5 shadow-sm ${theme}`}>
                <div className="text-[11px] font-semibold uppercase tracking-wide opacity-80">
                  {k.replace(/_/g, " ")}
                </div>
                <div className="mt-1 font-mono text-xl font-bold">{v}</div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Three Separate Operations */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* A. Clear Financial Data */}
        <form onSubmit={handleClearFinancial} className="flex flex-col justify-between rounded-xl border border-amber-200 border-t-4 border-t-amber-500 bg-gradient-to-b from-amber-50/40 to-white p-5 shadow-sm">
          <div>
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-900">A. Clear Financial Data</h3>
              <Badge variant="warning">Ledger Only</Badge>
            </div>
            <p className="mt-2 text-slate-600">
              Removes transactions ({summary.financial_counts.transactions}), cash flow entries ({summary.financial_counts.cash_flow_entries}), budgets ({summary.financial_counts.budgets}), budget lines ({summary.financial_counts.budget_lines}), and resets cash opening balances to 0.00.
            </p>
            <div className="mt-3 rounded-lg bg-emerald-50 p-2.5 text-[11px] text-emerald-900">
              <strong>Preserved:</strong> Users, company profile, chart of accounts ({summary.configuration_counts.accounts}), departments, categories, data sources ({summary.configuration_counts.data_sources}), saved mapping profiles ({summary.configuration_counts.import_mapping_profiles}), and audit logs.
            </div>

            <div className="mt-4 space-y-2.5">
              <label className="flex items-start gap-2 text-[11px] text-slate-700">
                <input
                  type="checkbox"
                  checked={clearAck}
                  onChange={(e) => setClearAck(e.target.checked)}
                  className="mt-0.5"
                />
                <span>I understand a local backup will be created and all financial records for <strong>{summary.company_name}</strong> will be removed.</span>
              </label>
              <div>
                <label className="block text-[11px] font-semibold text-slate-700">
                  Type <code className="rounded bg-slate-100 px-1 py-0.5">{summary.clear_financial_confirmation_phrase}</code>
                </label>
                <input
                  value={clearPhrase}
                  onChange={(e) => setClearPhrase(e.target.value)}
                  placeholder={summary.clear_financial_confirmation_phrase}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 font-mono text-xs"
                />
              </div>
            </div>
          </div>

          <button
            type="submit"
            disabled={busy || blockedByActiveJobs || !clearAck || clearPhrase.trim() !== summary.clear_financial_confirmation_phrase}
            className="mt-4 inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-amber-600 px-4 py-2.5 font-semibold text-white shadow-sm hover:bg-amber-700 disabled:bg-amber-500/75 disabled:cursor-not-allowed"
          >
            <Trash2 className="h-3.5 w-3.5" />
            Clear Financial Data
          </button>
        </form>

        {/* B. Reset Demo Data */}
        <form onSubmit={handleResetDemo} className="flex flex-col justify-between rounded-xl border border-blue-200 border-t-4 border-t-blue-600 bg-gradient-to-b from-blue-50/40 to-white p-5 shadow-sm">
          <div>
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-900">B. Reset Demo Data</h3>
              <Badge variant={summary.is_demo ? "info" : "neutral"}>Demo Only</Badge>
            </div>
            <p className="mt-2 text-slate-600">
              Replaces the current demo workspace with a clean, deterministic demo dataset. Never touches real company workspaces.
            </p>
            {!summary.is_demo ? (
              <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50 p-3 text-[11px] text-slate-700">
                <strong>Protected Live Workspace:</strong> Reset Demo Data is disabled because <em>{summary.company_name}</em> is a real workspace (`is_demo = false`). Switch to a Demo workspace to use this action.
              </div>
            ) : (
              <div className="mt-4 space-y-2.5">
                <label className="flex items-start gap-2 text-[11px] text-slate-700">
                  <input
                    type="checkbox"
                    checked={demoAck}
                    onChange={(e) => setDemoAck(e.target.checked)}
                    className="mt-0.5"
                  />
                  <span>Back up and restore clean deterministic demo data for <strong>{summary.company_name}</strong>.</span>
                </label>
                <div>
                  <label className="block text-[11px] font-semibold text-slate-700">
                    Type <code className="rounded bg-slate-100 px-1 py-0.5">{summary.reset_demo_confirmation_phrase}</code>
                  </label>
                  <input
                    value={demoPhrase}
                    onChange={(e) => setDemoPhrase(e.target.value)}
                    placeholder={summary.reset_demo_confirmation_phrase}
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 font-mono text-xs"
                  />
                </div>
              </div>
            )}
          </div>

          <button
            type="submit"
            disabled={busy || blockedByActiveJobs || !summary.is_demo || !demoAck || demoPhrase.trim() !== summary.reset_demo_confirmation_phrase}
            className="mt-4 inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-blue-600 px-4 py-2.5 font-semibold text-white shadow-sm hover:bg-blue-700 disabled:bg-blue-500/75 disabled:cursor-not-allowed"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Reset Demo Dataset
          </button>
        </form>

        {/* C. Full Workspace Reset */}
        <form onSubmit={handleFullReset} className="flex flex-col justify-between rounded-xl border border-rose-300 border-t-4 border-t-rose-600 bg-gradient-to-b from-rose-50/40 to-white p-5 shadow-sm">
          <div>
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-rose-900">C. Full Workspace Reset</h3>
              <Badge variant="danger">Re-Auth Required</Badge>
            </div>
            <p className="mt-2 text-slate-600">
              Permanently deletes all financial data, dimensions (departments, categories, customers, vendors, accounts), data sources ({summary.configuration_counts.data_sources}), import history, and mapping profiles ({summary.configuration_counts.import_mapping_profiles}) for <strong>this company only</strong>.
            </p>
            <div className="mt-2 rounded-lg bg-rose-50 p-2.5 text-[11px] text-rose-900">
              Other companies/tenants, user accounts, and Data Management audit logs are never affected. A local backup is written before execution.
            </div>

            <div className="mt-3 space-y-2.5">
              <label className="flex items-start gap-2 text-[11px] text-slate-700">
                <input
                  type="checkbox"
                  checked={resetAck}
                  onChange={(e) => setResetAck(e.target.checked)}
                  className="mt-0.5"
                />
                <span>I confirm a full reset of <strong>{summary.company_name}</strong> only.</span>
              </label>
              <div>
                <label className="block text-[11px] font-semibold text-slate-700">
                  Type <code className="rounded bg-slate-100 px-1 py-0.5">{summary.full_reset_confirmation_phrase}</code>
                </label>
                <input
                  value={resetPhrase}
                  onChange={(e) => setResetPhrase(e.target.value)}
                  placeholder={summary.full_reset_confirmation_phrase}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 font-mono text-xs"
                />
              </div>
              <div>
                <label className="block text-[11px] font-semibold text-slate-700">Re-enter Account Password</label>
                <input
                  type="password"
                  value={resetPassword}
                  onChange={(e) => setResetPassword(e.target.value)}
                  placeholder="Current password for re-authentication"
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                />
              </div>
            </div>
          </div>

          <button
            type="submit"
            disabled={
              busy ||
              blockedByActiveJobs ||
              !resetAck ||
              resetPhrase.trim() !== summary.full_reset_confirmation_phrase ||
              !resetPassword
            }
            className="mt-4 inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-rose-600 px-4 py-2.5 font-semibold text-white shadow-sm hover:bg-rose-700 disabled:bg-rose-500/75 disabled:cursor-not-allowed"
          >
            <ShieldAlert className="h-3.5 w-3.5" />
            Execute Full Workspace Reset
          </button>
        </form>
      </div>

      {/* Backups & Immutable Audit Logs */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h3 className="text-sm font-semibold text-slate-900">Recent Local Backups ({summary.recent_backups.length})</h3>
          {summary.recent_backups.length === 0 ? (
            <p className="mt-3 text-slate-500">No local backups created yet for this company.</p>
          ) : (
            <div className="mt-3 max-h-60 overflow-y-auto divide-y divide-slate-100">
              {summary.recent_backups.map((b) => (
                <div key={b.filename} className="flex items-center justify-between py-2">
                  <div className="min-w-0 pr-2">
                    <div className="truncate font-mono text-[11px] font-medium text-slate-800">{b.filename}</div>
                    <div className="text-[11px] text-slate-500">
                      {b.operation || "backup"} · {(b.size_bytes / 1024).toFixed(1)} KB
                    </div>
                  </div>
                  <span className="shrink-0 text-[11px] text-slate-400">
                    {new Date(b.created_at).toLocaleString()}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h3 className="text-sm font-semibold text-slate-900">Preserved Governance Audit Trail ({summary.audit_logs.length})</h3>
          {summary.audit_logs.length === 0 ? (
            <p className="mt-3 text-slate-500">No destructive or configuration audit events recorded yet.</p>
          ) : (
            <div className="mt-3 max-h-60 overflow-y-auto divide-y divide-slate-100">
              {summary.audit_logs.map((log) => (
                <div key={log.id} className="py-2">
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-[11px] font-semibold text-slate-900">{log.operation}</span>
                    <Badge variant={log.status === "completed" ? "success" : "warning"}>{log.status}</Badge>
                  </div>
                  <div className="mt-0.5 text-[11px] text-slate-500">
                    By {log.user_email_snapshot} · {new Date(log.created_at).toLocaleString()}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
