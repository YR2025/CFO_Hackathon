# SmartLedger Autonomous CFO Agent — P3 & P4 Integration Handoff

- **Verified Against Repository State:** `main` (`544a577` + P1/P2 Integration Repair patch; all 5 audit defects DEFECT-01..DEFECT-05 resolved and regression-verified)
- **Contract Version:** `CONTRACT_VERSION = "1.1"`, `FORMULA_VERSION = "1.1.0"` (`backend/app/services/cfo_agent/contracts.py` — **unchanged / frozen**)
- **Status Notice:** P1 (`runtime`, `planner`, `state`, `synthesizer`, `boardroom`, `agents`, `verifier`, `chat`, `insights`) and P2 (`tool_registry`, `tool_schemas`, 21 canonical tools) are merged, repaired, and verified (**31/31 CFO Agent QA & repair tests passing**). P3 is cleared to begin database/API integration against these exact interfaces. P4 (`CFOAgentPage.tsx`, 14 components) remains pending P3 API merge.

---

## 1. Handoff for Person 3 (Database & REST API)

### 1.1 Verified P2 ToolRegistry & Alias Interfaces (`tool_registry.py`)

Verified directly against `backend/app/services/cfo_agent/tool_registry.py`:

```python
from app.services.cfo_agent.tool_registry import (
    get_tool_registry,
    resolve_scenario_tool_name,
)

# 1. GET /api/v1/cfo-agent/tools
tools: list[dict[str, Any]] = get_tool_registry().list()
# Each item: {"name": str, "description": str, "parameters": <JSON Schema dict>}

# 2. Direct tool / scenario execution (no LLM)
canonical: str | None = resolve_scenario_tool_name(scenario_type)
# Supported slugs: "lp" -> "budget_optimize", "spc" -> "spc_check", "roi" -> "roi_analysis",
# plus "forecast", "monte_carlo", "what_if", "sensitivity", "pareto",
# "budget_optimize", "spc_check", "roi_analysis".
# NOTE: "simulate_change" is NOT in SCENARIO_TOOL_ALIASES (returns None); handle separately if needed.

result: ToolResult = get_tool_registry().execute_tool(
    db,          # SQLAlchemy Session
    ctx,         # TenantContext(user=User, company=Company, membership=CompanyMembership)
    canonical,   # Canonical tool name from TOOL_NAMES
    payload,     # dict[str, Any] (NEVER include company_id; rejected with error_code="invalid_args")
)
```

### 1.2 Verified P1 Runtime Entrypoints (`backend/app/services/cfo_agent/__init__.py`)

```python
from app.services.cfo_agent import (
    CFOAgentRunCreateRequest,
    ChatResponse,
    Finding,
    PeriodWindow,
    RunResult,
    answer_chat,
    build_insights,
    run_agent,
)

# 1. BackgroundTasks run execution (MUST create fresh SessionLocal() + rebuild TenantContext!)
result: RunResult = run_agent(
    db=fresh_db,
    ctx=TenantContext(user=user_obj, company=company_obj, membership=membership_obj),
    request=run_request,       # CFOAgentRunCreateRequest
    on_progress=on_progress_cb,# Callable[[dict[str, Any]], None] receiving ProgressEvent.model_dump(mode="json")
    should_cancel=cancel_cb,   # Callable[[], bool] reading cfo_agent_runs.cancel_requested
)

# 2. POST /api/v1/cfo-agent/chat (convert flat start_date/end_date -> PeriodWindow)
chat_res: ChatResponse = answer_chat(
    db=db,
    ctx=ctx,
    question=body.question,
    period=PeriodWindow(start_date=body.start_date, end_date=body.end_date),
    currency=body.currency,
)

# 3. GET /api/v1/cfo-agent/insights
insights: list[Finding] = build_insights(
    db=db,
    ctx=ctx,
    period=PeriodWindow(start_date=start_date, end_date=end_date),
    currency=currency,
)
```

### 1.3 Critical P3 Backend Integration Checklist

| # | Integration Area | Verified Requirement / Gotcha |
|---|---|---|
| 1 | **`TenantContext` Rebuild in `BackgroundTasks`** | `TenantContext` (`app/api/deps.py:20`) requires `(user: User, company: Company, membership: CompanyMembership)` — **NOT** `role: str`. Load all three ORM instances inside the fresh `SessionLocal()`. |
| 2 | **Schema Reuse (No Duplicates)** | Import `CFOAgentRunCreateRequest`, `RunResult`, `ChatResponse`, `ToolResult`, `Finding`, `Recommendation`, `AgentClaim`, `VerifierEvent`, `Memo`, `WaterfallItem`, `PlanStep`, `ToolCallRecord` directly from `app.services.cfo_agent.contracts` in `app/schemas/cfo_agent.py`. |
| 3 | **Progress Persistence (`on_progress`)** | Receives JSON-serialized `ProgressEvent` dict with keys: `event_type` (`run_started`, `step_started`, `step_completed`, `step_failed`, `tool_called`, `boardroom_update`, `verifier_event`, `run_completed`, `run_cancelled`, `run_failed`), `status`, `step_index`, `step_title`, `step_status`, `tool_call`, `message`, `timestamp`. |
| 4 | **Finding & Recommendation FK Mapping** | `Finding` uses `evidence_ids: list[str]`; persist `{"evidence_ids": f.evidence_ids, "items": [...]}` in `cfo_agent_findings.evidence_payload` and serialize `evidence_ids` back to P4. Map `Recommendation.finding_index` (0-based int) → persisted `CFOAgentFinding.id` UUID. |
| 5 | **Approvals Creation & Single-Transition Lock** | For every `Recommendation` with `requires_approval=True`, create a `cfo_agent_approvals` row (`status="pending"`). Enforce single transition `pending → approved | rejected` (`409` on repeat, `404` cross-tenant, `require_admin_role`). Execute ONLY non-ledger actions (`flag_transactions_for_review`, `create_budget_alert`, `export_audit_pack`, `review_vendor_contract`, `propose_adjustment`) into `execution_result`. |
| 6 | **Run Concurrency & Import Guard (`409`)** | Partial unique index on `cfo_agent_runs(company_id)` with BOTH `postgresql_where=text("status IN ('queued', 'running')")` and `sqlite_where=text("status IN ('queued', 'running')")`. Also check `company_import_guard` before launching a run (`409`). |
| 7 | **Stale Run Timeout** | In `POST /runs` and `GET /runs/{id}`, transition any `queued`/`running` run older than `settings.cfo_agent_run_timeout_seconds` (`120s`) to `failed` with sanitized error message (do NOT touch `lifespan`). |
| 8 | **Audit Logging** | `DataManagementAuditLog.operation` (`String(64)`, unconstrained) accepts `cfo_agent_run_created` and `cfo_agent_approval_decided` directly. |
| 9 | **Output Compaction & Incompleteness Contract (DEFECT-01 Resolved)** | `cfo_agent_tool_output_max_chars` is now **`12000`** in `config.py`, `tool_registry.py`, and `state.py`. Standard outputs (`get_budget_variance`, 12-month `get_cash_flow_analysis`, `search_transactions` `page_size=10`) fit cleanly without compaction. When an output exceeds `12000` chars (e.g., `search_transactions` `page_size=25`), priority compaction preserves all scalar totals, currency, period, variances, and monthly trends while trimming verbose detail lists first, setting `data["truncated"] = True`, `data["truncation_details"] = {"max_chars", "omitted_fields", "message"}`, and adding an `INCOMPLETE OUTPUT` warning. Paginated `search_transactions` responses also expose `is_partial`, `returned_count`, and `omitted_count`. P3 must persist `ToolCallRecord.output_payload` and `warnings` intact without re-truncating JSON keys. |
| 10 | **Alembic Local DB Check** | Local SQLite DB is currently at `20261201_0001` while repo head is `20261208_0003`. Migration `0004` MUST set `down_revision = "20261208_0003"` and be tested on both SQLite and PostgreSQL `5433`. |
| 11 | **Intent-Driven Tool Execution & Variable Tool Counts (DEFECT-02/03 Resolved)** | Phase A no longer executes a fixed 7-tool sequence for every objective. Depending on user intent, a run may execute 2 to 8 tools (e.g., `get_pnl_summary` + `get_cash_flow_analysis`, `forecast` + `monte_carlo`, `get_budget_variance`, `simulate_change` + `what_if`, or `spc_check` + `search_transactions`). P3's `repository.py` and P4's `WaterfallChart` must treat `RunResult.waterfall` as optional (`[]` when `get_waterfall` was not needed, such as pure cash-flow or forecast runs). |
| 12 | **Known Limitations for P3/P4** | 1. `SCENARIO_TOOL_ALIASES` does not include `simulate_change` (`resolve_scenario_tool_name("simulate_change")` returns `None`); P3 may route it separately if exposed in Scenario Lab.<br>2. Live Ollama (`qwen2.5:1.5b`) latency has not yet been benchmarked while the local daemon on `127.0.0.1:11434` is stopped; all offline `deterministic_fallback` and scripted Phase B/Boardroom paths are verified.<br>3. `inspect_data_quality` inspects all company currencies to report `currencies_detected` / `has_multiple_currencies` while echoing the requested `currency` in `ToolResult.currency`. |

---

## 2. Handoff for Person 4 (Frontend Workspace)

> **API Availability Note:** The `/api/v1/cfo-agent/*` REST endpoints do **not** exist yet on `main` (pending P3 merge). The shapes below are extracted verbatim from the actual executed P1 `RunResult` and P2 `ToolResult` outputs on the Delta dataset.

### 2.1 Core Run & Status Definitions (`contracts.py` v1.1)
- **Run statuses:** `"queued" | "running" | "completed" | "failed" | "cancelled"` (final `RunResult.status`: `"completed" | "failed" | "cancelled"`)
- **Execution mode:** `"local_ai" | "deterministic_fallback"` (display transparent banner + `warnings[]` when `"deterministic_fallback"`)
- **Plan step statuses:** `"pending" | "running" | "completed" | "skipped" | "failed"`
- **Result types in `ToolResult.data.result_type`:**
  - `"actual"` — `pareto`, `spc_check` (note: core wrappers like `get_executive_overview`, `get_waterfall`, `get_budget_variance` do **not** emit a `result_type` key; treat missing `result_type` on core tools as `"actual"`!)
  - `"estimated"` — `forecast`, `roi_analysis`
  - `"simulated"` — `simulate_change`, `budget_optimize`, `monte_carlo`, `what_if`, `sensitivity`

### 2.2 Verified `RunResult` Structure (Actual Output Shape from `run_agent`)

```json
{
  "contract_version": "1.1",
  "formula_version": "1.1.0",
  "status": "completed",
  "execution_mode": "deterministic_fallback",
  "model_name": null,
  "currency": "EGP",
  "period": { "start_date": "2026-12-01", "end_date": "2026-12-31" },
  "previous_period": { "start_date": "2026-11-01", "end_date": "2026-11-30" },
  "executive_summary": "ملخص الفترة 2026-12-01 إلى 2026-12-31 (EGP) [E1]: ...",
  "steps": [
    {
      "step_index": 1,
      "title": "Executive Overview & Period Baseline",
      "status": "completed",
      "rationale": "Inspect EGP totals for 2026-12-01..2026-12-31.",
      "started_at": "2026-12-10T00:40:00Z",
      "completed_at": "2026-12-10T00:40:00Z"
    }
  ],
  "tool_calls": [
    {
      "evidence_id": "E1",
      "step_index": 1,
      "tool_name": "get_executive_overview",
      "input_payload": { "start_date": "2026-12-01", "end_date": "2026-12-31", "currency": "EGP" },
      "output_summary": "Executive overview (EGP, 2026-12-01 to 2026-12-31): revenue 1205000.00, ...",
      "output_payload": { "total_revenue": "1205000.00", "total_expenses": "906000.00", "net_profit": "299000.00" },
      "ok": true,
      "error_code": null,
      "error_message": null,
      "elapsed_ms": 110,
      "evidence": [
        {
          "source_type": "analytics_overview",
          "label": "Executive Overview (EGP, 2026-12-01 to 2026-12-31)",
          "record_ids": ["..."],
          "metrics": { "total_revenue": "1205000.00", "total_expenses": "906000.00", "net_profit": "299000.00" }
        }
      ],
      "warnings": []
    }
  ],
  "waterfall": [
    { "label": "Previous Profit", "type": "start", "value": "353000.00", "evidence_id": "E7" },
    { "label": "Revenue", "type": "delta", "value": "35000.00", "evidence_id": "E7" },
    { "label": "Marketing", "type": "delta", "value": "-61000.00", "evidence_id": "E7" },
    { "label": "Operations", "type": "delta", "value": "-24000.00", "evidence_id": "E7" },
    { "label": "IT", "type": "delta", "value": "-6000.00", "evidence_id": "E7" },
    { "label": "Admin", "type": "delta", "value": "1000.00", "evidence_id": "E7" },
    { "label": "Salaries", "type": "delta", "value": "1000.00", "evidence_id": "E7" },
    { "label": "Current Profit", "type": "end", "value": "299000.00", "evidence_id": "E7" }
  ],
  "findings": [
    {
      "severity": "high",
      "category": "Marketing",
      "title": "مساهم سلبي رئيسي في تراجع الربح: Marketing (EGP)",
      "detail": "...",
      "currency": "EGP",
      "period_start": "2026-12-01",
      "period_end": "2026-12-31",
      "evidence_ids": ["E7", "E6"]
    }
  ],
  "recommendations": [
    {
      "priority": "high",
      "action_type": "create_budget_alert",
      "title": "...",
      "rationale": "...",
      "requires_approval": true,
      "proposed_payload": { "category": "Marketing", "currency": "EGP", "budget_cap": "155000.00", "observed_actual": "214000.00" },
      "finding_index": 0
    }
  ],
  "agents": [
    {
      "role": "cfo",
      "decision": "تعديل Marketing بنسبة -15%",
      "round": 1,
      "stance": "support",
      "claim": "...",
      "confidence": 0.84,
      "objection_to_me": "...",
      "evidence_ids": ["E6", "E7", "E8"],
      "accepted": true
    }
  ],
  "verifier_events": [
    {
      "role": "growth",
      "original_text": "... 241,000.00 ...",
      "errors": ["Unverified number '241,000.00' ..."],
      "replaced_with": "... 214,000.00 ..."
    }
  ],
  "memo": {
    "recommendation": "...",
    "agreed": ["..."],
    "disagreements": ["..."],
    "assumptions": ["revenue_coefficient = 0.00 (...)"],
    "evidence_ids": ["E6", "E7", "E8", "E2"],
    "confidence": 0.8,
    "consensus_pct": 25
  },
  "insights": [],
  "warnings": ["Local AI is disabled; executed in deterministic_fallback mode."],
  "error_message": null,
  "elapsed_ms": 610
}
```

### 2.3 Verified Scenario Lab `ToolResult.data` Payloads (for `ScenarioLab.tsx`)

1. **`forecast` (`POST /scenarios/forecast`):**
   - `data.result_type`: `"estimated"`
   - `data.forecasts[]`: `[{"step": 1, "period": "2027-01", "forecast": "1212277.33", "ci80_low": "1203743.23", "ci80_high": "1220811.43"}, ...]`
   - `data.history[]`: `[{"period": "2026-01", "value": "1020000.00"}, ...]`
   - `warnings[]`: Always includes `"ESTIMATED OUTPUT — Holt linear trend smoothing ..."`

2. **`monte_carlo` (`POST /scenarios/monte_carlo`):**
   - `data.result_type`: `"simulated"`
   - `data.median`, `data.mean`, `data.p5`, `data.p25`, `data.p75`, `data.p95`, `data.target`, `data.prob_below_target`, `data.prob_below_target_pct`
   - `data.histogram[]`: 12 bins `[{"bin_start": "210000.00", "bin_end": "224000.00", "count": 14}, ...]`
   - `warnings[]`: Always includes `"SIMULATED OUTPUT — Monte Carlo (n=5000, seed=42) ..."`

3. **`budget_optimize` (`POST /scenarios/lp`):**
   - `data.result_type`: `"simulated"`
   - `data.allocations`: `{"Digital": "90.00", "Partnerships": "100.00", "Events": "25.00"}`
   - `data.channels[]`: `[{"name": "Digital", "return_per_unit": "2.90", "low": "40.00", "high": "90.00", "allocated": "90.00", "expected_return": "261.00", "binding": "upper"}, ...]`
   - `data.expected_return`: `"646.00"`, `data.shadow_price`: `"1.80"`, `data.marginal_channel`: `"Events"`
   - Error shape when infeasible: `ok: false`, `error_code: "infeasible"`, `error_message: "Infeasible constraints: ..."`

4. **`get_waterfall` (also in `RunResult.waterfall`):**
   - `items[]`: `[{"label": "Previous Profit", "type": "start", "value": "353000.00", "evidence_id": "E7"}, ...]` (full currency strings — divide by `1000` in Recharts `WaterfallChart` for thousands display).

5. **Tool Error Envelope (all tools):**
   ```json
   {
     "tool_name": "budget_optimize",
     "ok": false,
     "currency": "EGP",
     "period": null,
     "summary": "",
     "data": { "feasible": false, "total_budget": "50.00", "min_required_budget": "90.00", "shortfall": "40.00" },
     "evidence": [],
     "warnings": ["Greedy bounded LP infeasible: ..."],
     "error_code": "infeasible",
     "error_message": "Infeasible constraints: sum of channel minimum bounds (90.00) exceeds total budget (50.00) by 40.00."
   }
   ```
   Standard `error_code` values: `"unknown_tool"`, `"invalid_args"`, `"infeasible"`, `"insufficient_data"`, `"category_not_found"`, `"not_found"`, `"reconciliation_error"`, `"missing_tenant_context"`, `"tool_execution_error"`.

6. **Approval Structure (Contract with P3 — Pending P3 Merge):**
   - Expected `CFOAgentApprovalItem`: `{ id, run_id, recommendation_id, action_type, title, status: "pending"|"approved"|"rejected", proposed_payload, decision_note, decided_at, executed_at, execution_result }`
   - Expected `CFOAgentApprovalDecisionRequest`: `{ decision: "approve"|"reject", decision_note?: string }`
   - HTTP error statuses to handle in UI: `403` (RBAC insufficient role), `404` (not found / cross-tenant), `409` (concurrent active run, active import, or duplicate approval decision), `422` (validation failure).
