"""
be/finance/schemas.py
Pydantic request and response schemas for Finance domain resources.
"""
from datetime import date, datetime
from enum import Enum
import json
from typing import Optional, List, Dict, Any, Literal, Union
from urllib.parse import urlsplit
from pydantic import BaseModel, Field, model_validator, field_validator

from finance.invoice_status import INVOICE_SERVER_OWNED_FIELDS
from finance import company_defaults as cd

TaxStatus = Literal["taxable", "non_taxable"]  # finance.tax_status.TAX_STATUSES


# ==========================================
# Bank Account Schemas
# ==========================================
class BankAccountBase(BaseModel):
    account_name: str = Field(..., min_length=2, max_length=100, description="Friendly name for the account")
    bank_name: Optional[str] = Field(None, max_length=100, description="Financial institution name (optional for cash accounts)")
    currency: str = Field("USD", min_length=3, max_length=10, description="ISO Currency code")
    opening_balance: float = Field(0.0, ge=0.0, description="Starting cash balance")
    opening_balance_date: Optional[str] = Field(None, description="Opening balance date YYYY-MM-DD")
    account_type: str = Field("bank", description="Account type: bank or cash")
    country: Optional[str] = Field(cd.DEFAULT_COUNTRY, description="Country location, e.g. Egypt, US")


class BankAccountCreate(BankAccountBase):
    account_number: str = Field(..., min_length=4, max_length=50, description="Full bank account number")
    book_id: Optional[int] = Field(None, description="Book the account belongs to; defaults to the default (Local) book")
    visibility: str = Field("full", description="full | partial (partial = not every movement is recorded; use balance checkpoints)")


class BankAccountUpdate(BaseModel):
    account_name: Optional[str] = Field(None, min_length=2, max_length=100)
    bank_name: Optional[str] = Field(None, max_length=100)
    account_number: Optional[str] = Field(None, min_length=4, max_length=50)
    currency: Optional[str] = Field(None, min_length=3, max_length=10)
    opening_balance: Optional[float] = Field(None, ge=0.0)
    opening_balance_date: Optional[str] = None
    account_type: Optional[str] = Field(None, description="Account type: bank or cash")
    country: Optional[str] = Field(None, description="Country location")
    is_active: Optional[bool] = None
    book_id: Optional[int] = None
    visibility: Optional[str] = None


class BalanceCheckpointCreate(BaseModel):
    date: str = Field(..., description="Date the balance was observed (YYYY-MM-DD)")
    balance: float = Field(..., description="Balance the owner observed on that date")
    note: Optional[str] = Field(None, max_length=1000)


class BalanceCheckpointResponse(BaseModel):
    id: int
    account_id: int
    date: str
    balance: float
    note: Optional[str] = None
    computed_balance: Optional[float] = None  # ledger balance on the checkpoint date
    unrecorded_difference: Optional[float] = None  # checkpoint balance minus computed balance; never auto-adjusted
    has_attachment: bool = False
    attachment_name: Optional[str] = None
    created_at: Optional[datetime] = None
    created_by: Optional[str] = None

    class Config:
        from_attributes = True


class YearOpeningUpsert(BaseModel):
    opening_balance: float = Field(..., description="Balance at the start of January 1 of the year; may be negative")
    note: Optional[str] = Field(None, max_length=1000)


class YearOpeningItem(BaseModel):
    fiscal_year: int
    entered: bool
    opening: float  # entered value, or the previous year's calculated closing when carried forward
    source: str  # entered | carried_forward | account_opening
    previous_closing: float
    variance: Optional[float] = None  # entered minus previous_closing; only when entered
    note: Optional[str] = None
    updated_by: Optional[str] = None
    updated_at: Optional[datetime] = None
    closed_reconciliation_months: int = 0  # information only


class YearOpeningsResponse(BaseModel):
    account_id: int
    currency: str
    transactions_before_first_base: int = 0
    items: List[YearOpeningItem]


class BookResponse(BaseModel):
    id: int
    code: str
    name: str
    is_default: bool = False


class BankAccountResponse(BankAccountBase):
    id: int
    book_id: Optional[int] = None
    book_code: Optional[str] = None
    book_name: Optional[str] = None
    visibility: str = "full"
    checkpoint_enabled: bool = False  # balance checkpoints are offered (partial visibility or Stripe)
    latest_checkpoint: Optional[BalanceCheckpointResponse] = None  # partial accounts only
    account_number: str = Field(..., description="Masked or revealed account number")
    current_balance: float
    is_active: bool
    created_at: Optional[datetime] = None

    # Story 5.1 Balance Separation & Workspace Health
    book_balance: float = 0.0
    bank_balance: Optional[float] = None
    available_balance: float = 0.0
    reconciled_balance: Optional[float] = None
    unreconciled_count: int = 0
    last_reconciled_date: Optional[str] = None
    last_import_date: Optional[str] = None
    has_postings: bool = False
    balance_definitions: Optional[Dict[str, str]] = None
    balance_as_of: Optional[str] = None

    class Config:
        from_attributes = True


# ==========================================
# Category & Payment Type Schemas (Phase 0)
# ==========================================
CATEGORY_PALETTE = ("blue", "orange", "teal", "violet", "green", "pink", "sky", "ochre")
ALLOWED_CATEGORY_COLORS = set(CATEGORY_PALETTE)


class CategoryBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=100, description="Category name")
    kind: str = Field("other", description="Reporting kind: revenue | cost | transfer | other")
    is_active: bool = Field(True, description="Active status")
    sort_order: int = Field(0, description="Ordering priority")
    is_petty: bool = Field(False, description="Flag for compact recurring/petty view")
    color: Optional[str] = Field(None, description="Category colour name from allowed palette")

    @field_validator("color")
    @classmethod
    def validate_color(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in ALLOWED_CATEGORY_COLORS:
            raise ValueError(f"Color must be one of {CATEGORY_PALETTE}, got '{v}'")
        return v


class CategoryCreate(CategoryBase):
    pass


class CategoryUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    kind: Optional[str] = None
    is_active: Optional[bool] = None
    sort_order: Optional[int] = None
    is_petty: Optional[bool] = None
    color: Optional[str] = None

    @field_validator("color")
    @classmethod
    def validate_color(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in ALLOWED_CATEGORY_COLORS:
            raise ValueError(f"Color must be one of {CATEGORY_PALETTE}, got '{v}'")
        return v


class CategoryResponse(CategoryBase):
    id: int
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class PaymentTypeBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=100, description="Display name")
    code: str = Field(..., min_length=1, max_length=50, description="Stable machine key e.g. CHK, CASH")
    requires_cheque_number: bool = Field(False, description="Whether a cheque number is required")
    requires_bank_fee_flag: bool = Field(False, description="Whether this payment type flags bank fees")
    is_active: bool = Field(True, description="Active status")


class PaymentTypeCreate(PaymentTypeBase):
    pass


class PaymentTypeUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    requires_cheque_number: Optional[bool] = None
    requires_bank_fee_flag: Optional[bool] = None
    is_active: Optional[bool] = None


class PaymentTypeResponse(PaymentTypeBase):
    id: int
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# ==========================================
# Ledger Transaction Schemas (Phase 1 Revision 2)
# ==========================================
class LedgerTransactionBase(BaseModel):
    date: str = Field(..., description="Transaction date (YYYY-MM-DD)")
    amount: float = Field(..., gt=0.0, description="Transaction amount")
    direction: str = Field(..., description="Transaction direction: in or out")
    currency: str = Field("USD", min_length=3, max_length=10, description="Currency code")
    category_id: Optional[int] = Field(None, description="FK to TransactionCategory")
    payment_type_id: Optional[int] = Field(None, description="FK to PaymentType")
    entry_type: Optional[str] = Field("standard", description="Guided entry type: standard, money_in, money_out, bank_fee, adjustment")
    counterparty: Optional[str] = Field(None, description="Counterparty name (payer, vendor, client)")
    payee_type: Optional[str] = Field("none", description="Payee classification: none, vendor, employee, customer")
    payee_id: Optional[int] = Field(None, description="Payee ID (vendor_id, employee_id, customer_id)")
    payee_name: Optional[str] = Field(None, description="Payee name")
    tax_amount: Optional[float] = Field(0.0, description="Included tax portion")
    base_amount: Optional[float] = Field(None, description="Converted amount in base/account currency")
    reason: Optional[str] = Field(None, description="Explanation or mandatory reason for adjustments")
    reference: Optional[str] = Field("", max_length=255, description="Reference, e.g. invoice # or note")
    description: Optional[str] = Field("", max_length=255, description="Description / memo")
    fx_rate: Optional[float] = Field(None, description="Applied daily exchange rate if applicable")
    source: str = Field("manual", max_length=50, description="Source")
    cheque_number: Optional[str] = None
    linked_invoice_id: Optional[int] = None
    linked_bill_id: Optional[int] = None
    linked_transfer_id: Optional[int] = None
    linked_cheque_id: Optional[int] = None
    destination_cash_account_id: Optional[int] = None


def _reject_manual_rate(data):
    """D-020: manual entries are in their account's currency; exchange happens only through FX transfers."""
    if isinstance(data, dict):
        sent = [k for k in ("fx_rate", "base_amount") if data.get(k) is not None]
        if sent:
            raise ValueError(f"{', '.join(sent)} is not accepted on a manual entry; use an FX transfer to exchange currencies")
    return data


class LedgerTransactionCreate(LedgerTransactionBase):
    category: Optional[str] = None  # Backwards compatibility string fallback

    @model_validator(mode="before")
    @classmethod
    def _no_rate(cls, data):
        return _reject_manual_rate(data)


class LedgerTransactionResponse(LedgerTransactionBase):
    product_id: Optional[int] = None
    revenue_source_id: Optional[int] = None
    id: int
    account_id: int
    running_balance: float
    category_name: Optional[str] = None
    payment_type_code: Optional[str] = None
    payment_type_name: Optional[str] = None
    fx_equivalent: Optional[float] = None
    created_at: Optional[datetime] = None
    created_by: Optional[str] = None

    class Config:
        from_attributes = True


class LedgerTransactionUpdate(BaseModel):
    @model_validator(mode="before")
    @classmethod
    def _no_rate(cls, data):
        return _reject_manual_rate(data)

    date: Optional[str] = Field(None, description="Transaction date (YYYY-MM-DD)")
    amount: Optional[float] = Field(None, gt=0.0, description="Transaction amount")
    direction: Optional[str] = Field(None, description="Transaction direction: in or out")
    currency: Optional[str] = Field(None, min_length=3, max_length=10)
    category_id: Optional[int] = Field(None, description="FK to TransactionCategory")
    payment_type_id: Optional[int] = Field(None, description="FK to PaymentType")
    entry_type: Optional[str] = None
    counterparty: Optional[str] = None
    payee_type: Optional[str] = None
    payee_id: Optional[int] = None
    payee_name: Optional[str] = None
    tax_amount: Optional[float] = None
    base_amount: Optional[float] = None
    reason: Optional[str] = None
    reference: Optional[str] = Field(None, max_length=255)
    description: Optional[str] = Field(None, max_length=255)
    cheque_number: Optional[str] = Field(None, max_length=50)
    destination_cash_account_id: Optional[int] = None
    fx_rate: Optional[float] = None
    linked_invoice_id: Optional[int] = None
    linked_bill_id: Optional[int] = None


class DuplicateSettlementCheckResponse(BaseModel):
    has_match: bool = False
    match_type: Optional[str] = None  # "bill" or "invoice"
    document_id: Optional[int] = None
    document_number: Optional[str] = None
    document_total: Optional[float] = None
    remaining_balance: Optional[float] = None
    currency: Optional[str] = None
    due_date: Optional[str] = None
    message: Optional[str] = None


class UnlinkedSettlementCandidateResponse(BaseModel):
    transaction_id: int
    date: str
    amount: float
    currency: str
    payee_type: str
    payee_id: Optional[int] = None
    payee_name: Optional[str] = None
    matching_bill_id: Optional[int] = None
    matching_bill_number: Optional[str] = None
    bill_total: Optional[float] = None
    bill_remaining: Optional[float] = None
    bill_due_date: Optional[str] = None



class TransactionPreviewRequest(BaseModel):
    account_id: int
    entry_type: str = Field("money_out", description="money_in, money_out, bank_fee, adjustment")
    direction: str = Field("out", description="in or out")
    amount: float = Field(..., gt=0.0)
    currency: str = Field("USD")
    fx_rate: Optional[float] = None
    category_id: Optional[int] = None
    counterparty: Optional[str] = None
    reason: Optional[str] = None


class TransactionPreviewResponse(BaseModel):
    account_id: int
    account_name: str
    account_currency: str
    entry_type: str
    direction: str
    transaction_amount: float
    transaction_currency: str
    fx_rate: Optional[float] = None
    converted_amount: float
    current_book_balance: float
    projected_book_balance: float
    plain_description: str
    journal_preview: List[dict]



class PettySummaryItem(BaseModel):
    category_id: int
    category_name: str
    count: int
    total_in: float
    total_out: float
    net_amount: float


class PettySummaryResponse(BaseModel):
    account_id: int
    account_name: str
    currency: str
    date_from: Optional[str] = None
    date_to: Optional[str] = None
    total_in: float
    total_out: float
    net_amount: float
    by_category: List[PettySummaryItem] = []
    transactions: List[LedgerTransactionResponse] = []


# ==========================================
# Customer Schemas
# ==========================================
class CustomerBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255, description="Customer or company display name")
    legal_name: Optional[str] = Field(None, max_length=255, description="Registered legal name")
    contact_email: Optional[str] = Field(None, max_length=255)
    contact_phone: Optional[str] = Field(None, max_length=50)
    tax_id: Optional[str] = Field(None, max_length=100)
    billing_address: Optional[str] = None
    country: Optional[str] = Field(cd.DEFAULT_COUNTRY, max_length=100)
    default_currency: Optional[str] = Field(cd.DEFAULT_CUSTOMER_CURRENCY, max_length=10)
    payment_terms_days: Optional[int] = Field(cd.DEFAULT_PAYMENT_TERMS_DAYS, ge=0)
    withholding_tax_rate: Optional[float] = Field(0.0, ge=0.0, le=100.0, description="Default withholding tax percent copied to new invoices (normally 0)")
    is_intercompany: bool = Field(False, description="The overseas entity or another group company: receipts are eliminated in the Consolidated view (D-028)")
    owner: Optional[str] = Field(None, max_length=255)
    salesperson_id: Optional[int] = Field(None, description="Salesperson who earns commission on this customer's paid invoices")
    commission_rate: Optional[float] = Field(0.0, ge=0.0, le=100.0, description="Commission percent of the net invoice subtotal")
    notes: Optional[str] = None


class CustomerCreate(CustomerBase):
    pass


class CustomerUpdate(BaseModel):
    withholding_tax_rate: Optional[float] = Field(None, ge=0.0, le=100.0)
    is_intercompany: Optional[bool] = None
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    legal_name: Optional[str] = Field(None, max_length=255)
    contact_email: Optional[str] = Field(None, max_length=255)
    contact_phone: Optional[str] = Field(None, max_length=50)
    tax_id: Optional[str] = Field(None, max_length=100)
    billing_address: Optional[str] = None
    country: Optional[str] = Field(None, max_length=100)
    default_currency: Optional[str] = Field(None, max_length=10)
    payment_terms_days: Optional[int] = Field(None, ge=0)
    owner: Optional[str] = Field(None, max_length=255)
    salesperson_id: Optional[int] = None
    commission_rate: Optional[float] = Field(None, ge=0.0, le=100.0)
    notes: Optional[str] = None
    is_active: Optional[bool] = None


class CustomerReceivableItem(BaseModel):
    currency: str
    open_amount: float
    open_count: int
    overdue_count: int
    max_days_overdue: int


class CustomerResponse(CustomerBase):
    id: int
    salesperson_name: Optional[str] = None
    is_active: bool
    created_at: Optional[datetime] = None
    receivables: List[CustomerReceivableItem] = Field(default_factory=list)
    # Issue date of the latest issued invoice (drafts and voids do not count); orders the invoice form's picker (BIL-8)
    last_invoiced_on: Optional[str] = None

    class Config:
        from_attributes = True


class CustomerDuplicateCheckRequest(BaseModel):
    name: Optional[str] = None
    legal_name: Optional[str] = None
    tax_id: Optional[str] = None
    contact_email: Optional[str] = None
    exclude_id: Optional[int] = None


class CustomerDuplicateCandidate(BaseModel):
    id: int
    name: str
    legal_name: Optional[str] = None
    tax_id: Optional[str] = None
    contact_email: Optional[str] = None
    matched_field: str
    is_active: bool


class Customer360Summary(BaseModel):
    customer: CustomerResponse
    total_invoiced: float = 0.0
    total_paid: float = 0.0
    outstanding_balance: float = 0.0
    overdue_balance: float = 0.0
    open_invoices_count: int = 0
    overdue_invoices_count: int = 0
    average_days_to_pay: Optional[float] = None
    invoices: List[dict] = []
    timeline: List[dict] = []


# ==========================================
# Vendor Schemas
# ==========================================
# Vendor Schemas
# ==========================================
class VendorBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255, description="Vendor or supplier name")
    legal_name: Optional[str] = Field(None, max_length=255)
    contact_name: Optional[str] = Field(None, max_length=255)
    contact_email: Optional[str] = Field(None, max_length=255)
    contact_phone: Optional[str] = Field(None, max_length=50)
    tax_id: Optional[str] = Field(None, max_length=100)
    remit_address: Optional[str] = None
    country: Optional[str] = Field(cd.DEFAULT_COUNTRY, max_length=100)
    payment_terms_days: Optional[int] = Field(cd.DEFAULT_PAYMENT_TERMS_DAYS, ge=0, le=365)
    default_currency: Optional[str] = Field(cd.DEFAULT_VENDOR_CURRENCY, max_length=10)
    category: Optional[str] = Field("General", max_length=100)
    default_department: Optional[str] = Field(None, max_length=100)
    default_category_id: Optional[int] = Field(None, description="Optional default bill category ID for this vendor")
    tax_treatment: Optional[str] = Field("standard", max_length=50)
    default_tax_status: Optional[TaxStatus] = Field(None, description="Prefills the tax status of this vendor's bills")
    withholding_tax_rate: Optional[float] = Field(0.0, ge=0.0, le=100.0)
    onboarding_status: Optional[str] = Field("active", max_length=50)
    notes: Optional[str] = None


class VendorCreate(VendorBase):
    pass


class VendorUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    legal_name: Optional[str] = Field(None, max_length=255)
    contact_name: Optional[str] = Field(None, max_length=255)
    contact_email: Optional[str] = Field(None, max_length=255)
    contact_phone: Optional[str] = Field(None, max_length=50)
    tax_id: Optional[str] = Field(None, max_length=100)
    remit_address: Optional[str] = None
    country: Optional[str] = Field(None, max_length=100)
    payment_terms_days: Optional[int] = Field(None, ge=0, le=365)
    default_currency: Optional[str] = Field(None, max_length=10)
    category: Optional[str] = Field(None, max_length=100)
    default_department: Optional[str] = Field(None, max_length=100)
    default_category_id: Optional[int] = None
    tax_treatment: Optional[str] = Field(None, max_length=50)
    default_tax_status: Optional[TaxStatus] = None
    withholding_tax_rate: Optional[float] = Field(None, ge=0.0, le=100.0)
    onboarding_status: Optional[str] = Field(None, max_length=50)
    notes: Optional[str] = None
    is_active: Optional[bool] = None


class VendorPayableItem(BaseModel):
    currency: str
    open_amount: float
    open_count: int
    overdue_count: int


class VendorResponse(VendorBase):
    id: int
    is_active: bool
    created_at: Optional[datetime] = None
    default_category_name: Optional[str] = None
    payables: List[VendorPayableItem] = Field(default_factory=list)

    class Config:
        from_attributes = True


# ==========================================
# Vendor Payment Instruction Schemas
# ==========================================
class VendorPaymentInstructionBase(BaseModel):
    payment_method: str = Field("bank_transfer", description="bank_transfer | ach | wire | check | cash | other")
    bank_name: Optional[str] = Field(None, max_length=150)
    account_holder_name: Optional[str] = Field(None, max_length=255)
    account_number: str = Field(..., min_length=4, max_length=100)
    routing_number: Optional[str] = Field(None, max_length=50)
    swift_code: Optional[str] = Field(None, max_length=50)
    iban: Optional[str] = Field(None, max_length=100)
    effective_date: Optional[str] = None
    notes: Optional[str] = None


class VendorPaymentInstructionCreate(VendorPaymentInstructionBase):
    pass


class VendorPaymentInstructionUpdate(BaseModel):
    payment_method: Optional[str] = None
    bank_name: Optional[str] = None
    account_holder_name: Optional[str] = None
    account_number: Optional[str] = None
    routing_number: Optional[str] = None
    swift_code: Optional[str] = None
    iban: Optional[str] = None
    effective_date: Optional[str] = None
    is_active: Optional[bool] = None
    notes: Optional[str] = None


class VendorPaymentInstructionResponse(BaseModel):
    id: int
    vendor_id: int
    payment_method: str
    bank_name: Optional[str] = None
    account_holder_name: Optional[str] = None
    account_number: str
    routing_number: Optional[str] = None
    swift_code: Optional[str] = None
    iban: Optional[str] = None
    verification_status: str
    verified_by: Optional[str] = None
    verified_at: Optional[datetime] = None
    is_active: bool
    effective_date: Optional[str] = None
    notes: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class VendorPaymentInstructionVerifyRequest(BaseModel):
    decision: str = Field("verified", description="verified | rejected")
    comment: Optional[str] = None


# ==========================================
# Vendor Duplicate & 360 Profile Schemas
# ==========================================
class VendorDuplicateCheckRequest(BaseModel):
    name: Optional[str] = None
    tax_id: Optional[str] = None
    contact_email: Optional[str] = None
    exclude_id: Optional[int] = None


class VendorDuplicateCandidate(BaseModel):
    id: int
    name: str
    tax_id: Optional[str] = None
    contact_email: Optional[str] = None
    matched_field: str
    matching_value: str


class VendorSpendMetric(BaseModel):
    total_spend: float = 0.0
    open_bills_count: int = 0
    open_bills_total: float = 0.0
    last_payment_date: Optional[str] = None
    last_payment_amount: Optional[float] = None
    active_subscriptions_count: int = 0


class Vendor360Response(BaseModel):
    vendor: VendorResponse
    payment_instructions: List[VendorPaymentInstructionResponse] = []
    metrics: VendorSpendMetric
    recent_bills: List[dict] = []


# ==========================================
# Sales Invoice Line Schemas
# ==========================================
class SalesInvoiceLineBase(BaseModel):
    description: str = Field(..., min_length=1, max_length=255)
    quantity: float = Field(1.0, gt=0.0)
    unit_price: float = Field(0.0, ge=0.0)
    line_total: float = Field(0.0, ge=0.0)


class SalesInvoiceLineCreate(SalesInvoiceLineBase):
    product_id: Optional[int] = Field(None, description="Optional product from the catalog (D-030)")


class SalesInvoiceLineResponse(SalesInvoiceLineBase):
    id: int
    invoice_id: int
    product_id: Optional[int] = None
    product_name: Optional[str] = None

    class Config:
        from_attributes = True


# ==========================================
# Sales Invoice Schemas
# ==========================================
class SalesInvoiceBase(BaseModel):
    customer_id: int = Field(..., description="ID of the customer")
    invoice_number: str = Field(..., min_length=1, max_length=50, description="Unique invoice reference number")
    issue_date: str = Field(..., description="Date issued (YYYY-MM-DD)")
    due_date: str = Field(..., description="Payment due date (YYYY-MM-DD)")
    currency: str = Field("USD", min_length=3, max_length=10)
    vat_rate: Optional[float] = Field(None, ge=0.0, le=100.0, description="VAT percent; default 14 for EGP invoices, 0 otherwise (editable while Draft)")
    withholding_tax_rate: Optional[float] = Field(None, ge=0.0, le=100.0, description="Customer withholding percent on the net subtotal; defaults from the customer (editable while Draft)")
    expected_bank_account_id: Optional[int] = Field(None, description="Expected destination bank or cash account")
    revenue_channel: Optional[str] = Field(None, description="Revenue channel: local_egp|overseas_usd|cash|intercompany_transfer_us|other")
    notes: Optional[str] = None
    payment_link: Optional[str] = None  # an https address shown on the invoice (BIL-2a)


def _reject_invoice_server_fields(data):
    """Invoice status and void fields are set only by server actions (D-022); a client-supplied value is refused."""
    if isinstance(data, dict):
        sent = [k for k in INVOICE_SERVER_OWNED_FIELDS if k in data]
        if sent:
            raise ValueError(f"{', '.join(sent)} cannot be set by the client; set by the server through invoice actions")
    return data


def _https_link(value: Optional[str]) -> Optional[str]:
    """A payment link the customer is asked to pay through (BIL-2a): empty, or a plain https address."""
    link = (value or "").strip()
    if not link:
        return None
    try:
        parts = urlsplit(link)
        parts.port  # raises for a port that is not a number
    except ValueError:
        parts = None
    if (parts is None or parts.scheme != "https" or not parts.hostname or "@" in parts.netloc or "\\" in link
            or len(link) > 500 or any(c.isspace() or not c.isprintable() for c in link)):
        raise ValueError("The payment link must be an https:// address of at most 500 characters")
    return "https" + link[len("https"):]  # stored in lower case: the screens accept only "https://"


class SalesInvoiceCreate(SalesInvoiceBase):
    check_link = field_validator("payment_link")(_https_link)

    @model_validator(mode="before")
    @classmethod
    def _no_status(cls, data):
        return _reject_invoice_server_fields(data)

    lines: List[SalesInvoiceLineCreate] = Field(default_factory=list)


class SalesInvoiceUpdate(BaseModel):
    @model_validator(mode="before")
    @classmethod
    def _no_status(cls, data):
        return _reject_invoice_server_fields(data)

    customer_id: Optional[int] = None
    invoice_number: Optional[str] = None
    issue_date: Optional[str] = None
    due_date: Optional[str] = None
    currency: Optional[str] = Field(None, min_length=3, max_length=10)
    vat_rate: Optional[float] = Field(None, ge=0.0, le=100.0)
    withholding_tax_rate: Optional[float] = Field(None, ge=0.0, le=100.0)
    expected_bank_account_id: Optional[int] = None
    revenue_channel: Optional[str] = None
    notes: Optional[str] = None
    payment_link: Optional[str] = None
    lines: Optional[List[SalesInvoiceLineCreate]] = None

    check_link = field_validator("payment_link")(_https_link)


class SalesInvoiceResponse(SalesInvoiceBase):
    id: int
    status: str = "draft"  # draft|sent|partially_paid|paid|void; overdue is the is_overdue flag
    void_reason: Optional[str] = None
    voided_by: Optional[str] = None
    voided_at: Optional[datetime] = None
    subtotal: float
    tax_amount: float
    total: float
    amount_paid: float = 0.0  # received into accounts
    withheld_total: float = 0.0  # tax withheld by the customer on unreversed receipts (D-024)
    withholding_amount: float = 0.0  # expected withholding on the net subtotal
    expected_to_receive: float = 0.0  # total minus withholding
    balance: float = 0.0
    is_overdue: bool = False
    days_overdue: int = 0
    payment_status: str = "unpaid"  # unpaid | partially_paid | paid
    next_action: Optional[str] = None
    created_at: Optional[datetime] = None
    customer_name: Optional[str] = None
    customer_email: Optional[str] = None
    expected_bank_account_name: Optional[str] = None
    has_bank_discrepancy: bool = False
    attachment_count: int = 0
    has_scan: bool = False
    vat_obligation_notice: Optional[str] = None  # set by send/void when the VAT obligation could not follow (D-060)
    lines: List[SalesInvoiceLineResponse] = []
    contract: Optional[dict] = None  # the Contracts request behind it (contract_ref), only with the platform link on

    class Config:
        from_attributes = True


# ==========================================
# Bill Line Schemas (Accounts Payable)
# ==========================================
class BillLineBase(BaseModel):
    description: str = Field(..., min_length=1, max_length=255)
    quantity: float = Field(1.0, gt=0.0)
    unit_price: float = Field(0.0, ge=0.0)
    line_total: float = Field(0.0, ge=0.0)


class BillLineCreate(BillLineBase):
    pass


class BillLineResponse(BillLineBase):
    id: int
    bill_id: int

    class Config:
        from_attributes = True


# ==========================================
# Bill Schemas (Accounts Payable)
# ==========================================
class BillBase(BaseModel):
    # vendor, bill number and dates may be empty on a Draft; leaving Draft requires them (D-019)
    vendor_id: Optional[int] = Field(None, description="ID of the vendor")
    bill_number: Optional[str] = Field(None, min_length=1, max_length=50, description="The company's own bill ID, BILL-<YYYY>-<nnnn>. Assigned by the system when the bill leaves Draft; a client may send it to choose the trailing number")
    vendor_reference: Optional[str] = Field(None, min_length=1, max_length=50, description="The vendor's own invoice number, as printed on the vendor's document")
    category_id: Optional[int] = Field(None, description="ID of the governed transaction category")
    category: Optional[str] = Field("Operating Expense", max_length=100)
    issue_date: Optional[str] = Field(None, description="Date issued (YYYY-MM-DD)")
    due_date: Optional[str] = Field(None, description="Payment due date (YYYY-MM-DD)")
    currency: str = Field("EGP", min_length=3, max_length=10)
    tax_status: Optional[TaxStatus] = Field(None, description="taxable | non_taxable; empty takes the vendor's default. Needed to leave Draft")
    withholding_amount: Optional[float] = Field(0.0, ge=0.0, description="Tax withheld from the vendor payment, typed from the paper bill (0 = none); at most the bill total")
    notes: Optional[str] = None
    capture_source: Optional[str] = Field("manual", max_length=20)
    extraction_confidence: Optional[float] = None
    missing_fields: Optional[str] = None
    department: Optional[str] = Field(None, max_length=100)
    legal_entity: Optional[str] = Field(cd.DEFAULT_BILL_LEGAL_ENTITY, max_length=100)
    attachment_name: Optional[str] = None
    file_fingerprint: Optional[str] = None
    is_duplicate_override: Optional[bool] = False
    duplicate_override_reason: Optional[str] = None


# Fields the server owns. A client that sends any of them in a create/update is refused (422).
BILL_SERVER_OWNED_FIELDS = (
    "status",
    "approval_status",
    "approved_by",
    "approved_at",
    "approval_comment",
    "voucher_number",
    "requires_approval",
    "created_by",
    "amount_paid",
    "is_reviewed",
    "scheduled_payment_date",
    "vendor_to_confirm",
    "suggested_vendor_name",
)


class BillPaymentInput(BaseModel):
    """Shared input for every vendor-bill payment (Pay dialog and create-and-pay). No exchange rate:
    a bill is paid from an account in the bill's currency."""

    bank_account_id: int = Field(..., description="Source account (must be in the bill's currency)")
    payment_type_id: int = Field(..., description="Payment type: Cash payment (cash account) or Outgoing transfer / Cheque / Debit card (bank account)")
    amount: Optional[float] = Field(None, ge=0.01, description="Payment amount. If omitted on create-and-pay, defaults to the bill total.")
    payment_date: str = Field(..., description="Date payment was made (YYYY-MM-DD)")
    reference: Optional[str] = Field("", max_length=100, description="Optional payment reference")
    details: Optional[str] = Field(None, max_length=255, description="Ledger details; defaults to the vendor name")
    cheque_number: Optional[str] = Field(None, max_length=50, description="Required for a Cheque payment")


class BillPaymentInline(BillPaymentInput):
    """Inline payment on create-and-pay ("Already paid")."""


class BillPaymentCreate(BillPaymentInput):
    """Payment recorded from the Pay dialog."""

    amount: float = Field(..., gt=0.0, description="Payment amount")


def _reject_client_status(data):
    """Status and approval fields are set only by server actions (D-016, D-017); a client-supplied value is refused."""
    if isinstance(data, dict):
        sent = [k for k in BILL_SERVER_OWNED_FIELDS if k in data]
        if sent:
            raise ValueError(f"{', '.join(sent)} cannot be set by the client; set by the server through bill actions")
    return data


class BillCreate(BillBase):
    @model_validator(mode="before")
    @classmethod
    def _no_status(cls, data):
        return _reject_client_status(data)

    lines: List[BillLineCreate] = Field(default_factory=list)
    save_as_draft: bool = Field(False, description="Save as a Draft even when the user could approve (the screen's Save as draft)")
    is_paid_now: Optional[bool] = Field(False, description="Flag indicating bill is already paid upon creation")
    payment: Optional[BillPaymentInline] = Field(None, description="Inline payment details when is_paid_now is True")


class BillUpdate(BaseModel):
    @model_validator(mode="before")
    @classmethod
    def _no_status(cls, data):
        return _reject_client_status(data)

    vendor_id: Optional[int] = None
    bill_number: Optional[str] = Field(None, max_length=50)
    vendor_reference: Optional[str] = Field(None, max_length=50)
    category_id: Optional[int] = None
    category: Optional[str] = Field(None, max_length=100)
    issue_date: Optional[str] = None
    due_date: Optional[str] = None
    currency: Optional[str] = Field(None, min_length=3, max_length=10)
    tax_status: Optional[TaxStatus] = None
    withholding_amount: Optional[float] = Field(None, ge=0.0)
    notes: Optional[str] = None
    capture_source: Optional[str] = None
    extraction_confidence: Optional[float] = None
    missing_fields: Optional[str] = None
    department: Optional[str] = None
    legal_entity: Optional[str] = None
    attachment_name: Optional[str] = None
    file_fingerprint: Optional[str] = None
    is_duplicate_override: Optional[bool] = None
    duplicate_override_reason: Optional[str] = None
    lines: Optional[List[BillLineCreate]] = None


class BillResponse(BillBase):
    id: int
    # Read-only: set only by the upload handler, never accepted from clients (audit C-1)
    attachment_url: Optional[str] = None
    status: str
    is_overdue: bool = False
    is_reviewed: Optional[bool] = True
    created_by: Optional[str] = None
    requires_approval: Optional[bool] = False
    approval_status: Optional[str] = None  # pending | approved | rejected | auto
    approved_by: Optional[str] = None
    approved_at: Optional[datetime] = None
    approval_comment: Optional[str] = None
    voucher_number: Optional[str] = None  # YYNNNN paper number of the approval (D-063); none for overseas subscription bills
    scheduled_payment_date: Optional[str] = None
    amount_paid: float = 0.0
    vendor_to_confirm: bool = False
    suggested_vendor_name: Optional[str] = None
    allowed_actions: List[str] = []
    void_reason: Optional[str] = None
    voided_by: Optional[str] = None
    voided_at: Optional[datetime] = None
    subtotal: float
    tax_amount: float
    total: float
    net_payable: float = 0.0  # total minus withholding: the cash that settles the bill
    remaining_balance: float = 0.0
    created_at: Optional[datetime] = None
    vendor_name: Optional[str] = None
    category_name: Optional[str] = None
    lines: List[BillLineResponse] = []
    # Bills page (list and single read only; action responses leave them empty): where the bill sits and what it is.
    book: Optional[str] = None  # local | overseas
    book_source: Optional[str] = None  # paid | inferred | default
    paid_from_account_name: Optional[str] = None  # the paying account, or the vendor's last account when inferred
    is_subscription: bool = False
    subscription_name: Optional[str] = None
    import_batch_id: Optional[int] = None  # the bulk-import run that created the bill, if any

    class Config:
        from_attributes = True


# ── Bill Document Extraction (FUX-413) ──────────────────────────────────────

class BillExtractedLine(BaseModel):
    description: str = Field(..., description="Extracted line item description")
    quantity: float = Field(1.0, ge=0.0001, description="Extracted quantity")
    unit_price: float = Field(0.0, description="Extracted unit price")
    line_total: float = Field(0.0, description="Extracted line total")


class BillDocumentExtractionResponse(BaseModel):
    is_readable: bool = Field(True, description="False if scanned image with no text layer")
    unreadable_reason: Optional[str] = Field(None, description="Explanation when document is unreadable")
    extraction_confidence: float = Field(0.0, ge=0.0, le=1.0, description="Overall extraction confidence score (0-1)")
    field_confidence: Dict[str, float] = Field(default_factory=dict, description="Per-field confidence map")
    missing_fields: List[str] = Field(default_factory=list, description="Fields that could not be confidently extracted")
    vendor_id: Optional[int] = Field(None, description="Matched vendor ID if found in database")
    vendor_name: Optional[str] = Field(None, description="Extracted vendor name")
    vendor_reference: Optional[str] = Field(None, description="Extracted vendor invoice number")
    issue_date: Optional[str] = Field(None, description="Extracted issue date (YYYY-MM-DD)")
    due_date: Optional[str] = Field(None, description="Extracted due date (YYYY-MM-DD)")
    currency: Optional[str] = Field("USD", description="Extracted or default currency code")
    subtotal: Optional[float] = Field(None, description="Extracted subtotal before taxes")
    tax_amount: Optional[float] = Field(None, description="Extracted tax/VAT amount")
    total: Optional[float] = Field(None, description="Extracted total payable amount")
    lines: List[BillExtractedLine] = Field(default_factory=list, description="Extracted line items")
    file_fingerprint: Optional[str] = Field(None, description="SHA-256 fingerprint of the file")
    raw_text_snippet: Optional[str] = Field(None, description="First 500 chars of extracted text for debugging")


class BillCategoryQualityReportItem(BaseModel):
    id: int
    bill_number: Optional[str] = None
    vendor_reference: Optional[str] = None
    vendor_id: Optional[int] = None
    vendor_name: Optional[str] = None
    category_id: Optional[int] = None
    category_name: Optional[str] = None
    raw_category: Optional[str] = None
    issue_date: Optional[str] = None
    total: float
    status: str


class BillCategoryQualityReportResponse(BaseModel):
    total_bills: int
    matched_count: int
    unmatched_count: int
    unmatched_bills: List[BillCategoryQualityReportItem] = []


class BillApprovalRequest(BaseModel):
    decision: str = Field(..., description="approve | reject")
    comment: Optional[str] = Field(None, max_length=500, description="Optional comment, required on rejection")
    approver_limit: Optional[float] = Field(None, description="Optional maximum approval authority for the approver")


class BillUploadResult(BaseModel):
    filename: str
    bill: Optional["BillResponse"] = None
    error: Optional[str] = None
    duplicate_of: Optional[int] = None


class BillUploadResponse(BaseModel):
    results: List[BillUploadResult] = []


class BillVoidRequest(BaseModel):
    reason: Optional[str] = Field(None, max_length=500, description="Reason for voiding the bill")


class BillScheduleRequest(BaseModel):
    scheduled_payment_date: str = Field(..., description="Scheduled payment date (YYYY-MM-DD)")
    payment_method: Optional[str] = Field("bank_transfer")
    bank_account_id: Optional[int] = None
    notes: Optional[str] = None


class PaymentReversalRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500, description="Reason for reversing payment")


class BillDuplicateCheckRequest(BaseModel):
    vendor_id: Optional[int] = None
    vendor_reference: Optional[str] = None
    issue_date: Optional[str] = None
    total: Optional[float] = None
    file_fingerprint: Optional[str] = None
    exclude_id: Optional[int] = None


class BillDuplicateCandidate(BaseModel):
    id: int
    bill_number: Optional[str] = None
    vendor_reference: Optional[str] = None
    vendor_id: Optional[int] = None
    vendor_name: Optional[str] = None
    issue_date: Optional[str] = None
    total: float
    status: str
    matched_field: str
    matching_value: str


class BillDuplicateCheckResponse(BaseModel):
    candidates: List[BillDuplicateCandidate] = []


BillUploadResult.model_rebuild()


class BillQueueCountsResponse(BaseModel):
    draft: int = 0
    pending_approval: int = 0
    rejected: int = 0
    approved: int = 0
    scheduled: int = 0
    partially_paid: int = 0
    paid: int = 0
    void: int = 0
    overdue: int = 0
    all: int = 0
    attention: int = 0  # draft, pending approval, rejected, or overdue
    to_pay: int = 0  # approved, scheduled, partially paid


class BillMoney(BaseModel):
    currency: str
    amount: float


class BillSummaryBucket(BaseModel):
    count: int = 0
    totals: List[BillMoney] = []  # one line per currency, never added together


class BillSummaryResponse(BaseModel):
    book: str  # local | overseas | consolidated
    to_pay: BillSummaryBucket
    overdue: BillSummaryBucket
    paid_this_month: BillSummaryBucket
    awaiting_approval: int = 0


# ==========================================
# Payment Schemas (incoming for invoices, outgoing for bills)
# ==========================================
class PaymentBase(BaseModel):
    direction: str = Field(..., description="incoming|outgoing")
    amount: float = Field(..., gt=0.0)
    currency: str = Field("USD", min_length=3, max_length=10)
    payment_date: str = Field(..., description="Payment date (YYYY-MM-DD)")
    bank_account_id: int = Field(..., description="Bank account that received/sent payment")
    method: str = Field("bank_transfer", description="bank_transfer|cash|card|other")
    reference: Optional[str] = Field("", max_length=100)


class PaymentCreate(PaymentBase):
    related_invoice_id: Optional[int] = None
    related_bill_id: Optional[int] = None
    payment_type_id: Optional[int] = Field(None, description="Incoming payment type for an invoice receipt (defaults by account kind)")
    withheld_amount: float = Field(0.0, ge=0.0, description="Tax the customer withheld on this receipt; settles the invoice without a bank movement (D-024)")
    paid_by: Optional[str] = Field(None, description="bank_transfer or stripe_link (receipts into a bank account)")
    stripe_fee: Optional[float] = Field(None, ge=0.0, description="Fee Stripe kept from a stripe_link receipt; posted as a separate bank fee out of the same account")


class PaymentResponse(PaymentBase):
    id: int
    withheld_amount: float = 0.0
    related_invoice_id: Optional[int] = None
    related_bill_id: Optional[int] = None
    created_at: Optional[datetime] = None
    bank_account_name: Optional[str] = None
    account_discrepancy: bool = False
    expected_bank_account_id: Optional[int] = None
    expected_bank_account_name: Optional[str] = None
    is_reversed: bool = False
    reversed_at: Optional[datetime] = None
    reversed_by: Optional[str] = None
    reversal_reason: Optional[str] = None
    reversal_date: Optional[str] = None   # the date the reversing ledger row carries (INV-REFUND-1); null for bill payments
    reversal_kind: Optional[str] = None   # refund / correction; null for bill payments
    paid_by: Optional[str] = None   # bank_transfer / stripe_link; null when not recorded
    stripe_fee: Optional[float] = None   # the bank fee posted with a stripe_link receipt

    class Config:
        from_attributes = True


# ==========================================
# Account Transfer Schemas (Phase 3)
# ==========================================
class AccountTransferBase(BaseModel):
    date: str = Field(..., description="Transfer date (YYYY-MM-DD)")
    from_amount: float = Field(..., gt=0.0, description="Amount debited from source account")
    from_currency: str = Field("USD", min_length=3, max_length=10)
    to_amount: Optional[float] = Field(None, gt=0.0, description="Amount credited to target account")
    to_currency: Optional[str] = Field(None, min_length=3, max_length=10)
    fx_rate: Optional[float] = Field(None, gt=0.0, description="Exchange rate if currencies differ")
    transfer_type: str = Field("internal", description="same_bank_fx | internal | external_linked")
    exchange_reference: Optional[str] = Field(None, max_length=100, description="Exchange/transaction reference")
    confirmed_leg: str = Field("both", description="both | from_only | to_only")
    settlement_status: Optional[str] = Field(None, description="settled | in_transit | awaiting_match")
    fee: Optional[float] = Field(0.0, description="Transfer or wire fee")
    expected_date: Optional[str] = Field(None, description="Expected settlement date (YYYY-MM-DD)")
    note: Optional[str] = Field("", description="Transfer notes or memo")


class AccountTransferCreate(AccountTransferBase):
    from_account_id: Optional[int] = Field(None, description="Source bank account ID")
    to_account_id: Optional[int] = Field(None, description="Destination bank account ID")


class AccountTransferResponse(AccountTransferBase):
    id: int
    from_account_id: Optional[int] = None
    to_account_id: Optional[int] = None
    from_account_name: Optional[str] = None
    to_account_name: Optional[str] = None
    settlement_status: str = "settled"
    fee: Optional[float] = 0.0
    expected_date: Optional[str] = None
    created_at: Optional[datetime] = None
    created_by: Optional[str] = None
    outflow_transaction_id: Optional[int] = None
    inflow_transaction_id: Optional[int] = None
    voided_at: Optional[datetime] = None
    voided_by: Optional[str] = None
    void_reason: Optional[str] = None

    class Config:
        from_attributes = True


class TransferVoidRequest(BaseModel):
    reason: str = Field(..., min_length=5, max_length=500, description="Why the transfer is voided (kept on the record)")


class TransferMatchRequest(BaseModel):
    target_account_id: int = Field(..., description="Destination account ID receiving the in-transit transfer")
    received_amount: Optional[float] = Field(None, gt=0.0, description="Amount credited (defaults to transfer to_amount)")
    settled_date: Optional[str] = Field(None, description="Date funds cleared/settled (YYYY-MM-DD)")
    note: Optional[str] = Field(None, description="Settlement note")


class TransferPreviewRequest(BaseModel):
    transfer_type: str = Field("internal", description="same_bank_fx | internal | external_linked")
    from_account_id: Optional[int] = None
    to_account_id: Optional[int] = None
    from_amount: float = Field(..., gt=0.0)
    to_amount: Optional[float] = None
    fx_rate: Optional[float] = None
    fee: Optional[float] = 0.0
    date: Optional[str] = None
    confirmed_leg: str = "both"
    settlement_status: Optional[str] = None


class TransferPreviewResponse(BaseModel):
    from_account_name: Optional[str] = None
    from_currency: str = "USD"
    from_current_balance: float = 0.0
    from_projected_balance: float = 0.0
    to_account_name: Optional[str] = None
    to_currency: Optional[str] = None
    to_current_balance: Optional[float] = None
    to_projected_balance: Optional[float] = None
    explicit_fx_direction: Optional[str] = None
    implied_rate: Optional[float] = None
    settlement_status: str = "settled"
    is_valid: bool = True
    validation_error: Optional[str] = None
    plain_description: str = ""
    journal_preview: List[dict] = []


# ==========================================
# Cheque Schemas (Phase 5)
# ==========================================
class ChequeBase(BaseModel):
    cheque_number: str = Field(..., min_length=1, max_length=50, description="Cheque serial number")
    issue_date: str = Field(..., description="Issue date (YYYY-MM-DD)")
    amount: float = Field(..., gt=0.0, description="Cheque face amount")
    currency: str = Field("USD", min_length=3, max_length=10, description="Currency")
    payee: str = Field(..., min_length=1, max_length=255, description="Payee / Beneficiary")
    purpose_type: str = Field("other", description="vendor_payment | cash_withdrawal | other")
    destination_cash_account_id: Optional[int] = Field(None, description="Required for cash_withdrawal")
    linked_bill_id: Optional[int] = Field(None, description="Optional vendor bill to pay")
    posting_policy: str = Field("at_issue", description="at_issue | at_clearing")
    signer_name: Optional[str] = Field(None, description="Authorized cheque signer")
    authorized_by: Optional[str] = Field(None, description="Approver / authorizing officer")
    notes: Optional[str] = Field("", description="Memo or internal notes")


class ChequeCreate(ChequeBase):
    account_id: int = Field(..., description="Bank account from which cheque is drawn")
    fiscal_year: Optional[int] = Field(None, description="Fiscal year (defaults to issue year)")
    status: Optional[str] = Field("issued", description="draft | issued")


class ChequeStatusUpdate(BaseModel):
    status: str = Field(..., description="draft | issued | outstanding | cleared | bounced | stopped | voided | replaced")
    clear_date: Optional[str] = Field(None, description="Date cleared (YYYY-MM-DD)")
    reason: Optional[str] = Field(None, description="Reason required for exceptions (bounced, stopped, voided, replaced)")
    evidence: Optional[str] = Field(None, description="Evidence or bank notice reference")


class ChequeReplaceRequest(BaseModel):
    new_cheque_number: str = Field(..., min_length=1, max_length=50, description="New replacement cheque serial number")
    new_issue_date: str = Field(..., description="Issue date for replacement cheque (YYYY-MM-DD)")
    reason: str = Field(..., min_length=1, description="Mandatory reason for replacement")
    evidence: Optional[str] = Field(None, description="Evidence, slip ref, or memo")
    signer_name: Optional[str] = Field(None, description="Authorized cheque signer")
    notes: Optional[str] = Field(None, description="Internal notes for replacement cheque")


class ChequeResponse(ChequeBase):
    # Entry requires a payee; an imported cheque may have it blank (D-033), and must still be readable
    payee: str = Field("", max_length=255, description="Payee / Beneficiary (may be blank on an imported draft)")
    id: int
    account_id: int
    account_name: Optional[str] = None
    destination_cash_account_name: Optional[str] = None
    status: str
    posting_policy: str = "at_issue"
    signer_name: Optional[str] = None
    authorized_by: Optional[str] = None
    attachment_count: int = 0
    has_scan: bool = False
    exception_reason: Optional[str] = None
    exception_evidence: Optional[str] = None
    replacement_cheque_id: Optional[int] = None
    replaced_cheque_id: Optional[int] = None
    is_stale: bool = False
    stale_warning: Optional[str] = None
    clear_date: Optional[str] = None
    fiscal_year: int
    linked_transaction_id: Optional[int] = None
    linked_cash_transaction_id: Optional[int] = None
    created_at: Optional[datetime] = None
    created_by: Optional[str] = None
    import_batch_id: Optional[int] = None  # the bulk-import run that created the cheque, if any

    class Config:
        from_attributes = True


# ==========================================
# Subscription & Attachment Schemas (Phase 6)
# ==========================================
class InvoiceAttachmentResponse(BaseModel):
    """Sales invoice scan metadata (D-033, I4). Never exposes the storage path."""
    id: int
    invoice_id: int
    file_name: str
    file_size: int = 0
    mime_type: str = "application/octet-stream"
    uploaded_at: Optional[datetime] = None
    uploaded_by: Optional[str] = None


class ChequeAttachmentResponse(BaseModel):
    """Cheque scan metadata. Never exposes the storage path (AGENTS.md non-negotiables)."""
    id: int
    cheque_id: int
    file_name: str
    file_size: int = 0
    mime_type: str = "application/octet-stream"
    uploaded_at: Optional[datetime] = None
    uploaded_by: Optional[str] = None

    class Config:
        from_attributes = True


class NextChequeNumberResponse(BaseModel):
    account_id: int
    next_cheque_number: Optional[str] = None
    last_cheque_number: Optional[str] = None


class FinanceAttachmentResponse(BaseModel):
    id: int
    subscription_charge_id: Optional[int] = None
    statement_import_id: Optional[int] = None
    ledger_transaction_id: Optional[int] = None
    file_name: str
    file_size: int = 0
    mime_type: str = "application/octet-stream"
    storage_ref: str
    uploaded_at: Optional[datetime] = None
    uploaded_by: Optional[str] = None

    class Config:
        from_attributes = True


class SubscriptionBase(BaseModel):
    vendor_id: int = Field(..., description="ID of the vendor providing the service")
    name: str = Field(..., min_length=1, max_length=255, description="Service name / subscription")
    amount: float = Field(..., ge=0.0, description="Base recurring amount or estimated usage")
    currency: str = Field("USD", min_length=3, max_length=10, description="Currency")
    billing_cycle: str = Field("monthly", description="monthly | quarterly | yearly")
    next_renewal_date: str = Field(..., description="Next renewal / billing date (YYYY-MM-DD)")
    contract_start_date: Optional[str] = Field(None, description="Contract start date (YYYY-MM-DD)")
    contract_end_date: Optional[str] = Field(None, description="Contract end date (YYYY-MM-DD)")
    notice_period_days: Optional[int] = Field(30, ge=0, description="Notice period for renewal/cancellation in days")
    owner: Optional[str] = Field(None, max_length=255, description="Owner / DRI for this tool or contract")
    department: Optional[str] = Field(None, max_length=100, description="Department (Engineering, Operations, etc.)")
    payment_method: Optional[str] = Field("card", description="Payment method: card | bank_transfer | other")
    payment_account_id: Optional[int] = Field(None, description="Linked bank/card account for charges")
    seats_count: Optional[int] = Field(None, ge=0, description="Allocated user seats / licenses count")
    auto_generate_bill: bool = Field(False, description="Whether to auto-generate vendor bills on renewal")
    is_active: bool = Field(True, description="Whether subscription is currently active")
    billing_email: Optional[str] = Field(None, max_length=255, description="Where the vendor sends invoices and receipts (reference only; nothing is sent)")
    proof_source: str = Field("none", description="Where proof of payment comes from: email_inbox | vendor_portal | bank_only | none")
    proof_expected: bool = Field(True, description="Whether a proof of payment is expected for each charge")


class SubscriptionCreate(SubscriptionBase):
    pass


class SubscriptionUpdate(BaseModel):
    vendor_id: Optional[int] = None
    name: Optional[str] = None
    amount: Optional[float] = None
    currency: Optional[str] = None
    billing_cycle: Optional[str] = None
    next_renewal_date: Optional[str] = None
    contract_start_date: Optional[str] = None
    contract_end_date: Optional[str] = None
    notice_period_days: Optional[int] = None
    owner: Optional[str] = None
    department: Optional[str] = None
    payment_method: Optional[str] = None
    payment_account_id: Optional[int] = None
    seats_count: Optional[int] = None
    auto_generate_bill: Optional[bool] = None
    is_active: Optional[bool] = None
    billing_email: Optional[str] = None
    proof_source: Optional[str] = None
    proof_expected: Optional[bool] = None


class SubscriptionResponse(SubscriptionBase):
    id: int
    payment_account_name: Optional[str] = None
    book_code: Optional[str] = None  # the book of the paying account; no account = the default book
    expected_charges_count: int = 0
    proofs_missing_count: int = 0
    vendor_name: Optional[str] = None
    monthly_equivalent_amount: float = 0.0
    notice_deadline_date: Optional[str] = None
    is_renewal_imminent: bool = False
    created_at: Optional[datetime] = None
    charges_count: int = 0
    last_charge_date: Optional[str] = None
    last_charge_amount: Optional[float] = None

    class Config:
        from_attributes = True


class SubscriptionChargeBase(BaseModel):
    subscription_id: int = Field(..., description="ID of subscription being charged")
    billing_date: str = Field(..., description="Date of charge (YYYY-MM-DD)")
    amount: float = Field(..., gt=0.0, description="Actual amount charged")
    currency: str = Field("USD", min_length=3, max_length=10, description="Currency")
    create_bill: bool = Field(False, description="Whether to also create a matched vendor bill")
    variance_reason: Optional[str] = Field(None, description="Explanation if charged amount differs from base expected rate")
    note: Optional[str] = Field("", description="Usage notes or invoice memo")


class SubscriptionChargeCreate(SubscriptionChargeBase):
    create_bill: Optional[bool] = Field(None, description="Whether to also create a vendor bill; omitted = the subscription's auto_generate_bill")
    bank_account_id: Optional[int] = Field(None, description="Optional bank account to record payment outflow")
    expected_charge_id: Optional[int] = Field(None, description="The open expected charge this one settles, when its billing date differs")
    settle_expected: Optional[bool] = Field(None, description="False = an extra charge: no expected charge is settled, not even one of the same date")
    ledger_transaction_id: Optional[int] = Field(None, description="A payment already recorded that paid this charge; nothing more is recorded")
    confirm_duplicate: bool = Field(False, description="Record the payment even though the account already holds one that looks the same")


class SubscriptionChargeSettle(BaseModel):
    mode: str = Field(..., description="link_ledger | already_paid_bill")
    ledger_transaction_id: Optional[int] = Field(None, description="Existing outflow to link (mode link_ledger)")
    bank_account_id: Optional[int] = Field(None, description="Paying account for the Already paid bill; defaults to the subscription's account")
    payment_type_id: Optional[int] = None
    payment_date: Optional[str] = Field(None, description="Payment date (YYYY-MM-DD); defaults to the billing date")
    amount: Optional[float] = Field(None, gt=0.0, description="Actual amount charged; defaults to the expected amount")
    variance_reason: Optional[str] = Field(None, max_length=255)
    confirm_duplicate: bool = Field(False, description="Record the payment even though the account already holds one that looks the same")


class SubscriptionNextSettle(SubscriptionChargeSettle):
    billing_date: str = Field(..., description="The next renewal date being paid early (YYYY-MM-DD)")


class SubscriptionChargeSkip(BaseModel):
    reason: str = Field(..., min_length=1, max_length=255)


class SubscriptionChargeProof(BaseModel):
    proof_status: str = Field(..., description="attached | pending | unavailable")
    proof_note: Optional[str] = Field(None, description="Required when the proof is unavailable")


class GenerateChargesResult(BaseModel):
    created: int = 0
    subscriptions_checked: int = 0


class SubscriptionChargeResponse(SubscriptionChargeBase):
    id: int
    status: str = "settled"
    expected_amount: Optional[float] = None
    proof_status: str = "pending"
    proof_note: Optional[str] = None
    proof_expected: bool = False
    proof_source: Optional[str] = None
    settled_at: Optional[datetime] = None
    skipped_reason: Optional[str] = None
    payment_account_id: Optional[int] = None
    payment_account_name: Optional[str] = None
    book_code: Optional[str] = None
    subscription_name: Optional[str] = None
    vendor_name: Optional[str] = None
    linked_transaction_id: Optional[int] = None
    linked_bill_id: Optional[int] = None
    variance_amount: float = 0.0
    variance_reason: Optional[str] = None
    created_at: Optional[datetime] = None
    created_by: Optional[str] = None
    attachments: List[FinanceAttachmentResponse] = []

    class Config:
        from_attributes = True


# ==========================================
# Bank Statement Import & Reconciliation Schemas (Phase 7)
# ==========================================
class CSVColumnMapping(BaseModel):
    date_col: Optional[str] = None
    description_col: Optional[str] = None
    debit_col: Optional[str] = None
    credit_col: Optional[str] = None
    amount_col: Optional[str] = None
    reference_col: Optional[str] = None


class StatementMappingTemplateBase(BaseModel):
    template_name: str = Field(..., min_length=1, max_length=100, description="Unique template identifier")
    bank_name: Optional[str] = None
    account_id: Optional[int] = None
    date_col: Optional[str] = None
    description_col: Optional[str] = None
    debit_col: Optional[str] = None
    credit_col: Optional[str] = None
    amount_col: Optional[str] = None
    reference_col: Optional[str] = None
    date_format: Optional[str] = "auto"
    decimal_separator: Optional[str] = "."
    encoding: Optional[str] = "utf-8"


class StatementMappingTemplateCreate(StatementMappingTemplateBase):
    pass


class StatementMappingTemplateResponse(StatementMappingTemplateBase):
    id: int
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class StatementValidationErrorItem(BaseModel):
    row_index: int
    column: str
    value: Optional[str] = ""
    message: str
    correction_path: Optional[str] = ""


class StatementLinePreviewItem(BaseModel):
    row_index: int
    raw_date: str
    raw_amount: float
    direction: str  # in | out
    raw_description: str
    raw_reference: Optional[str] = ""
    line_fingerprint: str
    is_duplicate: bool = False
    is_valid: bool = True
    error_message: Optional[str] = None


class StatementValidationSummary(BaseModel):
    total_rows: int = 0
    valid_count: int = 0
    error_count: int = 0
    warning_count: int = 0
    duplicate_lines_count: int = 0
    opening_balance: Optional[float] = None
    closing_balance: Optional[float] = None
    total_debit: float = 0.0
    total_credit: float = 0.0
    calculated_net: float = 0.0
    expected_closing_balance: Optional[float] = None
    balance_delta: Optional[float] = None
    balance_matches: bool = False


class StatementPreviewResponse(BaseModel):
    file_fingerprint: str
    duplicate_file_detected: bool = False
    duplicate_import_id: Optional[int] = None
    detected_format: str  # csv | pdf
    detected_headers: List[str] = []
    suggested_mapping: Optional[CSVColumnMapping] = None
    preview_rows: List[StatementLinePreviewItem] = []
    validation_summary: StatementValidationSummary
    errors: List[StatementValidationErrorItem] = []
    is_review_required: bool = False  # Always true for PDF imports


class StatementImportBase(BaseModel):
    account_id: int = Field(..., description="Target bank account ID")
    period_month: str = Field(..., description="Statement period month (YYYY-MM)")
    file_type: str = Field("csv", description="csv | pdf")


class StatementImportCreate(StatementImportBase):
    opening_balance: Optional[float] = None
    closing_balance: Optional[float] = None
    encoding: Optional[str] = "utf-8"
    date_format: Optional[str] = "auto"
    decimal_separator: Optional[str] = "."
    allow_duplicate: bool = False
    review_state: Optional[str] = "needs_review"


class StatementImportResponse(StatementImportBase):
    id: int
    account_name: Optional[str] = None
    status: str
    uploaded_file_ref: str
    file_fingerprint: Optional[str] = None
    opening_balance: Optional[float] = None
    closing_balance: Optional[float] = None
    encoding: Optional[str] = "utf-8"
    date_format: Optional[str] = "auto"
    decimal_separator: Optional[str] = "."
    review_state: Optional[str] = "needs_review"
    total_lines_count: int = 0
    matched_lines_count: int = 0
    reconciled_at: Optional[datetime] = None
    reconciled_by: Optional[str] = None
    closed_at: Optional[datetime] = None
    closed_by: Optional[str] = None
    closing_notes: Optional[str] = None
    reopened_at: Optional[datetime] = None
    reopened_by: Optional[str] = None
    reopen_reason: Optional[str] = None
    is_exception_override: bool = False
    exception_override_reason: Optional[str] = None
    created_at: Optional[datetime] = None
    created_by: Optional[str] = None
    attachments: List[FinanceAttachmentResponse] = []

    class Config:
        from_attributes = True


class SuggestedMatch(BaseModel):
    transaction_id: Optional[int] = None
    cheque_id: Optional[int] = None
    match_type: str = "probable_transaction"  # exact_transaction | probable_transaction | cheque
    score: float = 0.0
    date: str
    amount: float
    direction: str
    description: str
    reference: Optional[str] = ""
    reason: str = ""


class StatementLineBase(BaseModel):
    import_id: int
    raw_date: str
    raw_amount: float
    direction: str
    raw_description: str
    raw_reference: Optional[str] = ""
    status: str = "unmatched"
    notes: Optional[str] = ""


class StatementLineSplitPortion(BaseModel):
    amount: float = Field(..., gt=0.0, description="Portion amount")
    description: Optional[str] = Field(None, description="Description for split portion")
    reference: Optional[str] = Field(None, description="Reference for split portion")
    category_id: Optional[int] = None
    payment_type_id: Optional[int] = None
    matched_transaction_id: Optional[int] = None
    matched_cheque_id: Optional[int] = None


class StatementLineResponse(StatementLineBase):
    id: int
    matched_transaction_id: Optional[int] = None
    matched_cheque_id: Optional[int] = None
    applied_rule_id: Optional[int] = None
    is_auto_applied: bool = False
    parent_line_id: Optional[int] = None
    created_at: Optional[datetime] = None
    suggested_matches: List[SuggestedMatch] = []
    child_lines: List["StatementLineResponse"] = []

    class Config:
        from_attributes = True


class StatementLineResolveRequest(BaseModel):
    action: str = Field(..., description="match | create | ignore | split")
    matched_transaction_id: Optional[int] = Field(None, description="Existing ledger transaction ID to link")
    matched_cheque_id: Optional[int] = Field(None, description="Existing cheque ID to link & auto-clear")
    # Fields required when action == 'create'
    category_id: Optional[int] = Field(None, description="Category ID when auto-creating transaction")
    payment_type_id: Optional[int] = Field(None, description="Payment Type ID when auto-creating transaction")
    description: Optional[str] = Field(None, description="Custom description for created transaction")
    reference: Optional[str] = Field(None, description="Reference for created transaction")
    notes: Optional[str] = Field(None, description="Resolution notes (mandatory for ignore)")
    # Fields required when action == 'split'
    splits: Optional[List[StatementLineSplitPortion]] = Field(None, description="Child line portions for split")


class ReconciliationWorkspaceSummary(BaseModel):
    statement_id: int
    account_id: int
    account_name: str
    currency: str
    period_month: str
    statement_opening_balance: Optional[float] = None
    statement_closing_balance: Optional[float] = None
    book_balance: float = 0.0
    difference: Optional[float] = None
    total_lines_count: int = 0
    resolved_lines_count: int = 0
    unmatched_lines_count: int = 0
    resolved_amount: float = 0.0
    unresolved_amount: float = 0.0
    status: str = "needs_review"


# ==========================================
# Entity Detail & Activity Timeline (Story 1.3)
# ==========================================
class TimelineEvent(BaseModel):
    id: str
    timestamp: str
    event: str
    plain_text: str
    actor: str = ""
    state_transition: Optional[Dict[str, Optional[str]]] = None
    before_after: Optional[Dict[str, Any]] = None
    linked_record: Optional[Dict[str, Any]] = None
    notes: Optional[str] = ""


class EntitySummaryAttribute(BaseModel):
    label: str
    value: str


class EntitySummary(BaseModel):
    reference: Optional[str] = ""
    counterparty: Optional[str] = ""
    amount: Optional[float] = None
    currency: Optional[str] = None
    date: Optional[str] = None
    due_date: Optional[str] = None
    status: Optional[str] = None
    notes: Optional[str] = ""
    sensitive_masked: bool = False
    attributes: List[EntitySummaryAttribute] = []


class RelatedRecordItem(BaseModel):
    entity_type: str
    entity_id: int
    title: str
    badge: Optional[str] = ""
    amount: Optional[float] = None
    currency: Optional[str] = None
    date: Optional[str] = None
    # Invoice receipts only (INV-REFUND-1): whether the receipt was reversed, as of when, and why
    is_reversed: bool = False
    reversal_date: Optional[str] = None
    reversal_kind: Optional[str] = None
    reversal_reason: Optional[str] = None


class EntityActivityResponse(BaseModel):
    entity_type: str
    entity_id: int
    title: str
    status: str
    summary: EntitySummary
    related_records: List[RelatedRecordItem] = []
    attachments: List[FinanceAttachmentResponse] = []
    timeline: List[TimelineEvent] = []


# ==========================================
# Needs-Attention Queue Schemas (Story 2.2)
# ==========================================
class AttentionItem(BaseModel):
    id: str = Field(..., description="Unique item identifier, e.g. rec-inv-12")
    deduplication_key: str = Field(..., description="Deterministic key e.g. invoice:12:overdue")
    type: str = Field(..., description="overdue_receivable | bill_due | pending_approval | unreconciled_statement | negative_cash | bounced_cheque")
    severity: str = Field(..., description="urgent | warning | info")
    severity_label: str = Field(..., description="User-friendly text label: Urgent | Warning | Info")
    title: str = Field(..., description="Short title describing the exception")
    description: str = Field(..., description="Human-readable explanation of required action")
    counterparty: Optional[str] = Field(None, description="Customer name, vendor name, or institution")
    amount: Optional[float] = Field(None, description="Outstanding or impacted monetary amount")
    currency: Optional[str] = Field(None, description="Currency code, e.g. USD, EGP")
    due_date: Optional[str] = Field(None, description="Due date YYYY-MM-DD or relevant event date")
    due_state: str = Field(..., description="overdue | due_today | due_soon | immediate | pending_review | needs_reconciliation | bounced")
    due_state_label: str = Field(..., description="Accessible text, e.g. 'Overdue by 12 days', 'Due today', 'Action Required'")
    owner: Optional[str] = Field(None, description="Assignee or responsible contact")
    target_route: str = Field(..., description="UI navigation route e.g. a-finance-invoices")
    target_id: Optional[int] = Field(None, description="ID of primary record")
    target_filter: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Filter parameters for deep linking")
    permission: str = Field(..., description="Required RBAC permission to view this item")
    priority_score: int = Field(0, description="Computed priority score for deterministic sorting")
    can_resolve: bool = Field(True, description="Whether operator can open/resolve this item")
    can_mark_reviewed: bool = Field(True, description="Whether operator can mark as reviewed")
    is_reviewed: bool = Field(False, description="Whether item has been marked reviewed")
    created_at: Optional[str] = Field(None, description="Timestamp when entity was created")


class AttentionQueueResponse(BaseModel):
    total_count: int
    urgent_count: int
    warning_count: int
    info_count: int
    total_amount_by_currency: Dict[str, float]
    items: List[AttentionItem]
    generated_at: str


class AttentionReviewRequest(BaseModel):
    status: str = Field("reviewed", pattern="^(reviewed|resolved|dismissed)$")
    notes: Optional[str] = Field("", max_length=500)


# ==========================================
# Cash Position & Forecast Schemas (Story 2.3)
# ==========================================
class CashPositionAccount(BaseModel):
    account_id: int
    account_name: str
    bank_name: Optional[str] = None
    account_type: str = "bank"
    currency: str = "USD"
    book_balance: float = Field(0.0, description="Book balance per financial ledger")
    available_balance: float = Field(0.0, description="Available balance factoring uncleared cheques/pending legs")
    reconciled_balance: Optional[float] = Field(None, description="Matched balance per reconciled bank statements")
    uncleared_cheques_amount: float = Field(0.0, description="Total issued uncleared cheques")
    pending_transfers_amount: float = Field(0.0, description="Pending outgoing transfers")
    is_active: bool = True


class HorizonProjection(BaseModel):
    period_label: str
    days: int
    confirmed_inflows: float = 0.0
    expected_inflows: float = 0.0
    total_inflows: float = 0.0
    confirmed_outflows: float = 0.0
    expected_outflows: float = 0.0
    total_outflows: float = 0.0
    net_cash_flow: float = 0.0
    projected_ending_cash: float = 0.0
    confidence: str = Field("high", description="high | medium | low")


class ForecastObligationItem(BaseModel):
    id: str
    entity_type: str = Field(..., description="invoice | bill | subscription | payroll | transfer")
    entity_id: int
    reference: str
    counterparty: str
    type: str = Field(..., description="inflow | outflow")
    amount: float
    currency: str
    due_date: str
    status: str = Field("confirmed", description="confirmed | expected")
    certainty: str = Field("contractual", description="contractual | estimated | overdue")
    target_route: str
    notes: Optional[str] = ""


class CashForecastResponse(BaseModel):
    as_of_date: str
    currency: str
    accounts: List[CashPositionAccount]
    current_cash_by_currency: Dict[str, float]
    total_current_cash: float
    horizons: Dict[str, HorizonProjection]
    material_obligations: List[ForecastObligationItem]
    assumptions: List[str]
    fx_warnings: List[str]
    generated_at: str


# =========================================================================
# Story 6.3: Reconciliation Rules Schemas
# =========================================================================

class ReconciliationRuleBase(BaseModel):
    name: str = Field(..., max_length=100)
    description: Optional[str] = ""
    priority: int = Field(10, ge=1, le=100, description="Rule evaluation priority (1 = highest)")
    is_active: bool = True
    mode: str = Field("suggestion", description="suggestion | auto_apply")
    account_id: Optional[int] = Field(None, description="Optional bank account scope (null = global)")
    
    # Conditions
    description_pattern: Optional[str] = Field(None, description="Substring or regex pattern for line description")
    direction: Optional[str] = Field(None, description="in | out")
    min_amount: Optional[float] = Field(None, ge=0.0)
    max_amount: Optional[float] = Field(None, ge=0.0)
    counterparty: Optional[str] = None
    
    # Actions
    action: str = Field("suggest_category", description="suggest_category | auto_create | auto_ignore")
    target_category: Optional[str] = None
    target_vendor_id: Optional[int] = None
    payment_method: Optional[str] = "bank_transfer"
    audit_reason: Optional[str] = None


class ReconciliationRuleCreate(ReconciliationRuleBase):
    creator: Optional[str] = None
    is_approved: Optional[bool] = False
    approved_by: Optional[str] = None


class ReconciliationRuleUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    priority: Optional[int] = None
    is_active: Optional[bool] = None
    mode: Optional[str] = None
    account_id: Optional[int] = None
    description_pattern: Optional[str] = None
    direction: Optional[str] = None
    min_amount: Optional[float] = None
    max_amount: Optional[float] = None
    counterparty: Optional[str] = None
    action: Optional[str] = None
    target_category: Optional[str] = None
    target_vendor_id: Optional[int] = None
    payment_method: Optional[str] = None
    audit_reason: Optional[str] = None
    is_approved: Optional[bool] = None
    approved_by: Optional[str] = None


class ReconciliationRuleResponse(ReconciliationRuleBase):
    id: int
    creator: Optional[str] = None
    approved_by: Optional[str] = None
    is_approved: bool = False
    last_used_at: Optional[datetime] = None
    times_applied: int = 0
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class RuleMatchConflict(BaseModel):
    winning_rule_id: int
    winning_rule_name: str
    conflicting_rule_id: int
    conflicting_rule_name: str
    line_id: int
    conflict_reason: str


class ReconciliationRulePreviewRequest(BaseModel):
    rule: ReconciliationRuleCreate
    statement_id: Optional[int] = None
    account_id: Optional[int] = None


class ReconciliationRulePreviewResponse(BaseModel):
    matched_lines_count: int
    sample_matched_lines: List[StatementLineResponse] = []
    conflicts: List[RuleMatchConflict] = []
    mode: str
    is_approved: bool
    summary: str


class StatementApplyRulesResponse(BaseModel):
    statement_id: int
    evaluated_lines_count: int
    suggestions_count: int
    auto_applied_count: int
    conflicts: List[RuleMatchConflict] = []
    updated_lines: List[StatementLineResponse] = []


# =========================================================================
# Story 6.4: Period Close, Reopen & Completion Report Schemas
# =========================================================================

class ReconciliationCloseRequest(BaseModel):
    closing_notes: Optional[str] = Field(None, description="Optional reconciliation closing comments")
    is_exception_override: bool = Field(False, description="Authorize exception override for non-zero difference")
    exception_override_reason: Optional[str] = Field(None, description="Documented justification for closing with variance")


class ReconciliationReopenRequest(BaseModel):
    reopen_reason: str = Field(..., min_length=5, description="Documented reason explaining why period is being reopened")


class ReconciliationCompletionReport(BaseModel):
    statement_id: int
    account_id: int
    account_name: str
    period_month: str
    currency: str
    status: str
    opening_balance: float
    closing_balance: float
    book_balance: float
    balance_difference: float
    is_balanced: bool
    total_lines_count: int
    matched_lines_count: int
    matched_lines_amount: float
    created_entries_count: int
    created_entries_amount: float
    ignored_lines_count: int
    ignored_lines_amount: float
    ignored_lines_details: List[Dict[str, Any]] = []
    split_lines_count: int = 0
    uncleared_ledger_transactions_count: int = 0
    uncleared_ledger_transactions_amount: float = 0.0
    uncleared_cheques_count: int = 0
    uncleared_cheques_amount: float = 0.0
    closed_at: Optional[datetime] = None
    closed_by: Optional[str] = None
    reopened_at: Optional[datetime] = None
    reopened_by: Optional[str] = None
    reopen_reason: Optional[str] = None
    is_exception_override: bool = False
    exception_override_reason: Optional[str] = None
    generated_at: str


# =========================================================================
# Story 7.1: Standard Report Library, Shell & Drill-Down Schemas
# =========================================================================

class ReportMetadataResponse(BaseModel):
    key: str
    title: str
    category: str
    business_question: str
    description: str
    icon: str
    supported_basis: List[str] = ["cash"]
    supported_formats: List[str] = ["json", "xlsx"]
    required_permission: str = "finance.report.read"
    badge: Optional[str] = "Standard"


class ReportLibraryResponse(BaseModel):
    categories: List[str]
    reports: List[ReportMetadataResponse]


class SavedReportViewCreate(BaseModel):
    report_key: str = Field(..., description="Unique key of the target report")
    view_name: str = Field(..., min_length=2, max_length=150, description="User friendly name for saved view")
    filters: Dict[str, Any] = Field(default_factory=dict, description="Saved filter definitions (period, basis, currency, etc)")
    is_default: bool = Field(False, description="Set as default view when loading this report")


class SavedReportViewResponse(BaseModel):
    id: int
    report_key: str
    view_name: str
    filters: Dict[str, Any]
    created_by: Optional[str] = None
    created_at: datetime
    is_default: bool = False

    class Config:
        from_attributes = True


class ReportDrilldownResponse(BaseModel):
    report_key: str
    drilldown_type: str
    target_title: str
    total_records: int
    total_amount: float
    currency: str
    records: List[Dict[str, Any]] = []


# ==========================================
# Core Accounting & Aging Reports (Story 7.2)
# ==========================================
class ProfitAndLossItem(BaseModel):
    category_id: Optional[int] = None
    category_name: str
    amount: float
    percentage: float = 0.0
    prior_amount: Optional[float] = None
    variance_amount: Optional[float] = None
    variance_pct: Optional[float] = None


class ProfitAndLossResponse(BaseModel):
    report_title: str = "Profit & Loss Statement"
    entity: str
    basis: str
    currency: str
    period_start: str
    period_end: str
    comparison_type: str = "none"
    comparison_start: Optional[str] = None
    comparison_end: Optional[str] = None
    revenue_items: List[ProfitAndLossItem] = []
    total_revenue: float
    prior_revenue: Optional[float] = None
    expense_items: List[ProfitAndLossItem] = []
    total_expenses: float
    prior_expenses: Optional[float] = None
    net_income: float
    prior_net_income: Optional[float] = None
    net_margin_pct: float = 0.0
    basis_note: Optional[str] = None  # accrual view is labelled partial until payroll, statutory and bank fees are included
    by_currency: List[Dict[str, Any]] = []  # currency "ALL": one statement per currency, never added together
    book: Optional[str] = None  # local | overseas | consolidated; None = every account (legacy)
    inter_book_items: List[Dict[str, Any]] = []  # inter-book movements, shown apart from operating revenue and spend (D-028)


class BalanceSheetSectionItem(BaseModel):
    name: str
    account_id: Optional[int] = None
    account_number: Optional[str] = None
    amount: float
    note: Optional[str] = None


class BalanceSheetSection(BaseModel):
    title: str
    items: List[BalanceSheetSectionItem] = []
    total: float


class BalanceSheetResponse(BaseModel):
    report_title: str = "Balance Sheet"
    entity: str
    as_of_date: str
    currency: str
    basis: str = "accrual"
    assets: BalanceSheetSection
    liabilities: BalanceSheetSection
    equity: BalanceSheetSection
    total_assets: float
    total_liabilities_and_equity: float
    is_balanced: bool = True
    variance: float = 0.0


class TrialBalanceLine(BaseModel):
    code: str
    name: str
    type: str  # asset, liability, equity, revenue, expense
    debit: float
    credit: float


class TrialBalanceResponse(BaseModel):
    report_title: str = "Trial Balance"
    entity: str
    as_of_date: str
    currency: str
    lines: List[TrialBalanceLine] = []
    total_debits: float
    total_credits: float
    variance: float = 0.0
    is_balanced: bool = True


class CashFlowActivityItem(BaseModel):
    name: str
    amount: float
    activity_type: str  # operating, investing, financing


class CashFlowStatementResponse(BaseModel):
    report_title: str = "Statement of Cash Flows"
    entity: str
    currency: str
    date_from: str
    date_to: str
    operating_activities: List[CashFlowActivityItem] = []
    net_cash_operating: float
    investing_activities: List[CashFlowActivityItem] = []
    net_cash_investing: float
    financing_activities: List[CashFlowActivityItem] = []
    net_cash_financing: float
    net_change_in_cash: float
    beginning_cash_balance: float
    ending_cash_balance: float
    fiscal_year_adjustments: List[Dict[str, Any]] = []  # BI-1: entered yearly opening minus previous closing, per account and year
    fiscal_year_adjustments_total: float = 0.0
    unexplained_difference: float = 0.0
    is_reconciled: bool = True


class AgingBucketBreakdown(BaseModel):
    current: float = 0.0
    days_1_30: float = 0.0
    days_31_60: float = 0.0
    days_61_90: float = 0.0
    days_over_90: float = 0.0
    total: float = 0.0


class AgingRowItem(BaseModel):
    id: int
    name: str
    buckets: AgingBucketBreakdown
    outstanding_count: int = 0


class AgingReportResponse(BaseModel):
    report_title: str
    aging_type: str  # "ar" | "ap"
    entity: str
    as_of_date: str
    currency: str
    rows: List[AgingRowItem] = []
    totals: AgingBucketBreakdown
    total_open_count: int = 0


# ==========================================
# Story 7.3: Controlled Exports & Schedules
# ==========================================

class ReportExportRequest(BaseModel):
    report_key: str
    format: str = "xlsx"  # xlsx, csv, pdf
    filters: Dict[str, Any] = Field(default_factory=dict)


class ReportExportAuditResponse(BaseModel):
    id: int
    report_key: str
    export_format: str
    user_email: Optional[str] = None
    row_count: int = 0
    file_name: str
    filters_json: str
    created_at: datetime

    class Config:
        from_attributes = True


class ReportScheduleCreate(BaseModel):
    report_key: str
    report_title: str
    frequency: str  # daily | weekly | monthly
    recipients: List[str]  # list of email addresses
    export_format: str = "xlsx"
    filters: Dict[str, Any] = Field(default_factory=dict)


class ReportScheduleResponse(BaseModel):
    id: int
    report_key: str
    report_title: str
    frequency: str
    recipients: List[str]
    export_format: str
    filters: Dict[str, Any]
    is_active: bool
    created_by: Optional[str] = None
    created_at: datetime


# ==========================================
# Story 8.1: Guided Payroll Run Schemas
# ==========================================

class PayrollExceptionItem(BaseModel):
    id: str
    employee_id: int
    employee_name: str
    severity: str  # "blocking" | "warning"
    code: Optional[str] = None
    title: str
    description: str
    correction_path: Optional[str] = None
    is_resolved: bool = False


class PayrollSkippedEmployee(BaseModel):
    """HP-1: an employee left off a historical run, with why (NO_PLAN_IN_PERIOD | JOINED_AFTER_PERIOD)."""
    employee_id: int
    employee_name: str
    reason: str


class PayrollVarianceSummary(BaseModel):
    prior_period_label: Optional[str] = None
    headcount_delta: int = 0
    net_delta: float = 0.0
    pct_change: float = 0.0
    joiners_count: int = 0
    leavers_count: int = 0
    raises_count: int = 0


VALID_PAYROLL_COMPENSATION_TYPES = {
    "external_usd",
    "internal_usd_cash",
    "commission_sales",
    "commission_support",
    "bonus",
}


class PayrollLineCreate(BaseModel):
    employee_id: int
    compensation_type: Optional[str] = "internal_usd_cash"
    amount: Optional[float] = None
    base_salary: Optional[float] = None
    notes: Optional[str] = None
    snapshot_notes: Optional[str] = ""

    @model_validator(mode="before")
    @classmethod
    def normalize_and_validate_fields(cls, values: Any) -> Any:
        if isinstance(values, dict):
            amt = values.get("amount")
            base = values.get("base_salary")
            if amt is None and base is not None:
                amt = base
                values["amount"] = amt
            elif base is None and amt is not None:
                base = amt
                values["base_salary"] = base

            if amt is None:
                raise ValueError("Either amount or base_salary must be provided")
            if float(amt) <= 0:
                raise ValueError("Amount must be greater than 0")

            ctype = values.get("compensation_type") or "internal_usd_cash"
            if ctype not in VALID_PAYROLL_COMPENSATION_TYPES:
                raise ValueError(
                    f"Invalid compensation_type '{ctype}'. Must be one of: {', '.join(sorted(VALID_PAYROLL_COMPENSATION_TYPES))}"
                )
            values["compensation_type"] = ctype

            notes = values.get("notes")
            s_notes = values.get("snapshot_notes")
            if notes and not s_notes:
                values["snapshot_notes"] = notes
            elif s_notes and not notes:
                values["notes"] = s_notes
        return values


class PayrollLineResponse(BaseModel):
    id: Union[int, str]
    payroll_run_id: int
    employee_id: int
    employee_name: Optional[str] = None
    department: Optional[str] = None
    compensation_type: Optional[str] = "internal_usd_cash"
    payment_source: Optional[str] = None  # leg that pays the line: EXT | INT
    base_salary: Optional[float] = None
    deductions_total: Optional[float] = 0.0
    employer_cost_extra: Optional[float] = 0.0
    is_insurable: Optional[bool] = True
    insured_base_snapshot: Optional[float] = 0.0
    employee_rate_snapshot: Optional[float] = 0.0
    employer_rate_snapshot: Optional[float] = 0.0
    salary_basis_snapshot: Optional[str] = None
    configured_internal_salary_usd_snapshot: Optional[float] = 0.0
    insured_base_egp_snapshot: Optional[float] = 0.0
    fx_rate_snapshot: Optional[float] = None
    base_gross_egp: Optional[float] = 0.0
    variable_gross_egp: Optional[float] = 0.0
    employee_social_insurance_egp: Optional[float] = 0.0
    employer_social_insurance_egp: Optional[float] = 0.0
    total_social_insurance_egp: Optional[float] = 0.0
    employee_tax_egp: Optional[float] = 0.0
    employee_social_insurance_usd_equivalent: Optional[float] = 0.0
    employee_tax_usd_equivalent: Optional[float] = 0.0
    final_internal_net_egp: Optional[float] = 0.0
    final_internal_payment_usd: Optional[float] = None
    taxable_gross_egp: Optional[float] = 0.0
    tax_employee_si_egp: Optional[float] = 0.0
    annual_taxed_salary_egp: Optional[float] = 0.0
    annual_tax_egp: Optional[float] = 0.0
    tax_settings_version_id: Optional[int] = None
    tax_method_snapshot: Optional[str] = None
    tax_rate_snapshot: Optional[float] = None
    net_pay: float
    amount: Optional[float] = None
    currency: str = "USD"
    bank_name: Optional[str] = None
    bank_account_masked: Optional[str] = None
    payment_status: str = "pending"  # pending | paid | failed
    failure_reason: Optional[str] = None
    snapshot_notes: Optional[str] = ""
    created_at: Optional[datetime] = None
    paid_at: Optional[datetime] = None
    linked_payment_id: Optional[int] = None

    @model_validator(mode="before")
    @classmethod
    def set_amount_from_net(cls, values: Any) -> Any:
        if isinstance(values, dict):
            if values.get("amount") is None and values.get("net_pay") is not None:
                values["amount"] = values["net_pay"]
            elif values.get("net_pay") is None and values.get("amount") is not None:
                values["net_pay"] = values["amount"]
        return values

    class Config:
        from_attributes = True


class PayrollRunPreviewRequest(BaseModel):
    period_label: str  # e.g. "2026-09"
    period_start: str  # YYYY-MM-DD
    period_end: str    # YYYY-MM-DD
    payment_date: Optional[str] = None
    bank_account_id: Optional[int] = None
    external_funding_account_id: Optional[int] = None
    internal_funding_account_id: Optional[int] = None
    fx_rate_source: Optional[str] = "first_of_month"  # first_of_month | payment_date
    fx_rate_value: Optional[float] = None


class PayrollRunGenerateRequest(BaseModel):
    period_label: str  # e.g. "2026-09"
    period_start: str  # YYYY-MM-DD
    period_end: str    # YYYY-MM-DD
    payment_date: Optional[str] = None
    fx_rate_source: Optional[str] = "first_of_month"  # first_of_month | payment_date
    fx_rate_value: Optional[float] = None
    bank_account_id: Optional[int] = None
    external_funding_account_id: Optional[int] = None
    internal_funding_account_id: Optional[int] = None


# ==========================================
# Payroll Adjustment Schemas (Extensible)
# ==========================================
class PayrollAdjustmentBase(BaseModel):
    employee_id: int
    type: str = Field("BONUS", description="COMMISSION | BONUS")
    direction: str = Field("ADDITION", description="ADDITION (reserved: DEDUCTION)")
    amount: float = Field(..., gt=0.0, description="Strictly positive monetary amount")
    currency: str = Field("USD", min_length=3, max_length=10)
    payment_source: str = Field("INT", description="INT | EXT")
    effective_period: Optional[str] = Field(None, description="YYYY-MM")
    description: Optional[str] = None
    external_reference: Optional[str] = None
    origin: str = Field("MANUAL", description="MANUAL | IMPORT")

    @field_validator("type")
    @classmethod
    def validate_type(cls, v: str) -> str:
        v_upper = v.upper()
        if v_upper not in ["COMMISSION", "BONUS"]:
            if v.lower() in ["commission_sales", "commission_support", "commission", "sales_commission", "support_commission"]:
                return "COMMISSION"
            if v.lower() in ["bonus"]:
                return "BONUS"
            raise ValueError(f"Unsupported adjustment type: '{v}'. Must be COMMISSION or BONUS.")
        return v_upper

    @field_validator("direction")
    @classmethod
    def validate_direction(cls, v: str) -> str:
        v_upper = v.upper()
        if v_upper != "ADDITION":
            raise ValueError("Only 'ADDITION' direction is currently supported in this release.")
        return v_upper

    @field_validator("payment_source")
    @classmethod
    def validate_payment_source(cls, v: str) -> str:
        v_upper = v.upper()
        if v_upper not in ["INT", "EXT"]:
            raise ValueError(f"Invalid payment source '{v}'. Must be 'INT' or 'EXT'.")
        return v_upper


class PayrollAdjustmentCreate(PayrollAdjustmentBase):
    pass


class PayrollAdjustmentUpdate(BaseModel):
    amount: Optional[float] = Field(None, gt=0.0)
    payment_source: Optional[str] = None
    type: Optional[str] = None
    description: Optional[str] = None
    external_reference: Optional[str] = None

    @field_validator("payment_source")
    @classmethod
    def validate_source(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v.upper() not in ["INT", "EXT"]:
            raise ValueError("payment_source must be 'INT' or 'EXT'")
        return v.upper() if v else None


class PayrollAdjustmentResponse(PayrollAdjustmentBase):
    id: str
    preview_id: Optional[str] = None
    payroll_run_id: Optional[int] = None
    status: str = "DRAFT"
    created_by: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class PayrollRecipientReadiness(BaseModel):
    status: str = "READY"  # READY | WARNING | BLOCKER
    issues: List[str] = []


class PayrollRecipientPreview(BaseModel):
    employee_id: int
    employee_name: str
    department: Optional[str] = "General"
    base_int_amount: float = 0.0
    base_ext_amount: float = 0.0
    int_deductions_total: float = 0.0
    deductions_label: Optional[str] = None
    employer_cost_extra: float = 0.0
    int_adjustments_total: float = 0.0
    ext_adjustments_total: float = 0.0
    final_int_amount: float = 0.0
    final_ext_amount: float = 0.0
    final_payment_amount: float = 0.0
    adjustments: List[PayrollAdjustmentResponse] = []
    bank_name: Optional[str] = None
    destination_masked: Optional[str] = None
    readiness: PayrollRecipientReadiness = Field(default_factory=PayrollRecipientReadiness)


class PayrollRunPreviewResponse(BaseModel):
    preview_id: Optional[str] = None
    preview_version: Optional[int] = 1
    source_version: Optional[str] = None
    generated_at: Optional[str] = None
    period_label: str
    period_start: str
    period_end: str
    payment_date: Optional[str] = None
    bank_account_id: Optional[int] = None
    bank_account_name: Optional[str] = None
    external_funding_account_id: Optional[int] = None
    external_funding_account_name: Optional[str] = None
    internal_funding_account_id: Optional[int] = None
    internal_funding_account_name: Optional[str] = None
    fx_rate_source: Optional[str] = "first_of_month"
    fx_rate_value: Optional[float] = None
    headcount: int = 0
    recipient_count: int = 0
    payment_line_count: int = 0
    total_gross: Optional[float] = None
    total_deductions: Optional[float] = 0.0
    total_net: float = 0.0
    total_employer_cost: Optional[float] = None
    total_payment_amount: float = 0.0
    total_commissions: float = 0.0
    total_bonuses: float = 0.0
    total_additions: float = 0.0
    final_int_total: float = 0.0
    final_ext_total: float = 0.0
    total_employee_tax_egp: Optional[float] = 0.0
    total_flat_tax_egp: Optional[float] = 0.0
    total_social_insurance_egp: Optional[float] = 0.0
    prior_period_total: float = 0.0
    change_amount: float = 0.0
    has_blocking_exceptions: bool = False
    exceptions: List[PayrollExceptionItem] = []
    historical_period: bool = False
    skipped_employees: List[PayrollSkippedEmployee] = []
    variance_summary: Optional[PayrollVarianceSummary] = None
    lines: List[PayrollLineResponse] = []
    recipients: List[PayrollRecipientPreview] = []
    adjustments: List[PayrollAdjustmentResponse] = []


class PayrollRunCreate(BaseModel):
    period_label: str
    period_start: str
    period_end: str
    payment_date: Optional[str] = None
    bank_account_id: Optional[int] = None
    external_funding_account_id: Optional[int] = None
    internal_funding_account_id: Optional[int] = None
    currency: str = "USD"
    fx_rate_source: Optional[str] = "first_of_month"
    fx_rate_value: Optional[float] = None
    preview_id: Optional[str] = None
    preview_version: Optional[int] = None
    source_version: Optional[str] = None
    idempotency_key: Optional[str] = None
    submit_for_approval: Optional[bool] = False
    lines: Optional[List[PayrollLineCreate]] = None


class PayrollRunResponse(BaseModel):
    id: int
    period_label: str
    period_start: str
    period_end: str
    payment_date: Optional[str] = None
    status: str  # draft | submitted | approved | finalized | paid | partially_paid | cancelled
    total_gross: Optional[float] = None
    total_deductions: Optional[float] = 0.0
    total_net: float
    total_employer_cost: Optional[float] = None
    total_payment_amount: Optional[float] = None
    headcount: int = 0
    recipient_count: Optional[int] = None
    payment_line_count: int = 0
    currency: str = "USD"
    bank_account_id: Optional[int] = None
    bank_account_name: Optional[str] = None
    external_funding_account_id: Optional[int] = None
    external_funding_account_name: Optional[str] = None
    internal_funding_account_id: Optional[int] = None
    internal_funding_account_name: Optional[str] = None
    fx_rate_source: Optional[str] = "first_of_month"
    fx_rate_value: Optional[float] = None
    preview_id: Optional[str] = None
    preview_version: Optional[int] = None
    source_version: Optional[str] = None
    created_at: datetime
    created_by: Optional[str] = None
    submitted_at: Optional[datetime] = None
    submitted_by: Optional[str] = None
    approved_at: Optional[datetime] = None
    approved_by: Optional[str] = None
    voucher_number: Optional[str] = None  # YYNNNN, set when a run that pays internal salaries is approved (D-063)
    finalized_at: Optional[datetime] = None
    finalized_by: Optional[str] = None
    paid_at: Optional[datetime] = None
    paid_by: Optional[str] = None
    journal_transaction_id: Optional[int] = None
    has_blocking_exceptions: bool = False
    exceptions: List[PayrollExceptionItem] = []
    historical_period: bool = False
    skipped_employees: List[PayrollSkippedEmployee] = []
    variance_summary: Optional[PayrollVarianceSummary] = None
    lines: List[PayrollLineResponse] = []
    adjustments: List[PayrollAdjustmentResponse] = []
    total_commissions: Optional[float] = 0.0
    total_bonuses: Optional[float] = 0.0
    total_additions: Optional[float] = 0.0
    total_employee_tax_egp: Optional[float] = 0.0
    total_flat_tax_egp: Optional[float] = 0.0
    total_social_insurance_egp: Optional[float] = 0.0
    tax_settings_version_id: Optional[int] = None

    @model_validator(mode="before")
    @classmethod
    def set_net_aliases(cls, values: Any) -> Any:
        if isinstance(values, dict):
            if values.get("total_payment_amount") is None:
                values["total_payment_amount"] = values.get("total_net", 0.0)
            if values.get("recipient_count") is None:
                values["recipient_count"] = values.get("headcount", 0)
        return values

    class Config:
        from_attributes = True


class PayrollRevertRequest(BaseModel):
    reason: str = Field(..., min_length=5, max_length=500, description="Why the run goes back to draft (kept in the audit log)")


class PayrollPaymentRequest(BaseModel):
    bank_account_id: Optional[int] = None
    retry_failed_only: bool = False
    simulate_partial_failure_ids: Optional[List[int]] = None


class EmployeePayslipResponse(BaseModel):
    id: int
    payroll_run_id: int
    period_label: str
    period_start: str
    period_end: str
    employee_id: int
    employee_name: str
    department: str
    base_salary: Optional[float] = None
    deductions_total: Optional[float] = 0.0
    employer_cost_extra: Optional[float] = 0.0
    deductions_label: Optional[str] = None
    net_pay: float
    amount: Optional[float] = None
    currency: str = "USD"
    status: str
    paid_date: Optional[str] = None
    bank_name: Optional[str] = None
    bank_account_masked: Optional[str] = None
    compensation_type: Optional[str] = None
    salary_basis_snapshot: Optional[str] = None
    insured_base_egp_snapshot: Optional[float] = None
    fx_rate_snapshot: Optional[float] = None
    base_gross_egp: Optional[float] = None
    variable_gross_egp: Optional[float] = None
    employee_social_insurance_egp: Optional[float] = None
    employer_social_insurance_egp: Optional[float] = None
    total_social_insurance_egp: Optional[float] = None
    employee_tax_egp: Optional[float] = None
    employee_social_insurance_usd_equivalent: Optional[float] = None
    final_internal_net_egp: Optional[float] = None
    final_internal_payment_usd: Optional[float] = None

    @model_validator(mode="before")
    @classmethod
    def set_amount_from_net(cls, values: Any) -> Any:
        if isinstance(values, dict):
            if values.get("amount") is None and values.get("net_pay") is not None:
                values["amount"] = values["net_pay"]
            elif values.get("net_pay") is None and values.get("amount") is not None:
                values["net_pay"] = values["amount"]
        return values


# ============================================================================
# FUX-410 Statutory Obligations Schemas
# ============================================================================

StatutoryObligationType = Literal[
    "sales_tax",
    "withholding_tax",
    "income_tax",
    "social_insurance_employee",
    "social_insurance_employer",
    "health_insurance",
    "other_statutory",
]

StatutoryObligationStatus = Literal[
    "estimated",
    "accrued",
    "partially_remitted",
    "remitted",
]

StatutoryObligationSourceType = Literal[
    "payroll_run",
    "invoice_tax_line",
    "bill_tax_line",
    "manual",
]


class StatutoryObligationCreate(BaseModel):
    obligation_type: StatutoryObligationType
    period: str
    amount_accrued: float
    due_date: Optional[str] = None
    currency: str = "EGP"
    notes: str = ""


class StatutoryObligationConfirmAdjust(BaseModel):
    amount_accrued: float
    variance_note: Optional[str] = None


class StatutoryObligationSettle(BaseModel):
    amount: float
    payment_date: str
    # Payroll-sourced obligations always pay from the Payroll Settings funding account (omit it); other sources require it.
    bank_account_id: Optional[int] = None
    currency: str = "EGP"  # accepted for compatibility; the obligation's currency is used
    reference: str = ""
    method: Optional[str] = None
    payment_type_id: Optional[int] = Field(None, description="Outgoing payment type fitting the paying account kind (defaults by kind)")
    # The amount actually paid may be more or less than the calculated figure. A smaller payment leaves the obligation
    # partially remitted unless this is the final payment, which closes it and shows the shortfall as the difference.
    final_payment: bool = False


class VatEstimateRequest(BaseModel):
    period: str = Field(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="Month, YYYY-MM")


class StatutoryObligationUpdate(BaseModel):
    due_date: Optional[str] = None
    notes: Optional[str] = None
    status: Optional[str] = None
    amount_accrued: Optional[float] = None


class StatutoryProofResponse(BaseModel):
    id: int
    file_name: str
    file_size: int = 0
    mime_type: str = "application/octet-stream"
    uploaded_at: Optional[datetime] = None
    uploaded_by: Optional[str] = None


class StatutoryPaymentResponse(BaseModel):
    payment_id: int
    payment_date: str
    amount: float
    voucher_number: Optional[str] = None
    proof: Optional[StatutoryProofResponse] = None   # proof of payment; null until attached


class StatutoryObligationResponse(BaseModel):
    id: int
    payments: List[StatutoryPaymentResponse] = []   # remittances still in force, each with its proof
    voucher_numbers: List[str] = []  # YYNNNN paper numbers of the remittances still in force (D-063)
    obligation_type: str
    period: str
    amount_estimated: Optional[float] = None
    amount_accrued: float
    amount_remitted: float = 0.0
    remaining_balance: float = 0.0
    payment_difference: float = 0.0   # paid minus accrued once the obligation is remitted (+ paid more, - paid less)
    variance_amount: float = 0.0
    variance_note: Optional[str] = None
    currency: str = "EGP"
    status: str
    due_date: Optional[str] = None
    paid_date: Optional[str] = None   # date of the latest payment still in force; null until something is paid
    source_type: str = "manual"
    source_id: Optional[int] = None
    notes: str = ""
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class CompensationComponentType(str, Enum):
    external_usd = "external_usd"
    internal_usd_cash = "internal_usd_cash"


class CompensationComponentSetRequest(BaseModel):
    amount: float = Field(..., gt=0, description="Component amount in USD, must be greater than 0")
    effective_start_date: str = Field(..., description="Effective start date in YYYY-MM-DD format")
    notes: Optional[str] = Field("", description="Optional notes or rationale")
    salary_basis: Optional[str] = Field("NET", description="Salary basis: NET or GROSS (internal_usd_cash only)")


class CompensationComponentResponse(BaseModel):
    id: int
    employee_id: int
    component_type: str
    amount: float
    currency: str = "USD"
    salary_basis: Optional[str] = "NET"
    effective_start_date: str
    effective_end_date: Optional[str] = None
    notes: str = ""
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class EmployeeCompensationPlanResponse(BaseModel):
    employee_id: int
    external_usd: Optional[CompensationComponentResponse] = None
    internal_usd_cash: Optional[CompensationComponentResponse] = None
    total_monthly_usd: float = 0.0
    earliest_effective_date: Optional[str] = None


class CompensationPlanSetRequest(BaseModel):
    """Atomic pay change for both components (D-034). 0 closes a component; both 0 is rejected."""
    effective_start_date: str = Field(..., description="Effective start date in YYYY-MM-DD format")
    internal_usd_cash: float = Field(..., ge=0, description="Internal USD cash amount; 0 ends the component")
    external_usd: float = Field(..., ge=0, description="External USD amount; 0 ends the component")
    internal_salary_basis: Optional[str] = Field("NET", description="NET or GROSS (internal component only)")
    notes: Optional[str] = Field("", description="Optional notes or rationale")


class CompensationPlanChange(BaseModel):
    component_type: str
    action: str
    previous_amount: float
    new_amount: float


class CompensationPlanSetResponse(EmployeeCompensationPlanResponse):
    changes: List[CompensationPlanChange] = []


# =========================================================================
# FUX-419: Compensation Spend & Variance Reporting
# =========================================================================

class EmployeeCompensationLineItem(BaseModel):
    id: int
    payroll_run_id: int
    period_label: str
    compensation_type: str
    base_salary: float
    allowances_total: float = 0.0
    deductions_total: float = 0.0
    tax_amount: float = 0.0
    net_pay: float
    employer_cost_extra: float = 0.0
    payment_status: str = "pending"
    paid_at: Optional[datetime] = None
    linked_payment_id: Optional[int] = None


class EmployeeCompensationReportResponse(BaseModel):
    employee_id: int
    employee_name: str
    department: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    currency: str = "USD"
    by_compensation_type: Dict[str, float] = {}
    total_external: float = 0.0
    total_internal: float = 0.0
    total_commission: float = 0.0
    total_bonus: float = 0.0
    grand_total: float = 0.0
    payroll_runs_count: int = 0
    lines: List[EmployeeCompensationLineItem] = []


class CompanyEmployeeCompensationItem(BaseModel):
    employee_id: int
    employee_name: str
    department: Optional[str] = None
    by_compensation_type: Dict[str, float] = {}
    total_external: float = 0.0
    total_internal: float = 0.0
    total_commission: float = 0.0
    total_bonus: float = 0.0
    grand_total: float = 0.0
    lines_count: int = 0


class CompanyCompensationReportResponse(BaseModel):
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    currency: str = "USD"
    by_compensation_type: Dict[str, float] = {}
    total_external: float = 0.0
    total_internal: float = 0.0
    total_commission: float = 0.0
    total_bonus: float = 0.0
    grand_total: float = 0.0
    total_headcount: int = 0
    payroll_runs_count: int = 0
    employees: List[CompanyEmployeeCompensationItem] = []


class StatutoryRemittedItem(BaseModel):
    id: int
    period: str
    obligation_type: str
    amount_remitted: float
    amount_accrued: float = 0.0
    currency: str = "USD"
    status: str
    due_date: Optional[str] = None
    source_type: Optional[str] = None
    source_id: Optional[int] = None
    notes: Optional[str] = None


class StatutoryRemittedReportResponse(BaseModel):
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    currency: str = "USD"
    total_remitted: float = 0.0
    by_obligation_type: Dict[str, float] = {}
    by_period: Dict[str, float] = {}
    items: List[StatutoryRemittedItem] = []
    obligations_count: int = 0


class WithholdingCreditItem(BaseModel):
    customer_id: Optional[int] = None
    customer_name: str
    month: str  # YYYY-MM of the receipt date
    currency: str = "USD"
    withheld_amount: float = 0.0
    receipts: int = 0
    invoice_numbers: List[str] = []


class WithholdingCreditsReportResponse(BaseModel):
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    currency: str = "USD"
    total_withheld: float = 0.0
    items: List[WithholdingCreditItem] = []


class MoneyFlowStatusItem(BaseModel):
    flow_type: str  # external_transfer | internal_cash | tax_obligation | insurance_obligation
    label: str
    pending_amount: float = 0.0
    settled_amount: float = 0.0
    total_amount: float = 0.0
    status: str = "pending"  # pending | settled | partially_settled


class EmployeePayableStatusItem(BaseModel):
    employee_id: int
    employee_name: str
    department: Optional[str] = None
    external_pending: float = 0.0
    external_settled: float = 0.0
    internal_pending: float = 0.0
    internal_settled: float = 0.0
    tax_pending: float = 0.0
    tax_settled: float = 0.0
    insurance_pending: float = 0.0
    insurance_settled: float = 0.0
    total_pending: float = 0.0
    total_settled: float = 0.0


class PayableStatusReportResponse(BaseModel):
    period: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    employee_id: Optional[int] = None
    currency: str = "USD"
    flows: List[MoneyFlowStatusItem] = []
    total_pending: float = 0.0
    total_settled: float = 0.0
    grand_total: float = 0.0
    employee_breakdown: Optional[List[EmployeePayableStatusItem]] = None


class PayrollSettingsUpdate(BaseModel):
    employee_rate: Optional[float] = Field(None, ge=0.0, le=1.0)
    employer_rate: Optional[float] = Field(None, ge=0.0, le=1.0)
    # Funding accounts can be replaced but never cleared: omitted or null leaves the stored value.
    external_funding_account_id: Optional[int] = Field(None, ge=1)
    internal_funding_account_id: Optional[int] = Field(None, ge=1)


class PayrollRateSettingsCreate(BaseModel):
    """A dated social insurance rate: applies to payroll periods starting on or after effective_from."""
    effective_from: str = Field(..., pattern=r"^\d{4}-\d{2}-01$")
    employee_rate: float = Field(..., ge=0.0, le=1.0)
    employer_rate: float = Field(..., ge=0.0, le=1.0)


class PayrollRateSettingsResponse(BaseModel):
    id: int
    effective_from: str
    employee_rate: float
    employer_rate: float
    created_by: Optional[str] = None
    updated_at: Optional[Union[str, datetime]] = None
    updated_by: Optional[str] = None

    class Config:
        from_attributes = True


class PayrollFundingAccountSummary(BaseModel):
    """Safe display summary of a funding account: no account number, IBAN or reveal data."""
    id: int
    name: str
    currency: str
    type: Optional[str] = None


class PayrollSettingsResponse(BaseModel):
    id: int
    employee_rate: float
    employer_rate: float
    external_funding_account_id: Optional[int] = None
    internal_funding_account_id: Optional[int] = None
    external_funding_account: Optional[PayrollFundingAccountSummary] = None
    internal_funding_account: Optional[PayrollFundingAccountSummary] = None
    updated_at: Optional[Union[str, datetime]] = None
    updated_by: Optional[str] = None

    class Config:
        from_attributes = True


class TaxBracket(BaseModel):
    upper_bound: Optional[float] = None
    rate: float = Field(..., ge=0.0, le=1.0)
    base: Optional[float] = None
    fixed: float = 0.0


class PayrollTaxSettingsCreate(BaseModel):
    effective_from: str = Field(..., pattern=r"^\d{4}-\d{2}-01$")
    tax_limit_p_egp: float = Field(20000.0, ge=0.0)
    brackets: List[TaxBracket] = Field(..., min_length=1)


class PayrollTaxSettingsResponse(BaseModel):
    id: int
    effective_from: str
    tax_limit_p_egp: float
    brackets: List[TaxBracket]
    created_at: Optional[Union[str, datetime]] = None
    created_by: Optional[str] = None
    updated_at: Optional[Union[str, datetime]] = None
    updated_by: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def parse_brackets(cls, data: Any) -> Any:
        if hasattr(data, "brackets_json"):
            bj = data.brackets_json
            parsed = json.loads(bj) if isinstance(bj, str) else (bj or [])
            return {
                "id": data.id,
                "effective_from": data.effective_from,
                "tax_limit_p_egp": data.tax_limit_p_egp,
                "brackets": parsed,
                "created_at": data.created_at,
                "created_by": data.created_by,
                "updated_at": data.updated_at,
                "updated_by": data.updated_by,
            }
        elif isinstance(data, dict):
            bj = data.get("brackets_json")
            if bj and "brackets" not in data:
                data["brackets"] = json.loads(bj) if isinstance(bj, str) else bj
        return data

    class Config:
        from_attributes = True


# ==========================================
# Product Catalog Schemas (X3, D-030)
# ==========================================
PRODUCT_TYPES = ("saas_subscription", "license", "implementation_service", "support", "other")


class ProductBase(BaseModel):
    # Blank text is refused by ProductsService with a clear message; a blank one stored earlier can still be listed.
    name: str = Field(..., max_length=255)
    code: str = Field(..., max_length=50)
    product_type: str = Field("other", description="saas_subscription | license | implementation_service | support | other")
    default_currency: str = Field("USD", min_length=3, max_length=10)
    default_price: Optional[float] = Field(None, ge=0.0)
    default_receiving_account_id: Optional[int] = None
    is_active: bool = True


class ProductCreate(ProductBase):
    pass


class ProductUpdate(BaseModel):
    name: Optional[str] = Field(None, max_length=255)
    code: Optional[str] = Field(None, max_length=50)
    product_type: Optional[str] = None
    default_currency: Optional[str] = Field(None, min_length=3, max_length=10)
    default_price: Optional[float] = Field(None, ge=0.0)
    default_receiving_account_id: Optional[int] = None
    is_active: Optional[bool] = None


class ProductResponse(ProductBase):
    id: int
    default_receiving_account_name: Optional[str] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# ==========================================
# Revenue sources and receipts (X4, D-029)
# ==========================================
class RevenueSourceCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    code: str = Field(..., min_length=1, max_length=50)
    sort_order: int = 0
    is_active: bool = True


class RevenueSourceUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    sort_order: Optional[int] = None
    is_active: Optional[bool] = None


class RevenueSourceResponse(BaseModel):
    id: int
    code: str
    name: str
    sort_order: int = 0
    is_active: bool = True
    is_system: bool = False

    class Config:
        from_attributes = True


class RevenueReceiptCreate(BaseModel):
    account_id: int
    date: str = Field(..., description="Receipt date (YYYY-MM-DD)")
    amount: float = Field(..., gt=0.0, description="Amount received, in the account currency")
    currency: str = Field("USD", min_length=3, max_length=10)
    revenue_source_id: int
    product_id: Optional[int] = None
    customer_id: Optional[int] = None
    salesperson_id: Optional[int] = None  # blank: the one remembered for the customer (REV-S5)
    period_start: Optional[str] = Field(None, description="Service period covered, from (YYYY-MM-DD)")
    period_end: Optional[str] = Field(None, description="Service period covered, to (YYYY-MM-DD)")
    memo_gross_amount: Optional[float] = Field(None, ge=0.0, description="Memo only: gross charged before fees; never affects balances")
    memo_fee_amount: Optional[float] = Field(None, ge=0.0, description="Memo only: fees deducted; never affects balances")
    reference: Optional[str] = Field("", max_length=255)
    description: Optional[str] = Field("", max_length=255)


class RevenueReceiptReverse(BaseModel):
    reason: str = Field(..., min_length=1, max_length=500)
    # The date the reversing row carries (YYYY-MM-DD): not before the receipt, not in the future. Default today.
    reversal_date: Optional[str] = Field(None, description="Reversal date YYYY-MM-DD; defaults to today")


class RevenueReceiptResponse(BaseModel):
    id: int
    account_id: int
    account_name: Optional[str] = None
    book_code: Optional[str] = None
    date: str
    amount: float
    currency: str
    direction: str
    revenue_source_id: Optional[int] = None
    revenue_source_name: Optional[str] = None
    product_id: Optional[int] = None
    product_name: Optional[str] = None
    customer_id: Optional[int] = None
    customer_name: Optional[str] = None
    period_start: Optional[str] = None
    period_end: Optional[str] = None
    memo_gross_amount: Optional[float] = None
    memo_fee_amount: Optional[float] = None
    reference: str = ""
    description: str = ""
    is_reversal: bool = False
    has_attachment: bool = False
    attachment_name: Optional[str] = None
    created_at: Optional[datetime] = None
    created_by: Optional[str] = None



# ==========================================
# Sales commission schemas
# ==========================================
class SalespersonProductRate(BaseModel):
    product_id: int
    rate: Optional[float] = Field(None, gt=0.0, le=100.0, description="Percent; empty removes the rate (the product is not sold)")


class SalespersonBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    email: Optional[str] = Field(None, max_length=255)
    employee_id: Optional[int] = Field(None, description="Set when the salesperson is an employee")
    notes: Optional[str] = None


class SalespersonCreate(SalespersonBase):
    settlement_frequency: Optional[str] = Field(None, pattern="^(monthly|quarterly)$", description="Defaults to monthly for employees, quarterly otherwise")
    rates: Optional[List[SalespersonProductRate]] = Field(None, description="Subscription commission rate per product")


class SalespersonUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    email: Optional[str] = Field(None, max_length=255)
    employee_id: Optional[int] = None
    notes: Optional[str] = None
    settlement_frequency: Optional[str] = Field(None, pattern="^(monthly|quarterly)$")
    is_active: Optional[bool] = None
    rates: Optional[List[SalespersonProductRate]] = Field(None, description="Rates to set or remove; unlisted products are unchanged")


class SalespersonResponse(SalespersonBase):
    id: int
    settlement_frequency: str = "quarterly"
    employee_name: Optional[str] = None
    is_active: bool
    customer_count: int = 0
    created_at: Optional[datetime] = None


class CommissionLine(BaseModel):
    id: int
    salesperson_id: int
    salesperson_name: str
    customer_id: Optional[int] = None
    customer_name: str
    invoice_id: Optional[int] = None  # none for a subscription payment, which has its receipt
    receipt_transaction_id: Optional[int] = None
    invoice_number: str
    currency: str
    base_amount: float
    rate: float
    amount: float
    earned_date: str
    status: str
    void_reason: Optional[str] = None
    settlement_id: Optional[int] = None


class CommissionTotal(BaseModel):
    currency: str
    count: int
    base_amount: float
    amount: float


class SettlementCreate(BaseModel):
    salesperson_id: int
    period_start: str = Field(..., description="First day of the month or quarter being settled")
    period_end: str = Field(..., description="Last day of the month or quarter being settled")
    settled_date: str = Field(..., description="Date the payout was made (YYYY-MM-DD)")
    reference: Optional[str] = Field(None, max_length=255)
    notes: Optional[str] = None


class SettlementResponse(BaseModel):
    id: int
    salesperson_id: int
    period_start: str
    period_end: str
    settled_date: str
    reference: Optional[str] = None
    notes: Optional[str] = None
    settled_by: Optional[str] = None
    status: str
    line_count: int = 0
    totals: List[CommissionTotal] = Field(default_factory=list)


class CommissionPeriod(BaseModel):
    period_start: str
    period_end: str
    label: str
    totals: List[CommissionTotal]
    lines: List[CommissionLine]
    unsettled_count: int
    settlements: List[SettlementResponse] = Field(default_factory=list)


class CommissionSalespersonReport(BaseModel):
    salesperson_id: int
    salesperson_name: str
    settlement_frequency: str = "quarterly"
    totals: List[CommissionTotal]
    lines: List[CommissionLine]
    periods: List[CommissionPeriod] = Field(default_factory=list)


class CommissionQuarterReport(BaseModel):
    year: int
    quarter: int
    period_start: str
    period_end: str
    salespeople: List[CommissionSalespersonReport]
    grand_totals: List[CommissionTotal]


class CommissionStatementPeriod(BaseModel):
    """One salesperson's month or quarter on the Analytics page (D-068). `status`: to_pay, paid or in_progress."""

    salesperson_id: int
    salesperson_name: str
    settlement_frequency: str
    period_start: str
    period_end: str
    label: str
    status: str
    totals: List[CommissionTotal]
    due: List[CommissionTotal]
    unsettled_count: int
    lines: List[CommissionLine]
    settlements: List[SettlementResponse] = Field(default_factory=list)


class CommissionPeriodsResponse(BaseModel):
    year: int
    years: List[int]
    periods: List[CommissionStatementPeriod]
    to_pay: List[CommissionTotal]
    paid_in_year: List[CommissionTotal]
    in_progress: List[CommissionTotal]


class CommissionPerformanceRow(BaseModel):
    """Commission base ("sales collected") and commission earned, by salesperson, customer, product, month and currency."""

    salesperson_id: int
    salesperson_name: str
    customer_id: Optional[int] = None
    customer_name: str
    product_id: Optional[int] = None
    product_name: str
    month: str
    currency: str
    base_amount: float
    amount: float


class CommissionPerformancePerson(BaseModel):
    id: int
    name: str
    is_active: bool


class CommissionPerformanceResponse(BaseModel):
    salespeople: List[CommissionPerformancePerson]
    rows: List[CommissionPerformanceRow]


class CommissionRateSet(BaseModel):
    salesperson_id: int
    product_id: int
    rate: Optional[float] = Field(None, gt=0.0, le=100.0, description="Percent; empty removes the rate")


class CommissionStartSet(BaseModel):
    start_date: Optional[str] = Field(None, description="YYYY-MM-DD; empty stops subscription commission")


class CommissionPendingInvoice(BaseModel):
    """An open invoice of a commissioned customer: nothing is earned until it is fully paid."""

    invoice_id: int
    invoice_number: str
    customer_name: str
    salesperson_id: int
    salesperson_name: str
    issue_date: str
    due_date: Optional[str] = None
    status: str
    currency: str
    base_amount: float
    rate: float
    expected_amount: float


class BillNextNumberResponse(BaseModel):
    """The suggested bill ID for an issue-date year: the highest number of that year plus one."""

    year: int
    bill_number: str
    prefix: str


# ==========================================
# Product tags on what is already recorded (REV-S1)
# ==========================================
class LineProduct(BaseModel):
    line_id: int
    product_id: Optional[int] = None


class InvoiceProductsUpdate(BaseModel):
    lines: List[LineProduct] = Field(..., min_length=1, max_length=200)


class BulkProductRequest(BaseModel):
    customer_id: int
    product_id: int
    only_untagged: bool = True
    apply: bool = Field(False, description="false = preview only; nothing is written")


class BulkProductInvoice(BaseModel):
    invoice_id: int
    invoice_number: str
    issue_date: str
    status: str
    currency: str
    line_count: int
    amount: float


class BulkProductResponse(BaseModel):
    applied: bool
    invoice_count: int
    line_count: int
    invoices: List[BulkProductInvoice]


class MoneyInProductUpdate(BaseModel):
    product_id: Optional[int] = None
    revenue_source_id: Optional[int] = None


class MoneyInProductResponse(BaseModel):
    id: int
    product_id: Optional[int] = None
    product_name: Optional[str] = None
    revenue_source_id: Optional[int] = None
    revenue_source_name: Optional[str] = None
