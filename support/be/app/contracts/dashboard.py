"""What needs attention on the Contracts start page (CON-8). Worked out when asked; nothing is stored or changed.

A person sees only the lines they can act on. "Released, not paid" is every contract with cover that was released early,
still runs, and whose invoice Finance has not said is paid in full (BIL-3b; payments.py).
"""
import datetime as dt
from dataclasses import dataclass, replace
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.contracts import answering, billing, cover, direct_cover, listing, payments
from app.contracts.ending import ending_soon, without_archived
from app.contracts.models import (Agreement, AgreementLine, BillingRequest, BillingRequestLine, Entitlement, Event,
                                  InvoiceRef, ManagerRequest)
from app.contracts.numbering import CAIRO
from app.service.people import names_of

WRITE = "contracts.agreement.write"
RELEASE = "contracts.cover.release"
CLIENTS = "contracts.client.read"
ASK = "contracts.billing.request"


@dataclass(frozen=True)
class Item:
    """One line of "Needs attention". `on`: the day asked, the follow-up date, the last day of cover, or the day of the
    release, or the day a subscription is to be answered by. Without a contract (a free year, cloud or free cover) there is no
    number: open the client."""

    # release_asked, import_asked, cloud_to_confirm, payment_reversed, follow_up, ending, refused, no_invoice,
    # released_unpaid
    kind: str
    client_id: str
    agreement_id: str | None = None
    number: str | None = None
    on: dt.date | None = None
    days: int | None = None  # ending: days left, 0 is today; cloud_to_confirm: working days late
    by: str | None = None  # who asked; cloud_to_confirm: who added the product
    sites: tuple[str, ...] = ()
    lines: int = 0
    client_name: str = ""
    note: str | None = None  # refused: what Finance said
    amount: Decimal | None = None  # payment_reversed
    currency: str | None = None
    alert_id: str | None = None
    version: int | None = None  # of the reversed payment's alert: sent back with the note


def today(at: dt.datetime) -> dt.date:
    return cover.today_in(CAIRO.key, at)


def _with_lines(db: Session, items: list[Item]) -> list[Item]:
    """Fills in the sites and the number of live lines of the items that name a contract."""
    found: dict[str, list[str]] = {}
    for agreement_id, line_id in db.execute(
            select(AgreementLine.agreement_id, AgreementLine.client_product_id).where(
                AgreementLine.state == "live",
                AgreementLine.agreement_id.in_({item.agreement_id for item in items}))):
        found.setdefault(agreement_id, []).append(line_id)
    places = clients.cover_lines(db, {line_id for lines in found.values() for line_id in lines})
    names = clients.site_names(db, {place.counts_at for place in places.values()})
    return [replace(item, lines=len(own), sites=tuple(sorted({names[places[line_id].counts_at] for line_id in own})))
            for item in items for own in [found.get(item.agreement_id, [])]]


def _release_asked(db: Session) -> list[Item]:
    asked = db.execute(select(ManagerRequest, Agreement).join(Agreement, Agreement.id == ManagerRequest.agreement_id)
                       .where(ManagerRequest.kind == "release", ManagerRequest.status == "open")
                       .order_by(ManagerRequest.asked_at, ManagerRequest.id)).all()
    names = names_of(db, [request.asked_by for request, _ in asked])
    return _with_lines(db, [
        Item("release_asked", agreement.client_id, agreement.id, agreement.number,
             request.asked_at.astimezone(CAIRO).date(), by=names.get(request.asked_by))
        for request, agreement in asked])


def _import_asked(db: Session) -> list[Item]:
    """Grace and free cover that an import left for a manager."""
    return [Item("import_asked", r.client_id, r.agreement_id, r.number, r.at.astimezone(CAIRO).date(), by=r.by,
                 sites=tuple(sorted({line.site_name for line in r.lines})), lines=len(r.lines))
            for r in answering.waiting(db)]


def _cloud_to_confirm(db: Session) -> list[Item]:
    return [Item("cloud_to_confirm", row["client_id"], on=row["answer_by"], days=row["late_working_days"],
                 by=row["added_by"], sites=(row["site_name"],), lines=1) for row in direct_cover.waiting(db)]


def _follow_ups(db: Session, at: dt.datetime) -> list[Item]:
    due = db.scalars(select(Agreement).where(Agreement.status == "proposed", Agreement.follow_up_on <= today(at))
                     .order_by(Agreement.follow_up_on, Agreement.number)).all()
    return _with_lines(db, [Item("follow_up", a.client_id, a.id, a.number, a.follow_up_on) for a in due])


def _ending(db: Session, at: dt.datetime) -> list[Item]:
    """Cover that ends soon with no renewal and nothing that runs on: one line per contract, or per client and kind
    for cover without a contract. The soonest end counts."""
    groups: dict[tuple, list] = {}
    for one in without_archived(db, ending_soon(db, listing.ENDING_DAYS, at=at)):
        if not one.followed and not one.not_renewing:
            key = one.agreement_id or (one.client_id, one.kind)
            groups.setdefault(key, []).append(one)
    # Where sites in two time zones end on one date, the one whose day is furthest on has the fewest days left.
    soonest = sorted(((min(group, key=lambda e: (e.ends_on, e.days_left)), group) for group in groups.values()),
                     key=lambda g: (g[0].ends_on, g[0].days_left, g[0].agreement_number or "", g[0].client_id))
    names = clients.site_names(db, {one.site_id for group in groups.values() for one in group})
    return [Item("ending", first.client_id, first.agreement_id, first.agreement_number, first.ends_on, first.days_left,
                 sites=tuple(sorted({names[one.site_id] for one in group})), lines=len(group))
            for first, group in soonest]


def _released_unpaid(db: Session, at: dt.datetime) -> list[Item]:
    earliest = at.astimezone(dt.timezone.utc).date() - dt.timedelta(days=1)  # a site's day is at most one behind
    released = db.execute(
        select(Entitlement.client_product_id, Entitlement.end_date, AgreementLine.id, Agreement)
        .join(AgreementLine, AgreementLine.id == Entitlement.agreement_line_id)
        .join(Agreement, Agreement.id == AgreementLine.agreement_id)
        .where(Entitlement.status == "active", Entitlement.released_early, Entitlement.end_date >= earliest)).all()
    lines = clients.cover_lines(db, {product_line for product_line, _, _, _ in released})
    # By the contract's line, not the client's product: one product can have a paid period and an unpaid one.
    paid = set(db.scalars(
        select(BillingRequestLine.agreement_line_id)
        .join(BillingRequest, BillingRequest.id == BillingRequestLine.request_id)
        .join(InvoiceRef, InvoiceRef.request_id == BillingRequest.id)
        .where(BillingRequest.state == "open", InvoiceRef.status == "paid", InvoiceRef.open_amount == 0)))
    running = {agreement.id: agreement for product_line, end_date, line_id, agreement in released
               if line_id not in paid and end_date >= cover.today_in(lines[product_line].time_zone, at)}
    when = dict(db.execute(select(Event.agreement_id, func.max(Event.at))
                           .where(Event.kind == "released", Event.agreement_id.in_(running))
                           .group_by(Event.agreement_id)).all())
    items = [Item("released_unpaid", a.client_id, a.id, a.number,
                  when[a.id].astimezone(CAIRO).date() if a.id in when else None) for a in running.values()]
    return _with_lines(db, sorted(items, key=lambda item: (item.on or dt.date.min, item.number)))


def _reversed(db: Session) -> list[Item]:
    return _with_lines(db, [
        Item("payment_reversed", one.client_id, one.agreement_id, one.number, one.alert.reversed_on or one.raised_on,
             amount=one.alert.amount, currency=one.alert.currency, alert_id=one.alert.id, version=one.alert.version)
        for one in payments.open_alerts(db)])


def _billing(db: Session) -> list[Item]:
    """What Finance refused and was not sent again, then the agreed contracts no invoice was asked for."""
    fresh, again = billing.waiting_to_ask(db)
    again.sort(key=lambda one: (one[1].closed_at, one[1].id), reverse=True)
    refused = [Item("refused", a.client_id, a.id, a.number, request.closed_at.astimezone(CAIRO).date(),
                    by=request.closed_by_name, note=request.closed_reason) for a, request, _ in again]
    agreed = sorted((a for a, _ in fresh if a.status == "agreed"), key=lambda a: a.number)
    return _with_lines(db, refused + [Item("no_invoice", a.client_id, a.id, a.number) for a in agreed])


def unpaid(db: Session) -> list[payments.Amount] | None:
    """Unpaid on sent invoices, per currency. None: Finance has told of no invoice yet, so there is no number."""
    return payments.totals(payments.owed(db)) if payments.any_invoice(db) else None


def attention(db: Session, permissions: frozenset[str], at: dt.datetime) -> list[Item]:
    """In the order of the screen: what waits for an answer first. Every site's day is taken at the instant `at`."""
    items: list[Item] = []
    if RELEASE in permissions:
        items += _release_asked(db)
    if RELEASE in permissions and CLIENTS in permissions:  # both answers name the client (app/contracts routes)
        items += _import_asked(db) + _cloud_to_confirm(db)
    if RELEASE in permissions:
        items += _reversed(db)
    if WRITE in permissions:
        # A line without a contract opens the client, so it is only for who may see clients.
        items += _follow_ups(db, at) + [i for i in _ending(db, at) if i.agreement_id or CLIENTS in permissions]
    if ASK in permissions:
        items += _billing(db)
    if WRITE in permissions or RELEASE in permissions:
        items += _released_unpaid(db, at)
    names = clients.client_names(db, [item.client_id for item in items])
    return [replace(item, client_name=names[item.client_id]) for item in items]
