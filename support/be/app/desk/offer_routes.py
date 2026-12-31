"""The browser API of a ticket's price (PAY-1). Every answer is the ticket's prices as they stand then. Amounts, who
pays and the message with the price are sent only to a person with a money permission."""
import datetime as dt
import uuid
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.contracts import api as contracts
from app.desk import charges, life, offers, owed, paid, sessions, tickets
from app.desk.models_charges import Charge as DbCharge
from app.desk.models_offers import ACCEPTED, HOURS, SENT, WITHDRAWN
from app.desk.models_tickets import CLOSED, CRITICAL, NEW, OPEN, RESOLVED, WAITING, Ticket
from app.desk.ticket_routes import READ, _answer, _known, _snapshot
from app.service.api import Storable, names_of
from app.service.sign_in import SignedIn, require_permission

PRICE = require_permission("desk.charge.price")
ASK = require_permission("desk.ticket.write")
DECIDE = require_permission("contracts.cover.release")
WAIVE = require_permission("desk.charge.waive")
SEE_MONEY = frozenset(("desk.charge.price", "contracts.agreement.read", "contracts.unpaid.read"))

router = APIRouter(prefix="/api/desk/tickets/{ticket_id}/offers")
charge_router = APIRouter(prefix="/api/desk/tickets/{ticket_id}/charges")


def sees_money(who: SignedIn) -> bool:
    return bool(SEE_MONEY & who.permissions)


class NewOffer(Storable):
    id: uuid.UUID  # made by the browser, so a second press sends once
    kind: Literal["hours", "fixed", "annual"]
    extra: bool = False  # more hours on an accepted price
    hours: int | None = None
    price: Decimal | None = None  # of one hour for paid hours, otherwise of the whole
    currency: str = Field("", max_length=3)
    billed_to_id: str = Field("", max_length=36)
    cover_starts: dt.date | None = None
    message: str = Field(max_length=2000)


class OfferAnswer(Storable):
    accepted: bool
    name: str = Field("", max_length=200)
    how: Literal["phone", "email", "chat", "in_person"] | None = None
    at: AwareDatetime | None = None


class MoneyReason(Storable):
    reason: str = Field(max_length=2000)


class KeepJobWaiting(MoneyReason):
    request_id: str = Field(max_length=36)


class ReversalChoice(MoneyReason):
    choice: Literal["continue", "pause"]


class NewCharge(Storable):
    """The price of a critical job, after the work."""

    id: uuid.UUID
    kind: Literal["hours", "fixed"]
    hours: int | None = None
    price: Decimal  # of one hour for paid hours, otherwise of the whole
    currency: str = Field(max_length=3)
    billed_to_id: str = Field(max_length=36)
    message: str = Field(max_length=2000)


class AskedRelease(BaseModel):
    id: str
    reason: str
    by: str | None
    at: dt.datetime
    owes: Decimal | None  # all the client has unpaid in this currency
    trusted: bool


class TicketCharge(BaseModel):
    id: str
    offer_id: str | None  # none: a critical job, to be priced
    basis: Literal["critical", "trusted", "release", "reversed"]
    unpaid: bool
    amount: Decimal | None
    currency: str | None
    money: str | None
    invoice_sent: bool
    reversed_at: dt.datetime | None
    choice: Literal["continue", "pause"] | None
    waived_at: dt.datetime | None
    waived_by: str | None
    waived_reason: str | None
    may_ask_invoice: bool


class Offer(BaseModel):
    id: str
    kind: Literal["hours", "fixed", "annual"]
    extra: bool
    hours: int | None
    state: Literal["sent", "accepted", "declined", "withdrawn"]
    current: bool  # for the product the ticket has now
    rate: Decimal | None  # this, the amount, the currency and the payer only with a money permission
    amount: Decimal | None
    currency: str | None
    billed_to: str | None
    sent_at: dt.datetime
    sent_by: str | None
    answered_name: str | None
    answered_how: Literal["phone", "email", "chat", "in_person"] | None
    answered_at: dt.datetime | None
    agreement_id: str | None  # this and the number only for a person who may read contracts
    agreement_number: str | None
    money: Literal["not_asked", "asked", "part_paid", "paid", "refused", "voided"] | None
    started: bool  # paid or released: work may start
    paid_on: dt.date | None
    early: Literal["trusted", "release"] | None  # work may start before the money
    trusted_limit: Decimal | None  # of an early "trusted" price, with what the client has unpaid: money permission
    trusted_used: Decimal | None
    release_request: AskedRelease | None


class PaidTime(BaseModel):
    bought_hours: int  # of the prices that are paid or released
    asked_hours: int  # more, not yet answered
    unpaid_hours: int  # accepted, waiting for the money
    ended_seconds: int
    running_since: list[dt.datetime]
    now: dt.datetime  # of the server


class Payer(BaseModel):
    id: str
    name: str
    distributor: bool


class Rate(BaseModel):
    currency: str
    rate: Decimal | None


class PriceChoices(BaseModel):
    """What "Set price" offers."""

    product_name: str
    site_name: str
    payers: list[Payer]  # the usual one first
    rates: list[Rate]
    today: dt.date


class TicketOffers(BaseModel):
    money: bool  # the reader sees amounts
    may_price: bool  # a price can be set now, by this reader
    may_answer: bool
    may_ask_hours: bool
    offers: list[Offer]  # oldest first
    paid_time: PaidTime | None  # none: no paid hours on this ticket
    choices: PriceChoices | None  # only with `may_price` or `may_charge`
    charges: list[TicketCharge]
    held: bool  # paused until a reversed payment is made again
    may_charge: bool  # a critical job whose work is done, to be priced
    may_ask_release: bool
    may_release: bool  # also: answer a request, continue or pause
    may_waive: bool
    worked_seconds: int
    sessions: int


def _view(db: Session, ticket_id: str, who: SignedIn) -> TicketOffers:
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise tickets.Unknown
    found = offers.of_ticket(db, ticket_id)
    money, contracts_reader = sees_money(who), "contracts.agreement.read" in who.permissions
    jobs = contracts.jobs(db, [o.agreement_id for o in found if o.state == ACCEPTED])
    people = names_of(db, [o.sent_by for o in found])
    payer_names = clients.client_names(db, [o.billed_to_id for o in found]) if money else {}
    numbers = contracts.jobs(db, [o.agreement_id for o in found]) if contracts_reader else {}
    current = {o.id for o in paid.of_product(db, ticket, found)}
    mine = owed.of_ticket(db, ticket_id)
    by_offer = {c.offer_id: c for c in mine if c.offer_id}
    open_ones = {one.charge.id: one for one in owed.open_charges(db, DbCharge.ticket_id == ticket_id)}
    requests = contracts.release_requests(db, [o.agreement_id for o in found if o.state == ACCEPTED])
    shown = []
    for offer in found:
        job = jobs.get(offer.agreement_id) if offer.state == ACCEPTED else None
        agreement = numbers.get(offer.agreement_id)
        charge = by_offer.get(offer.id)
        early = None
        if job is not None and charge is not None and charge.basis in ("trusted", "release") \
                and job.money != contracts.PAID:
            early = "release" if job.started else charge.basis
        limit = used = asked = None
        if money and ticket.client_id and (early == "trusted" or offer.agreement_id in requests):
            row = owed.limit_of(db, ticket.client_id, offer.currency)
            limit, used = row and row.amount, owed.used(db, ticket.client_id, offer.currency)
        if job is not None and (request := requests.get(offer.agreement_id)) is not None:
            asked = AskedRelease(id=request.id, reason=request.reason, by=request.by, at=request.at, owes=used,
                                   trusted=bool(limit))
        shown.append(Offer(
            id=offer.id, kind=offer.kind, extra=offer.extra, hours=offer.hours, state=offer.state, current=offer.id in current,
            rate=offer.rate if money else None, amount=offer.amount if money else None,
            currency=offer.currency if money else None, billed_to=payer_names.get(offer.billed_to_id),
            sent_at=offer.sent_at, sent_by=people.get(offer.sent_by), answered_name=offer.answered_name,
            answered_how=offer.answered_how, answered_at=offer.answered_at,
            agreement_id=agreement.agreement_id if agreement else None,
            agreement_number=agreement.number if agreement else None,
            money=job.money if job else None, started=bool(job and job.started),
            paid_on=job.paid_on if job else None, early=early,
            trusted_limit=limit if early == "trusted" else None,
            trusted_used=used if early == "trusted" else None, release_request=asked))

    charger = "desk.charge.price" in who.permissions
    open_ticket = ticket.status in (NEW, OPEN, WAITING)
    may_price = charger and offers.why_not_priced(db, ticket, found) is None
    hours = offers.accepted_hours(db, ticket, found)
    paid_time = None
    work = sessions.of_ticket(db, ticket_id)
    if hours is not None:
        by_the_hour = [o for o in found if o.kind == HOURS and o.state != WITHDRAWN and o.id in current
                       and not (o.state == ACCEPTED and paid.dead(jobs[o.agreement_id]))]
        paid_time = PaidTime(
            bought_hours=sum(o.hours for o in by_the_hour
                             if o.state == ACCEPTED and (jobs[o.agreement_id].started or o.id in by_offer)),
            unpaid_hours=sum(o.hours for o in by_the_hour
                             if o.state == ACCEPTED and not jobs[o.agreement_id].started),
            asked_hours=sum(o.hours for o in by_the_hour if o.state == SENT and o.extra),
            ended_seconds=int(sum((s.ended_at - s.started_at).total_seconds() for s in work if s.ended_at)),
            running_since=[s.started_at for s in work if s.ended_at is None],
            now=dt.datetime.now(dt.timezone.utc))

    done = ticket.status in (RESOLVED, CLOSED)
    unpriced = charges.unpriced(db, ticket)
    may_charge = bool(charger and done and unpriced and ticket.client_product_id
                      and tickets.kept_cover(db, ticket).result == "not_covered")
    people_waived = names_of(db, [c.waived_by for c in mine])
    offer_by_id = {o.id: o for o in found}
    shown_charges = []
    for c in mine:
        one = open_ones.get(c.id)
        offer = offer_by_id.get(c.offer_id)
        job = jobs.get(offer.agreement_id) if offer is not None and offer.state == ACCEPTED else None
        shown_charges.append(TicketCharge(
            id=c.id, offer_id=c.offer_id, basis=c.basis, unpaid=one is not None,
            amount=offer.amount if money and offer else None, currency=offer.currency if money and offer else None,
            money=job.money if job else None, invoice_sent=bool(job and job.invoice_sent),
            reversed_at=c.reversed_at, choice=c.reversal_choice, waived_at=c.waived_at,
            waived_by=people_waived.get(c.waived_by), waived_reason=c.waived_reason,
            may_ask_invoice=bool(charger and done and one and job and job.money == contracts.NOT_ASKED)))
    choices = None
    if may_price or may_charge:
        line_id = ticket.client_product_id
        place = clients.places(db, [line_id])[line_id]
        payers = contracts.payers(db, ticket.client_id, line_id)
        choices = PriceChoices(
            product_name=place.product_name,
            site_name=clients.site_names(db, [ticket.site_id]).get(ticket.site_id, ""),
            payers=[Payer(id=i, name=name, distributor=i != ticket.client_id) for i, name in payers],
            rates=[Rate(currency=r.currency, rate=r.rate) for r in contracts.rates(db)],
            today=dt.datetime.now(dt.timezone.utc).date())
    return TicketOffers(
        money=money, may_price=may_price, may_answer=charger and open_ticket,
        may_ask_hours=(charger and open_ticket and hours is not None and ticket.priority != CRITICAL
                       and tickets.kept_cover(db, ticket).result == "not_covered"), offers=shown, paid_time=paid_time,
        choices=choices, charges=shown_charges, held=ticket.held, may_charge=may_charge,
        may_ask_release="desk.ticket.write" in who.permissions and open_ticket,
        may_release="contracts.cover.release" in who.permissions, may_waive="desk.charge.waive" in who.permissions,
        worked_seconds=int(sum((s.ended_at - s.started_at).total_seconds() for s in work if s.ended_at)),
        sessions=len(work))


def _change(request: Request, who: SignedIn, ticket_id: str, change):
    with request.app.state.sessions() as db:
        def work():
            try:
                change(db, life.lock(db, ticket_id))
                db.commit()
            except life.Unknown:
                raise tickets.Unknown
            except life.Changed:
                raise HTTPException(status_code=422, detail=life.CHANGED)
            except (offers.Unknown, charges.Unknown):
                raise HTTPException(status_code=404, detail="not found")
            except contracts.ContractRefused as refused:
                raise HTTPException(status_code=422, detail=refused.why)
            return _view(db, ticket_id, who)

        return _answer(work)


@router.get("", response_model=TicketOffers)
def read_offers(ticket_id: str, request: Request, who: SignedIn = Depends(READ)):
    _known(ticket_id)
    with request.app.state.sessions() as db:
        _snapshot(db)
        return _answer(lambda: _view(db, ticket_id, who))


@router.post("", response_model=TicketOffers)
def send_price(ticket_id: str, new: NewOffer, request: Request, who: SignedIn = Depends(PRICE)):
    """"Copy and mark as sent". The same id again changes nothing."""
    _known(ticket_id, new.billed_to_id)
    return _change(request, who, ticket_id, lambda db, ticket: offers.send(
        db, ticket, who.person_id, str(new.id), **new.model_dump(exclude={"id"})))


@router.post("/{offer_id}/answer", response_model=TicketOffers)
def record_answer(ticket_id: str, offer_id: str, new: OfferAnswer, request: Request,
                  who: SignedIn = Depends(PRICE)):
    _known(ticket_id, offer_id)
    return _change(request, who, ticket_id, lambda db, ticket: offers.answer(
        db, ticket, who.person_id, offer_id, **new.model_dump()))


@router.post("/charge", response_model=TicketOffers)
def charge_critical_job(ticket_id: str, new: NewCharge, request: Request, who: SignedIn = Depends(PRICE)):
    """"Copy, mark as sent and ask Finance". The same id again changes nothing."""
    _known(ticket_id, new.billed_to_id)
    return _change(request, who, ticket_id, lambda db, ticket: charges.charge(
        db, ticket, who.person_id, str(new.id), **new.model_dump(exclude={"id"})))


@router.post("/{offer_id}/release-request", response_model=TicketOffers)
def ask_for_release(ticket_id: str, offer_id: str, new: MoneyReason, request: Request, who: SignedIn = Depends(ASK)):
    _known(ticket_id, offer_id)
    return _change(request, who, ticket_id, lambda db, ticket: charges.ask_release(db, ticket, offer_id, new.reason))


@router.post("/{offer_id}/release", response_model=TicketOffers)
def release_job(ticket_id: str, offer_id: str, new: MoneyReason, request: Request, who: SignedIn = Depends(DECIDE)):
    _known(ticket_id, offer_id)
    return _change(request, who, ticket_id, lambda db, ticket: charges.release(db, ticket, offer_id, new.reason))


@router.post("/{offer_id}/keep-waiting", response_model=TicketOffers)
def keep_job_waiting(ticket_id: str, offer_id: str, new: KeepJobWaiting, request: Request,
                     who: SignedIn = Depends(DECIDE)):
    _known(ticket_id, offer_id, new.request_id)
    return _change(request, who, ticket_id, lambda db, ticket: charges.keep_waiting(
        db, ticket, offer_id, new.request_id, new.reason))


@charge_router.post("/{charge_id}/waive", response_model=TicketOffers)
def waive_charge(ticket_id: str, charge_id: str, new: MoneyReason, request: Request, who: SignedIn = Depends(WAIVE)):
    _known(ticket_id, charge_id)
    return _change(request, who, ticket_id, lambda db, ticket: charges.waive(db, ticket, charge_id, new.reason))


@charge_router.post("/{charge_id}/reversal", response_model=TicketOffers)
def decide_reversal(ticket_id: str, charge_id: str, new: ReversalChoice, request: Request,
                    who: SignedIn = Depends(DECIDE)):
    _known(ticket_id, charge_id)
    return _change(request, who, ticket_id, lambda db, ticket: charges.decide_reversal(
        db, ticket, charge_id, new.choice, new.reason))


@charge_router.post("/{charge_id}/invoice", response_model=TicketOffers)
def ask_for_invoice(ticket_id: str, charge_id: str, request: Request, who: SignedIn = Depends(PRICE)):
    _known(ticket_id, charge_id)
    return _change(request, who, ticket_id, lambda db, ticket: charges.ask_invoice(db, ticket, charge_id))
