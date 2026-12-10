import React, { useRef, useState } from "react";
import { CheckCircle2, Lock, ShieldCheck, XCircle } from "lucide-react";
import { Badge } from "../ui/Badge";
import { EmptyState, ErrorState, LoadingSkeleton } from "../ui/States";
import { formatDateTime } from "../../lib/format";
import type {
  CFOAgentApprovalDecisionRequest,
  CFOAgentApprovalItem,
  CFOAgentApprovalStatus,
  CFOAgentRecommendationDetail,
  Finding,
} from "../../types/api";
import {
  approvalStatusBadgeVariant,
  canDecideApprovals,
  severityBadgeVariant,
} from "./helpers";

interface RecommendationsApprovalQueueProps {
  userRole?: string | null;
  recommendations: CFOAgentRecommendationDetail[];
  findings: Finding[];
  approvals: CFOAgentApprovalItem[];
  approvalsLoading: boolean;
  approvalsError: string | null;
  statusFilter: CFOAgentApprovalStatus | "all";
  submittingId: string | null;
  decisionError: string | null;
  onFilterChange: (status: CFOAgentApprovalStatus | "all") => void;
  onRefreshApprovals: () => void;
  onSubmitDecision: (
    approvalId: string,
    payload: CFOAgentApprovalDecisionRequest
  ) => Promise<void>;
}

export const RecommendationsApprovalQueue: React.FC<RecommendationsApprovalQueueProps> = ({
  userRole,
  recommendations,
  findings,
  approvals,
  approvalsLoading,
  approvalsError,
  statusFilter,
  submittingId,
  decisionError,
  onFilterChange,
  onRefreshApprovals,
  onSubmitDecision,
}) => {
  const isAdmin = canDecideApprovals(userRole);
  const submittingLockRef = useRef(false);
  const [confirmTarget, setConfirmTarget] = useState<{
    item: CFOAgentApprovalItem;
    decision: "approve" | "reject";
  } | null>(null);
  const [decisionNote, setDecisionNote] = useState("");

  const handleOpenConfirm = (item: CFOAgentApprovalItem, decision: "approve" | "reject") => {
    setDecisionNote("");
    setConfirmTarget({ item, decision });
  };

  const handleConfirmSubmit = async () => {
    if (!confirmTarget || submittingLockRef.current) return;
    submittingLockRef.current = true;
    try {
      await onSubmitDecision(confirmTarget.item.id, {
        decision: confirmTarget.decision,
        decision_note: decisionNote.trim() ? decisionNote.trim() : undefined,
      });
      setConfirmTarget(null);
      setDecisionNote("");
    } finally {
      submittingLockRef.current = false;
    }
  };

  return (
    <div className="space-y-6">
      {/* Run Recommendations Section */}
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-slate-700" />
            <h3 className="text-sm font-semibold text-slate-900">
              CFO Recommendations ({recommendations.length})
            </h3>
          </div>
          <Badge variant="neutral">Read-Only Proposals · No Direct Ledger Writes</Badge>
        </div>

        {recommendations.length === 0 ? (
          <div className="mt-3">
            <EmptyState
              title="No recommendations in the selected investigation"
              description="Run an investigation to receive structured, evidence-linked recommendations."
            />
          </div>
        ) : (
          <div className="mt-4 space-y-3">
            {recommendations.map((rec, idx) => {
              const relatedFinding =
                rec.finding_index !== null && rec.finding_index !== undefined
                  ? findings[rec.finding_index]
                  : undefined;

              return (
                <article
                  key={rec.id || `${rec.action_type}-${idx}`}
                  className="rounded-lg border border-slate-200 bg-slate-50/70 p-4"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant={severityBadgeVariant(rec.priority)}>
                        {rec.priority.toUpperCase()}
                      </Badge>
                      <span className="rounded bg-white px-2 py-0.5 font-mono text-[11px] font-semibold text-slate-700 border border-slate-200">
                        {rec.action_type}
                      </span>
                      {rec.requires_approval && (
                        <Badge variant="warning">Requires Admin Approval</Badge>
                      )}
                    </div>
                    <Badge variant={approvalStatusBadgeVariant(rec.status)}>{rec.status}</Badge>
                  </div>

                  <h4 className="mt-2 text-sm font-semibold text-slate-900" dir="auto">
                    {rec.title}
                  </h4>
                  <p className="mt-1 text-xs leading-relaxed text-slate-700" dir="auto">
                    {rec.rationale}
                  </p>

                  {relatedFinding && (
                    <div className="mt-2 rounded border border-slate-200 bg-white px-2.5 py-1.5 text-[11px] text-slate-600">
                      <span className="font-semibold text-slate-700">Related Finding: </span>
                      <span dir="auto">{relatedFinding.title}</span>
                    </div>
                  )}

                  {Object.keys(rec.proposed_payload).length > 0 && (
                    <div className="mt-2.5">
                      <div className="text-[11px] font-semibold text-slate-500">
                        Proposed Action Payload
                      </div>
                      <pre className="mt-1 overflow-x-auto rounded border border-slate-200 bg-white p-2.5 font-mono text-[11px] text-slate-700">
                        {JSON.stringify(rec.proposed_payload, null, 2)}
                      </pre>
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        )}
      </section>

      {/* Approvals Center Section */}
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-sm font-semibold text-slate-900">
                Approvals Center ({approvals.length})
              </h3>
              {!isAdmin && (
                <Badge variant="warning">
                  <Lock className="h-3 w-3" /> Admin or Owner role required to approve/reject
                </Badge>
              )}
            </div>
            <p className="mt-0.5 text-xs text-slate-500">
              All approvals execute only safe, non-ledger actions (alerts, review queues, memos, audit packs).
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {(["all", "pending", "approved", "rejected"] as const).map((st) => (
              <button
                key={st}
                type="button"
                onClick={() => onFilterChange(st)}
                className={`rounded-lg px-2.5 py-1 text-xs font-medium capitalize ${
                  statusFilter === st
                    ? "bg-navy-900 text-white"
                    : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
                }`}
              >
                {st}
              </button>
            ))}
          </div>
        </div>

        {decisionError && (
          <div className="mt-3">
            <ErrorState title="Approval Decision Error" message={decisionError} />
          </div>
        )}

        {approvalsError && (
          <div className="mt-3">
            <ErrorState
              title="Unable to load approvals"
              message={approvalsError}
              onRetry={onRefreshApprovals}
            />
          </div>
        )}

        {approvalsLoading && approvals.length === 0 ? (
          <div className="mt-4">
            <LoadingSkeleton rows={3} />
          </div>
        ) : approvals.length === 0 ? (
          <div className="mt-4">
            <EmptyState
              title="No approvals match this filter"
              description="Pending human-in-the-loop actions generated by CFO Agent investigations will appear here."
            />
          </div>
        ) : (
          <div className="mt-4 space-y-3">
            {approvals.map((item) => {
              const isSubmitting = submittingId === item.id;
              return (
                <article
                  key={item.id}
                  className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm"
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge variant={approvalStatusBadgeVariant(item.status)}>
                          {item.status.toUpperCase()}
                        </Badge>
                        <Badge variant={severityBadgeVariant(item.priority)}>
                          {item.priority}
                        </Badge>
                        <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] font-semibold text-slate-700">
                          {item.action_type}
                        </span>
                      </div>
                      <h4 className="mt-2 text-sm font-semibold text-slate-900" dir="auto">
                        {item.title}
                      </h4>
                      {item.rationale && (
                        <p className="mt-1 text-xs text-slate-600" dir="auto">
                          {item.rationale}
                        </p>
                      )}
                    </div>

                    {isAdmin && item.status === "pending" && (
                      <div className="flex shrink-0 items-center gap-2">
                        <button
                          type="button"
                          disabled={isSubmitting || Boolean(submittingId)}
                          onClick={() => handleOpenConfirm(item, "approve")}
                          className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          Approve
                        </button>
                        <button
                          type="button"
                          disabled={isSubmitting || Boolean(submittingId)}
                          onClick={() => handleOpenConfirm(item, "reject")}
                          className="inline-flex items-center gap-1 rounded-lg border border-rose-300 bg-white px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-50 disabled:opacity-50"
                        >
                          <XCircle className="h-3.5 w-3.5" />
                          Reject
                        </button>
                      </div>
                    )}
                  </div>

                  {Object.keys(item.proposed_payload).length > 0 && (
                    <pre className="mt-2.5 overflow-x-auto rounded border border-slate-200 bg-slate-50 p-2.5 font-mono text-[11px] text-slate-700">
                      {JSON.stringify(item.proposed_payload, null, 2)}
                    </pre>
                  )}

                  {item.decided_at && (
                    <div className="mt-2.5 text-[11px] text-slate-500">
                      Decided: {formatDateTime(item.decided_at)}
                      {item.decision_note && ` · Note: "${item.decision_note}"`}
                    </div>
                  )}

                  {item.execution_result && (
                    <div className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50/60 p-3">
                      <div className="flex items-center justify-between gap-2 text-[11px] font-semibold text-emerald-900">
                        <span>Execution Result (Non-Ledger Safe Action)</span>
                        <span>
                          ledger_mutated:{" "}
                          {String(item.execution_result.ledger_mutated ?? false)}
                        </span>
                      </div>
                      <pre className="mt-1.5 overflow-x-auto font-mono text-[11px] text-emerald-950">
                        {JSON.stringify(item.execution_result, null, 2)}
                      </pre>
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        )}
      </section>

      {/* Explicit Confirmation Modal with decision_note */}
      {confirmTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Confirm approval decision"
            className="w-full max-w-lg rounded-xl border border-slate-200 bg-white p-6 shadow-2xl"
          >
            <h3 className="text-base font-semibold text-slate-900">
              {confirmTarget.decision === "approve"
                ? "Confirm Approval & Safe Action Execution"
                : "Confirm Rejection"}
            </h3>
            <p className="mt-1.5 text-xs text-slate-600" dir="auto">
              <strong>Action:</strong>{" "}
              <span className="font-mono">{confirmTarget.item.action_type}</span> —{" "}
              {confirmTarget.item.title}
            </p>
            <div className="mt-3 rounded-lg border border-blue-200 bg-blue-50 px-3 py-2 text-[11px] text-blue-900">
              Ledger Safety Guarantee: This decision records your audit choice and executes only the
              allowlisted non-ledger workflow. Financial transactions and budgets are never modified.
            </div>

            {Object.keys(confirmTarget.item.proposed_payload).length > 0 && (
              <pre className="mt-3 max-h-36 overflow-auto rounded border border-slate-200 bg-slate-50 p-2.5 font-mono text-[11px] text-slate-700">
                {JSON.stringify(confirmTarget.item.proposed_payload, null, 2)}
              </pre>
            )}

            <div className="mt-4">
              <label
                htmlFor="approval-decision-note"
                className="block text-xs font-semibold text-slate-700"
              >
                Decision Note (Optional)
              </label>
              <textarea
                id="approval-decision-note"
                rows={2}
                maxLength={1000}
                value={decisionNote}
                onChange={(e) => setDecisionNote(e.target.value)}
                placeholder="Document reasoning for audit trail..."
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs text-slate-800 focus:border-blue-500 focus:outline-none"
              />
            </div>

            <div className="mt-5 flex justify-end gap-2.5">
              <button
                type="button"
                disabled={Boolean(submittingId)}
                onClick={() => setConfirmTarget(null)}
                className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={Boolean(submittingId)}
                onClick={handleConfirmSubmit}
                className={`rounded-lg px-4 py-2 text-xs font-semibold text-white disabled:opacity-50 ${
                  confirmTarget.decision === "approve"
                    ? "bg-emerald-600 hover:bg-emerald-700"
                    : "bg-rose-600 hover:bg-rose-700"
                }`}
              >
                {submittingId
                  ? "Submitting..."
                  : confirmTarget.decision === "approve"
                    ? "Confirm Approve"
                    : "Confirm Reject"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
