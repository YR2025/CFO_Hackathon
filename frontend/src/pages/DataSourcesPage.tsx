import React, { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Database, Download, FileSpreadsheet, Play, RefreshCw, RotateCcw, Trash2, Upload } from "lucide-react";
import { FileImportWizard } from "../components/imports/FileImportWizard";
import { SqlConnectorWizard } from "../components/imports/SqlConnectorWizard";
import { PageHeader } from "../components/layout/PageHeader";
import { Badge } from "../components/ui/Badge";
import { ConfirmDialog, Drawer } from "../components/ui/Overlays";
import { EmptyState, ErrorState, LoadingSkeleton } from "../components/ui/States";
import { useApp } from "../context/AppContext";
import { api, ApiError } from "../lib/api";
import { formatDateTime } from "../lib/format";
import { tr } from "../lib/i18n";
import type { DataSource, ImportErrorItem, ImportJob } from "../types/api";

export const DataSourcesPage: React.FC = () => {
  const { activeCompany, currency, dataVersion, bumpDataVersion, language } = useApp();

  const [sources, setSources] = useState<DataSource[]>([]);
  const [jobs, setJobs] = useState<ImportJob[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [showFileWizard, setShowFileWizard] = useState(false);
  const [showSqlWizard, setShowSqlWizard] = useState(false);

  const [selectedJob, setSelectedJob] = useState<ImportJob | null>(null);
  const [jobErrors, setJobErrors] = useState<ImportErrorItem[]>([]);
  const [jobErrorsLoading, setJobErrorsLoading] = useState(false);

  const [deleteTarget, setDeleteTarget] = useState<DataSource | null>(null);
  const [rollbackTarget, setRollbackTarget] = useState<ImportJob | null>(null);
  const [actionBusyId, setActionBusyId] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    if (!activeCompany) return;
    setLoading(true);
    setError(null);
    try {
      const [s, j] = await Promise.all([api.listDataSources(), api.listImportJobs()]);
      setSources(s);
      setJobs(j);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load data sources.");
    } finally {
      setLoading(false);
    }
  }, [activeCompany]);

  useEffect(() => {
    loadAll();
  }, [loadAll, dataVersion]);

  const inspectErrors = async (job: ImportJob) => {
    setSelectedJob(job);
    setJobErrorsLoading(true);
    try {
      const errs = await api.listImportJobErrors(job.id);
      setJobErrors(errs);
    } catch {
      setJobErrors([]);
    } finally {
      setJobErrorsLoading(false);
    }
  };

  const handleSqlSync = async (source: DataSource) => {
    setActionBusyId(source.id);
    setFeedback(null);
    setError(null);
    try {
      const res = await api.triggerSqlSync(source.id);
      setFeedback(
        `Synced '${source.name}': ${res.rows_imported} rows imported, ${res.rows_rejected} rejected.`
      );
      bumpDataVersion();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "SQL sync failed.");
    } finally {
      setActionBusyId(null);
    }
  };

  const handleDeleteSource = async () => {
    if (!deleteTarget) return;
    setActionBusyId(deleteTarget.id);
    try {
      await api.deleteDataSource(deleteTarget.id);
      setDeleteTarget(null);
      bumpDataVersion();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to delete data source.");
    } finally {
      setActionBusyId(null);
    }
  };

  const handleRollbackJob = async () => {
    if (!rollbackTarget) return;
    setActionBusyId(rollbackTarget.id);
    setFeedback(null);
    setError(null);
    try {
      const res = await api.rollbackImportJob(rollbackTarget.id, false);
      setRollbackTarget(null);
      setFeedback(
        `Rolled back batch (${res.dataset_type}): ${res.deleted_records} record(s) removed safely.`
      );
      bumpDataVersion();
    } catch (err) {
      setRollbackTarget(null);
      setError(err instanceof ApiError ? err.detail : "Safe rollback blocked or failed.");
    } finally {
      setActionBusyId(null);
    }
  };

  return (
    <div>
      <PageHeader
        title="Data Sources & Ingestion"
        subtitle="Import Excel/CSV files or connect read-only PostgreSQL & MySQL databases with row-level audit logs."
        actions={
          <>
            <button
              type="button"
              onClick={() => setShowFileWizard(true)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-blue-700"
            >
              <Upload className="h-3.5 w-3.5" />
              {tr(language, "Upload Excel / CSV", "رفع ملف Excel / CSV")}
            </button>
            <button
              type="button"
              onClick={() => setShowSqlWizard(true)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-navy-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-navy-800"
            >
              <Database className="h-3.5 w-3.5" />
              {tr(language, "Connect PostgreSQL / MySQL", "ربط قاعدة بيانات PostgreSQL / MySQL")}
            </button>
          </>
        }
      />

      {feedback && (
        <div className="mb-4 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-medium text-emerald-900">
          {feedback}
        </div>
      )}

      {loading ? (
        <LoadingSkeleton rows={5} />
      ) : error ? (
        <ErrorState message={error} onRetry={loadAll} />
      ) : (
        <div className="space-y-6">
          {/* Configured Data Sources */}
          <div className="rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden">
            <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">
                  {tr(language, "Connected Data Sources", "مصادر البيانات المتصلة")} ({sources.length})
                </h2>
                <p className="text-xs text-slate-500">
                  {tr(
                    language,
                    "Credentials are encrypted at rest and never exposed in API responses or logs.",
                    "بيانات الاعتماد مشفرة بالكامل ولا تظهر أبداً في استجابات الـ API أو السجلات."
                  )}
                </p>
              </div>
              <button
                type="button"
                onClick={loadAll}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                {tr(language, "Refresh", "تحديث")}
              </button>
            </div>

            {sources.length === 0 ? (
              <div className="p-6">
                <EmptyState
                  title="No data sources configured yet"
                  description="Upload a CSV/Excel workbook or connect a read-only PostgreSQL/MySQL source to begin ingesting financial records."
                  action={
                    <div className="flex flex-wrap justify-center gap-2">
                      <button
                        type="button"
                        onClick={() => setShowFileWizard(true)}
                        className="rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700"
                      >
                        Upload Excel / CSV
                      </button>
                      <button
                        type="button"
                        onClick={() => setShowSqlWizard(true)}
                        className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                      >
                        Connect SQL Database
                      </button>
                    </div>
                  }
                />
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50 text-slate-500">
                      <th className="px-5 py-3 font-semibold">Source Name</th>
                      <th className="px-4 py-3 font-semibold">Type</th>
                      <th className="px-4 py-3 font-semibold">Status</th>
                      <th className="px-4 py-3 font-semibold">Last Successful Sync</th>
                      <th className="px-4 py-3 text-right font-semibold">Imported</th>
                      <th className="px-4 py-3 text-right font-semibold">Rejected</th>
                      <th className="px-5 py-3 text-right font-semibold">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {sources.map((src) => (
                      <tr key={src.id} className="hover:bg-slate-50">
                        <td className="px-5 py-3.5">
                          <div className="flex items-center gap-2 font-semibold text-slate-900">
                            {src.source_type === "excel" || src.source_type === "csv" ? (
                              <FileSpreadsheet className="h-4 w-4 text-emerald-600" />
                            ) : (
                              <Database className="h-4 w-4 text-blue-600" />
                            )}
                            {src.name}
                          </div>
                          {src.safe_config && (
                            <div className="mt-0.5 font-mono text-[11px] text-slate-500">
                              {String(src.safe_config.host || "")}:{String(src.safe_config.port || "")}/
                              {String(src.safe_config.database || "")} (read-only)
                            </div>
                          )}
                          {src.last_error_message && (
                            <div className="mt-0.5 text-[11px] text-rose-600">{src.last_error_message}</div>
                          )}
                        </td>
                        <td className="px-4 py-3.5 uppercase font-mono text-slate-600">{src.source_type}</td>
                        <td className="px-4 py-3.5">
                          <Badge
                            variant={
                              src.status === "active"
                                ? "success"
                                : src.status === "error"
                                  ? "danger"
                                  : "neutral"
                            }
                          >
                            {src.status}
                          </Badge>
                        </td>
                        <td className="px-4 py-3.5 text-slate-600">{formatDateTime(src.last_synced_at)}</td>
                        <td className="px-4 py-3.5 text-right font-semibold tabular-nums text-emerald-700">
                          {src.total_rows_imported.toLocaleString()}
                        </td>
                        <td className="px-4 py-3.5 text-right font-semibold tabular-nums text-rose-600">
                          {src.total_rows_rejected.toLocaleString()}
                        </td>
                        <td className="px-5 py-3.5 text-right">
                          <div className="inline-flex items-center gap-2">
                            {(src.source_type === "postgresql" || src.source_type === "mysql") && (
                              <button
                                type="button"
                                disabled={actionBusyId === src.id}
                                onClick={() => handleSqlSync(src)}
                                className="inline-flex items-center gap-1 rounded-lg border border-blue-200 bg-blue-50 px-2.5 py-1 text-[11px] font-semibold text-blue-700 hover:bg-blue-100 disabled:opacity-50"
                              >
                                <Play className="h-3 w-3" />
                                Sync Now
                              </button>
                            )}
                            <button
                              type="button"
                              onClick={() => setDeleteTarget(src)}
                              aria-label={`Delete ${src.name}`}
                              className="rounded-lg p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                            >
                              <Trash2 className="h-4 w-4" />
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Sync & Import History */}
          <div className="rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden">
            <div className="border-b border-slate-200 px-5 py-4">
              <h2 className="text-sm font-semibold text-slate-900">Import & Sync History</h2>
              <p className="text-xs text-slate-500">
                Complete audit trail of file imports and SQL sync jobs. Click any job to inspect rejected rows.
              </p>
            </div>
            {jobs.length === 0 ? (
              <p className="py-10 text-center text-xs text-slate-400">No import jobs recorded yet.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50 text-slate-500">
                      <th className="px-5 py-3 font-semibold">Timestamp</th>
                      <th className="px-4 py-3 font-semibold">Source / File</th>
                      <th className="px-4 py-3 font-semibold">Entity</th>
                      <th className="px-4 py-3 font-semibold">Status</th>
                      <th className="px-4 py-3 text-right font-semibold">Total</th>
                      <th className="px-4 py-3 text-right font-semibold">Imported</th>
                      <th className="px-4 py-3 text-right font-semibold">Duplicates</th>
                      <th className="px-4 py-3 text-right font-semibold">Errors</th>
                      <th className="px-5 py-3 text-right font-semibold">Audit</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 tabular-nums">
                    {jobs.map((job) => (
                      <tr key={job.id} className="hover:bg-slate-50">
                        <td className="px-5 py-3 text-slate-600 whitespace-nowrap">
                          {formatDateTime(job.completed_at || job.created_at)}
                        </td>
                        <td className="px-4 py-3">
                          <div className="font-medium text-slate-900">
                            {job.data_source_name || "Data Source"}
                          </div>
                          <div className="text-[11px] text-slate-500">
                            {job.original_filename || job.sheet_name || job.job_type}
                          </div>
                        </td>
                        <td className="px-4 py-3 text-slate-600">
                          <div>{job.dataset_type || job.target_entity}</div>
                          <div className="font-mono text-[10px] text-slate-400">{job.target_entity}</div>
                        </td>
                        <td className="px-4 py-3">
                          <Badge
                            variant={
                              job.status === "completed"
                                ? "success"
                                : job.status === "completed_with_errors"
                                  ? "warning"
                                  : job.status === "failed" || job.status === "rolled_back"
                                    ? "danger"
                                    : "neutral"
                            }
                          >
                            {job.status}
                          </Badge>
                        </td>
                        <td className="px-4 py-3 text-right text-slate-700">{job.total_rows}</td>
                        <td className="px-4 py-3 text-right font-semibold text-emerald-700">{job.rows_imported}</td>
                        <td className="px-4 py-3 text-right text-amber-700">{job.duplicate_rows}</td>
                        <td className="px-4 py-3 text-right font-semibold text-rose-600">{job.error_count}</td>
                        <td className="px-5 py-3 text-right">
                          <div className="inline-flex items-center gap-2">
                            <button
                              type="button"
                              onClick={() => inspectErrors(job)}
                              className="text-xs font-semibold text-blue-600 hover:underline"
                            >
                              Inspect
                            </button>
                            {(job.status === "completed" || job.status === "completed_with_errors") &&
                              job.job_type !== "demo_seed" && (
                                <button
                                  type="button"
                                  onClick={() => setRollbackTarget(job)}
                                  className="inline-flex items-center gap-1 rounded border border-rose-200 bg-rose-50 px-2 py-0.5 text-[11px] font-semibold text-rose-700 hover:bg-rose-100"
                                >
                                  <RotateCcw className="h-3 w-3" />
                                  Rollback
                                </button>
                              )}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Drawers */}
      <Drawer
        open={showFileWizard}
        onClose={() => setShowFileWizard(false)}
        title="Flexible Financial Data Import Wizard"
        subtitle="Upload, classify dataset, inspect sheet, map with confidence, transform, validate, reconcile, and import."
        widthClass="max-w-4xl"
      >
        <FileImportWizard
          defaultCurrency={currency}
          existingSources={sources}
          onComplete={bumpDataVersion}
          onCancel={() => setShowFileWizard(false)}
        />
      </Drawer>

      <Drawer
        open={showSqlWizard}
        onClose={() => setShowSqlWizard(false)}
        title="External Read-Only SQL Connector"
        subtitle="Configure PostgreSQL or MySQL read-only ingestion with schema discovery and allowlisted column mapping."
        widthClass="max-w-3xl"
      >
        <SqlConnectorWizard
          defaultCurrency={currency}
          onComplete={bumpDataVersion}
          onCancel={() => setShowSqlWizard(false)}
        />
      </Drawer>

      <Drawer
        open={Boolean(selectedJob)}
        onClose={() => setSelectedJob(null)}
        title="Import Job Audit & Rejected Rows"
        subtitle={selectedJob ? `Job ${selectedJob.id}` : ""}
      >
        {jobErrorsLoading ? (
          <LoadingSkeleton rows={4} />
        ) : jobErrors.length === 0 ? (
          <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-6 text-center text-xs text-emerald-800">
            Zero validation or duplicate errors were recorded for this import job.
          </div>
        ) : (
          <div className="space-y-3 text-xs">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 font-semibold text-rose-800">
                <AlertTriangle className="h-4 w-4" />
                {jobErrors.length} Rejected / Flagged Row Records
              </div>
              {selectedJob && (
                <button
                  type="button"
                  onClick={() => api.downloadJobErrorsCsv(selectedJob.id)}
                  className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-50"
                >
                  <Download className="h-3.5 w-3.5" />
                  Download CSV
                </button>
              )}
            </div>
            {jobErrors.map((err, idx) => (
              <div key={err.id || idx} className="rounded-lg border border-rose-200 bg-rose-50/50 p-3">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-rose-900">
                    Row #{err.row_number} {err.source_row_id ? `(${err.source_row_id})` : ""}
                  </span>
                  <Badge variant={err.severity === "warning" ? "warning" : "danger"}>{err.error_code}</Badge>
                </div>
                <p className="mt-1 text-rose-800">
                  {err.field_name ? <strong>{err.field_name}: </strong> : null}
                  {err.error_message}
                </p>
                {err.suggested_correction && (
                  <p className="mt-0.5 text-[11px] text-slate-600">Suggested: {err.suggested_correction}</p>
                )}
              </div>
            ))}
          </div>
        )}
      </Drawer>

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title="Delete Data Source"
        message={`Remove '${deleteTarget?.name}' and its import job history? Existing ledger transactions remain intact with source_id cleared.`}
        confirmLabel="Delete Source"
        danger
        loading={actionBusyId === deleteTarget?.id}
        onConfirm={handleDeleteSource}
        onCancel={() => setDeleteTarget(null)}
      />

      <ConfirmDialog
        open={Boolean(rollbackTarget)}
        title="Safe Import Batch Rollback"
        message={`Roll back import batch '${rollbackTarget?.original_filename || rollbackTarget?.id}' (${rollbackTarget?.rows_imported || 0} rows)? Any records modified after import or referenced by external entries will be protected automatically.`}
        confirmLabel="Rollback Batch"
        danger
        loading={actionBusyId === rollbackTarget?.id}
        onConfirm={handleRollbackJob}
        onCancel={() => setRollbackTarget(null)}
      />
    </div>
  );
};
