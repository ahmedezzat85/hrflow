"""
be/models_db.py
SQLAlchemy ORM models for HRFlow PostgreSQL / SQLite schema.
Faithfully maps domain entities and tables from Phase 0 repository contracts.
"""
import uuid
from datetime import datetime
from sqlalchemy import (
    Column,
    Integer,
    String,
    Float,
    Text,
    DateTime,
    ForeignKey,
    Index,
    Boolean,
    CheckConstraint,
    UniqueConstraint,
    DDL,
    event,
    text,
)
from sqlalchemy.orm import relationship

from db import Base
from finance.money import Money, Rate


class UserDB(Base):
    __tablename__ = "users"
    __table_args__ = {"extend_existing": True}

    id = Column(Integer, primary_key=True, autoincrement=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    name = Column(String(255), nullable=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True)
    archived_at = Column(DateTime, nullable=True)
    archived_by = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    # SIGN-2b. The id other services know a person by (never `id`), and a number raised when access changes.
    public_id = Column(String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4()))
    access_version = Column(Integer, nullable=False, default=0, server_default=text("0"))
    # MSG-3a. Raised when the name, email or active state changes; separate from access_version, which is about sign-in.
    record_version = Column(Integer, nullable=False, default=1, server_default=text("1"))

    employee = relationship("EmployeeDB", back_populates="user", foreign_keys=[employee_id])
    user_roles = relationship("UserRoleDB", back_populates="user", cascade="all, delete-orphan")


class AuthSessionDB(Base):
    """One Google sign-in. The session JWT carries `id` (claim `sid`); `refresh_token_enc` is the user's Google
    refresh token, encrypted (token_crypto) and cleared when the session is revoked."""
    __tablename__ = "auth_sessions"

    id = Column(String(32), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    refresh_token_enc = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    last_refreshed_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    absolute_expires_at = Column(DateTime, nullable=False)
    revoked_at = Column(DateTime, nullable=True)
    # The latest real action a company service reported at a renewal (SIGN-3b), for the idle limit (CLD-3).
    last_action_at = Column(DateTime, nullable=True)


class ApiTokenDB(Base):
    """A personal access token for a non-browser client (the MCP server). Only the SHA-256 of the secret is
    stored; `scopes` is a comma-separated list of scope names (api_tokens.SCOPES). Created and revoked on the
    host with scripts/manage_api_tokens.py, never through the API."""
    __tablename__ = "api_tokens"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    token_hash = Column(String(64), nullable=False, unique=True)
    scopes = Column(String(255), nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=False)
    last_used_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)


class HistoryImportBatchDB(Base):
    """A group of historical leave items staged together, usually by the MCP server (docs/mcp-server-plan.md)."""
    __tablename__ = "history_import_batches"

    id = Column(Integer, primary_key=True, autoincrement=True)
    label = Column(String(200), nullable=False)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    token_id = Column(Integer, nullable=True)
    idempotency_key = Column(String(100), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    items = relationship("HistoryImportItemDB", back_populates="batch", cascade="all, delete-orphan", order_by="HistoryImportItemDB.id")

    __table_args__ = (
        Index("uq_history_import_batches_user_key", "created_by_user_id", "idempotency_key", unique=True),
    )


class HistoryImportItemDB(Base):
    """One leave decision found in a source document, waiting for a person to accept it. Nothing here counts as leave
    until it is accepted; accepting creates the vacation_history and requests rows. `evidence_excerpt` is erased
    EVIDENCE_RETENTION_DAYS after review."""
    __tablename__ = "history_import_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    batch_id = Column(Integer, ForeignKey("history_import_batches.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    leave_type = Column(String(100), nullable=False)
    start_date = Column(String(10), nullable=False)
    end_date = Column(String(10), nullable=False)
    days = Column(Integer, nullable=False, default=0)
    decision = Column(String(20), nullable=False)            # Approved | Rejected
    decided_by = Column(String(255), default="")
    decided_on = Column(String(10), default="")
    source_kind = Column(String(20), nullable=False)         # email | scan | manual
    source_ref = Column(String(255), nullable=False)
    source_sha256 = Column(String(64), default="")
    evidence_excerpt = Column(Text, nullable=True)
    confidence = Column(String(10), nullable=False)          # high | medium | low
    notes = Column(Text, default="")
    status = Column(String(20), nullable=False, default="staged", index=True)    # staged | accepted | rejected
    reviewed_by = Column(String(255), default="")
    reviewed_at = Column(DateTime, nullable=True)
    reject_reason = Column(String(255), default="")
    result_vacation_id = Column(Integer, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)

    batch = relationship("HistoryImportBatchDB", back_populates="items")


# Import and re-export RBAC models so they are attached to Base.metadata
from core.rbac_models import PermissionDB, RoleDB, RolePermissionDB, UserRoleDB  # noqa: E402, F401

# Import and re-export Finance models so they are attached to Base.metadata
from finance.models import (  # noqa: E402, F401
    CustomerDB,
    VendorDB,
    TransactionCategoryDB,
    PaymentTypeDB,
    SalesInvoiceDB,
    SalesInvoiceLineDB,
    BillDB,
    BillLineDB,
    FinanceBankAccountDB,
    LedgerTransactionDB,
    PaymentDB,
    SubscriptionDB,
    PayrollRunDB,
    PayrollLineDB,
    FinanceAttentionReviewDB,
    FinanceSavedReportViewDB,
    StatutoryObligationDB,
    EmployeeCompensationPlanDB,
    PayrollSettingsDB,
    PayrollTaxSettingsDB,
)


class EmployeeDB(Base):
    __tablename__ = "employees"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(255), nullable=False)
    email = Column(String(255), unique=True, nullable=False, index=True)
    dept = Column(String(100), default="")
    job_role = Column(String(100), default="")
    # Pay is not stored here: it is derived from the compensation plan (D-046, finance/current_pay.py).
    join_date = Column(String(20), default="")
    status = Column(String(50), default="Active")
    # Archived state: the employee left or is set aside; their records stay. NULL = not archived. The API reports
    # status "Archived" while this is set and the saved status above comes back when it is cleared.
    archived_at = Column(DateTime, nullable=True)
    archived_by = Column(String(255), nullable=True)
    # Last day of employment (YYYY-MM-DD), entered when archiving; archived_at is only when the record was archived
    left_date = Column(String(20), nullable=True)
    vac_total = Column(Integer, default=21)
    employment_state = Column(String(50), default="Full-Time")
    invoice_id = Column(String(20), default="")
    address_line_1 = Column(String(255), default="")
    address_line_2 = Column(String(255), default="")
    # Personal details (D-036): HR-admin only, never returned by the list/detail endpoints.
    legal_name = Column(String(255), nullable=True)
    legal_name_ar = Column(String(255), nullable=True)  # Arabic full name, optional (D-071)
    phone = Column(String(32), nullable=True)
    id_type = Column(String(20), nullable=True)      # national_id | passport
    id_number = Column(String(40), nullable=True)    # always text
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("UserDB", back_populates="employee", uselist=False)
    bank_account = relationship("EmployeeBankAccountDB", back_populates="employee", uselist=False, cascade="all, delete-orphan")
    notes = relationship("EmployeeNoteDB", back_populates="employee", cascade="all, delete-orphan")
    documents = relationship("EmployeeDocumentDB", back_populates="employee", cascade="all, delete-orphan")
    salary_history = relationship("SalaryHistoryDB", back_populates="employee", cascade="all, delete-orphan")
    claims = relationship("InsuranceClaimDB", back_populates="employee", cascade="all, delete-orphan")
    requests = relationship("RequestDB", back_populates="employee", cascade="all, delete-orphan")
    vacations = relationship("VacationHistoryDB", back_populates="employee", cascade="all, delete-orphan")
    salary_payment_docs = relationship("SalaryPaymentDocDB", back_populates="employee", cascade="all, delete-orphan")
    # Pay history is finance data: no ORM delete cascade, the database (RESTRICT) refuses to delete the employee
    compensation_plans = relationship("EmployeeCompensationPlanDB", back_populates="employee", cascade="save-update, merge", passive_deletes="all")
    social_insurance = relationship("EmployeeSocialInsuranceDB", back_populates="employee", cascade="save-update, merge", passive_deletes="all")
    tax_methods = relationship("EmployeeTaxMethodDB", back_populates="employee", cascade="save-update, merge", passive_deletes="all")



class SalaryHistoryDB(Base):
    __tablename__ = "salary_history"

    id = Column(Integer, primary_key=True, autoincrement=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    date = Column(String(20), nullable=False)
    reason = Column(String(255), default="")
    applied_by = Column(String(255), default="")
    created_at = Column(DateTime, default=datetime.utcnow)

    employee = relationship("EmployeeDB", back_populates="salary_history")


class EmployeeBankAccountDB(Base):
    __tablename__ = "employee_bank_accounts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), unique=True, nullable=False)  # the unique constraint is the index
    bank_name = Column(String(255), nullable=False)
    iban = Column(String(100), nullable=False)
    swift_code = Column(String(50), default="")
    updated_by = Column(String(255), default="")
    updated_at = Column(String(50), default="")

    employee = relationship("EmployeeDB", back_populates="bank_account")


class EmployeeNoteDB(Base):
    __tablename__ = "employee_notes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    date = Column(String(20), nullable=False)
    category = Column(String(100), default="General")
    note = Column(Text, default="")
    created_by = Column(String(255), default="")
    created_at = Column(DateTime, default=datetime.utcnow)

    employee = relationship("EmployeeDB", back_populates="notes")


class EmployeeDocumentDB(Base):
    __tablename__ = "employee_documents"

    id = Column(Integer, primary_key=True, autoincrement=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    file_type = Column(String(50), nullable=False)
    drive_file_id = Column(String(255), nullable=False)
    uploaded_by = Column(String(255), default="")
    uploaded_at = Column(String(50), default="")

    employee = relationship("EmployeeDB", back_populates="documents")


class CompanyDocumentDB(Base):
    __tablename__ = "company_documents"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(255), nullable=False)
    file_type = Column(String(50), nullable=False)
    category = Column(String(100), default="General")
    drive_file_id = Column(String(255), nullable=False)
    uploaded_by = Column(String(255), default="")
    uploaded_at = Column(String(50), default="")


class InsuranceCategoryDB(Base):
    __tablename__ = "insurance_categories"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), unique=True, nullable=False, index=True)
    annual_limit = Column(Money, default=0.0)


class InsuranceClaimDB(Base):
    __tablename__ = "insurance_claims"

    id = Column(Integer, primary_key=True, autoincrement=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_name = Column(String(255), default="")
    category = Column(String(100), nullable=False)
    provider = Column(String(255), default="")
    amount = Column(Money, default=0.0)
    date = Column(String(20), nullable=False)
    status = Column(String(50), default="Pending", index=True)
    document_url = Column(Text, default="")
    submitted_by = Column(String(255), default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    # Payment of an approved claim to the employee out of a company account (D-053, migration 0075). unpaid | paid | reversed.
    payment_status = Column(String(20), default="unpaid", nullable=False, server_default="unpaid")
    paid_at = Column(DateTime, nullable=True)
    paid_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    ledger_transaction_id = Column(Integer, ForeignKey("finance_ledger_transactions.id", ondelete="RESTRICT"), nullable=True)
    payment_reversal_transaction_id = Column(Integer, ForeignKey("finance_ledger_transactions.id", ondelete="RESTRICT"), nullable=True)
    payment_voucher_number = Column(String(12), nullable=True)  # YYNNNN paper number of the payment (D-063)

    __table_args__ = (
        Index("uq_insurance_claims_voucher_number", "payment_voucher_number", unique=True,
              sqlite_where=text("payment_voucher_number IS NOT NULL"), postgresql_where=text("payment_voucher_number IS NOT NULL")),
        CheckConstraint("payment_status IN ('unpaid', 'paid', 'reversed')", name="ck_insurance_claims_payment_status"),
        UniqueConstraint("ledger_transaction_id", name="uq_insurance_claims_ledger_transaction_id"),
    )

    employee = relationship("EmployeeDB", back_populates="claims")


class RequestDB(Base):
    __tablename__ = "requests"

    id = Column(Integer, primary_key=True, autoincrement=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_name = Column(String(255), default="")
    type = Column(String(100), nullable=False, index=True)
    details = Column(Text, default="")
    date = Column(String(20), nullable=False)
    status = Column(String(50), default="Pending", index=True)
    reviewed_by = Column(String(255), default="")
    reviewed_at = Column(String(50), default="")
    submitted_by = Column(String(255), default="")
    created_at = Column(DateTime, default=datetime.utcnow)

    employee = relationship("EmployeeDB", back_populates="requests")


class VacationHistoryDB(Base):
    __tablename__ = "vacation_history"

    id = Column(Integer, primary_key=True, autoincrement=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    type = Column(String(100), nullable=False)
    start_date = Column(String(20), nullable=False)
    end_date = Column(String(20), nullable=False)
    days = Column(Integer, default=1)
    status = Column(String(50), default="Pending", index=True)
    submitted_by = Column(String(255), default="")
    created_at = Column(DateTime, default=datetime.utcnow)

    employee = relationship("EmployeeDB", back_populates="vacations")


class HolidayDB(Base):
    """Official company holiday. A holiday may span several days (start_date to end_date, both inclusive)."""
    __tablename__ = "holidays"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(255), nullable=False)
    start_date = Column(String(10), nullable=False, index=True)
    end_date = Column(String(10), nullable=False)
    created_by = Column(String(255), default="")
    created_at = Column(DateTime, default=datetime.utcnow)


class HolidayListVersionDB(Base):
    """The version of the whole holiday list (MSG-3a): one row, id 1, which always exists. A holiday is deleted for good,
    so its own row could not carry the version of its removal."""
    __tablename__ = "holiday_list_version"
    __table_args__ = (CheckConstraint("id = 1", name="ck_holiday_list_version_one_row"),)

    id = Column(Integer, primary_key=True, autoincrement=False)
    version = Column(Integer, nullable=False, default=1, server_default=text("1"))


# Also when the tables are made from the models (a new SQLite file, tests); migration 0101 does the same.
event.listen(HolidayListVersionDB.__table__, "after_create", DDL("INSERT INTO holiday_list_version (id, version) VALUES (1, 1)"))


class SalaryPaymentDocDB(Base):
    __tablename__ = "salary_payment_docs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True)
    employee_name = Column(String(255), default="")
    invoice_number = Column(String(50), nullable=False, index=True)
    payment_year = Column(Integer, nullable=False, index=True)
    payment_month = Column(Integer, nullable=False, index=True)
    invoice_date = Column(String(20), default="")
    amount_usd = Column(Money, default=0.0)
    currency = Column(String(10), default="USD")
    document_name = Column(String(255), default="")
    drive_file_id = Column(String(255), default="")
    drive_web_url = Column(Text, default="")
    template_version = Column(String(20), default="v1")
    status = Column(String(50), default="generated", index=True)
    failure_reason = Column(String(255), default="")
    generated_by = Column(String(255), default="")
    created_at = Column(String(50), default="")

    employee = relationship("EmployeeDB", back_populates="salary_payment_docs")

    __table_args__ = (
        Index("ix_salary_payment_docs_emp_period", "employee_id", "payment_year", "payment_month"),
        Index("uq_salary_payment_docs_generated", "employee_id", "payment_year", "payment_month", unique=True,
              sqlite_where=text("status = 'generated'"), postgresql_where=text("status = 'generated'")),
    )


class AuditLogDB(Base):
    __tablename__ = "audit_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(String(50), nullable=False, index=True)
    actor_email = Column(String(255), default="")
    action = Column(String(100), nullable=False, index=True)
    target_type = Column(String(100), default="")
    target_id = Column(String(100), default="")
    details = Column(Text, default="")

    # Per-record lookups (activity drawer, audit-log filter); migration 0082
    __table_args__ = (Index("ix_audit_log_target", "target_type", "target_id"),)


class EmployeeSocialInsuranceDB(Base):
    __tablename__ = "employee_social_insurance"

    id = Column(Integer, primary_key=True, autoincrement=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True)
    insured_flag = Column(Boolean, default=False, nullable=False)
    insured_base = Column(Money, nullable=True)
    currency = Column(String(10), default="EGP", nullable=False)
    effective_start_date = Column(String(20), nullable=False, index=True)
    effective_end_date = Column(String(20), nullable=True, index=True)  # NULL when active
    notes = Column(Text, default="", nullable=False)
    created_by = Column(String(255), default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    employee = relationship("EmployeeDB", back_populates="social_insurance")

    __table_args__ = (
        Index("ix_emp_social_ins_lookup", "employee_id", "effective_end_date"),
        Index("uq_emp_social_ins_open", "employee_id", unique=True,
              sqlite_where=text("effective_end_date IS NULL"), postgresql_where=text("effective_end_date IS NULL")),
    )


class EmployeeTaxMethodDB(Base):
    __tablename__ = "employee_tax_method"

    id = Column(Integer, primary_key=True, autoincrement=True)
    employee_id = Column(Integer, ForeignKey("employees.id", ondelete="RESTRICT"), nullable=False, index=True)
    method = Column(String(20), default="progressive", nullable=False)  # progressive / flat
    flat_rate = Column(Rate, nullable=True)  # fraction (0 < rate <= 1); only for flat
    effective_start_date = Column(String(20), nullable=False, index=True)
    effective_end_date = Column(String(20), nullable=True, index=True)  # NULL when active
    notes = Column(Text, default="", nullable=False)
    created_by = Column(String(255), default="")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    employee = relationship("EmployeeDB", back_populates="tax_methods")

    __table_args__ = (
        Index("ix_emp_tax_method_lookup", "employee_id", "effective_end_date"),
        Index("uq_emp_tax_method_open", "employee_id", unique=True,
              sqlite_where=text("effective_end_date IS NULL"), postgresql_where=text("effective_end_date IS NULL")),
    )


# Every YYYY-MM-DD text column is also checked by the database (finance/date_checks.py)
from finance.date_checks import attach_date_checks  # noqa: E402
attach_date_checks(Base.metadata)

# Messages to and from other company services (MSG-1d); the tables exist even while the link is off
from platform_link import models as _platform_link_models  # noqa: E402,F401
# Versions of products, staff and holidays, and their messages (session hooks, MSG-3b)
import platform_link.record_changes  # noqa: E402,F401
import platform_link.billing_changes  # noqa: E402,F401
