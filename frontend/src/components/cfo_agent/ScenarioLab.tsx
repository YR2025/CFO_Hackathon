import React, { useEffect, useState } from "react";
import {
  Area,
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AlertTriangle, FlaskConical, Play } from "lucide-react";
import { Badge } from "../ui/Badge";
import { EmptyState, ErrorState } from "../ui/States";
import { formatCurrency, formatPercent, formatSignedCurrency, toNumber } from "../../lib/format";
import type {
  BudgetChannelInput,
  CFOAgentResultType,
  CFOAgentScenarioType,
  ToolResult,
} from "../../types/api";
import {
  SUPPORTED_CURRENCIES,
  buildForecastChartData,
  buildMonteCarloHistogramData,
  classifyToolResultType,
  getValidParetoDimensions,
  normalizeParetoDimension,
  resultTypeBadgeVariant,
  resultTypeLabel,
  sanitizeScenarioPayload,
  type ParetoDimension,
  type ParetoMetric,
} from "./helpers";

export const SUPPORTED_SCENARIOS: ReadonlyArray<{
  id: CFOAgentScenarioType;
  label: string;
  classification: CFOAgentResultType;
  description: string;
}> = [
  {
    id: "what_if",
    label: "What-If Multi-Lever",
    classification: "simulated",
    description: "Model revenue growth and expense shocks with explicit marketing elasticity rho.",
  },
  {
    id: "monte_carlo",
    label: "Monte Carlo Risk",
    classification: "simulated",
    description: "Reproducible profit distribution (n=5000, seed=42) and target shortfall risk.",
  },
  {
    id: "forecast",
    label: "Holt Forecast (CI80)",
    classification: "estimated",
    description: "Holt linear trend projection with approximate 80% confidence interval.",
  },
  {
    id: "lp",
    label: "Budget Optimization (LP)",
    classification: "simulated",
    description: "Bounded single-budget linear allocation across channels with shadow price.",
  },
  {
    id: "sensitivity",
    label: "Sensitivity Tornado",
    classification: "simulated",
    description: "One-at-a-time +/-delta% profit driver sensitivity ranking.",
  },
  {
    id: "pareto",
    label: "Pareto 80/20",
    classification: "actual",
    description: "Deterministic 80/20 concentration ranking over posted expenses or revenue.",
  },
  {
    id: "spc",
    label: "SPC I-MR Control",
    classification: "actual",
    description: "Statistical Process Control chart with mean +/- 2.66 * MR_bar limits.",
  },
  {
    id: "roi",
    label: "Channel ROI",
    classification: "estimated",
    description: "Posted channel spend paired with explicit assumed return coefficient.",
  },
];

interface ScenarioLabProps {
  defaultStartDate: string;
  defaultEndDate: string;
  defaultCurrency: string;
  initialScenarioType?: CFOAgentScenarioType;
  running: boolean;
  error: string | null;
  result: ToolResult | null;
  onRunScenario: (
    scenarioType: CFOAgentScenarioType,
    payload: Record<string, unknown>
  ) => Promise<void>;
}

const DEFAULT_CHANNELS: BudgetChannelInput[] = [
  { name: "Digital", return_per_unit: 2.9, low: 40, high: 90 },
  { name: "Partnerships", return_per_unit: 3.4, low: 30, high: 100 },
  { name: "Events", return_per_unit: 1.8, low: 20, high: 60 },
];

export const ScenarioLab: React.FC<ScenarioLabProps> = ({
  defaultStartDate,
  defaultEndDate,
  defaultCurrency,
  initialScenarioType = "what_if",
  running,
  error,
  result,
  onRunScenario,
}) => {
  const [scenarioType, setScenarioType] = useState<CFOAgentScenarioType>(initialScenarioType);
  const [startDate, setStartDate] = useState(defaultStartDate);
  const [endDate, setEndDate] = useState(defaultEndDate);
  const [currency, setCurrency] = useState(defaultCurrency || "EGP");

  // What-If & Sensitivity
  const [revGrowthPct, setRevGrowthPct] = useState(0);
  const [mktChangePct, setMktChangePct] = useState(-15);
  const [salChangePct, setSalChangePct] = useState(0);
  const [otherChangePct, setOtherChangePct] = useState(0);
  const [rho, setRho] = useState(1.6);
  const [deltaPct, setDeltaPct] = useState(10);

  // Monte Carlo
  const [mcN, setMcN] = useState(5000);
  const [mcSeed, setMcSeed] = useState(42);
  const [mcTarget, setMcTarget] = useState("");

  // Forecast
  const [fcMetric, setFcMetric] = useState<"revenue" | "expenses" | "net_profit">("revenue");
  const [fcHorizon, setFcHorizon] = useState(3);
  const [fcAlpha, setFcAlpha] = useState(0.5);
  const [fcBeta, setFcBeta] = useState(0.3);

  // LP Budget Optimize
  const [lpTotal, setLpTotal] = useState(215);
  const [lpChannels, setLpChannels] = useState<BudgetChannelInput[]>(DEFAULT_CHANNELS);

  // Pareto
  const [paretoMetric, setParetoMetric] = useState<ParetoMetric>("expenses");
  const [paretoDim, setParetoDim] = useState<ParetoDimension>("category");
  const [paretoThreshold, setParetoThreshold] = useState(80);
  const validParetoDimensions = getValidParetoDimensions(paretoMetric);

  // SPC
  const [spcMetric, setSpcMetric] = useState<"expenses" | "revenue" | "net_profit">("expenses");
  const [spcCategory, setSpcCategory] = useState("");

  // ROI
  const [roiChannel, setRoiChannel] = useState("Marketing");
  const [roiCoeff, setRoiCoeff] = useState(1.6);

  useEffect(() => {
    setStartDate(defaultStartDate);
    setEndDate(defaultEndDate);
  }, [defaultStartDate, defaultEndDate]);

  useEffect(() => {
    if (defaultCurrency) setCurrency(defaultCurrency);
  }, [defaultCurrency]);

  const activeScenarioMeta =
    SUPPORTED_SCENARIOS.find((s) => s.id === scenarioType) ?? SUPPORTED_SCENARIOS[0];

  const handleRun = async (e: React.FormEvent) => {
    e.preventDefault();
    const ccy = currency.trim().toUpperCase();

    let rawPayload: Record<string, unknown> = { currency: ccy };
    switch (scenarioType) {
      case "what_if":
        rawPayload = {
          start_date: startDate || undefined,
          end_date: endDate || undefined,
          currency: ccy,
          revenue_growth_pct: revGrowthPct,
          marketing_change_pct: mktChangePct,
          salaries_change_pct: salChangePct,
          other_expenses_change_pct: otherChangePct,
          revenue_coefficient: rho,
        };
        break;
      case "monte_carlo":
        rawPayload = {
          start_date: startDate || undefined,
          end_date: endDate || undefined,
          currency: ccy,
          n: mcN,
          seed: mcSeed,
          target: mcTarget.trim() !== "" ? Number(mcTarget) : undefined,
        };
        break;
      case "forecast":
        rawPayload = {
          start_date: startDate || undefined,
          end_date: endDate || undefined,
          currency: ccy,
          metric: fcMetric,
          horizon: fcHorizon,
          alpha: fcAlpha,
          beta: fcBeta,
        };
        break;
      case "lp":
        rawPayload = {
          currency: ccy,
          total: lpTotal,
          channels: lpChannels,
        };
        break;
      case "sensitivity":
        rawPayload = {
          start_date: startDate || undefined,
          end_date: endDate || undefined,
          currency: ccy,
          delta_pct: deltaPct,
          revenue_coefficient: rho,
        };
        break;
      case "pareto":
        rawPayload = {
          start_date: startDate,
          end_date: endDate,
          currency: ccy,
          metric: paretoMetric,
          dimension: normalizeParetoDimension(paretoMetric, paretoDim),
          threshold_pct: paretoThreshold,
        };
        break;
      case "spc":
        rawPayload = {
          start_date: startDate || undefined,
          end_date: endDate || undefined,
          currency: ccy,
          metric: spcMetric,
          category: spcCategory.trim() || undefined,
        };
        break;
      case "roi":
        rawPayload = {
          start_date: startDate || undefined,
          end_date: endDate || undefined,
          currency: ccy,
          channel: roiChannel.trim() || "Marketing",
          return_coefficient: roiCoeff,
        };
        break;
    }

    await onRunScenario(scenarioType, sanitizeScenarioPayload(rawPayload));
  };

  const resultCurrency = result?.currency || currency;
  const resultType = result
    ? classifyToolResultType(result.tool_name, result.data)
    : activeScenarioMeta.classification;

  return (
    <div className="space-y-6">
      {/* Selector & Parameter Form */}
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <FlaskConical className="h-4 w-4 text-blue-600" />
            <h2 className="text-sm font-semibold text-slate-900">
              Deterministic Scenario & OR Lab
            </h2>
          </div>
          <Badge variant={resultTypeBadgeVariant(activeScenarioMeta.classification)}>
            {resultTypeLabel(activeScenarioMeta.classification)} MODEL
          </Badge>
        </div>

        {/* Supported Scenario Tabs */}
        <div className="mt-3 flex flex-wrap gap-1.5">
          {SUPPORTED_SCENARIOS.map((sc) => (
            <button
              key={sc.id}
              type="button"
              onClick={() => setScenarioType(sc.id)}
              className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                scenarioType === sc.id
                  ? "bg-navy-900 text-white"
                  : "border border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100"
              }`}
            >
              {sc.label}
            </button>
          ))}
        </div>

        <p className="mt-2 text-xs text-slate-600">{activeScenarioMeta.description}</p>

        <form onSubmit={handleRun} className="mt-4 space-y-4">
          {/* Common Period & Currency */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div>
              <label className="block text-xs font-semibold text-slate-700">Period Start</label>
              <input
                type="date"
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700">Period End</label>
              <input
                type="date"
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700">Currency</label>
              <select
                value={currency}
                onChange={(e) => setCurrency(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-mono text-xs font-semibold"
              >
                {SUPPORTED_CURRENCIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Scenario-Specific Controls */}
          {scenarioType === "what_if" && (
            <div className="grid grid-cols-1 gap-4 rounded-lg border border-slate-200 bg-slate-50 p-4 sm:grid-cols-2 lg:grid-cols-5 text-xs">
              <label className="block">
                <span className="font-semibold text-slate-700">
                  Revenue Growth ({revGrowthPct}%)
                </span>
                <input
                  type="range"
                  min={-50}
                  max={50}
                  step={1}
                  value={revGrowthPct}
                  onChange={(e) => setRevGrowthPct(Number(e.target.value))}
                  className="mt-2 w-full"
                />
              </label>
              <label className="block">
                <span className="font-semibold text-slate-700">
                  Marketing Change ({mktChangePct}%)
                </span>
                <input
                  type="range"
                  min={-50}
                  max={50}
                  step={1}
                  value={mktChangePct}
                  onChange={(e) => setMktChangePct(Number(e.target.value))}
                  className="mt-2 w-full"
                />
              </label>
              <label className="block">
                <span className="font-semibold text-slate-700">
                  Salaries Change ({salChangePct}%)
                </span>
                <input
                  type="range"
                  min={-50}
                  max={50}
                  step={1}
                  value={salChangePct}
                  onChange={(e) => setSalChangePct(Number(e.target.value))}
                  className="mt-2 w-full"
                />
              </label>
              <label className="block">
                <span className="font-semibold text-slate-700">
                  Other Expenses ({otherChangePct}%)
                </span>
                <input
                  type="range"
                  min={-50}
                  max={50}
                  step={1}
                  value={otherChangePct}
                  onChange={(e) => setOtherChangePct(Number(e.target.value))}
                  className="mt-2 w-full"
                />
              </label>
              <label className="block">
                <span className="font-semibold text-slate-700">Elasticity ρ ({rho})</span>
                <input
                  type="number"
                  step="0.1"
                  min={-10}
                  max={10}
                  value={rho}
                  onChange={(e) => setRho(Number(e.target.value))}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1 font-mono"
                />
              </label>
            </div>
          )}

          {scenarioType === "monte_carlo" && (
            <div className="grid grid-cols-1 gap-3 rounded-lg border border-slate-200 bg-slate-50 p-4 sm:grid-cols-3 text-xs">
              <div>
                <label className="block font-semibold text-slate-700">Iterations (n)</label>
                <input
                  type="number"
                  min={100}
                  max={20000}
                  value={mcN}
                  onChange={(e) => setMcN(Number(e.target.value))}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 font-mono"
                />
              </div>
              <div>
                <label className="block font-semibold text-slate-700">Seed</label>
                <input
                  type="number"
                  min={0}
                  value={mcSeed}
                  onChange={(e) => setMcSeed(Number(e.target.value))}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 font-mono"
                />
              </div>
              <div>
                <label className="block font-semibold text-slate-700">
                  Profit Target (optional)
                </label>
                <input
                  type="number"
                  placeholder="Defaults to baseline profit"
                  value={mcTarget}
                  onChange={(e) => setMcTarget(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 font-mono"
                />
              </div>
            </div>
          )}

          {scenarioType === "forecast" && (
            <div className="grid grid-cols-1 gap-3 rounded-lg border border-slate-200 bg-slate-50 p-4 sm:grid-cols-4 text-xs">
              <div>
                <label className="block font-semibold text-slate-700">Metric</label>
                <select
                  value={fcMetric}
                  onChange={(e) =>
                    setFcMetric(e.target.value as "revenue" | "expenses" | "net_profit")
                  }
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5"
                >
                  <option value="revenue">Revenue</option>
                  <option value="expenses">Expenses</option>
                  <option value="net_profit">Net Profit</option>
                </select>
              </div>
              <div>
                <label className="block font-semibold text-slate-700">Horizon (months)</label>
                <input
                  type="number"
                  min={1}
                  max={12}
                  value={fcHorizon}
                  onChange={(e) => setFcHorizon(Number(e.target.value))}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 font-mono"
                />
              </div>
              <div>
                <label className="block font-semibold text-slate-700">Alpha (0..1)</label>
                <input
                  type="number"
                  min={0.05}
                  max={0.95}
                  step={0.05}
                  value={fcAlpha}
                  onChange={(e) => setFcAlpha(Number(e.target.value))}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 font-mono"
                />
              </div>
              <div>
                <label className="block font-semibold text-slate-700">Beta (0..1)</label>
                <input
                  type="number"
                  min={0.05}
                  max={0.95}
                  step={0.05}
                  value={fcBeta}
                  onChange={(e) => setFcBeta(Number(e.target.value))}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 font-mono"
                />
              </div>
            </div>
          )}

          {scenarioType === "lp" && (
            <div className="space-y-3 rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs">
              <div className="max-w-xs">
                <label className="block font-semibold text-slate-700">Total Budget</label>
                <input
                  type="number"
                  min={1}
                  step="1"
                  value={lpTotal}
                  onChange={(e) => setLpTotal(Number(e.target.value))}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 font-mono"
                />
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left">
                  <thead className="text-[11px] uppercase text-slate-500">
                    <tr>
                      <th className="py-1 pr-2">Channel</th>
                      <th className="py-1 pr-2">Return / Unit</th>
                      <th className="py-1 pr-2">Min (Low)</th>
                      <th className="py-1">Max (High)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200">
                    {lpChannels.map((ch, idx) => (
                      <tr key={idx}>
                        <td className="py-1.5 pr-2">
                          <input
                            type="text"
                            value={ch.name}
                            onChange={(e) => {
                              const next = [...lpChannels];
                              next[idx] = { ...ch, name: e.target.value };
                              setLpChannels(next);
                            }}
                            className="w-full rounded border border-slate-300 bg-white px-2 py-1"
                          />
                        </td>
                        <td className="py-1.5 pr-2">
                          <input
                            type="number"
                            step="0.1"
                            value={ch.return_per_unit}
                            onChange={(e) => {
                              const next = [...lpChannels];
                              next[idx] = { ...ch, return_per_unit: Number(e.target.value) };
                              setLpChannels(next);
                            }}
                            className="w-24 rounded border border-slate-300 bg-white px-2 py-1 font-mono"
                          />
                        </td>
                        <td className="py-1.5 pr-2">
                          <input
                            type="number"
                            min={0}
                            value={ch.low}
                            onChange={(e) => {
                              const next = [...lpChannels];
                              next[idx] = { ...ch, low: Number(e.target.value) };
                              setLpChannels(next);
                            }}
                            className="w-24 rounded border border-slate-300 bg-white px-2 py-1 font-mono"
                          />
                        </td>
                        <td className="py-1.5">
                          <input
                            type="number"
                            min={0}
                            value={ch.high}
                            onChange={(e) => {
                              const next = [...lpChannels];
                              next[idx] = { ...ch, high: Number(e.target.value) };
                              setLpChannels(next);
                            }}
                            className="w-24 rounded border border-slate-300 bg-white px-2 py-1 font-mono"
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {scenarioType === "sensitivity" && (
            <div className="grid grid-cols-1 gap-3 rounded-lg border border-slate-200 bg-slate-50 p-4 sm:grid-cols-2 text-xs">
              <div>
                <label className="block font-semibold text-slate-700">Shock Delta %</label>
                <input
                  type="number"
                  min={1}
                  max={100}
                  value={deltaPct}
                  onChange={(e) => setDeltaPct(Number(e.target.value))}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 font-mono"
                />
              </div>
              <div>
                <label className="block font-semibold text-slate-700">
                  Marketing Elasticity ρ
                </label>
                <input
                  type="number"
                  step="0.1"
                  value={rho}
                  onChange={(e) => setRho(Number(e.target.value))}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 font-mono"
                />
              </div>
            </div>
          )}

          {scenarioType === "pareto" && (
            <div className="grid grid-cols-1 gap-3 rounded-lg border border-slate-200 bg-slate-50 p-4 sm:grid-cols-3 text-xs">
              <div>
                <label className="block font-semibold text-slate-700">Metric</label>
                <select
                  aria-label="Pareto Metric"
                  value={paretoMetric}
                  onChange={(e) => {
                    const nextMetric = e.target.value as ParetoMetric;
                    setParetoMetric(nextMetric);
                    setParetoDim((prev) => normalizeParetoDimension(nextMetric, prev));
                  }}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5"
                >
                  <option value="expenses">Expenses</option>
                  <option value="revenue">Revenue</option>
                </select>
              </div>
              <div>
                <label className="block font-semibold text-slate-700">Dimension</label>
                <select
                  aria-label="Pareto Dimension"
                  value={normalizeParetoDimension(paretoMetric, paretoDim)}
                  onChange={(e) => setParetoDim(e.target.value as ParetoDimension)}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5"
                >
                  {validParetoDimensions.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block font-semibold text-slate-700">Threshold %</label>
                <input
                  type="number"
                  min={10}
                  max={100}
                  value={paretoThreshold}
                  onChange={(e) => setParetoThreshold(Number(e.target.value))}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 font-mono"
                />
              </div>
            </div>
          )}

          {scenarioType === "spc" && (
            <div className="grid grid-cols-1 gap-3 rounded-lg border border-slate-200 bg-slate-50 p-4 sm:grid-cols-2 text-xs">
              <div>
                <label className="block font-semibold text-slate-700">Metric</label>
                <select
                  value={spcMetric}
                  onChange={(e) =>
                    setSpcMetric(e.target.value as "expenses" | "revenue" | "net_profit")
                  }
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5"
                >
                  <option value="expenses">Expenses</option>
                  <option value="revenue">Revenue</option>
                  <option value="net_profit">Net Profit</option>
                </select>
              </div>
              <div>
                <label className="block font-semibold text-slate-700">
                  Category Filter (optional)
                </label>
                <input
                  type="text"
                  placeholder="e.g. Marketing"
                  value={spcCategory}
                  onChange={(e) => setSpcCategory(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5"
                />
              </div>
            </div>
          )}

          {scenarioType === "roi" && (
            <div className="grid grid-cols-1 gap-3 rounded-lg border border-slate-200 bg-slate-50 p-4 sm:grid-cols-2 text-xs">
              <div>
                <label className="block font-semibold text-slate-700">Channel / Category</label>
                <input
                  type="text"
                  value={roiChannel}
                  onChange={(e) => setRoiChannel(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5"
                />
              </div>
              <div>
                <label className="block font-semibold text-slate-700">
                  Assumed Return Coefficient (x)
                </label>
                <input
                  type="number"
                  min={0}
                  max={100}
                  step="0.1"
                  value={roiCoeff}
                  onChange={(e) => setRoiCoeff(Number(e.target.value))}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 font-mono"
                />
              </div>
            </div>
          )}

          {error && <ErrorState title="Scenario Request Failed" message={error} />}

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={running}
              className="inline-flex items-center gap-2 rounded-lg bg-navy-900 px-4 py-2 text-xs font-semibold text-white hover:bg-navy-800 disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" />
              {running ? "Running Scenario..." : `Run ${activeScenarioMeta.label}`}
            </button>
          </div>
        </form>
      </section>

      {/* Scenario Output */}
      {!result ? (
        <EmptyState
          title="No scenario executed yet"
          description="Select a scenario model above and run it to inspect deterministic, estimated, or simulated results with explicit assumptions."
        />
      ) : (
        <section className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-xs font-bold text-slate-900">
                {result.tool_name}
              </span>
              <Badge variant={resultTypeBadgeVariant(resultType)}>
                {resultTypeLabel(resultType)}
              </Badge>
              {result.ok ? (
                <Badge variant="success">OK</Badge>
              ) : (
                <Badge variant="danger">{result.error_code || "FAILED"}</Badge>
              )}
            </div>
            <div className="text-[11px] text-slate-500">
              {resultCurrency}
              {result.period
                ? ` · ${result.period.start_date} → ${result.period.end_date}`
                : ""}
            </div>
          </div>

          {!result.ok && (
            <div className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
              <div>
                <strong>{result.error_code || "Scenario Error"}:</strong>{" "}
                {result.error_message || "Scenario execution could not complete."}
              </div>
            </div>
          )}

          {result.summary && (
            <p className="text-xs leading-relaxed text-slate-800" dir="auto">
              {result.summary}
            </p>
          )}

          {result.warnings.length > 0 && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
              <div className="font-semibold">Assumptions & Warnings</div>
              <ul className="mt-1 list-disc space-y-0.5 pl-4">
                {result.warnings.map((w, idx) => (
                  <li key={idx}>{w}</li>
                ))}
              </ul>
            </div>
          )}

          {result.ok && (
            <ScenarioOutputVisuals result={result} currency={resultCurrency} />
          )}
        </section>
      )}
    </div>
  );
};

const ScenarioOutputVisuals: React.FC<{ result: ToolResult; currency: string }> = ({
  result,
  currency,
}) => {
  const data = result.data || {};

  if (result.tool_name === "what_if") {
    const baseline = (data.baseline || {}) as Record<string, string>;
    const projected = (data.projected || {}) as Record<string, string>;
    return (
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3 text-xs">
        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3.5">
          <div className="text-[11px] font-semibold uppercase text-slate-500">Baseline Profit</div>
          <div className="mt-1 text-lg font-bold tabular-nums text-slate-900">
            {formatCurrency(baseline.net_profit ?? (data.baseline_profit as string), currency)}
          </div>
          <div className="mt-1 text-[11px] text-slate-500">
            Rev: {formatCurrency(baseline.revenue, currency)} · Exp:{" "}
            {formatCurrency(baseline.total_expenses, currency)}
          </div>
        </div>
        <div className="rounded-lg border border-blue-200 bg-blue-50/70 p-3.5">
          <div className="text-[11px] font-semibold uppercase text-blue-700">
            Simulated Projected Profit
          </div>
          <div className="mt-1 text-lg font-bold tabular-nums text-blue-900">
            {formatCurrency(projected.net_profit ?? (data.projected_profit as string), currency)}
          </div>
          <div className="mt-1 text-[11px] text-blue-800">
            Rev: {formatCurrency(projected.revenue, currency)} · Exp:{" "}
            {formatCurrency(projected.total_expenses, currency)}
          </div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-3.5">
          <div className="text-[11px] font-semibold uppercase text-slate-500">
            Simulated Profit Delta
          </div>
          <div
            className={`mt-1 text-lg font-bold tabular-nums ${
              toNumber(data.profit_delta as string) >= 0 ? "text-emerald-700" : "text-rose-700"
            }`}
          >
            {formatSignedCurrency(data.profit_delta as string, currency)}
          </div>
          <div className="mt-1 text-[11px] text-slate-500">
            Change: {formatPercent(data.profit_delta_pct as string | null)}
          </div>
        </div>
      </div>
    );
  }

  if (result.tool_name === "monte_carlo") {
    const mcModel = buildMonteCarloHistogramData(data.histogram, data.target);
    const hasTarget = mcModel.targetValue !== null;
    const formattedTarget = hasTarget ? formatCurrency(mcModel.targetValue, currency) : null;

    return (
      <div className="space-y-4">
        <div
          className={`grid grid-cols-2 gap-3 text-xs ${
            hasTarget ? "sm:grid-cols-5" : "sm:grid-cols-4"
          }`}
        >
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-[11px] text-slate-500">P5 (Downside)</div>
            <div className="mt-1 font-bold tabular-nums text-rose-700">
              {formatCurrency(data.p5 as string, currency)}
            </div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-[11px] text-slate-500">Median (P50)</div>
            <div className="mt-1 font-bold tabular-nums text-slate-900">
              {formatCurrency(data.median as string, currency)}
            </div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-[11px] text-slate-500">P95 (Upside)</div>
            <div className="mt-1 font-bold tabular-nums text-emerald-700">
              {formatCurrency(data.p95 as string, currency)}
            </div>
          </div>
          {hasTarget && (
            <div className="rounded-lg border border-amber-300 bg-amber-50/70 p-3">
              <div className="text-[11px] text-amber-800">Profit Target</div>
              <div className="mt-1 font-bold tabular-nums text-amber-950">{formattedTarget}</div>
            </div>
          )}
          <div className="rounded-lg border border-amber-200 bg-amber-50 p-3">
            <div className="text-[11px] text-amber-800">P(Profit &lt; Target)</div>
            <div className="mt-1 font-bold tabular-nums text-amber-900">
              {formatPercent(data.prob_below_target_pct as string)}
            </div>
          </div>
        </div>

        {mcModel.bins.length > 0 && (
          <div className="space-y-2">
            {hasTarget && (
              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-600">
                <span>
                  Distribution across {mcModel.bins.length} profit bins ({currency})
                </span>
                <span className="font-semibold text-amber-800">
                  Target marker: {formattedTarget}
                  {mcModel.targetPosition === "below_min"
                    ? " (below lowest simulated bin)"
                    : mcModel.targetPosition === "above_max"
                      ? " (above highest simulated bin)"
                      : mcModel.targetBinLabel
                        ? ` (in bin ${mcModel.targetBinLabel})`
                        : ""}
                </span>
              </div>
            )}
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={mcModel.bins} margin={{ top: 18, right: 16, left: 4, bottom: 4 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="range" tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip
                    formatter={(val: unknown) => [String(val ?? 0), "Simulations"]}
                    labelFormatter={(label: unknown) => `Profit Bin: ${String(label)}`}
                  />
                  {mcModel.targetBinLabel && (
                    <ReferenceLine
                      x={mcModel.targetBinLabel}
                      stroke="#D97706"
                      strokeWidth={2}
                      strokeDasharray="4 4"
                      label={{
                        value: `Target (${formattedTarget})`,
                        position: "top",
                        fill: "#B45309",
                        fontSize: 11,
                      }}
                    />
                  )}
                  <Bar
                    dataKey="count"
                    name="Simulations"
                    fill="#2563EB"
                    isAnimationActive={false}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        )}
      </div>
    );
  }

  if (result.tool_name === "forecast") {
    const chartData = buildForecastChartData(data.history, data.forecasts);
    const rawForecastRows = Array.isArray(data.forecasts)
      ? (data.forecasts as Array<Record<string, string>>)
      : [];

    return (
      <div className="space-y-4">
        {chartData.length > 0 && (
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <ComposedChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="period" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip
                  formatter={(val: unknown, name: unknown) => {
                    if (Array.isArray(val) && val.length === 2) {
                      return [
                        `${formatCurrency(Number(val[0]), currency)} – ${formatCurrency(Number(val[1]), currency)}`,
                        "CI80 Interval",
                      ];
                    }
                    const numeric = typeof val === "number" ? val : Number(val);
                    if (Number.isFinite(numeric)) {
                      return [formatCurrency(numeric, currency), String(name ?? "")];
                    }
                    return [String(val ?? "—"), String(name ?? "")];
                  }}
                />
                <Area
                  type="monotone"
                  dataKey="ci80_band"
                  name="CI80 Interval"
                  stroke="none"
                  fill="#BFDBFE"
                  fillOpacity={0.45}
                  isAnimationActive={false}
                />
                <Line
                  type="monotone"
                  dataKey="ci80_high"
                  name="CI80 Upper"
                  stroke="#93C5FD"
                  strokeDasharray="3 3"
                  strokeWidth={1.25}
                  dot={false}
                  isAnimationActive={false}
                />
                <Line
                  type="monotone"
                  dataKey="ci80_low"
                  name="CI80 Lower"
                  stroke="#93C5FD"
                  strokeDasharray="3 3"
                  strokeWidth={1.25}
                  dot={false}
                  isAnimationActive={false}
                />
                <Line
                  type="monotone"
                  dataKey="actual"
                  name="Actual"
                  stroke="#0F172A"
                  strokeWidth={2}
                  isAnimationActive={false}
                />
                <Line
                  type="monotone"
                  dataKey="forecast"
                  name="Holt Forecast (Estimated)"
                  stroke="#2563EB"
                  strokeDasharray="5 5"
                  strokeWidth={2}
                  isAnimationActive={false}
                />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        )}

        {rawForecastRows.length > 0 && (
          <div className="overflow-x-auto rounded-lg border border-slate-200">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-[11px] uppercase text-slate-500">
                <tr>
                  <th className="px-3 py-2">Period</th>
                  <th className="px-3 py-2 text-right">Forecast</th>
                  <th className="px-3 py-2 text-right">CI80 Low</th>
                  <th className="px-3 py-2 text-right">CI80 High</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {rawForecastRows.map((row, idx) => (
                  <tr key={idx}>
                    <td className="px-3 py-2 font-medium">{row.period}</td>
                    <td className="px-3 py-2 text-right font-mono font-semibold">
                      {formatCurrency(row.forecast, currency)}
                    </td>
                    <td className="px-3 py-2 text-right font-mono text-slate-600">
                      {formatCurrency(row.ci80_low, currency)}
                    </td>
                    <td className="px-3 py-2 text-right font-mono text-slate-600">
                      {formatCurrency(row.ci80_high, currency)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    );
  }

  if (result.tool_name === "budget_optimize") {
    const channels = Array.isArray(data.channels)
      ? (data.channels as Array<Record<string, string>>)
      : [];
    return (
      <div className="space-y-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3 text-xs">
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-[11px] text-slate-500">Allocated / Total Budget</div>
            <div className="mt-1 font-bold tabular-nums text-slate-900">
              {String(data.allocated_total ?? "0")} / {String(data.total_budget ?? "0")} ({currency})
            </div>
          </div>
          <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3">
            <div className="text-[11px] text-emerald-800">Expected Return (Simulated)</div>
            <div className="mt-1 font-bold tabular-nums text-emerald-900">
              {String(data.expected_return ?? "0")}
            </div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-[11px] text-slate-500">Shadow Price (+1 Unit)</div>
            <div className="mt-1 font-bold tabular-nums text-slate-900">
              {String(data.shadow_price ?? "0")} ({String(data.marginal_channel || "None")})
            </div>
          </div>
        </div>

        <div className="overflow-x-auto rounded-lg border border-slate-200">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-[11px] uppercase text-slate-500">
              <tr>
                <th className="px-3 py-2">Channel</th>
                <th className="px-3 py-2 text-right">Return/Unit</th>
                <th className="px-3 py-2 text-right">Bounds [Low, High]</th>
                <th className="px-3 py-2 text-right">Optimal Allocation</th>
                <th className="px-3 py-2 text-right">Expected Return</th>
                <th className="px-3 py-2">Binding</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {channels.map((ch) => (
                <tr key={ch.name}>
                  <td className="px-3 py-2 font-semibold text-slate-900">{ch.name}</td>
                  <td className="px-3 py-2 text-right font-mono">{ch.return_per_unit}</td>
                  <td className="px-3 py-2 text-right font-mono text-slate-600">
                    [{ch.low}, {ch.high}]
                  </td>
                  <td className="px-3 py-2 text-right font-mono font-bold text-blue-700">
                    {ch.allocated}
                  </td>
                  <td className="px-3 py-2 text-right font-mono">{ch.expected_return}</td>
                  <td className="px-3 py-2">
                    <Badge variant="neutral">{ch.binding}</Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    );
  }

  if (result.tool_name === "sensitivity") {
    const factors = Array.isArray(data.factors)
      ? (data.factors as Array<Record<string, string | number>>)
      : [];
    return (
      <div className="overflow-x-auto rounded-lg border border-slate-200">
        <table className="w-full text-left text-xs">
          <thead className="bg-slate-50 text-[11px] uppercase text-slate-500">
            <tr>
              <th className="px-3 py-2">Rank</th>
              <th className="px-3 py-2">Driver</th>
              <th className="px-3 py-2 text-right">Impact (-{String(data.delta_pct)}%)</th>
              <th className="px-3 py-2 text-right">Impact (+{String(data.delta_pct)}%)</th>
              <th className="px-3 py-2 text-right">Total Swing</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {factors.map((f) => (
              <tr key={String(f.factor)}>
                <td className="px-3 py-2 font-mono">#{f.rank}</td>
                <td className="px-3 py-2 font-semibold text-slate-900">{f.factor}</td>
                <td className="px-3 py-2 text-right font-mono">
                  {formatSignedCurrency(f.impact_at_minus_pct as string, currency)}
                </td>
                <td className="px-3 py-2 text-right font-mono">
                  {formatSignedCurrency(f.impact_at_plus_pct as string, currency)}
                </td>
                <td className="px-3 py-2 text-right font-mono font-bold text-slate-900">
                  {formatCurrency(f.total_swing as string, currency)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  if (result.tool_name === "pareto") {
    const items = Array.isArray(data.items)
      ? (
          data.items as Array<{
            rank: number;
            name: string;
            amount: string;
            share_pct: string | null;
            cumulative_pct: string | null;
            in_vital_few: boolean;
          }>
        )
      : [];
    return (
      <div className="overflow-x-auto rounded-lg border border-slate-200">
        <table className="w-full text-left text-xs">
          <thead className="bg-slate-50 text-[11px] uppercase text-slate-500">
            <tr>
              <th className="px-3 py-2">Rank</th>
              <th className="px-3 py-2">Item</th>
              <th className="px-3 py-2 text-right">Amount</th>
              <th className="px-3 py-2 text-right">Share %</th>
              <th className="px-3 py-2 text-right">Cumulative %</th>
              <th className="px-3 py-2">80/20 Vital Few</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {items.map((it) => (
              <tr key={it.rank}>
                <td className="px-3 py-2 font-mono">#{it.rank}</td>
                <td className="px-3 py-2 font-semibold text-slate-900" dir="auto">
                  {it.name}
                </td>
                <td className="px-3 py-2 text-right font-mono">
                  {formatCurrency(it.amount, currency)}
                </td>
                <td className="px-3 py-2 text-right font-mono">{formatPercent(it.share_pct)}</td>
                <td className="px-3 py-2 text-right font-mono">
                  {formatPercent(it.cumulative_pct)}
                </td>
                <td className="px-3 py-2">
                  <Badge variant={it.in_vital_few ? "warning" : "neutral"}>
                    {it.in_vital_few ? "Vital Few" : "Remainder"}
                  </Badge>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  if (result.tool_name === "spc_check") {
    const points = Array.isArray(data.points)
      ? (data.points as Array<{ period: string; value: string; is_anomaly: boolean }>).map((p) => ({
          period: p.period,
          value: toNumber(p.value),
        }))
      : [];
    const ucl = toNumber(data.ucl as string);
    const lcl = toNumber(data.lcl as string);
    const mean = toNumber(data.mean as string);

    return (
      <div className="space-y-4">
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 text-xs">
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-[11px] text-slate-500">Baseline Mean (x̄)</div>
            <div className="mt-1 font-bold tabular-nums">{formatCurrency(mean, currency)}</div>
          </div>
          <div className="rounded-lg border border-rose-200 bg-rose-50 p-3">
            <div className="text-[11px] text-rose-700">UCL (+2.66·MR̄)</div>
            <div className="mt-1 font-bold tabular-nums text-rose-900">
              {formatCurrency(ucl, currency)}
            </div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-[11px] text-slate-500">LCL (-2.66·MR̄)</div>
            <div className="mt-1 font-bold tabular-nums">{formatCurrency(lcl, currency)}</div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="text-[11px] text-slate-500">Anomalies Detected</div>
            <div className="mt-1 font-bold tabular-nums">{String(data.anomaly_count ?? 0)}</div>
          </div>
        </div>

        {points.length > 0 && (
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={points}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="period" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <ReferenceLine y={ucl} stroke="#E11D48" strokeDasharray="4 4" label="UCL" />
                <ReferenceLine y={mean} stroke="#64748B" strokeDasharray="2 2" label="Mean" />
                <ReferenceLine y={lcl} stroke="#E11D48" strokeDasharray="4 4" label="LCL" />
                <Line
                  type="monotone"
                  dataKey="value"
                  stroke="#0F172A"
                  strokeWidth={2}
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
      </div>
    );
  }

  if (result.tool_name === "roi_analysis") {
    return (
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 text-xs">
        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
          <div className="text-[11px] text-slate-500">Posted Spend ({String(data.channel)})</div>
          <div className="mt-1 font-bold tabular-nums">
            {formatCurrency(data.spend as string, currency)}
          </div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
          <div className="text-[11px] text-slate-500">Assumed Coefficient</div>
          <div className="mt-1 font-bold tabular-nums">{String(data.return_coefficient)}x</div>
        </div>
        <div className="rounded-lg border border-blue-200 bg-blue-50 p-3">
          <div className="text-[11px] text-blue-700">Estimated Return</div>
          <div className="mt-1 font-bold tabular-nums text-blue-900">
            {formatCurrency(data.estimated_return as string, currency)}
          </div>
        </div>
        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
          <div className="text-[11px] text-slate-500">Estimated ROI %</div>
          <div className="mt-1 font-bold tabular-nums">
            {formatPercent(data.roi_pct as string | null)}
          </div>
        </div>
      </div>
    );
  }

  return (
    <pre className="overflow-x-auto rounded-lg border border-slate-200 bg-slate-900 p-3 font-mono text-[11px] text-slate-100">
      {JSON.stringify(data, null, 2)}
    </pre>
  );
};
