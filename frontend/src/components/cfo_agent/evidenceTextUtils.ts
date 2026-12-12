import type { RenderedText, TextSpan } from "../../types/api.ts";

export interface TextSegment {
  text: string;
  span?: TextSpan;
}

/**
 * Pure helper (unit-testable in Node 24 native TS) that splits `RenderedText.text` into plain
 * and evidence-linked segments using safe React elements only (v1.2 FE-02 / SEC-08).
 */
export function splitRenderedTextSegments(
  fallbackText: string,
  rendered?: RenderedText | null
): TextSegment[] {
  const source = rendered?.text ?? fallbackText ?? "";
  const rawSpans = rendered?.spans ?? [];
  if (!source || rawSpans.length === 0) {
    return source ? [{ text: source }] : [];
  }

  const sorted = [...rawSpans]
    .filter((sp) => sp.start >= 0 && sp.end > sp.start && sp.end <= source.length)
    .sort((a, b) => a.start - b.start);

  const segments: TextSegment[] = [];
  let cursor = 0;

  for (const sp of sorted) {
    if (sp.start < cursor) continue;
    if (sp.start > cursor) {
      segments.push({ text: source.slice(cursor, sp.start) });
    }
    segments.push({ text: source.slice(sp.start, sp.end), span: sp });
    cursor = sp.end;
  }

  if (cursor < source.length) {
    segments.push({ text: source.slice(cursor) });
  }

  return segments;
}
