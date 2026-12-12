# SmartLedger Autonomous CFO Agent — Hackathon Demo Runbook

> **v1.6 Final Verified Numbers (Supersedes legacy PDF / 359k / 215k demo notes):**
> - **Tools & Endpoints:** `23` registered read-only tools (`GET /api/v1/cfo-agent/tools`), `13` canonical endpoints, **Interactive 7-Section Executive Report** inside the app (no CFO Agent PDF export).
> - **FY2026 Clean Dataset (`v13_2026`):** FY Revenue `13,715,000` · Expenses `9,809,000` · Profit `3,906,000` · Dec Revenue `1,205,000` / Expenses `906,000` / Profit `299,000` · AR `55,000` (`Nile Retail`).
> - **OLS & ρ Scan (`-15% Marketing = -32,100`):** `rho_hat = 0.4427` (`n=11`, `reliable=False`) · `ρ=0` → `+32,100.00` · `ρ=ρ̂` → `+17,888.08` · `ρ=1` (breakeven) → `0.00` · `ρ=1.6` → `-19,260.00`.
> - **Boardroom (`-15% Marketing`):** `CFO=support`, `Growth=caution`, `Risk=caution`, `Operations=alternative` → **`consensus_pct = 50%`** (with Round 2 `responds_to` rebuttals).
> - **LP Demo (`total = 155,000 EGP` = `155` thousand_EGP):** `Digital 40 / Partnerships 95 / Events 20` → Gross `475.00`, Net `320.00`, Shadow `3.40` + OLS contradiction warning (`215` → `90/100/25 = 646.00` is math test only).
> - **Monte Carlo (Option A, `n=5000`, `seed=42`):** `target = 327,909.09` (`target_source="data"`), `sigma_mode="all_changes"`, `median = 298,635.96`, `P5 = 252,584.14`, `P95 = 344,754.67`, `prob_below_target = 0.85` (`84.90%`).

- **Central Business Question:** *"The company is growing, but is it becoming less profitable?"*
- **Follow-Up Decision Prompt:** *"What happens if we reduce marketing expenses by 15%?"* (`decision: { category: "Marketing", change_pct: -15 }`)
- **Demo Dataset:** Delta Manufacturing Co (`backend/sample_data/demo_cfo_agent/*`, 12 months FY2026, EGP, `seed=42`, `status="posted"`)
- **Fixed Local Ports:** Backend `127.0.0.1:8001` · Frontend `127.0.0.1:5173` · PostgreSQL `127.0.0.1:5433` · Ollama `127.0.0.1:11434` (**NEVER touch port `8000`**)

---

## 1. Prerequisites & Dataset Setup

1. Ensure SmartLedger backend (`8001`) and frontend (`5173`) are running (zero cloud AI keys, `LOCAL_AI_DEPLOYMENT_MODE=local_only`).
2. Import the verified P5 CSV datasets from `backend/sample_data/demo_cfo_agent/` into a fresh company (`Delta Manufacturing Co`, base currency `EGP`):
   - `delta_dirty_import_2026.csv` *(for live 0:30–1:15 data quality demo — 183 rows → 3 exact duplicates rejected, 34 mixed dates parsed, 12 non-Dec draft rows isolated, 168 posted rows imported cleanly)*
   - `delta_budgets_2026.csv` *(60 rows — FY2026 Operating Budget, Dec = `825,000.00 EGP`)*
   - `delta_bank_statements_2026.csv` *(24 rows — Cash Flow entries separate from accrual revenue)*
3. Verify Dashboard ground truth before going on stage:
   - **Nov 2026:** Revenue `1,170,000.00 EGP`, Expenses `817,000.00 EGP`, Net Profit `353,000.00 EGP`
   - **Dec 2026:** Revenue `1,205,000.00 EGP`, Expenses `906,000.00 EGP`, Net Profit `299,000.00 EGP`
   - **Dec Expense Budget:** `825,000.00 EGP` → Unfavorable Variance **`+81,000.00 EGP`**
4. Optional for Verifier demo (`3:30–4:15`): set `CFO_AGENT_DEMO_MODE=true` and open `/cfo-agent?demo=1`.

---

## 2. Exact Demo Prompts & Expected Reproducible Outputs

### Run 1 — Root-Cause Investigation (`2:00–2:45`)
- **Objective:** `"The company is growing, but is it becoming less profitable?"`
- **Period:** `2026-12-01` to `2026-12-31` | **Currency:** `EGP` | **Decision:** `null`
- **Verified Tool Execution Sequence (7 real P2 tools via `ToolRegistry`):**
  1. `[E1]` `get_executive_overview` (`2026-12-01..2026-12-31`, `EGP`) → Rev `1,205,000.00`, Exp `906,000.00`, Profit `299,000.00`
  2. `[E2]` `compare_periods` (`revenue`, Nov vs Dec) → `+35,000.00` (`+2.99%`)
  3. `[E3]` `compare_periods` (`expenses`, Nov vs Dec) → `+89,000.00` (`+10.89%`)
  4. `[E4]` `get_expense_breakdown` (Dec) → Marketing `214,000.00`, Operations `327,000.00`, Salaries `251,000.00`, IT `65,000.00`, Admin `49,000.00`
  5. `[E5]` `get_expense_breakdown` (Nov) → Marketing `153,000.00`, Operations `303,000.00`, Salaries `252,000.00`, IT `59,000.00`, Admin `50,000.00`
  6. `[E6]` `get_budget_variance` (Dec) → Actual `906,000.00` vs Budget `825,000.00` (`+81,000.00`; Marketing `+59,000.00`, Operations `+22,000.00`, IT `+3,000.00`)
  7. `[E7]` `get_waterfall` (Nov → Dec) → Start `353,000.00` + Rev `+35,000.00` + Marketing **`-61,000.00`** + Operations `-24,000.00` + IT `-6,000.00` + Admin `+1,000.00` + Salaries `+1,000.00` = End **`299,000.00`** (`diff = 0.00`)
- **Expected Verified Findings (3 findings, zero hardcoding):**
  1. `#1 High — Marketing`: `-61,000.00 EGP` profit impact (`214,000.00` actual vs `155,000.00` budget, `+59,000.00` overrun) `[E7, E6]`
  2. `#2 Medium — Operations`: `-24,000.00 EGP` profit impact (`327,000.00` actual vs `305,000.00` budget, `+22,000.00` overrun) `[E7, E6]`
  3. `#3 Medium — IT`: `-6,000.00 EGP` profit impact (`65,000.00` actual vs `62,000.00` budget, `+3,000.00` overrun) `[E7, E6]`
- **Expected Recommendations (all `requires_approval=True`):**
  1. `create_budget_alert` for `Marketing` (`budget_cap: 155,000.00`, `observed_actual: 214,000.00`)
  2. `review_vendor_contract` for `Operations`
  3. `review_vendor_contract` for `IT`
- **Measured Execution Duration (Deterministic Fallback on dev machine):** **~0.61s median** (`593–661 ms`).

### Run 2 — Decision Simulation, Boardroom & Verifier (`2:45–4:15`)
- **Objective:** `"What happens if we reduce marketing expenses by 15%?"`
- **Period:** `2026-12-01` to `2026-12-31` | **Currency:** `EGP` | **Decision:** `{ "category": "Marketing", "change_pct": -15 }`
- **Demo Verifier Toggle (`3:30–4:15`):** `demo_plant_wrong_number: true` (when `CFO_AGENT_DEMO_MODE=true`)
- **Additional Tool Executed:** `[E8]` `simulate_change(Marketing, -15%, rev_coeff=0.00)` → `result_type="simulated"`, Direct Savings **`32,100.00 EGP`**, Projected Profit **`331,100.00 EGP`** (`+10.74%`).
- **Sequential Boardroom Execution (`CFO → Growth → Risk → Operations → Moderator`):**
  - `CFO` (`support`): Cites Marketing `214,000` vs `155,000` (`+59,000`) and direct savings `32,100` → projected profit `331,100`.
  - `Growth` (`oppose`): Cites revenue growth `+35,000` and warns against blunt cuts without measured elasticity. *(With `?demo=1`, planted `241,000` is rejected by pure-code Verifier, logged in `verifier_events`, and replaced with verified `214,000`!)*
  - `Risk` (`caution`): Highlights explicit `revenue_coefficient = 0.00` assumption and recommends stress-testing downside scenarios.
  - `Operations` (`alternative`): Proposes targeted reallocation/waste reduction over flat cuts.
  - `Moderator Memo`: Assembled in deterministic Python code, displays explicit `disagreements`, `consensus_pct`, `assumptions` (`revenue_coefficient = 0.00`), and passes `verify_memo()`.
- **Measured Execution Duration (Deterministic Fallback):** **~0.71s median** (`696–780 ms`).

### Segment 3 — Scenario Lab (`4:15–4:45`, Zero LLM)
- **LP Budget Optimization (`budget_optimize`, total=`215`):** Digital **`90.00`**, Partnerships **`100.00`**, Events **`25.00`**, Expected Return **`646.00`**, Shadow Price **`1.80`** (`~0.2 ms`).
- **Monte Carlo (`monte_carlo`, `n=5000`, `seed=42`):** Median **`298,780.85 EGP`**, P5 **`255,544.82`**, P95 **`342,156.73`**, $P(\text{profit} < 299,000) = \mathbf{50.48\%}$ (`~78 ms`).
- **What-if (`what_if`, Marketing `-15%`, `rho=1.6`):** Projected Profit **`279,740.00 EGP`** (`-19,260.00 EGP` net drop when marketing elasticity $\rho=1.6$ is assumed) (`~33 ms`).
- **SPC Anomaly (`spc_check`, `Marketing`):** Flags `2026-12` (`214,000.00`) as **`above_ucl`** (`UCL = 157,118.00`, deviation `+56,882.00`) (`~24 ms`).

---

## 3. 5-Minute Stage Choreography & Fallback Ladder

| Time | Speaker | Demo Segment |
|---|---|---|
| `0:00–0:30` | P5 | Problem framing: *"The company is growing (`+35k` rev), yet profit dropped `-54k`."* |
| `0:30–1:15` | P3 | Import `delta_dirty_import_2026.csv` via Flexible Import Wizard (3 duplicates caught, 34 mixed dates normalized, 12 drafts isolated). |
| `1:15–2:00` | P4 | Deterministic SmartLedger Dashboard (`353k → 299k`, `+81k` budget variance). |
| `2:00–3:30` | P1 | Run 1 & Run 2 live: Waterfall (`353k → 299k`), clickable `EvidenceDrawer`, Boardroom 4 agents + Memo, Safe Approval (`create_budget_alert`). |
| `3:30–4:15` | P1 | Verifier rejection demo (`?demo=1`): `241,000` rejected in `verifier_events` and sanitized to `214,000`. |
| `4:15–4:45` | P2 + P4 | Scenario Lab: LP (`90/100/25`, `+646`), Monte Carlo (`seed=42`), What-if ($\rho=1.6$). |
| `4:45–5:00` | P5 | PDF Executive Report download + honest benchmark summary + closing. |

### Fallback Plan (Zero Stage Risk)
1. **Tier 1 — Ollama Stopped / Slow (>30s):** System automatically switches to `execution_mode="deterministic_fallback"` in `< 1s` with explicit warning banner and identical verified numbers (`0` unverified numbers, zero cloud calls).
2. **Tier 2 — Live Run Interrupted:** Open pre-executed verified Delta run directly from `RunHistoryList` (once P3/P4 merge).
3. **Tier 3 — Workstation / Network Failure:** Play pre-recorded 5-minute backup video captured during final rehearsals after P3 & P4 merge.

---

## 4. Current Demo Readiness Blocker Gate

- **P1 + P2 Engine Readiness:** **READY AFTER DEFECT-01 FIX** (`cfo_agent_tool_output_max_chars: 4000 → 12000`).
- **Full Live UI Demo Readiness:** **BLOCKED PENDING P3 & P4 MERGE** (DB tables, 14 REST endpoints, PDF report, `/cfo-agent` UI workspace) + final rehearsals & backup video recording.
