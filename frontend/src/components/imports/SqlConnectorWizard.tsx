import React, { useState } from "react";
import { CheckCircle2, Database, Play, ShieldCheck } from "lucide-react";
import { api, ApiError } from "../../lib/api";
import type { DataSource, SqlTableInfo, SqlTablePreviewResponse, SqlTestResponse } from "../../types/api";
import { Badge } from "../ui/Badge";

const TX_FIELDS = [
  { key: "transaction_date", label: "Transaction Date *", required: true },
  { key: "type", label: "Type (revenue/expense) *", required: true },
  { key: "description", label: "Description *", required: true },
  { key: "amount", label: "Amount *", required: true },
  { key: "currency", label: "Currency" },
  { key: "category", label: "Category" },
  { key: "department", label: "Department" },
  { key: "customer", label: "Customer" },
  { key: "vendor", label: "Vendor" },
  { key: "payment_status", label: "Payment Status" },
  { key: "outstanding_amount", label: "Outstanding Amount" },
  { key: "operating_classification", label: "Operating Classification" },
  { key: "reference_number", label: "Reference Number" },
  { key: "source_row_id", label: "Source Row ID / PK" },
];

export const SqlConnectorWizard: React.FC<{
  defaultCurrency: string;
  onComplete: () => void;
  onCancel: () => void;
}> = ({ defaultCurrency, onComplete, onCancel }) => {
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [name, setName] = useState("");
  const [sourceType, setSourceType] = useState<"postgresql" | "mysql">("postgresql");
  const [host, setHost] = useState("localhost");
  const [port, setPort] = useState(5432);
  const [database, setDatabase] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [sslMode, setSslMode] = useState("prefer");

  const [testRes, setTestRes] = useState<SqlTestResponse | null>(null);
  const [savedSource, setSavedSource] = useState<DataSource | null>(null);
  const [tables, setTables] = useState<SqlTableInfo[]>([]);
  const [selectedTableKey, setSelectedTableKey] = useState("");
  const [preview, setPreview] = useState<SqlTablePreviewResponse | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [cursorCol, setCursorCol] = useState("");
  const [syncCurrency, setSyncCurrency] = useState(defaultCurrency);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const payload = {
    name,
    source_type: sourceType,
    host,
    port: Number(port),
    database,
    username,
    password,
    ssl_mode: sslMode,
  };

  const handleTest = async () => {
    setBusy(true);
    setError(null);
    setTestRes(null);
    try {
      const res = await api.testSqlConnection(payload);
      setTestRes(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Connection test failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveAndDiscover = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const created = await api.createSqlSource(payload);
      setSavedSource(created);
      const disc = await api.discoverSqlSchemas(created.id);
      setTables(disc.tables);
      setStep(2);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to save connection or discover schemas.");
    } finally {
      setBusy(false);
    }
  };

  const handleInspectTable = async (key: string) => {
    if (!savedSource || !key) return;
    setSelectedTableKey(key);
    const [schema_name, table_name] = key.split(".");
    setBusy(true);
    setError(null);
    try {
      const res = await api.previewSqlTable(savedSource.id, { schema_name, table_name, limit: 15 });
      setPreview(res);
      setMapping(res.suggested_mapping || {});
      setCursorCol(res.suggested_cursor_columns[0] || "");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to inspect selected table.");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveMappingAndSync = async () => {
    if (!savedSource || !preview) return;
    setBusy(true);
    setError(null);
    try {
      await api.saveSqlMapping(savedSource.id, {
        schema_name: preview.schema_name,
        table_name: preview.table_name,
        target_entity: "transactions",
        column_mapping: mapping,
        sync_cursor_column: cursorCol || null,
        default_currency: syncCurrency,
      });
      await api.triggerSqlSync(savedSource.id);
      setStep(3);
      onComplete();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to save mapping or run initial sync.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5 text-xs">
      <div className="flex items-start gap-2.5 rounded-lg border border-blue-200 bg-blue-50 p-3 text-blue-900">
        <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-blue-600" />
        <div>
          <strong>Read-Only Security Guarantee:</strong> External SQL connections enforce read-only sessions,
          encrypt credentials at rest (Fernet), allow only catalog-verified table/column identifiers, and never
          execute DDL/DML or arbitrary SQL statements.
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-rose-700">{error}</div>
      )}

      {step === 1 && (
        <form onSubmit={handleSaveAndDiscover} className="space-y-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="block font-semibold text-slate-700">Connector Name</label>
              <input
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. ERP Read Replica (PostgreSQL)"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
              />
            </div>
            <div>
              <label className="block font-semibold text-slate-700">Database Engine</label>
              <select
                value={sourceType}
                onChange={(e) => {
                  const t = e.target.value as "postgresql" | "mysql";
                  setSourceType(t);
                  setPort(t === "postgresql" ? 5432 : 3306);
                }}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
              >
                <option value="postgresql">PostgreSQL (Read-Only)</option>
                <option value="mysql">MySQL (Read-Only)</option>
              </select>
            </div>
            <div>
              <label className="block font-semibold text-slate-700">Host</label>
              <input
                required
                value={host}
                onChange={(e) => setHost(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
              />
            </div>
            <div>
              <label className="block font-semibold text-slate-700">Port</label>
              <input
                required
                type="number"
                value={port}
                onChange={(e) => setPort(Number(e.target.value))}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
              />
            </div>
            <div>
              <label className="block font-semibold text-slate-700">Database Name</label>
              <input
                required
                value={database}
                onChange={(e) => setDatabase(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
              />
            </div>
            <div>
              <label className="block font-semibold text-slate-700">SSL Mode</label>
              <select
                value={sslMode}
                onChange={(e) => setSslMode(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
              >
                <option value="prefer">prefer</option>
                <option value="require">require</option>
                <option value="disable">disable</option>
              </select>
            </div>
            <div>
              <label className="block font-semibold text-slate-700">Read-Only Username</label>
              <input
                required
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
              />
            </div>
            <div>
              <label className="block font-semibold text-slate-700">Password (encrypted at rest)</label>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
              />
            </div>
          </div>

          {testRes && (
            <div
              className={`rounded-lg border p-3 ${
                testRes.ok
                  ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                  : "border-rose-200 bg-rose-50 text-rose-800"
              }`}
            >
              <div className="flex items-center gap-2 font-semibold">
                <Badge variant={testRes.ok ? "success" : "danger"}>{testRes.ok ? "VALIDATED" : "FAILED"}</Badge>
                <span>{testRes.message}</span>
              </div>
              {testRes.server_version && (
                <div className="mt-1 font-mono text-[11px] opacity-80">
                  Engine: {testRes.server_version} · Read-only verified: {String(testRes.read_only_verified)}
                </div>
              )}
            </div>
          )}

          <div className="flex flex-wrap justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onCancel}
              className="rounded-lg border border-slate-300 px-4 py-2 font-semibold text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={busy || !host || !database || !username}
              onClick={handleTest}
              className="rounded-lg border border-blue-300 bg-blue-50 px-4 py-2 font-semibold text-blue-800 hover:bg-blue-100 disabled:opacity-50"
            >
              {busy ? "Testing..." : "Test Read-Only Connection"}
            </button>
            <button
              type="submit"
              disabled={busy || !name || !database || !username}
              className="inline-flex items-center gap-1.5 rounded-lg bg-navy-900 px-4 py-2 font-semibold text-white hover:bg-navy-800 disabled:opacity-50"
            >
              <Database className="h-3.5 w-3.5" />
              Save & Discover Schemas
            </button>
          </div>
        </form>
      )}

      {step === 2 && savedSource && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="block font-semibold text-slate-700">Select Table or View</label>
              <select
                value={selectedTableKey}
                onChange={(e) => handleInspectTable(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
              >
                <option value="">— Choose discovered table/view —</option>
                {tables.map((t) => {
                  const key = `${t.schema_name}.${t.table_name}`;
                  return (
                    <option key={key} value={key}>
                      {key} ({t.table_type})
                    </option>
                  );
                })}
              </select>
            </div>
            <div>
              <label className="block font-semibold text-slate-700">Incremental Cursor (optional)</label>
              <select
                value={cursorCol}
                onChange={(e) => setCursorCol(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
              >
                <option value="">Full controlled sync (no cursor)</option>
                {(preview?.columns || []).map((c) => (
                  <option key={c.name} value={c.name}>
                    {c.name} ({c.data_type})
                  </option>
                ))}
              </select>
            </div>
          </div>

          {preview && (
            <>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {TX_FIELDS.map((f) => (
                  <div key={f.key} className="rounded border border-slate-200 p-2">
                    <label className="block font-medium text-slate-700">{f.label}</label>
                    <select
                      value={mapping[f.key] || ""}
                      onChange={(e) => setMapping({ ...mapping, [f.key]: e.target.value })}
                      className="mt-1 w-full rounded border border-slate-300 px-2 py-1"
                    >
                      <option value="">— Not mapped —</option>
                      {preview.columns.map((c) => (
                        <option key={c.name} value={c.name}>
                          {c.name} ({c.data_type})
                        </option>
                      ))}
                    </select>
                  </div>
                ))}
              </div>

              <div className="flex items-center justify-between pt-2">
                <div className="flex items-center gap-2">
                  <span className="font-semibold text-slate-600">Default Currency:</span>
                  <select
                    value={syncCurrency}
                    onChange={(e) => setSyncCurrency(e.target.value)}
                    className="rounded border border-slate-300 px-2 py-1 font-mono"
                  >
                    {["EGP", "USD", "EUR", "GBP", "SAR", "AED"].map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                </div>
                <button
                  type="button"
                  disabled={busy}
                  onClick={handleSaveMappingAndSync}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-2 font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                >
                  <Play className="h-3.5 w-3.5" />
                  {busy ? "Syncing..." : "Save Mapping & Run Sync"}
                </button>
              </div>
            </>
          )}
        </div>
      )}

      {step === 3 && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-6 text-center space-y-3">
          <CheckCircle2 className="mx-auto h-9 w-9 text-emerald-600" />
          <div className="text-base font-bold text-slate-900">SQL Connector Configured & Synced</div>
          <button
            type="button"
            onClick={onCancel}
            className="rounded-lg bg-navy-900 px-4 py-2 font-semibold text-white"
          >
            Close
          </button>
        </div>
      )}
    </div>
  );
};
