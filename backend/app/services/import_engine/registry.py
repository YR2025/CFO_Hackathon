from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.schemas.ingestion import DatasetFieldSchema, DatasetTypeInfo


class UnsupportedDatasetTypeError(ValueError):
    """Raised when attempting to import a registered-but-unimplemented or unknown dataset type."""


@dataclass(frozen=True)
class FieldSpec:
    key: str
    label: str
    required: bool = False
    type: str = "string"  # date | decimal | integer | enum | currency | boolean | string
    description: str = ""
    synonyms: tuple[str, ...] = ()
    enum_values: tuple[str, ...] = ()


@dataclass(frozen=True)
class DatasetSchema:
    key: str
    label: str
    description: str
    destination_entity: str
    implemented: bool
    supports_debit_credit: bool = False
    supports_reconciliation: bool = True
    fields: tuple[FieldSpec, ...] = ()
    classification_signals: tuple[str, ...] = ()
    # Alternative required groups: e.g. either ("amount",) OR ("debit", "credit")
    required_any_groups: tuple[tuple[str, ...], ...] = ()

    def to_info(self) -> DatasetTypeInfo:
        return DatasetTypeInfo(
            key=self.key,
            label=self.label,
            description=self.description,
            destination_entity=self.destination_entity,
            implemented=self.implemented,
            supports_debit_credit=self.supports_debit_credit,
            supports_reconciliation=self.supports_reconciliation,
            fields=[
                DatasetFieldSchema(
                    key=f.key,
                    label=f.label,
                    required=f.required,
                    type=f.type,
                    description=f.description,
                    enum_values=list(f.enum_values),
                )
                for f in self.fields
            ],
        )

    def to_legacy_target_fields(self) -> list[dict[str, Any]]:
        return [
            {
                "key": f.key,
                "label": f.label,
                "required": f.required,
                "type": f.type,
            }
            for f in self.fields
        ]


DATASET_REGISTRY: dict[str, DatasetSchema] = {
    "transactions": DatasetSchema(
        key="transactions",
        label="Financial Transactions",
        description="General ledger revenue, expense, and adjustment entries with optional payment status and dimensions.",
        destination_entity="transactions",
        implemented=True,
        supports_debit_credit=True,
        supports_reconciliation=True,
        classification_signals=(
            "transaction_date",
            "tx_type",
            "type",
            "operating_classification",
            "classification",
            "payment_status",
            "outstanding_amount",
            "department",
            "category",
        ),
        fields=(
            FieldSpec("transaction_date", "Transaction Date", True, "date", "Posting or transaction date.", ("transaction_date", "date", "tx_date", "posting_date", "invoice_date", "entry_date")),
            FieldSpec("type", "Type (revenue / expense / adjustment)", False, "enum", "Required unless Debit/Credit columns are mapped.", ("type", "transaction_type", "tx_type", "kind", "entry_type"), ("revenue", "expense", "adjustment")),
            FieldSpec("description", "Description", True, "string", "Ledger narration or line description.", ("description", "memo", "narration", "details", "notes", "line_description")),
            FieldSpec("amount", "Amount", False, "decimal", "Monetary amount (or map Debit & Credit columns instead).", ("amount", "total", "total_amount", "value", "net_amount", "gross_amount")),
            FieldSpec("debit", "Debit Amount (Optional)", False, "decimal", "Expense/debit amount if split across Debit/Credit columns.", ("debit", "debit_amount", "dr", "withdrawal", "outflow")),
            FieldSpec("credit", "Credit Amount (Optional)", False, "decimal", "Revenue/credit amount if split across Debit/Credit columns.", ("credit", "credit_amount", "cr", "deposit", "inflow")),
            FieldSpec("currency", "Currency (3-letter ISO)", False, "currency", "ISO-4217 currency code (e.g. EGP, USD).", ("currency", "curr", "currency_code", "ccy")),
            FieldSpec("category", "Category", False, "string", "Revenue or expense category.", ("category", "category_name", "account_category", "expense_category", "revenue_category")),
            FieldSpec("department", "Department", False, "string", "Department or cost center.", ("department", "dept", "department_name", "cost_center", "division")),
            FieldSpec("customer", "Customer", False, "string", "Customer name for revenue entries.", ("customer", "customer_name", "client", "client_name")),
            FieldSpec("vendor", "Vendor", False, "string", "Vendor or supplier name for expenses.", ("vendor", "vendor_name", "supplier", "supplier_name")),
            FieldSpec("product_or_service", "Product / Service", False, "string", "Product or service line.", ("product_or_service", "product_service", "product", "service", "item", "sku")),
            FieldSpec("status", "Status (posted / draft / pending / void)", False, "enum", "Accounting posting status.", ("status", "posting_status", "tx_status"), ("posted", "draft", "pending", "void")),
            FieldSpec("payment_status", "Payment Status (paid / unpaid / partially_paid)", False, "enum", "Settlement status.", ("payment_status", "paid_status", "settlement_status"), ("paid", "unpaid", "partially_paid", "not_applicable")),
            FieldSpec("outstanding_amount", "Outstanding Amount", False, "decimal", "Remaining unpaid balance.", ("outstanding_amount", "balance_due", "open_amount", "unpaid_amount")),
            FieldSpec("operating_classification", "Classification (operating / non_operating)", False, "enum", "Operating vs non-operating P&L classification.", ("operating_classification", "classification", "op_class"), ("operating", "non_operating")),
            FieldSpec("reference_number", "Reference / Invoice #", False, "string", "Invoice, bill, or voucher reference.", ("reference_number", "reference_invoice", "reference", "ref", "invoice_number", "invoice_no", "doc_no")),
            FieldSpec("source_row_id", "Source Row ID / External ID", False, "string", "Unique external identifier for idempotent deduplication.", ("source_row_id", "external_id", "id", "row_id", "record_id", "tx_id")),
        ),
    ),
    "bank_statements": DatasetSchema(
        key="bank_statements",
        label="Bank Statements",
        description="Actual bank account inflows and outflows (single signed amount or separate Debit/Credit columns) persisted to Cash Flow Entries.",
        destination_entity="cash_flow_entries",
        implemented=True,
        supports_debit_credit=True,
        supports_reconciliation=True,
        classification_signals=(
            "entry_date",
            "value_date",
            "direction",
            "debit",
            "credit",
            "withdrawal",
            "deposit",
            "running_balance",
            "bank_account",
            "payment_method",
            "cash_date",
        ),
        fields=(
            FieldSpec("entry_date", "Cash / Value Date", True, "date", "Date the cash movement cleared.", ("entry_date", "value_date", "cash_date", "payment_date", "date", "posting_date", "transaction_date")),
            FieldSpec("direction", "Direction (inflow / outflow)", False, "enum", "Required unless Debit/Credit columns or signed amounts are used.", ("direction", "flow_direction", "cash_direction", "in_out", "dr_cr", "type"), ("inflow", "outflow")),
            FieldSpec("amount", "Amount", False, "decimal", "Cash amount (or map Debit & Credit columns instead).", ("amount", "cash_amount", "total", "value", "net_amount")),
            FieldSpec("debit", "Debit / Withdrawal (Outflow)", False, "decimal", "Bank statement debit/withdrawal column.", ("debit", "withdrawal", "withdrawals", "debit_amount", "outflow", "money_out", "dr", "paid_out")),
            FieldSpec("credit", "Credit / Deposit (Inflow)", False, "decimal", "Bank statement credit/deposit column.", ("credit", "deposit", "deposits", "credit_amount", "inflow", "money_in", "cr", "paid_in")),
            FieldSpec("description", "Description / Narration", True, "string", "Bank statement narration or payee description.", ("description", "narration", "memo", "details", "particulars", "remarks", "payee")),
            FieldSpec("currency", "Currency (3-letter ISO)", False, "currency", "ISO-4217 currency code.", ("currency", "curr", "currency_code", "ccy")),
            FieldSpec("category", "Cash Category (operating / investing / financing)", False, "string", "Cash flow statement section.", ("category", "cash_category", "flow_category", "activity_type")),
            FieldSpec("payment_method", "Payment Method / Channel", False, "string", "Wire, ACH, card, check, etc.", ("payment_method", "method", "channel", "bank_channel")),
            FieldSpec("reference_number", "Bank Reference / Check #", False, "string", "Bank transaction or wire reference.", ("reference_number", "bank_ref", "reference", "ref", "check_number", "cheque_no", "trace_no")),
            FieldSpec("account_code", "Cash Account Code", False, "string", "Matching SmartLedger cash account code.", ("account_code", "cash_account", "bank_account", "bank_account_code", "iban")),
            FieldSpec("customer", "Customer", False, "string", "Payer / customer name.", ("customer", "customer_name", "payer", "client")),
            FieldSpec("vendor", "Vendor", False, "string", "Payee / vendor name.", ("vendor", "vendor_name", "payee_name", "supplier")),
            FieldSpec("status", "Status (posted / pending / void)", False, "enum", "Clearing status.", ("status", "clearing_status"), ("posted", "pending", "void")),
            FieldSpec("source_row_id", "External Statement Row ID", False, "string", "Unique bank statement line identifier.", ("source_row_id", "external_id", "bank_tx_id", "statement_id", "id", "row_id")),
        ),
    ),
    "budgets": DatasetSchema(
        key="budgets",
        label="Budgets",
        description="Planned revenue and expense budget lines by fiscal period, department, and category.",
        destination_entity="budget_lines",
        implemented=True,
        supports_debit_credit=False,
        supports_reconciliation=True,
        classification_signals=(
            "budget_name",
            "planned_amount",
            "budget_amount",
            "fiscal_year",
            "period_start",
            "period_end",
            "line_type",
            "budget_month",
            "plan_amount",
        ),
        fields=(
            FieldSpec("period_start", "Period Start Date", True, "date", "Start date of the budget line (e.g. 2026-01-01).", ("period_start", "start_date", "from_date", "budget_start", "month_start", "period_date")),
            FieldSpec("period_end", "Period End Date", False, "date", "End date of the budget line (defaults to end of period_start month if monthly).", ("period_end", "end_date", "to_date", "budget_end", "month_end")),
            FieldSpec("line_type", "Line Type (revenue / expense)", True, "enum", "Whether the budget line plans revenue or expense.", ("line_type", "type", "budget_type", "account_class", "kind"), ("revenue", "expense")),
            FieldSpec("planned_amount", "Planned Amount", True, "decimal", "Budgeted monetary amount (non-negative).", ("planned_amount", "budget_amount", "budgeted_amount", "plan_amount", "target_amount", "amount", "budget")),
            FieldSpec("budget_name", "Budget Name", False, "string", "Budget header name (or specify in Transform Settings).", ("budget_name", "plan_name", "budget_title")),
            FieldSpec("fiscal_year", "Fiscal Year", False, "integer", "4-digit fiscal year (e.g. 2026).", ("fiscal_year", "fy", "year")),
            FieldSpec("currency", "Currency (3-letter ISO)", False, "currency", "ISO-4217 currency code.", ("currency", "curr", "currency_code", "ccy")),
            FieldSpec("department", "Department", False, "string", "Target department.", ("department", "dept", "department_name", "cost_center")),
            FieldSpec("category", "Category", False, "string", "Target revenue or expense category.", ("category", "category_name", "account_category")),
            FieldSpec("notes", "Notes", False, "string", "Budget assumptions or comments.", ("notes", "memo", "description", "comments")),
            FieldSpec("source_row_id", "External Row ID", False, "string", "Unique budget row identifier for deduplication.", ("source_row_id", "external_id", "budget_line_id", "id", "row_id")),
        ),
    ),
    "chart_of_accounts": DatasetSchema(
        key="chart_of_accounts",
        label="Chart of Accounts",
        description="Structured ledger accounts with account code, name, account type, sub-type, currency, and opening balance.",
        destination_entity="accounts",
        implemented=True,
        supports_debit_credit=False,
        supports_reconciliation=True,
        classification_signals=(
            "account_code",
            "account_name",
            "account_type",
            "sub_type",
            "opening_balance",
            "gl_code",
            "coa_code",
            "is_active",
        ),
        fields=(
            FieldSpec("code", "Account Code", True, "string", "Unique ledger account code (e.g. 1010, 4000).", ("code", "account_code", "gl_code", "coa_code", "acct_code", "account_number", "account_no")),
            FieldSpec("name", "Account Name", True, "string", "Descriptive account name.", ("name", "account_name", "gl_name", "title", "account_title", "description")),
            FieldSpec("account_type", "Account Type (asset / liability / equity / revenue / expense)", True, "enum", "Standard accounting element type.", ("account_type", "type", "acct_type", "class", "classification", "element"), ("asset", "liability", "equity", "revenue", "expense")),
            FieldSpec("sub_type", "Sub-Type (cash / ar / ap / operating_revenue / etc.)", False, "string", "Optional sub-classification (use 'cash' for cash/bank accounts).", ("sub_type", "subtype", "account_sub_type", "account_subtype", "category", "sub_category")),
            FieldSpec("currency", "Currency (3-letter ISO)", False, "currency", "Account reporting currency.", ("currency", "curr", "currency_code", "ccy")),
            FieldSpec("opening_balance", "Opening Balance", False, "decimal", "Opening balance for the account (defaults to 0.00 if unmapped).", ("opening_balance", "initial_balance", "beginning_balance", "balance", "open_balance")),
            FieldSpec("is_active", "Active Flag (true / false)", False, "boolean", "Whether account is active.", ("is_active", "active", "enabled", "status")),
            FieldSpec("source_row_id", "External Row ID", False, "string", "Optional external identifier.", ("source_row_id", "external_id", "id", "row_id")),
        ),
    ),
    # --- Registered Future Dataset Types (Architecturally ready; never fall back to transactions!) ---
    "sales_invoices": DatasetSchema(
        key="sales_invoices",
        label="Sales Invoices",
        description="Customer AR invoices with invoice date, due date, tax, and payment terms. (Schema registered; dedicated AR sub-ledger persistence planned.)",
        destination_entity="sales_invoices",
        implemented=False,
        classification_signals=("invoice_number", "invoice_no", "invoice_date", "due_date", "customer_name", "subtotal", "tax_amount", "billing_status"),
        fields=(
            FieldSpec("invoice_number", "Invoice Number", True, "string", "Unique sales invoice number.", ("invoice_number", "invoice_no", "inv_no")),
            FieldSpec("invoice_date", "Invoice Date", True, "date", "Issue date.", ("invoice_date", "issue_date", "date")),
            FieldSpec("due_date", "Due Date", True, "date", "Payment due date.", ("due_date", "payment_due_date")),
            FieldSpec("customer", "Customer", True, "string", "Billed customer.", ("customer", "customer_name", "client")),
            FieldSpec("total_amount", "Invoice Total", True, "decimal", "Gross invoice amount.", ("total_amount", "invoice_total", "amount", "total")),
            FieldSpec("tax_amount", "Tax / VAT Amount", False, "decimal", "Sales tax / VAT.", ("tax_amount", "vat_amount", "tax")),
            FieldSpec("currency", "Currency", False, "currency", "ISO currency code.", ("currency", "currency_code")),
        ),
    ),
    "purchase_bills": DatasetSchema(
        key="purchase_bills",
        label="Purchase Bills",
        description="Vendor AP bills with bill date, due date, vendor, and tax details. (Schema registered; dedicated AP sub-ledger persistence planned.)",
        destination_entity="purchase_bills",
        implemented=False,
        classification_signals=("bill_number", "bill_no", "bill_date", "due_date", "vendor_name", "supplier_name", "po_number"),
        fields=(
            FieldSpec("bill_number", "Bill Number", True, "string", "Unique vendor bill number.", ("bill_number", "bill_no", "voucher_no")),
            FieldSpec("bill_date", "Bill Date", True, "date", "Vendor bill date.", ("bill_date", "date")),
            FieldSpec("due_date", "Due Date", True, "date", "Payment due date.", ("due_date", "payment_due_date")),
            FieldSpec("vendor", "Vendor", True, "string", "Supplier / vendor name.", ("vendor", "vendor_name", "supplier", "supplier_name")),
            FieldSpec("total_amount", "Bill Total", True, "decimal", "Gross bill amount.", ("total_amount", "bill_total", "amount", "total")),
            FieldSpec("currency", "Currency", False, "currency", "ISO currency code.", ("currency", "currency_code")),
        ),
    ),
    "customers": DatasetSchema(
        key="customers",
        label="Customers",
        description="Customer master directory (name, code, email, phone). (Schema registered; dedicated master-data import planned.)",
        destination_entity="customers",
        implemented=False,
        supports_reconciliation=False,
        classification_signals=("customer_name", "customer_code", "client_email", "customer_email", "phone", "credit_limit"),
        fields=(
            FieldSpec("name", "Customer Name", True, "string", "Legal customer name.", ("name", "customer_name", "client_name")),
            FieldSpec("code", "Customer Code", False, "string", "Customer code.", ("code", "customer_code")),
            FieldSpec("email", "Email", False, "string", "Billing email.", ("email", "customer_email", "billing_email")),
            FieldSpec("phone", "Phone", False, "string", "Contact phone.", ("phone", "telephone", "mobile")),
        ),
    ),
    "vendors": DatasetSchema(
        key="vendors",
        label="Vendors",
        description="Vendor / supplier master directory. (Schema registered; dedicated master-data import planned.)",
        destination_entity="vendors",
        implemented=False,
        supports_reconciliation=False,
        classification_signals=("vendor_name", "vendor_code", "supplier_name", "supplier_code", "vendor_email", "payment_terms"),
        fields=(
            FieldSpec("name", "Vendor Name", True, "string", "Legal vendor name.", ("name", "vendor_name", "supplier_name")),
            FieldSpec("code", "Vendor Code", False, "string", "Vendor code.", ("code", "vendor_code", "supplier_code")),
            FieldSpec("email", "Email", False, "string", "Accounts receivable email.", ("email", "vendor_email")),
            FieldSpec("phone", "Phone", False, "string", "Contact phone.", ("phone", "telephone")),
        ),
    ),
    "departments": DatasetSchema(
        key="departments",
        label="Departments",
        description="Organizational departments and cost centers. (Schema registered; dedicated master-data import planned.)",
        destination_entity="departments",
        implemented=False,
        supports_reconciliation=False,
        classification_signals=("department_name", "department_code", "cost_center_code", "division"),
        fields=(
            FieldSpec("name", "Department Name", True, "string", "Department name.", ("name", "department_name", "cost_center")),
            FieldSpec("code", "Department Code", False, "string", "Department code.", ("code", "department_code", "cost_center_code")),
        ),
    ),
    "products_services": DatasetSchema(
        key="products_services",
        label="Products & Services",
        description="Catalog of billable products, SKUs, and service offerings. (Schema registered; dedicated catalog persistence planned.)",
        destination_entity="products_services",
        implemented=False,
        supports_reconciliation=False,
        classification_signals=("sku", "product_code", "product_name", "service_name", "unit_price", "item_code"),
        fields=(
            FieldSpec("sku", "SKU / Item Code", True, "string", "Product or service code.", ("sku", "product_code", "item_code")),
            FieldSpec("name", "Product / Service Name", True, "string", "Display name.", ("name", "product_name", "service_name", "item_name")),
            FieldSpec("unit_price", "Unit Price", False, "decimal", "Standard selling price.", ("unit_price", "price", "rate")),
            FieldSpec("currency", "Currency", False, "currency", "Price currency.", ("currency", "currency_code")),
        ),
    ),
}

DATASET_ALIASES: dict[str, str] = {
    "cash_flow_entries": "bank_statements",
    "bank_statement": "bank_statements",
    "transaction": "transactions",
    "budget": "budgets",
    "budget_lines": "budgets",
    "accounts": "chart_of_accounts",
    "coa": "chart_of_accounts",
}


def normalize_dataset_type(dataset_type: str | None = None, target_entity: str | None = None) -> str:
    raw = (dataset_type or target_entity or "transactions").strip().lower()
    resolved = DATASET_ALIASES.get(raw, raw)
    if resolved not in DATASET_REGISTRY:
        raise UnsupportedDatasetTypeError(
            f"Unknown dataset type '{raw}'. Supported types: {', '.join(list_implemented_dataset_types())}."
        )
    return resolved


def get_dataset_schema(dataset_type: str | None = None, target_entity: str | None = None) -> DatasetSchema:
    key = normalize_dataset_type(dataset_type, target_entity)
    return DATASET_REGISTRY[key]


def assert_dataset_supported(dataset_type: str | None = None, target_entity: str | None = None) -> DatasetSchema:
    schema = get_dataset_schema(dataset_type, target_entity)
    if not schema.implemented:
        raise UnsupportedDatasetTypeError(
            f"Dataset type '{schema.label}' ({schema.key}) is registered in the schema catalog but does not yet have "
            f"a dedicated persistence pipeline. SmartLedger will NOT fall back to importing '{schema.label}' into Transactions."
        )
    return schema


def list_all_dataset_types() -> list[DatasetTypeInfo]:
    return [schema.to_info() for schema in DATASET_REGISTRY.values()]


def list_implemented_dataset_types() -> list[str]:
    return [k for k, v in DATASET_REGISTRY.items() if v.implemented]
