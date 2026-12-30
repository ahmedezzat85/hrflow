"""Tables shared by the whole service. Only the `service` module defines tables in the `service` schema."""
import datetime as dt
import uuid

from sqlalchemy import (BigInteger, Boolean, CheckConstraint, Date, DateTime, Identity, Index, Integer, String, Text, func,
                        text)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from platform_kit.messages import InboxColumns, OutboxColumns, RecordVersionColumns

from app.db import Base
from app.service.audit import Rule


class AuditLog(Base):
    """Add-only: the runtime login has no UPDATE or DELETE right on it, and a trigger refuses both for anyone."""

    __tablename__ = "audit_log"
    __table_args__ = {"schema": "service"}

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    actor_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    actor_person_id: Mapped[str | None] = mapped_column(String(64))
    actor_service: Mapped[str | None] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    entity: Mapped[str] = mapped_column(String(128), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(128), nullable=False)
    changes: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    reason: Mapped[str | None] = mapped_column(Text)
    correlation_id: Mapped[str | None] = mapped_column(String(64))


class Outbox(OutboxColumns, Base):
    """Messages waiting to be delivered to HRFlow, written in the same transaction as the change (MSG-1)."""

    __tablename__ = "outbox"
    __outbox_schema__ = "service"


class Inbox(InboxColumns, Base):
    """Ids of every message received from HRFlow (MSG-1b)."""

    __tablename__ = "inbox"
    __outbox_schema__ = "service"


class RecordVersion(RecordVersionColumns, Base):
    """Newest version applied per HRFlow record (MSG-1b)."""

    __tablename__ = "record_version"
    __outbox_schema__ = "service"


class StoredFile(Base):
    """A file uploaded to the service (BASE-5). The bytes live in the file store under `storage_key`; this row says
    what the file is, who uploaded it, whether the scan found it clean, and to which record it belongs."""

    __tablename__ = "stored_file"
    __table_args__ = (
        Index("ix_stored_file_record", "module", "record_id"),
        Index("ix_stored_file_pending", "scan_status", "created_at"),
        {"schema": "service"},
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, info={"audit": Rule.KEY})
    module: Mapped[str] = mapped_column(String(32), nullable=False, info={"audit": Rule.VALUE})
    record_id: Mapped[str] = mapped_column(String(100), nullable=False, info={"audit": Rule.VALUE})
    display_name: Mapped[str] = mapped_column(String(200), nullable=False, info={"audit": Rule.TEXT})
    content_type: Mapped[str] = mapped_column(String(100), nullable=False, info={"audit": Rule.VALUE})
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, info={"audit": Rule.VALUE})
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, info={"audit": Rule.VALUE})
    storage_key: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, info={"audit": Rule.FILE})
    scan_status: Mapped[str] = mapped_column(String(16), nullable=False, info={"audit": Rule.VALUE})
    scanned_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), info={"audit": Rule.VALUE})
    uploaded_by: Mapped[str | None] = mapped_column(String(64), info={"audit": Rule.VALUE})
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False, info={"audit": Rule.KEY})
    deleted_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), info={"audit": Rule.VALUE})


class AppSession(Base):
    """A person's session in this service (SIGN-3a). The browser holds only a random id; this row keeps its hash.
    The person token is checked at sign-in and not kept; the renewal credential is kept encrypted, for SIGN-3b."""

    __tablename__ = "app_session"
    __table_args__ = (
        Index("ix_app_session_person_id", "person_id"),
        CheckConstraint("length(session_hash) = 64", name="session_hash"),
        {"schema": "service"},
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, info={"audit": Rule.KEY})
    session_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, info={"audit": Rule.NEVER})
    person_id: Mapped[str] = mapped_column(String(64), nullable=False, info={"audit": Rule.VALUE})
    person_name: Mapped[str] = mapped_column(String(200), nullable=False, info={"audit": Rule.TEXT})
    permissions: Mapped[list] = mapped_column(JSONB, nullable=False, info={"audit": Rule.VALUE})
    # The HRFlow areas (finance, payroll, hr, system) the person may open, from the person token; names only.
    hrflow_areas: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"),
                                               info={"audit": Rule.VALUE})
    grant_id: Mapped[str] = mapped_column(String(64), nullable=False, info={"audit": Rule.VALUE})
    renewal_credential: Mapped[str] = mapped_column(Text, nullable=False, info={"audit": Rule.SECRET})
    token_expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                          info={"audit": Rule.KEY})
    access_version: Mapped[int] = mapped_column(Integer, nullable=False, info={"audit": Rule.VALUE})
    last_action_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                        info={"audit": Rule.KEY})
    must_renew_version: Mapped[int | None] = mapped_column(Integer, info={"audit": Rule.VALUE})
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False, info={"audit": Rule.KEY})
    ended_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), info={"audit": Rule.VALUE})


class StaffRef(Base):
    """A copy of one HRFlow staff member (MSG-3a), changed only by `staff.changed` messages. `id` is the person's public id,
    the same value as `app_session.person_id`. `version` is HRFlow's version of the content held here."""

    __tablename__ = "staff_ref"
    __table_args__ = {"schema": "service"}

    id: Mapped[str] = mapped_column(String(64), primary_key=True, info={"audit": Rule.KEY})
    name: Mapped[str] = mapped_column(String(255), nullable=False, info={"audit": Rule.TEXT})
    # Not unique: when two people swap addresses in HRFlow, the messages arrive one after the other.
    email: Mapped[str] = mapped_column(String(255), nullable=False, info={"audit": Rule.TEXT})
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, info={"audit": Rule.VALUE})
    # Who may be assigned or mentioned (TKT-0b fills it). Until HRFlow has said, no.
    may_work_tickets: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"),
                                                   info={"audit": Rule.VALUE})
    version: Mapped[int] = mapped_column(BigInteger, nullable=False, info={"audit": Rule.KEY})
    received_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False, info={"audit": Rule.KEY})


class HolidayRef(Base):
    """A copy of one public holiday (MSG-3a). HRFlow always sends the whole list, so every row carries the same version and a
    `holidays.changed` message replaces them all. The last day is included."""

    __tablename__ = "holiday_ref"
    __table_args__ = (CheckConstraint("first_day <= last_day", name="days"), {"schema": "service"})

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()),
                                    info={"audit": Rule.KEY})
    name: Mapped[str] = mapped_column(String(255), nullable=False, info={"audit": Rule.VALUE})
    first_day: Mapped[dt.date] = mapped_column(Date, nullable=False, info={"audit": Rule.VALUE})
    last_day: Mapped[dt.date] = mapped_column(Date, nullable=False, info={"audit": Rule.VALUE})
    version: Mapped[int] = mapped_column(BigInteger, nullable=False, info={"audit": Rule.KEY})
    received_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False, info={"audit": Rule.KEY})
