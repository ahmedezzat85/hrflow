"""Tables shared by the whole service. Only the `service` module defines tables in the `service` schema."""
import datetime as dt

from sqlalchemy import BigInteger, DateTime, Identity, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from platform_kit.messages import InboxColumns, OutboxColumns, RecordVersionColumns

from app.db import Base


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
