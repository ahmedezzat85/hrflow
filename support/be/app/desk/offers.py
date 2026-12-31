"""The price of work that no contract covers (M10-4: PAY-1): sending it, the client's answer, and what follows.

- **Sending** records the message as a reply to the client and sets the ticket to wait for "price or payment". A price
  sent again replaces the one that waited. Annual support also prepares the deal in contracts.
- **Accepted:** the agreement is made (or the deal agreed) and Finance is asked at once. Work starts when the money has
  come, which contracts says through `on_cover_started`. **Declined:** nothing is billed, and the ticket is closed as
  "client declined"; a "no" to more hours changes nothing else.
- **Another product on the ticket** takes back every price that was not paid; the invoice request is cancelled.
- Every writer holds the ticket (`life.lock`). The browser makes the offer's id, so a second press changes nothing.
- No amount goes into the history.
"""
import datetime as dt
import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from platform_kit import context

from app.contracts import api as contracts
from app.desk import life, owed, paid, thread, tickets
from app.desk.models_charges import RELEASE
from app.desk.models_offers import (ACCEPTED, ANNUAL, DECLINED, FIXED, HOURS, SENT, WITHDRAWN, TicketOffer)
from app.desk.models_tickets import (CLIENT_SIDE, CLOSED, CRITICAL, NEW, OPEN, OUT, WAITING, Ticket, TicketEvent)
from app.service.api import names_of

PRICE_WAIT = "price_or_payment"
RELEASE_REASON = "desk_release_reason"  # in the session while a manager releases from a ticket
DECLINED_REASON = "client_declined"
FOLLOW_UP_DAYS = 3  # working days: the reminder of a price with no answer (proposal F)
LONGEST_HOURS = 200

OFFER_SENT, OFFER_ACCEPTED, OFFER_DECLINED = "offer_sent", "offer_accepted", "offer_declined"
OFFER_PAID, OFFER_WITHDRAWN = "offer_paid", "offer_withdrawn"
OFFER_EVENTS = (OFFER_SENT, OFFER_ACCEPTED, OFFER_DECLINED, OFFER_PAID, OFFER_WITHDRAWN)

# Fixed texts the screens know.
NOT_NOW = "not possible in this status"
PRODUCT_NEEDED = "product is needed"
COVERED = "the ticket is covered"
CRITICAL_LATER = "a critical job is charged after the work"
ACCEPTED_ALREADY = "a price is already accepted"
NO_HOURS = "no paid hours on this ticket"
BAD_HOURS = "hours do not fit"
UNKNOWN_PAYER = "payer cannot be chosen"
UNKNOWN_CURRENCY = "unknown currency"
MESSAGE_NEEDED = "a message is needed"
ANSWERED = "the price was answered or replaced"
NAME_NEEDED = "say who answered and how"
ANSWER_LATER = "time is later than now"
ALREADY_ADDED = "already added"


class Unknown(Exception):
    """No such price on this ticket."""


def of_ticket(db: Session, ticket_id: str) -> list[TicketOffer]:
    return list(db.scalars(select(TicketOffer).where(TicketOffer.ticket_id == ticket_id)
                           .order_by(TicketOffer.sent_at, TicketOffer.id)))


def standing(db: Session, ticket: Ticket, found: list[TicketOffer]) -> list[TicketOffer]:
    """The accepted prices that still count: for the ticket's product, and not refused or voided by Finance."""
    mine = paid.of_product(db, ticket, [o for o in found if o.state == ACCEPTED])
    jobs = contracts.jobs(db, [o.agreement_id for o in mine])
    return [o for o in mine if not paid.dead(jobs[o.agreement_id])]


def accepted_hours(db: Session, ticket: Ticket, found: list[TicketOffer]) -> TicketOffer | None:
    """The accepted price by the hour that more hours are added to."""
    return next((o for o in reversed(standing(db, ticket, found)) if o.kind == HOURS and not o.extra), None)


def _no_price(db: Session, ticket: Ticket) -> str | None:
    """Why work on this ticket is not to be priced first."""
    if tickets.kept_cover(db, ticket).result != "not_covered":
        return COVERED
    if ticket.priority == CRITICAL:
        return CRITICAL_LATER
    return None


def why_not_priced(db: Session, ticket: Ticket, found: list[TicketOffer]) -> str | None:
    """Why no price can be set now; None: one can."""
    if ticket.status not in (NEW, OPEN, WAITING):
        return NOT_NOW
    if ticket.client_id is None or ticket.client_product_id is None:
        return PRODUCT_NEEDED
    if why := _no_price(db, ticket):
        return why
    if any(not o.extra for o in standing(db, ticket, found)):
        return ACCEPTED_ALREADY
    return None


def _event(db: Session, ticket: Ticket, kind: str, person_id: str | None, offer: TicketOffer, **more) -> None:
    db.add(TicketEvent(ticket_id=ticket.id, kind=kind, actor_id=person_id, detail={"offer_id": offer.id, **more}))
    db.flush()


def name_of(db: Session, person_id: str) -> str:
    return names_of(db, [person_id]).get(person_id, "")


def take_back(db: Session, ticket: Ticket, offer: TicketOffer, person_id: str, why: str) -> None:
    if offer.agreement_id:
        contracts.drop(db, offer.agreement_id, why, name_of(db, person_id))
    offer.state = WITHDRAWN
    db.flush()
    owed.detach(db, ticket, offer)
    _event(db, ticket, OFFER_WITHDRAWN, person_id, offer)


def send(db: Session, ticket: Ticket, person_id: str, offer_id: str, *, kind: str, extra: bool, hours: int | None,
         price: Decimal | None, currency: str, billed_to_id: str, cover_starts: dt.date | None, message: str) -> None:
    """`price`: of one hour for paid hours, otherwise of the whole. More hours (`extra`) keep the rate, the currency
    and the payer of the accepted price, whatever is sent."""
    message = message.strip()
    found = of_ticket(db, ticket.id)
    saved = db.get(TicketOffer, offer_id)
    if saved is not None:
        if (saved.ticket_id, saved.kind, saved.extra, saved.hours, saved.message) != (
                ticket.id, kind, extra, hours if kind == HOURS else None, message):
            raise life.Refused(ALREADY_ADDED)
        # More hours take the money of the accepted price, so only the hours and the words are the sender's.
        if not extra and (price is None
                          or price != (saved.rate if kind == HOURS else saved.amount)
                          or (currency, billed_to_id) != (saved.currency, saved.billed_to_id)
                          or (kind == ANNUAL and cover_starts != saved.cover_starts)):
            raise life.Refused(ALREADY_ADDED)
        return
    if not message:
        raise life.Refused(MESSAGE_NEEDED)
    if kind == HOURS and (hours is None or not 0 < hours <= LONGEST_HOURS):
        raise life.Refused(BAD_HOURS)
    if extra:
        before = accepted_hours(db, ticket, found)
        if kind != HOURS or before is None:
            raise life.Refused(NO_HOURS)
        if ticket.status not in (NEW, OPEN, WAITING):
            raise life.Refused(NOT_NOW)
        if why := _no_price(db, ticket):
            raise life.Refused(why)
        price, currency, billed_to_id = before.rate, before.currency, before.billed_to_id
    else:
        if why := why_not_priced(db, ticket, found):
            raise life.Refused(why)
        if currency not in contracts.CURRENCIES:
            raise life.Refused(UNKNOWN_CURRENCY)
        if billed_to_id not in {one for one, _ in contracts.payers(db, ticket.client_id, ticket.client_product_id)}:
            raise life.Refused(UNKNOWN_PAYER)
    if price is None:
        raise life.Refused("price is needed")
    rate = contracts.amount(price) if kind == HOURS else None
    total = contracts.amount(rate * hours if kind == HOURS else price)
    if kind != ANNUAL:
        cover_starts = None
    elif cover_starts is None:
        raise life.Refused("a start date is needed")

    # A price Finance refused or voided is replaced too, so its request cannot come back beside the new one.
    live = {o.id for o in standing(db, ticket, found)}
    lost = [o for o in paid.of_product(db, ticket, found)
            if o.state == ACCEPTED and o.extra == extra and o.id not in live]
    for old in [*(o for o in found if o.state == SENT and o.extra == extra), *lost]:
        take_back(db, ticket, old, person_id, "a new price was sent")
    now = dt.datetime.now(dt.timezone.utc)
    offer = TicketOffer(id=offer_id, ticket_id=ticket.id, client_product_id=ticket.client_product_id, kind=kind,
                        extra=extra, hours=hours if kind == HOURS else None, rate=rate, amount=total,
                        currency=currency, billed_to_id=billed_to_id, cover_starts=cover_starts, message=message,
                        sent_by=person_id, sent_at=now)
    if kind == ANNUAL:
        offer.agreement_id = str(uuid.uuid4())
        follow_up = contracts.end_of_working_day_after(db, {now}, FOLLOW_UP_DAYS)[now]
        contracts.propose_support(db, offer.agreement_id, ticket.client_id, ticket.client_product_id,
                                  billed_to_id=billed_to_id, currency=currency, price=total, start=cover_starts,
                                  follow_up_on=follow_up.date())
    db.add(offer)
    db.flush()
    thread.add(db, ticket.id, offer.id, person_id, channel=CLIENT_SIDE, direction=OUT, text=message, how=None,
               said_at=None, mentions=[])
    if not extra and (ticket.status, ticket.wait_reason) != (WAITING, PRICE_WAIT):
        ticket.owner_id = ticket.owner_id or person_id
        life.move(db, ticket, WAITING, "waiting", person_id, wait_reason=PRICE_WAIT, detail={"reason": PRICE_WAIT})
    _event(db, ticket, OFFER_SENT, person_id, offer)


def answer(db: Session, ticket: Ticket, person_id: str, offer_id: str, *, accepted: bool, name: str, how: str | None,
           at: dt.datetime | None) -> None:
    """What the client said to the price. The same answer again changes nothing."""
    offer = db.get(TicketOffer, offer_id)
    if offer is None or offer.ticket_id != ticket.id:
        raise Unknown
    if offer.state == (ACCEPTED if accepted else DECLINED):
        return
    if offer.state != SENT or not paid.of_product(db, ticket, [offer]):
        raise life.Refused(ANSWERED)
    if ticket.status not in (NEW, OPEN, WAITING):
        raise life.Refused(NOT_NOW)
    not_needed = _no_price(db, ticket)  # covered or critical since it was sent
    if accepted and not_needed:
        raise life.Refused(not_needed)
    name = name.strip()
    if accepted and not (name and how):
        raise life.Refused(NAME_NEEDED)
    now = dt.datetime.now(dt.timezone.utc)
    if at is not None and at > now + tickets.CLOCKS_APART:
        raise life.Refused(ANSWER_LATER)
    offer.answered_name, offer.answered_how = name or None, how
    offer.answered_at, offer.recorded_by = min(at or now, now), person_id
    if accepted:
        if offer.kind == ANNUAL:
            contracts.agree_support(db, offer.agreement_id, billed_to_id=offer.billed_to_id,
                                    currency=offer.currency, price=offer.amount)
        else:
            offer.agreement_id = contracts.prepare_job(
                db, ticket.client_id, ticket.client_product_id, billed_to_id=offer.billed_to_id,
                currency=offer.currency, price=offer.amount)
        offer.state = ACCEPTED
        db.flush()
        _event(db, ticket, OFFER_ACCEPTED, person_id, offer)
        # A trusted client within its limit is invoiced when the work is done (D-095, answer 3).
        if offer.kind != ANNUAL and owed.trust(db, ticket, offer):
            _event(db, ticket, "offer_trusted", person_id, offer)
        else:
            contracts.request_invoice(db, offer.id, offer.agreement_id, name_of(db, person_id))
        tickets.sync_clocks(db, ticket, person_id)  # annual support may have been released already
        go_on(db, ticket, person_id)
        return
    if offer.agreement_id:
        contracts.drop(db, offer.agreement_id, "the client declined", name_of(db, person_id))
    offer.state = DECLINED
    db.flush()
    _event(db, ticket, OFFER_DECLINED, person_id, offer)
    if not_needed:
        if ticket.wait_reason == PRICE_WAIT:
            life.set_open(db, ticket, person_id)
    elif not offer.extra:
        life.move(db, ticket, CLOSED, life.CLOSED_EVENT, person_id, close_reason=DECLINED_REASON,
                  detail={"reason": DECLINED_REASON})


def go_on(db: Session, ticket: Ticket, person_id: str | None) -> None:
    """A ticket that waited for the money no longer does once work may start, unless a manager paused it."""
    if ticket.authorised_at is not None and not ticket.held and ticket.wait_reason == PRICE_WAIT:
        life.set_open(db, ticket, person_id)


def withdraw_unpaid(db: Session, ticket: Ticket, person_id: str) -> None:
    """The ticket has another product now: every price for the old one with no money behind it is taken back. One that
    was paid, also in part, stays with its invoice; it does not count for the new product."""
    found = [o for o in of_ticket(db, ticket.id) if o.state in (SENT, ACCEPTED)]
    kept = {o.id for o in paid.of_product(db, ticket, found)}
    old = [o for o in found if o.id not in kept]
    jobs = contracts.jobs(db, [o.agreement_id for o in old if o.state == ACCEPTED])
    worked = owed.has_work(db, ticket.id)
    for offer in old:
        job = jobs.get(offer.agreement_id) if offer.state == ACCEPTED else None
        charged = job is not None and owed.of_offer(db, offer.id) is not None
        if charged and worked:
            continue  # worked on before payment: it stays owed
        if not paid.money_came(job) or (charged and job.money not in (contracts.PART_PAID, contracts.PAID)):
            take_back(db, ticket, offer, person_id, "the product of the ticket changed")
    if ticket.wait_reason == PRICE_WAIT and not kept:
        life.set_open(db, ticket, person_id)


def _cover_started(db: Session, agreement_id: str, start_kind: str) -> None:
    """Contracts says the money came (or a manager released): the ticket's work may start."""
    for offer in db.scalars(select(TicketOffer).where(TicketOffer.agreement_id == agreement_id,
                                                      TicketOffer.state == ACCEPTED)).all():
        ticket = life.lock(db, offer.ticket_id, archived_too=True)
        if start_kind == "release":
            owed.start(db, ticket, RELEASE, offer)
            db.add(TicketEvent(ticket_id=ticket.id, kind="offer_released",
                               actor_id=context.current_actor().person_id, detail={"offer_id": offer.id},
                               note=db.info.get(RELEASE_REASON)))
            db.flush()
        elif db.scalar(select(TicketEvent.id).where(
                TicketEvent.ticket_id == ticket.id, TicketEvent.kind == OFFER_PAID,
                TicketEvent.detail["offer_id"].astext == offer.id).limit(1)) is None:
            _event(db, ticket, OFFER_PAID, None, offer, how=start_kind)
        tickets.sync_clocks(db, ticket, None)
        go_on(db, ticket, None)


contracts.on_cover_started(_cover_started)
