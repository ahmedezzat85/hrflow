"""Tables of the desk module for tickets (TKT-0, the base of M9).

- **A ticket carries its client**, so moving a duplicate client (CON-12) moves its tickets (app/desk/client_guard.py).
  Its site and product line stay as they were logged: a joined site keeps its tickets, as it keeps its cover.
- **The product is the client's product line.** A ticket without a client or a line is "to confirm"; the database
  refuses to close it like that.
- **The thread and the history are add-only.** The runtime login cannot change or delete messages, events, file links
  or mentions, and cannot delete a ticket or a notice.
- **Typed text never reaches the audit or a log:** titles, descriptions, messages and notes are `Rule.TEXT`.
"""
import datetime as dt
import uuid

from sqlalchemy import (BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer,
                        String, Text, UniqueConstraint, func, text)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.service.audit import Rule

PHONE, EMAIL, CHAT, INTERNAL = "phone", "email", "chat", "internal"
CAME_BY = (PHONE, EMAIL, CHAT, INTERNAL)
# The type on screen, with "planned work" told apart as the cover check needs it (the values of contracts).
PROBLEM, REQUEST, UPGRADE, INSTALLATION = "problem", "request", "upgrade", "installation"
TICKET_WORK_KINDS = (PROBLEM, REQUEST, UPGRADE, INSTALLATION)
CRITICAL, HIGH, NORMAL_PRIORITY = "critical", "high", "normal"
TICKET_PRIORITIES = (CRITICAL, HIGH, NORMAL_PRIORITY)
NEW, OPEN, WAITING, RESOLVED, CLOSED = "new", "open", "waiting", "resolved", "closed"
STATUSES = (NEW, OPEN, WAITING, RESOLVED, CLOSED)
WAIT_REASONS = ("client_reply", "price_or_payment", "remote_access")
DUPLICATE = "duplicate"
CLOSE_REASONS = ("solved", DUPLICATE, "client_declined", "not_our_work", "no_answer", "cancelled")
CLIENT_SIDE, TEAM_SIDE = "client", "team"
CHANNELS = (CLIENT_SIDE, TEAM_SIDE)
IN, OUT = "in", "out"
DIRECTIONS = (IN, OUT)
NEW_TICKET, ASSIGNED, MENTIONED, WAITING_REMINDER = "new_ticket", "assigned", "mentioned", "waiting_reminder"
DEADLINE_NEAR, DEADLINE_MISSED = "deadline_near", "deadline_missed"
PRICE_REMINDER = "price_reminder"
NOTICE_KINDS = (NEW_TICKET, ASSIGNED, MENTIONED, WAITING_REMINDER, DEADLINE_NEAR, DEADLINE_MISSED,
                PRICE_REMINDER)
FIRST_REPLY, SOLUTION = "first_reply", "solution"
CLOCKS = (FIRST_REPLY, SOLUTION)
# Why a solution clock stood still: the waiting reasons, and the time a reopened ticket was resolved.
PAUSE_REASONS = (*WAIT_REASONS, "resolved")


def _col(*args, rule: Rule = Rule.VALUE, **kw):
    return mapped_column(*args, info={"audit": rule}, **kw)


def _one_of(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _written(column: str) -> str:
    return f"NULLIF(btrim({column}, E' \\t\\r\\n'), '') IS NOT NULL"


def _id():
    return _col(String(36), rule=Rule.KEY, primary_key=True, default=lambda: str(uuid.uuid4()))


def _ref(target: str, **kw):
    return _col(String(36), ForeignKey(target), **kw)


def _moment(rule: Rule = Rule.KEY):
    """The time of the write itself, so entries of one transaction keep their order."""
    return _col(DateTime(timezone=True), rule=rule, nullable=False, server_default=func.clock_timestamp())


class Ticket(Base):
    """One request for help. `status_since` is when it got its status: how long it has been open or waiting, the day a
    resolved one closes from, and the order of the done ones."""

    __tablename__ = "ticket"
    __table_args__ = (
        UniqueConstraint("number", name="uq_ticket_number"),
        # Checked at the commit: a moved client's sites and tickets change their client in one transaction.
        ForeignKeyConstraint(["site_id", "client_id"], ["clients.client_site.id", "clients.client_site.client_id"],
                             name="fk_ticket_site_of_client", deferrable=True, initially="DEFERRED"),
        ForeignKeyConstraint(["client_product_id", "site_id"],
                             ["clients.client_product.id", "clients.client_product.site_id"],
                             name="fk_ticket_line_at_site"),
        CheckConstraint(_written("title"), name="title"),
        CheckConstraint(_one_of("came_by", CAME_BY), name="came_by"),
        CheckConstraint(_one_of("work_kind", TICKET_WORK_KINDS), name="work_kind"),
        CheckConstraint(_one_of("priority", TICKET_PRIORITIES), name="priority"),
        CheckConstraint(_one_of("status", STATUSES), name="status"),
        CheckConstraint(_one_of("wait_reason", WAIT_REASONS), name="wait_reason"),
        CheckConstraint("(status = 'waiting') = (wait_reason IS NOT NULL)", name="waiting"),
        CheckConstraint(_one_of("close_reason", CLOSE_REASONS), name="close_reason"),
        CheckConstraint("(status = 'closed') = (close_reason IS NOT NULL)", name="closed"),
        CheckConstraint("COALESCE(close_reason = 'duplicate', false) = (duplicate_of_id IS NOT NULL) "
                        "AND duplicate_of_id <> id", name="duplicate"),
        CheckConstraint("linked_to_id <> id", name="linked"),
        CheckConstraint("status <> 'new' OR owner_id IS NULL", name="new_owner"),
        CheckConstraint("(site_id IS NULL OR client_id IS NOT NULL) AND "
                        "(client_product_id IS NULL OR site_id IS NOT NULL)", name="place"),
        CheckConstraint("status <> 'closed' OR client_product_id IS NOT NULL", name="to_confirm"),
        CheckConstraint("coverage_decision_id IS NULL OR client_product_id IS NOT NULL", name="decision"),
        Index("ix_ticket_client_id", "client_id"),
        Index("ix_ticket_site_id", "site_id"),
        Index("ix_ticket_client_product_id", "client_product_id"),
        Index("ix_ticket_linked_to_id", "linked_to_id"),
        Index("ix_ticket_status_owner_id", "status", "owner_id"),
        Index("ix_ticket_shared_fault_id", "shared_fault_id"),
        {"schema": "desk"},
    )

    id: Mapped[str] = _id()
    number: Mapped[str] = _col(String(20), nullable=False)  # app.desk.numbering
    client_id: Mapped[str | None] = _ref("clients.client.id")
    site_id: Mapped[str | None] = _col(String(36))
    client_product_id: Mapped[str | None] = _col(String(36))
    title: Mapped[str] = _col(String(200), rule=Rule.TEXT, nullable=False)
    description: Mapped[str | None] = _col(Text, rule=Rule.TEXT)
    came_by: Mapped[str] = _col(String(8), nullable=False)
    work_kind: Mapped[str] = _col(String(12), nullable=False)
    priority: Mapped[str] = _col(String(8), nullable=False)
    status: Mapped[str] = _col(String(8), nullable=False, default=NEW, server_default=NEW)
    status_since: Mapped[dt.datetime] = _moment(Rule.VALUE)
    wait_reason: Mapped[str | None] = _col(String(20))
    close_reason: Mapped[str | None] = _col(String(20))
    duplicate_of_id: Mapped[str | None] = _ref("desk.ticket.id")
    linked_to_id: Mapped[str | None] = _ref("desk.ticket.id")  # the earlier one this follows up (TKT-4)
    shared_fault_id: Mapped[str | None] = _ref("desk.shared_fault.id")  # one fault at several clients (OPS-3)
    owner_id: Mapped[str | None] = _col(String(64))  # a person's id at HRFlow
    first_contact_at: Mapped[dt.datetime] = _col(DateTime(timezone=True), nullable=False)
    contact_id: Mapped[str | None] = _ref("clients.client_contact.id")  # who contacted us
    authorised_at: Mapped[dt.datetime | None] = _col(DateTime(timezone=True))  # work may start since (SLA-1)
    coverage_decision_id: Mapped[str | None] = _ref("contracts.coverage_decision.id")  # the latest answer
    # paused by a manager until a reversed payment is made again (M10-5)
    held: Mapped[bool] = _col(Boolean, nullable=False, default=False, server_default=text("false"))
    version: Mapped[int] = _col(Integer, rule=Rule.KEY, nullable=False, server_default=text("1"))
    created_at: Mapped[dt.datetime] = _col(DateTime(timezone=True), rule=Rule.KEY, nullable=False,
                                           server_default=func.now())
    created_by: Mapped[str] = _col(String(64), rule=Rule.KEY, nullable=False)

    __mapper_args__ = {"version_id_col": version}


class TicketMessage(Base):
    """One entry of the client conversation (in or out) or of the team discussion. `text` is empty only for an entry
    that carries a file; the code that writes it sees to that."""

    __tablename__ = "ticket_message"
    __table_args__ = (
        UniqueConstraint("id", "ticket_id", name="uq_ticket_message_id_ticket_id"),  # for ticket_file
        CheckConstraint(_one_of("channel", CHANNELS), name="channel"),
        CheckConstraint(_one_of("direction", DIRECTIONS), name="direction"),
        CheckConstraint("(channel = 'client') = (direction IS NOT NULL)", name="side"),
        CheckConstraint("text IS NULL OR " + _written("text"), name="text"),
        Index("ix_ticket_message_ticket_id_sent_at", "ticket_id", "sent_at"),
        {"schema": "desk"},
    )

    id: Mapped[str] = _id()
    ticket_id: Mapped[str] = _ref("desk.ticket.id", nullable=False)
    channel: Mapped[str] = _col(String(6), nullable=False)
    direction: Mapped[str | None] = _col(String(3))
    text: Mapped[str | None] = _col(Text, rule=Rule.TEXT)
    sent_at: Mapped[dt.datetime] = _moment()  # when it was marked as sent, logged or posted
    author_id: Mapped[str] = _col(String(64), nullable=False)


class TicketEvent(Base):
    """One line of a ticket's history. `detail` holds codes and ids only, as it is audited; anything a person typed (a
    note, a reason) goes in `note`. `actor_id` is empty when the system did it."""

    __tablename__ = "ticket_event"
    __table_args__ = (
        CheckConstraint(_written("kind"), name="kind"),
        Index("ix_ticket_event_ticket_id_at", "ticket_id", "at"),
        {"schema": "desk"},
    )

    id: Mapped[str] = _id()
    ticket_id: Mapped[str] = _ref("desk.ticket.id", nullable=False)
    kind: Mapped[str] = _col(String(30), nullable=False)
    detail: Mapped[dict] = _col(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    note: Mapped[str | None] = _col(Text, rule=Rule.TEXT)
    at: Mapped[dt.datetime] = _moment()
    actor_id: Mapped[str | None] = _col(String(64))


class TicketFile(Base):
    """A stored file of a ticket, or of one of its messages. A purge removes the bytes through app/service/files.py;
    this row stays."""

    __tablename__ = "ticket_file"
    __table_args__ = (
        UniqueConstraint("stored_file_id", name="uq_ticket_file_stored_file_id"),
        ForeignKeyConstraint(["message_id", "ticket_id"],
                             ["desk.ticket_message.id", "desk.ticket_message.ticket_id"],
                             name="fk_ticket_file_message"),
        CheckConstraint("no_patient_details", name="no_patient_details"),
        Index("ix_ticket_file_ticket_id", "ticket_id"),
        {"schema": "desk"},
    )

    id: Mapped[str] = _id()
    ticket_id: Mapped[str] = _ref("desk.ticket.id", nullable=False)
    message_id: Mapped[str | None] = _col(String(36))
    stored_file_id: Mapped[str] = _ref("service.stored_file.id", nullable=False)
    no_patient_details: Mapped[bool] = _col(Boolean, nullable=False)  # the uploader's tick
    added_at: Mapped[dt.datetime] = _moment()
    added_by: Mapped[str] = _col(String(64), rule=Rule.KEY, nullable=False)


class Mention(Base):
    """A colleague named with "@" in a team message."""

    __tablename__ = "mention"
    __table_args__ = (
        UniqueConstraint("message_id", "person_id", name="uq_mention_message_id_person_id"),
        {"schema": "desk"},
    )

    id: Mapped[str] = _id()
    message_id: Mapped[str] = _ref("desk.ticket_message.id", nullable=False)
    person_id: Mapped[str] = _col(String(64), nullable=False)


class Notice(Base):
    """Something one person is told about a ticket, in the app. Unread until `read_at` is set."""

    __tablename__ = "notice"
    __table_args__ = (
        CheckConstraint(_one_of("kind", NOTICE_KINDS), name="kind"),
        Index("ix_notice_person_id_read_at", "person_id", "read_at"),
        Index("ix_notice_ticket_id_kind", "ticket_id", "kind"),
        CheckConstraint(_one_of("clock", CLOCKS), name="clock"),
        CheckConstraint("(kind IN ('deadline_near', 'deadline_missed')) = (clock IS NOT NULL) "
                        "AND (clock IS NULL) = (target_minutes IS NULL)", name="deadline"),
        # One person is told once of one target of one clock.
        Index("uq_notice_deadline", "person_id", "ticket_id", "kind", "clock", "target_minutes", unique=True,
              postgresql_where=text("clock IS NOT NULL")),
        {"schema": "desk"},
    )

    id: Mapped[str] = _id()
    person_id: Mapped[str] = _col(String(64), nullable=False)
    ticket_id: Mapped[str] = _ref("desk.ticket.id", nullable=False)
    kind: Mapped[str] = _col(String(20), nullable=False)
    created_at: Mapped[dt.datetime] = _moment()
    read_at: Mapped[dt.datetime | None] = _col(DateTime(timezone=True))
    clock: Mapped[str | None] = _col(String(12))  # of a deadline notice
    target_minutes: Mapped[int | None] = _col(Integer)


class TicketClock(Base):
    """The deadlines of one ticket (SLA-1): the targets it was opened under, copied for every priority, and when each
    clock stopped. Nothing here changes while a clock runs (app/desk/clocks.py)."""

    __tablename__ = "ticket_clock"
    __table_args__ = {"schema": "desk"}

    ticket_id: Mapped[str] = _col(String(36), ForeignKey("desk.ticket.id"), rule=Rule.KEY, primary_key=True)
    line_id: Mapped[str | None] = _col(String(36))  # the product line and contract the targets came from
    agreement_id: Mapped[str | None] = _col(String(36))
    critical_first: Mapped[int] = _col(Integer, nullable=False)  # minutes
    critical_solution: Mapped[int] = _col(Integer, nullable=False)
    high_first: Mapped[int] = _col(Integer, nullable=False)
    high_solution: Mapped[int] = _col(Integer, nullable=False)
    normal_first: Mapped[int] = _col(Integer, nullable=False)
    normal_solution: Mapped[int] = _col(Integer, nullable=False)
    first_reply_at: Mapped[dt.datetime | None] = _col(DateTime(timezone=True))  # the first reply clock stopped
    replied: Mapped[bool] = _col(Boolean, nullable=False, default=False, server_default=text("false"))  # by a reply
    # Kept when a clock stops, so a later change of hours or holidays does not change what happened.
    first_reply_due_at: Mapped[dt.datetime | None] = _col(DateTime(timezone=True))
    solved_at: Mapped[dt.datetime | None] = _col(DateTime(timezone=True))
    solution_due_at: Mapped[dt.datetime | None] = _col(DateTime(timezone=True))


class TicketPause(Base):
    """A time the solution clock stood still. At most one of a ticket is still open."""

    __tablename__ = "ticket_pause"
    __table_args__ = (
        CheckConstraint(_one_of("reason", PAUSE_REASONS), name="reason"),
        Index("ix_ticket_pause_ticket_id", "ticket_id"),
        Index("uq_ticket_pause_open", "ticket_id", unique=True, postgresql_where=text("ended_at IS NULL")),
        {"schema": "desk"},
    )

    id: Mapped[str] = _id()
    ticket_id: Mapped[str] = _ref("desk.ticket.id", nullable=False)
    reason: Mapped[str] = _col(String(20), nullable=False)
    started_at: Mapped[dt.datetime] = _col(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[dt.datetime | None] = _col(DateTime(timezone=True))


class TicketNumber(Base):
    """The counter of ticket numbers, one row a year (app/desk/numbering.py)."""

    __tablename__ = "ticket_number"
    __table_args__ = {"schema": "desk"}

    year: Mapped[int] = _col(Integer, rule=Rule.KEY, primary_key=True, autoincrement=False)
    last: Mapped[int] = _col(BigInteger, nullable=False)
