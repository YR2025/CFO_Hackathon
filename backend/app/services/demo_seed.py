from __future__ import annotations

import calendar
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import (
    Account,
    Budget,
    BudgetLine,
    CashFlowEntry,
    Category,
    Company,
    CompanyMembership,
    Customer,
    DataSource,
    Department,
    ImportJob,
    Transaction,
    User,
    Vendor,
)

DEMO_USER_EMAIL = "cfo@smartledger.demo"
DEMO_USER_PASSWORD = "SmartLedgerDemo2026!"


def seed_demo_environment(db: Session) -> tuple[User, Company, Company]:
    """
    Create deterministic demo user + two clearly distinguished companies:
    1) Nile Commerce Technologies (DEMO) - populated with 6 months of realistic EGP financial data
       (plus a few USD records to showcase strict currency isolation).
    2) Atlas Advisory Group (LIVE) - empty non-demo workspace ready for real Excel/CSV or SQL imports.
    """
    existing_user = db.scalars(select(User).where(User.email == DEMO_USER_EMAIL)).first()
    if existing_user:
        demo_co = db.scalars(select(Company).where(Company.slug == "nile-commerce-demo")).first()
        live_co = db.scalars(select(Company).where(Company.slug == "atlas-advisory-live")).first()
        if demo_co and live_co:
            return existing_user, demo_co, live_co

    user = existing_user or User(
        email=DEMO_USER_EMAIL,
        full_name="Karim Mansour",
        password_hash=hash_password(DEMO_USER_PASSWORD),
        job_title="VP of Finance",
        is_active=True,
    )
    if existing_user is None:
        db.add(user)
        db.flush()

    # 1. Explicit Demo Company
    demo_co = db.scalars(select(Company).where(Company.slug == "nile-commerce-demo")).first()
    if demo_co is None:
        demo_co = Company(
            name="Nile Commerce Technologies",
            slug="nile-commerce-demo",
            base_currency="EGP",
            fiscal_year_start_month=1,
            industry="B2B SaaS & Enterprise Distribution",
            country="Egypt",
            tax_id="EG-504-882-119",
            is_demo=True,
        )
        db.add(demo_co)
        db.flush()
        db.add(CompanyMembership(company_id=demo_co.id, user_id=user.id, role="owner"))
        _populate_demo_company(db, demo_co, user)

    # 2. Clean Live Company (empty, non-demo, for real imports & empty states)
    live_co = db.scalars(select(Company).where(Company.slug == "atlas-advisory-live")).first()
    if live_co is None:
        live_co = Company(
            name="Atlas Advisory Group",
            slug="atlas-advisory-live",
            base_currency="EGP",
            fiscal_year_start_month=1,
            industry="Financial Consulting",
            country="Egypt",
            tax_id="EG-311-440-902",
            is_demo=False,
        )
        db.add(live_co)
        db.flush()
        db.add(CompanyMembership(company_id=live_co.id, user_id=user.id, role="owner"))
        # Seed minimal default chart of accounts / departments for immediate import readiness
        for code, name in [("OPS", "Operations"), ("FIN", "Finance"), ("SLS", "Sales")]:
            db.add(Department(company_id=live_co.id, name=name, code=code))
        db.add(
            Account(
                company_id=live_co.id,
                code="1010",
                name="Primary Operating Bank (EGP)",
                account_type="asset",
                sub_type="cash",
                currency="EGP",
                opening_balance=Decimal("0.00"),
            )
        )

    db.commit()
    return user, demo_co, live_co


def _populate_demo_company(db: Session, company: Company, user: User) -> None:
    now = datetime.now(timezone.utc)

    # Departments
    depts_data = [
        ("SLS", "Sales & Commercial"),
        ("ENG", "Engineering & Product"),
        ("OPS", "Operations & Fulfillment"),
        ("MKT", "Marketing & Growth"),
        ("GNA", "Finance & G&A"),
    ]
    depts: dict[str, Department] = {}
    for code, name in depts_data:
        d = Department(company_id=company.id, code=code, name=name)
        db.add(d)
        depts[code] = d

    # Categories (with explicit operating vs non_operating classification)
    cats_data = [
        ("REV-SUB", "Enterprise Subscriptions", "revenue", "operating"),
        ("REV-IMP", "Implementation & Advisory", "revenue", "operating"),
        ("REV-SUP", "Managed Support Retainers", "revenue", "operating"),
        ("REV-FX", "Treasury Interest Income", "revenue", "non_operating"),
        ("EXP-PAY", "Payroll & Benefits", "expense", "operating"),
        ("EXP-CLD", "Cloud & Infrastructure", "expense", "operating"),
        ("EXP-MKT", "Performance Marketing", "expense", "operating"),
        ("EXP-OFF", "Office & Facilities", "expense", "operating"),
        ("EXP-LOG", "Logistics & Delivery", "expense", "operating"),
        ("EXP-INT", "Bank Debt Interest", "expense", "non_operating"),
        ("EXP-TAX", "Corporate Income Tax Provision", "expense", "non_operating"),
    ]
    cats: dict[str, Category] = {}
    for code, name, ctype, cls in cats_data:
        c = Category(company_id=company.id, code=code, name=name, type=ctype, classification=cls)
        db.add(c)
        cats[code] = c

    # Customers
    customers_data = [
        ("C-001", "Cairo Industrial Holdings"),
        ("C-002", "Delta Retail Group"),
        ("C-003", "Red Sea Logistics Co."),
        ("C-004", "Alexandria Pharma Labs"),
        ("C-005", "Pyramids Hospitality Network"),
        ("C-006", "Giza Telecom Solutions"),
    ]
    customers: dict[str, Customer] = {}
    for code, name in customers_data:
        c = Customer(company_id=company.id, code=code, name=name, email=f"ap@{code.lower()}.example")
        db.add(c)
        customers[code] = c

    # Vendors
    vendors_data = [
        ("V-001", "CloudScale Infrastructure MEA"),
        ("V-002", "SmartVillage Business Park"),
        ("V-003", "Nile Payroll Services"),
        ("V-004", "Crescent Digital Media"),
        ("V-005", "AlexFreight Couriers"),
        ("V-006", "Commercial International Bank"),
    ]
    vendors: dict[str, Vendor] = {}
    for code, name in vendors_data:
        v = Vendor(company_id=company.id, code=code, name=name, email=f"billing@{code.lower()}.example")
        db.add(v)
        vendors[code] = v

    # Cash & Ledger Accounts
    cash_egp = Account(
        company_id=company.id,
        code="1010",
        name="CIB Corporate Operating Account (EGP)",
        account_type="asset",
        sub_type="cash",
        currency="EGP",
        opening_balance=Decimal("1250000.00"),
    )
    cash_usd = Account(
        company_id=company.id,
        code="1020",
        name="CIB USD Treasury Account (USD)",
        account_type="asset",
        sub_type="cash",
        currency="USD",
        opening_balance=Decimal("45000.00"),
    )
    db.add_all([cash_egp, cash_usd])
    db.flush()

    # Demo Data Sources & Import Jobs for full traceability
    src_erp = DataSource(
        company_id=company.id,
        name="Demo ERP Ledger Extract (Excel)",
        source_type="excel",
        status="active",
        last_synced_at=now,
        total_rows_imported=0,
        total_rows_rejected=2,
    )
    src_bank = DataSource(
        company_id=company.id,
        name="Demo Bank Statement Feed (CSV)",
        source_type="csv",
        status="active",
        last_synced_at=now,
        total_rows_imported=0,
        total_rows_rejected=0,
    )
    db.add_all([src_erp, src_bank])
    db.flush()

    job_erp = ImportJob(
        company_id=company.id,
        data_source_id=src_erp.id,
        job_type="demo_seed",
        target_entity="transactions",
        status="completed",
        original_filename="nile_commerce_fy2026_ledger.xlsx",
        sheet_name="Posted_Ledger",
        started_at=now,
        completed_at=now,
        created_by_user_id=user.id,
        summary_metadata={"dataset": "explicit_demo_seed"},
    )
    job_bank = ImportJob(
        company_id=company.id,
        data_source_id=src_bank.id,
        job_type="demo_seed",
        target_entity="cash_flow_entries",
        status="completed",
        original_filename="cib_cash_movements_2026.csv",
        started_at=now,
        completed_at=now,
        created_by_user_id=user.id,
        summary_metadata={"dataset": "explicit_demo_seed"},
    )
    db.add_all([job_erp, job_bank])
    db.flush()

    # Generate deterministic monthly transactions & separate cash movements for 2026-01 through 2026-12
    months = list(range(1, 13))
    tx_count = 0
    cf_count = 0

    budget = Budget(
        company_id=company.id,
        name="FY 2026 Operating Plan (EGP)",
        fiscal_year=2026,
        period_type="monthly",
        currency="EGP",
        status="active",
    )
    db.add(budget)
    db.flush()

    for m in months:
        last_day = calendar.monthrange(2026, m)[1]
        p_start = date(2026, m, 1)
        p_end = date(2026, m, last_day)
        growth = Decimal("1.00") + (Decimal(m - 1) * Decimal("0.035"))

        # Monthly Revenue rows (3 operating + 1 non-operating interest)
        rev_specs = [
            (
                date(2026, m, 5),
                "Enterprise SaaS Annual Platform License",
                "SmartERP Core Suite",
                (Decimal("265000.00") * growth).quantize(Decimal("0.01")),
                "REV-SUB",
                "SLS",
                "C-001" if m % 2 == 1 else "C-002",
                "paid" if m <= 10 else "unpaid",
            ),
            (
                date(2026, m, 12),
                "Multi-Branch ERP Implementation Milestone",
                "ERP Onboarding & Data Migration",
                (Decimal("148000.00") * growth).quantize(Decimal("0.01")),
                "REV-IMP",
                "OPS",
                "C-003" if m % 2 == 1 else "C-004",
                "paid" if m <= 9 else "partially_paid",
            ),
            (
                date(2026, m, 20),
                "Dedicated SLA & Managed Finance Support",
                "Managed Support Tier 1",
                (Decimal("96000.00") * growth).quantize(Decimal("0.01")),
                "REV-SUP",
                "SLS",
                "C-005" if m % 2 == 1 else "C-006",
                "paid" if m <= 10 else "unpaid",
            ),
            (
                date(2026, m, 26),
                "Short-Term EGP Treasury Deposit Interest",
                "Treasury Yield",
                Decimal("14500.00"),
                "REV-FX",
                "GNA",
                "C-001",
                "paid",
            ),
        ]

        for idx, (tx_dt, desc, prod, amt, cat_code, dept_code, cust_code, pstatus) in enumerate(rev_specs, start=1):
            tx_count += 1
            out_amt = Decimal("0.00")
            if pstatus == "unpaid":
                out_amt = amt
            elif pstatus == "partially_paid":
                out_amt = (amt * Decimal("0.40")).quantize(Decimal("0.01"))

            cat = cats[cat_code]
            tx = Transaction(
                company_id=company.id,
                transaction_date=tx_dt,
                type="revenue",
                description=f"{desc} ({2026}-{m:02d})",
                amount=amt,
                outstanding_amount=out_amt,
                currency="EGP",
                category_id=cat.id,
                department_id=depts[dept_code].id,
                customer_id=customers[cust_code].id,
                source_id=src_erp.id,
                import_job_id=job_erp.id,
                source_row_id=f"REV-2026-{m:02d}-{idx:02d}",
                status="posted",
                payment_status=pstatus,
                operating_classification=cat.classification,
                product_or_service=prod,
                reference_number=f"INV-2026-{m:02d}{idx:02d}",
                deduplication_key=f"demo-rev-2026-{m:02d}-{idx:02d}",
                raw_metadata={"sheet": "Posted_Ledger", "source_system": "Demo ERP", "fiscal_period": f"2026-{m:02d}"},
            )
            db.add(tx)
            db.flush()

            # Only create actual cash inflow when collected (paid or partially_paid)
            collected_cash = amt - out_amt
            if collected_cash > Decimal("0.00"):
                cf_count += 1
                cash_dt = date(2026, m, min(tx_dt.day + 4, last_day))
                db.add(
                    CashFlowEntry(
                        company_id=company.id,
                        entry_date=cash_dt,
                        direction="inflow",
                        amount=collected_cash,
                        currency="EGP",
                        category="operating" if cat.classification == "operating" else "investing",
                        description=f"Customer settlement for {tx.reference_number}",
                        payment_method="Bank Transfer (ACH)",
                        reference_number=f"CR-{tx.reference_number}",
                        status="posted",
                        account_id=cash_egp.id,
                        related_transaction_id=tx.id,
                        customer_id=customers[cust_code].id,
                        source_id=src_bank.id,
                        import_job_id=job_bank.id,
                        source_row_id=f"BANK-IN-2026-{m:02d}-{idx:02d}",
                        deduplication_key=f"demo-cf-in-2026-{m:02d}-{idx:02d}",
                    )
                )

        # Monthly Expense rows (operating + explicit non_operating interest & tax)
        exp_specs = [
            (
                date(2026, m, 25),
                "Engineering & Product Monthly Payroll",
                (Decimal("162000.00") + Decimal(m * 1800)).quantize(Decimal("0.01")),
                "EXP-PAY",
                "ENG",
                "V-003",
                "paid",
            ),
            (
                date(2026, m, 8),
                "Cloud Production Clusters & Managed DB",
                (Decimal("54000.00") + Decimal(m * 1400)).quantize(Decimal("0.01")),
                "EXP-CLD",
                "ENG",
                "V-001",
                "paid" if m <= 11 else "unpaid",
            ),
            (
                date(2026, m, 14),
                "B2B Demand Generation & Events",
                (Decimal("48000.00") + Decimal((m % 3) * 6500)).quantize(Decimal("0.01")),
                "EXP-MKT",
                "MKT",
                "V-004",
                "paid" if m <= 10 else "unpaid",
            ),
            (
                date(2026, m, 3),
                "SmartVillage Headquarters Lease & Utilities",
                Decimal("42000.00"),
                "EXP-OFF",
                "GNA",
                "V-002",
                "paid",
            ),
            (
                date(2026, m, 18),
                "Regional Fulfillment & Fleet Dispatch",
                (Decimal("36500.00") + Decimal(m * 900)).quantize(Decimal("0.01")),
                "EXP-LOG",
                "OPS",
                "V-005",
                "paid" if m <= 10 else "partially_paid",
            ),
            (
                date(2026, m, 27),
                "Working Capital Facility Interest Charge",
                Decimal("18500.00"),
                "EXP-INT",
                "GNA",
                "V-006",
                "paid",
            ),
            (
                date(2026, m, 28),
                "Monthly Corporate Tax Accrual",
                Decimal("22000.00"),
                "EXP-TAX",
                "GNA",
                "V-006",
                "unpaid" if m >= 10 else "paid",
            ),
        ]

        for idx, (tx_dt, desc, amt, cat_code, dept_code, vend_code, pstatus) in enumerate(exp_specs, start=1):
            tx_count += 1
            out_amt = Decimal("0.00")
            if pstatus == "unpaid":
                out_amt = amt
            elif pstatus == "partially_paid":
                out_amt = (amt * Decimal("0.50")).quantize(Decimal("0.01"))

            cat = cats[cat_code]
            tx = Transaction(
                company_id=company.id,
                transaction_date=tx_dt,
                type="expense",
                description=f"{desc} ({2026}-{m:02d})",
                amount=amt,
                outstanding_amount=out_amt,
                currency="EGP",
                category_id=cat.id,
                department_id=depts[dept_code].id,
                vendor_id=vendors[vend_code].id,
                source_id=src_erp.id,
                import_job_id=job_erp.id,
                source_row_id=f"EXP-2026-{m:02d}-{idx:02d}",
                status="posted",
                payment_status=pstatus,
                operating_classification=cat.classification,
                reference_number=f"BILL-2026-{m:02d}{idx:02d}",
                deduplication_key=f"demo-exp-2026-{m:02d}-{idx:02d}",
                raw_metadata={"sheet": "Posted_Ledger", "source_system": "Demo ERP", "fiscal_period": f"2026-{m:02d}"},
            )
            db.add(tx)
            db.flush()

            paid_cash = amt - out_amt
            if paid_cash > Decimal("0.00"):
                cf_count += 1
                cash_dt = date(2026, m, min(tx_dt.day + 2, last_day))
                db.add(
                    CashFlowEntry(
                        company_id=company.id,
                        entry_date=cash_dt,
                        direction="outflow",
                        amount=paid_cash,
                        currency="EGP",
                        category="financing" if cat_code == "EXP-INT" else "operating",
                        description=f"Vendor disbursement for {tx.reference_number}",
                        payment_method="Corporate Wire",
                        reference_number=f"PAY-{tx.reference_number}",
                        status="posted",
                        account_id=cash_egp.id,
                        related_transaction_id=tx.id,
                        vendor_id=vendors[vend_code].id,
                        source_id=src_bank.id,
                        import_job_id=job_bank.id,
                        source_row_id=f"BANK-OUT-2026-{m:02d}-{idx:02d}",
                        deduplication_key=f"demo-cf-out-2026-{m:02d}-{idx:02d}",
                    )
                )

        # Monthly Budget Lines (EGP)
        budget_specs = [
            ("revenue", "SLS", "REV-SUB", Decimal("300000.00")),
            ("revenue", "OPS", "REV-IMP", Decimal("165000.00")),
            ("revenue", "SLS", "REV-SUP", Decimal("105000.00")),
            ("expense", "ENG", "EXP-PAY", Decimal("170000.00")),
            ("expense", "ENG", "EXP-CLD", Decimal("60000.00")),
            ("expense", "MKT", "EXP-MKT", Decimal("52000.00")),
            ("expense", "GNA", "EXP-OFF", Decimal("42000.00")),
            ("expense", "OPS", "EXP-LOG", Decimal("40000.00")),
            ("expense", "GNA", "EXP-INT", Decimal("18500.00")),
            ("expense", "GNA", "EXP-TAX", Decimal("20000.00")),
        ]
        for ltype, dcode, ccode, planned in budget_specs:
            db.add(
                BudgetLine(
                    company_id=company.id,
                    budget_id=budget.id,
                    department_id=depts[dcode].id,
                    category_id=cats[ccode].id,
                    line_type=ltype,
                    period_start=p_start,
                    period_end=p_end,
                    planned_amount=planned,
                )
            )

    # Also add 2 USD transactions to demonstrate strict currency isolation (never summed into EGP)
    for idx, (m, amt, desc) in enumerate(
        [
            (10, Decimal("18500.00"), "Export SaaS Enterprise Contract (USD)"),
            (11, Decimal("21000.00"), "GCC Multi-Entity License Renewal (USD)"),
        ],
        start=1,
    ):
        tx_count += 1
        db.add(
            Transaction(
                company_id=company.id,
                transaction_date=date(2026, m, 15),
                type="revenue",
                description=desc,
                amount=amt,
                outstanding_amount=Decimal("0.00"),
                currency="USD",
                category_id=cats["REV-SUB"].id,
                department_id=depts["SLS"].id,
                customer_id=customers["C-006"].id,
                source_id=src_erp.id,
                import_job_id=job_erp.id,
                source_row_id=f"USD-REV-2026-{idx:02d}",
                status="posted",
                payment_status="paid",
                operating_classification="operating",
                product_or_service="SmartERP Global License",
                reference_number=f"INV-USD-2026-0{idx}",
                deduplication_key=f"demo-usd-rev-2026-{idx:02d}",
            )
        )
        cf_count += 1
        db.add(
            CashFlowEntry(
                company_id=company.id,
                entry_date=date(2026, m, 18),
                direction="inflow",
                amount=amt,
                currency="USD",
                category="operating",
                description=f"USD wire settlement ({desc})",
                payment_method="SWIFT Wire",
                reference_number=f"SWIFT-USD-0{idx}",
                status="posted",
                account_id=cash_usd.id,
                customer_id=customers["C-006"].id,
                source_id=src_bank.id,
                import_job_id=job_bank.id,
                source_row_id=f"BANK-USD-IN-0{idx}",
                deduplication_key=f"demo-usd-cf-0{idx}",
            )
        )

    src_erp.total_rows_imported = tx_count
    job_erp.total_rows = tx_count
    job_erp.rows_imported = tx_count
    src_bank.total_rows_imported = cf_count
    job_bank.total_rows = cf_count
    job_bank.rows_imported = cf_count
