/**
 * SmartLedger Financial Accuracy Audit — Frontend Verification Suite
 *
 * Executable directly via Node.js built-in test runner (Node 24 native TS support):
 *   node --test frontend/tests/financial_ui_verification.test.mjs
 *
 * Verifies:
 *  1. Currency, signed currency, percent, and numeric formatting precision against Golden Dataset values.
 *  2. Chart data transformation parity (RevenueVsExpensesChart, CashFlowTrendChart, DonutBreakdownChart).
 *  3. Drill-down & detail-table reconciliation contracts in OverviewPage, RevenuePage, and ExpensesPage.
 */
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  formatCompactNumber,
  formatCurrency,
  formatPercent,
  formatSignedCurrency,
  toNumber,
} from "../src/lib/format.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "..", "..");
const EXPECTED = JSON.parse(
  fs.readFileSync(
    path.join(REPO_ROOT, "backend", "tests", "fixtures", "golden", "expected_results.json"),
    "utf-8"
  )
);

test("formatCurrency renders exact 2-decimal precision, thousands separators, and currency isolation", () => {
  const h1 = EXPECTED.periods["2026_H1_EGP"];
  const usd = EXPECTED.periods["2026_H1_USD"];

  assert.equal(formatCurrency(h1.total_revenue, "EGP"), "EGP 71,600.31");
  assert.equal(formatCurrency(h1.net_profit, "egp"), "EGP 32,400.01");
  assert.equal(formatCurrency(h1.combined_cash_flow.closing_balance, "EGP"), "EGP 155,899.81");
  assert.equal(formatCurrency(usd.net_profit, "USD"), "USD 3,799.50");
  assert.equal(formatCurrency("0.00", "EUR"), "EUR 0.00");
  assert.equal(formatCurrency("-1250.50", "EGP"), "EGP -1,250.50");
  assert.equal(formatCurrency(null, "EGP"), "—");
  assert.equal(formatCurrency(undefined, "EGP"), "—");
  assert.equal(formatCurrency("", "EGP"), "—");
  assert.equal(formatCurrency("not-a-number", "EGP"), "—");
});

test("formatSignedCurrency renders explicit + / - sign before ISO currency code for Net Non-Op subtitle", () => {
  const q1 = EXPECTED.periods["2026_Q1_EGP"];
  const q2 = EXPECTED.periods["2026_Q2_EGP"];
  const h1 = EXPECTED.periods["2026_H1_EGP"];

  assert.equal(formatSignedCurrency(q1.net_non_operating, "EGP"), "+EGP 1,000.00");
  assert.equal(formatSignedCurrency(q2.net_non_operating, "EGP"), "-EGP 3,200.00");
  assert.equal(formatSignedCurrency(h1.net_non_operating, "EGP"), "-EGP 2,200.00");
  assert.equal(formatSignedCurrency("0.00", "EGP"), "+EGP 0.00");
  assert.equal(formatSignedCurrency(null, "EGP"), "—");
});

test("formatPercent preserves 2 decimals and returns N/A for null (zero-revenue / zero-budget safety)", () => {
  assert.equal(formatPercent("45.25"), "45.25%");
  assert.equal(formatPercent("-150.00"), "-150.00%");
  assert.equal(formatPercent(0), "0.00%");
  assert.equal(formatPercent(null), "N/A");
  assert.equal(formatPercent(undefined), "N/A");
  assert.equal(formatPercent(""), "N/A");
});

test("toNumber and chart series aggregation match Golden Dataset parent KPIs", () => {
  const h1 = EXPECTED.periods["2026_H1_EGP"];
  const monthly = h1.monthly_revenue_vs_expenses;

  const revCents = monthly.reduce((acc, p) => acc + Math.round(toNumber(p.revenue) * 100), 0);
  const expCents = monthly.reduce((acc, p) => acc + Math.round(toNumber(p.expenses) * 100), 0);
  const netCents = monthly.reduce((acc, p) => acc + Math.round(toNumber(p.net_profit) * 100), 0);

  assert.equal((revCents / 100).toFixed(2), h1.total_revenue);
  assert.equal((expCents / 100).toFixed(2), h1.total_expenses);
  assert.equal((netCents / 100).toFixed(2), h1.net_profit);

  // Axis tick formatting sanity
  assert.equal(formatCompactNumber(1_366_930.82), "1.4M");
  assert.equal(formatCompactNumber(71_600.31), "72k");
  assert.equal(formatCompactNumber(500), "500");
});

test("AUDIT: DonutBreakdownChart aggregates >6 departments into an Other bucket instead of dropping slices", () => {
  const chartsSrc = fs.readFileSync(
    path.join(REPO_ROOT, "frontend", "src", "components", "charts", "FinancialCharts.tsx"),
    "utf-8"
  );
  // Check whether DonutBreakdownChart slices top 6 without computing an "Other" remainder slice
  const hasTopSixSlice = /items\.slice\(0,\s*6\)/.test(chartsSrc);
  const hasOtherBucket = /Other/.test(
    chartsSrc.slice(chartsSrc.indexOf("DonutBreakdownChart"), chartsSrc.indexOf("CashFlowTrendChart"))
  );
  assert.equal(
    hasTopSixSlice && !hasOtherBucket,
    false,
    "AUDIT FINDING: DonutBreakdownChart truncates items via items.slice(0, 6) without aggregating remaining departments into an 'Other' slice, causing visible donut shares to sum to <100% when >6 departments exist."
  );
});

test("AUDIT: OverviewPage KPI card drill-downs include status=posted to reconcile with posted-only KPIs", () => {
  const overviewSrc = fs.readFileSync(
    path.join(REPO_ROOT, "frontend", "src", "pages", "OverviewPage.tsx"),
    "utf-8"
  );
  const revDrillMatch = overviewSrc.match(/navigate\(`\/transactions\?type=revenue[^`]*`\)/);
  assert.ok(revDrillMatch, "Expected Total Revenue drill-down navigate() call in OverviewPage.tsx");
  assert.match(
    revDrillMatch[0],
    /status=posted/,
    `AUDIT FINDING: Total Revenue KPI drill-down (${revDrillMatch[0]}) omits status=posted, causing TransactionsPage Filtered Sum to include draft/pending/void rows and diverge from the parent KPI.`
  );
});

test("AUDIT: RevenuePage and ExpensesPage detail tables filter status=posted to match page KPIs", () => {
  const revSrc = fs.readFileSync(path.join(REPO_ROOT, "frontend", "src", "pages", "RevenuePage.tsx"), "utf-8");
  const expSrc = fs.readFileSync(path.join(REPO_ROOT, "frontend", "src", "pages", "ExpensesPage.tsx"), "utf-8");

  const revListBlock = revSrc.slice(revSrc.indexOf("api.listTransactions"), revSrc.indexOf("page_size: 50") + 20);
  const expListBlock = expSrc.slice(expSrc.indexOf("api.listTransactions"), expSrc.indexOf("page_size: 50") + 20);

  assert.match(
    revListBlock,
    /status:\s*["']posted["']/,
    "AUDIT FINDING: RevenuePage.tsx fetches listTransactions without status:'posted', showing draft/pending/void rows beneath posted-only Revenue KPIs."
  );
  assert.match(
    expListBlock,
    /status:\s*["']posted["']/,
    "AUDIT FINDING: ExpensesPage.tsx fetches listTransactions without status:'posted', showing draft/pending/void rows beneath posted-only Expense KPIs."
  );
});
