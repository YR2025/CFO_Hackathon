"""
SmartLedger Financial Accuracy Audit — API Integration & Independent SQL / Pandas Oracle Verification.

Cross-verifies live HTTP API responses against three completely independent oracles:
  1. Manual Golden Expected Results (expected_results.json)
  2. Independent Raw SQL aggregation (sqlalchemy.text queries directly on tables)
  3. Independent Pandas Decimal aggregation directly from source CSVs

Also verifies dashboard date filtering, chart data parity, CSV report exports,
and KPI-to-Transactions drill-down reconciliation.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP

import pandas as pd
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.golden_helpers import (
    GOLDEN_CF_CSV,
    GOLDEN_TX_CSV,
    load_expected_results,
    load_golden_budgets_spec,
    seed_golden_company,
)

Q = Decimal("0.01")


def _d(val) -> Decimal:
    if val is None or (isinstance(val, float) and pd.isna(val)) or str(val).strip() == "":
        return Decimal("0.00")
    return Decimal(str(val).strip()).quantize(Q, rounding=ROUND_HALF_UP)


def _pct(num: Decimal, den: Decimal) -> str | None:
    if den == Decimal("0.00"):
        return None
    return f"{((num / den) * Decimal('100')).quantize(Q, rounding=ROUND_HALF_UP):.2f}"


def _independent_sql_oracle(
    db: Session,
    company_id_hex: str,
    start_str: str,
    end_str: str,
    currency: str,
) -> dict[str, str | int | None]:
    """Compute core KPIs using raw SQL completely independent of FinancialAnalyticsService."""
    # Note: SQLite stores UUID(as_uuid=True) as 32-char lowercase hex without hyphens
    row = db.execute(
        text(
            """
            SELECT
                COALESCE(SUM(CASE WHEN t.type='revenue' THEN t.amount ELSE 0 END), 0) AS total_rev,
                COALESCE(SUM(CASE WHEN t.type='revenue' AND COALESCE(c.classification, t.operating_classification)='operating' THEN t.amount ELSE 0 END), 0) AS op_rev,
                COALESCE(SUM(CASE WHEN t.type='revenue' AND COALESCE(c.classification, t.operating_classification)='non_operating' THEN t.amount ELSE 0 END), 0) AS nonop_rev,
                COALESCE(SUM(CASE WHEN t.type='expense' THEN t.amount ELSE 0 END), 0) AS total_exp,
                COALESCE(SUM(CASE WHEN t.type='expense' AND COALESCE(c.classification, t.operating_classification)='operating' THEN t.amount ELSE 0 END), 0) AS op_exp,
                COALESCE(SUM(CASE WHEN t.type='expense' AND COALESCE(c.classification, t.operating_classification)='non_operating' THEN t.amount ELSE 0 END), 0) AS nonop_exp,
                COALESCE(SUM(CASE WHEN t.type='adjustment' THEN t.amount ELSE 0 END), 0) AS total_adj,
                SUM(CASE WHEN t.type='adjustment' THEN 1 ELSE 0 END) AS adj_cnt
            FROM transactions t
            LEFT JOIN categories c ON t.category_id = c.id
            WHERE t.company_id = :cid
              AND t.currency = :ccy
              AND t.status = 'posted'
              AND t.transaction_date >= :sd
              AND t.transaction_date <= :ed
            """
        ),
        {"cid": company_id_hex, "ccy": currency, "sd": start_str, "ed": end_str},
    ).mappings().one()

    ar_ap = db.execute(
        text(
            """
            SELECT
                COALESCE(SUM(CASE WHEN type='revenue' THEN CASE WHEN outstanding_amount > 0 THEN outstanding_amount WHEN payment_status='unpaid' THEN amount ELSE 0 END ELSE 0 END), 0) AS ar,
                COALESCE(SUM(CASE WHEN type='expense' THEN CASE WHEN outstanding_amount > 0 THEN outstanding_amount WHEN payment_status='unpaid' THEN amount ELSE 0 END ELSE 0 END), 0) AS ap
            FROM transactions
            WHERE company_id = :cid
              AND currency = :ccy
              AND status = 'posted'
              AND payment_status IN ('unpaid', 'partially_paid')
              AND transaction_date <= :ed
            """
        ),
        {"cid": company_id_hex, "ccy": currency, "ed": end_str},
    ).mappings().one()

    acct_open = _d(
        db.execute(
            text(
                """
                SELECT COALESCE(SUM(opening_balance), 0)
                FROM accounts
                WHERE company_id = :cid AND currency = :ccy AND sub_type = 'cash' AND is_active = 1
                """
            ),
            {"cid": company_id_hex, "ccy": currency},
        ).scalar()
    )

    cf = db.execute(
        text(
            """
            SELECT
                COALESCE(SUM(CASE WHEN entry_date < :sd AND direction='inflow' THEN amount WHEN entry_date < :sd AND direction='outflow' THEN -amount ELSE 0 END), 0) AS prior_net,
                COALESCE(SUM(CASE WHEN entry_date >= :sd AND entry_date <= :ed AND direction='inflow' THEN amount ELSE 0 END), 0) AS inflows,
                COALESCE(SUM(CASE WHEN entry_date >= :sd AND entry_date <= :ed AND direction='outflow' THEN amount ELSE 0 END), 0) AS outflows
            FROM cash_flow_entries
            WHERE company_id = :cid AND currency = :ccy AND status = 'posted'
            """
        ),
        {"cid": company_id_hex, "ccy": currency, "sd": start_str, "ed": end_str},
    ).mappings().one()

    total_rev = _d(row["total_rev"])
    op_rev = _d(row["op_rev"])
    nonop_rev = _d(row["nonop_rev"])
    total_exp = _d(row["total_exp"])
    op_exp = _d(row["op_exp"])
    nonop_exp = _d(row["nonop_exp"])
    op_profit = (op_rev - op_exp).quantize(Q)
    net_nonop = (nonop_rev - nonop_exp).quantize(Q)
    net_profit = (op_profit + net_nonop).quantize(Q)
    opening_cash = (acct_open + _d(cf["prior_net"])).quantize(Q)
    inflows = _d(cf["inflows"])
    outflows = _d(cf["outflows"])
    net_cf = (inflows - outflows).quantize(Q)
    closing_cash = (opening_cash + net_cf).quantize(Q)

    return {
        "total_revenue": f"{total_rev:.2f}",
        "operating_revenue": f"{op_rev:.2f}",
        "non_operating_revenue": f"{nonop_rev:.2f}",
        "total_expenses": f"{total_exp:.2f}",
        "operating_expenses": f"{op_exp:.2f}",
        "non_operating_expenses": f"{nonop_exp:.2f}",
        "net_non_operating": f"{net_nonop:.2f}",
        "operating_profit": f"{op_profit:.2f}",
        "net_profit": f"{net_profit:.2f}",
        "profit_margin_pct": _pct(net_profit, total_rev),
        "total_adjustments": f"{_d(row['total_adj']):.2f}",
        "adjustments_count": int(row["adj_cnt"] or 0),
        "accounts_receivable": f"{_d(ar_ap['ar']):.2f}",
        "accounts_payable": f"{_d(ar_ap['ap']):.2f}",
        "opening_balance": f"{opening_cash:.2f}",
        "cash_inflows": f"{inflows:.2f}",
        "cash_outflows": f"{outflows:.2f}",
        "net_cash_flow": f"{net_cf:.2f}",
        "closing_balance": f"{closing_cash:.2f}",
    }


def _independent_pandas_oracle(start_str: str, end_str: str, currency: str) -> dict[str, str | int | None]:
    """Compute core KPIs via Pandas directly from raw Golden CSVs using exact Decimal arithmetic."""
    tx_df = pd.read_csv(GOLDEN_TX_CSV, dtype=str).fillna("")
    # Independently filter valid, non-duplicate rows using first-seen external_id & business rules
    valid_rows = []
    seen_ids = set()
    for _, r in tx_df.iterrows():
        eid = r["external_id"].strip()
        if eid in seen_ids:
            continue
        if r["type"] not in ("revenue", "expense", "adjustment"):
            continue
        if not r["description"].strip() or len(r["currency"].strip()) != 3:
            continue
        try:
            date.fromisoformat(r["transaction_date"].strip())
            amt = _d(r["amount"])
            if amt < Decimal("0.00"):
                continue
            out_raw = r["outstanding_amount"].strip()
            if out_raw == "":
                out_amt = Decimal("0.00") if r["payment_status"] == "paid" else amt
            else:
                out_amt = _d(out_raw)
                if out_amt < Decimal("0.00"):
                    continue
        except Exception:
            continue
        seen_ids.add(eid)
        valid_rows.append(
            {
                "date": r["transaction_date"].strip(),
                "type": r["type"].strip(),
                "amount": amt,
                "outstanding": out_amt,
                "currency": r["currency"].strip().upper(),
                "status": r["status"].strip(),
                "payment_status": r["payment_status"].strip(),
                "classification": r["classification"].strip() or "operating",
            }
        )

    vdf = pd.DataFrame(valid_rows)
    posted_ccy = vdf[(vdf["currency"] == currency) & (vdf["status"] == "posted")]
    in_range = posted_ccy[(posted_ccy["date"] >= start_str) & (posted_ccy["date"] <= end_str)]

    def _sum(df_sub: pd.DataFrame, col: str = "amount") -> Decimal:
        return sum(df_sub[col].tolist(), Decimal("0.00")).quantize(Q)

    op_rev = _sum(in_range[(in_range["type"] == "revenue") & (in_range["classification"] == "operating")])
    nonop_rev = _sum(in_range[(in_range["type"] == "revenue") & (in_range["classification"] == "non_operating")])
    total_rev = (op_rev + nonop_rev).quantize(Q)
    op_exp = _sum(in_range[(in_range["type"] == "expense") & (in_range["classification"] == "operating")])
    nonop_exp = _sum(in_range[(in_range["type"] == "expense") & (in_range["classification"] == "non_operating")])
    total_exp = (op_exp + nonop_exp).quantize(Q)
    op_profit = (op_rev - op_exp).quantize(Q)
    net_nonop = (nonop_rev - nonop_exp).quantize(Q)
    net_profit = (op_profit + net_nonop).quantize(Q)

    adj_df = in_range[in_range["type"] == "adjustment"]
    total_adj = _sum(adj_df)

    # AR & AP cumulative <= end_date
    upto_end = posted_ccy[(posted_ccy["date"] <= end_str) & (posted_ccy["payment_status"].isin(["unpaid", "partially_paid"]))]
    ar = _sum(upto_end[upto_end["type"] == "revenue"], "outstanding")
    ap = _sum(upto_end[upto_end["type"] == "expense"], "outstanding")

    # Combine auto-generated cash settlements + standalone cash_flow.csv + account opening
    cf_rows = []
    for _, r in posted_ccy.iterrows():
        if r["type"] in ("revenue", "expense") and r["payment_status"] in ("paid", "partially_paid"):
            paid = (r["amount"] - r["outstanding"]).quantize(Q)
            if paid > Decimal("0.00"):
                cf_rows.append(
                    {
                        "date": r["date"],
                        "direction": "inflow" if r["type"] == "revenue" else "outflow",
                        "amount": paid,
                    }
                )

    raw_cf = pd.read_csv(GOLDEN_CF_CSV, dtype=str).fillna("")
    seen_cf = set()
    for _, r in raw_cf.iterrows():
        eid = r["external_id"].strip()
        if eid in seen_cf:
            continue
        amt = _d(r["amount"])
        if amt < Decimal("0.00"):
            continue
        seen_cf.add(eid)
        if r["currency"].strip().upper() == currency and r["status"].strip() == "posted":
            cf_rows.append({"date": r["entry_date"].strip(), "direction": r["direction"].strip(), "amount": amt})

    cf_df = pd.DataFrame(cf_rows)
    base_open = _d(load_golden_budgets_spec()["cash_account_opening_egp"]) if currency == "EGP" else Decimal("0.00")
    prior_cf = cf_df[cf_df["date"] < start_str]
    period_cf = cf_df[(cf_df["date"] >= start_str) & (cf_df["date"] <= end_str)]

    prior_net = _sum(prior_cf[prior_cf["direction"] == "inflow"]) - _sum(prior_cf[prior_cf["direction"] == "outflow"])
    opening = (base_open + prior_net).quantize(Q)
    inflows = _sum(period_cf[period_cf["direction"] == "inflow"])
    outflows = _sum(period_cf[period_cf["direction"] == "outflow"])
    net_cf = (inflows - outflows).quantize(Q)
    closing = (opening + net_cf).quantize(Q)

    return {
        "total_revenue": f"{total_rev:.2f}",
        "operating_revenue": f"{op_rev:.2f}",
        "non_operating_revenue": f"{nonop_rev:.2f}",
        "total_expenses": f"{total_exp:.2f}",
        "operating_expenses": f"{op_exp:.2f}",
        "non_operating_expenses": f"{nonop_exp:.2f}",
        "net_non_operating": f"{net_nonop:.2f}",
        "operating_profit": f"{op_profit:.2f}",
        "net_profit": f"{net_profit:.2f}",
        "profit_margin_pct": _pct(net_profit, total_rev),
        "total_adjustments": f"{total_adj:.2f}",
        "adjustments_count": int(len(adj_df)),
        "accounts_receivable": f"{ar:.2f}",
        "accounts_payable": f"{ap:.2f}",
        "opening_balance": f"{opening:.2f}",
        "cash_inflows": f"{inflows:.2f}",
        "cash_outflows": f"{outflows:.2f}",
        "net_cash_flow": f"{net_cf:.2f}",
        "closing_balance": f"{closing:.2f}",
    }


def test_four_way_verification_api_vs_manual_vs_sql_vs_pandas(client: TestClient, db_session: Session):
    ctx = seed_golden_company(
        db_session,
        email="fourway@audit.test",
        include_cash_account_opening=True,
        include_standalone_cash_flow=True,
        include_budget=True,
    )
    headers = ctx["headers"]
    cid_hex = ctx["company"].id.hex
    expected_h1 = load_expected_results()["periods"]["2026_H1_EGP"]

    # 1. Live HTTP API responses
    ov_res = client.get("/api/v1/analytics/overview?start_date=2026-01-01&end_date=2026-06-30&currency=EGP", headers=headers)
    cf_res = client.get("/api/v1/analytics/cash-flow?start_date=2026-01-01&end_date=2026-06-30&currency=EGP", headers=headers)
    bva_res = client.get("/api/v1/analytics/budget-vs-actual?start_date=2026-01-01&end_date=2026-06-30&currency=EGP", headers=headers)
    pnl_res = client.get("/api/v1/reports/profit_and_loss?start_date=2026-01-01&end_date=2026-06-30&currency=EGP", headers=headers)
    pnl_csv_res = client.get("/api/v1/reports/profit_and_loss/export?format=csv&start_date=2026-01-01&end_date=2026-06-30&currency=EGP", headers=headers)

    assert ov_res.status_code == 200
    assert cf_res.status_code == 200
    assert bva_res.status_code == 200
    assert pnl_res.status_code == 200
    assert pnl_csv_res.status_code == 200

    ov = ov_res.json()
    cf = cf_res.json()
    bva = bva_res.json()
    pnl = pnl_res.json()

    # 2. Independent SQL Oracle & Pandas Oracle
    sql_oracle = _independent_sql_oracle(db_session, cid_hex, "2026-01-01", "2026-06-30", "EGP")
    pd_oracle = _independent_pandas_oracle("2026-01-01", "2026-06-30", "EGP")

    # 3. Assert 4-way equality across API, SQL, Pandas, and Manual Golden JSON
    for k in (
        "total_revenue",
        "operating_revenue",
        "non_operating_revenue",
        "total_expenses",
        "operating_expenses",
        "non_operating_expenses",
        "net_non_operating",
        "operating_profit",
        "net_profit",
        "profit_margin_pct",
        "total_adjustments",
        "adjustments_count",
    ):
        assert ov[k] == sql_oracle[k] == pd_oracle[k] == expected_h1[k], f"4-way mismatch on {k}"

    assert ov["accounts_receivable"] == sql_oracle["accounts_receivable"] == pd_oracle["accounts_receivable"] == expected_h1["accounts_receivable_as_of_end"]
    assert ov["accounts_payable"] == sql_oracle["accounts_payable"] == pd_oracle["accounts_payable"] == expected_h1["accounts_payable_as_of_end"]

    for cf_k in ("opening_balance", "cash_inflows", "cash_outflows", "net_cash_flow", "closing_balance"):
        assert cf[cf_k] == sql_oracle[cf_k] == pd_oracle[cf_k] == expected_h1["combined_cash_flow"][cf_k], (
            f"4-way cash flow mismatch on {cf_k}"
        )
    assert ov["cash_balance"] == cf["closing_balance"]

    # 4. Budget vs Actual API matches Golden Expected
    for bk, bv in expected_h1["budget_vs_actual"].items():
        assert bva[bk] == bv

    # 5. Chart time-series aggregation parity
    assert ov["revenue_vs_expenses"] == expected_h1["monthly_revenue_vs_expenses"]
    chart_rev_sum = sum((Decimal(p["revenue"]) for p in ov["revenue_vs_expenses"]), Decimal("0.00"))
    chart_exp_sum = sum((Decimal(p["expenses"]) for p in ov["revenue_vs_expenses"]), Decimal("0.00"))
    assert f"{chart_rev_sum:.2f}" == ov["total_revenue"]
    assert f"{chart_exp_sum:.2f}" == ov["total_expenses"]

    # 6. P&L Report JSON & CSV export match Overview Net Profit & Adjustments
    assert pnl["summary"]["net_profit"] == ov["net_profit"]
    assert pnl["summary"]["total_adjustments"] == ov["total_adjustments"]
    assert "32400.01" in pnl_csv_res.text
    assert "2000.75" in pnl_csv_res.text


def test_api_date_range_filtering_and_invalid_range_rejection(client: TestClient, db_session: Session):
    ctx = seed_golden_company(db_session, email="dates@audit.test")
    headers = ctx["headers"]
    periods = load_expected_results()["periods"]

    # Inverted date range returns HTTP 400
    bad = client.get("/api/v1/analytics/overview?start_date=2026-06-30&end_date=2026-01-01&currency=EGP", headers=headers)
    assert bad.status_code == 400

    # Q1 vs Q2 filter switching
    q1 = client.get("/api/v1/analytics/overview?start_date=2026-01-01&end_date=2026-03-31&currency=EGP", headers=headers).json()
    q2 = client.get("/api/v1/analytics/overview?start_date=2026-04-01&end_date=2026-06-30&currency=EGP", headers=headers).json()
    assert q1["total_revenue"] == periods["2026_Q1_EGP"]["total_revenue"]
    assert q2["total_revenue"] == periods["2026_Q2_EGP"]["total_revenue"]

    # Empty historical range returns has_data=False and zero totals
    empty = client.get("/api/v1/analytics/overview?start_date=2024-01-01&end_date=2024-12-31&currency=EGP", headers=headers).json()
    assert empty["has_data"] is False
    assert empty["total_revenue"] == "0.00"


def test_posted_filtered_transactions_endpoint_reconciles_to_revenue_and_expense_kpis(
    client: TestClient, db_session: Session
):
    ctx = seed_golden_company(db_session, email="tx_recon@audit.test")
    headers = ctx["headers"]

    ov = client.get("/api/v1/analytics/overview?start_date=2026-01-01&end_date=2026-06-30&currency=EGP", headers=headers).json()

    tx_rev_posted = client.get(
        "/api/v1/transactions?start_date=2026-01-01&end_date=2026-06-30&type=revenue&status=posted&currency=EGP&page_size=200",
        headers=headers,
    ).json()
    tx_exp_posted = client.get(
        "/api/v1/transactions?start_date=2026-01-01&end_date=2026-06-30&type=expense&status=posted&currency=EGP&page_size=200",
        headers=headers,
    ).json()

    assert tx_rev_posted["total_amount_in_filter"] == ov["total_revenue"]
    assert tx_exp_posted["total_amount_in_filter"] == ov["total_expenses"]


def test_audit_overview_kpi_drilldown_urls_reconcile_with_parent_kpis(client: TestClient, db_session: Session):
    """
    Strict audit check replicating the EXACT query params that OverviewPage.tsx navigates to
    when a user clicks Total Revenue, Total Expenses, or Accounts Receivable KPI cards
    (OverviewPage.tsx lines 132, 141, 194 -> TransactionsPage.tsx lines 75-89).
    """
    ctx = seed_golden_company(db_session, email="drilldown@audit.test")
    headers = ctx["headers"]

    ov = client.get("/api/v1/analytics/overview?start_date=2026-01-01&end_date=2026-06-30&currency=EGP", headers=headers).json()

    # Exact Revenue card click -> /transactions?type=revenue&currency=EGP (NO status=posted param!)
    rev_drill = client.get(
        "/api/v1/transactions?start_date=2026-01-01&end_date=2026-06-30&type=revenue&currency=EGP&page_size=200",
        headers=headers,
    ).json()
    assert rev_drill["total_amount_in_filter"] == ov["total_revenue"], (
        f"AUDIT FINDING: Clicking Total Revenue KPI card ({ov['total_revenue']}) drills down to "
        f"/transactions without status=posted, returning Filtered Sum={rev_drill['total_amount_in_filter']} "
        f"(inflated by draft/void revenue transactions!)."
    )


def test_audit_ar_kpi_drilldown_reconciles_with_parent_ar_total(client: TestClient, db_session: Session):
    """
    Strict audit check replicating the EXACT Accounts Receivable KPI card drill-down query
    emitted by OverviewPage.tsx line 194 -> TransactionsPage.tsx lines 75-89.
    """
    ctx = seed_golden_company(db_session, email="ar_drill@audit.test")
    headers = ctx["headers"]

    ov = client.get("/api/v1/analytics/overview?start_date=2026-01-01&end_date=2026-06-30&currency=EGP", headers=headers).json()

    # Exact AR card click -> /transactions with start_date, end_date, type=revenue, payment_status=unpaid,partially_paid
    ar_drill = client.get(
        "/api/v1/transactions?start_date=2026-01-01&end_date=2026-06-30&type=revenue&payment_status=unpaid,partially_paid&currency=EGP&page_size=200",
        headers=headers,
    ).json()
    assert ar_drill["total_amount_in_filter"] == ov["accounts_receivable"], (
        f"AUDIT FINDING: Clicking Accounts Receivable KPI card ({ov['accounts_receivable']}) drills down to "
        f"TransactionsPage which omits status=posted, restricts to start_date..end_date (dropping 2025 AR), "
        f"and sums gross amount instead of outstanding_amount -> Filtered Sum={ar_drill['total_amount_in_filter']}."
    )
