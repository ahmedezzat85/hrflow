"""What is owed for work that started before its money (M10-5: PAY-2), as far as the clocks, the price of a ticket and
a client's limit need it. The decisions about it are in app/desk/charges.py.

A charge is **unpaid** until it is waived, its money has come in full, or its price is taken back. A trusted client's
limit counts all its unpaid charges in one currency, so paying, cancelling and waiving each free it.
"""
import datetime as dt
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import or_, select, union
from sqlalchemy.orm import Session

from app.contracts import api as contracts
from app.desk.models_charges import CRITICAL_WORK, TRUSTED, Charge, TrustedLimit
from app.desk.models_offers import ACCEPTED, TicketOffer
from app.desk.models_sessions import WorkSession
from app.desk.models_tickets import CLOSED, CRITICAL, Ticket, TicketEvent

SETTLE_DAYS = 7


@dataclass(frozen=True)
class Owed:
    charge: Charge
    offer: TicketOffer | None  # None: a critical job, to be priced
    job: object | None  # contracts.Job


def of_ticket(db: Session, ticket_id: str) -> list[Charge]:
    return list(db.scalars(select(Charge).where(Charge.ticket_id == ticket_id, Charge.dropped_at.is_(None))
                           .order_by(Charge.created_at, Charge.id)))


def of_offer(db: Session, offer_id: str) -> Charge | None:
    return db.scalar(select(Charge).where(Charge.offer_id == offer_id))


def worked_on(db: Session, ticket_ids) -> set[str]:
    """Those of these tickets with work done: a session, or resolved or closed as solved, also with no session and
    also when opened again since."""
    ids = list(ticket_ids)
    return set(db.scalars(union(
        select(WorkSession.ticket_id).where(WorkSession.ticket_id.in_(ids)),
        select(TicketEvent.ticket_id).where(TicketEvent.ticket_id.in_(ids), TicketEvent.kind == "resolved"),
        select(Ticket.id).where(Ticket.id.in_(ids), Ticket.close_reason == "solved"))))  # life.SOLVED


def has_work(db: Session, ticket_id: str) -> bool:
    return ticket_id in worked_on(db, [ticket_id])


def unpriced(db: Session, ticket_id: str) -> Charge | None:
    """The work on this ticket that still waits for its price: a critical job, or work whose price was taken back."""
    return db.scalar(select(Charge).where(Charge.ticket_id == ticket_id, Charge.offer_id.is_(None),
                                          Charge.basis == CRITICAL_WORK, Charge.waived_at.is_(None),
                                          Charge.dropped_at.is_(None)))


def detach(db: Session, ticket: Ticket, offer: TicketOffer) -> None:
    """A price is taken back after work was done under it: the work stays owed, to be priced, until the next accepted
    price takes it over. One charge to price covers all the work of a ticket."""
    charge = of_offer(db, offer.id)
    if charge is None or charge.waived_at is not None or not has_work(db, ticket.id):
        return
    if (waiting := unpriced(db, ticket.id)) is not None:
        waiting.extra = waiting.extra and offer.extra
    else:
        charge.offer_id, charge.basis, charge.extra = None, CRITICAL_WORK, offer.extra
    db.flush()


def _take_over(db: Session, ticket: Ticket, waiting: Charge, basis: str, offer: TicketOffer) -> Charge | None:
    """The price takes over the work waiting for one. A critical job that stopped being critical before anyone worked
    on it is not such work: it is dropped now that another price is accepted, and only now, so that until then
    resolving the ticket still lists it."""
    if ticket.priority != CRITICAL and not has_work(db, ticket.id):
        waiting.dropped_at = dt.datetime.now(dt.timezone.utc)
        db.flush()
        return None
    waiting.offer_id, waiting.basis = offer.id, basis
    db.flush()
    return waiting


def start(db: Session, ticket: Ticket, basis: str, offer: TicketOffer | None) -> Charge:
    """The charge of this price, or of a critical job with none yet. One already there stays as it is. A price takes
    over the work waiting for one of its sort: the same work is never owed twice."""
    if offer is not None:
        if (found := of_offer(db, offer.id)) is not None:
            return found
        if (waiting := unpriced(db, ticket.id)) is not None and waiting.extra == offer.extra:
            if (taken := _take_over(db, ticket, waiting, basis, offer)) is not None:
                return taken
    today = dt.datetime.now(contracts.CAIRO).date()
    charge = Charge(ticket_id=ticket.id, client_id=ticket.client_id, offer_id=offer and offer.id, basis=basis,
                    settle_by=today + dt.timedelta(days=SETTLE_DAYS))
    db.add(charge)
    db.flush()
    return charge


def note_critical(db: Session, ticket: Ticket, cover_result: str, accepted: list) -> None:
    """A critical fault with no cover starts at once and is owed from the start: under the price the client has
    accepted and not paid, or to be priced. `accepted`: (price, job) of the product's accepted prices that can still
    be paid."""
    waiting = unpriced(db, ticket.id)
    if waiting is not None:  # priced since: that price is for this work
        for offer, job in accepted:
            if offer.extra == waiting.extra and job.money != contracts.PAID and of_offer(db, offer.id) is None:
                _take_over(db, ticket, waiting, CRITICAL_WORK, offer)
                break
    if (ticket.priority != CRITICAL or cover_result != "not_covered" or ticket.client_product_id is None
            or ticket.status == CLOSED):
        return
    if accepted:
        for offer, job in accepted:
            if not job.started and job.money != contracts.PAID:
                start(db, ticket, CRITICAL_WORK, offer)
        return
    if db.scalar(select(Charge.id).outerjoin(TicketOffer, TicketOffer.id == Charge.offer_id).where(
            Charge.ticket_id == ticket.id, Charge.basis == CRITICAL_WORK, Charge.dropped_at.is_(None),
            or_(Charge.offer_id.is_(None), TicketOffer.state == ACCEPTED)).limit(1)):
        return
    start(db, ticket, CRITICAL_WORK, None)


def open_charges(db: Session, *where) -> list[Owed]:
    """The unpaid ones, oldest first. A fixed number of queries."""
    rows = db.execute(select(Charge, TicketOffer).outerjoin(TicketOffer, TicketOffer.id == Charge.offer_id)
                      .where(Charge.waived_at.is_(None), Charge.dropped_at.is_(None), *where).order_by(Charge.created_at, Charge.id)).all()
    jobs = contracts.jobs(db, [offer.agreement_id for _, offer in rows if offer is not None])
    unpriced = [charge.ticket_id for charge, offer in rows if offer is None]
    worked = worked_on(db, unpriced)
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
