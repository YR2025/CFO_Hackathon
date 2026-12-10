# SmartLedger Autonomous CFO Agent — Integration Test Matrix & QA Report

- **Tested Branch & Commit:** `main` @ `c7f14efdcbaaa758e3f0980b7dca7a4b488de28f`
- **Execution Environment:** Windows 11, Python `3.13.2`, `pytest 8.4.2`, Node.js (native test runner), Vite `5.4.11`, SQLite per-test DB (`PRAGMA foreign_keys=ON`), PostgreSQL `5433` stopped, Ollama `11434` stopped.
- **Port `8000` Status:** Untouched.

---

## 1. Phase 2 — Existing Baseline Test Suites (Unmodified)

| Suite | Exact Command | Result | Classification |
|---|---|---|---|
| Backend Full Baseline | `cd backend && .\.venv\Scripts\pytest.exe -q --tb=line` | **64 passed, 7 failed** (82.86s) | **0 new regressions**; all 7 are documented pre-existing financial-accuracy audit findings (`docs/financial-accuracy-audit-report.md`). `test_local_ai_and_privacy.py` 4/4 passed. |
| Frontend Typecheck | `cd frontend && npm.cmd run typecheck` | **PASS** (0 TS errors) | Clean |
| Frontend Prod Build | `cd frontend && npm.cmd run build` | **PASS** (25.68s) | Clean |
| Frontend UI Audit Baseline | `cd frontend && node --test tests/financial_ui_verification.test.mjs` | **4 passed, 3 failed** (0.59s) | **0 new regressions**; all 3 are documented pre-existing UI audit findings. |
| Alembic Revision Check | `cd backend && .\.venv\Scripts\alembic.exe heads && .\.venv\Scripts\alembic.exe current` | Head `20261208_0003`, Local SQLite current `20261201_0001` | Local dev DB is 2 revisions behind head (not modified by P5). |

---

## 2. Phase 3, 4 & 5 — P5 Automated CFO Agent QA Suites

**Exact Command:**
`cd backend && .\.venv\Scripts\pytest.exe tests/test_cfo_agent_tools.py tests/test_cfo_agent_runtime.py tests/test_cfo_agent_security.py -v --tb=short`

**Exact Result:** **22 passed, 1 failed** (34.19s) — the single failure is a **real, reproducible P1 + P2 integration regression (`DEFECT-01`)** intentionally left unmasked.

### 2.1 End-to-End Integration Scenarios (P1 Runtime + Real P2 `ToolRegistry`)

| Scenario | Objective / Scope | Execution Mode(s) Tested | Result | Notes |
|---|---|---|---|---|
| **A — Executive Overview** | *"Give me a complete overview of the company's financial performance."* | Real `ToolRegistry` + `deterministic_fallback` | **PASS** | `E1` `get_executive_overview` returns `1,205,000` / `906,000` / `299,000`; summary cites `[E1]`. |
| **B — Expense Growth** | *"Why are expenses growing faster than revenue?"* | Real `ToolRegistry` + `deterministic_fallback` | **PASS** | Waterfall reconciles `353k → 299k`; Marketing (`-61,000`) ranked #1 finding with `[E7, E6]` + approval rec. |
| **C — Budget Variance** | *"Which departments or categories are exceeding their budgets?"* | Real `ToolRegistry` + `deterministic_fallback` | **PARTIAL / DEFECT-01** | Top 3 overruns (`Marketing`, `Operations`, `IT`) & `+81k` total work; **`Admin` and `Salaries` silently dropped from `lines[]`** due to `4000`-char compaction (`DEFECT-01`). |
| **D — Cash Flow** | *"Why is the company running out of cash despite making a profit?"* | Phase B scripted LLM + Offline fallback | **PARTIAL / DEFECT-02** | Phase B executes P2 `get_cash_flow_analysis` accurately (`net_profit +400k` vs `net_cash_flow -150k`). **Gap:** Offline Phase A never calls `get_cash_flow_analysis`, and `synthesizer.py` ignores cash-flow outputs. |
| **E — Forecast & Risk** | *"Forecast the next three periods and identify potential financial risks."* | Phase B scripted LLM + Offline fallback | **PARTIAL / DEFECT-02** | Phase B executes `forecast` (`result_type="estimated"`, CI80) & `monte_carlo` (`result_type="simulated"`). **Gap:** Offline Phase A never calls forecast/risk tools and `synthesizer.py` ignores them. |
| **F — Simulation** | *"What happens if we reduce marketing expenses by 15%?"* | Structured `DecisionSpec` + Offline fallback | **PASS (Structured) / GAP (Unstructured)** | With `decision=DecisionSpec("Marketing", -15)`: `simulate_change` yields `32,100.00` savings, `result_type="simulated"`, explicit `revenue_coefficient` in `memo.assumptions`. Unstructured text-only objective does not invoke `simulate_change` offline (`DEFECT-02`). |
| **G — Boardroom** | Sequential `CFO → Growth → Risk → Operations → Moderator` + Verifier | Real `ToolRegistry` + `demo_mode` off/on | **PASS** | Exact sequential order, valid `evidence_ids`, code-computed `consensus_pct` & disagreements, `demo_plant_wrong_number` rejected and logged in `verifier_events` ONLY when `cfo_agent_demo_mode=True`. |
| **H — Ollama Unavailable** | Real unreachable `127.0.0.1:11434` enabled in `local_ai_configs` | `allow_deterministic_fallback=True` & `False` | **PASS** | Clean automatic fallback in `<15s` (no hang), explicit warning, `execution_mode="deterministic_fallback"`; controlled `status="failed"` when fallback disallowed. |

### 2.2 Delta Golden & Tool Suite (`test_cfo_agent_tools.py`)

| Test | Result | Classification |
|---|---|---|
| `test_contract_parity_and_real_registry_discovery` | **PASS** | 21/21 tools, exact `TOOL_NAMES` parity, real `ToolRegistry` auto-discovered |
| `test_delta_golden_independent_recalculation_and_core_tools` | **FAIL** | **New Integration Regression (`DEFECT-01`):** `KeyError: 'Admin'` because `config.cfo_agent_tool_output_max_chars=4000` truncates `get_budget_variance.data["lines"]` from 5 categories to 3 |
| `test_delta_golden_scenario_and_or_tools` | **PASS** | `simulate_change` (`32,100`), `budget_optimize` (`90/100/25`, `+646`, `infeasible`), `monte_carlo` (`seed=42`), `spc_check` (Dec Marketing anomaly), `forecast` (Holt CI80), `what_if`, `sensitivity`, `pareto`, `roi_analysis` all verified |
| `test_cash_flow_strictly_separated_from_accrual_profit` | **PASS** | `net_profit=+400k` vs `net_cash_flow=-150k`, `closing=-50k`, `AR=600k` |
| `test_empty_period_and_zero_base_return_null_with_warning` | **PASS** | `has_data=False`, `profit_margin_pct=None`, `delta_pct=None` + warnings |
| `test_dirty_import_file_actual_import_engine_detection` | **PASS** | Real `import_engine` detected `3` duplicates, parsed `34` mixed dates, preserved exact Dec posted totals |
| `test_tool_output_truncation_audit_on_4000_char_limit` | **PASS** | Confirmed compaction triggers at `4000` chars and resolves cleanly at `12000` chars |

### 2.3 Security & Financial Safety Suite (`test_cfo_agent_security.py`)

| Test | Controls Verified | Result |
|---|---|---|
| `test_tenant_isolation_across_tools_runtime_chat_and_insights` | Company A vs B across tools, UUID detail (`not_found`), `run_agent`, `answer_chat`, `build_insights` | **PASS** |
| `test_tool_security_rejects_company_id_unknown_tools_extra_fields_and_oversized_pages` | All 21 tools reject `company_id`, `AgentActionEnvelope` rejects `company_id`, `unknown_tool`, `extra="forbid"`, `page_size=26` rejected, invalid dates/currency rejected, missing `TenantContext` rejected | **PASS** |
| `test_financial_safety_currency_isolation_and_readonly_ledger` | EGP/USD never mixed, draft/void excluded, zero mutations across all 5 ledger tables after full run + scenario tools | **PASS** |
| `test_prompt_injection_containment_and_no_cloud_ai_leak` | `<untrusted_data>` wrapping, `</untrusted_data>` breakout stripped, injection CSV safe in `run_agent`, `validate_local_ai_url` blocks OpenAI/Anthropic/Google/public IPs | **PASS** |
| `test_internal_exceptions_are_sanitized_without_leaking_secrets` | Handler `RuntimeError` containing secrets sanitized to `tool_execution_error` with zero secret/path leakage | **PASS** |

---

## 3. Phase 8 — Performance & Reliability Findings (Windows 11 / 8 GB RAM Profile)

Measured via 5 repeated end-to-end executions against SQLite Delta dataset (168 posted transactions, 60 budget lines, 24 cash entries):

| Metric | Measured Value | Target / Notes |
|---|---|---|
| Diagnostic Run (`run_agent`, 7 tools + Boardroom, fallback) | **min `593.0 ms` · median `610.6 ms` · max `661.0 ms`** | Target `≤ 60s` (**~98x faster** in fallback) |
| Decision+Sim Run (`run_agent`, 8 tools + Boardroom, fallback) | **min `696.4 ms` · median `708.5 ms` · max `780.4 ms`** | Target `≤ 90s` (**~127x faster** in fallback) |
| Slowest Individual Tools | `get_executive_overview` (`122.6 ms`), `get_waterfall` (`102.1 ms`), `monte_carlo(5000)` (`77.9 ms`), `forecast` (`65.7 ms`) | All sequential, single-threaded |
| Fastest Tool | `budget_optimize` (`0.2 ms`) | Instant LP solve |
| Python Traced Heap (`tracemalloc` across 10 consecutive runs) | **current `0.40 MB`, peak `0.72 MB`** | Safe for 8 GB RAM constraint |
| Repeated Execution Stability (5/5 runs) | **100% deterministic, identical findings & numbers** | Zero drift or memory growth |
| Live Ollama (`qwen2.5:1.5b`) Latency | **NOT MEASURED** (Ollama `127.0.0.1:11434` is stopped on this workstation) | Must be benchmarked once Ollama daemon is started |

---

## 4. Defect & Blocker Register

| ID | Severity | Owner | File(s) | Summary & Reproduction |
|---|---|---|---|---|
| **DEFECT-01** | **CRITICAL** | **P1 + P2** | `backend/app/core/config.py:64`, `tool_registry.py:44,96`, `state.py:23-44` | `cfo_agent_tool_output_max_chars=4000` causes `ToolRegistry` to silently truncate `get_budget_variance` (`5→3` lines, dropping `Admin`/`Salaries`), `get_cash_flow_analysis` (`12→3` months, `10→3` entries), `search_transactions` (`10→3` items), and `get_expense_breakdown`. Reproduced by `test_delta_golden_independent_recalculation_and_core_tools`. **Fix:** raise default to `12000`. |
| **DEFECT-02** | **HIGH** | **P1** | `runtime.py:257-319,393-411`, `synthesizer.py:77-272` | Phase A is objective-blind (never calls `get_cash_flow_analysis`, `forecast`, `monte_carlo`, or `simulate_change` unless `request.decision` is structured), `synthesizer.py` only synthesizes waterfall/budget/simulate findings, and Phase B LLM `conclude` findings are discarded. |
| **DEFECT-03** | **MEDIUM** | **P1** | `agents.py:99`, `chat.py:223` | Hardcoded `"Marketing"` fallback category in Boardroom deterministic claims (`when decision is None`) and prescriptive `answer_chat` simulation. |
| **DEFECT-04** | **MEDIUM** | **P1** | `verifier.py:32,55` | `_YEAR_RE` (`\b20\d{2}\b`) strips any financial amount between `2000` and `2099` before verification (e.g., `2050 EGP` passes unverified). |
| **DEFECT-05** | **LOW** | **P2** | `tools/scenario_tools.py:349-368` | `budget_optimize` shadow price reports saturated channel's return if budget hits an upper bound exactly (e.g., `total=210`). Golden `total=215` is unaffected (`1.80` exact). |
| **BLOCKER-P3** | **BLOCKER** | **P3** | `models/cfo_agent.py`, `api/v1/cfo_agent.py`, migration `0004`, `report.py` | Not yet merged to `main`; blocks API, RBAC, approval persistence, PDF report, and live frontend testing. |
| **BLOCKER-P4** | **BLOCKER** | **P4** | `CFOAgentPage.tsx`, `components/cfo_agent/*` | Not yet merged to `main`; blocks UI E2E tests and live demo rehearsal. |
