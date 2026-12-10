import React, { useState } from "react";
import { AlertCircle, ChevronDown, ChevronUp, Loader2, Wrench } from "lucide-react";
import { Badge } from "../ui/Badge";
import type { CFOAgentToolDescriptor } from "../../types/api";

interface RegisteredToolsSummaryProps {
  tools: CFOAgentToolDescriptor[];
  loading: boolean;
  error: string | null;
  initialExpanded?: boolean;
  onRetry?: () => void;
  onOpenToolsTab?: () => void;
}

export const RegisteredToolsSummary: React.FC<RegisteredToolsSummaryProps> = ({
  tools,
  loading,
  error,
  initialExpanded = false,
  onRetry,
  onOpenToolsTab,
}) => {
  const [expanded, setExpanded] = useState(initialExpanded);
  const canInspectCatalog = !loading && !error && tools.length > 0;

  return (
    <section
      aria-label="Registered Financial Tools"
      className="rounded-xl border border-slate-200 bg-white px-4 py-3 shadow-sm"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-700">
            {loading ? (
              <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
            ) : error ? (
              <AlertCircle className="h-4 w-4 text-rose-600" />
            ) : (
              <Wrench className="h-4 w-4" />
            )}
          </div>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-xs font-semibold text-slate-900">
                Registered Financial Tools
              </h3>
              {loading ? (
                <Badge variant="neutral">Loading...</Badge>
              ) : error ? (
                <Badge variant="danger">Unavailable</Badge>
              ) : (
                <Badge variant="info">{tools.length} Tools</Badge>
              )}
            </div>
            <p className="mt-0.5 text-[11px] text-slate-500">
              {loading
                ? "Loading canonical read-only financial tool registry..."
                : error
                  ? error
                  : `Canonical read-only Decimal tools loaded (${tools.length} active in registry).`}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {error && onRetry && (
            <button
              type="button"
              onClick={onRetry}
              className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-100"
            >
              Retry
            </button>
          )}
          {canInspectCatalog && (
            <button
              type="button"
              aria-expanded={expanded}
              onClick={() => setExpanded((prev) => !prev)}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100"
            >
              {expanded ? "Hide Catalog" : "Inspect Catalog"}
              {expanded ? (
                <ChevronUp className="h-3.5 w-3.5" />
              ) : (
                <ChevronDown className="h-3.5 w-3.5" />
              )}
            </button>
          )}
          {!loading && !error && onOpenToolsTab && (
            <button
              type="button"
              onClick={onOpenToolsTab}
              className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              Open Investigation
            </button>
          )}
        </div>
      </div>

      {canInspectCatalog && expanded && (
        <div className="mt-3 border-t border-slate-100 pt-3">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            Active Read-Only Financial Tool Registry ({tools.length})
          </div>
          <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {tools.map((tool) => (
              <div
                key={tool.name}
                className="rounded-lg border border-slate-200 bg-slate-50/70 p-2.5"
              >
                <div className="font-mono text-xs font-semibold text-slate-900">
                  {tool.name}
                </div>
                <p className="mt-1 line-clamp-2 text-[11px] text-slate-600">
                  {tool.description}
                </p>
              </div>
            ))}
          </div>
        </div>
      )}
    </section>
  );
};
