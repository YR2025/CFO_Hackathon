# SmartLedger Autonomous CFO Agent — Phase 1 Repository & Merge Audit

- **Audit Date:** 2026-12-10
- **Auditor:** Person 5 (QA, Validation & Demo Readiness)
- **Git Branch Audited:** `main`
- **Commit Hash Audited:** `c7f14efdcbaaa758e3f0980b7dca7a4b488de28f` (`Merge pull request #2 from YR2025/feature/financial-tools`)
- **Shared Contract Version:** `CONTRACT_VERSION = "1.1"`, `FORMULA_VERSION = "1.1.0"`
- **Alembic Head in Repository:** `20261208_0003` (`0001` → `0002` → `0003`; P3 migration `0004` not yet merged)

---

## 1. Git & Merge Verification

### 1.1 Local Sync Observation
At audit start, local `main` was at `d9d85b1` (9 commits behind `origin/main`), with stale `.pyc` files under `backend/app/services/cfo_agent/__pycache__/` left over from earlier branch checkouts. A fast-forward sync (`git fetch origin` + `git merge --ff-only origin/main`) brought local `main` to `c7f14ef` without creating a merge commit or altering any files.

### 1.2 Verified Commit Lineage on `main` (`c7f14ef`)
| Commit | Author Stream | Description | Verified on `main` |
|---|---|---|---|
| `f725a43` | P1 | `feat(cfo-agent): freeze shared v1.1 contracts for runtime, tools, api, and ui` | Yes |
| `6f4f817` | P1 | `feat(local-ai): add generate_structured_json helper and cfo agent config limits` | Yes |
| `dc41ae6` | P1 | `feat(cfo-agent): add phase a/b runtime, mock tools, verifier, and boardroom` | Yes |
| `3d12282` | P1 | `feat(cfo-agent): add chat, insights, intake wrapper, and package exports` | Yes |
| `56693b4` | Merge | `Merge pull request #1 from YR2025/feature/agent-runtime` | Yes |
| `c006c07` | P2 | `feat(cfo-agent): add ToolRegistry, schemas, and M1 core financial tools` | Yes |
| `f20f59d` | P2 | `feat(cfo-agent): add M2 core tools and simulate_change` | Yes |
| `bfcc9b8` | P2 | `feat(cfo-agent): add M3 OR and statistical Scenario Lab tools (21/21 complete)` | Yes |
| `c7f14ef` | Merge | `Merge pull request #2 from YR2025/feature/financial-tools` | Yes |

### 1.3 Working Tree State
- Five untracked planning documents exist in `docs/` (`P1_agent_runtime.md` through `P5_data_qa_demo.md`).
- Zero unauthorized edits to protected core files (`analytics.py`, `reports.py`, `import_engine/*`, `deps.py`, `security.py`, `models/*`, existing migrations, existing frontend pages).
- Coordinated additive edits on `main` strictly match Section 5.2 of `docs/TEAM_PARALLEL_DEVELOPMENT_GUIDE.md`:
  - `backend/app/core/config.py` (+8 lines: `cfo_agent_*` runtime limit settings)
  - `backend/app/services/local_ai/service.py` (+44 lines: `generate_structured_json`)

---

## 2. File & Tool Inventory Audit

### 2.1 P1 Files (`backend/app/services/cfo_agent/`) — 15/15 Present
`__init__.py`, `contracts.py`, `runtime.py`, `planner.py`, `state.py`, `protocol.py`, `prompts.py`, `synthesizer.py`, `mock_tools.py`, `boardroom.py`, `agents.py`, `verifier.py`, `chat.py`, `insights.py`, `intake.py`.

### 2.2 P2 Files (`backend/app/services/cfo_agent/`) — 12/12 Present
`tool_registry.py`, `tool_schemas.py`, `tools/__init__.py`, `tools/overview_tools.py`, `tools/revenue_expense_tools.py`, `tools/cashflow_budget_tools.py`, `tools/pnl_and_comparison_tools.py`, `tools/transaction_tools.py`, `tools/dimensions_and_quality_tools.py`, `tools/waterfall_tools.py`, `tools/scenario_tools.py`, `tools/stats_tools.py`.

### 2.3 P3, P4, and P5 Files — Status on `main`
| Workstream | Status on `main` | Missing / Pending Files |
|---|---|---|
| **P3 (DB & API)** | **Not yet merged** | `models/cfo_agent.py`, `schemas/cfo_agent.py`, `api/v1/cfo_agent.py`, `services/cfo_agent/{repository,approval_service,report}.py`, `alembic/versions/*_0004_cfo_agent_tables.py`, `main.py` router mount |
| **P4 (Frontend)** | **Not yet merged** | `frontend/src/pages/CFOAgentPage.tsx`, `frontend/src/components/cfo_agent/*`, `/cfo-agent` route & sidebar link, `types/api.ts` & `lib/api.ts` additions |
| **P5 (Data, QA & Demo)** | **In progress (this task)** | `backend/sample_data/demo_cfo_agent/*`, `backend/tests/test_cfo_agent_*.py`, `backend/scripts/*`, `docs/qa/*`, `docs/HACKATHON_DEMO_SCENARIO.md` |

### 2.4 Tool Registry Verification (21/21 Registered)
Verified via live Python import against `main` (`c7f14ef`):
- `CONTRACT_VERSION = "1.1"`, `FORMULA_VERSION = "1.1.0"`
- `len(TOOL_NAMES) == 21` and `len(get_tool_registry().names) == 21`
- Exact parity: `set(get_tool_registry().names) == TOOL_NAMES_SET` is **`True`**
- Auto-discovery: `runtime.resolve_tool_registry()` returns `ToolRegistry` (same singleton as `get_tool_registry()`, satisfies `ToolRegistryProtocol`) — does **not** fall back to `MockToolRegistry`.
- All 21 input schemas enforce Pydantic v2 `extra="forbid"` and declare zero `company_id` fields (verified at registration time inside `ToolRegistry.register`).

---

## 3. Audit Findings: Defects, Mismatches, Gaps & Risks

### Finding 1 — [HIGH / P1] Objective-Blind Phase A Plan & Synthesizer Blind Spots (Scenarios D, E, F)
- **Location:** `backend/app/services/cfo_agent/runtime.py` (lines 257–319, 393–411) and `backend/app/services/cfo_agent/synthesizer.py` (lines 77–272).
- **Detail:**
  1. Phase A always executes the exact same 7 tools (`get_executive_overview`, `compare_periods(revenue)`, `compare_periods(expenses)`, `get_expense_breakdown` ×2, `get_budget_variance`, `get_waterfall`) regardless of the user's `objective`.
  2. **Cash Flow (Scenario D):** `get_cash_flow_analysis` is never invoked in Phase A, and `synthesizer.py` has no branch to synthesize cash-flow vs. accrual-profit findings even if Phase B LLM calls `get_cash_flow_analysis`.
  3. **Forecast & Risk (Scenario E):** `forecast`, `monte_carlo`, and `spc_check` are never invoked in Phase A, and `synthesizer.py` has no branch to synthesize forecast horizons, CI80 bands, or risk metrics.
  4. **Natural-Language Simulation (Scenario F):** `simulate_change` only runs when structured `request.decision` is explicitly passed (`if request.decision is not None:`). A natural-language objective such as *"What happens if we reduce marketing expenses by 15%?"* without `request.decision` will not trigger `simulate_change` in `deterministic_fallback` mode (unlike `chat.py`, which parses percentages).
  5. **Phase B LLM `conclude` output discarded:** In `runtime.py:393-395`, when local LLM returns `action="conclude"`, the loop breaks without consuming `envelope.executive_summary`, `envelope.findings`, or `envelope.recommendations`; lines 400–410 unconditionally overwrite them with deterministic waterfall/variance synthesis.
- **Owner:** **Person 1 (Runtime)**
- **Impact:** Scenarios A, B, C, and structured-decision Scenario F work deterministically, while natural-language Scenarios D, E, and unstructured Scenario F cannot fulfill their full business objectives when Ollama is offline (and partially even when Ollama is online because `synthesizer.py` ignores non-waterfall tools).

### Finding 2 — [HIGH / P1 + P2] Tool Output Max Chars (`4000`) Can Destructively Collapse `output_payload`
- **Location:** `backend/app/core/config.py:64` (`cfo_agent_tool_output_max_chars = 4000`), `backend/app/services/cfo_agent/tool_registry.py:38-49, 88-130`, and `backend/app/services/cfo_agent/state.py:23-44, 190`.
- **Detail:**
  - P2 designed `ToolRegistry` with `DEFAULT_MAX_OUTPUT_CHARS = 12_000`, but `_resolve_max_output_chars` overrides it with `settings.cfo_agent_tool_output_max_chars` (`4000`).
  - Worse, in `state.py:_truncate_payload(result.data, 4000)`, if `json.dumps(result.data)` exceeds `4000` characters even after slicing lists to 10 items, line 43 replaces the **entire** `output_payload` dictionary with `{"summary_truncated": "..."}`, destroying structured keys (`items`, `lines`, `by_category`, `forecasts`, `histogram`).
  - Under `ToolRegistry._enforce_output_limit(..., 4000)`, a rich `get_budget_variance` or `get_cash_flow_analysis` or `monte_carlo` response can trigger list compaction down to 3 items (truncating categories or histogram bins from 12 to 3!).
- **Owner:** **Person 1 (`config.py` / `state.py`) & Person 2 (`tool_registry.py`)**
- **Recommendation:** Raise `cfo_agent_tool_output_max_chars` to `12000` (matching P2's default) and ensure `_truncate_payload` never destroys top-level numeric/list keys required by `synthesizer.py`, `verifier.py`, and frontend charts.

### Finding 3 — [MEDIUM / P1] Hardcoded `"Marketing"` Default in Boardroom Fallback & Prescriptive Chat
- **Location:** `backend/app/services/cfo_agent/agents.py:99` and `backend/app/services/cfo_agent/chat.py:223`.
- **Detail:**
  - `agents.py:99` sets `target_cat = decision.category if decision else "Marketing"`. For companies without a `"Marketing"` category or where another category (e.g., `Operations`, `IT`) is the #1 negative driver, Boardroom deterministic claims still query `"Marketing"` instead of the top negative waterfall/variance category.
  - `chat.py:223` hardcodes `"category": "Marketing"` for all prescriptive questions (e.g., *"Should we reduce Operations by 10%?"* simulates Marketing instead of Operations).
- **Owner:** **Person 1 (Runtime / Chat / Boardroom)**

### Finding 4 — [MEDIUM / P1] Verifier Year Regex Masks Valid Financial Numbers Between `2000` and `2099`
- **Location:** `backend/app/services/cfo_agent/verifier.py:32, 55`.
- **Detail:** `_YEAR_RE = re.compile(r"\b20\d{2}\b")` unconditionally strips any standalone 4-digit integer in `2000..2099` before numeric verification. If an LLM hallucinates an expense or savings amount like `2050 EGP`, the verifier strips `2050` as if it were a calendar year and passes it silently.
- **Owner:** **Person 1 (Verifier)**

### Finding 5 — [LOW / P2] `budget_optimize` Shadow Price Edge Case at Exact Upper Bound
- **Location:** `backend/app/services/cfo_agent/tools/scenario_tools.py:349-368`.
- **Detail:** For the golden case (`total=215`), `Events` receives `25` (strictly inside `[20, 60]`), so `shadow_price = 1.80` is exact. However, if `total` exactly exhausts a channel at its upper bound (e.g., `total=210` fills `Partnerships=100` and `Digital=90` with `left=0`), `marginal_channel` points to `Digital (2.90)` even though `Digital` is at its upper bound and the next +1 unit of budget would go to `Events (1.80)`.
- **Owner:** **Person 2 (Financial Tools)**

### Finding 6 — [LOW / P2] `inspect_data_quality` Accepts `currency` Arg Without Filtering Transactions by Currency
- **Location:** `backend/app/services/cfo_agent/tools/dimensions_and_quality_tools.py:143-147, 286`.
- **Detail:** `DataQualityArgs` accepts `currency`, and `ToolResult.currency` echoes it, while the query inspects all company currencies (needed to report `currencies_detected` / `has_multiple_currencies`). This is intentional for multi-currency detection, but the summary/schema should clearly note that transaction status counts span all currencies.
- **Owner:** **Person 2 (Financial Tools)**

### Finding 7 — [LOW / P1] `SCENARIO_TOOL_ALIASES` Does Not Include `simulate_change`
- **Location:** `backend/app/services/cfo_agent/contracts.py:54-66`.
- **Detail:** `resolve_scenario_tool_name("simulate_change")` returns `None`. While Master Guide §11.4 lists 8 tools for `POST /scenarios/{type}` (`forecast`, `monte_carlo`, `what_if`, `sensitivity`, `lp`/`budget_optimize`, `pareto`, `spc`/`spc_check`, `roi`/`roi_analysis`), P3/P4 should be explicitly aware that `simulate_change` is not exposed via `SCENARIO_TOOL_ALIASES` unless added.
- **Owner:** **P1 / P3 Coordination**

### Finding 8 — [INFO / P1] Dead Local Assignments in `runtime.py`
- **Location:** `backend/app/services/cfo_agent/runtime.py:166-167`.
- **Detail:** `period = request_period = None` and `period = state_period = None` are unused dead assignments immediately superseded by `cur_period`. Harmless, low-priority cleanup for P1.

### Finding 9 — [GAP / P5] Test Coverage & Missing Delta Dataset Fixtures
- Zero automated tests exist in `backend/tests/` for `cfo_agent` (all 5 `test_cfo_agent_*.py` suites and `backend/sample_data/demo_cfo_agent/*` are owned by P5 and will be created in Phases 3–5).
- No integration test currently executes `run_agent(...)` end-to-end against real P2 `ToolRegistry` + SQLAlchemy database + `FinancialAnalyticsService`.

---

## 4. Security Audit Summary (Static Inspection)

| Control | Status | Evidence |
|---|---|---|
| No `company_id` in any tool input schema | **PASS** | Enforced in `ToolRegistry.register` (`tool_registry.py:176-179`) and all 21 schemas in `tool_schemas.py` |
| `extra="forbid"` on all tool schemas | **PASS** | Enforced in `ToolRegistry.register` (`tool_registry.py:180-184`) and `BaseToolArgs` / `PeriodArgs` |
| Runtime + Registry block caller-supplied `company_id` | **PASS** | `contracts.py:328`, `runtime.py:96`, `tool_registry.py:237` |
| Zero raw SQL in P1/P2 tools | **PASS** | All DB queries use parameterized SQLAlchemy `select()` or `FinancialAnalyticsService` |
| Read-only ledger guarantee | **PASS** | Zero `db.add`/`db.delete`/`db.commit`/`update`/`delete` calls in `cfo_agent/` |
| Local-AI URL / zero-cloud enforcement | **PASS** | `local_ai/service.py:695-699` calls `validate_local_ai_url`; zero cloud SDK imports |
| Untrusted data delimiters | **PASS** | `prompts.py:45-54` wraps text in `<untrusted_data>...</untrusted_data>` and strips closing tag |
| `demo_plant_wrong_number` gated behind config flag | **PASS** | `verifier.py:194` requires both `cfo_agent_demo_mode=True` and `plant_requested=True` |

---

## 5. Readiness Verdict After Phase 1

- **P1 + P2 Merge Hygiene:** **CLEAN** (zero Git conflicts, zero protected-file violations, 21/21 tools registered, real `ToolRegistry` auto-discovered).
- **Proceed to Phase 2 (Environment & Test Baseline) and Phase 3 (Real P1 + P2 Integration Execution):** **READY**, with Findings 1–4 targeted for explicit verification tests and owner handoff.
