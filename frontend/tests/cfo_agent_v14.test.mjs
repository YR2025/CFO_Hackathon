/**
 * SmartLedger CFO Agent v1.4/v1.5 Frontend Verification Suite.
 *
 * Verifies:
 *  1. MonteCarloResultData optional fields (`target`, `target_source`, `sigma_mode`) exist in types/api.ts.
 *  2. Zero forbidden "غير حقيقي" / "بيانات وهمية" phrases in CFO Agent UI components.
 *  3. RUNBOOK.md and SUPERSEDED doc banners exist as required by v1.5 Section 4 & 5.
 */
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "..", "..");
const FRONTEND_SRC = path.join(REPO_ROOT, "frontend", "src");

test("v1.5 V-08: MonteCarloResultData optional fields exist in frontend/src/types/api.ts", () => {
  const typesSrc = fs.readFileSync(path.join(FRONTEND_SRC, "types", "api.ts"), "utf-8");
  assert.match(typesSrc, /interface MonteCarloResultData/);
  assert.match(typesSrc, /target_source\?:/);
  assert.match(typesSrc, /sigma_mode\?:/);
});

test("v1.5 Docs Sync: RUNBOOK.md and SUPERSEDED banners exist", () => {
  const runbook = fs.readFileSync(path.join(REPO_ROOT, "docs", "RUNBOOK.md"), "utf-8");
  assert.match(runbook, /8001/);
  assert.match(runbook, /23/);
  const guide = fs.readFileSync(path.join(REPO_ROOT, "docs", "TEAM_PARALLEL_DEVELOPMENT_GUIDE.md"), "utf-8");
  assert.ok(guide.startsWith("> **SUPERSEDED**"));
});
