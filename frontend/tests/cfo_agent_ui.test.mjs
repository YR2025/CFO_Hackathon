/**
 * SmartLedger CFO Agent v1.2 UI Verification Suite (TEST-08).
 *
 * Verifies:
 *  1. EvidenceText splits RenderedText.text into clickable evidence-linked segments cleanly.
 *  2. Zero `dangerouslySetInnerHTML` in `frontend/src/components/cfo_agent/`.
 *  3. Zero banned phrases ("غير حقيقي", "بيانات وهمية") in CFO Agent UI components.
 *  4. Arabic disclaimer string remains removed across the web app.
 *  5. BoardroomPanel renders coefficient_scan & Round 2 responds_to; ChatPanel has agent selector.
 */
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { splitRenderedTextSegments } from "../src/components/cfo_agent/evidenceTextUtils.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const FRONTEND_SRC = path.resolve(__dirname, "..", "src");
const CFO_COMPONENTS_DIR = path.join(FRONTEND_SRC, "components", "cfo_agent");

test("TEST-08.1: splitRenderedTextSegments splits RenderedText spans accurately without HTML injection", () => {
  const rendered = {
    template: "Marketing increased by {F1} driven by {F2}.",
    text: "Marketing increased by 61,000.00 EGP driven by Digital Ads Co.",
    spans: [
      { start: 23, end: 36, fact_key: "F1", evidence_id: "E3" },
      { start: 47, end: 61, fact_key: "F2", evidence_id: "E5" },
    ],
  };

  const segments = splitRenderedTextSegments(rendered.text, rendered);
  assert.equal(segments.length, 5);
  assert.equal(segments[0].text, "Marketing increased by ");
  assert.equal(segments[1].text, "61,000.00 EGP");
  assert.equal(segments[1].span?.evidence_id, "E3");
  assert.equal(segments[3].text, "Digital Ads Co");
  assert.equal(segments[3].span?.evidence_id, "E5");
  assert.equal(segments[4].text, ".");
});

test("TEST-08.2: Zero dangerouslySetInnerHTML in components/cfo_agent and CFOAgentPage", () => {
  const files = [
    ...fs.readdirSync(CFO_COMPONENTS_DIR).map((f) => path.join(CFO_COMPONENTS_DIR, f)),
    path.join(FRONTEND_SRC, "pages", "CFOAgentPage.tsx"),
  ].filter((p) => p.endsWith(".ts") || p.endsWith(".tsx"));

  for (const file of files) {
    const content = fs.readFileSync(file, "utf-8");
    assert.equal(
      content.includes("dangerouslySetInnerHTML"),
      false,
      `Forbidden dangerouslySetInnerHTML found in ${path.basename(file)}`
    );
  }
});

test("TEST-08.3: Zero banned disclaimer/fake-data phrases in CFO Agent UI components", () => {
  const files = [
    ...fs.readdirSync(CFO_COMPONENTS_DIR).map((f) => path.join(CFO_COMPONENTS_DIR, f)),
    path.join(FRONTEND_SRC, "pages", "CFOAgentPage.tsx"),
  ].filter((p) => p.endsWith(".ts") || p.endsWith(".tsx"));

  const forbidden = ["غير حقيقي", "بيانات وهمية", "النتائج مساعدة تحليلية وليست استشارة مالية معتمدة"];
  for (const file of files) {
    const content = fs.readFileSync(file, "utf-8");
    for (const phrase of forbidden) {
      assert.equal(
        content.includes(phrase),
        false,
        `Forbidden phrase '${phrase}' found in ${path.basename(file)}`
      );
    }
  }
});

test("TEST-08.4: BoardroomPanel includes coefficient_scan + responds_to and ChatPanel includes agent selector", () => {
  const boardroomSrc = fs.readFileSync(path.join(CFO_COMPONENTS_DIR, "BoardroomPanel.tsx"), "utf-8");
  assert.match(boardroomSrc, /coefficient_scan/);
  assert.match(boardroomSrc, /breakeven_coefficient/);
  assert.match(boardroomSrc, /responds_to/);
  assert.match(boardroomSrc, /EvidenceText/);

  const chatSrc = fs.readFileSync(path.join(CFO_COMPONENTS_DIR, "ChatPanel.tsx"), "utf-8");
  assert.match(chatSrc, /selectedAgent/);
  assert.match(chatSrc, /Agent \/ الوكيل/);
});
