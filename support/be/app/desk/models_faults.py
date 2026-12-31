"""Tables of the desk module for incident reports and shared faults (OPS-3).

- **A report belongs to one ticket,** and so to one client. A shared fault is the only desk record without a client:
  its tickets carry theirs, and keep their own clocks and reports (`Ticket.shared_fault_id`).
- Typed text never reaches the audit or a log.
"""
import datetime as dt

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.service.audit import Rule


def _col(*args, rule: Rule = Rule.VALUE, **kw):
    return mapped_column(*args, info={"audit": rule}, **kw)


def _typed():
    return _col(Text, rule=Rule.TEXT)


class SharedFault(Base):
    """One fault that hits several clients. Its number on screen is SF-001. What is written here is copied to clients,
    so it never names one (app/desk/naming.py)."""

    __tablename__ = "shared_fault"
    __table_args__ = (UniqueConstraint("seq", name="uq_shared_fault_seq"), {"schema": "desk"})

    id: Mapped[str] = _col(String(36), rule=Rule.KEY, primary_key=True)  # made by the browser
    seq: Mapped[int] = _col(Integer, rule=Rule.KEY, nullable=False)
    title: Mapped[str] = _col(String(200), rule=Rule.TEXT, nullable=False)
    product_id: Mapped[str] = _col(String(36), nullable=False)  # a product HRFlow sells
    lead_id: Mapped[str] = _col(String(64), nullable=False)  # a person's id at HRFlow
    summary: Mapped[str | None] = _typed()  # the cause report
    cause: Mapped[str | None] = _typed()
    fix: Mapped[str | None] = _typed()
    actions: Mapped[str | None] = _typed()
    version: Mapped[int] = _col(Integer, rule=Rule.KEY, nullable=False, server_default=text("1"))
    created_at: Mapped[dt.datetime] = _col(DateTime(timezone=True), rule=Rule.KEY, nullable=False,
                                           server_default=func.now())
    created_by: Mapped[str] = _col(String(64), rule=Rule.KEY, nullable=False)

    __mapper_args__ = {"version_id_col": version}

    @property
    def number(self) -> str:
        return f"SF-{self.seq:03d}"


class IncidentReport(Base):
    """What happened on one ticket. A row may hold only the cause and fix copied from its shared fault: it counts as a
    report once impact, cause and fix are all written (app/desk/reports.py)."""

    __tablename__ = "incident_report"
    __table_args__ = {"schema": "desk"}

    ticket_id: Mapped[str] = _col(String(36), ForeignKey("desk.ticket.id"), rule=Rule.KEY, primary_key=True)
    impact: Mapped[str | None] = _typed()
    timeline: Mapped[str | None] = _typed()
    cause: Mapped[str | None] = _typed()
    fix: Mapped[str | None] = _typed()
    follow_up: Mapped[str | None] = _typed()
    started_at: Mapped[dt.datetime | None] = _col(DateTime(timezone=True))
    fixed_at: Mapped[dt.datetime | None] = _col(DateTime(timezone=True))
    version: Mapped[int] = _col(Integer, rule=Rule.KEY, nullable=False, server_default=text("1"))

    __mapper_args__ = {"version_id_col": version}
