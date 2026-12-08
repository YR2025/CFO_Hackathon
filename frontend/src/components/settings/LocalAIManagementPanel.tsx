import React, { useCallback, useEffect, useState } from "react";
import { Activity, Cpu, HardDrive, Lock, RefreshCw, Server } from "lucide-react";
import { Badge } from "../ui/Badge";
import { ErrorState, LoadingSkeleton } from "../ui/States";
import { api, ApiError } from "../../lib/api";
import type { LocalAIConfigResponse, LocalAIHealthResponse } from "../../types/api";

interface LocalAIManagementPanelProps {
  onConfigSaved: (toastMessage: string) => void;
}

export const LocalAIManagementPanel: React.FC<LocalAIManagementPanelProps> = ({ onConfigSaved }) => {
  const [config, setConfig] = useState<LocalAIConfigResponse | null>(null);
  const [health, setHealth] = useState<LocalAIHealthResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [enabled, setEnabled] = useState(false);
  const [baseUrl, setBaseUrl] = useState("http://127.0.0.1:11434");
  const [modelName, setModelName] = useState("qwen2.5:1.5b");
  const [timeoutSeconds, setTimeoutSeconds] = useState(45);
  const [numCtx, setNumCtx] = useState(2048);
  const [numPredict, setNumPredict] = useState(512);
  const [keepAlive, setKeepAlive] = useState("2m");
  const [maxSampleRows, setMaxSampleRows] = useState(5);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [cfg, hlth] = await Promise.all([api.getLocalAIConfig(), api.getLocalAIHealth()]);
      setConfig(cfg);
      setHealth(hlth);
      setEnabled(cfg.enabled);
      setBaseUrl(cfg.base_url);
      setModelName(cfg.model_name);
      setTimeoutSeconds(cfg.timeout_seconds);
      setNumCtx(cfg.num_ctx);
      setNumPredict(cfg.num_predict);
      setKeepAlive(cfg.keep_alive);
      setMaxSampleRows(cfg.max_sample_rows);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load Local AI configuration.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const updated = await api.updateLocalAIConfig({
        enabled,
        provider: "ollama",
        base_url: baseUrl.trim(),
        model_name: modelName.trim(),
        timeout_seconds: timeoutSeconds,
        num_ctx: numCtx,
        num_predict: numPredict,
        keep_alive: keepAlive.trim(),
        max_sample_rows: maxSampleRows,
      });
      setConfig(updated);
      const hlth = await api.testLocalAIConnection();
      setHealth(hlth);
      onConfigSaved("Local AI runtime settings saved.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to update Local AI configuration.");
    } finally {
      setSaving(false);
    }
  };

  const handleTest = async () => {
    setTesting(true);
    setError(null);
    try {
      const hlth = await api.testLocalAIConnection();
      setHealth(hlth);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Connection test failed.");
    } finally {
      setTesting(false);
    }
  };

  if (loading) return <LoadingSkeleton rows={5} />;
  if (!config) return <ErrorState message={error || "Unable to load Local AI settings."} onRetry={loadAll} />;

  const statusBadgeVariant =
    health?.status === "ready"
      ? "success"
      : health?.status === "disabled"
      ? "neutral"
      : health?.status === "model_missing"
      ? "warning"
      : "danger";

  return (
    <div className="space-y-6 text-xs">
      {error && <ErrorState message={error} onRetry={loadAll} />}

      {/* Local Privacy & Health Banner */}
      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <Lock className="h-4 w-4 text-emerald-700" />
              <h2 className="text-sm font-semibold text-slate-900">Local-First AI Data Preparation (Ollama)</h2>
              <Badge variant="success">MODE: {config.deployment_mode.toUpperCase()} · ZERO CLOUD APIS</Badge>
              {health && <Badge variant={statusBadgeVariant}>STATUS: {health.status.toUpperCase()}</Badge>}
            </div>
            <p className="mt-1 text-slate-600">
              Optional local LLM assistance for ambiguous headers, dataset classification, error explanations, and import summaries. Full files are never sent to the model; deterministic validation always remains the final authority.
            </p>
          </div>
          <button
            type="button"
            disabled={testing}
            onClick={handleTest}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${testing ? "animate-spin" : ""}`} />
            Test Ollama Connection
          </button>
        </div>

        {health && (
          <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 font-medium text-slate-800">
                <Activity className="h-3.5 w-3.5 text-slate-600" />
                <span>{health.message}</span>
              </div>
              {health.latency_ms !== null && (
                <span className="font-mono text-[11px] text-slate-500">{health.latency_ms} ms</span>
              )}
            </div>
            {health.installed_models.length > 0 && (
              <div className="mt-2 flex flex-wrap gap-1.5">
                <span className="text-[11px] font-semibold text-slate-500">Installed models:</span>
                {health.installed_models.map((m) => (
                  <button
                    key={m.name}
                    type="button"
                    onClick={() => setModelName(m.name)}
                    className="rounded bg-white px-2 py-0.5 font-mono text-[11px] text-slate-700 border border-slate-200 hover:border-blue-400"
                  >
                    {m.name}
                    {m.parameter_size ? ` (${m.parameter_size})` : ""}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Configuration Form + Hardware Profiles */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <form onSubmit={handleSave} className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm lg:col-span-2">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-900">Runtime & Memory-Aware Configuration</h3>
            <label className="inline-flex items-center gap-2 font-semibold text-slate-800">
              <input
                type="checkbox"
                checked={enabled}
                onChange={(e) => setEnabled(e.target.checked)}
                className="h-4 w-4 rounded border-slate-300"
              />
              Enable Local AI Assistance
            </label>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="block font-semibold text-slate-700">Local Ollama URL (localhost / Docker / LAN only)</label>
              <input
                required
                value={baseUrl}
                onChange={(e) => setBaseUrl(e.target.value)}
                placeholder="http://127.0.0.1:11434"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono"
              />
            </div>
            <div>
              <label className="block font-semibold text-slate-700">Configured Model Name</label>
              <input
                required
                value={modelName}
                onChange={(e) => setModelName(e.target.value)}
                placeholder="qwen2.5:1.5b"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono"
              />
            </div>
            <div>
              <label className="block font-semibold text-slate-700">Request Timeout (seconds)</label>
              <input
                type="number"
                min={5}
                max={180}
                value={timeoutSeconds}
                onChange={(e) => setTimeoutSeconds(Number(e.target.value))}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono"
              />
            </div>
            <div>
              <label className="block font-semibold text-slate-700">Idle Unload (`keep_alive`)</label>
              <input
                value={keepAlive}
                onChange={(e) => setKeepAlive(e.target.value)}
                placeholder="2m"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono"
              />
            </div>
            <div>
              <label className="block font-semibold text-slate-700">Context Window (`num_ctx`)</label>
              <input
                type="number"
                min={512}
                max={8192}
                step={256}
                value={numCtx}
                onChange={(e) => setNumCtx(Number(e.target.value))}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono"
              />
            </div>
            <div>
              <label className="block font-semibold text-slate-700">Max Output Tokens (`num_predict`)</label>
              <input
                type="number"
                min={64}
                max={2048}
                step={64}
                value={numPredict}
                onChange={(e) => setNumPredict(Number(e.target.value))}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono"
              />
            </div>
            <div>
              <label className="block font-semibold text-slate-700">Sample Rows Sent to LLM (max 10)</label>
              <input
                type="number"
                min={1}
                max={10}
                value={maxSampleRows}
                onChange={(e) => setMaxSampleRows(Number(e.target.value))}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 font-mono"
              />
            </div>
            <div className="flex items-end">
              <div className="w-full rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-[11px] text-slate-600">
                Max concurrent AI requests: <strong>{config.max_concurrency}</strong> (enforced server-side for RAM safety).
              </div>
            </div>
          </div>

          <button
            type="submit"
            disabled={saving}
            className="rounded-lg bg-navy-900 px-4 py-2 font-semibold text-white hover:bg-navy-800 disabled:opacity-50"
          >
            {saving ? "Saving..." : "Save Local AI Configuration"}
          </button>
        </form>

        {/* Recommended Hardware Profiles */}
        <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center gap-2">
            <Cpu className="h-4 w-4 text-navy-900" />
            <h3 className="text-sm font-semibold text-slate-900">Hardware Presets</h3>
          </div>
          <div className="space-y-2.5">
            {config.recommended_profiles.map((p) => (
              <div key={p.name} className="rounded-lg border border-slate-200 p-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-slate-900">{p.name}</span>
                  <button
                    type="button"
                    onClick={() => {
                      setModelName(p.recommended_model);
                      setNumCtx(p.num_ctx);
                      setNumPredict(p.num_predict);
                    }}
                    className="rounded bg-blue-50 px-2 py-0.5 text-[11px] font-semibold text-blue-700 hover:bg-blue-100"
                  >
                    Use Preset
                  </button>
                </div>
                <div className="mt-1 font-mono text-[11px] text-slate-700">Model: {p.recommended_model}</div>
                <div className="mt-0.5 text-[11px] text-slate-500">{p.target_hardware} · {p.estimated_ram_gb}</div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Provisioning & Air-Gapped Offline Instructions */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center gap-2">
            <Server className="h-4 w-4 text-slate-700" />
            <h3 className="text-sm font-semibold text-slate-900">Local Model Provisioning</h3>
          </div>
          <ol className="mt-3 list-decimal space-y-1.5 pl-4 text-slate-600">
            {config.provisioning_instructions.map((step, i) => (
              <li key={i}>{step}</li>
            ))}
          </ol>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center gap-2">
            <HardDrive className="h-4 w-4 text-slate-700" />
            <h3 className="text-sm font-semibold text-slate-900">Air-Gapped / Offline Model Import</h3>
          </div>
          <ol className="mt-3 list-decimal space-y-1.5 pl-4 text-slate-600">
            {config.offline_import_instructions.map((step, i) => (
              <li key={i}>{step}</li>
            ))}
          </ol>
        </div>
      </div>
    </div>
  );
};
