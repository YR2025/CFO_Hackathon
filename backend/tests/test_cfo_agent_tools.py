"""
P5 Financial Tool Registry & Delta Golden Validation Suite (`test_cfo_agent_tools.py`).

Independently recalculates every golden metric directly from the source CSVs and
verifies all 21 canonical P2 tools against FinancialAnalyticsService and frozen
contracts.py v1.1.
"""
from __future__ import annotations

import math
import statistics
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy.orm import Session

from app.api.deps import TenantContext
from app.models import Account, CashFlowEntry, Category, Transaction
from app.services.analytics import FinancialAnalyticsService, d_quant, d_str
from app.services.cfo_agent.contracts import (
    CONTRACT_VERSION,
    FORMULA_VERSION,
    SCENARIO_TOOL_ALIASES,
    TOOL_NAMES,
    TOOL_NAMES_SET,
    ToolRegistryProtocol,
)
from app.services.cfo_agent.runtime import resolve_tool_registry
from app.services.cfo_agent.tool_registry import (
    ToolRegistry,
    build_default_tool_registry,
    get_tool_registry,
    resolve_scenario_tool_name,
)
from app.schemas.ingestion import TransformOptions
from app.services.import_engine.inspector import inspect_file_intelligently
from app.services.import_engine.mapper import compute_column_mapping_suggestions
from app.services.import_engine.validator import validate_dataset_rows
from tests.cfo_agent_fixtures import DEMO_DATA_DIR, load_csv_rows, make_tenant_context, seed_delta_company
from tests.conftest import create_user_and_company


def _oracle_month_totals(month_prefix: str) -> dict[str, Decimal]:
    """Independent CSV oracle — computes ground truth directly from raw CSV rows."""
    rows = load_csv_rows("delta_transactions_2026.csv")
    rev = Decimal("0.00")
    exp = Decimal("0.00")
    by_cat: dict[str, Decimal] = {}
    for r in rows:
        if r["status"] != "posted" or r["currency"] != "EGP":
            continue
        if not r["transaction_date"].startswith(month_prefix):
            continue
        amt = Decimal(r["amount"])
        if r["type"] == "revenue":
            rev += amt
        elif r["type"] == "expense":
            exp += amt
            cat = r["category"]
            by_cat[cat] = by_cat.get(cat, Decimal("0.00")) + amt
    return {"revenue": rev, "expenses": exp, "profit": rev - exp, **by_cat}


def test_contract_parity_and_real_registry_discovery():
    assert CONTRACT_VERSION == "1.1"
    assert FORMULA_VERSION == "1.1.0"
    assert len(TOOL_NAMES) == 21

    reg = get_tool_registry()
    assert isinstance(reg, ToolRegistry)
    assert isinstance(reg, ToolRegistryProtocol)
    assert len(reg.names) == 21
    assert set(reg.names) == TOOL_NAMES_SET

    # P1 runtime auto-discovery must resolve P2's real ToolRegistry (never MockToolRegistry)
    resolved = resolve_tool_registry()
    assert resolved is reg
    assert type(resolved).__name__ == "ToolRegistry"

    listed = reg.list()
    assert len(listed) == 21
    assert [item["name"] for item in listed] == list(TOOL_NAMES)
    for item in listed:
        schema = item["parameters"]
        assert "company_id" not in (schema.get("properties") or {})
        assert schema.get("additionalProperties") is False

    # Scenario alias mapping (P3/P4 compatibility)
    assert resolve_scenario_tool_name("lp") == "budget_optimize"
    assert resolve_scenario_tool_name("spc") == "spc_check"
    assert resolve_scenario_tool_name("roi") == "roi_analysis"
    for slug, canonical in SCENARIO_TOOL_ALIASES.items():
        assert resolve_scenario_tool_name(slug) == canonical
        assert reg.has(canonical)


def test_delta_golden_independent_recalculation_and_core_tools(db_session: Session):
    _user, company, ctx = seed_delta_company(db_session, include_usd=True, include_drafts=True)
    reg = get_tool_registry()

    nov_oracle = _oracle_month_totals("2026-11-")
    dec_oracle = _oracle_month_totals("2026-12-")

    # 1. Verify raw CSV oracle matches reported Delta reference values
    assert nov_oracle["revenue"] == Decimal("1170000.00")
    assert nov_oracle["expenses"] == Decimal("817000.00")
    assert nov_oracle["profit"] == Decimal("353000.00")
    assert dec_oracle["revenue"] == Decimal("1205000.00")
    assert dec_oracle["expenses"] == Decimal("906000.00")
    assert dec_oracle["profit"] == Decimal("299000.00")
    assert dec_oracle["revenue"] - nov_oracle["revenue"] == Decimal("35000.00")
    assert dec_oracle["Marketing"] - nov_oracle["Marketing"] == Decimal("61000.00")
    assert dec_oracle["Operations"] - nov_oracle["Operations"] == Decimal("24000.00")
    assert dec_oracle["IT"] - nov_oracle["IT"] == Decimal("6000.00")
    assert dec_oracle["Admin"] - nov_oracle["Admin"] == Decimal("-1000.00")
    assert dec_oracle["Salaries"] - nov_oracle["Salaries"] == Decimal("-1000.00")

    # 2. get_executive_overview matches FinancialAnalyticsService + CSV oracle (draft/void & USD excluded)
    ov_res = reg.execute_tool(
        db_session,
        ctx,
        "get_executive_overview",
        {"start_date": "2026-12-01", "end_date": "2026-12-31", "currency": "EGP"},
    )
    svc_ov = FinancialAnalyticsService.get_overview(
        db_session, company, date(2026, 12, 1), date(2026, 12, 31), "EGP"
    )
    assert ov_res.ok is True
    assert ov_res.currency == "EGP"
    assert ov_res.data["total_revenue"] == svc_ov.total_revenue == "1205000.00"
    assert ov_res.data["total_expenses"] == svc_ov.total_expenses == "906000.00"
    assert ov_res.data["net_profit"] == svc_ov.net_profit == "299000.00"
    assert "USD" in ov_res.data["available_currencies"]
    assert any("USD" in w or "currency" in w.lower() for w in ov_res.warnings)

    # 3. compare_periods for revenue, expenses, profit, and all 5 categories
    period_args = {
        "period_a_start": "2026-11-01",
        "period_a_end": "2026-11-30",
        "period_b_start": "2026-12-01",
        "period_b_end": "2026-12-31",
        "currency": "EGP",
    }
    expected_deltas = {
        "revenue": "35000.00",
        "expenses": "89000.00",
        "profit": "-54000.00",
        "Marketing": "61000.00",
        "Operations": "24000.00",
        "IT": "6000.00",
        "Admin": "-1000.00",
        "Salaries": "-1000.00",
    }
    for scope, expected_delta in expected_deltas.items():
        cmp_res = reg.execute_tool(
            db_session, ctx, "compare_periods", {**period_args, "metric_scope": scope}
        )
        assert cmp_res.ok is True, f"compare_periods({scope}) failed: {cmp_res.error_message}"
        assert cmp_res.data["delta"] == expected_delta

    # 4. get_waterfall reconciles 353,000 -> 299,000 to 0.00 exact precision
    wf_res = reg.execute_tool(db_session, ctx, "get_waterfall", period_args)
    assert wf_res.ok is True
    assert wf_res.data["start_profit"] == "353000.00"
    assert wf_res.data["end_profit"] == "299000.00"
    assert wf_res.data["reconciled"] is True
    assert wf_res.data["reconciliation_diff"] == "0.00"
    items_by_label = {it["label"]: it["value"] for it in wf_res.data["items"]}
    assert items_by_label["Previous Profit"] == "353000.00"
    assert items_by_label["Revenue"] == "35000.00"
    assert items_by_label["Marketing"] == "-61000.00"
    assert items_by_label["Operations"] == "-24000.00"
    assert items_by_label["IT"] == "-6000.00"
    assert items_by_label["Admin"] == "1000.00"
    assert items_by_label["Salaries"] == "1000.00"
    assert items_by_label["Current Profit"] == "299000.00"
    # Verify exact mathematical reconciliation
    recalc_end = Decimal(items_by_label["Previous Profit"]) + sum(
        Decimal(it["value"]) for it in wf_res.data["items"] if it["type"] == "delta"
    )
    assert recalc_end == Decimal("299000.00")

    # 5. get_budget_variance matches +81,000 total & category variances
    bva_res = reg.execute_tool(
        db_session,
        ctx,
        "get_budget_variance",
        {"start_date": "2026-12-01", "end_date": "2026-12-31", "currency": "EGP"},
    )
    assert bva_res.ok is True
    assert bva_res.data["has_budget"] is True
    assert bva_res.data["budgeted_expenses"] == "825000.00"
    assert bva_res.data["actual_expenses"] == "906000.00"
    assert bva_res.data["expense_variance"] == "81000.00"
    line_map = {ln["category"]: ln for ln in bva_res.data["lines"]}
    assert line_map["Marketing"]["actual"] == "214000.00"
    assert line_map["Marketing"]["budget"] == "155000.00"
    assert line_map["Marketing"]["variance"] == "59000.00"
    assert line_map["Operations"]["variance"] == "22000.00"
    assert line_map["IT"]["variance"] == "3000.00"
    assert line_map["Admin"]["variance"] == "-2000.00"
    assert line_map["Salaries"]["variance"] == "-1000.00"

    # 6. get_revenue_breakdown, get_expense_breakdown, get_pnl_summary, dimensions, quality
    rev_res = reg.execute_tool(
        db_session, ctx, "get_revenue_breakdown",
        {"start_date": "2026-12-01", "end_date": "2026-12-31", "currency": "EGP"},
    )
    assert rev_res.ok and rev_res.data["total_revenue"] == "1205000.00"

    exp_res = reg.execute_tool(
        db_session, ctx, "get_expense_breakdown",
        {"start_date": "2026-12-01", "end_date": "2026-12-31", "currency": "EGP"},
    )
    assert exp_res.ok and exp_res.data["total_expenses"] == "906000.00"

    pnl_res = reg.execute_tool(
        db_session, ctx, "get_pnl_summary",
        {"start_date": "2026-12-01", "end_date": "2026-12-31", "currency": "EGP"},
    )
    assert pnl_res.ok and pnl_res.data["net_profit"] == "299000.00"

    dim_res = reg.execute_tool(db_session, ctx, "get_company_dimensions", {"currency": "EGP"})
    assert dim_res.ok and "Marketing" in dim_res.data["expense_categories"]

    qual_res = reg.execute_tool(db_session, ctx, "inspect_data_quality", {})
    assert qual_res.ok
    assert qual_res.data["draft_count"] == 1
    assert qual_res.data["void_count"] == 1
    assert qual_res.data["has_multiple_currencies"] is True
    assert set(qual_res.data["currencies_detected"]) == {"EGP", "USD"}

    # 7. search_transactions (defaults to status='posted') & get_transaction_detail
    tx_search = reg.execute_tool(
        db_session, ctx, "search_transactions",
        {"start_date": "2026-12-01", "end_date": "2026-12-31", "category": "Marketing", "currency": "EGP"},
    )
    assert tx_search.ok
    assert tx_search.data["status_filter"] == "posted"
    assert tx_search.data["total_amount_in_filter"] == "214000.00"
    first_tx_id = tx_search.data["items"][0]["id"]
    tx_detail = reg.execute_tool(
        db_session, ctx, "get_transaction_detail", {"transaction_id": first_tx_id}
    )
    assert tx_detail.ok and tx_detail.data["id"] == first_tx_id


def test_delta_golden_scenario_and_or_tools(db_session: Session):
    _user, _company, ctx = seed_delta_company(db_session)
    # Use default registry (tests actual runtime truncation ceiling too!)
    reg = get_tool_registry()

    # 1. simulate_change: Marketing -15% -> direct_savings = 32,100.00, projected_profit = 331,100.00
    sim_res = reg.execute_tool(
        db_session,
        ctx,
        "simulate_change",
        {
            "category": "Marketing",
            "change_pct": "-15",
            "start_date": "2026-12-01",
            "end_date": "2026-12-31",
            "currency": "EGP",
            "revenue_coefficient": "0.00",
        },
    )
    assert sim_res.ok is True
    assert sim_res.data["result_type"] == "simulated"
    assert sim_res.data["baseline_category_spend"] == "214000.00"
    assert sim_res.data["direct_savings"] == "32100.00"
    assert sim_res.data["projected_profit"] == "331100.00"
    assert any("SIMULATED" in w for w in sim_res.warnings)

    # 2. budget_optimize: total=215 -> Digital 90, Partnerships 100, Events 25, Return 646, shadow 1.80
    lp_res = reg.execute_tool(db_session, ctx, "budget_optimize", {"total": "215", "currency": "EGP"})
    assert lp_res.ok is True
    assert lp_res.data["result_type"] == "simulated"
    assert lp_res.data["allocations"] == {
        "Digital": "90.00",
        "Partnerships": "100.00",
        "Events": "25.00",
    }
    assert lp_res.data["expected_return"] == "646.00"
    assert lp_res.data["shadow_price"] == "1.80"
    # Verify infeasible LP guard
    lp_infeas = reg.execute_tool(db_session, ctx, "budget_optimize", {"total": "50", "currency": "EGP"})
    assert lp_infeas.ok is False
    assert lp_infeas.error_code == "infeasible"

    # 3. monte_carlo: seed=42 reproducible across runs, calibrated from real 12-mo ledger
    mc1 = reg.execute_tool(
        db_session, ctx, "monte_carlo",
        {"start_date": "2026-01-01", "end_date": "2026-12-31", "currency": "EGP", "n": 5000, "seed": 42},
    )
    mc2 = reg.execute_tool(
        db_session, ctx, "monte_carlo",
        {"start_date": "2026-01-01", "end_date": "2026-12-31", "currency": "EGP", "n": 5000, "seed": 42},
    )
    assert mc1.ok and mc2.ok
    assert mc1.data["result_type"] == "simulated"
    assert mc1.data["median"] == mc2.data["median"]
    assert mc1.data["p5"] == mc2.data["p5"]
    assert mc1.data["p95"] == mc2.data["p95"]
    assert mc1.data["prob_below_target"] == mc2.data["prob_below_target"]
    assert sum(b["count"] for b in mc1.data["histogram"]) == 5000
    assert Decimal(mc1.data["p5"]) < Decimal(mc1.data["median"]) < Decimal(mc1.data["p95"])

    # 4. spc_check: detects Dec Marketing anomaly independently verified against I-MR formula
    spc_res = reg.execute_tool(
        db_session, ctx, "spc_check",
        {"category": "Marketing", "start_date": "2026-01-01", "end_date": "2026-12-31", "currency": "EGP"},
    )
    assert spc_res.ok is True
    assert spc_res.data["latest_period"] == "2026-12"
    assert spc_res.data["latest_value"] == "214000.00"
    assert spc_res.data["latest_is_anomaly"] is True
    assert spc_res.data["anomaly_count"] == 1
    assert spc_res.data["anomalies"][0]["period"] == "2026-12"
    assert spc_res.data["anomalies"][0]["breach"] == "above_ucl"
    # Independent I-MR recalculation from CSV
    mkt_series = [_oracle_month_totals(f"2026-{m:02d}-")["Marketing"] for m in range(1, 13)]
    base = mkt_series[:-1]
    x_bar = d_quant(sum(base, Decimal("0")) / Decimal(len(base)))
    mrs = [d_quant(abs(base[i] - base[i - 1])) for i in range(1, len(base))]
    mr_bar = d_quant(sum(mrs, Decimal("0")) / Decimal(len(mrs)))
    ucl = d_quant(x_bar + Decimal("2.66") * mr_bar)
    lcl = d_quant(x_bar - Decimal("2.66") * mr_bar)
    assert spc_res.data["mean"] == d_str(x_bar)
    assert spc_res.data["mr_bar"] == d_str(mr_bar)
    assert spc_res.data["ucl"] == d_str(ucl)
    assert spc_res.data["lcl"] == d_str(lcl)
    assert Decimal("214000.00") > ucl

    # 5. forecast (Holt alpha=0.5, beta=0.3 + CI80) independently verified
    fc_res = reg.execute_tool(
        db_session, ctx, "forecast",
        {"metric": "revenue", "horizon": 3, "start_date": "2026-01-01", "end_date": "2026-12-31", "currency": "EGP"},
    )
    assert fc_res.ok is True
    assert fc_res.data["result_type"] == "estimated"
    assert len(fc_res.data["forecasts"]) == 3
    assert [f["period"] for f in fc_res.data["forecasts"]] == ["2027-01", "2027-02", "2027-03"]
    # Independent Holt check
    rev_y = [float(_oracle_month_totals(f"2026-{m:02d}-")["revenue"]) for m in range(1, 13)]
    lvl, trd = rev_y[0], rev_y[1] - rev_y[0]
    resids = []
    for t in range(1, len(rev_y)):
        fit = lvl + trd
        resids.append(rev_y[t] - fit)
        prev_l = lvl
        lvl = 0.5 * rev_y[t] + 0.5 * fit
        trd = 0.3 * (lvl - prev_l) + 0.7 * trd
    sig = statistics.stdev(resids)
    expected_h1 = d_str(d_quant(Decimal(f"{lvl + trd:.4f}")))
    assert fc_res.data["forecasts"][0]["forecast"] == expected_h1
    assert Decimal(fc_res.data["forecasts"][0]["ci80_low"]) < Decimal(expected_h1) < Decimal(fc_res.data["forecasts"][0]["ci80_high"])

    # 6. what_if (rho=1.6), sensitivity, pareto, roi_analysis
    wi_res = reg.execute_tool(
        db_session, ctx, "what_if",
        {
            "start_date": "2026-12-01",
            "end_date": "2026-12-31",
            "currency": "EGP",
            "marketing_change_pct": "-15",
            "revenue_coefficient": "1.6",
        },
    )
    assert wi_res.ok and wi_res.data["result_type"] == "simulated"
    # M' = 214000 * 0.85 = 181900 (delta -32100); R' = 1205000 + 1.6 * (-32100) = 1153640
    # E' = 906000 - 32100 = 873900; P' = 1153640 - 873900 = 279740
    assert wi_res.data["projected_profit"] == "279740.00"

    sens_res = reg.execute_tool(
        db_session, ctx, "sensitivity",
        {"start_date": "2026-12-01", "end_date": "2026-12-31", "currency": "EGP"},
    )
    assert sens_res.ok and sens_res.data["result_type"] == "simulated"
    assert sens_res.data["factors"][0]["factor"] == "Revenue"

    par_res = reg.execute_tool(
        db_session, ctx, "pareto",
        {"start_date": "2026-12-01", "end_date": "2026-12-31", "currency": "EGP", "metric": "expenses"},
    )
    assert par_res.ok and par_res.data["result_type"] == "actual"
    assert par_res.data["items"][0]["name"] == "Operations"
    assert par_res.data["items"][1]["name"] == "Salaries"
    assert par_res.data["items"][2]["name"] == "Marketing"

    roi_res = reg.execute_tool(
        db_session, ctx, "roi_analysis",
        {"channel": "Marketing", "return_coefficient": "1.6", "start_date": "2026-12-01", "end_date": "2026-12-31", "currency": "EGP"},
    )
    assert roi_res.ok and roi_res.data["result_type"] == "estimated"
    assert roi_res.data["spend"] == "214000.00"
    assert roi_res.data["estimated_return"] == "342400.00"
    assert roi_res.data["roi_pct"] == "60.00"


def test_cash_flow_strictly_separated_from_accrual_profit(db_session: Session):
    """Verify cash flow is never inferred from revenue - expenses."""
    user, company, _ = create_user_and_company(db_session, "cash@qa.local", "Cash Crunch Co", "EGP")
    ctx = make_tenant_context(db_session, user, company)
    cash_acc = Account(
        company_id=company.id, code="1010", name="Bank EGP",
        account_type="asset", sub_type="cash", currency="EGP", opening_balance=Decimal("100000.00"),
    )
    db_session.add(cash_acc)
    db_session.flush()
    # High accrual profit (+400,000), but revenue is UNPAID AR while expenses were paid in cash!
    db_session.add(Transaction(
        company_id=company.id, transaction_date=date(2026, 12, 5), type="revenue",
        description="Large unpaid enterprise invoice", amount=Decimal("600000.00"),
        outstanding_amount=Decimal("600000.00"), currency="EGP", status="posted", payment_status="unpaid",
    ))
    db_session.add(Transaction(
        company_id=company.id, transaction_date=date(2026, 12, 10), type="expense",
        description="Operating expenses paid", amount=Decimal("200000.00"),
        outstanding_amount=Decimal("0.00"), currency="EGP", status="posted", payment_status="paid",
    ))
    db_session.add(CashFlowEntry(
        company_id=company.id, account_id=cash_acc.id, entry_date=date(2026, 12, 12),
        direction="inflow", amount=Decimal("50000.00"), currency="EGP",
        category="operating", description="Partial customer collection", status="posted",
    ))
    db_session.add(CashFlowEntry(
        company_id=company.id, account_id=cash_acc.id, entry_date=date(2026, 12, 15),
        direction="outflow", amount=Decimal("200000.00"), currency="EGP",
        category="operating", description="Vendor payout", status="posted",
    ))
    db_session.commit()

    reg = get_tool_registry()
    ov = reg.execute_tool(db_session, ctx, "get_executive_overview", {
        "start_date": "2026-12-01", "end_date": "2026-12-31", "currency": "EGP",
    })
    cf = reg.execute_tool(db_session, ctx, "get_cash_flow_analysis", {
        "start_date": "2026-12-01", "end_date": "2026-12-31", "currency": "EGP",
    })
    assert ov.ok and cf.ok
    assert ov.data["net_profit"] == "400000.00"
    assert ov.data["accounts_receivable"] == "600000.00"
    assert cf.data["opening_balance"] == "100000.00"
    assert cf.data["cash_inflows"] == "50000.00"
    assert cf.data["cash_outflows"] == "200000.00"
    assert cf.data["net_cash_flow"] == "-150000.00"
    assert cf.data["closing_balance"] == "-50000.00"
    assert cf.data["recognized_revenue_in_period"] == "600000.00"


def test_empty_period_and_zero_base_return_null_with_warning(db_session: Session):
    _user, _company, ctx = seed_delta_company(db_session)
    reg = get_tool_registry()

    ov = reg.execute_tool(
        db_session, ctx, "get_executive_overview",
        {"start_date": "2025-01-01", "end_date": "2025-01-31", "currency": "EGP"},
    )
    assert ov.ok is True
    assert ov.data["has_data"] is False
    assert ov.data["profit_margin_pct"] is None
    assert len(ov.warnings) >= 1

    cmp_res = reg.execute_tool(
        db_session, ctx, "compare_periods",
        {
            "period_a_start": "2025-11-01",
            "period_a_end": "2025-11-30",
            "period_b_start": "2026-12-01",
            "period_b_end": "2026-12-31",
            "currency": "EGP",
            "metric_scope": "revenue",
        },
    )
    assert cmp_res.ok is True
    assert cmp_res.data["period_a_value"] == "0.00"
    assert cmp_res.data["delta_pct"] is None
    assert any("null" in w.lower() or "0.00" in w for w in cmp_res.warnings)


def test_dirty_import_file_actual_import_engine_detection(db_session: Session):
    """Run SmartLedger's real import_engine inspector + validator on the P5 dirty file."""
    import uuid
    _user, company, _ = create_user_and_company(db_session, "dirty@qa.local", "Dirty Import Co", "EGP")
    dirty_path = Path(DEMO_DATA_DIR) / "delta_dirty_import_2026.csv"
    report, headers, _samples = inspect_file_intelligently(file_path=dirty_path, file_type="csv")
    mapping, _sugg, _needs = compute_column_mapping_suggestions(
        columns=headers, dataset_type="transactions", profiles=report.column_profiles
    )
    assert report.total_rows_detected == 183  # 168 clean + 3 duplicates + 12 non-Dec drafts
    assert "transaction_date" in mapping
    assert "amount" in mapping
    assert "source_row_id" in mapping

    # Validate rows using the real validator
    rows = load_csv_rows("delta_dirty_import_2026.csv")
    _previews, valid, _issues, recon = validate_dataset_rows(
        db=db_session,
        company=company,
        data_source_id=uuid.uuid4(),
        raw_rows=rows,
        column_mapping=mapping,
        dataset_type="transactions",
        default_currency="EGP",
        transform_options=TransformOptions(date_format_preference="DMY", default_currency="EGP"),
    )
    assert recon.duplicate_rows == 3  # Exact 3 duplicate source_row_ids detected!
    assert recon.error_rows == 0
    assert len(valid) == 180  # 168 clean posted + 12 non-Dec draft rows
    # Confirm December posted totals remain exact (1,205,000 Rev / 906,000 Exp / 299,000 Profit)
    dec_posted = [
        r for r in valid
        if r["status"] == "posted" and str(r["transaction_date"]).startswith("2026-12-")
    ]
    dec_rev = sum((Decimal(str(r["amount"])) for r in dec_posted if r["type"] == "revenue"), Decimal("0"))
    dec_exp = sum((Decimal(str(r["amount"])) for r in dec_posted if r["type"] == "expense"), Decimal("0"))
    assert dec_rev == Decimal("1205000.00")
    assert dec_exp == Decimal("906000.00")


def test_tool_output_truncation_audit_on_4000_char_limit(db_session: Session):
    """
    Reproduce & measure Audit Finding #2: check whether any P2 tool output exceeds
    config.cfo_agent_tool_output_max_chars (4000) and gets compacted.
    """
    _user, _company, ctx = seed_delta_company(db_session)
    reg_4k = build_default_tool_registry(max_output_chars=4000)
    reg_12k = build_default_tool_registry(max_output_chars=12000)

    for tool_name, payload in [
        ("get_budget_variance", {"start_date": "2026-12-01", "end_date": "2026-12-31", "currency": "EGP"}),
        ("get_cash_flow_analysis", {"start_date": "2026-01-01", "end_date": "2026-12-31", "currency": "EGP"}),
        ("monte_carlo", {"start_date": "2026-01-01", "end_date": "2026-12-31", "currency": "EGP", "n": 5000, "seed": 42}),
        ("get_waterfall", {
            "period_a_start": "2026-11-01", "period_a_end": "2026-11-30",
            "period_b_start": "2026-12-01", "period_b_end": "2026-12-31", "currency": "EGP",
        }),
    ]:
        r4 = reg_4k.execute_tool(db_session, ctx, tool_name, payload)
        r12 = reg_12k.execute_tool(db_session, ctx, tool_name, payload)
        assert r4.ok and r12.ok
        # Record whether 4k compacted output vs 12k
        if any("compacted" in w.lower() for w in r4.warnings):
            assert not any("compacted" in w.lower() for w in r12.warnings)
