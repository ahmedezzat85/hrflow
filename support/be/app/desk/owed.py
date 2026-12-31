"""What is owed for work that started before its money (M10-5: PAY-2), as far as the clocks, the price of a ticket and
a client's limit need it. The decisions about it are in app/desk/charges.py.

A charge is **unpaid** until it is waived, its money has come in full, or its price is taken back. A trusted client's
limit counts all its unpaid charges in one currency, so paying, cancelling and waiving each free it.
"""
import datetime as dt
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.contracts import api as contracts
from app.desk.models_charges import CRITICAL_WORK, TRUSTED, Charge, TrustedLimit
from app.desk.models_offers import ACCEPTED, TicketOffer
from app.desk.models_sessions import WorkSession
from app.desk.models_tickets import CLOSED, CRITICAL, Ticket

SETTLE_DAYS = 7


@dataclass(frozen=True)
class Owed:
    charge: Charge
    offer: TicketOffer | None  # None: a critical job, to be priced
    job: object | None  # contracts.Job


def of_ticket(db: Session, ticket_id: str) -> list[Charge]:
    return list(db.scalars(select(Charge).where(Charge.ticket_id == ticket_id).order_by(Charge.created_at, Charge.id)))


def of_offer(db: Session, offer_id: str) -> Charge | None:
    return db.scalar(select(Charge).where(Charge.offer_id == offer_id))


def has_work(db: Session, ticket_id: str) -> bool:
    return db.scalar(select(exists().where(WorkSession.ticket_id == ticket_id)))


def start(db: Session, ticket: Ticket, basis: str, offer: TicketOffer | None) -> Charge:
    """The charge of this price, or of a critical job with none yet. One already there stays as it is."""
    if offer is not None:
        if (found := of_offer(db, offer.id)) is not None:
            return found
    today = dt.datetime.now(contracts.CAIRO).date()
    charge = Charge(ticket_id=ticket.id, client_id=ticket.client_id, offer_id=offer and offer.id, basis=basis,
                    settle_by=today + dt.timedelta(days=SETTLE_DAYS))
    db.add(charge)
    db.flush()
    return charge


def note_critical(db: Session, ticket: Ticket, cover_result: str) -> None:
    """A critical fault with no cover starts at once and is owed from the start, to be priced."""
    if (ticket.priority != CRITICAL or cover_result != "not_covered" or ticket.client_product_id is None
            or ticket.status == CLOSED):
        return
    if db.scalar(select(Charge.id).where(Charge.ticket_id == ticket.id, Charge.basis == CRITICAL_WORK).limit(1)):
        return
    if db.scalar(select(TicketOffer.id).where(TicketOffer.ticket_id == ticket.id, TicketOffer.state == ACCEPTED)
                 .limit(1)):
        return  # a price was accepted before it became critical
    start(db, ticket, CRITICAL_WORK, None)


def open_charges(db: Session, *where) -> list[Owed]:
    """The unpaid ones, oldest first. A fixed number of queries."""
    rows = db.execute(select(Charge, TicketOffer).outerjoin(TicketOffer, TicketOffer.id == Charge.offer_id)
                      .where(Charge.waived_at.is_(None), *where).order_by(Charge.created_at, Charge.id)).all()
    jobs = contracts.jobs(db, [offer.agreement_id for _, offer in rows if offer is not None])
    unpriced = [charge.ticket_id for charge, offer in rows if offer is None]
    worked = set(db.scalars(select(WorkSession.ticket_id).where(WorkSession.ticket_id.in_(unpriced))))
    tickets = {t.id: t for t in db.scalars(select(Ticket).where(Ticket.id.in_(unpriced)))}
    found = []
    for charge, offer in rows:
        if offer is None:
            # Nothing was done and the ticket is over, or is no longer critical: nothing is owed.
            ticket = tickets[charge.ticket_id]
            if charge.ticket_id in worked or (ticket.status != CLOSED and ticket.priority == CRITICAL):
                found.append(Owed(charge, None, None))
        elif offer.state == ACCEPTED:
            job = jobs[offer.agreement_id]
            if job.money != contracts.PAID:
                found.append(Owed(charge, offer, job))
    return found


def used(db: Session, client_id: str, currency: str) -> Decimal:
    return sum((one.offer.amount for one in open_charges(db, Charge.client_id == client_id)
                if one.offer is not None and one.offer.currency == currency), Decimal("0.00"))


def limit_of(db: Session, client_id: str, currency: str) -> TrustedLimit | None:
    return db.scalar(select(TrustedLimit).where(TrustedLimit.client_id == client_id, TrustedLimit.currency == currency)
                     .execution_options(populate_existing=True))


def trust(db: Session, ticket: Ticket, offer: TicketOffer) -> bool:
    """Reserves the price against the client's limit, when it fits. The caller holds the client's lock (`life.lock`),
    so of two prices accepted at once the second sees the first."""
    limit = limit_of(db, ticket.client_id, offer.currency)
    if limit is None or used(db, ticket.client_id, offer.currency) + offer.amount > limit.amount:
        return False
    start(db, ticket, TRUSTED, offer)
    return True


def trusted_offers(db: Session, offer_ids: list[str]) -> set[str]:
    return set(db.scalars(select(Charge.offer_id).where(Charge.offer_id.in_(offer_ids), Charge.basis == TRUSTED)))
