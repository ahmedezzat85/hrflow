"""Tables of the desk module for remote sessions (OPS-1).

A session is one spell of work on a ticket. While `ended_at` is empty its timer runs, and the database lets a person have
only one of those. A session cannot be deleted; its times can be corrected, and the ticket's history keeps the old ones.
"""
import datetime as dt

from sqlalchemy import CheckConstraint, DateTime, Index, Integer, String, Text, func, text
from sqlalchemy.orm import Mapped

from app.db import Base
from app.desk.models_tickets import _col, _id, _one_of, _ref, _written
from app.service.audit import Rule

REMOTE_DESKTOP, SCREEN_SHARE, PHONE_ONLY = "remote_desktop", "screen_share", "phone_only"
TOOLS = (REMOTE_DESKTOP, SCREEN_SHARE, PHONE_ONLY)
ONE_RUNNING = "uq_work_session_running"


class WorkSession(Base):
    __tablename__ = "work_session"
    __table_args__ = (
        CheckConstraint(_one_of("tool", TOOLS), name="tool"),
        CheckConstraint("ended_at >= started_at", name="times"),
        CheckConstraint("ended_at IS NULL OR " + _written("summary"), name="summary"),
        Index("ix_work_session_ticket_id", "ticket_id"),
        Index(ONE_RUNNING, "engineer_id", unique=True, postgresql_where=text("ended_at IS NULL")),
        {"schema": "desk"},
    )

    id: Mapped[str] = _id()  # made by the browser, so a second press starts no second session
    ticket_id: Mapped[str] = _ref("desk.ticket.id", nullable=False)
    engineer_id: Mapped[str] = _col(String(64), nullable=False)  # a person's id at HRFlow
    contact_id: Mapped[str | None] = _ref("clients.client_contact.id")
    tool: Mapped[str] = _col(String(16), nullable=False)
    started_at: Mapped[dt.datetime] = _col(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[dt.datetime | None] = _col(DateTime(timezone=True))
    summary: Mapped[str | None] = _col(Text, rule=Rule.TEXT)  # what was done
    version: Mapped[int] = _col(Integer, rule=Rule.KEY, nullable=False, server_default=text("1"))
    created_at: Mapped[dt.datetime] = _col(DateTime(timezone=True), rule=Rule.KEY, nullable=False,
                                           server_default=func.now())
    created_by: Mapped[str] = _col(String(64), rule=Rule.KEY, nullable=False)

    __mapper_args__ = {"version_id_col": version}
