"""What the ticket page shows beside the ticket itself (TKT-4): who has it, its history, the system at the site and
the earlier tickets there. Changes nothing."""
import datetime as dt

from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.desk import history, life, offers, releases, reports, systems
from app.desk.models_faults import IncidentReport, SharedFault
from app.desk.models_tickets import CLOSED, OPEN, WAITING, Ticket, TicketEvent
from app.service.api import names_of, ticket_workers

NOT_HISTORY = ("opened", "cover_checked", "message_logged", "file_purged")  # the thread and the cover band show these
EARLIER = 5


class Person(BaseModel):
    id: str
    name: str


class LinkedTicket(BaseModel):
    id: str
    number: str
    title: str
    status: str
    close_reason: str | None
    since: dt.datetime  # when it got that status


class HistoryLine(BaseModel):
    id: str
    at: dt.datetime
    kind: str
    by: str | None  # null: nobody (closed by itself), or not in our copy of the staff
    reason: str | None = None  # why it waits or was closed
    before: str | None = None  # of an assignment or a change: the name, code or product before
    after: str | None = None
    note: str | None = None
    offer_kind: str | None = None  # of a price: "hours", "fixed" or "annual"; no amount is in the history
    hours: int | None = None
    extra: bool = False
    answered_name: str | None = None  # who at the client said yes or no, and how
    answered_how: str | None = None


class SystemHere(BaseModel):
    product_name: str
    name: str | None
    number: str | None
    current_number: str | None
    behind: bool | None


class FaultHere(BaseModel):
    id: str
    number: str
    title: str
    tickets: int


class Around(BaseModel):
    site_id: str | None  # the one that counts today
    product_id: str | None
    wait_reason: str | None
    close_reason: str | None
    closes_at: dt.datetime | None
    owner: Person | None
    needs_bought: bool  # a cloud subscription that does not say who it was bought through
    linked_to: LinkedTicket | None
    duplicate_of: LinkedTicket | None
    history: list[HistoryLine]
    systems: list[SystemHere]
    earlier: list[LinkedTicket]
    fault: FaultHere | None  # the shared fault it is part of
    takes_report: bool  # critical, in a shared fault, or written already
    has_report: bool  # impact, cause and fix are written


def linked(db: Session, found: list[Ticket]) -> list[LinkedTicket]:
    now = life.status_now(db, found)
    return [LinkedTicket(id=t.id, number=t.number, title=t.title, status=now[t.id].status,
                   close_reason=now[t.id].close_reason, since=now[t.id].since) for t in found]


def of_client(db: Session, ticket: Ticket, typed: str) -> list[LinkedTicket]:
    """The client's other tickets, for "mark as duplicate": newest first, by number or title. A ticket that is itself
    a duplicate is not offered."""
    found = select(Ticket).where(Ticket.client_id == ticket.client_id, Ticket.id != ticket.id,
                                 Ticket.duplicate_of_id.is_(None))
    if typed := typed.strip().lower():
        found = found.where(or_(func.lower(Ticket.title).contains(typed, autoescape=True),
                                func.lower(Ticket.number).contains(typed, autoescape=True)))
    return linked(db, list(db.scalars(found.order_by(Ticket.created_at.desc()).limit(20))))


def assignees(db: Session) -> list[tuple[str, str, int]]:
    """Who may be assigned, and how many open or waiting tickets each has."""
    counts = dict(db.execute(select(Ticket.owner_id, func.count()).where(Ticket.status.in_((OPEN, WAITING)))
                             .group_by(Ticket.owner_id)).all())
    return [(person_id, name, counts.get(person_id, 0)) for person_id, name in ticket_workers(db)]


def _history(db: Session, ticket: Ticket, closed_itself: dt.datetime | None) -> list[HistoryLine]:
    events = list(db.scalars(select(TicketEvent).where(TicketEvent.ticket_id == ticket.id,
                                                       TicketEvent.kind.not_in(NOT_HISTORY))
                             .order_by(TicketEvent.at, TicketEvent.id)))
    people = names_of(db, [e.actor_id for e in events]
                      + [e.detail.get(k) for e in events if e.kind == "assigned" for k in ("from", "to")])
    places = clients.places(db, [e.detail[k] for e in events if e.kind == "product"
                                 for k in ("from", "to") if e.detail[k]])

    def said(kind: str, value: str | None) -> str | None:
        if kind == "targets":  # "first reply/solution", in minutes
            return f"{value[0]}/{value[1]}"
        if kind == "assigned":
            return people.get(value)
        if kind == "product":
            return places[value].product_name if value in places else None
        return value

    prices = {o.id: o for o in offers.of_ticket(db, ticket.id)}

    def price(e: TicketEvent) -> dict:
        offer = prices.get(e.detail.get("offer_id")) if e.kind in offers.OFFER_EVENTS else None
        if offer is None:
            return {}
        answered = e.kind in (offers.OFFER_ACCEPTED, offers.OFFER_DECLINED)
        return {"offer_kind": offer.kind, "hours": offer.hours, "extra": offer.extra,
                "answered_name": offer.answered_name if answered else None,
                "answered_how": offer.answered_how if answered else None}

    lines = [HistoryLine(id=str(e.id), at=e.at, kind=e.kind, by=people.get(e.actor_id), reason=e.detail.get("reason"),
                         before=said(e.kind, e.detail.get("from")), after=said(e.kind, e.detail.get("to")),
                         note=e.note, **price(e)) for e in events]
    if closed_itself is not None:  # and nothing has written that yet
        lines.append(HistoryLine(id="closing", at=closed_itself, kind=life.CLOSED_EVENT, by=None, reason=life.SOLVED))
    return lines


def _systems(db: Session, site_id: str, product_id: str) -> list[SystemHere]:
    found, _ = systems.systems_at(db, site_id)
    places = clients.places(db, {s.client_product_id for s in found})
    found = [s for s in found
             if s.no_longer_in_use_since is None and places[s.client_product_id].product_id == product_id]
    if not found:
        return []
    known = releases.releases_of(db, product_id)
    recorded = systems.records_of(db, [s.id for s in found])

    def shown(system) -> SystemHere:
        version = history.version_of(recorded.get(system.id, []))
        release = next((r for r in known if r.id == version), None)
        return SystemHere(product_name=places[system.client_product_id].product_name, name=system.name,
                          number=release.number if release else None,
                          current_number=known[0].number if known else None,
                          behind=release.id != known[0].id if release else None)

    return [shown(s) for s in found]


def _fault(db: Session, ticket: Ticket) -> FaultHere | None:
    fault = db.get(SharedFault, ticket.shared_fault_id) if ticket.shared_fault_id else None
    if fault is None:
        return None
    count = db.scalar(select(func.count()).select_from(Ticket).where(Ticket.shared_fault_id == fault.id))
    return FaultHere(id=fault.id, number=fault.number, title=fault.title, tickets=count)


def around(db: Session, ticket: Ticket) -> Around:
    now = life.status_now(db, [ticket])[ticket.id]
    line_id = ticket.client_product_id
    place = clients.places(db, [line_id])[line_id] if line_id else None
    site_id, sites = clients.site_family(db, ticket.site_id) if ticket.site_id else (None, [])
    needs_bought = bool(line_id and clients.cover_lines(db, [line_id])[line_id].in_subscription
                        and clients.bought_through(db, [line_id])[line_id][0] == "not_set")
    earlier = []
    if sites:
        earlier = list(db.scalars(select(Ticket).where(
            Ticket.client_id == ticket.client_id, Ticket.site_id.in_(sites), Ticket.created_at < ticket.created_at)
            .order_by(Ticket.created_at.desc()).limit(EARLIER)))
    others = list(db.scalars(select(Ticket).where(
        Ticket.id.in_([i for i in (ticket.linked_to_id, ticket.duplicate_of_id) if i]))))
    shown = {one.id: one for one in linked(db, others)}
    owner = ticket.owner_id
    closed_itself = now.since if now.status == CLOSED and ticket.status != CLOSED else None
    return Around(
        site_id=site_id, product_id=place.product_id if place else None, wait_reason=ticket.wait_reason,
        close_reason=now.close_reason, closes_at=now.closes_at,
        owner=Person(id=owner, name=names_of(db, [owner]).get(owner, "")) if owner else None,
        needs_bought=needs_bought, linked_to=shown.get(ticket.linked_to_id),
        duplicate_of=shown.get(ticket.duplicate_of_id), history=_history(db, ticket, closed_itself),
        systems=_systems(db, site_id, place.product_id) if place and site_id else [], earlier=linked(db, earlier),
        fault=_fault(db, ticket), takes_report=reports.takes_report(ticket, db.get(IncidentReport, ticket.id)),
        has_report=reports.complete(db, ticket.id))
