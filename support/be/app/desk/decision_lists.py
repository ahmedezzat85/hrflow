"""What "Decisions and unpaid" shows (M10-5: PAY-2): what waits for a manager, what is overdue, what is still owed, what
was waived this month, and what was closed as not our work. Read only, in a fixed number of queries.

"Still owed" also names work on a ticket whose cover is still to be confirmed: it started before the confirmation, so it
has an owner and a settle-by date too (the next working day).
"""
import datetime as dt
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.contracts import api as contracts
from app.desk import owed, queue
from app.desk.models_charges import Charge, TrustedLimit
from app.desk.models_offers import TicketOffer
from app.desk.models_sessions import WorkSession
from app.desk.models_tickets import CLOSED, NEW, OPEN, WAITING, Ticket, TicketEvent
from app.service.api import names_of

LIVE = (NEW, OPEN, WAITING)
TO_CONFIRM = "to_confirm"
NOT_OUR_WORK = "not_our_work"


@dataclass(frozen=True)
class Waiting:
    kind: str  # "release" or "reversal"
    ticket_id: str
    number: str
    title: str
    client_name: str | None
    offer_id: str
    charge_id: str | None
    request_id: str | None
    amount: Decimal | None
    currency: str | None
    asked_by: str | None
    at: dt.datetime
    reason: str | None
    owes: Decimal | None  # all this client has unpaid in this currency
    trusted: bool
    worked_seconds: int
    started_at: dt.datetime | None


@dataclass(frozen=True)
class Unpaid:
    ticket_id: str
    number: str
    title: str
    client_name: str | None
    charge_id: str | None  # none: only the cover is to be confirmed
    why: str  # critical, trusted, release, reversed, to_confirm
    amount: Decimal | None
    currency: str | None
    priced: bool
    since: dt.datetime
    settle_by: dt.date
    overdue: bool
    owner_name: str | None
    closed: bool
    money: str | None
    invoice_sent: bool


@dataclass(frozen=True)
class Waived:
    ticket_id: str
    number: str
    client_name: str | None
    amount: Decimal | None
    currency: str | None
    reason: str
    by: str | None
    at: dt.datetime


@dataclass(frozen=True)
class Closed:
    ticket_id: str
    number: str
    client_name: str | None
    reason: str | None
    by: str | None
    at: dt.datetime


@dataclass(frozen=True)
class Late:
    ticket_id: str
    number: str
    title: str
    client_name: str | None
    clock: str | None
    minutes: int | None
    owner_name: str | None


def _tickets(db: Session, ids) -> dict[str, Ticket]:
    return {t.id: t for t in db.scalars(select(Ticket).where(Ticket.id.in_(set(ids))))}


def _names(db: Session, tickets) -> dict[str, str]:
    return clients.client_names(db, [t.client_id for t in tickets if t.client_id])


def _worked(db: Session, ids) -> dict[str, int]:
    found = db.execute(select(WorkSession.ticket_id, func.sum(func.extract(
        "epoch", func.coalesce(WorkSession.ended_at, func.now()) - WorkSession.started_at)))
        .where(WorkSession.ticket_id.in_(set(ids))).group_by(WorkSession.ticket_id))
    return {ticket_id: int(seconds) for ticket_id, seconds in found}


def waiting(db: Session) -> list[Waiting]:
    """The releases asked for, and the reversed payments nobody has decided about."""
    unpaid = owed.open_charges(db)
    offers = list(db.scalars(select(TicketOffer).join(Ticket, Ticket.id == TicketOffer.ticket_id)
                             .where(TicketOffer.state == "accepted", Ticket.status.in_(LIVE))))
    requests = contracts.release_requests(db, [o.agreement_id for o in offers])
    asked = [o for o in offers if o.agreement_id in requests]
    reversed_ = [one for one in unpaid if one.charge.reversed_at and not one.charge.reversal_choice]
    tickets = _tickets(db, [o.ticket_id for o in asked] + [one.charge.ticket_id for one in reversed_])
    names, worked = _names(db, tickets.values()), _worked(db, tickets)
    trusted = set(db.execute(select(TrustedLimit.client_id, TrustedLimit.currency).where(TrustedLimit.amount > 0)).all())

    def row(kind: str, offer, charge_id, request, by, at, reason) -> Waiting:
        t = tickets[offer.ticket_id]
        mine = [one.offer.amount for one in unpaid
                if one.offer and one.charge.client_id == t.client_id and one.offer.currency == offer.currency]
        return Waiting(kind, t.id, t.number, t.title, names.get(t.client_id), offer.id, charge_id, request,
                       offer.amount, offer.currency, by, at, reason, sum(mine, Decimal("0.00")),
                       (t.client_id, offer.currency) in trusted, worked.get(t.id, 0), t.authorised_at)

    rows = [row("release", o, None, requests[o.agreement_id].id, requests[o.agreement_id].by,
                requests[o.agreement_id].at, requests[o.agreement_id].reason) for o in asked]
    rows += [row("reversal", one.offer, one.charge.id, None, None, one.charge.reversed_at, None)
             for one in reversed_ if one.charge.ticket_id in tickets and tickets[one.charge.ticket_id].status in LIVE]
    return sorted(rows, key=lambda r: r.at)


def unpaid(db: Session, today: dt.date) -> list[Unpaid]:
    found = owed.open_charges(db)
    cover = queue.cover_result()
    worked = dict(db.execute(select(WorkSession.ticket_id, func.min(WorkSession.started_at))
                             .join(Ticket, Ticket.id == WorkSession.ticket_id)
                             .where(Ticket.status != CLOSED, cover == TO_CONFIRM).group_by(WorkSession.ticket_id)).all())
    tickets = _tickets(db, [one.charge.ticket_id for one in found] + list(worked))
    names = _names(db, tickets.values())
    owners = names_of(db, [t.owner_id for t in tickets.values()])

    def row(t: Ticket, charge_id, why, amount, currency, since, settle_by, job) -> Unpaid:
        return Unpaid(t.id, t.number, t.title, names.get(t.client_id), charge_id, why, amount, currency,
                      amount is not None, since, settle_by, settle_by < today, owners.get(t.owner_id),
                      t.status == CLOSED, job.money if job else None, bool(job and job.invoice_sent))

    rows = [row(tickets[one.charge.ticket_id], one.charge.id,
                "reversed" if one.charge.reversed_at else one.charge.basis,
                one.offer and one.offer.amount, one.offer and one.offer.currency,
                one.charge.reversed_at or one.charge.created_at, one.charge.settle_by, one.job) for one in found]
    due = contracts.end_of_working_day_after(db, set(worked.values()), 1) if worked else {}
    rows += [row(tickets[ticket_id], None, TO_CONFIRM, None, None, first, due[first].astimezone(contracts.CAIRO).date(),
                 None) for ticket_id, first in worked.items()]
    return sorted(rows, key=lambda r: (not r.overdue, r.since))


def _month_start(today: dt.date) -> dt.datetime:
    return dt.datetime(today.year, today.month, 1, tzinfo=contracts.CAIRO)


def waived(db: Session, today: dt.date) -> list[Waived]:
    found = db.execute(select(Charge, TicketOffer).outerjoin(TicketOffer, TicketOffer.id == Charge.offer_id)
                       .where(Charge.waived_at >= _month_start(today)).order_by(Charge.waived_at.desc())).all()
    tickets = _tickets(db, [charge.ticket_id for charge, _ in found])
    names, people = _names(db, tickets.values()), names_of(db, [charge.waived_by for charge, _ in found])
    return [Waived(c.ticket_id, tickets[c.ticket_id].number, names.get(tickets[c.ticket_id].client_id),
                   o and o.amount, o and o.currency, c.waived_reason, people.get(c.waived_by), c.waived_at)
            for c, o in found]


def not_our_work(db: Session, today: dt.date) -> list[Closed]:
    tickets = list(db.scalars(select(Ticket).where(
        Ticket.status == CLOSED, Ticket.close_reason == NOT_OUR_WORK, Ticket.status_since >= _month_start(today))
        .order_by(Ticket.status_since.desc())))
    events = {e.ticket_id: e for e in db.scalars(select(TicketEvent).where(
        TicketEvent.ticket_id.in_([t.id for t in tickets]), TicketEvent.kind == "closed").order_by(TicketEvent.at))}
    names, people = _names(db, tickets), names_of(db, [e.actor_id for e in events.values()])
    return [Closed(t.id, t.number, names.get(t.client_id), events[t.id].note if t.id in events else None,
                   people.get(events[t.id].actor_id) if t.id in events else None, t.status_since) for t in tickets]


def late(db: Session, person_id: str) -> list[Late]:
    """The first page of the queue's Overdue tab (M10, proposal B)."""
    found = queue.read_queue(db, person_id, queue.OVERDUE, "", None, None, False, 1)
    return [Late(r.id, r.number, r.title, r.client_name, r.due.clock, r.due.minutes, r.owner_name) for r in found.rows]
