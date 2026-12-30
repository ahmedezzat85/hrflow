"""One contract's page (CON-1c): its terms, its lines with what the cover rules say of each today, and its history.

Read only. The history is the contract's events, with the two things that follow from dates and not from a person: the
day cover started and the day it ended.
"""
import datetime as dt
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.contracts import grace, listing, payments
from app.contracts.deals import UnknownAgreement
from app.contracts.models import Agreement, AgreementLine, Event, SlaPolicy
from app.contracts.numbering import CAIRO
from app.service.people import names_of


@dataclass(frozen=True)
class PageLine:
    id: str
    site_id: str
    site_name: str
    product_id: str
    product_name: str
    start_date: dt.date | None
    end_date: dt.date | None
    amount: Decimal | None
    cover: listing.Standing
    grace_from: dt.date | None  # grace now or ahead: kept beside the contract's term, which it does not change
    grace_until: dt.date | None


@dataclass(frozen=True)
class Past:
    """One line of the history. `kind`: an event kind, or "cover_started" or "cover_ran_out"."""

    on: dt.date
    kind: str
    by: str | None = None  # None: not a person, or not in the staff copy
    note: str | None = None  # why Finance refused, or what was said to Finance on sending again
    billed_to: str | None = None  # sent again to another payer than the contract's


@dataclass(frozen=True)
class Page:
    id: str
    number: str
    version: int
    status: str  # one of listing.TABS
    client_id: str
    client_name: str
    billed_to_id: str | None
    billed_to_name: str | None
    owner_id: str | None
    owner_name: str | None
    follow_up_on: dt.date | None
    currency: str
    pricing: str
    total: Decimal | None
    start_date: dt.date | None
    end_date: dt.date | None
    cover: listing.Standing
    sla_policy_name: str | None
    closed_reason: str | None
    closed_by_name: str | None
    closed_on: dt.date | None
    lines: list[PageLine]
    history: list[Past]  # newest first
    money: payments.Money | None  # None: nothing is known of an invoice (BIL-3b)
    bills: list[payments.Bill]  # the open requests, the oldest first
    closed_alerts: list[payments.Alert]  # reversed payments of an invoice that was unlinked since (BIL-3d)


def _kind(event: Event) -> str:
    if event.kind == "cover_not_started":
        return f"{event.kind}_{event.detail.get('reason')}"
    if event.kind == "billing_asked" and event.detail.get("replaces"):
        return "billing_asked_again"
    return event.kind


def _past(event: Event, names: dict[str, str]) -> Past:
    on, kind = event.at.astimezone(CAIRO).date(), _kind(event)
    if event.kind == "billing_refused":  # a person of HRFlow, as its message names them
        return Past(on, kind, event.detail.get("by"), event.detail.get("reason"))
    if event.kind == "payment_reversal_noted":
        return Past(on, kind, names.get(event.actor_id or ""), event.manager_reason)
    again = kind == "billing_asked_again"
    return Past(on, kind, names.get(event.actor_id or ""), event.detail.get("note") if again else None,
                event.detail.get("billed_to_name") if again and event.detail.get("other_payer") else None)


def _history(db: Session, agreement: Agreement, stands: listing.Standing, ran: list[listing.Days]) -> list[Past]:
    events = db.scalars(select(Event).where(Event.agreement_id == agreement.id).order_by(Event.at, Event.id)).all()
    names = names_of(db, [event.actor_id for event in events])
    # "Cover started" comes from the covers themselves (below). Why paid cover did not start is in the kind.
    past = [_past(event, names) for event in events if event.kind != "cover_started"]
    if ran:  # the earliest day that has arrived, each at its own site
        earliest = min(first for first, _ in ran)
        past.append(Past(earliest, "cover_started"))
        # A later payment that started more cover (added lines) is shown on its own day, once that day has arrived.
        today = dt.datetime.now(CAIRO).date()
        later = {dt.date.fromisoformat(day) for event in events if event.kind == "cover_started"
                 for day in event.detail.get("started_on", ())}
        past.extend(Past(day, "cover_started") for day in sorted(later) if earliest < day <= today)
    if stands.note == "ended" and stands.on is not None:
        past.append(Past(stands.on, "cover_ran_out"))
    # A stable sort, then reversed: of one day, what was done later is above.
    return sorted(past, key=lambda one: one.on)[::-1]


def contract_page(db: Session, agreement_id: str) -> Page:
    agreement = db.get(Agreement, agreement_id)
    if agreement is None:
        raise UnknownAgreement
    lines = listing.lines_shown(db, [agreement])
    # The standing of a proposed, lost or cancelled contract comes from its status, whatever its lines' cover says.
    said = listing.judged(db, lines, [agreement], each_line=True)[agreement.id]
    stands = listing.standing(agreement, bool(lines[agreement.id]), said.places, said.ran)
    # Lines cancelled before they started stay on a contract that goes on, and their share stays in its total.
    shown = {line.id for line in lines[agreement.id]}
    cancelled = [line for line in db.scalars(select(AgreementLine).where(
        AgreementLine.agreement_id == agreement.id, AgreementLine.state == "void")) if line.id not in shown]
    booked = {line.client_product_id for line in [*lines[agreement.id], *cancelled]}
    places = clients.places(db, booked)
    # A site joined into another is shown by the name of the one it counts at now; the line itself stays as it was.
    counting = clients.cover_lines(db, booked)
    site_names = clients.site_names(db, {one.counts_at for one in counting.values()})

    kept = grace.kept(db, {line.id: counting[line.client_product_id].time_zone for line in lines[agreement.id]})

    rows = []
    for line in [*lines[agreement.id], *cancelled]:
        place = places[line.client_product_id]
        site_id = counting[line.client_product_id].counts_at
        if line.id in shown:
            own, ran = said.lines[line.id]
            says = listing.standing(agreement, True, [own], ran)
        else:
            says = listing.Standing("none", "line_cancelled")
        rows.append(PageLine(
            line.id, site_id, site_names[site_id], place.product_id, place.product_name,
            line.start_date or agreement.start_date, line.end_date or agreement.end_date, line.amount,
            says, *kept.get(line.id, (None, None))))
    rows.sort(key=lambda row: (row.site_name, row.site_id, row.product_name, row.id))

    policy = db.scalar(select(SlaPolicy.name).where(
        SlaPolicy.id == agreement.sla_policy_id if agreement.sla_policy_id else SlaPolicy.is_default))
    names = clients.client_names(db, [agreement.client_id, agreement.billed_to_id])
    people = names_of(db, [agreement.owner_id, agreement.closed_by])
    money, bills = payments.of_contract(db, agreement.id)
    return Page(
        money=money, bills=bills, closed_alerts=payments.alerts_of_closed(db, agreement.id),
        id=agreement.id, number=agreement.number, version=agreement.version,
        status=listing.shown_status(agreement, stands),
        client_id=agreement.client_id, client_name=names[agreement.client_id],
        billed_to_id=agreement.billed_to_id, billed_to_name=names.get(agreement.billed_to_id or ""),
        owner_id=agreement.owner_id, owner_name=people.get(agreement.owner_id or ""),
        follow_up_on=agreement.follow_up_on, currency=agreement.currency, pricing=agreement.pricing,
        total=agreement.total, start_date=agreement.start_date,
        end_date=listing.last_day(agreement, lines[agreement.id]), cover=stands, sla_policy_name=policy,
        closed_reason=agreement.closed_reason, closed_by_name=people.get(agreement.closed_by or ""),
        closed_on=agreement.closed_at and agreement.closed_at.astimezone(CAIRO).date(),
        lines=rows, history=_history(db, agreement, stands, said.ran))
