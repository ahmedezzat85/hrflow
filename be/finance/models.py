"""
be/finance/models.py
SQLAlchemy ORM models for the Finance domain.
Follows Phase 3 specifications and 00-architecture-blueprint.md conventions.
Targeting both SQLite (dev) and PostgreSQL (staging/prod).
"""
import uuid
from datetime import datetime
from sqlalchemy import (
    Column,
    Integer,
    JSON,
    String,
    Float,
    Text,
    DateTime,
    Boolean,
    ForeignKey,
    Index,
    UniqueConstraint,
    CheckConstraint,
    text,
    event,
)
from sqlalchemy import func, select
from sqlalchemy.orm import column_property, relationship

from db import Base
from finance.bill_status import BILL_STATUSES
from finance.invoice_status import INVOICE_STATUSES
from finance.tax_status import TAX_STATUSES, applies as tax_status_applies
from finance.money import Money, Quantity, Rate
from finance import company_defaults as cd


def _one_of(column: str, values) -> str:
    """CHECK expression: the column holds one of the listed values (tests/test_value_checks.py keeps these in step)."""
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class CustomerDB(Base):
    __tablename__ = "finance_customers"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(255), nullable=False)
    legal_name = Column(String(255), nullable=True)
    contact_email = Column(String(255), nullable=True)
    contact_phone = Column(String(50), nullable=True)
    tax_id = Column(String(100), nullable=True)
    billing_address = Column(Text, nullable=True)
    country = Column(String(100), default=cd.DEFAULT_COUNTRY, nullable=True)
    default_currency = Column(String(10), default=cd.DEFAULT_CUSTOMER_CURRENCY, nullable=True)
    payment_terms_days = Column(Integer, default=cd.DEFAULT_PAYMENT_TERMS_DAYS, nullable=True)
    owner = Column(String(255), nullable=True)
    notes = Column(Text, nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    withholding_tax_rate = Column(Rate, default=0.0, nullable=False, server_default="0")  # percent; default for new invoices (D-024)
    is_intercompany = Column(Boolean, default=False, nullable=False, server_default="0")  # the overseas entity or another group company (D-028)
    salesperson_id = Column(Integer, ForeignKey("finance_salespeople.id", ondelete="SET NULL"), nullable=True, index=True)  # who earns commission on this customer's invoices
    commission_rate = Column(Rate, default=0.0, nullable=False, server_default="0")  # percent of the net invoice subtotal, paid to the salesperson
    created_at = Column(DateTime, default=datetime.utcnow)

    invoices = relationship("SalesInvoiceDB", back_populates="customer")
    salesperson = relationship("SalespersonDB", foreign_keys=[salesperson_id])


class SalespersonDB(Base):
    """A person who earns sales commission. May or may not be an employee (employee_id is optional)."""
    __tablename__ = "finance_salespeople"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(255), nullable=False)
    email = Column(String(255), nullable=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)  # set when the salesperson is on staff
    notes = Column(Text, nullable=True)
    settlement_frequency = Column(String(10), default="quarterly", nullable=False, server_default="quarterly")  # monthly (employees) | quarterly (others)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        CheckConstraint(_one_of("settlement_frequency", ("monthly", "quarterly")), name="ck_finance_salespeople_settlement_frequency"),
    )


class CommissionSettlementDB(Base):
    """
    Confirmation that a salesperson's commissions for a month or quarter were settled (paid out elsewhere).
    HRFlow only records the confirmation; no ledger posting. Undoing keeps the row (status 'undone').
    """
    __tablename__ = "finance_commission_settlements"

    id = Column(Integer, primary_key=True, autoincrement=True)
    salesperson_id = Column(Integer, ForeignKey("finance_salespeople.id", ondelete="RESTRICT"), nullable=False, index=True)
    period_start = Column(String(20), nullable=False)  # first day of the settled month or quarter
    period_end = Column(String(20), nullable=False)
    settled_date = Column(String(20), nullable=False)  # date the payout was made
    reference = Column(String(255), nullable=True)
    notes = Column(Text, nullable=True)
    settled_by = Column(String(255), nullable=True)
    status = Column(String(20), default="settled", nullable=False, index=True)  # settled | undone
    undone_at = Column(DateTime, nullable=True)
    undone_by = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        CheckConstraint(_one_of("status", ("settled", "undone")), name="ck_finance_commission_settlements_status"),
    )

    salesperson = relationship("SalespersonDB")


class SalesCommissionDB(Base):
    """
    Commission earned on a fully paid sales invoice. One accrued row per invoice; reversing a receipt that
    un-pays the invoice voids the row (never deleted). Rate and base are a snapshot taken when the invoice was
    paid, so later changes to the customer do not rewrite history. Amounts are in the invoice currency.
    """
    __tablename__ = "finance_sales_commissions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    salesperson_id = Column(Integer, ForeignKey("finance_salespeople.id", ondelete="RESTRICT"), nullable=False, index=True)
    # An invoice commission has its invoice and customer; a subscription one (REV-S5) has its receipt instead
    customer_id = Column(Integer, ForeignKey("finance_customers.id", ondelete="RESTRICT"), nullable=True, index=True)
    invoice_id = Column(Integer, ForeignKey("finance_sales_invoices.id", ondelete="RESTRICT"), nullable=True, index=True)
    receipt_transaction_id = Column(Integer, ForeignKey("finance_ledger_transactions.id", ondelete="SET NULL",
                                                        name="fk_finance_sales_commissions_receipt"), nullable=True, index=True)
    product_id = Column(Integer, ForeignKey("finance_products.id", ondelete="SET NULL",
                                            name="fk_finance_sales_commissions_product"), nullable=True)
    subscriber_name = Column(String(255), nullable=True)
    currency = Column(String(10), nullable=False)
    base_amount = Column(Money, nullable=False)  # invoice net subtotal (excludes VAT)
    rate = Column(Rate, nullable=False)  # percent
    amount = Column(Money, nullable=False)
    earned_date = Column(String(20), nullable=False)  # date the invoice became fully paid (YYYY-MM-DD); drives the quarter
    status = Column(String(20), default="accrued", nullable=False, index=True)  # accrued | void
    void_reason = Column(Text, nullable=True)
    voided_at = Column(DateTime, nullable=True)
    settlement_id = Column(Integer, ForeignKey("finance_commission_settlements.id", ondelete="RESTRICT"), nullable=True, index=True)  # set while settled
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        CheckConstraint(_one_of("status", ("accrued", "void")), name="ck_finance_sales_commissions_status"),
    )

    salesperson = relationship("SalespersonDB")
    customer = relationship("CustomerDB")
    invoice = relationship("SalesInvoiceDB")


class VendorDB(Base):
    __tablename__ = "finance_vendors"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(255), nullable=False)
    legal_name = Column(String(255), nullable=True)
    contact_name = Column(String(255), nullable=True)
    contact_email = Column(String(255), nullable=True)
    contact_phone = Column(String(50), nullable=True)
    tax_id = Column(String(100), nullable=True)
    remit_address = Column(Text, nullable=True)
    country = Column(String(100), default=cd.DEFAULT_COUNTRY, nullable=True)
    payment_terms_days = Column(Integer, default=cd.DEFAULT_PAYMENT_TERMS_DAYS, nullable=True)
    default_currency = Column(String(10), default=cd.DEFAULT_VENDOR_CURRENCY, nullable=True)
    category = Column(String(100), default="General")
    default_department = Column(String(100), nullable=True)
    tax_treatment = Column(String(50), default="standard", nullable=True)
    default_tax_status = Column(String(20), nullable=True)  # prefills the tax status of this vendor's bills (D-065)
    withholding_tax_rate = Column(Rate, default=0.0, nullable=True)
    onboarding_status = Column(String(50), default="active", nullable=False)
    default_category_id = Column(Integer, ForeignKey("finance_transaction_categories.id", ondelete="SET NULL"), nullable=True, index=True)
    notes = Column(Text, nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        CheckConstraint(_one_of("default_tax_status", TAX_STATUSES), name="ck_finance_vendors_default_tax_status"),
    )

    default_category = relationship("TransactionCategoryDB", foreign_keys=[default_category_id])
    bills = relationship("BillDB", back_populates="vendor")
    subscriptions = relationship("SubscriptionDB", back_populates="vendor")
    payment_instructions = relationship("VendorPaymentInstructionDB", back_populates="vendor", cascade="all, delete-orphan")


class VendorPaymentInstructionDB(Base):
    __tablename__ = "finance_vendor_payment_instructions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    vendor_id = Column(Integer, ForeignKey("finance_vendors.id", ondelete="CASCADE"), nullable=False, index=True)
    payment_method = Column(String(50), default="bank_transfer", nullable=False)  # bank_transfer, ach, wire, check, cash, other
    bank_name = Column(String(150), nullable=True)
    account_holder_name = Column(String(255), nullable=True)
    account_number = Column(String(100), nullable=False)
    routing_number = Column(String(50), nullable=True)
    swift_code = Column(String(50), nullable=True)
    iban = Column(String(100), nullable=True)
    verification_status = Column(String(30), default="unverified", nullable=False, index=True)  # unverified, verified, rejected
    verified_by = Column(String(255), nullable=True)
    verified_at = Column(DateTime, nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    effective_date = Column(String(20), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    vendor = relationship("VendorDB", back_populates="payment_instructions")


class SalesInvoiceDB(Base):
    __tablename__ = "finance_sales_invoices"

    id = Column(Integer, primary_key=True, autoincrement=True)
    customer_id = Column(Integer, ForeignKey("finance_customers.id", ondelete="RESTRICT"), nullable=False, index=True)
    invoice_number = Column(String(50), unique=True, nullable=False, index=True)
    issue_date = Column(String(20), nullable=False)
    due_date = Column(String(20), nullable=False)
    status = Column(String(30), default="draft", nullable=False, index=True)  # draft/sent/partially_paid/paid/void (D-022); overdue is a flag
    currency = Column(String(10), default="USD", nullable=False)
    subtotal = Column(Money, default=0.0)
    vat_rate = Column(Rate, default=0.0, nullable=False, server_default="0")  # percent (D-023); tax_amount = subtotal * rate / 100
    withholding_tax_rate = Column(Rate, default=0.0, nullable=False, server_default="0")  # percent of the net subtotal (D-024)
    tax_amount = Column(Money, default=0.0)
    total = Column(Money, default=0.0)
    expected_bank_account_id = Column(Integer, ForeignKey("finance_bank_accounts.id", ondelete="SET NULL"), nullable=True, index=True)
    revenue_channel = Column(String(50), nullable=True, index=True)  # local_egp | overseas_usd | cash | intercompany_transfer_us | other
    notes = Column(Text, nullable=True)
    payment_link = Column(String(500), nullable=True)  # an https address shown on the invoice (BIL-2a)
    void_reason = Column(Text, nullable=True)
    voided_by = Column(String(255), nullable=True)
    voided_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    created_by = Column(String(255), nullable=True)  # who entered the invoice (activity timeline)
    sent_by = Column(String(255), nullable=True)  # who issued it; sent_at is when (NULL for invoices issued before it was recorded)
    sent_at = Column(DateTime, nullable=True)
    import_batch_id = Column(Integer, ForeignKey("finance_import_batches.id", ondelete="SET NULL"), nullable=True, index=True)  # D-033

    __table_args__ = (
        CheckConstraint(_one_of("status", INVOICE_STATUSES), name="ck_finance_sales_invoices_status"),
    )

    customer = relationship("CustomerDB", back_populates="invoices")
    expected_bank_account = relationship("FinanceBankAccountDB", foreign_keys=[expected_bank_account_id])
    lines = relationship("SalesInvoiceLineDB", back_populates="invoice", cascade="all, delete-orphan")
    payments = relationship("PaymentDB", back_populates="sales_invoice", foreign_keys="PaymentDB.related_invoice_id")
    attachments = relationship("FinanceAttachmentDB", back_populates="sales_invoice", cascade="all, delete-orphan", passive_deletes=True)


class ProductDB(Base):
    """Product catalog (D-030): classifies invoice lines and revenue receipts. No cost, margin or MRR."""
    __tablename__ = "finance_products"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(255), nullable=False)
    code = Column(String(50), nullable=False, unique=True, index=True)
    product_type = Column(String(40), default="other", nullable=False)  # saas_subscription | license | implementation_service | support | other
    default_currency = Column(String(10), default="USD", nullable=False)
    default_price = Column(Money, nullable=True)
    default_receiving_account_id = Column(Integer, ForeignKey("finance_bank_accounts.id", ondelete="SET NULL"), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    created_by = Column(String(255), nullable=True)
    # MSG-3a. The id other services know a product by (never `id`), and a number raised when a field they get changes.
    public_id = Column(String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4()))
    record_version = Column(Integer, nullable=False, default=1, server_default=text("1"))

    default_receiving_account = relationship("FinanceBankAccountDB", foreign_keys=[default_receiving_account_id])


class RevenueSourceDB(Base):
    """Editable list of where revenue came from (D-029): Invoice, Stripe payout, Direct transfer, Cash, Other."""
    __tablename__ = "finance_revenue_sources"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(50), nullable=False, unique=True, index=True)
    name = Column(String(100), nullable=False)
    sort_order = Column(Integer, default=0, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    is_system = Column(Boolean, default=False, nullable=False)  # the Invoice source is set by invoice receipts and cannot be removed


class SalesInvoiceLineDB(Base):
    __tablename__ = "finance_sales_invoice_lines"

    id = Column(Integer, primary_key=True, autoincrement=True)
    invoice_id = Column(Integer, ForeignKey("finance_sales_invoices.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("finance_products.id", ondelete="SET NULL"), nullable=True, index=True)
    description = Column(String(255), nullable=False)
    quantity = Column(Quantity, default=1.0)
    unit_price = Column(Money, default=0.0)
    line_total = Column(Money, default=0.0)

    invoice = relationship("SalesInvoiceDB", back_populates="lines")
    product = relationship("ProductDB")


_NO_SCAN_NAME = "bill_document"   # stored when a scan has a reference but no name (file_name cannot be empty); read back as no name


class BillDB(Base):
    __tablename__ = "finance_bills"

    id = Column(Integer, primary_key=True, autoincrement=True)
    # vendor_id, issue_date and due_date may be empty only while the bill is a Draft (D-019)
    vendor_id = Column(Integer, ForeignKey("finance_vendors.id", ondelete="RESTRICT"), nullable=True, index=True)
    # The company's own bill ID, BILL-<YYYY>-<nnnn> (SUB-... for a subscription charge's bill); empty only while a Draft (D-062)
    bill_number = Column(String(50), nullable=True, index=True)
    # The vendor's own invoice number, as printed on the vendor's document (optional; used to catch the same invoice twice)
    vendor_reference = Column(String(50), nullable=True, index=True)
    category_id = Column(Integer, ForeignKey("finance_transaction_categories.id", ondelete="SET NULL"), nullable=True, index=True)
    # Raw category text, kept only while no transaction category matched it (data-quality report); category_id is the category
    imported_category = Column(String(100), nullable=True)
    issue_date = Column(String(20), nullable=True)
    due_date = Column(String(20), nullable=True)
    status = Column(String(30), default="draft", nullable=False, index=True)  # draft | pending_approval | rejected | approved | scheduled | partially_paid | paid | void
    currency = Column(String(10), default="USD", nullable=False)
    subtotal = Column(Money, default=0.0)
    tax_amount = Column(Money, default=0.0)
    total = Column(Money, default=0.0)
    # taxable | non_taxable | NULL (not decided). A label for the accountant (D-065); never changes an amount.
    tax_status = Column(String(20), nullable=True)
    # Tax the company withholds from the vendor payment (rare; typed from the paper bill). 0 = none. The payment that settles
    # the bill pays total - withholding in cash and records the withholding as withheld_amount (D-024 amendment).
    withholding_amount = Column(Money, default=0.0, nullable=False, server_default="0")
    notes = Column(Text, nullable=True)
    capture_source = Column(String(20), default="manual", nullable=False)  # manual | upload | ocr | import (D-033)
    import_batch_id = Column(Integer, ForeignKey("finance_import_batches.id", ondelete="SET NULL"), nullable=True, index=True)
    extraction_confidence = Column(Float, nullable=True)
    missing_fields = Column(Text, nullable=True)
    department = Column(String(100), nullable=True)
    legal_entity = Column(String(100), default=cd.DEFAULT_BILL_LEGAL_ENTITY, nullable=True)
    file_fingerprint = Column(String(128), nullable=True, index=True)
    is_reviewed = Column(Boolean, default=True, nullable=False)
    is_duplicate_override = Column(Boolean, default=False, nullable=False)
    duplicate_override_reason = Column(Text, nullable=True)
    created_by = Column(String(255), nullable=True)
    requires_approval = Column(Boolean, default=False, nullable=False)
    approval_status = Column(String(20), nullable=True)  # pending | approved | rejected
    approved_by = Column(String(255), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    approval_comment = Column(Text, nullable=True)
    voucher_number = Column(String(12), nullable=True)  # YYNNNN: the number of the approval decision on paper (D-063)
    scheduled_payment_date = Column(String(20), nullable=True)
    vendor_to_confirm = Column(Boolean, default=False, nullable=False)  # upload could not match the vendor with confidence
    suggested_vendor_name = Column(String(255), nullable=True)  # vendor name read from the document; never auto-created
    void_reason = Column(Text, nullable=True)
    voided_by = Column(String(255), nullable=True)
    voided_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        # One bill ID across the table (D-062): the system assigns it, so there is no duplicate override
        Index("uq_bills_number", "bill_number", unique=True,
              sqlite_where=text("bill_number IS NOT NULL"),
              postgresql_where=text("bill_number IS NOT NULL")),
        Index("uq_bills_voucher_number", "voucher_number", unique=True,
              sqlite_where=text("voucher_number IS NOT NULL"),
              postgresql_where=text("voucher_number IS NOT NULL")),
        CheckConstraint(_one_of("status", BILL_STATUSES), name="ck_finance_bills_status"),
        CheckConstraint(_one_of("tax_status", TAX_STATUSES), name="ck_finance_bills_tax_status"),
    )

    vendor = relationship("VendorDB", back_populates="bills")
    transaction_category = relationship("TransactionCategoryDB", foreign_keys=[category_id])
    lines = relationship("BillLineDB", back_populates="bill", cascade="all, delete-orphan")
    payments = relationship("PaymentDB", back_populates="bill", foreign_keys="PaymentDB.related_bill_id")
    # The scanned document: one row of finance_attachments (like cheques, invoices and statements); lazy="selectin" so a list of bills is not N+1
    scan = relationship("FinanceAttachmentDB", back_populates="bill", uselist=False, lazy="selectin", cascade="all, delete-orphan", passive_deletes=True)

    @property
    def attachment_url(self):
        """Storage reference of the scan; None when the bill has none. The API field keeps its name."""
        return self.scan.storage_ref if self.scan is not None else None

    @attachment_url.setter
    def attachment_url(self, value):
        self._write_scan(self.attachment_name, value)

    @property
    def attachment_name(self):
        if self.scan is None or self.scan.file_name == _NO_SCAN_NAME:
            return None
        return self.scan.file_name

    @attachment_name.setter
    def attachment_name(self, value):
        self._write_scan(value, self.attachment_url)

    def _write_scan(self, name, url):
        """The scan row exists while there is a name or a reference (an upload being processed has a name and an empty reference)."""
        if not name and not url:
            self.scan = None
            return
        if self.scan is None:
            self.scan = FinanceAttachmentDB()
        self.scan.file_name = name or _NO_SCAN_NAME
        self.scan.storage_ref = url or ""

    @property
    def category(self) -> str:
        """Display name: the category row when matched, else the imported text, else empty. Read-only."""
        if self.transaction_category is not None:
            return self.transaction_category.name
        return self.imported_category or ""


@event.listens_for(BillDB, "before_insert")
@event.listens_for(BillDB, "before_update")
def _tax_status_only_on_egp_bills(mapper, connection, bill):
    """D-065: whatever path writes the bill, a bill in another currency carries no tax status."""
    if bill.tax_status and not tax_status_applies(bill.currency):
        bill.tax_status = None


class BillLineDB(Base):
    __tablename__ = "finance_bill_lines"

    id = Column(Integer, primary_key=True, autoincrement=True)
    bill_id = Column(Integer, ForeignKey("finance_bills.id", ondelete="CASCADE"), nullable=False, index=True)
    description = Column(String(255), nullable=False)
    quantity = Column(Quantity, default=1.0)
    unit_price = Column(Money, default=0.0)
    line_total = Column(Money, default=0.0)

    bill = relationship("BillDB", back_populates="lines")


class TransactionCategoryDB(Base):
    __tablename__ = "finance_transaction_categories"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), unique=True, nullable=False, index=True)
    kind = Column(String(20), default="other", nullable=False)  # revenue | cost | transfer | other
    is_active = Column(Boolean, default=True, nullable=False)
    sort_order = Column(Integer, default=0, nullable=False)
    is_petty = Column(Boolean, default=False, nullable=False)
    color = Column(String(16), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    transactions = relationship("LedgerTransactionDB", back_populates="category")


class PaymentTypeDB(Base):
    __tablename__ = "finance_payment_types"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), nullable=False)
    code = Column(String(50), unique=True, nullable=False, index=True)
    requires_cheque_number = Column(Boolean, default=False, nullable=False)
    requires_bank_fee_flag = Column(Boolean, default=False, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    transactions = relationship("LedgerTransactionDB", back_populates="payment_type")


def _default_book_id(context):
    """Column default for finance_bank_accounts.book_id: the default (Local) book, created on first use.
    Keeps every code path that inserts an account (tests, seeds, imports) valid without naming a book."""
    from sqlalchemy import text as _text
    conn = context.connection
    row = conn.execute(_text("SELECT id FROM finance_books WHERE is_default = :t ORDER BY id LIMIT 1"), {"t": True}).first()
    if row:
        return row[0]
    for code, name, default in (("local", "Local", True), ("overseas", "Overseas", False)):
        if not conn.execute(_text("SELECT 1 FROM finance_books WHERE code = :c"), {"c": code}).first():
            conn.execute(_text("INSERT INTO finance_books (code, name, is_default) VALUES (:c, :n, :d)"), {"c": code, "n": name, "d": default})
    return conn.execute(_text("SELECT id FROM finance_books WHERE code = 'local'")).scalar()


class FinanceBookDB(Base):
    """Company book (D-028): Local (default) and Overseas. Every company account belongs to one book."""
    __tablename__ = "finance_books"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(20), nullable=False, unique=True, index=True)  # local | overseas
    name = Column(String(100), nullable=False)
    is_default = Column(Boolean, default=False, nullable=False)


class FinanceBankAccountDB(Base):
    __tablename__ = "finance_bank_accounts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    account_name = Column(String(100), nullable=False)
    bank_name = Column(String(100), nullable=True)  # Nullable for cash accounts
    account_number = Column(String(100), nullable=False)
    currency = Column(String(10), default="USD", nullable=False)
    opening_balance = Column(Money, default=0.0)
    opening_balance_date = Column(String(20), nullable=True)  # YYYY-MM-DD
    current_balance = Column(Money, default=0.0)
    account_type = Column(String(20), default="bank", nullable=False)  # bank | cash
    country = Column(String(100), default=cd.DEFAULT_COUNTRY, nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    book_id = Column(Integer, ForeignKey("finance_books.id", ondelete="RESTRICT"), nullable=False, index=True, default=_default_book_id)  # D-028; defaults to the default (Local) book
    visibility = Column(String(20), default="full", nullable=False, server_default="full")  # full | partial (D-028)

    __table_args__ = (
        CheckConstraint(_one_of("account_type", ("bank", "cash")), name="ck_finance_bank_accounts_type"),
    )

    book = relationship("FinanceBookDB")
    payments = relationship("PaymentDB", back_populates="bank_account")
    ledger_transactions = relationship(
        "LedgerTransactionDB",
        back_populates="account",
        cascade="all, delete-orphan",
        order_by="LedgerTransactionDB.date.asc(), LedgerTransactionDB.id.asc()",
        foreign_keys="[LedgerTransactionDB.account_id]",
    )
    cheques = relationship(
        "FinanceChequeDB",
        back_populates="account",
        foreign_keys="[FinanceChequeDB.account_id]",
    )


class LedgerTransactionDB(Base):
    __tablename__ = "finance_ledger_transactions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    account_id = Column(Integer, ForeignKey("finance_bank_accounts.id", ondelete="RESTRICT"), nullable=False, index=True)
    date = Column(String(20), nullable=False, index=True)  # YYYY-MM-DD
    amount = Column(Money, nullable=False)
    direction = Column(String(20), nullable=False)  # in / out
    currency = Column(String(10), default="USD", nullable=False)
    category_id = Column(Integer, ForeignKey("finance_transaction_categories.id", ondelete="SET NULL"), nullable=True, index=True)
    payment_type_id = Column(Integer, ForeignKey("finance_payment_types.id", ondelete="SET NULL"), nullable=True, index=True)
    reference = Column(String(255), default="", nullable=False)
    description = Column(String(255), default="", nullable=False)
    entry_type = Column(String(30), default="standard", nullable=False, index=True)  # standard | money_in | money_out | bank_fee | adjustment
    counterparty = Column(String(255), nullable=True)
    payee_type = Column(String(20), default="none", nullable=True, index=True)  # none | vendor | employee
    payee_id = Column(Integer, nullable=True, index=True)
    payee_name = Column(String(255), nullable=True)
    tax_amount = Column(Money, default=0.0)
    base_amount = Column(Money, nullable=True)
    reason = Column(Text, nullable=True)
    cheque_number = Column(String(50), nullable=True, index=True)
    fx_rate = Column(Rate, nullable=True)
    source = Column(String(50), nullable=False, index=True)
    # sources: manual | invoice_payment | bill_payment | transfer | cheque | subscription_charge | statement_import | statutory_remittance | insurance_claim | insurance_claim_reversal (plain string, no check constraint)
    linked_invoice_id = Column(Integer, ForeignKey("finance_sales_invoices.id", ondelete="SET NULL"), nullable=True, index=True)
    linked_bill_id = Column(Integer, ForeignKey("finance_bills.id", ondelete="SET NULL"), nullable=True, index=True)
    linked_transfer_id = Column(Integer, ForeignKey("finance_account_transfers.id", ondelete="SET NULL"), nullable=True, index=True)
    linked_cheque_id = Column(Integer, ForeignKey("finance_cheques.id", ondelete="SET NULL", use_alter=True), nullable=True, index=True)
    linked_statutory_obligation_id = Column(Integer, ForeignKey("finance_statutory_obligations.id", ondelete="SET NULL"), nullable=True, index=True)
    destination_cash_account_id = Column(Integer, ForeignKey("finance_bank_accounts.id", ondelete="SET NULL"), nullable=True)
    # Revenue tagging (X4, D-029/D-030). The memo amounts never affect balances.
    product_id = Column(Integer, ForeignKey("finance_products.id", ondelete="SET NULL"), nullable=True, index=True)
    customer_id = Column(Integer, ForeignKey("finance_customers.id", ondelete="SET NULL"), nullable=True, index=True)
    revenue_source_id = Column(Integer, ForeignKey("finance_revenue_sources.id", ondelete="SET NULL"), nullable=True, index=True)
    period_start = Column(String(20), nullable=True)  # service period the receipt covers, YYYY-MM-DD
    period_end = Column(String(20), nullable=True)
    memo_gross_amount = Column(Money, nullable=True)
    memo_fee_amount = Column(Money, nullable=True)
    running_balance = Column(Money, default=0.0, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    created_by = Column(String(255), nullable=True)

    __table_args__ = (
        CheckConstraint(_one_of("direction", ("in", "out")), name="ck_finance_ledger_direction"),
        # A revenue receipt is reversed at most once: its reversal row carries reference REV-<receipt id>
        # (migration 0083). The service checks first; this makes two simultaneous reversals impossible.
        Index("uq_finance_ledger_revenue_reversal", "reference", unique=True,
              sqlite_where=text("source = 'revenue_receipt_reversal'"),
              postgresql_where=text("source = 'revenue_receipt_reversal'")),
    )

    account = relationship("FinanceBankAccountDB", foreign_keys=[account_id], back_populates="ledger_transactions")
    category = relationship("TransactionCategoryDB", back_populates="transactions")
    payment_type = relationship("PaymentTypeDB", back_populates="transactions")
    linked_invoice = relationship("SalesInvoiceDB")
    linked_bill = relationship("BillDB")
    linked_transfer = relationship("AccountTransferDB", back_populates="ledger_transactions")
    linked_cheque = relationship("FinanceChequeDB", foreign_keys=[linked_cheque_id], back_populates="ledger_transactions")
    linked_statutory_obligation = relationship("StatutoryObligationDB", foreign_keys=[linked_statutory_obligation_id], back_populates="ledger_transactions")
    destination_cash_account = relationship("FinanceBankAccountDB", foreign_keys=[destination_cash_account_id])


class FinanceChequeDB(Base):
    __tablename__ = "finance_cheques"

    id = Column(Integer, primary_key=True, autoincrement=True)
    cheque_number = Column(String(50), nullable=False)
    account_id = Column(Integer, ForeignKey("finance_bank_accounts.id", ondelete="RESTRICT"), nullable=False, index=True)
    issue_date = Column(String(20), nullable=False, index=True)  # YYYY-MM-DD
    amount = Column(Money, nullable=False)
    currency = Column(String(10), default="USD", nullable=False)
    payee = Column(String(255), nullable=False, index=True)
    purpose_type = Column(String(50), default="other", nullable=False, index=True)  # vendor_payment | cash_withdrawal | other
    destination_cash_account_id = Column(Integer, ForeignKey("finance_bank_accounts.id", ondelete="SET NULL"), nullable=True, index=True)
    linked_bill_id = Column(Integer, ForeignKey("finance_bills.id", ondelete="SET NULL"), nullable=True, index=True)
    status = Column(String(30), default="issued", nullable=False, index=True)  # draft | issued | outstanding | cleared | bounced | stopped | voided | replaced
    posting_policy = Column(String(30), default="at_issue", nullable=False)  # at_issue | at_clearing
    signer_name = Column(String(255), nullable=True)
    authorized_by = Column(String(255), nullable=True)
    exception_reason = Column(Text, nullable=True)
    exception_evidence = Column(String(255), nullable=True)
    replacement_cheque_id = Column(Integer, ForeignKey("finance_cheques.id", ondelete="SET NULL", use_alter=True), nullable=True)
    replaced_cheque_id = Column(Integer, ForeignKey("finance_cheques.id", ondelete="SET NULL", use_alter=True), nullable=True)
    clear_date = Column(String(20), nullable=True)  # YYYY-MM-DD
    fiscal_year = Column(Integer, nullable=False, index=True)
    linked_transaction_id = Column(Integer, ForeignKey("finance_ledger_transactions.id", ondelete="SET NULL", use_alter=True), nullable=True)
    linked_cash_transaction_id = Column(Integer, ForeignKey("finance_ledger_transactions.id", ondelete="SET NULL", use_alter=True), nullable=True)
    notes = Column(Text, default="", nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    created_by = Column(String(255), nullable=True)
    import_batch_id = Column(Integer, ForeignKey("finance_import_batches.id", ondelete="SET NULL"), nullable=True, index=True)  # D-033

    __table_args__ = (
        UniqueConstraint("account_id", "cheque_number", name="uq_cheque_account_number"),
    )

    account = relationship("FinanceBankAccountDB", foreign_keys=[account_id], back_populates="cheques")
    destination_cash_account = relationship("FinanceBankAccountDB", foreign_keys=[destination_cash_account_id])
    linked_bill = relationship("BillDB")
    linked_transaction = relationship("LedgerTransactionDB", foreign_keys=[linked_transaction_id], post_update=True)
    linked_cash_transaction = relationship("LedgerTransactionDB", foreign_keys=[linked_cash_transaction_id], post_update=True)
    ledger_transactions = relationship("LedgerTransactionDB", foreign_keys="[LedgerTransactionDB.linked_cheque_id]", back_populates="linked_cheque")
    replacement_cheque = relationship("FinanceChequeDB", foreign_keys=[replacement_cheque_id], remote_side=[id], post_update=True)
    replaced_cheque = relationship("FinanceChequeDB", foreign_keys=[replaced_cheque_id], remote_side=[id], post_update=True)
    attachments = relationship("FinanceAttachmentDB", back_populates="cheque", cascade="all, delete-orphan", passive_deletes=True)


class PaymentDB(Base):
    __tablename__ = "finance_payments"

    id = Column(Integer, primary_key=True, autoincrement=True)
    direction = Column(String(20), nullable=False)  # incoming / outgoing
    related_invoice_id = Column(Integer, ForeignKey("finance_sales_invoices.id", ondelete="SET NULL"), nullable=True, index=True)
    related_bill_id = Column(Integer, ForeignKey("finance_bills.id", ondelete="SET NULL"), nullable=True, index=True)
    related_statutory_obligation_id = Column(Integer, ForeignKey("finance_statutory_obligations.id", ondelete="SET NULL"), nullable=True, index=True)
    amount = Column(Money, nullable=False)
    withheld_amount = Column(Money, default=0.0, nullable=False, server_default="0")  # customer-withheld tax settled with this receipt; no bank movement (D-024)
    currency = Column(String(10), default="USD", nullable=False)
    payment_date = Column(String(20), nullable=False, index=True)  # YYYY-MM-DD
    bank_account_id = Column(Integer, ForeignKey("finance_bank_accounts.id", ondelete="RESTRICT"), nullable=False, index=True)
    method = Column(String(50), default="bank_transfer")  # bank_transfer/cash/card/other
    reference = Column(String(100), default="")
    is_reversed = Column(Boolean, default=False, nullable=False)
    reversed_at = Column(DateTime, nullable=True)
    reversed_by = Column(String(255), nullable=True)
    reversal_reason = Column(Text, nullable=True)
    reversal_date = Column(String(20), nullable=True)  # YYYY-MM-DD the reversing ledger row carries (INV-REFUND-1); reversed_at is when the user acted
    reversal_kind = Column(String(20), nullable=True)  # refund (money went back to the customer) / correction (entered wrongly)
    # The ledger row this payment posted (one payment, one ledger row); NULL for payments recorded before the link existed
    ledger_transaction_id = Column(Integer, ForeignKey("finance_ledger_transactions.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    created_by = Column(String(255), nullable=True)  # who recorded the payment (activity timeline)
    # Receipts (BIL-3c): bank_transfer or stripe_link, and the money-out row of the Stripe fee
    paid_by = Column(String(20), nullable=True)
    fee_ledger_transaction_id = Column(Integer, ForeignKey("finance_ledger_transactions.id", ondelete="SET NULL"), nullable=True)
    # YYNNNN paper number of a statutory remittance (D-063); NULL for bill and receipt payments, which share their document's
    voucher_number = Column(String(12), nullable=True)

    __table_args__ = (
        Index("uq_finance_payments_ledger_transaction_id", "ledger_transaction_id", unique=True),
        Index("uq_finance_payments_voucher_number", "voucher_number", unique=True,
              sqlite_where=text("voucher_number IS NOT NULL"), postgresql_where=text("voucher_number IS NOT NULL")),
        CheckConstraint(_one_of("direction", ("incoming", "outgoing")), name="ck_finance_payments_direction"),
        CheckConstraint("reversal_kind IS NULL OR " + _one_of("reversal_kind", ("refund", "correction")), name="ck_finance_payments_reversal_kind"),
        CheckConstraint("paid_by IS NULL OR " + _one_of("paid_by", ("bank_transfer", "stripe_link")), name="ck_finance_payments_paid_by"),
    )

    ledger_transaction = relationship("LedgerTransactionDB", foreign_keys=[ledger_transaction_id])
    fee_ledger_transaction = relationship("LedgerTransactionDB", foreign_keys=[fee_ledger_transaction_id])
    sales_invoice = relationship("SalesInvoiceDB", back_populates="payments", foreign_keys=[related_invoice_id])
    bill = relationship("BillDB", back_populates="payments", foreign_keys=[related_bill_id])
    bank_account = relationship("FinanceBankAccountDB", back_populates="payments")
    statutory_obligation = relationship("StatutoryObligationDB", back_populates="payments", foreign_keys=[related_statutory_obligation_id])


# A bill's paid amount is never stored: it is the sum of its live (not reversed) payments, read in the same query.
# It is the amount settled against the bill: cash plus any withheld tax, so total - amount_paid is what is still owed.
# It is read-only. After adding or reversing a payment in a session, flush and expire it
# (session.expire(bill, ["amount_paid"])) so the next read re-queries.
BillDB.amount_paid = column_property(
    select(func.coalesce(func.sum(PaymentDB.amount + func.coalesce(PaymentDB.withheld_amount, 0.0)), 0.0))
    .where(PaymentDB.related_bill_id == BillDB.id, PaymentDB.is_reversed == False)  # noqa: E712
    .correlate_except(PaymentDB)
    .scalar_subquery()
)


class VoucherCounterDB(Base):
    """Last voucher sequence used per year (D-063). Incremented by one atomic UPDATE in the approval's own transaction."""
    __tablename__ = "finance_voucher_counters"

    year = Column(Integer, primary_key=True)
    last_seq = Column(Integer, nullable=False, default=0)


class SubscriptionDB(Base):
    __tablename__ = "finance_subscriptions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    vendor_id = Column(Integer, ForeignKey("finance_vendors.id", ondelete="RESTRICT"), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    amount = Column(Money, nullable=False)
    currency = Column(String(10), default="USD", nullable=False)
    billing_cycle = Column(String(20), default="monthly")  # monthly/quarterly/yearly
    next_renewal_date = Column(String(20), nullable=False)
    contract_start_date = Column(String(20), nullable=True)
    contract_end_date = Column(String(20), nullable=True)
    notice_period_days = Column(Integer, default=30, nullable=False)
    owner = Column(String(255), nullable=True)
    department = Column(String(100), nullable=True)
    payment_method = Column(String(50), default="card", nullable=True)
    payment_account_id = Column(Integer, ForeignKey("finance_bank_accounts.id", ondelete="SET NULL"), nullable=True)
    seats_count = Column(Integer, nullable=True)
    monthly_equivalent_amount = Column(Money, nullable=True)
    auto_generate_bill = Column(Boolean, default=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    # Subscriptions v2 (X5, D-031)
    billing_email = Column(String(255), nullable=True)
    proof_source = Column(String(30), default="none", nullable=False, server_default="none")  # email_inbox | vendor_portal | bank_only | none
    proof_expected = Column(Boolean, default=False, nullable=False, server_default="0")

    vendor = relationship("VendorDB", back_populates="subscriptions")
    payment_account = relationship("FinanceBankAccountDB")
    charges = relationship("SubscriptionChargeDB", back_populates="subscription", cascade="all, delete-orphan")


class SubscriptionChargeDB(Base):
    __tablename__ = "finance_subscription_charges"

    id = Column(Integer, primary_key=True, autoincrement=True)
    subscription_id = Column(Integer, ForeignKey("finance_subscriptions.id", ondelete="CASCADE"), nullable=False, index=True)
    billing_date = Column(String(20), nullable=False, index=True)  # YYYY-MM-DD
    amount = Column(Money, nullable=False)
    currency = Column(String(10), default="USD", nullable=False)
    linked_transaction_id = Column(Integer, ForeignKey("finance_ledger_transactions.id", ondelete="SET NULL"), nullable=True, index=True)
    linked_bill_id = Column(Integer, ForeignKey("finance_bills.id", ondelete="SET NULL"), nullable=True, index=True)
    variance_amount = Column(Money, default=0.0, nullable=False)
    variance_reason = Column(String(255), nullable=True)
    note = Column(Text, default="", nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    created_by = Column(String(255), nullable=True)
    # Subscriptions v2 (X5, D-031): a generated charge is `expected` until it is settled or skipped
    status = Column(String(20), default="settled", nullable=False, server_default="settled")  # expected | settled | skipped
    expected_amount = Column(Money, nullable=True)
    proof_status = Column(String(20), default="pending", nullable=False, server_default="pending")  # attached | pending | unavailable
    proof_note = Column(Text, nullable=True)
    settled_at = Column(DateTime, nullable=True)
    skipped_reason = Column(String(255), nullable=True)

    __table_args__ = (
        # Generating twice never creates a second expected charge for the same date (D-031)
        Index("uq_subscription_expected_charge", "subscription_id", "billing_date", unique=True,
              sqlite_where=text("status = 'expected'"), postgresql_where=text("status = 'expected'")),
    )

    subscription = relationship("SubscriptionDB", back_populates="charges")
    linked_transaction = relationship("LedgerTransactionDB")
    linked_bill = relationship("BillDB")
    attachments = relationship("FinanceAttachmentDB", back_populates="subscription_charge", cascade="all, delete-orphan")


class BankStatementImportDB(Base):
    __tablename__ = "finance_statement_imports"

    id = Column(Integer, primary_key=True, autoincrement=True)
    account_id = Column(Integer, ForeignKey("finance_bank_accounts.id", ondelete="RESTRICT"), nullable=False, index=True)
    period_month = Column(String(10), nullable=False, index=True)  # YYYY-MM
    file_type = Column(String(10), default="csv", nullable=False)  # csv | pdf
    status = Column(String(20), default="needs_review", nullable=False, index=True)  # parsing | needs_review | reconciled
    uploaded_file_ref = Column(String(500), default="", nullable=False)
    file_fingerprint = Column(String(64), nullable=True, index=True)
    opening_balance = Column(Money, nullable=True)
    closing_balance = Column(Money, nullable=True)
    encoding = Column(String(20), default="utf-8", nullable=True)
    date_format = Column(String(30), default="auto", nullable=True)
    decimal_separator = Column(String(5), default=".", nullable=True)
    review_state = Column(String(30), default="needs_review", nullable=True)  # needs_review | resumable | validated
    total_lines_count = Column(Integer, default=0, nullable=False)
    matched_lines_count = Column(Integer, default=0, nullable=False)
    reconciled_at = Column(DateTime, nullable=True)
    reconciled_by = Column(String(255), nullable=True)
    closed_at = Column(DateTime, nullable=True)
    closed_by = Column(String(255), nullable=True)
    closing_notes = Column(Text, nullable=True)
    reopened_at = Column(DateTime, nullable=True)
    reopened_by = Column(String(255), nullable=True)
    reopen_reason = Column(Text, nullable=True)
    is_exception_override = Column(Boolean, default=False, nullable=False)
    exception_override_reason = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    created_by = Column(String(255), nullable=True)

    account = relationship("FinanceBankAccountDB")
    lines = relationship("StatementLineDB", back_populates="statement_import", cascade="all, delete-orphan")
    attachments = relationship("FinanceAttachmentDB", back_populates="statement_import", cascade="all, delete-orphan")


class StatementLineDB(Base):
    __tablename__ = "finance_statement_lines"

    id = Column(Integer, primary_key=True, autoincrement=True)
    import_id = Column(Integer, ForeignKey("finance_statement_imports.id", ondelete="CASCADE"), nullable=False, index=True)
    row_index = Column(Integer, nullable=True)
    line_fingerprint = Column(String(64), nullable=True, index=True)
    raw_date = Column(String(20), nullable=False, index=True)  # YYYY-MM-DD
    raw_amount = Column(Money, nullable=False)
    direction = Column(String(10), default="out", nullable=False)  # in | out
    raw_description = Column(String(500), default="", nullable=False)
    raw_reference = Column(String(100), default="", nullable=True)
    matched_transaction_id = Column(Integer, ForeignKey("finance_ledger_transactions.id", ondelete="SET NULL"), nullable=True, index=True)
    matched_cheque_id = Column(Integer, ForeignKey("finance_cheques.id", ondelete="SET NULL"), nullable=True, index=True)
    status = Column(String(20), default="unmatched", nullable=False, index=True)  # unmatched | matched | created | ignored | split
    notes = Column(Text, default="", nullable=False)
    applied_rule_id = Column(Integer, ForeignKey("finance_reconciliation_rules.id", ondelete="SET NULL"), nullable=True, index=True)
    is_auto_applied = Column(Boolean, default=False, nullable=False)
    parent_line_id = Column(Integer, ForeignKey("finance_statement_lines.id", ondelete="CASCADE"), nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    statement_import = relationship("BankStatementImportDB", back_populates="lines")
    matched_transaction = relationship("LedgerTransactionDB")
    matched_cheque = relationship("FinanceChequeDB")
    parent_line = relationship("StatementLineDB", remote_side=[id], back_populates="child_lines")
    child_lines = relationship("StatementLineDB", back_populates="parent_line", cascade="all, delete-orphan")
    applied_rule = relationship("ReconciliationRuleDB", back_populates="statement_lines")


class StatementMappingTemplateDB(Base):
    __tablename__ = "finance_statement_mapping_templates"

    id = Column(Integer, primary_key=True, autoincrement=True)
    template_name = Column(String(100), nullable=False, unique=True, index=True)
    bank_name = Column(String(100), nullable=True)
    account_id = Column(Integer, ForeignKey("finance_bank_accounts.id", ondelete="SET NULL"), nullable=True)
    date_col = Column(String(100), nullable=True)
    description_col = Column(String(100), nullable=True)
    debit_col = Column(String(100), nullable=True)
    credit_col = Column(String(100), nullable=True)
    amount_col = Column(String(100), nullable=True)
    reference_col = Column(String(100), nullable=True)
    date_format = Column(String(30), default="auto", nullable=True)
    decimal_separator = Column(String(5), default=".", nullable=True)
    encoding = Column(String(20), default="utf-8", nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class ReconciliationRuleDB(Base):
    __tablename__ = "finance_reconciliation_rules"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), nullable=False, unique=True, index=True)
    description = Column(String(255), default="", nullable=False)
    priority = Column(Integer, default=10, nullable=False, index=True)  # 1 = highest priority
    is_active = Column(Boolean, default=True, nullable=False, index=True)
    mode = Column(String(20), default="suggestion", nullable=False)  # suggestion | auto_apply
    account_id = Column(Integer, ForeignKey("finance_bank_accounts.id", ondelete="SET NULL"), nullable=True, index=True)
    
    # Conditions
    description_pattern = Column(String(255), nullable=True)
    direction = Column(String(10), nullable=True)  # in | out
    min_amount = Column(Money, nullable=True)
    max_amount = Column(Money, nullable=True)
    counterparty = Column(String(255), nullable=True)
    
    # Action
    action = Column(String(30), default="suggest_category", nullable=False)  # suggest_category | auto_create | auto_ignore
    target_category = Column(String(100), nullable=True)
    target_vendor_id = Column(Integer, ForeignKey("finance_vendors.id", ondelete="SET NULL"), nullable=True)
    payment_method = Column(String(50), default="bank_transfer", nullable=True)
    audit_reason = Column(String(255), nullable=True)

    # Governance & Metrics
    creator = Column(String(255), nullable=True)
    approved_by = Column(String(255), nullable=True)
    is_approved = Column(Boolean, default=False, nullable=False)
    last_used_at = Column(DateTime, nullable=True)
    times_applied = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    account = relationship("FinanceBankAccountDB")
    target_vendor = relationship("VendorDB")
    statement_lines = relationship("StatementLineDB", back_populates="applied_rule")


class AccountBalanceCheckpointDB(Base):
    """Owner-entered balance of an account on a date (D-028). Never posts an adjustment."""
    __tablename__ = "finance_account_balance_checkpoints"

    id = Column(Integer, primary_key=True, autoincrement=True)
    account_id = Column(Integer, ForeignKey("finance_bank_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    date = Column(String(20), nullable=False, index=True)  # YYYY-MM-DD
    balance = Column(Money, nullable=False)
    note = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    created_by = Column(String(255), nullable=True)

    account = relationship("FinanceBankAccountDB", backref="checkpoints")


class FinanceAccountYearOpeningDB(Base):
    """Owner-entered opening balance of an account for a fiscal year (calendar year), BI-1 / D-043.
    The balance at the start of January 1, before that day's transactions. May be negative."""
    __tablename__ = "finance_account_year_openings"
    __table_args__ = (UniqueConstraint("account_id", "fiscal_year", name="uq_finance_account_year_opening"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    account_id = Column(Integer, ForeignKey("finance_bank_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    fiscal_year = Column(Integer, nullable=False)
    opening_balance = Column(Money, nullable=False)
    note = Column(Text, default="", nullable=False)
    created_by = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_by = Column(String(255), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    account = relationship("FinanceBankAccountDB", backref="year_openings")


class ImportBatchDB(Base):
    """One committed bulk / historical import run (D-033). Dry runs write nothing and have no batch."""
    __tablename__ = "finance_import_batches"

    id = Column(Integer, primary_key=True, autoincrement=True)
    kind = Column(String(20), nullable=False, index=True)  # bills | cheques | invoices
    created_by = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    manifest_name = Column(String(255), nullable=True)
    archive_name = Column(String(255), nullable=True)
    rows_total = Column(Integer, default=0, nullable=False)
    rows_created = Column(Integer, default=0, nullable=False)
    rows_failed = Column(Integer, default=0, nullable=False)


class FinanceAttachmentDB(Base):
    __tablename__ = "finance_attachments"

    id = Column(Integer, primary_key=True, autoincrement=True)
    subscription_charge_id = Column(Integer, ForeignKey("finance_subscription_charges.id", ondelete="CASCADE"), nullable=True, index=True)
    statement_import_id = Column(Integer, ForeignKey("finance_statement_imports.id", ondelete="CASCADE"), nullable=True, index=True)
    ledger_transaction_id = Column(Integer, ForeignKey("finance_ledger_transactions.id", ondelete="CASCADE"), nullable=True, index=True)
    cheque_id = Column(Integer, ForeignKey("finance_cheques.id", ondelete="CASCADE"), nullable=True, index=True)
    checkpoint_id = Column(Integer, ForeignKey("finance_account_balance_checkpoints.id", ondelete="CASCADE"), nullable=True, index=True)
    sales_invoice_id = Column(Integer, ForeignKey("finance_sales_invoices.id", ondelete="CASCADE"), nullable=True, index=True)  # I4 (D-033): invoice scans
    bill_id = Column(Integer, ForeignKey("finance_bills.id", ondelete="CASCADE"), nullable=True, index=True)  # the bill's scanned document (one per bill)
    payment_id = Column(Integer, ForeignKey("finance_payments.id", ondelete="CASCADE"), nullable=True, index=True)  # proof of a statutory remittance (one per payment)
    file_name = Column(String(255), nullable=False)
    file_size = Column(Integer, default=0, nullable=False)
    mime_type = Column(String(100), default="application/octet-stream", nullable=False)
    storage_ref = Column(String(500), nullable=False)
    uploaded_at = Column(DateTime, default=datetime.utcnow)
    uploaded_by = Column(String(255), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "(CASE WHEN subscription_charge_id IS NULL THEN 0 ELSE 1 END + CASE WHEN statement_import_id IS NULL THEN 0 ELSE 1 END"
            " + CASE WHEN ledger_transaction_id IS NULL THEN 0 ELSE 1 END + CASE WHEN cheque_id IS NULL THEN 0 ELSE 1 END"
            " + CASE WHEN checkpoint_id IS NULL THEN 0 ELSE 1 END + CASE WHEN sales_invoice_id IS NULL THEN 0 ELSE 1 END"
            " + CASE WHEN bill_id IS NULL THEN 0 ELSE 1 END + CASE WHEN payment_id IS NULL THEN 0 ELSE 1 END) = 1",
            name="ck_finance_attachments_one_parent",
        ),
        Index("uq_finance_attachments_bill_id", "bill_id", unique=True),
        Index("uq_finance_attachments_payment_id", "payment_id", unique=True),
    )

    subscription_charge = relationship("SubscriptionChargeDB", back_populates="attachments")
    statement_import = relationship("BankStatementImportDB", back_populates="attachments")
    ledger_transaction = relationship("LedgerTransactionDB")
    cheque = relationship("FinanceChequeDB", back_populates="attachments")
    sales_invoice = relationship("SalesInvoiceDB", back_populates="attachments")
    bill = relationship("BillDB", back_populates="scan")
    payment = relationship("PaymentDB", foreign_keys=[payment_id])


class PayrollRunDB(Base):
    __tablename__ = "finance_payroll_runs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    period_label = Column(String(20), nullable=False, index=True)  # e.g. "2026-09"
    period_start = Column(String(20), nullable=False)
    period_end = Column(String(20), nullable=False)
    status = Column(String(30), default="draft", nullable=False, index=True)  # draft/approved/finalized/paid/partially_paid/cancelled
    total_gross = Column(Money, default=0.0)
    total_tax = Column(Money, default=0.0)
    total_deductions = Column(Money, default=0.0)
    total_net = Column(Money, default=0.0)
    total_employer_cost = Column(Money, default=0.0)
    headcount = Column(Integer, default=0)
    currency = Column(String(10), default="USD")
    external_funding_account_id = Column(Integer, ForeignKey("finance_bank_accounts.id", ondelete="SET NULL"), nullable=True)
    internal_funding_account_id = Column(Integer, ForeignKey("finance_bank_accounts.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    created_by = Column(String(255), nullable=True)
    submitted_at = Column(DateTime, nullable=True)
    submitted_by = Column(String(255), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    approved_by = Column(String(255), nullable=True)
    voucher_number = Column(String(12), nullable=True)  # YYNNNN: the number of the approval decision on paper (D-063)
    finalized_at = Column(DateTime, nullable=True)
    finalized_by = Column(String(255), nullable=True)
    paid_at = Column(DateTime, nullable=True)
    paid_by = Column(String(255), nullable=True)
    payment_date = Column(String(20), nullable=True)
    preview_id = Column(String(50), nullable=True)
    preview_version = Column(Integer, default=1, nullable=True)
    source_version = Column(String(100), nullable=True)
    journal_transaction_id = Column(Integer, ForeignKey("finance_ledger_transactions.id", ondelete="SET NULL"), nullable=True)
    fx_rate_source = Column(String(30), default="first_of_month", nullable=True)  # first_of_month / payment_date
    fx_rate_value = Column(Rate, nullable=True)
    liabilities_summary_json = Column(Text, default="{}")
    exceptions_json = Column(Text, default="[]")
    variance_summary_json = Column(Text, default="{}")
    total_employee_tax_egp = Column(Money, default=0.0, nullable=True)
    total_social_insurance_egp = Column(Money, default=0.0, nullable=True)
    total_flat_tax_egp = Column(Money, default=0.0, nullable=True)  # breakdown of total_employee_tax_egp, not an addition
    tax_settings_version_id = Column(Integer, ForeignKey("finance_payroll_tax_settings.id", ondelete="SET NULL"), nullable=True)

    __table_args__ = (
        Index("uq_payroll_runs_period_active", "period_label", unique=True,
              sqlite_where=text("status <> 'cancelled'"), postgresql_where=text("status <> 'cancelled'")),
        Index("uq_payroll_runs_voucher_number", "voucher_number", unique=True,
              sqlite_where=text("voucher_number IS NOT NULL"), postgresql_where=text("voucher_number IS NOT NULL")),
    )

    lines = relationship("PayrollLineDB", back_populates="payroll_run", cascade="all, delete-orphan", order_by="(PayrollLineDB.employee_id, PayrollLineDB.id)")
    adjustments = relationship("PayrollAdjustmentDB", back_populates="payroll_run", cascade="all, delete-orphan")
    external_funding_account = relationship("FinanceBankAccountDB", foreign_keys=[external_funding_account_id])
    internal_funding_account = relationship("FinanceBankAccountDB", foreign_keys=[internal_funding_account_id])
    journal_transaction = relationship("LedgerTransactionDB", foreign_keys=[journal_transaction_id])
    tax_settings = relationship("PayrollTaxSettingsDB", foreign_keys=[tax_settings_version_id])


class PayrollAdjustmentDB(Base):
    __tablename__ = "finance_payroll_adjustments"

    id = Column(String(50), primary_key=True)  # e.g. "adj_xxx"
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True)
    preview_id = Column(String(50), nullable=True, index=True)
    payroll_run_id = Column(Integer, ForeignKey("finance_payroll_runs.id", ondelete="CASCADE"), nullable=True, index=True)
    type = Column(String(30), nullable=False)  # COMMISSION | BONUS
    direction = Column(String(20), default="ADDITION", nullable=False)  # ADDITION
    amount = Column(Money, nullable=False)  # strictly positive
    currency = Column(String(10), default="USD", nullable=False)
    payment_source = Column(String(10), default="INT", nullable=False)  # INT | EXT
    effective_period = Column(String(20), nullable=False)  # YYYY-MM
    description = Column(String(255), nullable=True)
    external_reference = Column(String(100), nullable=True, index=True)
    origin = Column(String(20), default="MANUAL", nullable=False)  # MANUAL | IMPORT
    status = Column(String(20), default="DRAFT", nullable=False)  # DRAFT | SUBMITTED | APPROVED | REMOVED
    created_by = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    payroll_run = relationship("PayrollRunDB", back_populates="adjustments")


class PayrollLineDB(Base):
    __tablename__ = "finance_payroll_lines"

    id = Column(Integer, primary_key=True, autoincrement=True)
    payroll_run_id = Column(Integer, ForeignKey("finance_payroll_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True)
    employee_name = Column(String(255), nullable=True)
    department = Column(String(100), nullable=True)
    compensation_type = Column(String(50), default="internal_usd_cash", nullable=True)  # external_usd / internal_usd_cash / commission_sales / commission_support / bonus
    is_taxable_local = Column(Boolean, default=True, nullable=True)
    is_insurable = Column(Boolean, default=True, nullable=True)
    base_salary = Column(Money, default=0.0)
    allowances_total = Column(Money, default=0.0)
    deductions_total = Column(Money, default=0.0)
    net_pay = Column(Money, default=0.0)
    employer_cost_extra = Column(Money, default=0.0)
    insured_base_snapshot = Column(Money, default=0.0, nullable=True)
    employee_rate_snapshot = Column(Rate, default=0.0, nullable=True)
    employer_rate_snapshot = Column(Rate, default=0.0, nullable=True)
    salary_basis_snapshot = Column(String(20), nullable=True)
    configured_internal_salary_usd_snapshot = Column(Money, default=0.0, nullable=True)
    insured_base_egp_snapshot = Column(Money, default=0.0, nullable=True)
    fx_rate_snapshot = Column(Rate, nullable=True)
    base_gross_egp = Column(Money, default=0.0, nullable=True)
    variable_gross_egp = Column(Money, default=0.0, nullable=True)
    employee_social_insurance_egp = Column(Money, default=0.0, nullable=True)
    employer_social_insurance_egp = Column(Money, default=0.0, nullable=True)
    employee_tax_egp = Column(Money, default=0.0, nullable=True)
    employee_social_insurance_usd_equivalent = Column(Money, default=0.0, nullable=True)
    employee_tax_usd_equivalent = Column(Money, default=0.0, nullable=True)
    final_internal_net_egp = Column(Money, default=0.0, nullable=True)
    final_internal_payment_usd = Column(Money, nullable=True)
    taxable_gross_egp = Column(Money, default=0.0, nullable=True)
    annual_taxed_salary_egp = Column(Money, default=0.0, nullable=True)
    annual_tax_egp = Column(Money, default=0.0, nullable=True)
    tax_settings_version_id = Column(Integer, ForeignKey("finance_payroll_tax_settings.id", ondelete="SET NULL"), nullable=True)
    tax_method_snapshot = Column(String(20), nullable=True)  # NULL = progressive (legacy rows)
    tax_rate_snapshot = Column(Rate, nullable=True)
    bank_name = Column(String(100), nullable=True)
    bank_account_masked = Column(String(50), nullable=True)
    payment_status = Column(String(30), default="pending")  # pending / paid / failed
    failure_reason = Column(Text, nullable=True)
    snapshot_notes = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    paid_at = Column(DateTime, nullable=True)
    linked_payment_id = Column(Integer, ForeignKey("finance_payments.id", ondelete="SET NULL"), nullable=True, index=True)

    __table_args__ = (
        # The two base pay lines (plan components) appear once per employee and run; commission and bonus lines may
        # repeat on purpose (several deals or bonuses in one run, FUX-418)
        Index("uq_payroll_lines_base_pay", "payroll_run_id", "employee_id", "compensation_type", unique=True,
              sqlite_where=text("compensation_type IN ('external_usd', 'internal_usd_cash')"),
              postgresql_where=text("compensation_type IN ('external_usd', 'internal_usd_cash')")),
    )

    payroll_run = relationship("PayrollRunDB", back_populates="lines")
    employee = relationship("EmployeeDB")
    linked_payment = relationship("PaymentDB", foreign_keys=[linked_payment_id])

    @property
    def tax_amount(self):
        """The employee's income tax on this line in USD (employee_tax_usd_equivalent). Derived: never stored a second time."""
        return float(self.employee_tax_usd_equivalent or 0.0)

    @property
    def total_social_insurance_egp(self):
        """Employee plus employer social insurance (EGP). Derived: never stored a second time."""
        if self.employee_social_insurance_egp is None and self.employer_social_insurance_egp is None:
            return None
        return round(float(self.employee_social_insurance_egp or 0.0) + float(self.employer_social_insurance_egp or 0.0), 2)

    @property
    def tax_employee_si_egp(self):
        """The employee's social insurance as it enters the tax base: the same amount as employee_social_insurance_egp."""
        return self.employee_social_insurance_egp


class AccountTransferDB(Base):
    __tablename__ = "finance_account_transfers"

    id = Column(Integer, primary_key=True, autoincrement=True)
    from_account_id = Column(Integer, ForeignKey("finance_bank_accounts.id", ondelete="SET NULL"), nullable=True, index=True)
    to_account_id = Column(Integer, ForeignKey("finance_bank_accounts.id", ondelete="SET NULL"), nullable=True, index=True)
    date = Column(String(20), nullable=False, index=True)  # YYYY-MM-DD
    from_amount = Column(Money, nullable=False)
    from_currency = Column(String(10), default="USD", nullable=False)
    to_amount = Column(Money, nullable=False)
    to_currency = Column(String(10), default="USD", nullable=False)
    fx_rate = Column(Rate, nullable=True)
    transfer_type = Column(String(30), default="internal", nullable=False, index=True)  # same_bank_fx | internal | external_linked
    exchange_reference = Column(String(100), nullable=True, index=True)
    confirmed_leg = Column(String(20), default="both", nullable=False)  # both | from_only | to_only
    settlement_status = Column(String(30), default="settled", nullable=False, index=True)  # settled | in_transit | awaiting_match
    fee = Column(Money, default=0.0, nullable=True)
    expected_date = Column(String(20), nullable=True)  # YYYY-MM-DD
    note = Column(Text, default="", nullable=False)
    # Invoice number the accountant sheet shows for money coming in from the overseas book (D-068). Given at the first
    # export and then kept; a number typed in the reference or note is shown instead.
    invoice_number = Column(String(30), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    created_by = Column(String(255), nullable=True)
    # Voided (D-054): a wrong transfer is voided, never edited. Its ledger rows are removed and the record is kept, hidden by default.
    voided_at = Column(DateTime, nullable=True, index=True)
    voided_by = Column(String(255), nullable=True)
    void_reason = Column(Text, nullable=True)

    from_account = relationship("FinanceBankAccountDB", foreign_keys=[from_account_id])
    to_account = relationship("FinanceBankAccountDB", foreign_keys=[to_account_id])
    ledger_transactions = relationship("LedgerTransactionDB", back_populates="linked_transfer")

    __table_args__ = (Index("uq_finance_account_transfers_invoice_number", "invoice_number", unique=True),)


class SheetTranslationDB(Base):
    """Arabic wording for English bill text on the accountant sheet (D-068), translated once and then reused."""
    __tablename__ = "finance_sheet_translations"

    id = Column(Integer, primary_key=True, autoincrement=True)
    source_text = Column(String(500), nullable=False, unique=True, index=True)
    arabic_text = Column(String(500), nullable=False)
    origin = Column(String(20), default="claude", nullable=False)  # claude | manual
    created_at = Column(DateTime, default=datetime.utcnow)


class FinanceAttentionReviewDB(Base):
    __tablename__ = "finance_attention_reviews"

    id = Column(Integer, primary_key=True, autoincrement=True)
    deduplication_key = Column(String(150), unique=True, nullable=False, index=True)
    item_type = Column(String(50), nullable=False, index=True)
    status = Column(String(30), default="reviewed", nullable=False, index=True)  # reviewed | resolved | dismissed
    reviewed_by = Column(String(255), nullable=True)
    reviewed_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    notes = Column(Text, default="", nullable=False)


class FinanceSavedReportViewDB(Base):
    __tablename__ = "finance_saved_report_views"

    id = Column(Integer, primary_key=True, autoincrement=True)
    report_key = Column(String(100), nullable=False, index=True)
    view_name = Column(String(200), nullable=False)
    filters_json = Column(Text, nullable=False, default="{}")
    created_by = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    is_default = Column(Boolean, default=False, nullable=False)


class FinanceExportAuditDB(Base):
    __tablename__ = "finance_export_audits"

    id = Column(Integer, primary_key=True, autoincrement=True)
    report_key = Column(String(100), nullable=False, index=True)
    export_format = Column(String(20), nullable=False)  # xlsx | csv | pdf
    user_email = Column(String(255), nullable=True)
    row_count = Column(Integer, default=0, nullable=False)
    file_name = Column(String(255), nullable=False)
    filters_json = Column(Text, default="{}", nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class FinanceReportScheduleDB(Base):
    __tablename__ = "finance_report_schedules"

    id = Column(Integer, primary_key=True, autoincrement=True)
    report_key = Column(String(100), nullable=False, index=True)
    report_title = Column(String(200), nullable=False)
    frequency = Column(String(50), nullable=False)  # daily | weekly | monthly
    recipients_json = Column(Text, nullable=False, default="[]")
    export_format = Column(String(20), default="xlsx", nullable=False)
    filters_json = Column(Text, default="{}", nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_by = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class StatutoryObligationDB(Base):
    __tablename__ = "finance_statutory_obligations"

    id = Column(Integer, primary_key=True, autoincrement=True)
    obligation_type = Column(String(50), nullable=False, index=True)
    # sales_tax | withholding_tax | income_tax | social_insurance_employee | social_insurance_employer | health_insurance | other_statutory
    period = Column(String(20), nullable=False, index=True)  # YYYY-MM
    amount_estimated = Column(Money, nullable=True)
    amount_accrued = Column(Money, nullable=False)
    amount_remitted = Column(Money, default=0.0, nullable=False)
    variance_amount = Column(Money, default=0.0, nullable=False)
    variance_note = Column(Text, nullable=True)
    currency = Column(String(10), default="EGP", nullable=False)  # statutory obligations are EGP by default (D-025 context, F4)
    status = Column(String(30), default="estimated", nullable=False, index=True)
    # estimated | accrued | partially_remitted | remitted
    due_date = Column(String(20), nullable=True, index=True)  # YYYY-MM-DD
    source_type = Column(String(30), default="manual", nullable=False, index=True)
    # payroll_run | invoice_tax_line | bill_tax_line | manual
    source_id = Column(Integer, nullable=True, index=True)
    notes = Column(Text, default="", nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    ledger_transactions = relationship("LedgerTransactionDB", back_populates="linked_statutory_obligation")
    payments = relationship("PaymentDB", back_populates="statutory_obligation")


class EmployeeCompensationPlanDB(Base):
    __tablename__ = "finance_employee_compensation_plans"

    id = Column(Integer, primary_key=True, autoincrement=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True)
    component_type = Column(String(50), nullable=False, index=True)  # external_usd | internal_usd_cash
    amount = Column(Money, nullable=False)
    currency = Column(String(10), default="USD", nullable=False)
    salary_basis = Column(String(20), default="NET", nullable=False)
    effective_start_date = Column(String(20), nullable=False, index=True)  # YYYY-MM-DD
    effective_end_date = Column(String(20), nullable=True, index=True)  # YYYY-MM-DD, null when active
    notes = Column(Text, default="", nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    employee = relationship("EmployeeDB", foreign_keys=[employee_id])

    __table_args__ = (
        Index("ix_emp_comp_plan_lookup", "employee_id", "component_type", "effective_end_date"),
        Index("uq_emp_comp_plan_open", "employee_id", "component_type", unique=True,
              sqlite_where=text("effective_end_date IS NULL"), postgresql_where=text("effective_end_date IS NULL")),
    )


class PayrollSettingsDB(Base):
    """Default payroll funding accounts (one row, id 1). Social insurance rates live only in the effective-dated
    PayrollRateSettingsDB."""
    __tablename__ = "finance_payroll_settings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    external_funding_account_id = Column(Integer, ForeignKey("finance_bank_accounts.id", ondelete="SET NULL"), nullable=True)
    internal_funding_account_id = Column(Integer, ForeignKey("finance_bank_accounts.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    updated_by = Column(String(255), nullable=True)

    external_funding_account = relationship("FinanceBankAccountDB", foreign_keys=[external_funding_account_id])
    internal_funding_account = relationship("FinanceBankAccountDB", foreign_keys=[internal_funding_account_id])


class PayrollRateSettingsDB(Base):
    """Effective-dated employee and employer social insurance rates (SI-1, D-040). Newest row with
    effective_from <= the period start applies, like PayrollTaxSettingsDB. This table is the only store of the rates;
    it is seeded with the statutory defaults on first use."""
    __tablename__ = "finance_payroll_rate_settings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    effective_from = Column(String(20), nullable=False, index=True)  # YYYY-MM-01
    employee_rate = Column(Rate, nullable=False)
    employer_rate = Column(Rate, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    created_by = Column(String(255), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    updated_by = Column(String(255), nullable=True)


class PayrollTaxSettingsDB(Base):
    __tablename__ = "finance_payroll_tax_settings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    effective_from = Column(String(20), nullable=False, index=True)  # YYYY-MM-01
    tax_limit_p_egp = Column(Money, default=20000.0, nullable=False)
    brackets_json = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    created_by = Column(String(255), nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    updated_by = Column(String(255), nullable=True)


# The closed-reconciliation-month lock on every ledger row (before_flush hook); imported here so it is
# registered wherever the finance models are loaded.
# --- Billing through Finance (BIL-1a) ----------------------------------------------------------------------------------
# What other company services asked Finance to invoice. Nothing here is deleted.

BILLING_REQUEST_STATES = ("waiting_payer", "waiting_link", "drafted", "refused", "withdrawn")
BILLING_KINDS = ("contract", "added_lines", "existing_invoice")
BILLING_DIFFERENCE_KINDS = ("missing_in_finance", "unknown_to_contracts", "state_differs", "cover_not_started",
                            "message_parked")


class BillingRequestDB(Base):
    """One request, unique by source and request id: a repeat of its message changes nothing. `version` is the record
    version of the last `billing.state` sent back."""
    __tablename__ = "finance_billing_requests"

    id = Column(Integer, primary_key=True, autoincrement=True)
    source = Column(String(32), nullable=False)
    request_id = Column(String(36), nullable=False)
    kind = Column(String(20), nullable=False)
    agreement_number = Column(String(20), nullable=False)
    payer_id = Column(String(36), nullable=False)
    request = Column(JSON, nullable=False)  # the message's payload as received
    state = Column(String(20), nullable=False)
    invoice_id = Column(Integer, ForeignKey("finance_sales_invoices.id", ondelete="SET NULL"), nullable=True, index=True)
    earlier_invoices = Column(JSON, nullable=False, default=list, server_default=text("'[]'"))  # numbers replaced
    closed_by_name = Column(String(255), nullable=True)  # who refused, or withdrew
    closed_at = Column(DateTime, nullable=True)
    closed_reason = Column(Text, nullable=True)
    cancelled_by_name = Column(String(255), nullable=True)  # the contract was cancelled in the other service
    cancelled_at = Column(DateTime, nullable=True)
    cancel_reason = Column(Text, nullable=True)
    version = Column(Integer, nullable=False, default=0, server_default="0")
    received_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("source", "request_id", name="uq_finance_billing_requests_source_request"),
        CheckConstraint(_one_of("kind", BILLING_KINDS), name="ck_finance_billing_requests_kind"),
        CheckConstraint(_one_of("state", BILLING_REQUEST_STATES), name="ck_finance_billing_requests_state"),
        Index("ix_finance_billing_requests_payer", "source", "payer_id"),
        Index("ix_finance_billing_requests_state", "state"),
    )

    invoice = relationship("SalesInvoiceDB", foreign_keys=[invoice_id])


class PayerMatchDB(Base):
    """Which customer a payer of another service is (BIL-7). Several payers may be one customer."""
    __tablename__ = "finance_payer_matches"

    id = Column(Integer, primary_key=True, autoincrement=True)
    source = Column(String(32), nullable=False)
    payer_id = Column(String(36), nullable=False)
    customer_id = Column(Integer, ForeignKey("finance_customers.id", ondelete="RESTRICT"), nullable=False, index=True)
    matched_by = Column(String(255), nullable=False)
    matched_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    __table_args__ = (UniqueConstraint("source", "payer_id", name="uq_finance_payer_matches_source_payer"),)

    customer = relationship("CustomerDB")


class BillingDifferenceDB(Base):
    """A difference the daily check found (BIL-6). It stays, with the day first seen, until a check finds the two agree."""
    __tablename__ = "finance_billing_differences"

    id = Column(Integer, primary_key=True, autoincrement=True)
    source = Column(String(32), nullable=False)
    request_id = Column(String(36), nullable=False)
    kind = Column(String(30), nullable=False)
    source_side = Column(JSON, nullable=True)
    finance_side = Column(JSON, nullable=True)
    first_seen_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    last_seen_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    resolved_at = Column(DateTime, nullable=True)

    __table_args__ = (
        CheckConstraint(_one_of("kind", BILLING_DIFFERENCE_KINDS), name="ck_finance_billing_differences_kind"),
        Index("uq_finance_billing_differences_open", "source", "request_id", "kind", unique=True,
              sqlite_where=text("resolved_at IS NULL"), postgresql_where=text("resolved_at IS NULL")),
    )


class BillingCheckDB(Base):
    """One run of the daily check, so the page can say when the last good one was."""
    __tablename__ = "finance_billing_checks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    source = Column(String(32), nullable=False)
    started_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    finished_at = Column(DateTime, nullable=True)
    ok = Column(Boolean, nullable=True)
    error = Column(String(200), nullable=True)  # a short reason, never a payload

    __table_args__ = (Index("ix_finance_billing_checks_source_started", "source", "started_at"),)


class StripeRowDB(Base):
    """What a Stripe file import recorded (REV-S3). `dedupe_key` stops the same row being recorded twice."""
    __tablename__ = "finance_stripe_rows"

    id = Column(Integer, primary_key=True, autoincrement=True)
    dedupe_key = Column(String(160), nullable=True)
    kind = Column(String(10), nullable=False)  # payment | refund | fee | payout
    stripe_id = Column(String(100), nullable=True)
    payment_date = Column(String(10), nullable=False)
    customer_name = Column(String(255), nullable=True)  # as the file has it, also when it is not an HRFlow customer
    plan_name = Column(String(255), nullable=True)
    amount = Column(Money, nullable=False)
    fee = Column(Money, nullable=False, default=0.0, server_default="0")
    refunded_amount = Column(Money, nullable=False, default=0.0, server_default="0")
    fee_returned = Column(Money, nullable=False, default=0.0, server_default="0")
    salesperson_id = Column(Integer, ForeignKey("finance_salespeople.id", ondelete="SET NULL"), nullable=True)
    product_id = Column(Integer, ForeignKey("finance_products.id", ondelete="SET NULL"), nullable=True)
    ledger_transaction_id = Column(Integer, ForeignKey("finance_ledger_transactions.id", ondelete="SET NULL"), nullable=True)
    fee_ledger_transaction_id = Column(Integer, ForeignKey("finance_ledger_transactions.id", ondelete="SET NULL"), nullable=True)
    payment_id = Column(Integer, ForeignKey("finance_payments.id", ondelete="SET NULL"), nullable=True)
    import_batch_id = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    created_by = Column(String(255), nullable=True)

    __table_args__ = (
        Index("ix_finance_stripe_rows_dedupe_key", "dedupe_key", unique=True),
        Index("ix_finance_stripe_rows_stripe_id", "stripe_id"),
        Index("ix_finance_stripe_rows_ledger", "ledger_transaction_id"),
    )


class CommissionPolicyDB(Base):
    """One row (REV-S5): subscription payments before start_date earn no commission; none set earns none."""
    __tablename__ = "finance_commission_policy"

    id = Column(Integer, primary_key=True, autoincrement=True)
    start_date = Column(String(10), nullable=True)


class CommissionRateDB(Base):
    """Percent a salesperson earns on a subscription payment of a product (REV-S5)."""
    __tablename__ = "finance_commission_rates"

    id = Column(Integer, primary_key=True, autoincrement=True)
    salesperson_id = Column(Integer, ForeignKey("finance_salespeople.id", ondelete="CASCADE"), nullable=False)
    product_id = Column(Integer, ForeignKey("finance_products.id", ondelete="CASCADE"), nullable=False)
    rate = Column(Rate, nullable=False)

    __table_args__ = (UniqueConstraint("salesperson_id", "product_id", name="uq_finance_commission_rates_pair"),)


class SubscriptionSaleDB(Base):
    """Who sold one revenue receipt (REV-S5). The latest row of a subscriber is who is remembered."""
    __tablename__ = "finance_subscription_sales"

    id = Column(Integer, primary_key=True, autoincrement=True)
    transaction_id = Column(Integer, ForeignKey("finance_ledger_transactions.id", ondelete="CASCADE"), nullable=False)
    salesperson_id = Column(Integer, ForeignKey("finance_salespeople.id", ondelete="RESTRICT"), nullable=False)
    subscriber_key = Column(String(255), nullable=False)
    subscriber_name = Column(String(255), nullable=True)
    customer_id = Column(Integer, ForeignKey("finance_customers.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        Index("ix_finance_subscription_sales_transaction_id", "transaction_id", unique=True),
        Index("ix_finance_subscription_sales_subscriber_key", "subscriber_key"),
    )


import finance.period_lock  # noqa: E402,F401
# The automatic audit trail of finance records (after_flush hook, audit 2026-11 H-4).
import finance.audit_trail  # noqa: E402,F401
# The version of each product and its message to other services (session hooks, MSG-3b).
import platform_link.record_changes  # noqa: E402,F401
