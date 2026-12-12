import React from "react";
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  CheckCircle2,
  FileSearch,
  FlaskConical,
  Scale,
  ShieldAlert,
  Users,
  XCircle,
} from "lucide-react";
import { Badge } from "../ui/Badge";
import { EmptyState } from "../ui/States";
import { EvidenceText } from "./EvidenceText";
import type { AgentClaim, Memo, VerifierEvent } from "../../types/api";

interface BoardroomPanelProps {
  runId: string | null;
  agents: AgentClaim[];
  memo: Memo | null;
  verifierEvents: VerifierEvent[];
  demoModeEnabled?: boolean;
  canRun?: boolean;
  hasActiveRun?: boolean;
  onOpenEvidence: (runId: string, evidenceId: string) => void;
  onTriggerDemoWrongNumber?: () => void;
}

const ROLE_META: Record<
  AgentClaim["role"],
  { title: string; subtitle: string; accent: string }
> = {
  cfo: {
    title: "CFO",
    subtitle: "Profitability & Budget Discipline",
    accent: "border-t-slate-800",
  },
  growth: {
    title: "Growth",
    subtitle: "Revenue Trajectory & ROI",
    accent: "border-t-blue-600",
  },
  risk: {
    title: "Risk",
    subtitle: "Downside & Volatility (Devil's Advocate)",
    accent: "border-t-amber-600",
  },
  operations: {
    title: "Operations",
    subtitle: "Efficiency & Resource Allocation",
    accent: "border-t-emerald-600",
  },
};

function StanceBadge({ stance }: { stance: AgentClaim["stance"] }) {
  if (stance === "support") {
    return (
      <Badge variant="success">
        <ArrowUp className="h-3 w-3" /> Support
      </Badge>
    );
  }
  if (stance === "oppose") {
    return (
      <Badge variant="danger">
        <ArrowDown className="h-3 w-3" /> Oppose
      </Badge>
    );
  }
  if (stance === "caution") {
    return (
      <Badge variant="warning">
        <AlertTriangle className="h-3 w-3" /> Caution
      </Badge>
    );
  }
  return (
    <Badge variant="info">
      <Scale className="h-3 w-3" /> Alternative
    </Badge>
  );
}

export const BoardroomPanel: React.FC<BoardroomPanelProps> = ({
  runId,
  agents,
  memo,
  verifierEvents,
  demoModeEnabled = false,
  canRun = false,
  hasActiveRun = false,
  onOpenEvidence,
  onTriggerDemoWrongNumber,
}) => {
  const hasContent = agents.length > 0 || memo !== null || verifierEvents.length > 0;

  return (
    <section className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Users className="h-4 w-4 text-slate-700" />
          <h3 className="text-sm font-semibold text-slate-900">
            Executive Boardroom Debate & Evidence Verifier
          </h3>
        </div>
        {demoModeEnabled && canRun && onTriggerDemoWrongNumber && (
          <button
            type="button"
            disabled={hasActiveRun}
            onClick={onTriggerDemoWrongNumber}
            className="inline-flex items-center gap-1.5 rounded-lg border border-amber-300 bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-900 hover:bg-amber-100 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <FlaskConical className="h-3.5 w-3.5" />
            Demo: Plant Unverified Number
          </button>
        )}
      </div>

      {!hasContent ? (
        <EmptyState
          title="No Boardroom deliberation available yet"
          description="Complete an investigation to inspect multi-role agent positions (CFO, Growth, Risk, Operations), the Moderator Memo, and Evidence Verifier audit checks."
        />
      ) : (
        <>
          {/* Moderator Memo */}
          {memo && (
            <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                    Moderator Synthesis Memo
                  </div>
                  <p className="mt-1 text-sm font-semibold text-slate-900" dir="auto">
                    {memo.recommendation}
                  </p>
                </div>
                <div className="flex items-center gap-3 text-xs tabular-nums">
                  <div className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-center">
                    <div className="text-[10px] uppercase text-slate-500">Consensus</div>
                    <div className="font-bold text-slate-900">{memo.consensus_pct}%</div>
                  </div>
                  <div className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-center">
                    <div className="text-[10px] uppercase text-slate-500">Confidence</div>
                    <div className="font-bold text-slate-900">
                      {Math.round(memo.confidence * 100)}%
                    </div>
                  </div>
                </div>
              </div>

              <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-3 text-xs">
                <div className="rounded-lg border border-emerald-200 bg-white p-3">
                  <div className="font-semibold text-emerald-800">Agreed Points</div>
                  {memo.agreed.length === 0 ? (
                    <p className="mt-1 text-slate-400">None recorded</p>
                  ) : (
                    <ul className="mt-1 list-disc space-y-1 pl-4 text-slate-700">
                      {memo.agreed.map((item, idx) => (
                        <li key={idx} dir="auto">
                          {item}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
                <div className="rounded-lg border border-rose-200 bg-white p-3">
                  <div className="font-semibold text-rose-800">Disagreements</div>
                  {memo.disagreements.length === 0 ? (
                    <p className="mt-1 text-slate-400">No unresolved disagreements</p>
                  ) : (
                    <ul className="mt-1 list-disc space-y-1 pl-4 text-slate-700">
                      {memo.disagreements.map((item, idx) => (
                        <li key={idx} dir="auto">
                          {item}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
                <div className="rounded-lg border border-amber-200 bg-white p-3">
                  <div className="font-semibold text-amber-900">Explicit Assumptions</div>
                  {memo.assumptions.length === 0 ? (
                    <p className="mt-1 text-slate-400">No explicit modeling assumptions</p>
                  ) : (
                    <ul className="mt-1 list-disc space-y-1 pl-4 text-slate-700">
                      {memo.assumptions.map((item, idx) => (
                        <li key={idx} dir="auto">
                          {item}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>

              {memo.coefficient_scan && memo.coefficient_scan.length > 0 && (
                <div className="mt-3 rounded-lg border border-slate-200 bg-white p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-800">
                      Revenue Coefficient Scan (ρ) / مسح معامل أثر الإيراد
                    </span>
                    {memo.breakeven_coefficient && (
                      <Badge variant="info">
                        Breakeven ρ = {memo.breakeven_coefficient}
                      </Badge>
                    )}
                  </div>
                  <div className="mt-2 overflow-x-auto">
                    <table className="w-full text-left text-xs tabular-nums">
                      <thead>
                        <tr className="border-b border-slate-100 text-[11px] text-slate-500">
                          <th className="py-1 pr-3">ρ (Coefficient)</th>
                          <th className="py-1 pr-3">Revenue Δ</th>
                          <th className="py-1 pr-3">Profit Δ</th>
                          <th className="py-1">Evidence</th>
                        </tr>
                      </thead>
                      <tbody>
                        {memo.coefficient_scan.map((pt, idx) => {
                          const isBreakEven = memo.breakeven_coefficient === pt.rho;
                          return (
                            <tr
                              key={`${pt.rho}-${idx}`}
                              className={isBreakEven ? "bg-amber-50/70 font-semibold" : "border-b border-slate-50"}
                            >
                              <td className="py-1.5 pr-3 font-mono">
                                {pt.rho}
                                {pt.label && (
                                  <span className="ml-1.5 font-sans text-[10px] text-slate-500">
                                    ({pt.label})
                                  </span>
                                )}
                              </td>
                              <td className="py-1.5 pr-3">{pt.revenue_delta}</td>
                              <td className="py-1.5 pr-3">{pt.profit_delta}</td>
                              <td className="py-1.5">
                                {pt.evidence_id && runId ? (
                                  <button
                                    type="button"
                                    onClick={() => onOpenEvidence(runId, pt.evidence_id)}
                                    className="font-mono text-[11px] text-blue-700 hover:underline"
                                  >
                                    {pt.evidence_id}
                                  </button>
                                ) : (
                                  <span className="font-mono text-[11px] text-slate-400">{pt.evidence_id || "—"}</span>
                                )}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {memo.evidence_ids.length > 0 && (
                <div className="mt-3 flex flex-wrap items-center gap-1.5">
                  <span className="text-[11px] font-medium text-slate-500">Memo evidence:</span>
                  {memo.evidence_ids.map((eid) => (
                    <button
                      key={eid}
                      type="button"
                      disabled={!runId}
                      onClick={() => runId && onOpenEvidence(runId, eid)}
                      className="inline-flex items-center gap-1 rounded border border-blue-200 bg-white px-2 py-0.5 font-mono text-[11px] font-semibold text-blue-700 hover:bg-blue-50 disabled:opacity-50"
                    >
                      <FileSearch className="h-3 w-3" />
                      {eid}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* 4 Agent Cards */}
          {agents.length > 0 && (
            <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
              {agents.map((agent, idx) => {
                const meta = ROLE_META[agent.role];
                return (
                  <article
                    key={`${agent.role}-${agent.round}-${idx}`}
                    className={`rounded-lg border border-slate-200 border-t-4 ${meta.accent} bg-white p-4 shadow-sm`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="text-sm font-bold text-slate-900">{meta.title}</span>
                          <Badge variant="neutral">Round {agent.round}</Badge>
                          <StanceBadge stance={agent.stance} />
                        </div>
                        <div className="text-[11px] text-slate-500">{meta.subtitle}</div>
                      </div>
                      <div className="flex items-center gap-1.5">
                        {agent.accepted ? (
                          <Badge variant="success">
                            <CheckCircle2 className="h-3 w-3" /> Verified
                          </Badge>
                        ) : (
                          <Badge variant="danger">
                            <XCircle className="h-3 w-3" /> Replaced
                          </Badge>
                        )}
                        <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] font-semibold text-slate-700 tabular-nums">
                          {Math.round(agent.confidence * 100)}%
                        </span>
                      </div>
                    </div>

                    {agent.responds_to && (
                      <div className="mt-1.5 inline-flex items-center gap-1 rounded bg-indigo-50 px-2 py-0.5 text-[11px] font-medium text-indigo-700">
                        <span>↳ Responding to {agent.responds_to.toUpperCase()}</span>
                      </div>
                    )}

                    <p className="mt-2.5 text-xs leading-relaxed text-slate-800" dir="auto">
                      <EvidenceText
                        text={agent.claim}
                        rendered={agent.claim_rendered}
                        onOpenEvidence={runId ? (eid) => onOpenEvidence(runId, eid) : undefined}
                      />
                    </p>

                    {agent.objection_to_me && (
                      <div className="mt-2.5 rounded border border-slate-100 bg-slate-50 px-2.5 py-2 text-[11px] text-slate-600">
                        <span className="font-semibold text-slate-700">Strongest Counter-Objection: </span>
                        <span dir="auto">{agent.objection_to_me}</span>
                      </div>
                    )}

                    {agent.evidence_ids.length > 0 && (
                      <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                        {agent.evidence_ids.map((eid) => (
                          <button
                            key={eid}
                            type="button"
                            disabled={!runId}
                            onClick={() => runId && onOpenEvidence(runId, eid)}
                            className="inline-flex items-center gap-1 rounded border border-blue-200 bg-blue-50/40 px-2 py-0.5 font-mono text-[11px] font-semibold text-blue-700 hover:bg-blue-100 disabled:opacity-50"
                          >
                            <FileSearch className="h-3 w-3" />
                            {eid}
                          </button>
                        ))}
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          )}

          {/* Pure-Code Evidence Verifier Audit Panel */}
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <ShieldAlert className="h-4 w-4 text-slate-700" />
                <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-700">
                  Pure-Code Evidence Verifier Log ({verifierEvents.length})
                </h4>
              </div>
              {verifierEvents.length === 0 ? (
                <Badge variant="success">0 Rejections · All Claims Verified</Badge>
              ) : (
                <Badge variant="warning">{verifierEvents.length} Unverified Claim(s) Intercepted</Badge>
              )}
            </div>

            {verifierEvents.length === 0 ? (
              <p className="mt-2 text-xs text-slate-600">
                Every numeric figure cited by Boardroom agents matched the deterministic tool evidence within strict precision tolerance.
              </p>
            ) : (
              <div className="mt-3 space-y-2.5">
                {verifierEvents.map((evt, idx) => (
                  <div
                    key={`${evt.role}-${idx}`}
                    className="rounded-lg border border-rose-200 bg-white p-3 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <Badge variant="danger">REJECTED · {evt.role.toUpperCase()}</Badge>
                      <span className="text-[11px] font-medium text-rose-700">
                        {evt.errors.join("; ")}
                      </span>
                    </div>
                    <div className="mt-2 grid grid-cols-1 gap-2 md:grid-cols-2">
                      <div className="rounded border border-rose-100 bg-rose-50/50 p-2">
                        <div className="text-[10px] font-semibold uppercase text-rose-700">
                          Original Rejected Text
                        </div>
                        <p className="mt-0.5 text-slate-800 line-through" dir="auto">
                          {evt.original_text}
                        </p>
                      </div>
                      <div className="rounded border border-emerald-100 bg-emerald-50/50 p-2">
                        <div className="text-[10px] font-semibold uppercase text-emerald-800">
                          Verified Replacement
                        </div>
                        <p className="mt-0.5 text-slate-900" dir="auto">
                          {evt.replaced_with}
                        </p>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </>
      )}
    </section>
  );
};
