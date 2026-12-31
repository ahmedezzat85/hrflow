"""Paid work that no contract covers (M10-4: PAY-1), as contracts sees it: the hourly rates, the agreement of one
accepted price, the annual support offered on a ticket, and where the money of each stands.

A paid job is an agreement of its own (`kind` "paid_job") with one line and one `on_demand` cover, which never counts
as cover (app/contracts/cover.py) and starts like any other: by payment or a manager's release
(app/contracts/starting.py). Annual support is a normal deal, agreed when the client says yes. The desk calls these
functions and keeps what the client was told; the caller commits.
"""
import datetime as dt
import uuid
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from platform_kit import context

from app.clients import api as clients
from app.contracts import billing, deals, events, numbering, prices, releasing
from app.contracts.models import (PAID_JOB, Agreement, AgreementLine, BillingRequest, Entitlement, HourlyRate,
                                  InvoiceRef,
                                  ManagerRequest)
from app.contracts.money import CURRENCIES
from app.service.people import names_of

# A paid job has no period: it covers one ticket. The cover needs a last day, far enough that late money still starts it.
JOB_DAYS = 5 * 365

# Where the money stands, the codes the screens know.
NOT_ASKED, ASKED, PART_PAID, PAID, REFUSED, VOIDED = "not_asked", "asked", "part_paid", "paid", "refused", "voided"


@dataclass(frozen=True)
class Job:
    agreement_id: str
    number: str
    started: bool  # the cover counts: paid, or released by a manager
    money: str
    paid_on: dt.date | None
    invoice_sent: bool = False  # waiving it means Finance voids it


@dataclass(frozen=True)
class ReleaseAsked:
    id: str
    reason: str
    by: str | None
    at: dt.datetime


@dataclass(frozen=True)
class Rate:
    currency: str
    rate: Decimal | None
    set_by: str | None
    set_at: dt.datetime | None
    version: int


def rates(db: Session) -> list[Rate]:
    """Every currency, also one with no rate yet."""
    saved = {row.currency: row for row in db.scalars(select(HourlyRate))}
    names = names_of(db, [row.set_by for row in saved.values()])
    return [Rate(c, saved[c].rate, names.get(saved[c].set_by), saved[c].set_at, saved[c].version) if c in saved
            else Rate(c, None, None, None, 0) for c in CURRENCIES]


def amount(value: Decimal) -> Decimal:
    """A price above zero with whole cents."""
    try:
        checked = prices.amount(value)
    except prices.PriceError:
        raise deals.Refused("amounts do not fit") from None
    if checked <= 0:
        raise deals.Refused("price is needed")
    return checked


def set_rate(db: Session, currency: str, rate: Decimal, version: int) -> None:
    """`version`: the rate as the person saw it, 0 when there was none. The same rate again changes nothing."""
    if currency not in CURRENCIES:
        raise deals.Refused("unknown currency")
    rate = amount(rate)
    row = db.scalar(select(HourlyRate).where(HourlyRate.currency == currency).with_for_update())
    if row is not None and row.rate == rate:
        return
    if (row.version if row else 0) != version:
        raise deals.Refused("changed meanwhile")
    person, now = context.current_actor().person_id, dt.datetime.now(dt.timezone.utc)
    if row is None:
        db.add(HourlyRate(currency=currency, rate=rate, set_by=person, set_at=now))
    else:
        row.rate, row.set_by, row.set_at = rate, person, now
    db.flush()


def prepare_job(db: Session, client_id: str, line_id: str, *, billed_to_id: str, currency: str,
                price: Decimal) -> str:
    """The agreement of one accepted price for work on this product of the client, agreed and waiting for its money.
    The caller has seen to it that one answer makes one (app/desk/offers.py, under the ticket's lock)."""
    deals.lock_clients(db, client_id, billed_to_id)
    place = clients.cover_lines(db, [line_id])[line_id]
    person = context.current_actor().person_id
    today = dt.datetime.now(numbering.CAIRO).date()
    end = today + dt.timedelta(days=JOB_DAYS)
    agreement = Agreement(id=str(uuid.uuid4()), number=numbering.next_number(db), kind=PAID_JOB,
                          client_id=client_id, billed_to_id=billed_to_id, currency=currency, pricing="total",
                          total=price, start_date=today, end_date=end, status="agreed", owner_id=person,
                          created_by=person)
    db.add(agreement)
    db.flush()
    line = AgreementLine(agreement_id=agreement.id, client_product_id=line_id, amount=price, created_by=person)
    db.add(line)
    db.flush()
    guard_site_id, guard_from = deals.guard_of(place, end)
    site_id = clients.places(db, [line_id])[line_id].site_id
    cover = Entitlement(client_product_id=line_id, site_id=site_id, product_id=place.product_id,
                        guard_site_id=guard_site_id, guard_from=guard_from, kind="on_demand",
                        agreement_line_id=line.id, start_date=today, end_date=end, status="waiting",
                        created_by=person)
    db.add(cover)
    db.flush()
    deals.record_event(db, "agreed", agreement, cover=[cover])
    return agreement.id


def propose_support(db: Session, agreement_id: str, client_id: str, line_id: str, *, billed_to_id: str,
                    currency: str, price: Decimal, start: dt.date, follow_up_on: dt.date) -> None:
    """One year of annual support for the ticket's product, as a proposed deal the sender follows up."""
    place = clients.places(db, [line_id])[line_id]
    deals.create(db, agreement_id, client_id, deals.Terms(
        owner_id=context.current_actor().person_id, follow_up_on=follow_up_on, billed_to_id=billed_to_id,
        currency=currency, pricing="total", total=price, start_date=start,
        end_date=_year_after(start) - dt.timedelta(days=1),
        lines=(deals.Line(place.site_id, place.product_id),)), may_add_products=False)


def _year_after(day: dt.date) -> dt.date:
    try:
        return day.replace(year=day.year + 1)
    except ValueError:  # 29 February
        return day.replace(year=day.year + 1, month=3, day=1)


def agree_support(db: Session, agreement_id: str, *, billed_to_id: str, currency: str, price: Decimal) -> None:
    """The client said yes. A deal that was changed in Contracts since the price was sent is not agreed here."""
    agreement = db.get(Agreement, agreement_id, populate_existing=True)
    if (agreement.billed_to_id, agreement.currency, agreement.total) != (billed_to_id, currency, price) or \
            agreement.status not in ("proposed", "agreed", "active"):
        raise deals.Refused("the offer was changed in contracts")
    if agreement.status == "proposed":
        deals.agree(db, agreement_id, agreement.version)


def request_invoice(db: Session, request_id: str, agreement_id: str, asked_by_name: str) -> None:
    """Asks Finance for the invoice, as "Ask for invoice" does (BIL-1b). Already asked: nothing changes."""
    if db.scalar(select(BillingRequest.id).where(BillingRequest.agreement_id == agreement_id).limit(1)) is None:
        agreement = db.get(Agreement, agreement_id, populate_existing=True)
        billing.ask(db, request_id, agreement_id, agreement.version, asked_by_name)


def drop(db: Session, agreement_id: str, reason: str, by_name: str) -> None:
    """The offer is off before any money came: a proposed deal is lost; an agreed one that never started is cancelled
    and Finance is told. One that has started stays."""
    agreement = db.get(Agreement, agreement_id)
    if agreement is None:
        return
    deals.lock_clients(db, agreement.client_id, None)
    agreement = db.get(Agreement, agreement_id, populate_existing=True)
    if jobs(db, [agreement_id])[agreement_id].money in (PART_PAID, PAID):
        return  # money came: this is not undone from a ticket
    if agreement.status == "proposed":
        deals.lose(db, agreement_id, agreement.version, reason)
        return
    # A job released before payment is active; with no work and no money it is taken back too.
    if agreement.status != "agreed" and not (agreement.kind == PAID_JOB and agreement.status == "active"):
        return
    lines = db.scalars(select(AgreementLine).where(AgreementLine.agreement_id == agreement_id,
                                                   AgreementLine.state == "live")).all()
    covers = db.scalars(select(Entitlement).where(
        Entitlement.agreement_line_id.in_([line.id for line in lines]), Entitlement.status != "cancelled")).all()
    for cover in covers:
        cover.status, cover.cancel_kind = "cancelled", "contract_cancelled"
    agreement.status, agreement.closed_reason = "cancelled", reason
    agreement.closed_at = agreement.updated_at = dt.datetime.now(dt.timezone.utc)
    agreement.closed_by = context.current_actor().person_id
    events.record(db, "job_withdrawn", note=reason, client_id=agreement.client_id, agreement_id=agreement.id,
                  detail={"number": agreement.number})
    billing.tell_cancelled(db, agreement, reason, by_name)
    for line in lines:
        line.state = "void"
    db.flush()


def jobs(db: Session, agreement_ids) -> dict[str, Job]:
    """Where the work and the money of each of these agreements stand. A fixed number of queries."""
    ids = list(dict.fromkeys(filter(None, agreement_ids)))
    if not ids:
        return {}
    numbers = dict(db.execute(select(Agreement.id, Agreement.number).where(Agreement.id.in_(ids))).all())
    started = set(db.scalars(
        select(AgreementLine.agreement_id).join(Entitlement, Entitlement.agreement_line_id == AgreementLine.id)
        .where(AgreementLine.agreement_id.in_(ids), Entitlement.status == "active")))
    requests = db.execute(
        select(BillingRequest.agreement_id, BillingRequest.state, InvoiceRef.status, InvoiceRef.open_amount,
               InvoiceRef.payments)
        .outerjoin(InvoiceRef, InvoiceRef.request_id == BillingRequest.id)
        .where(BillingRequest.agreement_id.in_(ids), BillingRequest.state != "withdrawn")
        .order_by(BillingRequest.asked_at, BillingRequest.id)).all()
    latest = {row.agreement_id: row for row in requests}
    found = {}
    for agreement_id, number in numbers.items():
        money, paid_on, sent = NOT_ASKED, None, False
        if (row := latest.get(agreement_id)) is not None:
            money = ASKED
            sent = row.status in ("sent", "partially_paid", "paid")
            if row.state == "refused":
                money = REFUSED
            elif row.status == "void":
                money = VOIDED
            elif row.status == "partially_paid":
                money = PART_PAID
            elif row.status == "paid" and row.open_amount == 0:
                money = PAID
                days = [dt.date.fromisoformat(p["date"]) for p in row.payments or () if not p["reversed"]]
                paid_on = max(days, default=None)
        found[agreement_id] = Job(agreement_id, number, agreement_id in started, money, paid_on, sent)
    return found


def waive(db: Session, agreement_id: str, reason: str, by_name: str) -> None:
    """Nobody will be asked to pay: a request that is out is cancelled, and a paid job is never offered for invoicing
    again. Cover that started stays. The caller has seen to it that no money came."""
    agreement = db.get(Agreement, agreement_id)
    deals.lock_clients(db, agreement.client_id, None)
    agreement = db.get(Agreement, agreement_id, populate_existing=True)
    billing.tell_cancelled(db, agreement, reason, by_name)
    if agreement.kind == PAID_JOB:
        for line in db.scalars(select(AgreementLine).where(AgreementLine.agreement_id == agreement_id,
                                                           AgreementLine.state == "live")):
            line.state = "void"
    db.flush()


def _version(db: Session, agreement_id: str) -> int:
    return db.get(Agreement, agreement_id, populate_existing=True).version


def ask_release(db: Session, agreement_id: str, reason: str) -> None:
    releasing.ask(db, agreement_id, _version(db, agreement_id), reason)


def release_job(db: Session, agreement_id: str, reason: str) -> None:
    releasing.release(db, agreement_id, _version(db, agreement_id), reason)


def keep_job_waiting(db: Session, agreement_id: str, reason: str, request_id: str) -> None:
    releasing.keep_waiting(db, agreement_id, _version(db, agreement_id), reason, request_id)


def release_requests(db: Session, agreement_ids) -> dict[str, ReleaseAsked]:
    """The release each of these agreements is asked for and not answered. A fixed number of queries."""
    ids = list(dict.fromkeys(filter(None, agreement_ids)))
    if not ids:
        return {}
    found = db.scalars(select(ManagerRequest).where(
        ManagerRequest.agreement_id.in_(ids), ManagerRequest.kind == "release", ManagerRequest.status == "open")).all()
    names = names_of(db, [one.asked_by for one in found])
    return {one.agreement_id: ReleaseAsked(one.id, one.reason, names.get(one.asked_by), one.asked_at) for one in found}


def payers(db: Session, client_id: str, line_id: str) -> list[tuple[str, str]]:
    """Who can be billed for work on this product, the usual one first: the distributor it was bought through."""
    through = sorted(clients.distributors_of(db, [line_id]))
    ids = list(dict.fromkeys([*through, client_id]))
    archived, names = clients.archived_ids(db, ids), clients.client_names(db, ids)
    return [(one, names[one]) for one in ids if one not in archived]
