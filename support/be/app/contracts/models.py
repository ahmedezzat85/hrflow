"""Tables of the contracts module (CON-1a). All M5 stories use these; only migration 0009 changes them in M5. The
billing tables of M6 (BIL-1a) are at the end; only migration 0010 changes them in M6.

- **Two editors:** editable tables carry `version` (version_id_col). Whoever changes a line, a cover or a request of a
  contract calls `changes.touch_agreement` first; nothing does it by itself.
- **Nothing is deleted.** The runtime login cannot delete here, and cannot change the add-only tables (decisions, events,
  import receipts).
- **Not modelled:** the overlap rule of `entitlement` (an exclusion constraint, in migration 0009).
- **A day** is a plain date and an end day is included. **Money** is exact, with its currency.
"""
import datetime as dt
import decimal
import uuid

from sqlalchemy import (BigInteger, Boolean, CheckConstraint, Date, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer,
                        Numeric, String, Text, Time, UniqueConstraint, false, func, text, true)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, declared_attr, mapped_column

from app.contracts.money import DEFAULT_CURRENCY
from app.db import Base
from app.service.audit import Rule

AGREEMENT_STATUSES = ("proposed", "agreed", "active", "lost", "cancelled")
PRICING = ("total", "per_line", "from_invoice")
LINE_STATES = ("live", "removed", "void")
COVER_KINDS = ("annual", "free_first_year", "cloud", "free", "grace", "on_demand")
STANDING_KINDS = ("annual", "free_first_year", "cloud", "free")  # these never overlap
COVER_STATUSES = ("pending_approval", "to_confirm", "waiting", "active", "cancelled")
START_KINDS = ("release", "payment", "paid_outside", "direct")
CANCEL_KINDS = ("refused", "deal_lost", "deal_reopened", "contract_cancelled", "ended_early", "replaced")
WORK_KINDS = ("problem", "request", "upgrade", "installation")
RESULTS = ("covered", "not_covered", "to_confirm")
REQUEST_KINDS = ("release", "grace", "free", "cloud")
REQUEST_STATUSES = ("open", "accepted", "refused", "closed")
PRIORITIES = ("critical", "high", "normal")
IMPORT_RESULTS = ("created", "waiting", "already_here", "changed")
SETTLEMENTS = ("hrflow_unmatched", "outside")
# A person with the right to manage decides these, and must write why. The others carry no manager reason.
MANAGER_KINDS = ("released", "release_kept_waiting", "grace_given", "free_given", "free_changed", "cloud_set",
                 "cloud_changed", "cloud_confirmed", "cloud_refused", "cover_ended", "contract_cancelled", "sla_changed",
                 "sla_confirmed", "sla_archived", "hours_changed", "hours_confirmed", "contract_policy_changed",
                 "client_moved", "import_refused")
# M6. A manager notes a reversed payment; staff ask; the rest come from HRFlow's messages, with no person here.
MANAGER_KINDS += ("payment_reversal_noted", "charge_waived",
                 "trust_limit_set", "reversal_continued", "reversal_paused",)
OTHER_KINDS = ("deal_saved", "agreed", "back_to_proposed", "lost", "release_asked", "lines_added", "free_year_started",
               "not_renewing", "imported", "billing_asked", "billing_cancel_asked", "billing_link_asked")
MESSAGE_KINDS = ("billing_drafted", "billing_refused", "billing_withdrawn", "billing_linked", "invoice_sent",
                 "invoice_voided", "invoice_replaced", "invoice_part_paid", "invoice_paid", "payment_reversed",
                 "cover_started", "cover_not_started")
# M10: a paid job is the agreement of one accepted price for work on one ticket (PAY-1); it is never renewed.
CONTRACT, PAID_JOB = "contract", "paid_job"
AGREEMENT_KINDS = (CONTRACT, PAID_JOB)
OTHER_KINDS += ("job_withdrawn",)
BILLING_KINDS = ("contract", "added_lines", "existing_invoice")
BILLING_STATES = ("open", "refused", "withdrawn")
# What HRFlow last said about a request (billing.state)
INVOICE_REF_STATES = ("waiting_payer", "waiting_link", "drafted", "refused", "withdrawn")
INVOICE_STATUSES = ("draft", "sent", "partially_paid", "paid", "void")


def one_of(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def written(column: str) -> str:
    """SQL: the text is there and is not only spaces. NULL fails it, which `btrim(x) <> ''` alone would let pass."""
    return f"NULLIF(btrim({column}, E' \\t\\r\\n'), '') IS NOT NULL"


def _col(*args, rule: Rule = Rule.VALUE, **kw):
    return mapped_column(*args, info={"audit": rule}, **kw)


def _id():
    return _col(String(36), rule=Rule.KEY, primary_key=True, default=lambda: str(uuid.uuid4()))


def _ref(target: str, **kw):
    return _col(String(36), ForeignKey(target), **kw)


def _person(**kw):
    """A person's id at HRFlow. No foreign key: the copy in `service.staff_ref` may lag."""
    return _col(String(64), **kw)


def _moment(**kw):
    return _col(DateTime(timezone=True), **kw)


def _created():
    return _col(DateTime(timezone=True), rule=Rule.KEY, nullable=False, server_default=func.now())


def _money(**kw):
    return _col(Numeric(14, 2), **kw)


def _table(*rules):
    return (*rules, {"schema": "contracts"})


class _Versioned:
    version: Mapped[int] = _col(Integer, rule=Rule.KEY, nullable=False, server_default=text("1"))

    @declared_attr.directive
    def __mapper_args__(cls) -> dict:
        return {"version_id_col": cls.version}


class SlaPolicy(_Versioned, Base):
    __tablename__ = "sla_policy"
    __table_args__ = _table(
        CheckConstraint("btrim(name) <> ''", name="name"),
        CheckConstraint("NOT (is_default AND archived_at IS NOT NULL)", name="default_in_use"),
        Index("uq_sla_policy_name", text("lower(name)"), unique=True, postgresql_where=text("archived_at IS NULL")),
        Index("uq_sla_policy_default", "is_default", unique=True, postgresql_where=text("is_default")),
    )

    id: Mapped[str] = _id()
    name: Mapped[str] = _col(String(60), nullable=False)
    is_default: Mapped[bool] = _col(Boolean, nullable=False, default=False, server_default=false())
    confirmed_at: Mapped[dt.datetime | None] = _moment()
    confirmed_by: Mapped[str | None] = _person()
    archived_at: Mapped[dt.datetime | None] = _moment()
    created_at: Mapped[dt.datetime] = _created()


class SlaTarget(Base):
    __tablename__ = "sla_target"
    __table_args__ = _table(
        CheckConstraint(one_of("priority", PRIORITIES), name="priority"),
        CheckConstraint("first_reply_minutes > 0 AND solution_minutes >= first_reply_minutes", name="times"),
    )

    policy_id: Mapped[str] = _col(String(36), ForeignKey("contracts.sla_policy.id"), rule=Rule.KEY, primary_key=True)
    priority: Mapped[str] = _col(String(8), rule=Rule.KEY, primary_key=True)
    first_reply_minutes: Mapped[int] = _col(Integer, nullable=False)
    solution_minutes: Mapped[int] = _col(Integer, nullable=False)


class BusinessCalendar(_Versioned, Base):
    """The support hours. Holidays are in `service.holiday_ref`."""

    __tablename__ = "business_calendar"
    __table_args__ = _table(CheckConstraint("day_start < day_end", name="hours"))

    id: Mapped[str] = _id()
    name: Mapped[str] = _col(String(60), nullable=False)
    working_days: Mapped[list[int]] = _col(JSONB, nullable=False)  # ISO day numbers, Monday is 1
    day_start: Mapped[dt.time] = _col(Time, nullable=False)
    day_end: Mapped[dt.time] = _col(Time, nullable=False)
    time_zone: Mapped[str] = _col(String(64), nullable=False)
    confirmed_at: Mapped[dt.datetime | None] = _moment()
    confirmed_by: Mapped[str | None] = _person()


class ImportBatch(Base):
    __tablename__ = "import_batch"
    __table_args__ = _table()

    id: Mapped[str] = _id()
    file_sha256: Mapped[str] = _col(String(64), nullable=False)
    imported_by: Mapped[str] = _person(nullable=False)
    imported_at: Mapped[dt.datetime] = _created()
    rows_total: Mapped[int] = _col(Integer, nullable=False)
    rows_created: Mapped[int] = _col(Integer, nullable=False)
    rows_skipped: Mapped[int] = _col(Integer, nullable=False)
    rows_waiting: Mapped[int] = _col(Integer, nullable=False)


class Agreement(_Versioned, Base):
    """A contract or a deal. The browser makes `id`. "Ended" is not stored: it follows from the dates."""

    __tablename__ = "agreement"
    __table_args__ = _table(
        UniqueConstraint("number", name="uq_agreement_number"),
        CheckConstraint(one_of("status", AGREEMENT_STATUSES), name="status"),
        CheckConstraint(one_of("kind", AGREEMENT_KINDS), name="kind"),
        CheckConstraint(one_of("pricing", PRICING), name="pricing"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency"),
        CheckConstraint("total >= 0", name="total"),
        CheckConstraint("end_date >= start_date", name="dates"),
        CheckConstraint("status NOT IN ('agreed', 'active') OR (billed_to_id IS NOT NULL AND start_date IS NOT NULL "
                        "AND end_date IS NOT NULL AND (total IS NOT NULL OR pricing = 'from_invoice'))", name="agreed"),
        CheckConstraint("pricing <> 'from_invoice' OR (total IS NULL AND import_batch_id IS NOT NULL)",
                        name="from_invoice"),
        CheckConstraint("CASE WHEN status IN ('lost', 'cancelled') THEN closed_at IS NOT NULL AND closed_by IS NOT NULL "
                        f"AND {written('closed_reason')} "
                        "ELSE num_nonnulls(closed_at, closed_by, closed_reason) = 0 END", name="closed"),
        CheckConstraint("num_nonnulls(end_scheduled_on, end_scheduled_at, end_scheduled_by) = 0 OR "
                        "(num_nonnulls(end_scheduled_on, end_scheduled_at, end_scheduled_by) = 3 AND status = 'active' "
                        "AND end_scheduled_on >= start_date)", name="end_scheduled"),
        Index("ix_agreement_client_id_external_ref", "client_id", "external_ref"),
        Index("ix_agreement_billed_to_id", "billed_to_id"),
        Index("ix_agreement_status", "status"),
        Index("ix_agreement_follow_up_on", "follow_up_on", postgresql_where=text("status = 'proposed'")),
    )

    id: Mapped[str] = _id()
    number: Mapped[str] = _col(String(20), nullable=False)
    client_id: Mapped[str] = _ref("clients.client.id", nullable=False)
    billed_to_id: Mapped[str | None] = _ref("clients.client.id")
    kind: Mapped[str] = _col(String(10), nullable=False, default=CONTRACT, server_default=CONTRACT)
    currency: Mapped[str] = _col(String(3), nullable=False, default=DEFAULT_CURRENCY, server_default=DEFAULT_CURRENCY)
    pricing: Mapped[str] = _col(String(12), nullable=False, default="total", server_default="total")
    total: Mapped[decimal.Decimal | None] = _money()
    start_date: Mapped[dt.date | None] = _col(Date)
    end_date: Mapped[dt.date | None] = _col(Date)
    status: Mapped[str] = _col(String(10), nullable=False, default="proposed", server_default="proposed")
    end_scheduled_on: Mapped[dt.date | None] = _col(Date)  # the last covered day of a contract ended early
    end_scheduled_at: Mapped[dt.datetime | None] = _moment()
    end_scheduled_by: Mapped[str | None] = _person()
    owner_id: Mapped[str | None] = _person()
    follow_up_on: Mapped[dt.date | None] = _col(Date)
    closed_reason: Mapped[str | None] = _col(Text, rule=Rule.TEXT)
    closed_at: Mapped[dt.datetime | None] = _moment()
    closed_by: Mapped[str | None] = _person()
    sla_policy_id: Mapped[str | None] = _ref("contracts.sla_policy.id")  # empty: the default policy
    includes_new_installations: Mapped[bool] = _col(Boolean, nullable=False, default=False, server_default=false())
    external_ref: Mapped[str | None] = _col(String(100))  # from the spreadsheet; not unique
    import_batch_id: Mapped[str | None] = _ref("contracts.import_batch.id")
    created_at: Mapped[dt.datetime] = _created()
    created_by: Mapped[str] = _person(nullable=False)
    updated_at: Mapped[dt.datetime] = _created()


class AgreementLine(Base):
    """One product at one site on a contract. `renews_entitlement_id` is set once and never changed."""

    __tablename__ = "agreement_line"
    __table_args__ = _table(
        UniqueConstraint("id", "client_product_id", name="uq_agreement_line_id_client_product_id"),
        CheckConstraint(one_of("state", LINE_STATES), name="state"),
        CheckConstraint("amount >= 0", name="amount"),
        CheckConstraint("end_date >= start_date", name="dates"),
        Index("uq_agreement_line_renewal", "renews_entitlement_id", unique=True,
              postgresql_where=text("state = 'live'")),
        Index("uq_agreement_line_booking", "agreement_id", "client_product_id", "start_date", unique=True,
              postgresql_where=text("state = 'live'"), postgresql_nulls_not_distinct=True),
        Index("ix_agreement_line_client_product_id", "client_product_id"),
    )

    id: Mapped[str] = _id()
    agreement_id: Mapped[str] = _ref("contracts.agreement.id", nullable=False)
    client_product_id: Mapped[str] = _ref("clients.client_product.id", nullable=False)
    amount: Mapped[decimal.Decimal | None] = _money()
    start_date: Mapped[dt.date | None] = _col(Date)
    end_date: Mapped[dt.date | None] = _col(Date)
    added_later: Mapped[bool] = _col(Boolean, nullable=False, default=False, server_default=false())
    renews_entitlement_id: Mapped[str | None] = _col(String(36), ForeignKey(
        "contracts.entitlement.id", use_alter=True, name="fk_agreement_line_renews_entitlement_id_entitlement"))
    state: Mapped[str] = _col(String(8), nullable=False, default="live", server_default="live")
    created_at: Mapped[dt.datetime] = _created()
    created_by: Mapped[str] = _person(nullable=False)


class Entitlement(_Versioned, Base):
    """Cover of one product at one site. `site_id` and `product_id` are the line's: the database then refuses to change
    them on the line. `guard_*` is where the overlap rule counts the row; it differs only on a merged site (CON-12)."""

    __tablename__ = "entitlement"
    __table_args__ = _table(
        ForeignKeyConstraint(["client_product_id", "site_id", "product_id"],
                             ["clients.client_product.id", "clients.client_product.site_id",
                              "clients.client_product.product_id"],
                             name="fk_entitlement_client_product_id_client_product"),
        ForeignKeyConstraint(["agreement_line_id", "client_product_id"],
                             ["contracts.agreement_line.id", "contracts.agreement_line.client_product_id"],
                             name="fk_entitlement_agreement_line_id_agreement_line"),
        CheckConstraint(one_of("kind", COVER_KINDS), name="kind"),
        CheckConstraint(one_of("status", COVER_STATUSES), name="status"),
        CheckConstraint(one_of("start_kind", START_KINDS), name="start_kind"),
        CheckConstraint(one_of("cancel_kind", CANCEL_KINDS), name="cancel_kind"),
        CheckConstraint("end_date >= start_date", name="dates"),
        CheckConstraint("end_date IS NOT NULL OR kind IN ('cloud', 'free')", name="open_end"),
        CheckConstraint("(kind = 'grace') = (grace_for_id IS NOT NULL)", name="grace_source"),
        CheckConstraint("kind <> 'grace' OR end_date - start_date <= 29", name="grace_days"),
        CheckConstraint("CASE kind WHEN 'annual' THEN agreement_line_id IS NOT NULL WHEN 'on_demand' THEN true "
                        "ELSE agreement_line_id IS NULL END", name="line"),
        CheckConstraint("(status = 'cancelled') = (cancel_kind IS NOT NULL)", name="cancelled"),
        CheckConstraint("status <> 'active' OR covered_from IS NOT NULL", name="active"),
        CheckConstraint("covered_from <= end_date", name="covered_from"),
        CheckConstraint("(guard_from IS NULL) = (guard_site_id = site_id)", name="guard"),
        CheckConstraint("guard_from <= end_date + 1", name="guard_range"),
        Index("uq_entitlement_line", "agreement_line_id", unique=True, postgresql_where=text("status <> 'cancelled'")),
        Index("uq_entitlement_grace_once", "grace_for_id", unique=True,
              postgresql_where=text("cancel_kind IS DISTINCT FROM 'refused'")),
        Index("uq_entitlement_free_year", "site_id", "product_id", unique=True,
              postgresql_where=text("kind = 'free_first_year' AND status <> 'cancelled'")),
        Index("ix_entitlement_client_product_id", "client_product_id"),
        Index("ix_entitlement_site_id_product_id", "site_id", "product_id"),
        Index("ix_entitlement_guard_site_id_product_id", "guard_site_id", "product_id"),
        Index("ix_entitlement_end_date", "end_date", postgresql_where=text("status = 'active'")),
        Index("ix_entitlement_created_at", "created_at", postgresql_where=text("status = 'to_confirm'")),
    )

    id: Mapped[str] = _id()
    client_product_id: Mapped[str] = _col(String(36), nullable=False)
    site_id: Mapped[str] = _col(String(36), nullable=False)
    product_id: Mapped[str] = _col(String(36), nullable=False)
    guard_site_id: Mapped[str] = _ref("clients.client_site.id", nullable=False)
    guard_from: Mapped[dt.date | None] = _col(Date)
    kind: Mapped[str] = _col(String(16), nullable=False)
    agreement_line_id: Mapped[str | None] = _col(String(36))
    grace_for_id: Mapped[str | None] = _ref("contracts.entitlement.id")
    start_date: Mapped[dt.date] = _col(Date, nullable=False)
    end_date: Mapped[dt.date | None] = _col(Date)
    status: Mapped[str] = _col(String(16), nullable=False)
    covered_from: Mapped[dt.date | None] = _col(Date)
    start_kind: Mapped[str | None] = _col(String(16))
    released_early: Mapped[bool] = _col(Boolean, rule=Rule.DECISION, nullable=False, default=False,
                                        server_default=false())
    capped_on: Mapped[dt.date | None] = _col(Date)  # grace only: its last effective day, only ever lowered
    ended_early_at: Mapped[dt.datetime | None] = _moment()
    cancel_kind: Mapped[str | None] = _col(String(20))
    check_note: Mapped[str | None] = _col(String(300), rule=Rule.TEXT)  # "Where did you check it?"
    not_renewing_at: Mapped[dt.datetime | None] = _moment()
    not_renewing_by: Mapped[str | None] = _person()
    not_renewing_reason: Mapped[str | None] = _col(Text, rule=Rule.TEXT)
    import_batch_id: Mapped[str | None] = _ref("contracts.import_batch.id")
    created_at: Mapped[dt.datetime] = _created()
    created_by: Mapped[str] = _person(nullable=False)


class CoverageDecision(Base):
    """Every answer to "is it covered?", with its reason. Add only."""

    __tablename__ = "coverage_decision"
    __table_args__ = _table(
        CheckConstraint(one_of("work_kind", WORK_KINDS), name="work_kind"),
        CheckConstraint(one_of("result", RESULTS), name="result"),
        CheckConstraint("num_nonnulls(decided_by, decided_rule) = 1", name="decider"),
        Index("ix_coverage_decision_client_product_id_day", "client_product_id", "day"),
    )

    id: Mapped[str] = _id()
    client_product_id: Mapped[str] = _ref("clients.client_product.id", nullable=False)
    site_id: Mapped[str] = _col(String(36), nullable=False)
    product_id: Mapped[str] = _col(String(36), nullable=False)
    day: Mapped[dt.date] = _col(Date, nullable=False)
    work_kind: Mapped[str] = _col(String(12), nullable=False)
    result: Mapped[str] = _col(String(12), nullable=False)
    reason_code: Mapped[str] = _col(String(40), nullable=False)
    entitlement_id: Mapped[str | None] = _ref("contracts.entitlement.id")
    covered_until: Mapped[dt.date | None] = _col(Date)
    decided_at: Mapped[dt.datetime] = _created()
    decided_by: Mapped[str | None] = _person()
    decided_rule: Mapped[str | None] = _col(String(60))


class ManagerRequest(_Versioned, Base):
    """What waits for a manager: an early release, or an imported grace, free or cloud row."""

    __tablename__ = "manager_request"
    __table_args__ = _table(
        CheckConstraint(one_of("kind", REQUEST_KINDS), name="kind"),
        CheckConstraint(one_of("status", REQUEST_STATUSES), name="status"),
        CheckConstraint("CASE WHEN status = 'open' THEN num_nonnulls(answered_by, answered_at, answer_reason) = 0 "
                        "ELSE answered_by IS NOT NULL AND answered_at IS NOT NULL "
                        f"AND {written('answer_reason')} END", name="answer"),
        Index("uq_manager_request_open", "agreement_id", "kind", unique=True,
              postgresql_where=text("status = 'open' AND agreement_id IS NOT NULL")),
        Index("ix_manager_request_status", "status"),
    )

    id: Mapped[str] = _id()
    kind: Mapped[str] = _col(String(8), nullable=False)
    agreement_id: Mapped[str | None] = _ref("contracts.agreement.id")
    reason: Mapped[str] = _col(Text, rule=Rule.TEXT, nullable=False)
    asked_by: Mapped[str] = _person(nullable=False)
    asked_at: Mapped[dt.datetime] = _created()
    status: Mapped[str] = _col(String(8), nullable=False, default="open", server_default="open")
    answer_reason: Mapped[str | None] = _col(Text, rule=Rule.TEXT)
    answered_by: Mapped[str | None] = _person()
    answered_at: Mapped[dt.datetime | None] = _moment()


class ManagerRequestTarget(Base):
    """The covers a request is about, as the person asking saw them. Add only."""

    __tablename__ = "manager_request_target"
    __table_args__ = _table(Index("ix_manager_request_target_entitlement_id", "entitlement_id"))

    request_id: Mapped[str] = _col(String(36), ForeignKey("contracts.manager_request.id"), rule=Rule.KEY,
                                   primary_key=True)
    entitlement_id: Mapped[str] = _col(String(36), ForeignKey("contracts.entitlement.id"), rule=Rule.KEY,
                                       primary_key=True)
    entitlement_version: Mapped[int] = _col(Integer, nullable=False)
    proposed_start: Mapped[dt.date | None] = _col(Date)
    proposed_end: Mapped[dt.date | None] = _col(Date)


class Event(Base):
    """What a person did, with the facts as they were then. Add only, beside the audit log. Written only by
    app/contracts/events.py."""

    __tablename__ = "event"
    __table_args__ = _table(
        CheckConstraint(one_of("kind", MANAGER_KINDS + OTHER_KINDS + MESSAGE_KINDS), name="kind"),
        CheckConstraint(f"CASE WHEN {one_of('kind', MANAGER_KINDS)} THEN actor_id IS NOT NULL AND "
                        f"{written('manager_reason')} ELSE manager_reason IS NULL END", name="reason"),
        Index("ix_event_agreement_id_at", "agreement_id", "at"),
        Index("ix_event_client_id_at", "client_id", "at"),
        Index("ix_event_kind_at", "kind", "at"),
    )

    id: Mapped[str] = _id()
    at: Mapped[dt.datetime] = _created()
    actor_id: Mapped[str | None] = _person()
    kind: Mapped[str] = _col(String(30), nullable=False)
    client_id: Mapped[str | None] = _ref("clients.client.id")
    agreement_id: Mapped[str | None] = _ref("contracts.agreement.id")
    agreement_line_id: Mapped[str | None] = _ref("contracts.agreement_line.id")
    entitlement_id: Mapped[str | None] = _ref("contracts.entitlement.id")
    manager_reason: Mapped[str | None] = _col(Text, rule=Rule.DECISION)
    note: Mapped[str | None] = _col(Text, rule=Rule.TEXT)  # an officer's reason: lost, not renewing, release asked
    detail: Mapped[dict] = _col(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))


class ImportRow(Base):
    """The receipt of one spreadsheet row, so that importing again creates nothing twice. Add only. The amounts are
    what the spreadsheet said, not invoices or payments of this system."""

    __tablename__ = "import_row"
    __table_args__ = _table(
        CheckConstraint(one_of("result", IMPORT_RESULTS), name="result"),
        CheckConstraint(one_of("settlement", SETTLEMENTS), name="settlement"),
        CheckConstraint("result NOT IN ('created', 'waiting') OR (client_product_id IS NOT NULL AND site_id IS NOT NULL "
                        "AND product_id IS NOT NULL)", name="resolved"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency"),
        CheckConstraint("amount >= 0 AND amount_paid >= 0 AND amount_paid <= amount", name="amounts"),
        CheckConstraint("settlement <> 'outside' OR num_nonnulls(external_ref, currency, amount, amount_paid) = 4",
                        name="paid_outside"),
        CheckConstraint("settlement <> 'outside' OR amount_paid < amount OR paid_on IS NOT NULL", name="paid_on"),
        Index("uq_import_row_key", "site_id", "product_id", "ref_clean", "start_date", unique=True,
              postgresql_where=text("result IN ('created', 'waiting')"), postgresql_nulls_not_distinct=True),
        Index("ix_import_row_batch_id", "batch_id"),
        Index("ix_import_row_source_client", "source_client"),
        Index("ix_import_row_entitlement_id", "entitlement_id"),
    )

    id: Mapped[str] = _id()
    batch_id: Mapped[str] = _ref("contracts.import_batch.id", nullable=False)
    row_number: Mapped[int] = _col(Integer, nullable=False)
    situation: Mapped[str] = _col(String(20), nullable=False)
    result: Mapped[str] = _col(String(12), nullable=False)
    client_product_id: Mapped[str | None] = _ref("clients.client_product.id")  # as it was, even if later archived
    site_id: Mapped[str | None] = _ref("clients.client_site.id")
    product_id: Mapped[str | None] = _ref("clients.product_ref.id")
    ref_clean: Mapped[str] = _col(String(100), nullable=False, default="", server_default="")
    start_date: Mapped[dt.date | None] = _col(Date)
    agreement_line_id: Mapped[str | None] = _ref("contracts.agreement_line.id")
    entitlement_id: Mapped[str | None] = _ref("contracts.entitlement.id")
    source_client: Mapped[str] = _col(String(255), nullable=False)
    source_site: Mapped[str] = _col(String(255), nullable=False)
    payload_hash: Mapped[str] = _col(String(64), nullable=False)
    external_ref: Mapped[str | None] = _col(String(100))  # an invoice number of HRFlow, or a reference outside it
    currency: Mapped[str | None] = _col(String(3))
    amount: Mapped[decimal.Decimal | None] = _money()
    amount_paid: Mapped[decimal.Decimal | None] = _money()
    paid_on: Mapped[dt.date | None] = _col(Date)
    settlement: Mapped[str | None] = _col(String(16))


class AgreementNumber(Base):
    """The last contract number of each year (app/contracts/numbering.py). Not audited: the number is, on the contract."""

    __tablename__ = "agreement_number"
    __table_args__ = _table()

    year: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    last: Mapped[int] = mapped_column(Integer, nullable=False)


class BillingRequest(_Versioned, Base):
    """One "ask for invoice" (or "ask to link") sent to HRFlow. `version` is the message's record version."""

    __tablename__ = "billing_request"
    __table_args__ = _table(
        CheckConstraint(one_of("kind", BILLING_KINDS), name="kind"),
        CheckConstraint(one_of("state", BILLING_STATES), name="state"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency"),
        CheckConstraint(f"(kind = 'existing_invoice') = (existing_invoice_number IS NOT NULL) AND "
                        f"(existing_invoice_number IS NULL OR {written('existing_invoice_number')})", name="existing"),
        # Who at HRFlow refused or withdrew, or whose cancel Finance confirmed
        CheckConstraint("CASE WHEN state = 'open' THEN num_nonnulls(closed_by_name, closed_at, closed_reason) = 0 "
                        "ELSE closed_at IS NOT NULL END", name="closed"),
        CheckConstraint("num_nonnulls(cancel_asked_by, cancel_asked_at, cancel_reason) = 0 OR "
                        "(num_nonnulls(cancel_asked_by, cancel_asked_at) = 2 AND "
                        f"{written('cancel_reason')})", name="cancel"),
        Index("uq_billing_request_replaces", "replaces_id", unique=True),
        Index("ix_billing_request_agreement_id", "agreement_id"),
        Index("ix_billing_request_state", "state"),
    )

    id: Mapped[str] = _id()
    agreement_id: Mapped[str] = _ref("contracts.agreement.id", nullable=False)
    kind: Mapped[str] = _col(String(20), nullable=False)
    billed_to_id: Mapped[str] = _ref("clients.client.id", nullable=False)
    currency: Mapped[str] = _col(String(3), nullable=False)
    existing_invoice_number: Mapped[str | None] = _col(String(50))  # as sent: may correct what was imported
    note: Mapped[str | None] = _col(Text, rule=Rule.TEXT)
    replaces_id: Mapped[str | None] = _ref("contracts.billing_request.id")  # the refused request this one follows
    state: Mapped[str] = _col(String(10), nullable=False, default="open", server_default="open")
    closed_by_name: Mapped[str | None] = _col(String(255))  # a person of HRFlow, as its message names them
    closed_at: Mapped[dt.datetime | None] = _moment()
    closed_reason: Mapped[str | None] = _col(Text, rule=Rule.TEXT)
    cancel_asked_by: Mapped[str | None] = _person()
    cancel_asked_at: Mapped[dt.datetime | None] = _moment()
    cancel_reason: Mapped[str | None] = _col(Text, rule=Rule.TEXT)
    asked_by: Mapped[str] = _person(nullable=False)
    asked_at: Mapped[dt.datetime] = _created()


class BillingRequestLine(Base):
    """One contract line as it was asked for. `live` is true until its request is refused or withdrawn: a line is in
    one live request at most."""

    __tablename__ = "billing_request_line"
    __table_args__ = _table(
        CheckConstraint("amount >= 0", name="amount"),
        CheckConstraint("period_end >= period_start", name="period"),
        Index("uq_billing_request_line_live", "agreement_line_id", unique=True, postgresql_where=text("live")),
        Index("ix_billing_request_line_request_id", "request_id"),
    )

    id: Mapped[str] = _id()
    request_id: Mapped[str] = _ref("contracts.billing_request.id", nullable=False)
    agreement_line_id: Mapped[str] = _ref("contracts.agreement_line.id", nullable=False)
    product_id: Mapped[str] = _ref("clients.product_ref.id", nullable=False)
    site_id: Mapped[str] = _ref("clients.client_site.id", nullable=False)
    description: Mapped[str] = _col(String(255), nullable=False)
    period_start: Mapped[dt.date | None] = _col(Date)
    period_end: Mapped[dt.date | None] = _col(Date)
    amount: Mapped[decimal.Decimal | None] = _money()  # empty only when an existing invoice is linked
    live: Mapped[bool] = _col(Boolean, nullable=False, default=True, server_default=true())


class InvoiceRef(Base):
    """The copy of Finance's state of one request, replaced whole by each newer `billing.state`. Changed only by that
    message. `source_version` is HRFlow's version of what is held here."""

    __tablename__ = "invoice_ref"
    __table_args__ = _table(
        CheckConstraint(one_of("state", INVOICE_REF_STATES), name="state"),
        CheckConstraint(one_of("status", INVOICE_STATUSES), name="status"),
        CheckConstraint("num_nonnulls(invoice_number, status, currency, total, paid, withheld, open_amount) IN (0, 7)",
                        name="invoice"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency"),
    )

    request_id: Mapped[str] = _col(String(36), ForeignKey("contracts.billing_request.id"), rule=Rule.KEY,
                                   primary_key=True)
    state: Mapped[str] = _col(String(16), nullable=False)
    invoice_number: Mapped[str | None] = _col(String(50))
    status: Mapped[str | None] = _col(String(16))
    issue_date: Mapped[dt.date | None] = _col(Date)
    due_date: Mapped[dt.date | None] = _col(Date)
    currency: Mapped[str | None] = _col(String(3))
    total: Mapped[decimal.Decimal | None] = _money()
    paid: Mapped[decimal.Decimal | None] = _money()
    withheld: Mapped[decimal.Decimal | None] = _money()
    open_amount: Mapped[decimal.Decimal | None] = _money()
    payments: Mapped[list] = _col(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    previous_numbers: Mapped[list] = _col(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    source_version: Mapped[int] = _col(BigInteger, rule=Rule.KEY, nullable=False)
    received_at: Mapped[dt.datetime] = _col(DateTime(timezone=True), rule=Rule.KEY, nullable=False,
                                            server_default=func.now())


class PaymentAlert(_Versioned, Base):
    """A reversed payment, open until a manager notes it with a reason. Cover does not stop."""

    __tablename__ = "payment_alert"
    __table_args__ = _table(
        UniqueConstraint("request_id", "payment_id", name="uq_payment_alert_payment"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency"),
        CheckConstraint("num_nonnulls(noted_by, noted_at, noted_reason) = 0 OR "
                        f"(num_nonnulls(noted_by, noted_at) = 2 AND {written('noted_reason')})", name="noted"),
    )

    id: Mapped[str] = _id()
    request_id: Mapped[str] = _ref("contracts.billing_request.id", nullable=False)
    payment_id: Mapped[str] = _col(String(64), nullable=False)  # HRFlow's id of the receipt, as the message has it
    amount: Mapped[decimal.Decimal] = _money(nullable=False)
    currency: Mapped[str] = _col(String(3), nullable=False)
    reversed_on: Mapped[dt.date | None] = _col(Date)
    raised_at: Mapped[dt.datetime] = _created()
    noted_by: Mapped[str | None] = _person()
    noted_at: Mapped[dt.datetime | None] = _moment()
    noted_reason: Mapped[str | None] = _col(Text, rule=Rule.DECISION)
    resolved_at: Mapped[dt.datetime | None] = _moment()  # paid again, as a later billing.state says: no person decides it


class HourlyRate(_Versioned, Base):
    """The price of one hour of work no contract covers, before tax, one for each currency (M10, D-095). It only fills
    in the price form: an offer keeps the rate it was made with."""

    __tablename__ = "hourly_rate"
    __table_args__ = _table(
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency"),
        CheckConstraint("rate > 0", name="rate"),
    )

    currency: Mapped[str] = _col(String(3), rule=Rule.KEY, primary_key=True)
    rate: Mapped[decimal.Decimal] = _money(nullable=False)
    set_by: Mapped[str] = _person(nullable=False)
    set_at: Mapped[dt.datetime] = _moment(nullable=False)

