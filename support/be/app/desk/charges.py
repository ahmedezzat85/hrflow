"""Manager decisions about work and money (M10-5: PAY-2): releasing a job, waiving what is owed, charging a critical
job after the work, asking Finance when the work is done, and going on or pausing after a reversed payment.

Every decision needs a written reason, goes to the ticket's history, the audit log and the monthly list of manager
decisions. The caller holds the ticket (`life.lock`) and commits. A second press changes nothing.
"""
import datetime as dt
import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from platform_kit import context

from app.clients import api as clients
from app.contracts import api as contracts
from app.desk import life, offers, owed, thread, tickets
from app.desk.models_charges import CRITICAL_WORK, PAUSE, REVERSED, Charge, TrustedLimit
from app.desk.models_offers import ACCEPTED, ANNUAL, HOURS, SENT, TicketOffer
from app.desk.models_tickets import (CLIENT_SIDE, CLOSED, NEW, OPEN, OUT, RESOLVED, WAITING, Ticket, TicketEvent)

SOLVED = "solved"
LIVE = (NEW, OPEN, WAITING)

# Fixed texts the screens know.
REASON_NEEDED = "a reason is needed"
NOTHING_OWED = "nothing is owed"
PAID_ALREADY = "paid cannot be waived"
NOTHING_TO_DECIDE = "no reversed payment to decide"
WORK_NOT_DONE = "the work is not done yet"
CHANGED = "changed meanwhile"


class Unknown(Exception):
    """No such charge on this ticket."""


def _why(reason: str) -> str:
    why = reason.strip()
    if not why:
        raise life.Refused(REASON_NEEDED)
    return why


def _person() -> str:
    return context.current_actor().person_id


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _event(db: Session, ticket: Ticket, kind: str, person_id: str | None, detail: dict, note: str | None = None) -> None:
    db.add(TicketEvent(ticket_id=ticket.id, kind=kind, actor_id=person_id, detail=detail, note=note))
    db.flush()


def get(db: Session, ticket: Ticket, charge_id: str) -> Charge:
    charge = db.get(Charge, charge_id, populate_existing=True)
    if charge is None or charge.ticket_id != ticket.id:
        raise Unknown
    return charge


def offer_of(db: Session, ticket: Ticket, offer_id: str) -> TicketOffer:
    offer = db.get(TicketOffer, offer_id)
    if offer is None or offer.ticket_id != ticket.id:
        raise offers.Unknown
    return offer


def _facts(db: Session, ticket: Ticket, offer: TicketOffer | None) -> dict:
    """The decision as the monthly list keeps it, names included."""
    lines = []
    if ticket.client_product_id:
        place = clients.places(db, [ticket.client_product_id])[ticket.client_product_id]
        lines = [{"entitlement_id": None, "site_id": place.site_id, "site_name": place.site_name,
                  "product_id": place.product_id, "product_name": place.product_name, "end_date": None}]
    about = [ticket.number]
    if offer is not None:
        about.append(f"{offer.currency} {offer.amount}")
    return {"client_name": clients.client_names(db, [ticket.client_id])[ticket.client_id], "number": None,
            "lines": lines, "about": " · ".join(about), "ticket_id": ticket.id}


# --- release (PAY-2) -------------------------------------------------------------------------------------------------

def _to_release(db: Session, ticket: Ticket, offer_id: str) -> tuple[TicketOffer, bool]:
    """The accepted price, and whether its work has started already."""
    offer = offer_of(db, ticket, offer_id)
    if offer.state != ACCEPTED:
        raise life.Refused(offers.ANSWERED)
    if contracts.jobs(db, [offer.agreement_id])[offer.agreement_id].started or owed.trusted_offers(db, [offer.id]):
        return offer, True
    if ticket.status not in LIVE:
        raise life.Refused(offers.NOT_NOW)
    return offer, False


def ask_release(db: Session, ticket: Ticket, offer_id: str, reason: str) -> None:
    offer, started = _to_release(db, ticket, offer_id)
    why = _why(reason)
    if started:
        return
    contracts.ask_release(db, offer.agreement_id, why)
    if not db.scalar(select(TicketEvent.id).where(
            TicketEvent.ticket_id == ticket.id, TicketEvent.kind == "release_asked",
            TicketEvent.detail["offer_id"].astext == offer.id, TicketEvent.note == why).limit(1)):
        _event(db, ticket, "release_asked", _person(), {"offer_id": offer.id}, why)


def release(db: Session, ticket: Ticket, offer_id: str, reason: str) -> None:
    """Work may start now; the money is still owed. A request that waits is answered with it."""
    offer, started = _to_release(db, ticket, offer_id)
    why = _why(reason)
    if started:
        return
    db.info[offers.RELEASE_REASON] = why
    try:
        contracts.release_job(db, offer.agreement_id, why)
    finally:
        db.info.pop(offers.RELEASE_REASON, None)


def keep_waiting(db: Session, ticket: Ticket, offer_id: str, request_id: str, reason: str) -> None:
    offer, started = _to_release(db, ticket, offer_id)
    why = _why(reason)
    asked = contracts.release_requests(db, [offer.agreement_id]).get(offer.agreement_id)
    if started or asked is None or asked.id != request_id:
        return
    contracts.keep_job_waiting(db, offer.agreement_id, why, request_id)
    _event(db, ticket, "release_kept_waiting", _person(), {"offer_id": offer.id}, why)


# --- waive -----------------------------------------------------------------------------------------------------------

def waive(db: Session, ticket: Ticket, charge_id: str, reason: str) -> None:
    """Nobody will be asked to pay it. An invoice request that is out is cancelled (Finance voids a sent invoice);
    money that came is never given back from here."""
    charge = get(db, ticket, charge_id)
    why = _why(reason)
    if charge.waived_at is not None:
        return
    offer = charge.offer_id and db.get(TicketOffer, charge.offer_id)
    if offer is not None:
        if offer.state != ACCEPTED:
            raise life.Refused(NOTHING_OWED)
        if contracts.jobs(db, [offer.agreement_id])[offer.agreement_id].money in (contracts.PART_PAID,
                                                                                  contracts.PAID):
            raise life.Refused(PAID_ALREADY)
    person = _person()
    with contracts.decision(db, "charge_waived", why, detail=_facts(db, ticket, offer),
                            client_id=ticket.client_id, agreement_id=offer and offer.agreement_id):
        charge.waived_by, charge.waived_at, charge.waived_reason = person, _now(), why
        db.flush()
        if offer is not None:
            contracts.waive(db, offer.agreement_id, why, offers.name_of(db, person))
        _event(db, ticket, "charge_waived", person, {"charge_id": charge.id}, why)
        _resume(db, ticket, person)


# --- after a reversed payment ----------------------------------------------------------------------------------------

def _resume(db: Session, ticket: Ticket, person_id: str | None) -> None:
    """A paused ticket goes on once nothing keeps it paused."""
    if not ticket.held or any(one.charge.reversal_choice == PAUSE
                              for one in owed.open_charges(db, Charge.ticket_id == ticket.id)):
        return
    ticket.held = False
    db.flush()
    if ticket.wait_reason == offers.PRICE_WAIT:
        life.set_open(db, ticket, person_id)


def decide_reversal(db: Session, ticket: Ticket, charge_id: str, choice: str, reason: str) -> None:
    """Go on and follow the money, or pause until paid: no new session, and the solution clock stands still."""
    charge = get(db, ticket, charge_id)
    why = _why(reason)
    if charge.reversal_choice == choice:
        return
    if charge.reversed_at is None or charge.waived_at is not None:
        raise life.Refused(NOTHING_TO_DECIDE)
    if ticket.status not in LIVE:
        raise life.Refused(offers.NOT_NOW)
    offer = db.get(TicketOffer, charge.offer_id)
    person = _person()
    kind = "reversal_paused" if choice == PAUSE else "reversal_continued"
    with contracts.decision(db, kind, why, detail=_facts(db, ticket, offer), client_id=ticket.client_id,
                            agreement_id=offer.agreement_id):
        charge.reversal_choice, charge.chosen_by, charge.chosen_at, charge.chosen_reason = choice, person, _now(), why
        db.flush()
        _event(db, ticket, kind, person, {"offer_id": offer.id}, why)
        if choice != PAUSE:
            _resume(db, ticket, person)
            return
        ticket.held = True
        if (ticket.status, ticket.wait_reason) != (WAITING, offers.PRICE_WAIT):
            ticket.owner_id = ticket.owner_id or person
            life.move(db, ticket, WAITING, "waiting", person, wait_reason=offers.PRICE_WAIT,
                      detail={"reason": offers.PRICE_WAIT})


def _payment_changed(db: Session, agreement_id: str, reversed_: bool) -> None:
    """Contracts says a payment was reversed, or that the invoice is paid in full again."""
    for offer in db.scalars(select(TicketOffer).where(TicketOffer.agreement_id == agreement_id,
                                                      TicketOffer.state == ACCEPTED)).all():
        ticket = life.lock(db, offer.ticket_id)
        job = contracts.jobs(db, [agreement_id])[agreement_id]
        charge = owed.of_offer(db, offer.id)
        if reversed_:
            if charge is None:
                if not job.started:
                    continue  # no work started on this money: nothing to decide
                charge = owed.start(db, ticket, REVERSED, offer)
            charge.reversed_at = _now()
            _event(db, ticket, "offer_reversed", None, {"offer_id": offer.id})
        elif charge is not None and charge.reversed_at is not None:
            charge.reversed_at = None
        else:
            continue
        charge.reversal_choice = charge.chosen_by = charge.chosen_at = charge.chosen_reason = None
        db.flush()
        _resume(db, ticket, None)


contracts.on_payment_changed(_payment_changed)


# --- asking Finance, and finishing -----------------------------------------------------------------------------------

def _ask(db: Session, offer: TicketOffer) -> None:
    contracts.request_invoice(db, offer.id, offer.agreement_id, offers.name_of(db, _person()))


def work_done(db: Session, ticket: Ticket) -> None:
    """The work is done: Finance is asked for every price it was not asked for yet (D-095, answer 3)."""
    for one in owed.open_charges(db, Charge.ticket_id == ticket.id):
        if one.offer is not None and one.job.money == contracts.NOT_ASKED:
            _ask(db, one.offer)


def ask_invoice(db: Session, ticket: Ticket, charge_id: str) -> None:
    """For work on a ticket that was closed another way: Finance is asked by a person."""
    charge = get(db, ticket, charge_id)
    if charge.waived_at is not None or charge.offer_id is None:
        raise life.Refused(NOTHING_OWED)
    offer = db.get(TicketOffer, charge.offer_id)
    if offer.state != ACCEPTED:
        raise life.Refused(NOTHING_OWED)
    if ticket.status not in (RESOLVED, CLOSED):
        raise life.Refused(WORK_NOT_DONE)
    _ask(db, offer)


def ticket_closed(db: Session, ticket: Ticket, person_id: str, reason: str) -> None:
    """Closed as solved: the work is done. Closed another way: what was worked on stays owed until it is waived or
    invoiced; with no work, every price with no money behind it is taken back."""
    if reason == SOLVED:
        work_done(db, ticket)
    worked = reason == SOLVED or owed.has_work(db, ticket.id)
    found = [o for o in offers.of_ticket(db, ticket.id) if o.state in (SENT, ACCEPTED)]
    jobs = contracts.jobs(db, [o.agreement_id for o in found if o.state == ACCEPTED])
    for offer in found:
        job = jobs.get(offer.agreement_id) if offer.state == ACCEPTED else None
        if offer.state == ACCEPTED and (worked or offer.kind == ANNUAL and job.started
                                        or job.money in (contracts.PART_PAID, contracts.PAID)):
            continue
        offers.take_back(db, ticket, offer, person_id, "the ticket was closed")


# --- a critical job, after the work ----------------------------------------------------------------------------------

def unpriced(db: Session, ticket: Ticket) -> Charge | None:
    return db.scalar(select(Charge).where(Charge.ticket_id == ticket.id, Charge.offer_id.is_(None),
                                          Charge.basis == CRITICAL_WORK, Charge.waived_at.is_(None)))


def charge(db: Session, ticket: Ticket, person_id: str, offer_id: str, *, kind: str, hours: int | None,
           price: Decimal, currency: str, billed_to_id: str, message: str) -> None:
    """The price of a critical job, set after the work: nobody has to accept it, and Finance is asked at once."""
    message = message.strip()
    saved = db.get(TicketOffer, offer_id)
    if saved is not None:
        if (saved.ticket_id, saved.after_work, saved.kind, saved.hours, saved.message) != (
                ticket.id, True, kind, hours if kind == HOURS else None, message):
            raise life.Refused(offers.ALREADY_ADDED)
        return
    if ticket.status not in (RESOLVED, CLOSED):
        raise life.Refused(WORK_NOT_DONE)
    row = unpriced(db, ticket)
    if row is None or ticket.client_product_id is None:
        raise life.Refused(NOTHING_OWED)
    if tickets.kept_cover(db, ticket).result != "not_covered":
        raise life.Refused(offers.COVERED)
    if not message:
        raise life.Refused(offers.MESSAGE_NEEDED)
    if kind == HOURS and (hours is None or not 0 < hours <= offers.LONGEST_HOURS):
        raise life.Refused(offers.BAD_HOURS)
    if currency not in contracts.CURRENCIES:
        raise life.Refused(offers.UNKNOWN_CURRENCY)
    if billed_to_id not in {one for one, _ in contracts.payers(db, ticket.client_id, ticket.client_product_id)}:
        raise life.Refused(offers.UNKNOWN_PAYER)
    rate = contracts.amount(price) if kind == HOURS else None
    total = contracts.amount(rate * hours if kind == HOURS else price)
    agreement_id = contracts.prepare_job(db, ticket.client_id, ticket.client_product_id, billed_to_id=billed_to_id,
                                         currency=currency, price=total)
    offer = TicketOffer(id=offer_id, ticket_id=ticket.id, client_product_id=ticket.client_product_id, kind=kind,
                        extra=False, hours=hours if kind == HOURS else None, rate=rate, amount=total,
                        currency=currency, billed_to_id=billed_to_id, message=message, state=ACCEPTED,
                        after_work=True, agreement_id=agreement_id, sent_by=person_id, sent_at=_now())
    db.add(offer)
    db.flush()
    row.offer_id = offer.id
    thread.add(db, ticket.id, offer.id, person_id, channel=CLIENT_SIDE, direction=OUT, text=message, how=None,
               said_at=None, mentions=[])
    _event(db, ticket, "offer_charged", person_id, {"offer_id": offer.id})
    _ask(db, offer)


# --- trusted clients -------------------------------------------------------------------------------------------------

def set_limit(db: Session, client_id: str, currency: str, amount: Decimal, reason: str, version: int) -> None:
    """`version`: the limit as the person saw it, 0 when there was none. The same limit again changes nothing. A lower
    limit stops no work that has started."""
    why = _why(reason)
    if currency not in contracts.CURRENCIES:
        raise life.Refused(offers.UNKNOWN_CURRENCY)
    if amount < 0 or (amount > 0 and contracts.amount(amount) != amount):
        raise life.Refused("amounts do not fit")
    clients.lock_client(db, client_id)  # an acceptance in progress is counted first
    limit = owed.limit_of(db, client_id, currency)
    if limit is not None and limit.amount == amount:
        return
    if (limit.version if limit else 0) != version:
        raise life.Refused(CHANGED)
    before = None if limit is None else str(limit.amount)
    person = _person()
    name = clients.client_names(db, [client_id])[client_id]
    detail = {"client_name": name, "number": None, "lines": [],
              "about": f"{currency} {before or '-'} → {amount:.2f}"}
    with contracts.decision(db, "trust_limit_set", why, detail=detail, client_id=client_id):
        if limit is None:
            db.add(TrustedLimit(id=str(uuid.uuid4()), client_id=client_id, currency=currency, amount=amount,
                                reason=why, set_by=person, set_at=_now()))
        else:
            limit.amount, limit.reason, limit.set_by, limit.set_at = amount, why, person, _now()
        db.flush()
