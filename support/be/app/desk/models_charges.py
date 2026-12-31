"""The tables of the desk module for manager decisions (M10-5: PAY-2).

- A **charge** is what a ticket owes for work that started, or was done, before its money: a critical fault, a trusted
  client, a manager's release, or a payment that was reversed. It is never deleted. Whether it is still unpaid is read
  from where the money stands in contracts; only a waiver and the decision after a reversal are kept here.
- A **trusted limit** is how much unpaid work one client may have in one currency before work waits for its money.
"""
import datetime as dt
import decimal

from sqlalchemy import (Boolean, CheckConstraint, Date, DateTime, Index, Integer, Numeric, String, Text, UniqueConstraint,
                        text)
from sqlalchemy.orm import Mapped

from app.db import Base
from app.desk.models_tickets import _col, _id, _moment, _one_of, _ref, _written
from app.service.audit import Rule

CRITICAL_WORK, TRUSTED, RELEASE, REVERSED = "critical", "trusted", "release", "reversed"
BASES = (CRITICAL_WORK, TRUSTED, RELEASE, REVERSED)
CONTINUE, PAUSE = "continue", "pause"
CHOICES = (CONTINUE, PAUSE)


class Charge(Base):
    __tablename__ = "charge"
    __table_args__ = (
        CheckConstraint(_one_of("basis", BASES), name="basis"),
        CheckConstraint("offer_id IS NOT NULL OR basis = 'critical'", name="offer"),
        CheckConstraint("num_nonnulls(waived_by, waived_at, waived_reason) = 0 OR "
                        f"(num_nonnulls(waived_by, waived_at) = 2 AND {_written('waived_reason')})", name="waived"),
        CheckConstraint(_one_of("reversal_choice", CHOICES), name="choice"),
        CheckConstraint("reversal_choice IS NULL OR (reversed_at IS NOT NULL AND num_nonnulls(chosen_by, chosen_at) = 2 "
                        f"AND {_written('chosen_reason')})", name="chosen"),
        UniqueConstraint("offer_id", name="uq_charge_offer_id"),
        Index("ix_charge_ticket_id", "ticket_id"),
        Index("ix_charge_client_id", "client_id"),
        # A critical job waits for one price.
        Index("uq_charge_unpriced", "ticket_id", unique=True, postgresql_where=text("offer_id IS NULL AND waived_at IS NULL AND dropped_at IS NULL")),
        {"schema": "desk"},
    )

    id: Mapped[str] = _id()
    ticket_id: Mapped[str] = _ref("desk.ticket.id", nullable=False)
    client_id: Mapped[str] = _ref("clients.client.id", nullable=False)  # whose limit it counts against
    offer_id: Mapped[str | None] = _ref("desk.ticket_offer.id")  # empty: a critical job, to be priced
    basis: Mapped[str] = _col(String(10), nullable=False)
    extra: Mapped[bool] = _col(Boolean, nullable=False, server_default=text("false"))  # to price: more hours only
    dropped_at: Mapped[dt.datetime | None] = _col(DateTime(timezone=True))  # no work done, and another price accepted
    created_at: Mapped[dt.datetime] = _moment(Rule.VALUE)
    settle_by: Mapped[dt.date] = _col(Date, nullable=False)
    waived_by: Mapped[str | None] = _col(String(64))
    waived_at: Mapped[dt.datetime | None] = _col(DateTime(timezone=True))
    waived_reason: Mapped[str | None] = _col(Text, rule=Rule.DECISION)
    reversed_at: Mapped[dt.datetime | None] = _col(DateTime(timezone=True))  # empty again once paid again
    reversal_choice: Mapped[str | None] = _col(String(8))
    chosen_by: Mapped[str | None] = _col(String(64))
    chosen_at: Mapped[dt.datetime | None] = _col(DateTime(timezone=True))
    chosen_reason: Mapped[str | None] = _col(Text, rule=Rule.TEXT)
    version: Mapped[int] = _col(Integer, rule=Rule.KEY, nullable=False, server_default=text("1"))

    __mapper_args__ = {"version_id_col": version}


class TrustedLimit(Base):
    __tablename__ = "trusted_limit"
    __table_args__ = (
        UniqueConstraint("client_id", "currency", name="uq_trusted_limit_client_id"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency"),
        CheckConstraint("amount >= 0", name="amount"),  # zero: no longer trusted
        CheckConstraint(_written("reason"), name="reason"),
        {"schema": "desk"},
    )

    id: Mapped[str] = _id()
    client_id: Mapped[str] = _ref("clients.client.id", nullable=False)
    currency: Mapped[str] = _col(String(3), nullable=False)
    amount: Mapped[decimal.Decimal] = _col(Numeric(14, 2), rule=Rule.DECISION, nullable=False)
    reason: Mapped[str] = _col(Text, rule=Rule.DECISION, nullable=False)
    set_by: Mapped[str] = _col(String(64), nullable=False)
    set_at: Mapped[dt.datetime] = _col(DateTime(timezone=True), nullable=False)
    version: Mapped[int] = _col(Integer, rule=Rule.KEY, nullable=False, server_default=text("1"))

    __mapper_args__ = {"version_id_col": version}
