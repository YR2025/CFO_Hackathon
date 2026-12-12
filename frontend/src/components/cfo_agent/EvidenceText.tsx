import React from "react";
import type { RenderedText } from "../../types/api";
import { splitRenderedTextSegments } from "./evidenceTextUtils";

export { splitRenderedTextSegments, type TextSegment } from "./evidenceTextUtils";

interface EvidenceTextProps {
  text: string;
  rendered?: RenderedText | null;
  onOpenEvidence?: (evidenceId: string) => void;
  className?: string;
  dir?: "auto" | "rtl" | "ltr";
}

export const EvidenceText: React.FC<EvidenceTextProps> = ({
  text,
  rendered,
  onOpenEvidence,
  className,
  dir = "auto",
}) => {
  const segments = splitRenderedTextSegments(text, rendered);

  return (
    <span className={className} dir={dir}>
      {segments.map((seg, idx) => {
        if (!seg.span) {
          return <React.Fragment key={idx}>{seg.text}</React.Fragment>;
        }
        const eid = seg.span.evidence_id;
        return (
          <button
            key={`${seg.span.fact_key}-${idx}`}
            type="button"
            onClick={() => onOpenEvidence?.(eid)}
            disabled={!onOpenEvidence}
            title={`Evidence ${eid} (${seg.span.fact_key})`}
            aria-label={`Inspect evidence ${eid} for ${seg.text}`}
            className="mx-0.5 inline rounded px-0.5 font-semibold text-blue-700 underline decoration-dotted underline-offset-2 tabular-nums hover:bg-blue-50 disabled:cursor-default disabled:no-underline disabled:text-inherit"
          >
            {seg.text}
          </button>
        );
      })}
    </span>
  );
};
