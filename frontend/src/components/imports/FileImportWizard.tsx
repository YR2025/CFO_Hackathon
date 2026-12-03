import React, { useState } from "react";
import { AlertTriangle, CheckCircle2, FileSpreadsheet, Upload } from "lucide-react";
import { api, ApiError } from "../../lib/api";
import type { FilePreviewResponse, FileUploadResponse, ImportConfirmResponse } from "../../types/api";
import { Badge } from "../ui/Badge";
import { ConfirmDialog } from "../ui/Overlays";

export const FileImportWizard: React.FC<{
  defaultCurrency: string;
  onComplete: () => void;
  onCancel: () => void;
}> = ({ defaultCurrency, onComplete, onCancel }) => {
  const [step, setStep] = useState<1 | 2 | 3 | 4>(1);
  const [sourceName, setSourceName] = useState("");
  const [targetEntity, setTargetEntity] = useState<"transactions" | "cash_flow_entries">("transactions");
  const [file, setFile] = useState<File | null>(null);
  const [uploadRes, setUploadRes] = useState<FileUploadResponse | null>(null);
  const [selectedSheet, setSelectedSheet] = useState<string | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [importCurrency, setImportCurrency] = useState(defaultCurrency);
  const [previewRes, setPreviewRes] = useState<FilePreviewResponse | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [result, setResult] = useState<ImportConfirmResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.uploadImportFile(file, sourceName, targetEntity);
      setUploadRes(res);
      setSelectedSheet(res.selected_sheet);
      setMapping(res.suggested_mapping || {});
      setStep(2);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "File upload failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleSheetChange = async (sheet: string) => {
    if (!uploadRes) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.inspectImportSheet(uploadRes.import_job_id, {
        sheet_name: sheet,
        target_entity: targetEntity,
      });
      setUploadRes(res);
      setSelectedSheet(res.selected_sheet);
      setMapping(res.suggested_mapping || {});
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to inspect selected sheet.");
    } finally {
      setBusy(false);
    }
  };

  const handlePreview = async () => {
    if (!uploadRes) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.previewFileImport(uploadRes.import_job_id, {
        sheet_name: selectedSheet,
        target_entity: targetEntity,
        column_mapping: mapping,
        default_currency: importCurrency,
      });
      setPreviewRes(res);
      setStep(3);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Validation preview failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmImport = async () => {
    if (!uploadRes) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.confirmFileImport(uploadRes.import_job_id, {
        confirm: true,
        sheet_name: selectedSheet,
        target_entity: targetEntity,
        column_mapping: mapping,
        default_currency: importCurrency,
      });
      setResult(res);
      setConfirmOpen(false);
      setStep(4);
      onComplete();
    } catch (err) {
      setConfirmOpen(false);
      setError(err instanceof ApiError ? err.detail : "Import confirmation failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5 text-xs">
      {/* Stepper */}
      <div className="flex items-center gap-2 border-b border-slate-200 pb-3">
        {[
          { n: 1, label: "1. Upload File" },
          { n: 2, label: "2. Sheet & Mapping" },
          { n: 3, label: "3. Validate & Preview" },
          { n: 4, label: "4. Complete" },
        ].map((s) => (
          <div
            key={s.n}
            className={`rounded-full px-3 py-1 font-semibold ${
              step === s.n
                ? "bg-blue-600 text-white"
                : step > s.n
                  ? "bg-emerald-50 text-emerald-700"
                  : "bg-slate-100 text-slate-500"
            }`}
          >
            {s.label}
          </div>
        ))}
      </div>

      {error && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-rose-700">{error}</div>
      )}

      {/* Step 1: Upload */}
      {step === 1 && (
        <form onSubmit={handleUpload} className="space-y-4">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="block font-semibold text-slate-700">Data Source Label</label>
              <input
                type="text"
                value={sourceName}
                onChange={(e) => setSourceName(e.target.value)}
                placeholder="e.g. Q4 General Ledger Export"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label className="block font-semibold text-slate-700">Target Ledger Entity</label>
              <select
                value={targetEntity}
                onChange={(e) => setTargetEntity(e.target.value as "transactions" | "cash_flow_entries")}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              >
                <option value="transactions">Transactions (Revenue / Expenses / Adjustments)</option>
                <option value="cash_flow_entries">Cash Flow Entries (Actual Cash Inflows / Outflows)</option>
              </select>
            </div>
          </div>

          <div className="rounded-xl border-2 border-dashed border-slate-300 bg-slate-50 p-6 text-center">
            <FileSpreadsheet className="mx-auto h-8 w-8 text-slate-400" />
            <p className="mt-2 font-semibold text-slate-800">Select Excel (.xlsx, .xls) or CSV (.csv) file</p>
            <p className="mt-1 text-[11px] text-slate-500">
              SmartLedger inspects headers, validates every row with Decimal precision, detects duplicates, and
              requires explicit confirmation before importing.
            </p>
            <input
              type="file"
              accept=".xlsx,.xls,.csv"
              onChange={(e) => setFile(e.target.files?.[0] || null)}
              className="mt-4 block w-full text-xs text-slate-600 file:mr-3 file:rounded-lg file:border-0 file:bg-navy-900 file:px-3.5 file:py-2 file:text-xs file:font-semibold file:text-white hover:file:bg-navy-800"
            />
          </div>

          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={onCancel}
              className="rounded-lg border border-slate-300 px-4 py-2 font-semibold text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={!file || busy}
              className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-4 py-2 font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
            >
              <Upload className="h-3.5 w-3.5" />
              {busy ? "Inspecting..." : "Upload & Inspect"}
            </button>
          </div>
        </form>
      )}

      {/* Step 2: Sheet Selection & Column Mapping */}
      {step === 2 && uploadRes && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg bg-slate-50 p-3 border border-slate-200">
            <div>
              <span className="font-semibold text-slate-900">{uploadRes.original_filename}</span>
              <span className="ml-2 text-slate-500">
                {uploadRes.total_rows_detected} rows · {uploadRes.columns.length} columns detected
              </span>
            </div>
            <div className="flex items-center gap-2">
              {uploadRes.sheets.length > 0 && (
                <div className="flex items-center gap-1.5">
                  <label className="font-semibold text-slate-600">Sheet:</label>
                  <select
                    value={selectedSheet || ""}
                    onChange={(e) => handleSheetChange(e.target.value)}
                    className="rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                  >
                    {uploadRes.sheets.map((sh) => (
                      <option key={sh} value={sh}>
                        {sh}
                      </option>
                    ))}
                  </select>
                </div>
              )}
              <div className="flex items-center gap-1.5">
                <label className="font-semibold text-slate-600">Default Currency:</label>
                <select
                  value={importCurrency}
                  onChange={(e) => setImportCurrency(e.target.value)}
                  className="rounded border border-slate-300 bg-white px-2 py-1 font-mono text-xs"
                >
                  {["EGP", "USD", "EUR", "GBP", "SAR", "AED"].map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
            {uploadRes.target_fields.map((field) => (
              <div key={field.key} className="rounded-lg border border-slate-200 p-2.5">
                <label className="flex items-center justify-between font-medium text-slate-800">
                  <span>{field.label}</span>
                  {field.required && <Badge variant="danger">Required</Badge>}
                </label>
                <select
                  value={mapping[field.key] || ""}
                  onChange={(e) => setMapping({ ...mapping, [field.key]: e.target.value })}
                  className="mt-1.5 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                >
                  <option value="">— Not mapped —</option>
                  {uploadRes.columns.map((col) => (
                    <option key={col} value={col}>
                      {col}
                    </option>
                  ))}
                </select>
              </div>
            ))}
          </div>

          <div className="flex justify-between pt-2">
            <button
              type="button"
              onClick={() => setStep(1)}
              className="rounded-lg border border-slate-300 px-4 py-2 font-semibold text-slate-700 hover:bg-slate-50"
            >
              Back
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={handlePreview}
              className="rounded-lg bg-blue-600 px-4 py-2 font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
            >
              {busy ? "Validating..." : "Validate & Preview Rows"}
            </button>
          </div>
        </div>
      )}

      {/* Step 3: Validation Summary & Preview */}
      {step === 3 && previewRes && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
              <div className="text-[11px] text-slate-500">Total Rows</div>
              <div className="mt-1 text-lg font-bold tabular-nums text-slate-900">{previewRes.total_rows}</div>
            </div>
            <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3">
              <div className="text-[11px] text-emerald-700">Valid (Ready)</div>
              <div className="mt-1 text-lg font-bold tabular-nums text-emerald-800">{previewRes.valid_rows}</div>
            </div>
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-3">
              <div className="text-[11px] text-amber-800">Duplicates (Skipped)</div>
              <div className="mt-1 text-lg font-bold tabular-nums text-amber-900">{previewRes.duplicate_rows}</div>
            </div>
            <div className="rounded-lg border border-rose-200 bg-rose-50 p-3">
              <div className="text-[11px] text-rose-700">Invalid (Rejected)</div>
              <div className="mt-1 text-lg font-bold tabular-nums text-rose-800">{previewRes.invalid_rows}</div>
            </div>
          </div>

          {previewRes.errors.length > 0 && (
            <div className="rounded-lg border border-rose-200 bg-rose-50/70 p-3">
              <div className="mb-2 flex items-center gap-1.5 font-semibold text-rose-900">
                <AlertTriangle className="h-4 w-4" />
                Validation & Duplicate Findings ({previewRes.errors.length})
              </div>
              <div className="max-h-40 space-y-1 overflow-y-auto text-[11px] text-rose-800">
                {previewRes.errors.slice(0, 30).map((e, idx) => (
                  <div key={idx}>
                    Row {e.row_number} [{e.error_code}] {e.field_name ? `(${e.field_name}): ` : ": "}
                    {e.error_message}
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="overflow-x-auto rounded-lg border border-slate-200">
            <table className="w-full text-left text-[11px]">
              <thead className="bg-slate-50 text-slate-500">
                <tr>
                  <th className="px-3 py-2 font-semibold">Row</th>
                  <th className="px-3 py-2 font-semibold">Status</th>
                  <th className="px-3 py-2 font-semibold">Date</th>
                  <th className="px-3 py-2 font-semibold">Type / Dir</th>
                  <th className="px-3 py-2 font-semibold">Description</th>
                  <th className="px-3 py-2 text-right font-semibold">Amount</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {previewRes.preview_rows.slice(0, 20).map((r) => (
                  <tr key={r.row_number}>
                    <td className="px-3 py-2 font-mono">{r.row_number}</td>
                    <td className="px-3 py-2">
                      <Badge
                        variant={
                          r.status === "valid" ? "success" : r.status === "duplicate" ? "warning" : "danger"
                        }
                      >
                        {r.status}
                      </Badge>
                    </td>
                    <td className="px-3 py-2">
                      {String(r.normalized?.transaction_date || r.normalized?.entry_date || "—")}
                    </td>
                    <td className="px-3 py-2">
                      {String(r.normalized?.type || r.normalized?.direction || "—")}
                    </td>
                    <td className="px-3 py-2 max-w-[200px] truncate">
                      {String(r.normalized?.description || r.errors[0]?.error_message || "—")}
                    </td>
                    <td className="px-3 py-2 text-right font-mono">
                      {r.normalized ? `${r.normalized.currency} ${r.normalized.amount}` : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="flex justify-between pt-2">
            <button
              type="button"
              onClick={() => setStep(2)}
              className="rounded-lg border border-slate-300 px-4 py-2 font-semibold text-slate-700 hover:bg-slate-50"
            >
              Adjust Mapping
            </button>
            <button
              type="button"
              disabled={!previewRes.can_confirm || busy}
              onClick={() => setConfirmOpen(true)}
              className="rounded-lg bg-emerald-600 px-4 py-2 font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
            >
              Confirm & Import {previewRes.valid_rows} Valid Rows
            </button>
          </div>
        </div>
      )}

      {/* Step 4: Completion */}
      {step === 4 && result && (
        <div className="space-y-4 rounded-xl border border-emerald-200 bg-emerald-50/70 p-6 text-center">
          <CheckCircle2 className="mx-auto h-10 w-10 text-emerald-600" />
          <h3 className="text-base font-bold text-slate-900">Import Job Completed</h3>
          <p className="text-xs text-slate-600">
            Imported <strong>{result.rows_imported}</strong> valid rows, rejected{" "}
            <strong>{result.rows_rejected}</strong> rows ({result.duplicate_rows} duplicates) with full audit
            traceability.
          </p>
          <div className="pt-2">
            <button
              type="button"
              onClick={onCancel}
              className="rounded-lg bg-navy-900 px-5 py-2 font-semibold text-white hover:bg-navy-800"
            >
              Done
            </button>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={confirmOpen}
        title="Confirm Transactional Ledger Import"
        message={`Proceed to import ${previewRes?.valid_rows || 0} valid rows into SmartLedger? ${
          (previewRes?.invalid_rows || 0) + (previewRes?.duplicate_rows || 0)
        } rejected/duplicate rows will be logged in import_errors without silent discarding.`}
        confirmLabel="Execute Import"
        loading={busy}
        onConfirm={handleConfirmImport}
        onCancel={() => setConfirmOpen(false)}
      />
    </div>
  );
};
