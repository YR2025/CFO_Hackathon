import React, { useEffect, useState } from "react";
import { AlertTriangle, Lock, Play, SlidersHorizontal, Square, Sparkles } from "lucide-react";
import { Badge } from "../ui/Badge";
import type { CFOAgentRunCreateRequest, CFOAgentRunSummary } from "../../types/api";
import {
  SUPPORTED_CURRENCIES,
  canRunAgent,
  shouldPollRun,
  validateDateWindow,
} from "./helpers";

interface ObjectiveLauncherProps {
  defaultStartDate: string;
  defaultEndDate: string;
  defaultCurrency: string;
  userRole?: string | null;
  activeRun: CFOAgentRunSummary | null;
  selectedRunId?: string | null;
  demoModeEnabled?: boolean;
  submitting: boolean;
  cancelling: boolean;
  error: string | null;
  prefillObjective?: string;
  onStartRun: (payload: CFOAgentRunCreateRequest) => Promise<void>;
  onCancelRun: (runId: string) => Promise<void>;
  onSelectActiveRun?: (runId: string) => void;
}

const PRESETS: Array<{
  id: string;
  label: string;
  objective: string;
  decision?: { category: string; change_pct: number };
}> = [
  {
    id: "profit_drop",
    label: "ليه الربح قل؟ / Why did profit drop?",
    objective: "ليه الربح قل؟",
  },
  {
    id: "cut_marketing",
    label: "نقلل التسويق 15%؟ / Cut Marketing 15%?",
    objective: "نقلل التسويق 15%؟",
    decision: { category: "Marketing", change_pct: -15 },
  },
];

export const ObjectiveLauncher: React.FC<ObjectiveLauncherProps> = ({
  defaultStartDate,
  defaultEndDate,
  defaultCurrency,
  userRole,
  activeRun,
  selectedRunId = null,
  demoModeEnabled = false,
  submitting,
  cancelling,
  error,
  prefillObjective,
  onStartRun,
  onCancelRun,
  onSelectActiveRun,
}) => {
  const [objective, setObjective] = useState(prefillObjective || "ليه الربح قل؟");
  const [startDate, setStartDate] = useState(defaultStartDate);
  const [endDate, setEndDate] = useState(defaultEndDate);
  const [currency, setCurrency] = useState(defaultCurrency || "EGP");
  const [allowFallback, setAllowFallback] = useState(true);
  const [useDecision, setUseDecision] = useState(false);
  const [decisionCategory, setDecisionCategory] = useState("Marketing");
  const [decisionChangePct, setDecisionChangePct] = useState<string>("-15");
  const [plantWrongNumber, setPlantWrongNumber] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  useEffect(() => {
    setStartDate(defaultStartDate);
    setEndDate(defaultEndDate);
  }, [defaultStartDate, defaultEndDate]);

  useEffect(() => {
    if (defaultCurrency) {
      setCurrency(defaultCurrency);
    }
  }, [defaultCurrency]);

  useEffect(() => {
    if (prefillObjective && prefillObjective.trim()) {
      setObjective(prefillObjective);
    }
  }, [prefillObjective]);

  const allowedToRun = canRunAgent(userRole);
  const runIsActive = shouldPollRun(activeRun);
  const dateError = validateDateWindow(startDate, endDate);

  const handleApplyPreset = (preset: (typeof PRESETS)[number]) => {
    setObjective(preset.objective);
    setLocalError(null);
    if (preset.decision) {
      setUseDecision(true);
      setDecisionCategory(preset.decision.category);
      setDecisionChangePct(String(preset.decision.change_pct));
    } else {
      setUseDecision(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLocalError(null);

    if (!allowedToRun) {
      setLocalError("Your role is read-only. Analyst, Admin, or Owner permission is required.");
      return;
    }

    if (runIsActive) {
      setLocalError(
        "An investigation is already queued or running for this company. Wait for it to finish or cancel it before starting another."
      );
      return;
    }

    const cleanedObjective = objective.trim();
    if (cleanedObjective.length < 2) {
      setLocalError("Please enter an investigation objective (at least 2 characters).");
      return;
    }

    if (dateError) {
      setLocalError(dateError);
      return;
    }

    let decisionPayload: CFOAgentRunCreateRequest["decision"] = null;
    if (useDecision) {
      const cat = decisionCategory.trim();
      const pctNum = Number(decisionChangePct);
      if (!cat) {
        setLocalError("Decision category is required when structured decision modeling is enabled.");
        return;
      }
      if (!Number.isFinite(pctNum) || pctNum < -100 || pctNum > 100) {
        setLocalError("Decision change percentage must be between -100 and 100.");
        return;
      }
      decisionPayload = { category: cat, change_pct: pctNum };
    }

    const payload: CFOAgentRunCreateRequest = {
      objective: cleanedObjective,
      start_date: startDate,
      end_date: endDate,
      currency: currency.trim().toUpperCase(),
      allow_deterministic_fallback: allowFallback,
      decision: decisionPayload,
      ...(demoModeEnabled && plantWrongNumber ? { demo_plant_wrong_number: true } : {}),
    };

    await onStartRun(payload);
  };

  const displayError = localError || error;

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4 text-blue-600" />
          <h2 className="text-sm font-semibold text-slate-900">Launch CFO Investigation</h2>
          <Badge variant="info">Deterministic + Local AI</Badge>
        </div>
        {!allowedToRun && (
          <Badge variant="warning">
            <Lock className="h-3 w-3" /> Read-only ({userRole || "viewer"})
          </Badge>
        )}
      </div>

      {/* Quick Presets */}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <span className="text-[11px] font-medium text-slate-500">Quick prompts:</span>
        {PRESETS.map((preset) => (
          <button
            key={preset.id}
            type="button"
            disabled={!allowedToRun || submitting}
            onClick={() => handleApplyPreset(preset)}
            className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
            dir="auto"
          >
            {preset.label}
          </button>
        ))}
      </div>

      <form onSubmit={handleSubmit} className="mt-4 space-y-4">
        <div>
          <label
            htmlFor="cfo-objective-input"
            className="block text-xs font-semibold text-slate-700"
          >
            Executive Question or Decision Objective
          </label>
          <textarea
            id="cfo-objective-input"
            rows={2}
            dir="auto"
            maxLength={1000}
            value={objective}
            onChange={(e) => setObjective(e.target.value)}
            disabled={!allowedToRun || submitting}
            placeholder="Example: Why did net profit decrease in December compared to November, or should we reduce Marketing by 15%?"
            className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20 disabled:bg-slate-50"
          />
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div>
            <label htmlFor="cfo-start-date" className="block text-xs font-semibold text-slate-700">
              Period Start
            </label>
            <input
              id="cfo-start-date"
              type="date"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
              disabled={!allowedToRun || submitting}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs text-slate-800 focus:border-blue-500 focus:outline-none disabled:bg-slate-50"
            />
          </div>
          <div>
            <label htmlFor="cfo-end-date" className="block text-xs font-semibold text-slate-700">
              Period End
            </label>
            <input
              id="cfo-end-date"
              type="date"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
              disabled={!allowedToRun || submitting}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs text-slate-800 focus:border-blue-500 focus:outline-none disabled:bg-slate-50"
            />
          </div>
          <div>
            <label htmlFor="cfo-currency" className="block text-xs font-semibold text-slate-700">
              Currency (ISO)
            </label>
            <select
              id="cfo-currency"
              value={currency}
              onChange={(e) => setCurrency(e.target.value)}
              disabled={!allowedToRun || submitting}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 font-mono text-xs font-semibold text-slate-800 focus:border-blue-500 focus:outline-none disabled:bg-slate-50"
            >
              {SUPPORTED_CURRENCIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Optional Structured Decision */}
        <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <label className="inline-flex items-center gap-2 text-xs font-semibold text-slate-700">
              <input
                type="checkbox"
                checked={useDecision}
                onChange={(e) => setUseDecision(e.target.checked)}
                disabled={!allowedToRun || submitting}
                className="h-4 w-4 rounded border-slate-300"
              />
              <SlidersHorizontal className="h-3.5 w-3.5 text-slate-500" />
              Attach Structured Budget Decision (for Boardroom & Simulation)
            </label>

            <label className="inline-flex items-center gap-2 text-xs text-slate-600">
              <input
                type="checkbox"
                checked={allowFallback}
                onChange={(e) => setAllowFallback(e.target.checked)}
                disabled={!allowedToRun || submitting}
                className="h-4 w-4 rounded border-slate-300"
              />
              Allow deterministic fallback if Local AI is offline
            </label>
          </div>

          {useDecision && (
            <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="block text-[11px] font-medium text-slate-600">
                  Target Expense Category / Department
                </label>
                <input
                  type="text"
                  value={decisionCategory}
                  onChange={(e) => setDecisionCategory(e.target.value)}
                  disabled={!allowedToRun || submitting}
                  placeholder="Marketing"
                  className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs text-slate-800"
                />
              </div>
              <div>
                <label className="block text-[11px] font-medium text-slate-600">
                  Proposed Change % (-100 to +100)
                </label>
                <input
                  type="number"
                  min={-100}
                  max={100}
                  step="1"
                  value={decisionChangePct}
                  onChange={(e) => setDecisionChangePct(e.target.value)}
                  disabled={!allowedToRun || submitting}
                  className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-mono text-xs text-slate-800"
                />
              </div>
            </div>
          )}

          {demoModeEnabled && (
            <div className="mt-2.5 border-t border-slate-200 pt-2">
              <label className="inline-flex items-center gap-2 text-xs font-medium text-amber-800">
                <input
                  type="checkbox"
                  checked={plantWrongNumber}
                  onChange={(e) => setPlantWrongNumber(e.target.checked)}
                  disabled={!allowedToRun || submitting}
                  className="h-4 w-4 rounded border-amber-400"
                />
                Demo Mode (?demo=1): Plant unverified number to demonstrate Pure-Code Verifier rejection
              </label>
            </div>
          )}
        </div>

        {runIsActive && activeRun && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-blue-200 bg-blue-50 px-3 py-2 text-xs text-blue-900">
            <div className="min-w-0 flex-1">
              <span className="font-semibold">
                Active investigation ({activeRun.status}):
              </span>{" "}
              <span className="truncate" dir="auto">
                {activeRun.objective}
              </span>
            </div>
            {onSelectActiveRun && selectedRunId !== activeRun.id && (
              <button
                type="button"
                onClick={() => onSelectActiveRun(activeRun.id)}
                className="shrink-0 rounded border border-blue-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-blue-800 hover:bg-blue-100"
              >
                View Active Run
              </button>
            )}
          </div>
        )}

        {displayError && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800"
          >
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
            <span>{displayError}</span>
          </div>
        )}

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="text-[11px] text-slate-500">
            One active investigation per company is enforced. Max reporting window: 366 days.
          </div>
          <div className="flex items-center gap-2">
            {runIsActive && activeRun && allowedToRun && (
              <button
                type="button"
                disabled={cancelling}
                onClick={() => onCancelRun(activeRun.id)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-rose-300 bg-white px-3.5 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-50 disabled:opacity-50"
              >
                <Square className="h-3.5 w-3.5" />
                {cancelling ? "Cancelling..." : "Cancel Run"}
              </button>
            )}
            <button
              type="submit"
              disabled={!allowedToRun || submitting || runIsActive || Boolean(dateError)}
              className="inline-flex items-center gap-2 rounded-lg bg-navy-900 px-4 py-2 text-xs font-semibold text-white hover:bg-navy-800 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" />
              {submitting
                ? "Starting..."
                : runIsActive
                  ? "Investigation Running..."
                  : "Start Investigation"}
            </button>
          </div>
        </div>
      </form>
    </section>
  );
};
