import React, { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  BookmarkCheck,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Download,
  FileSpreadsheet,
  Save,
  ShieldCheck,
  Sparkles,
  Trash2,
  Upload,
} from "lucide-react";
import { api, ApiError } from "../../lib/api";
import { formatCurrency } from "../../lib/format";
import type {
  AIDataPrepResponse,
  AIErrorExplainResponse,
  AIImportSummaryResponse,
  DataSource,
  DatasetTypeInfo,
  FilePreviewResponse,
  FileUploadResponse,
  ImportConfirmResponse,
  MappingProfile,
  TransformOptions,
} from "../../types/api";
import { Badge } from "../ui/Badge";

type WizardStep = 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9;

const STEP_LABELS: Array<{ n: WizardStep; short: string }> = [
  { n: 1, short: "1. Upload" },
  { n: 2, short: "2. Dataset" },
  { n: 3, short: "3. Sheet" },
  { n: 4, short: "4. Mapping" },
  { n: 5, short: "5. Transform" },
  { n: 6, short: "6. Validate" },
  { n: 7, short: "7. Reconcile" },
  { n: 8, short: "8. Confirm" },
  { n: 9, short: "9. Complete" },
];

const DEFAULT_TRANSFORM: TransformOptions = {
  date_format: "auto",
  decimal_separator: "auto",
  thousand_separator: "auto",
  default_currency: null,
  negative_handling: "reject",
  duplicate_policy: "skip",
  budget_name: null,
  fiscal_year: new Date().getFullYear(),
  budget_period_type: "monthly",
};

export const FileImportWizard: React.FC<{
  defaultCurrency: string;
  existingSources?: DataSource[];
  onComplete: () => void;
  onCancel: () => void;
}> = ({ defaultCurrency, existingSources = [], onComplete, onCancel }) => {
  const [step, setStep] = useState<WizardStep>(1);
  const [datasetTypes, setDatasetTypes] = useState<DatasetTypeInfo[]>([]);
  const [profiles, setProfiles] = useState<MappingProfile[]>([]);

  // Step 1
  const [sourceName, setSourceName] = useState("");
  const [reuseSourceId, setReuseSourceId] = useState("");
  const [file, setFile] = useState<File | null>(null);

  // Step 2 & 3
  const [uploadRes, setUploadRes] = useState<FileUploadResponse | null>(null);
  const [datasetType, setDatasetType] = useState<string>("transactions");
  const [selectedSheet, setSelectedSheet] = useState<string | null>(null);

  // Step 4: Mapping & Profiles
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [showOptionalFields, setShowOptionalFields] = useState(false);
  const [selectedProfileId, setSelectedProfileId] = useState("");
  const [newProfileName, setNewProfileName] = useState("");
  const [profileNotice, setProfileNotice] = useState<string | null>(null);

  // Step 5: Transform
  const [transform, setTransform] = useState<TransformOptions>({
    ...DEFAULT_TRANSFORM,
    default_currency: defaultCurrency,
  });

  // Step 6 & 7: Preview & Reconciliation
  const [previewRes, setPreviewRes] = useState<FilePreviewResponse | null>(null);
  const [previewFilter, setPreviewFilter] = useState<"all" | "valid" | "warning" | "invalid" | "duplicate">("all");
  const [acknowledgeWarnings, setAcknowledgeWarnings] = useState(false);

  // Step 8 & 9: Confirmation & Result
  const [result, setResult] = useState<ImportConfirmResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Optional Local AI Assistance (strictly advisory; deterministic validation remains final authority)
  const [aiBusy, setAiBusy] = useState(false);
  const [aiPrep, setAiPrep] = useState<AIDataPrepResponse | null>(null);
  const [aiErrorExplain, setAiErrorExplain] = useState<AIErrorExplainResponse | null>(null);
  const [aiSummary, setAiSummary] = useState<AIImportSummaryResponse | null>(null);
  const [aiRejected, setAiRejected] = useState(false);

  const handleRunLocalAIAssist = async () => {
    if (!uploadRes) return;
    setAiBusy(true);
    setError(null);
    setAiRejected(false);
    try {
      const res = await api.assistImportWithLocalAI(uploadRes.import_job_id, {
        dataset_type: datasetType,
        sheet_name: selectedSheet,
      });
      setAiPrep(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Local AI assistance request failed.");
    } finally {
      setAiBusy(false);
    }
  };

  const handleApplyAISuggestions = () => {
    if (!aiPrep) return;
    setMapping((prev) => ({ ...prev, ...aiPrep.ai_suggested_mapping }));
    setProfileNotice(
      `Applied ${Object.keys(aiPrep.ai_suggested_mapping).length} Local AI suggestion(s) for review. Deterministic validation still governs import.`
    );
  };

  const handleRejectAISuggestions = async () => {
    if (!uploadRes) return;
    setAiBusy(true);
    try {
      await api.rejectAISuggestions(uploadRes.import_job_id);
      setAiRejected(true);
      setProfileNotice("Rejected AI suggestions. Rule-based and manual mappings remain untouched.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to record AI rejection.");
    } finally {
      setAiBusy(false);
    }
  };

  const handleExplainPreviewErrors = async () => {
    if (!uploadRes || !previewRes || previewRes.errors.length === 0) return;
    setAiBusy(true);
    try {
      const res = await api.explainImportErrors(uploadRes.import_job_id, previewRes.errors);
      setAiErrorExplain(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Error explanation request failed.");
    } finally {
      setAiBusy(false);
    }
  };

  const handleGenerateImportSummary = async () => {
    if (!result) return;
    setAiBusy(true);
    try {
      const res = await api.generateImportSummary(result.import_job_id);
      setAiSummary(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Import summary request failed.");
    } finally {
      setAiBusy(false);
    }
  };

  useEffect(() => {
    api.listDatasetTypes().then(setDatasetTypes).catch(() => {});
  }, []);

  const loadProfiles = async (dtype: string) => {
    try {
      const list = await api.listMappingProfiles(dtype);
      setProfiles(list);
    } catch {
      setProfiles([]);
    }
  };

  useEffect(() => {
    if (datasetType) {
      loadProfiles(datasetType);
    }
  }, [datasetType]);

  const activeDatasetInfo = useMemo(
    () => datasetTypes.find((d) => d.key === datasetType) || null,
    [datasetTypes, datasetType]
  );

  const fileSources = useMemo(
    () => existingSources.filter((s) => s.source_type === "csv" || s.source_type === "excel"),
    [existingSources]
  );

  const syncInspectionToTransform = (res: FileUploadResponse) => {
    const insp = res.inspection;
    if (!insp) return;
    setTransform((prev) => ({
      ...prev,
      date_format: (insp.recommended_date_format as TransformOptions["date_format"]) || "auto",
      decimal_separator: (insp.detected_decimal_separator as TransformOptions["decimal_separator"]) || "auto",
      thousand_separator: (insp.detected_thousand_separator as TransformOptions["thousand_separator"]) ?? "auto",
      default_currency: insp.detected_currencies[0] || prev.default_currency || defaultCurrency,
    }));
  };

  // Step 1 -> 2
  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.uploadImportFile(file, sourceName, "auto", reuseSourceId || undefined);
      setUploadRes(res);
      setDatasetType(res.dataset_type);
      setSelectedSheet(res.selected_sheet);
      setMapping(res.suggested_mapping || {});
      syncInspectionToTransform(res);
      setStep(2);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "File upload failed.");
    } finally {
      setBusy(false);
    }
  };

  // Step 2 / 3 re-inspect for selected dataset type or sheet
  const handleInspect = async (nextSheet: string | null, nextDatasetType: string, nextStep?: WizardStep) => {
    if (!uploadRes) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.inspectImportSheet(uploadRes.import_job_id, {
        sheet_name: nextSheet,
        dataset_type: nextDatasetType,
      });
      setUploadRes(res);
      setDatasetType(res.dataset_type);
      setSelectedSheet(res.selected_sheet);
      setMapping(res.suggested_mapping || {});
      syncInspectionToTransform(res);
      if (nextStep) setStep(nextStep);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to inspect selected sheet or dataset type.");
    } finally {
      setBusy(false);
    }
  };

  // Mapping Profile actions
  const handleApplyProfile = (profileId: string) => {
    setSelectedProfileId(profileId);
    setProfileNotice(null);
    const found = profiles.find((p) => p.id === profileId);
    if (!found) return;
    setMapping({ ...found.column_mapping });
    if (found.transform_options) {
      setTransform((prev) => ({ ...prev, ...found.transform_options }));
    }
    setProfileNotice(`Applied profile "${found.name}".`);
  };

  const handleSaveProfile = async () => {
    const trimmed = newProfileName.trim();
    if (!trimmed) return;
    setBusy(true);
    setError(null);
    setProfileNotice(null);
    try {
      const saved = await api.createMappingProfile({
        name: trimmed,
        dataset_type: datasetType,
        column_mapping: mapping,
        transform_options: transform,
      });
      setNewProfileName("");
      setSelectedProfileId(saved.id);
      await loadProfiles(datasetType);
      setProfileNotice(`Saved mapping profile "${saved.name}".`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to save mapping profile.");
    } finally {
      setBusy(false);
    }
  };

  const handleUpdateProfile = async () => {
    if (!selectedProfileId) return;
    setBusy(true);
    setError(null);
    setProfileNotice(null);
    try {
      const updated = await api.updateMappingProfile(selectedProfileId, {
        column_mapping: mapping,
        transform_options: transform,
      });
      await loadProfiles(datasetType);
      setProfileNotice(`Updated profile "${updated.name}".`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to update mapping profile.");
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteProfile = async () => {
    if (!selectedProfileId) return;
    setBusy(true);
    setError(null);
    setProfileNotice(null);
    try {
      await api.deleteMappingProfile(selectedProfileId);
      setSelectedProfileId("");
      await loadProfiles(datasetType);
      setProfileNotice("Deleted mapping profile.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to delete mapping profile.");
    } finally {
      setBusy(false);
    }
  };

  // Step 5 -> 6: Run Validation & Reconciliation Preview
  const handleRunPreview = async () => {
    if (!uploadRes) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.previewFileImport(uploadRes.import_job_id, {
        sheet_name: selectedSheet,
        dataset_type: datasetType,
        column_mapping: mapping,
        default_currency: transform.default_currency || defaultCurrency,
        transform_options: transform,
      });
      setPreviewRes(res);
      setAcknowledgeWarnings(false);
      setPreviewFilter("all");
      setStep(6);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Validation preview failed.");
    } finally {
      setBusy(false);
    }
  };

  // Step 8 -> 9: Confirm & Persist
  const handleConfirmImport = async () => {
    if (!uploadRes) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.confirmFileImport(uploadRes.import_job_id, {
        confirm: true,
        acknowledge_warnings: acknowledgeWarnings || !previewRes?.requires_acknowledgment,
        sheet_name: selectedSheet,
        dataset_type: datasetType,
        column_mapping: mapping,
        default_currency: transform.default_currency || defaultCurrency,
        transform_options: transform,
      });
      setResult(res);
      setStep(9);
      onComplete();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Import confirmation failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleDownloadPreviewIssues = async () => {
    if (!uploadRes) return;
    try {
      await api.downloadPreviewRejectedCsv(uploadRes.import_job_id, {
        sheet_name: selectedSheet,
        dataset_type: datasetType,
        column_mapping: mapping,
        default_currency: transform.default_currency || defaultCurrency,
        transform_options: transform,
      });
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to export rejected rows.");
    }
  };

  const mappingSuggestions = uploadRes?.mapping_suggestions || [];
  const primaryMappings = useMemo(
    () =>
      mappingSuggestions.filter(
        (m) =>
          m.required ||
          Boolean(mapping[m.target_field]) ||
          (activeDatasetInfo?.supports_debit_credit && ["amount", "debit", "credit", "type", "direction"].includes(m.target_field))
      ),
    [mappingSuggestions, mapping, activeDatasetInfo]
  );
  const optionalMappings = useMemo(
    () => mappingSuggestions.filter((m) => !primaryMappings.some((p) => p.target_field === m.target_field)),
    [mappingSuggestions, primaryMappings]
  );

  const filteredPreviewRows = useMemo(() => {
    if (!previewRes) return [];
    if (previewFilter === "all") return previewRes.preview_rows;
    return previewRes.preview_rows.filter((r) => r.status === previewFilter);
  }, [previewRes, previewFilter]);

  const inspection = uploadRes?.inspection;
  const reconciliation = previewRes?.reconciliation || result?.reconciliation;

  return (
    <div className="space-y-5 text-xs">
      {/* 9-Step Progressive Stepper */}
      <div className="flex flex-wrap items-center gap-1.5 border-b border-slate-200 pb-3">
        {STEP_LABELS.map((s) => (
          <div
            key={s.n}
            className={`rounded-full px-2.5 py-1 text-[11px] font-semibold ${
              step === s.n
                ? "bg-blue-600 text-white"
                : step > s.n
                  ? "bg-emerald-50 text-emerald-700"
                  : "bg-slate-100 text-slate-500"
            }`}
          >
            {s.short}
          </div>
        ))}
      </div>

      {error && (
        <div className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-rose-700">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* STEP 1: UPLOAD */}
      {step === 1 && (
        <form onSubmit={handleUpload} className="space-y-4">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="block font-semibold text-slate-700">Data Source Label (New Source)</label>
              <input
                type="text"
                value={sourceName}
                onChange={(e) => {
                  setSourceName(e.target.value);
                  if (e.target.value) setReuseSourceId("");
                }}
                placeholder="e.g. FY2026 Bank Statement or Budget Plan"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label className="block font-semibold text-slate-700">Or Append to Existing Source (Idempotent)</label>
              <select
                value={reuseSourceId}
                onChange={(e) => setReuseSourceId(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs"
              >
                <option value="">— Create new data source —</option>
                {fileSources.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name} ({s.source_type.toUpperCase()})
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="rounded-xl border-2 border-dashed border-slate-300 bg-slate-50 p-6 text-center">
            <FileSpreadsheet className="mx-auto h-8 w-8 text-slate-400" />
            <p className="mt-2 font-semibold text-slate-800">Upload Excel (.xlsx, .xls) or CSV (.csv)</p>
            <p className="mt-1 text-[11px] text-slate-500">
              SmartLedger automatically inspects worksheets, detects date/number formats and currency, classifies your
              dataset type, scores column mappings, and reconciles totals before saving.
            </p>
            <input
              type="file"
              accept=".xlsx,.xls,.csv"
              onChange={(e) => setFile(e.target.files?.[0] || null)}
              className="mt-4 block w-full text-xs text-slate-600 file:mr-3 file:rounded-lg file:border-0 file:bg-navy-900 file:px-3.5 file:py-2 file:text-xs file:font-semibold file:text-white hover:file:bg-navy-800"
            />
          </div>

          {/* Sample Templates */}
          <div className="rounded-lg border border-slate-200 bg-white p-3">
            <div className="mb-2 font-semibold text-slate-700">Download Sample CSV Templates</div>
            <div className="flex flex-wrap gap-2">
              {[
                { key: "transactions", label: "Transactions" },
                { key: "bank_statements", label: "Bank Statements" },
                { key: "budgets", label: "Budgets" },
                { key: "chart_of_accounts", label: "Chart of Accounts" },
              ].map((tpl) => (
                <button
                  key={tpl.key}
                  type="button"
                  onClick={() => api.downloadTemplate(tpl.key)}
                  className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-100"
                >
                  <Download className="h-3 w-3 text-blue-600" />
                  {tpl.label}
                </button>
              ))}
            </div>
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
              {busy ? "Inspecting File..." : "Upload & Inspect"}
            </button>
          </div>
        </form>
      )}

      {/* STEP 2: DATASET TYPE SELECTION */}
      {step === 2 && uploadRes && (
        <div className="space-y-4">
          {inspection && inspection.dataset_suggestions.length > 0 && (
            <div className="rounded-lg border border-blue-200 bg-blue-50/70 p-3">
              <div className="flex items-center gap-1.5 font-semibold text-blue-900">
                <Sparkles className="h-4 w-4 text-blue-600" />
                Intelligent Classification Suggestions for {uploadRes.original_filename}
              </div>
              <div className="mt-2 flex flex-wrap gap-2">
                {inspection.dataset_suggestions.slice(0, 3).map((sug) => (
                  <button
                    key={sug.dataset_type}
                    type="button"
                    onClick={() => setDatasetType(sug.dataset_type)}
                    className={`rounded-lg border px-2.5 py-1.5 text-left text-[11px] transition-all ${
                      datasetType === sug.dataset_type
                        ? "border-blue-600 bg-white ring-1 ring-blue-600"
                        : "border-blue-200 bg-white/80 hover:border-blue-400"
                    }`}
                  >
                    <span className="font-semibold text-slate-900">{sug.label}</span>{" "}
                    <span className="font-mono text-blue-700">({Math.round(sug.confidence * 100)}%)</span>
                    {!sug.supported && <span className="ml-1 text-amber-700">[Unsupported]</span>}
                  </button>
                ))}
              </div>
            </div>
          )}

          <div>
            <div className="mb-2 font-semibold text-slate-800">Select Target Financial Dataset Type</div>
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              {datasetTypes
                .filter((d) => d.implemented)
                .map((dt) => {
                  const selected = datasetType === dt.key;
                  return (
                    <button
                      key={dt.key}
                      type="button"
                      onClick={() => setDatasetType(dt.key)}
                      className={`rounded-xl border p-3 text-left transition-all ${
                        selected
                          ? "border-blue-600 bg-blue-50/50 ring-1 ring-blue-600"
                          : "border-slate-200 bg-white hover:border-slate-300"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-slate-900">{dt.label}</span>
                        <Badge variant="success">Supported</Badge>
                      </div>
                      <p className="mt-1 text-[11px] text-slate-500">{dt.description}</p>
                      <div className="mt-1.5 font-mono text-[10px] text-slate-400">
                        Destination: {dt.destination_entity}
                      </div>
                    </button>
                  );
                })}
            </div>
          </div>

          {/* Registered but unsupported types — clearly disclosed, never fallback to Transactions */}
          {datasetTypes.some((d) => !d.implemented) && (
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
              <div className="text-[11px] font-semibold text-slate-600">
                Registered Schema Types (Dedicated Persistence Planned — Never Imported into Transactions)
              </div>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {datasetTypes
                  .filter((d) => !d.implemented)
                  .map((dt) => (
                    <span
                      key={dt.key}
                      className="rounded-md border border-slate-200 bg-white px-2 py-0.5 text-[11px] text-slate-500"
                      title={dt.description}
                    >
                      {dt.label}
                    </span>
                  ))}
              </div>
            </div>
          )}

          {activeDatasetInfo && !activeDatasetInfo.implemented && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-amber-900">
              <strong>Unsupported Dataset Selected:</strong> "{activeDatasetInfo.label}" does not yet have a dedicated
              persistence pipeline. SmartLedger will not import it into Financial Transactions as a fallback.
            </div>
          )}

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
              disabled={busy || (activeDatasetInfo !== null && !activeDatasetInfo.implemented)}
              onClick={() => handleInspect(selectedSheet, datasetType, 3)}
              className="rounded-lg bg-blue-600 px-4 py-2 font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
            >
              {busy ? "Analyzing Schema..." : "Continue to Sheet & Inspection"}
            </button>
          </div>
        </div>
      )}

      {/* STEP 3: SHEET SELECTION & FILE INSPECTION */}
      {step === 3 && uploadRes && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div>
              <span className="font-semibold text-slate-900">{uploadRes.original_filename}</span>
              <span className="ml-2 text-slate-500">
                {uploadRes.total_rows_detected} rows · {uploadRes.columns.length} columns
                {inspection && inspection.empty_rows_detected > 0
                  ? ` · ${inspection.empty_rows_detected} empty rows skipped`
                  : ""}
              </span>
            </div>
            {uploadRes.sheets.length > 0 && (
              <div className="flex items-center gap-1.5">
                <label className="font-semibold text-slate-700">Worksheet:</label>
                <select
                  value={selectedSheet || ""}
                  onChange={(e) => handleInspect(e.target.value, datasetType)}
                  className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs"
                >
                  {uploadRes.sheets.map((sh) => (
                    <option key={sh} value={sh}>
                      {sh}
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>

          {inspection && inspection.duplicate_headers.length > 0 && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-amber-900">
              <strong>Duplicate Headers Detected:</strong> {inspection.duplicate_headers.join(", ")}. Review your column
              mapping carefully in the next step.
            </div>
          )}

          {/* Column Profiles */}
          {inspection && (
            <div className="overflow-x-auto rounded-lg border border-slate-200">
              <table className="w-full text-left text-[11px]">
                <thead className="bg-slate-50 text-slate-500">
                  <tr>
                    <th className="px-3 py-2 font-semibold">Detected Column</th>
                    <th className="px-3 py-2 font-semibold">Inferred Type</th>
                    <th className="px-3 py-2 text-right font-semibold">Non-Empty</th>
                    <th className="px-3 py-2 font-semibold">Sample Values</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {inspection.column_profiles.map((col) => (
                    <tr key={col.name}>
                      <td className="px-3 py-1.5 font-mono font-semibold text-slate-800">{col.name}</td>
                      <td className="px-3 py-1.5">
                        <Badge variant="info">{col.inferred_type}</Badge>
                      </td>
                      <td className="px-3 py-1.5 text-right tabular-nums text-slate-600">{col.non_null_count}</td>
                      <td className="px-3 py-1.5 max-w-[260px] truncate text-slate-500">
                        {col.sample_values.map(String).join(" · ") || "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <div className="flex justify-between pt-2">
            <button
              type="button"
              onClick={() => setStep(2)}
              className="rounded-lg border border-slate-300 px-4 py-2 font-semibold text-slate-700 hover:bg-slate-50"
            >
              Back
            </button>
            <button
              type="button"
              onClick={() => setStep(4)}
              className="rounded-lg bg-blue-600 px-4 py-2 font-semibold text-white hover:bg-blue-700"
            >
              Continue to Column Mapping
            </button>
          </div>
        </div>
      )}

      {/* STEP 4: AUTOMATIC COLUMN MAPPING & SAVED PROFILES */}
      {step === 4 && uploadRes && (
        <div className="space-y-4">
          {/* Mapping Profile Bar */}
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 font-semibold text-slate-800">
                <BookmarkCheck className="h-4 w-4 text-blue-600" />
                Saved Mapping Profiles ({activeDatasetInfo?.label || datasetType})
              </div>
              {profileNotice && <span className="text-[11px] font-medium text-emerald-700">{profileNotice}</span>}
            </div>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <div className="flex items-center gap-1.5">
                <select
                  value={selectedProfileId}
                  onChange={(e) => handleApplyProfile(e.target.value)}
                  className="flex-1 rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                >
                  <option value="">— Reuse a saved profile —</option>
                  {profiles.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
                {selectedProfileId && (
                  <>
                    <button
                      type="button"
                      onClick={handleUpdateProfile}
                      title="Update selected profile"
                      className="rounded border border-slate-300 bg-white px-2 py-1.5 text-[11px] font-semibold text-slate-700 hover:bg-slate-100"
                    >
                      Update
                    </button>
                    <button
                      type="button"
                      onClick={handleDeleteProfile}
                      title="Delete selected profile"
                      className="rounded border border-rose-200 bg-rose-50 p-1.5 text-rose-600 hover:bg-rose-100"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </>
                )}
              </div>
              <div className="flex items-center gap-1.5">
                <input
                  type="text"
                  value={newProfileName}
                  onChange={(e) => setNewProfileName(e.target.value)}
                  placeholder="Save current mapping as profile..."
                  className="flex-1 rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                />
                <button
                  type="button"
                  disabled={!newProfileName.trim() || busy}
                  onClick={handleSaveProfile}
                  className="inline-flex items-center gap-1 rounded bg-navy-900 px-2.5 py-1.5 text-[11px] font-semibold text-white hover:bg-navy-800 disabled:opacity-40"
                >
                  <Save className="h-3 w-3" />
                  Save
                </button>
              </div>
            </div>
          </div>

          {uploadRes.requires_mapping_confirmation && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-[11px] text-amber-900">
              <strong>Review Needed:</strong> One or more required or low-confidence field mappings need your
              confirmation before continuing.
            </div>
          )}

          {/* Optional Local AI Mapping & Data Prep Assistance (Headers + Small Sample Only) */}
          <div className="rounded-lg border border-indigo-200 bg-indigo-50/50 p-3 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="flex items-center gap-1.5 font-semibold text-indigo-950">
                  <Sparkles className="h-3.5 w-3.5 text-indigo-600" />
                  Local AI Data Preparation Assistant (Optional · 100% On-Premise Ollama)
                </div>
                <p className="text-[11px] text-indigo-800/80">
                  Sends only column headers and a small sample locally. Suggestions are stored separately and never bypass deterministic validation.
                </p>
              </div>
              <button
                type="button"
                disabled={aiBusy || busy}
                onClick={handleRunLocalAIAssist}
                className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-[11px] font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
              >
                <Sparkles className="h-3 w-3" />
                {aiBusy ? "Analyzing Locally..." : "Assist Ambiguous Columns"}
              </button>
            </div>

            {aiPrep && (
              <div className="rounded-lg border border-indigo-200 bg-white p-3 space-y-2 text-[11px]">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge variant={aiPrep.ai_used ? "success" : "warning"}>
                      {aiPrep.ai_used ? `Local AI (${aiPrep.model_name})` : "Rule-Based Fallback"}
                    </Badge>
                    <span className="text-slate-500">
                      {aiPrep.sample_rows_sent} sample rows · {aiPrep.elapsed_ms} ms
                    </span>
                    {aiRejected && <Badge variant="neutral">Suggestions Rejected</Badge>}
                  </div>
                  {aiPrep.ai_used && Object.keys(aiPrep.ai_suggested_mapping).length > 0 && !aiRejected && (
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={handleApplyAISuggestions}
                        className="rounded bg-emerald-600 px-2.5 py-1 font-semibold text-white hover:bg-emerald-700"
                      >
                        Apply Suggestions for Review
                      </button>
                      <button
                        type="button"
                        disabled={aiBusy}
                        onClick={handleRejectAISuggestions}
                        className="rounded border border-slate-300 bg-white px-2.5 py-1 font-semibold text-slate-700 hover:bg-slate-50"
                      >
                        Reject AI Suggestions
                      </button>
                    </div>
                  )}
                </div>

                {aiPrep.warning_message && (
                  <div className="rounded bg-amber-50 px-2.5 py-1.5 text-amber-900">{aiPrep.warning_message}</div>
                )}

                {aiPrep.dataset_explanation && (
                  <div className="text-slate-700">
                    <strong>Dataset hint ({aiPrep.suggested_dataset_type || aiPrep.dataset_type}):</strong>{" "}
                    {aiPrep.dataset_explanation}
                  </div>
                )}

                {aiPrep.column_suggestions.length > 0 && (
                  <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                    {aiPrep.column_suggestions.map((cs, idx) => (
                      <div key={idx} className="rounded border border-slate-200 bg-slate-50 p-2">
                        <div className="flex items-center justify-between">
                          <span className="font-mono font-semibold text-slate-800">
                            {cs.target_field} ← {cs.source_column || "unmapped"}
                          </span>
                          <Badge variant={cs.confidence >= 0.8 ? "success" : "warning"}>
                            {Math.round(cs.confidence * 100)}%
                          </Badge>
                        </div>
                        {cs.explanation && <div className="mt-0.5 text-[10px] text-slate-600">{cs.explanation}</div>}
                      </div>
                    ))}
                  </div>
                )}

                {aiPrep.format_hint?.explanation && (
                  <div className="rounded bg-slate-50 px-2.5 py-1.5 text-slate-700">
                    <strong>Format Hint:</strong> {aiPrep.format_hint.explanation}
                    {aiPrep.format_hint.date_is_ambiguous && " (Ambiguous date — select explicit format in Step 5.)"}
                    {aiPrep.format_hint.currency_is_ambiguous && " (Ambiguous currency — confirm currency explicitly.)"}
                  </div>
                )}

                {aiPrep.cleaning_recommendations.length > 0 && (
                  <div className="space-y-1">
                    <div className="font-semibold text-slate-700">Safe Cleaning Recommendations:</div>
                    <ul className="list-disc pl-4 text-slate-600">
                      {aiPrep.cleaning_recommendations.map((rec, i) => (
                        <li key={i}>
                          <span className="font-mono">{rec.field_name}</span>: {rec.recommendation}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Primary / Required Fields */}
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
            {primaryMappings.map((m) => (
              <div
                key={m.target_field}
                className={`rounded-lg border p-2.5 ${
                  m.needs_confirmation ? "border-amber-300 bg-amber-50/40" : "border-slate-200 bg-white"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-slate-800">{m.label}</span>
                  <div className="flex items-center gap-1">
                    {m.required && <Badge variant="danger">Required</Badge>}
                    {m.confidence_level !== "unmapped" && (
                      <Badge
                        variant={
                          m.confidence_level === "high"
                            ? "success"
                            : m.confidence_level === "medium"
                              ? "warning"
                              : "danger"
                        }
                      >
                        {Math.round(m.confidence * 100)}%
                      </Badge>
                    )}
                  </div>
                </div>
                <select
                  value={mapping[m.target_field] || ""}
                  onChange={(e) => setMapping({ ...mapping, [m.target_field]: e.target.value })}
                  className="mt-1.5 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                >
                  <option value="">— Not mapped —</option>
                  {uploadRes.columns.map((col) => (
                    <option key={col} value={col}>
                      {col}
                    </option>
                  ))}
                </select>
                {m.reason && <div className="mt-1 text-[10px] text-slate-500">{m.reason}</div>}
              </div>
            ))}
          </div>

          {/* Progressive Disclosure for Optional Fields */}
          {optionalMappings.length > 0 && (
            <div className="rounded-lg border border-slate-200 bg-white">
              <button
                type="button"
                onClick={() => setShowOptionalFields((v) => !v)}
                className="flex w-full items-center justify-between px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                <span>Optional Fields ({optionalMappings.length})</span>
                {showOptionalFields ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
              </button>
              {showOptionalFields && (
                <div className="grid grid-cols-1 gap-2.5 border-t border-slate-100 p-3 sm:grid-cols-2">
                  {optionalMappings.map((m) => (
                    <div key={m.target_field} className="rounded-lg border border-slate-200 p-2">
                      <label className="block font-medium text-slate-700">{m.label}</label>
                      <select
                        value={mapping[m.target_field] || ""}
                        onChange={(e) => setMapping({ ...mapping, [m.target_field]: e.target.value })}
                        className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1 text-xs"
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
              )}
            </div>
          )}

          <div className="flex justify-between pt-2">
            <button
              type="button"
              onClick={() => setStep(3)}
              className="rounded-lg border border-slate-300 px-4 py-2 font-semibold text-slate-700 hover:bg-slate-50"
            >
              Back
            </button>
            <button
              type="button"
              onClick={() => setStep(5)}
              className="rounded-lg bg-blue-600 px-4 py-2 font-semibold text-white hover:bg-blue-700"
            >
              Continue to Transformation Settings
            </button>
          </div>
        </div>
      )}

      {/* STEP 5: TRANSFORMATION SETTINGS */}
      {step === 5 && uploadRes && (
        <div className="space-y-4">
          {inspection?.date_format_ambiguous && transform.date_format === "auto" && (
            <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-amber-900">
              <strong>Ambiguous Date Format Detected:</strong> Dates like <code>03/04/2026</code> could be DD/MM/YYYY or
              MM/DD/YYYY. Please choose the exact Date Format below — SmartLedger will never silently guess.
            </div>
          )}

          {inspection?.requires_explicit_currency && (
            <div className="rounded-lg border border-blue-200 bg-blue-50 p-3 text-blue-900">
              <strong>Currency Confirmation:</strong> Some or all rows have no currency column. Confirm the explicit
              default currency below.
            </div>
          )}

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {datasetType !== "chart_of_accounts" && (
              <div className="rounded-lg border border-slate-200 p-3">
                <label className="block font-semibold text-slate-800">Date Format</label>
                <select
                  value={transform.date_format}
                  onChange={(e) =>
                    setTransform({ ...transform, date_format: e.target.value as TransformOptions["date_format"] })
                  }
                  className="mt-1.5 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                >
                  <option value="auto">Auto (ISO & Unambiguous Only)</option>
                  <option value="YYYY-MM-DD">YYYY-MM-DD (2026-03-15)</option>
                  <option value="DD/MM/YYYY">DD/MM/YYYY (15/03/2026)</option>
                  <option value="MM/DD/YYYY">MM/DD/YYYY (03/15/2026)</option>
                  <option value="DD-MM-YYYY">DD-MM-YYYY (15-03-2026)</option>
                  <option value="MM-DD-YYYY">MM-DD-YYYY (03-15-2026)</option>
                  <option value="YYYY/MM/DD">YYYY/MM/DD (2026/03/15)</option>
                </select>
              </div>
            )}

            <div className="rounded-lg border border-slate-200 p-3">
              <label className="block font-semibold text-slate-800">Default Currency</label>
              <select
                value={transform.default_currency || defaultCurrency}
                onChange={(e) => setTransform({ ...transform, default_currency: e.target.value })}
                className="mt-1.5 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-xs"
              >
                {["EGP", "USD", "EUR", "GBP", "SAR", "AED"].map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>

            <div className="rounded-lg border border-slate-200 p-3">
              <label className="block font-semibold text-slate-800">Decimal Separator</label>
              <select
                value={transform.decimal_separator}
                onChange={(e) =>
                  setTransform({
                    ...transform,
                    decimal_separator: e.target.value as TransformOptions["decimal_separator"],
                  })
                }
                className="mt-1.5 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
              >
                <option value="auto">Auto-Detect</option>
                <option value=".">Dot (1,234.56)</option>
                <option value=",">Comma (1.234,56)</option>
              </select>
            </div>

            <div className="rounded-lg border border-slate-200 p-3">
              <label className="block font-semibold text-slate-800">Thousand Separator</label>
              <select
                value={transform.thousand_separator}
                onChange={(e) =>
                  setTransform({
                    ...transform,
                    thousand_separator: e.target.value as TransformOptions["thousand_separator"],
                  })
                }
                className="mt-1.5 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
              >
                <option value="auto">Auto-Detect</option>
                <option value=",">Comma (,)</option>
                <option value=".">Dot (.)</option>
                <option value=" ">Space ( )</option>
                <option value="">None</option>
              </select>
            </div>

            {(datasetType === "transactions" || datasetType === "bank_statements") && (
              <div className="rounded-lg border border-slate-200 p-3">
                <label className="block font-semibold text-slate-800">Negative Amount Handling</label>
                <select
                  value={transform.negative_handling}
                  onChange={(e) =>
                    setTransform({
                      ...transform,
                      negative_handling: e.target.value as TransformOptions["negative_handling"],
                    })
                  }
                  className="mt-1.5 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                >
                  <option value="reject">Reject Negative Amounts (Strict)</option>
                  <option value="convert_type">
                    {datasetType === "bank_statements"
                      ? "Convert Negative Amounts to Outflow"
                      : "Convert Negative Amounts to Adjustment/Expense"}
                  </option>
                </select>
              </div>
            )}

            {datasetType === "budgets" && (
              <>
                <div className="rounded-lg border border-slate-200 p-3">
                  <label className="block font-semibold text-slate-800">Default Budget Name</label>
                  <input
                    type="text"
                    value={transform.budget_name || ""}
                    onChange={(e) => setTransform({ ...transform, budget_name: e.target.value || null })}
                    placeholder="e.g. FY 2026 Operating Plan"
                    className="mt-1.5 w-full rounded border border-slate-300 px-2.5 py-1.5 text-xs"
                  />
                </div>
                <div className="rounded-lg border border-slate-200 p-3">
                  <label className="block font-semibold text-slate-800">Budget Period Granularity</label>
                  <select
                    value={transform.budget_period_type}
                    onChange={(e) =>
                      setTransform({
                        ...transform,
                        budget_period_type: e.target.value as TransformOptions["budget_period_type"],
                      })
                    }
                    className="mt-1.5 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                  >
                    <option value="monthly">Monthly</option>
                    <option value="quarterly">Quarterly</option>
                    <option value="annual">Annual</option>
                  </select>
                </div>
              </>
            )}
          </div>

          <div className="flex justify-between pt-2">
            <button
              type="button"
              onClick={() => setStep(4)}
              className="rounded-lg border border-slate-300 px-4 py-2 font-semibold text-slate-700 hover:bg-slate-50"
            >
              Back
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={handleRunPreview}
              className="rounded-lg bg-blue-600 px-4 py-2 font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
            >
              {busy ? "Validating & Reconciling..." : "Validate & Preview"}
            </button>
          </div>
        </div>
      )}

      {/* STEP 6: VALIDATION & PREVIEW */}
      {step === 6 && previewRes && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-5">
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-2.5">
              <div className="text-[10px] text-slate-500">Total Rows</div>
              <div className="mt-0.5 text-base font-bold tabular-nums text-slate-900">{previewRes.total_rows}</div>
            </div>
            <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-2.5">
              <div className="text-[10px] text-emerald-700">Valid</div>
              <div className="mt-0.5 text-base font-bold tabular-nums text-emerald-800">{previewRes.valid_rows}</div>
            </div>
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-2.5">
              <div className="text-[10px] text-amber-800">Warnings</div>
              <div className="mt-0.5 text-base font-bold tabular-nums text-amber-900">{previewRes.warning_rows}</div>
            </div>
            <div className="rounded-lg border border-orange-200 bg-orange-50 p-2.5">
              <div className="text-[10px] text-orange-800">Duplicates</div>
              <div className="mt-0.5 text-base font-bold tabular-nums text-orange-900">{previewRes.duplicate_rows}</div>
            </div>
            <div className="rounded-lg border border-rose-200 bg-rose-50 p-2.5">
              <div className="text-[10px] text-rose-700">Errors</div>
              <div className="mt-0.5 text-base font-bold tabular-nums text-rose-800">{previewRes.invalid_rows}</div>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap gap-1.5">
              {(["all", "valid", "warning", "invalid", "duplicate"] as const).map((tab) => (
                <button
                  key={tab}
                  type="button"
                  onClick={() => setPreviewFilter(tab)}
                  className={`rounded-md px-2.5 py-1 text-[11px] font-semibold capitalize ${
                    previewFilter === tab
                      ? "bg-navy-900 text-white"
                      : "border border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                  }`}
                >
                  {tab === "invalid" ? "Errors" : tab}
                </button>
              ))}
            </div>
            {previewRes.errors.length > 0 && (
              <button
                type="button"
                onClick={handleDownloadPreviewIssues}
                className="inline-flex items-center gap-1 rounded-md border border-rose-200 bg-rose-50 px-2.5 py-1 text-[11px] font-semibold text-rose-700 hover:bg-rose-100"
              >
                <Download className="h-3.5 w-3.5" />
                Download Rejected / Flagged CSV
              </button>
            )}
            {previewRes.errors.length > 0 && (
              <button
                type="button"
                disabled={aiBusy}
                onClick={handleExplainPreviewErrors}
                className="inline-flex items-center gap-1 rounded-md border border-indigo-200 bg-indigo-50 px-2.5 py-1 text-[11px] font-semibold text-indigo-700 hover:bg-indigo-100 disabled:opacity-50"
              >
                <Sparkles className="h-3.5 w-3.5" />
                {aiBusy ? "Explaining..." : "Explain Errors"}
              </button>
            )}
          </div>

          {aiErrorExplain && aiErrorExplain.explanations.length > 0 && (
            <div className="rounded-lg border border-indigo-200 bg-indigo-50/50 p-3 text-[11px] space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-indigo-950">
                  Validation Error Explanations ({aiErrorExplain.ai_used ? `Local AI · ${aiErrorExplain.model_name}` : "Deterministic Guide"})
                </span>
                <span className="text-slate-500">{aiErrorExplain.elapsed_ms} ms</span>
              </div>
              {aiErrorExplain.warning_message && (
                <div className="text-amber-800">{aiErrorExplain.warning_message}</div>
              )}
              <div className="space-y-1.5">
                {aiErrorExplain.explanations.map((ex, idx) => (
                  <div key={idx} className="rounded bg-white p-2 border border-indigo-100">
                    <div className="font-mono font-semibold text-rose-700">
                      [{ex.error_code}]{ex.field_name ? ` · ${ex.field_name}` : ""}
                    </div>
                    <div className="text-slate-700">{ex.plain_english_explanation}</div>
                    <div className="text-emerald-800 font-medium">Recommended fix: {ex.recommended_fix}</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="overflow-x-auto rounded-lg border border-slate-200 max-h-72 overflow-y-auto">
            <table className="w-full text-left text-[11px]">
              <thead className="sticky top-0 bg-slate-50 text-slate-500">
                <tr>
                  <th className="px-2.5 py-2 font-semibold">Row</th>
                  <th className="px-2.5 py-2 font-semibold">Status</th>
                  <th className="px-2.5 py-2 font-semibold">Importable</th>
                  <th className="px-2.5 py-2 font-semibold">Normalized Preview</th>
                  <th className="px-2.5 py-2 font-semibold">Issue & Suggested Correction</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredPreviewRows.slice(0, 40).map((r) => (
                  <tr key={r.row_number} className="hover:bg-slate-50/70">
                    <td className="px-2.5 py-2 font-mono">{r.row_number}</td>
                    <td className="px-2.5 py-2">
                      <Badge
                        variant={
                          r.status === "valid"
                            ? "success"
                            : r.status === "warning"
                              ? "warning"
                              : r.status === "duplicate"
                                ? "warning"
                                : "danger"
                        }
                      >
                        {r.status}
                      </Badge>
                    </td>
                    <td className="px-2.5 py-2">{r.can_import ? "Yes" : "No"}</td>
                    <td className="px-2.5 py-2 max-w-[210px] truncate text-slate-700">
                      {r.normalized
                        ? [
                            r.normalized.transaction_date ||
                              r.normalized.entry_date ||
                              r.normalized.period_start ||
                              r.normalized.code,
                            r.normalized.description || r.normalized.name || r.normalized.budget_name,
                            r.normalized.amount ||
                              r.normalized.planned_amount ||
                              r.normalized.opening_balance,
                          ]
                            .filter(Boolean)
                            .join(" · ")
                        : "—"}
                    </td>
                    <td className="px-2.5 py-2 text-slate-600">
                      {r.errors.length === 0 ? (
                        <span className="text-emerald-700">OK</span>
                      ) : (
                        <div className="space-y-0.5">
                          {r.errors.map((e, i) => (
                            <div key={i}>
                              <span className={e.severity === "warning" ? "text-amber-800" : "text-rose-700"}>
                                [{e.error_code}] {e.error_message}
                              </span>
                              {e.suggested_correction && (
                                <span className="ml-1 text-slate-500">→ {e.suggested_correction}</span>
                              )}
                            </div>
                          ))}
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="flex justify-between pt-2">
            <button
              type="button"
              onClick={() => setStep(5)}
              className="rounded-lg border border-slate-300 px-4 py-2 font-semibold text-slate-700 hover:bg-slate-50"
            >
              Adjust Transform
            </button>
            <button
              type="button"
              onClick={() => setStep(7)}
              className="rounded-lg bg-blue-600 px-4 py-2 font-semibold text-white hover:bg-blue-700"
            >
              Continue to Reconciliation
            </button>
          </div>
        </div>
      )}

      {/* STEP 7: IMPORT RECONCILIATION */}
      {step === 7 && previewRes && reconciliation && (
        <div className="space-y-4">
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 space-y-3">
            <div className="flex items-center gap-2 font-semibold text-slate-900">
              <ShieldCheck className="h-4 w-4 text-blue-600" />
              Pre-Import Financial Reconciliation
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs tabular-nums">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-500">
                    <th className="pb-2 font-semibold">Currency</th>
                    <th className="pb-2 text-right font-semibold">Source Total</th>
                    <th className="pb-2 text-right font-semibold">Accepted Total</th>
                    <th className="pb-2 text-right font-semibold">Rejected (Invalid)</th>
                    <th className="pb-2 text-right font-semibold">Rejected (Dup)</th>
                    <th className="pb-2 text-right font-semibold">Rounding</th>
                    <th className="pb-2 text-right font-semibold">Unexplained</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200/70">
                  {reconciliation.currencies.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="py-3 text-center text-slate-500">
                        No monetary amounts detected.
                      </td>
                    </tr>
                  ) : (
                    reconciliation.currencies.map((ccy) => (
                      <tr key={ccy}>
                        <td className="py-2 font-mono font-semibold text-slate-800">{ccy}</td>
                        <td className="py-2 text-right">{formatCurrency(reconciliation.source_total_by_currency[ccy], ccy)}</td>
                        <td className="py-2 text-right font-semibold text-emerald-700">
                          {formatCurrency(reconciliation.accepted_total_by_currency[ccy], ccy)}
                        </td>
                        <td className="py-2 text-right text-rose-700">
                          {formatCurrency(reconciliation.rejected_invalid_by_currency[ccy], ccy)}
                        </td>
                        <td className="py-2 text-right text-amber-700">
                          {formatCurrency(reconciliation.rejected_duplicate_by_currency[ccy], ccy)}
                        </td>
                        <td className="py-2 text-right text-slate-600">{reconciliation.rounding_delta_by_currency[ccy]}</td>
                        <td className="py-2 text-right font-bold text-slate-900">
                          {reconciliation.unexplained_difference_by_currency[ccy]}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>

          {reconciliation.requires_explicit_acknowledgment && (
            <div className="rounded-lg border border-amber-300 bg-amber-50 p-3.5 space-y-2 text-amber-900">
              <div className="font-semibold">Explicit Acknowledgment Required</div>
              <ul className="list-disc pl-4 space-y-0.5 text-[11px]">
                {reconciliation.acknowledgment_reasons.map((r, i) => (
                  <li key={i}>{r}</li>
                ))}
              </ul>
              <label className="mt-2 flex items-center gap-2 font-semibold cursor-pointer">
                <input
                  type="checkbox"
                  checked={acknowledgeWarnings}
                  onChange={(e) => setAcknowledgeWarnings(e.target.checked)}
                  className="h-4 w-4 rounded border-amber-400"
                />
                <span>I have reviewed the warnings, rejected rows, and reconciliation totals above.</span>
              </label>
            </div>
          )}

          <div className="flex justify-between pt-2">
            <button
              type="button"
              onClick={() => setStep(6)}
              className="rounded-lg border border-slate-300 px-4 py-2 font-semibold text-slate-700 hover:bg-slate-50"
            >
              Back
            </button>
            <button
              type="button"
              disabled={
                !previewRes.can_confirm ||
                (reconciliation.requires_explicit_acknowledgment && !acknowledgeWarnings)
              }
              onClick={() => setStep(8)}
              className="rounded-lg bg-blue-600 px-4 py-2 font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
            >
              Proceed to Final Confirmation
            </button>
          </div>
        </div>
      )}

      {/* STEP 8: IMPORT CONFIRMATION */}
      {step === 8 && previewRes && uploadRes && (
        <div className="space-y-4">
          <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-2">
            <h3 className="text-sm font-bold text-slate-900">Final Import Confirmation</h3>
            <dl className="grid grid-cols-2 gap-2 text-xs">
              <div>
                <dt className="text-slate-500">Dataset Type</dt>
                <dd className="font-semibold text-slate-900">{activeDatasetInfo?.label || datasetType}</dd>
              </div>
              <div>
                <dt className="text-slate-500">Destination Entity</dt>
                <dd className="font-mono text-slate-800">{previewRes.target_entity}</dd>
              </div>
              <div>
                <dt className="text-slate-500">Importable Rows (Valid + Warnings)</dt>
                <dd className="font-semibold text-emerald-700">
                  {previewRes.valid_rows + previewRes.warning_rows} of {previewRes.total_rows}
                </dd>
              </div>
              <div>
                <dt className="text-slate-500">Rejected / Duplicate Rows</dt>
                <dd className="font-semibold text-rose-700">
                  {previewRes.invalid_rows + previewRes.duplicate_rows} (logged in audit trail)
                </dd>
              </div>
            </dl>
          </div>

          <div className="flex justify-between pt-2">
            <button
              type="button"
              onClick={() => setStep(7)}
              className="rounded-lg border border-slate-300 px-4 py-2 font-semibold text-slate-700 hover:bg-slate-50"
            >
              Back
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={handleConfirmImport}
              className="rounded-lg bg-emerald-600 px-5 py-2 font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
            >
              {busy ? "Importing..." : `Execute Import (${previewRes.valid_rows + previewRes.warning_rows} Rows)`}
            </button>
          </div>
        </div>
      )}

      {/* STEP 9: COMPLETION REPORT */}
      {step === 9 && result && (
        <div className="space-y-4 rounded-xl border border-emerald-200 bg-emerald-50/70 p-6 text-center">
          <CheckCircle2 className="mx-auto h-10 w-10 text-emerald-600" />
          <h3 className="text-base font-bold text-slate-900">Import Batch Completed</h3>
          <p className="text-xs text-slate-700">
            Imported <strong>{result.rows_imported}</strong> row(s) into{" "}
            <strong className="font-mono">{activeDatasetInfo?.destination_entity || result.dataset_type}</strong>
            {result.warning_rows ? ` (${result.warning_rows} with warnings)` : ""}, rejected{" "}
            <strong>{result.rows_rejected}</strong> row(s) ({result.duplicate_rows} duplicates).
          </p>
          <div className="flex flex-wrap justify-center gap-2 pt-2">
            <button
              type="button"
              disabled={aiBusy}
              onClick={handleGenerateImportSummary}
              className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-200 bg-white px-4 py-2 font-semibold text-indigo-700 hover:bg-indigo-50 disabled:opacity-50"
            >
              <Sparkles className="h-3.5 w-3.5" />
              {aiBusy ? "Summarizing..." : "Generate Import Summary"}
            </button>
            {result.errors.length > 0 && (
              <button
                type="button"
                onClick={() => api.downloadJobErrorsCsv(result.import_job_id)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-4 py-2 font-semibold text-slate-700 hover:bg-slate-50"
              >
                <Download className="h-3.5 w-3.5" />
                Download Issues CSV
              </button>
            )}
            <button
              type="button"
              onClick={onCancel}
              className="rounded-lg bg-navy-900 px-5 py-2 font-semibold text-white hover:bg-navy-800"
            >
              Done
            </button>
          </div>

          {aiSummary && (
            <div className="mt-4 rounded-lg border border-indigo-200 bg-white p-4 text-left text-xs space-y-2">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-slate-900">{aiSummary.headline}</span>
                <Badge variant={aiSummary.ai_used ? "success" : "neutral"}>
                  {aiSummary.ai_used ? `Local AI · ${aiSummary.model_name}` : "Deterministic Summary"}
                </Badge>
              </div>
              {aiSummary.bullets.length > 0 && (
                <ul className="list-disc pl-5 text-slate-700 space-y-0.5">
                  {aiSummary.bullets.map((b, i) => (
                    <li key={i}>{b}</li>
                  ))}
                </ul>
              )}
              {aiSummary.cautions.length > 0 && (
                <div className="rounded bg-amber-50 p-2 text-amber-900">
                  {aiSummary.cautions.map((c, i) => (
                    <div key={i}>• {c}</div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
