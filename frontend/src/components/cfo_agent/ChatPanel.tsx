import React, { useEffect, useState } from "react";
import { AlertTriangle, Lock, MessageSquare, Send, ShieldAlert } from "lucide-react";
import { Badge } from "../ui/Badge";
import { EmptyState, ErrorState, LoadingSkeleton } from "../ui/States";
import { formatDateTime } from "../../lib/format";
import type {
  CFOAgentChatAgent,
  CFOAgentChatHistoryItem,
  CFOAgentChatRequest,
  ChatResponse,
  ToolEvidence,
} from "../../types/api";
import {
  SUPPORTED_CURRENCIES,
  canUseChatWrite,
  classifyChatTurnResultType,
  resultTypeBadgeVariant,
  resultTypeLabel,
  validateDateWindow,
} from "./helpers";

export interface ChatTurnView {
  id: string;
  question: string;
  question_type: ChatResponse["question_type"];
  answer: string;
  evidence_ids: string[];
  evidence?: ToolEvidence[];
  abstained: boolean;
  missing: string[];
  warnings?: string[];
  currency: string;
  period_start: string;
  period_end: string;
  created_at: string;
}

interface ChatPanelProps {
  defaultStartDate: string;
  defaultEndDate: string;
  defaultCurrency: string;
  userRole?: string | null;
  history: CFOAgentChatHistoryItem[];
  liveExtras: Record<string, { evidence: ToolEvidence[]; warnings: string[] }>;
  loadingHistory: boolean;
  sending: boolean;
  historyError: string | null;
  sendError: string | null;
  onSendMessage: (payload: CFOAgentChatRequest) => Promise<boolean>;
  onRetryHistory: () => void;
}

const SAMPLE_QUESTIONS = [
  "ما إجمالي الإيرادات والمصروفات وصافي الربح؟",
  "ليه الربح قل؟",
  "ما هي رواتب قسم غير موجود؟",
];

export const ChatPanel: React.FC<ChatPanelProps> = ({
  defaultStartDate,
  defaultEndDate,
  defaultCurrency,
  userRole,
  history,
  liveExtras,
  loadingHistory,
  sending,
  historyError,
  sendError,
  onSendMessage,
  onRetryHistory,
}) => {
  const [question, setQuestion] = useState("");
  const [selectedAgent, setSelectedAgent] = useState<CFOAgentChatAgent>("auto");
  const [startDate, setStartDate] = useState(defaultStartDate);
  const [endDate, setEndDate] = useState(defaultEndDate);
  const [currency, setCurrency] = useState(defaultCurrency || "EGP");
  const [localError, setLocalError] = useState<string | null>(null);

  useEffect(() => {
    setStartDate(defaultStartDate);
    setEndDate(defaultEndDate);
  }, [defaultStartDate, defaultEndDate]);

  useEffect(() => {
    if (defaultCurrency) setCurrency(defaultCurrency);
  }, [defaultCurrency]);

  const canWrite = canUseChatWrite(userRole);
  const dateError = validateDateWindow(startDate, endDate);

  // History comes newest-first from GET /chat/history; display oldest-first in chat thread.
  // Key live extras strictly by persisted backend message ID (never by question text).
  const orderedTurns: ChatTurnView[] = [...history].reverse().map((item) => {
    const extra = item.id ? liveExtras[item.id] : undefined;
    return {
      ...item,
      evidence: extra?.evidence,
      warnings: extra?.warnings,
    };
  });

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLocalError(null);

    if (!canWrite) {
      setLocalError("Your role is read-only. Analyst, Admin, or Owner permission is required to chat.");
      return;
    }

    const cleaned = question.trim();
    if (cleaned.length < 2) {
      setLocalError("Please enter a financial question (at least 2 characters).");
      return;
    }
    if (dateError) {
      setLocalError(dateError);
      return;
    }

    const ok = await onSendMessage({
      question: cleaned,
      start_date: startDate,
      end_date: endDate,
      currency: currency.trim().toUpperCase(),
      ...(selectedAgent !== "auto" ? { agent: selectedAgent } : {}),
    });
    if (ok) {
      setQuestion("");
    }
  };

  return (
    <section className="flex flex-col rounded-xl border border-slate-200 bg-white shadow-sm">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-5 py-4">
        <div className="flex items-center gap-2">
          <MessageSquare className="h-4 w-4 text-blue-600" />
          <h3 className="text-sm font-semibold text-slate-900">
            Financial CFO Chat (Evidence-Verified)
          </h3>
          <Badge variant="info">EVIDENCE-VERIFIED</Badge>
        </div>
        {!canWrite && (
          <Badge variant="warning">
            <Lock className="h-3 w-3" /> Read-only ({userRole || "viewer"})
          </Badge>
        )}
      </div>

      {/* Bilingual Agent Selector (v1.2 FE-05) */}
      <div className="flex flex-wrap items-center gap-1.5 border-b border-slate-100 bg-slate-50/70 px-5 py-2 text-[11px]">
        <span className="font-semibold text-slate-500">Agent / الوكيل:</span>
        {(
          [
            { id: "auto", label: "Auto · تلقائي" },
            { id: "cfo", label: "CFO · المدير المالي" },
            { id: "growth", label: "Growth · النمو" },
            { id: "risk", label: "Risk · المخاطر" },
            { id: "operations", label: "Ops · العمليات" },
          ] as Array<{ id: CFOAgentChatAgent; label: string }>
        ).map((opt) => (
          <button
            key={opt.id}
            type="button"
            onClick={() => setSelectedAgent(opt.id)}
            aria-label={`Select chat agent ${opt.id}`}
            className={`rounded-md px-2.5 py-1 font-medium transition-colors ${
              selectedAgent === opt.id
                ? "bg-navy-900 text-white"
                : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-100"
            }`}
          >
            {opt.label}
          </button>
        ))}
      </div>

      {/* Thread */}
      <div className="max-h-[520px] min-h-[280px] flex-1 space-y-4 overflow-y-auto bg-slate-50/50 p-5">
        {historyError && (
          <ErrorState
            title="Unable to load chat history"
            message={historyError}
            onRetry={onRetryHistory}
          />
        )}

        {loadingHistory && orderedTurns.length === 0 ? (
          <LoadingSkeleton rows={3} />
        ) : orderedTurns.length === 0 ? (
          <EmptyState
            title="No financial chat turns yet"
            description="Ask descriptive, diagnostic, or prescriptive financial questions scoped to your selected period and currency."
          />
        ) : (
          orderedTurns.map((turn) => (
            <div key={turn.id} className="space-y-2.5">
              {/* User Bubble */}
              <div className="flex justify-end">
                <div className="max-w-2xl rounded-2xl rounded-tr-sm bg-navy-900 px-4 py-2.5 text-xs text-white shadow-sm">
                  <div className="text-[10px] text-slate-300">
                    You · {turn.period_start}..{turn.period_end} ({turn.currency})
                  </div>
                  <p className="mt-1 text-sm" dir="auto">
                    {turn.question}
                  </p>
                </div>
              </div>

              {/* Agent Bubble */}
              <div className="flex justify-start">
                <div
                  className={`max-w-3xl rounded-2xl rounded-tl-sm border px-4 py-3 text-xs shadow-sm ${
                    turn.abstained
                      ? "border-amber-300 bg-amber-50/80"
                      : "border-slate-200 bg-white"
                  }`}
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-slate-900">CFO Agent</span>
                    <Badge variant="neutral">{turn.question_type}</Badge>
                    {(() => {
                      const cls = classifyChatTurnResultType(turn);
                      return cls ? (
                        <Badge variant={resultTypeBadgeVariant(cls)}>
                          {resultTypeLabel(cls)}
                        </Badge>
                      ) : null;
                    })()}
                    {turn.abstained && (
                      <Badge variant="warning">
                        <ShieldAlert className="h-3 w-3" /> Abstained (Insufficient Data)
                      </Badge>
                    )}
                    <span className="text-[11px] text-slate-400">
                      {formatDateTime(turn.created_at)}
                    </span>
                  </div>

                  <p className="mt-2 whitespace-pre-line text-sm leading-relaxed text-slate-800" dir="auto">
                    {turn.answer}
                  </p>

                  {turn.abstained && turn.missing.length > 0 && (
                    <div className="mt-2.5 rounded-lg border border-amber-200 bg-white px-3 py-2 text-xs text-amber-900">
                      <div className="font-semibold">Missing Required Data:</div>
                      <ul className="mt-1 list-disc space-y-0.5 pl-4">
                        {turn.missing.map((m, i) => (
                          <li key={i} dir="auto">
                            {m}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {turn.warnings && turn.warnings.length > 0 && (
                    <div className="mt-2 rounded border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-[11px] text-amber-900">
                      {turn.warnings.join(" · ")}
                    </div>
                  )}

                  {turn.evidence_ids.length > 0 && (
                    <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                      <span className="text-[11px] text-slate-500">Evidence IDs:</span>
                      {turn.evidence_ids.map((eid) => (
                        <span
                          key={eid}
                          className="rounded border border-blue-200 bg-blue-50 px-2 py-0.5 font-mono text-[11px] font-semibold text-blue-700"
                        >
                          {eid}
                        </span>
                      ))}
                    </div>
                  )}

                  {turn.evidence && turn.evidence.length > 0 && (
                    <div className="mt-2.5 space-y-1.5 border-t border-slate-100 pt-2">
                      {turn.evidence.map((ev, idx) => (
                        <div
                          key={`${ev.source_type}-${idx}`}
                          className="rounded border border-slate-100 bg-slate-50 px-2.5 py-1.5 text-[11px]"
                        >
                          <div className="font-semibold text-slate-700">{ev.label}</div>
                          {Object.keys(ev.metrics).length > 0 && (
                            <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 font-mono text-slate-600">
                              {Object.entries(ev.metrics).map(([k, v]) => (
                                <span key={k}>
                                  {k}: <strong>{String(v)}</strong>
                                </span>
                              ))}
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </div>
          ))
        )}

        {sending && (
          <div className="flex justify-start">
            <div className="rounded-xl border border-blue-200 bg-blue-50 px-4 py-2.5 text-xs text-blue-800">
              Analyzing posted financial tools & verifying evidence...
            </div>
          </div>
        )}
      </div>

      {/* Composer */}
      <form onSubmit={handleSubmit} className="border-t border-slate-200 bg-white p-4 space-y-3">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] font-medium text-slate-500">Examples:</span>
          {SAMPLE_QUESTIONS.map((q) => (
            <button
              key={q}
              type="button"
              disabled={!canWrite || sending}
              onClick={() => setQuestion(q)}
              dir="auto"
              className="rounded-md border border-slate-200 bg-slate-50 px-2 py-1 text-[11px] text-slate-700 hover:border-blue-300 hover:bg-blue-50 disabled:opacity-50"
            >
              {q}
            </button>
          ))}
        </div>

        <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
          <input
            type="date"
            aria-label="Chat period start"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            disabled={!canWrite || sending}
            className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs text-slate-800"
          />
          <input
            type="date"
            aria-label="Chat period end"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
            disabled={!canWrite || sending}
            className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs text-slate-800"
          />
          <select
            aria-label="Chat currency"
            value={currency}
            onChange={(e) => setCurrency(e.target.value)}
            disabled={!canWrite || sending}
            className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-xs font-semibold text-slate-800"
          >
            {SUPPORTED_CURRENCIES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </div>

        {(localError || sendError) && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800"
          >
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
            <span>{localError || sendError}</span>
          </div>
        )}

        <div className="flex gap-2">
          <input
            type="text"
            dir="auto"
            maxLength={1000}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            disabled={!canWrite || sending}
            placeholder={
              canWrite
                ? "Ask a financial question about revenue, expenses, variances, or profit..."
                : "Read-only role cannot send chat messages"
            }
            className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-blue-500 focus:outline-none disabled:bg-slate-50"
          />
          <button
            type="submit"
            disabled={!canWrite || sending || Boolean(dateError)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-navy-900 px-4 py-2 text-xs font-semibold text-white hover:bg-navy-800 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Send className="h-3.5 w-3.5" />
            {sending ? "Sending..." : "Ask"}
          </button>
        </div>
      </form>
    </section>
  );
};
