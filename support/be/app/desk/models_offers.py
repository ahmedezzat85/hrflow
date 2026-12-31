"""The table of the desk module for the price offered on a ticket (M10-4: PAY-1).

One row is one price sent to the client: what was offered, what was sent, and the answer. The money itself is in
contracts, in the agreement the row points to. A price sent again makes a new row; the old one stays as withdrawn.
"""
import datetime as dt
import decimal

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, Index, Integer, Numeric, String, Text, text
from sqlalchemy.orm import Mapped

from app.db import Base
from app.desk.models_tickets import _col, _id, _one_of, _ref, _written
from app.service.audit import Rule

HOURS, FIXED, ANNUAL = "hours", "fixed", "annual"
OFFER_KINDS = (HOURS, FIXED, ANNUAL)
SENT, ACCEPTED, DECLINED, WITHDRAWN = "sent", "accepted", "declined", "withdrawn"
OFFER_STATES = (SENT, ACCEPTED, DECLINED, WITHDRAWN)
ANSWERED_HOW = ("phone", "email", "chat", "in_person")


class TicketOffer(Base):
    __tablename__ = "ticket_offer"
    __table_args__ = (
        CheckConstraint(_one_of("kind", OFFER_KINDS), name="kind"),
        CheckConstraint(_one_of("state", OFFER_STATES), name="state"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency"),
        CheckConstraint("amount > 0 AND (rate IS NULL OR rate > 0)", name="amounts"),
        CheckConstraint("(kind = 'hours') = (hours IS NOT NULL AND rate IS NOT NULL) AND (hours IS NULL OR hours > 0)",
                        name="hours"),
        CheckConstraint("kind = 'hours' OR NOT extra", name="extra"),
        CheckConstraint("(kind = 'annual') = (cover_starts IS NOT NULL)", name="cover_starts"),
        CheckConstraint(_written("message"), name="message"),
        CheckConstraint(_one_of("answered_how", ANSWERED_HOW), name="answered_how"),
        CheckConstraint("state <> 'accepted' OR (agreement_id IS NOT NULL AND (after_work OR (answered_at IS NOT NULL "
                        "AND answered_how IS NOT NULL AND " + _written("answered_name") + ")))", name="accepted"),
        Index("ix_ticket_offer_ticket_id", "ticket_id"),
        Index("ix_ticket_offer_agreement_id", "agreement_id"),
        # One price waits for an answer at a time, and one question for more hours.
        Index("uq_ticket_offer_sent", "ticket_id", "extra", unique=True, postgresql_where=text("state = 'sent'")),
        {"schema": "desk"},
    )

    id: Mapped[str] = _id()  # made by the browser; also the id of the reply and of the invoice request
    ticket_id: Mapped[str] = _ref("desk.ticket.id", nullable=False)
    client_product_id: Mapped[str] = _ref("clients.client_product.id", nullable=False)
    kind: Mapped[str] = _col(String(8), nullable=False)
    extra: Mapped[bool] = _col(Boolean, nullable=False, default=False)  # more hours on an accepted price
    hours: Mapped[int | None] = _col(Integer)
    rate: Mapped[decimal.Decimal | None] = _col(Numeric(14, 2))
    amount: Mapped[decimal.Decimal] = _col(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = _col(String(3), nullable=False)
    billed_to_id: Mapped[str] = _ref("clients.client.id", nullable=False)
    cover_starts: Mapped[dt.date | None] = _col(Date)
    message: Mapped[str] = _col(Text, rule=Rule.TEXT, nullable=False)  # what the client was told
    state: Mapped[str] = _col(String(10), nullable=False, default=SENT)
    sent_by: Mapped[str] = _col(String(64), nullable=False)  # a person's id at HRFlow
    sent_at: Mapped[dt.datetime] = _col(DateTime(timezone=True), nullable=False)
    answered_name: Mapped[str | None] = _col(String(200), rule=Rule.TEXT)  # who said yes or no, as typed
    answered_how: Mapped[str | None] = _col(String(10))
    answered_at: Mapped[dt.datetime | None] = _col(DateTime(timezone=True))
    recorded_by: Mapped[str | None] = _col(String(64))
    agreement_id: Mapped[str | None] = _ref("contracts.agreement.id")
    # a critical job, priced after the work: nobody has to accept it (M10-5)
    after_work: Mapped[bool] = _col(Boolean, nullable=False, default=False, server_default=text("false"))
