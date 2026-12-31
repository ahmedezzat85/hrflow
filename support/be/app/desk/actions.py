"""What a person does with a ticket (TKT-4): the steps of its life and the changes after it is saved. Each takes the
ticket `life.lock` returned, refuses what the ticket does not allow, and writes its line of history."""
import datetime as dt

from sqlalchemy.orm import Session

from app.clients import api as clients
from app.desk import charges, life, notices, offers, reports, ticket_versions, tickets
from app.desk.models_tickets import CLOSED, DUPLICATE, NEW, OPEN, RESOLVED, WAITING, Ticket, TicketEvent
from app.service.api import may_work_tickets

# Fixed texts the screens know.
IS_CLOSED = "ticket is closed"
NOT_NOW = "not possible in this status"
NOT_A_WORKER = "person may not work tickets"
NOTE_NEEDED = "a note is needed"
PRODUCT_NEEDED = "product is needed"
BOUGHT_NEEDED = "bought through is needed"
NOT_SAME_CLIENT = "not a ticket of this client"
FIRST_IS_DUPLICATE = "ticket is a duplicate"


def _only(ticket: Ticket, *statuses: str) -> None:
    if ticket.status == CLOSED:
        raise life.Refused(IS_CLOSED)
    if statuses and ticket.status not in statuses:
        raise life.Refused(NOT_NOW)


def _event(db: Session, ticket: Ticket, kind: str, person_id: str, detail: dict, note: str | None = None) -> None:
    db.add(TicketEvent(ticket_id=ticket.id, kind=kind, actor_id=person_id, detail=detail, note=note or None))
    db.flush()


def take(db: Session, ticket: Ticket, person_id: str) -> None:
    _only(ticket, NEW)
    if not may_work_tickets(db, person_id):
        raise life.Refused(NOT_A_WORKER)
    ticket.owner_id = person_id
    life.move(db, ticket, OPEN, "taken", person_id)


def assign(db: Session, ticket: Ticket, person_id: str, to_id: str, note: str) -> None:
    _only(ticket)
    if not may_work_tickets(db, to_id):
        raise life.Refused(NOT_A_WORKER)
    if to_id == ticket.owner_id:
        return
    detail = {"from": ticket.owner_id, "to": to_id}
    ticket.owner_id = to_id
    if ticket.status == NEW:
        life.move(db, ticket, OPEN, "assigned", person_id, detail=detail, note=note or None)
    else:
        _event(db, ticket, "assigned", person_id, detail, note)
    notices.assigned(db, ticket, person_id, to_id)


def wait(db: Session, ticket: Ticket, person_id: str, reason: str, note: str) -> None:
    _only(ticket, OPEN, WAITING)
    life.move(db, ticket, WAITING, "waiting", person_id, wait_reason=reason, detail={"reason": reason},
              note=note or None)


def set_open(db: Session, ticket: Ticket, person_id: str) -> None:
    _only(ticket, WAITING)
    life.set_open(db, ticket, person_id)


def reopen(db: Session, ticket: Ticket, person_id: str) -> None:
    _only(ticket, RESOLVED)
    life.move(db, ticket, OPEN, life.REOPENED, person_id)


def _bought(db: Session, ticket: Ticket, bought: str, distributor_id: str, may_write_clients: bool) -> None:
    """Under a cloud subscription the line must say who it was bought through: stored on the client's product."""
    line_id = ticket.client_product_id
    if (not clients.cover_lines(db, [line_id])[line_id].in_subscription
            or clients.bought_through(db, [line_id])[line_id][0] != "not_set"):
        return
    if not bought:
        raise life.Refused(BOUGHT_NEEDED)
    if not may_write_clients:
        raise tickets.NotAllowed
    clients.set_bought(db, ticket.client_id, line_id, bought, distributor_id)


def set_product(db: Session, ticket: Ticket, person_id: str, *, site_id: str, product_id: str, note: str,
                may_write_clients: bool, bought: str = "", distributor_id: str = "",
                finishing: bool = False) -> None:
    """The cover is checked again and both answers are kept. `site_id` empty: the ticket's site, or the only one."""
    _only(ticket)
    if ticket.client_id is None or not product_id:
        raise life.Refused(PRODUCT_NEEDED)
    before = ticket.client_product_id
    if site_id and ((site := clients.site_at(db, site_id)) is None or site.client_id != ticket.client_id):
        raise life.Refused(tickets.UNKNOWN_SITE)
    at, found = site_id or ticket.site_id, None
    if at:
        at, _ = clients.site_family(db, at)  # a site joined into another: the one that counts today
        counting = clients.line_ids_counting_at(db, [at])
        lines = clients.places(db, set(counting) - clients.archived_among(db, counting)).values()
        found = next((line for line in sorted(lines, key=lambda line: (line.site_id != at, line.id))
                      if line.product_id == product_id), None)
    if found is not None:
        ticket.site_id, ticket.client_product_id = found.site_id, found.id
    else:
        ticket.site_id, ticket.client_product_id = tickets.place(db, ticket.client_id, at or "", product_id,
                                                                 may_write_clients)
    if ticket.client_product_id != before:
        _event(db, ticket, "product", person_id, {"from": before, "to": ticket.client_product_id}, note)
        tickets.check_cover_again(db, ticket, person_id)
        offers.withdraw_unpaid(db, ticket, person_id)
        tickets.sync_clocks(db, ticket, person_id, may_withdraw=not finishing)
        offers.go_on(db, ticket, person_id)
    if ticket.status == RESOLVED or bought:
        _bought(db, ticket, bought, distributor_id, may_write_clients)
    if ticket.status == RESOLVED:
        _versioned(db, ticket)


def _finish(db: Session, ticket: Ticket, person_id: str, *, site_id: str, product_id: str, bought: str,
            distributor_id: str, may_write_clients: bool) -> None:
    """A ticket is not finished without a client and a product, filled in here if missing."""
    if product_id:
        set_product(db, ticket, person_id, site_id=site_id, product_id=product_id, note="",
                    may_write_clients=may_write_clients, finishing=True)
    if ticket.client_id is None or ticket.client_product_id is None:
        raise life.Refused(PRODUCT_NEEDED)
    _bought(db, ticket, bought, distributor_id, may_write_clients)


def _versioned(db: Session, ticket: Ticket) -> None:
    """Solved: an install or upgrade says what is installed now (proposal D)."""
    if ticket_versions.missing(db, ticket):
        raise life.Refused(ticket_versions.VERSION_NEEDED)


def resolve(db: Session, ticket: Ticket, person_id: str, note: str, **product) -> None:
    _only(ticket, OPEN, WAITING)
    if not note:
        raise life.Refused(NOTE_NEEDED)
    _finish(db, ticket, person_id, **product)
    reports.required(db, ticket)
    _versioned(db, ticket)
    life.move(db, ticket, RESOLVED, "resolved", person_id, note=note)
    charges.work_done(db, ticket)


def close(db: Session, ticket: Ticket, person_id: str, reason: str, note: str, **product) -> None:
    _only(ticket)
    _finish(db, ticket, person_id, **product)
    if reason == life.SOLVED:
        reports.required(db, ticket)
        _versioned(db, ticket)
    life.move(db, ticket, CLOSED, life.CLOSED_EVENT, person_id, close_reason=reason, detail={"reason": reason},
              note=note or None)
    charges.ticket_closed(db, ticket, person_id, reason)


def duplicate(db: Session, ticket: Ticket, person_id: str, of_id: str, note: str, **product) -> None:
    _only(ticket)
    first = db.get(Ticket, of_id)
    if first is None or first.id == ticket.id or first.client_id != ticket.client_id:
        raise life.Refused(NOT_SAME_CLIENT)
    if first.duplicate_of_id is not None:  # link to the first one; this also keeps two from naming each other
        raise life.Refused(FIRST_IS_DUPLICATE)
    _finish(db, ticket, person_id, **product)
    ticket.duplicate_of_id = first.id
    life.move(db, ticket, CLOSED, life.CLOSED_EVENT, person_id, close_reason=DUPLICATE,
              detail={"reason": DUPLICATE, "duplicate_of": first.id}, note=note or None)
    charges.ticket_closed(db, ticket, person_id, DUPLICATE)


def set_priority(db: Session, ticket: Ticket, person_id: str, priority: str) -> None:
    _only(ticket)
    if priority != ticket.priority:
        detail = {"from": ticket.priority, "to": priority}
        ticket.priority = priority
        _event(db, ticket, "priority", person_id, detail)
        tickets.sync_clocks(db, ticket, person_id, priority_before=detail["from"])
        offers.go_on(db, ticket, person_id)  # a critical job does not wait for the money


def set_work_kind(db: Session, ticket: Ticket, person_id: str, work_kind: str) -> None:
    _only(ticket)
    if work_kind != ticket.work_kind:
        detail = {"from": ticket.work_kind, "to": work_kind}
        ticket.work_kind = work_kind
        _event(db, ticket, "work_kind", person_id, detail)
        tickets.check_cover_again(db, ticket, person_id)
        tickets.sync_clocks(db, ticket, person_id)
        if ticket.status == RESOLVED:
            _versioned(db, ticket)


def set_first_contact(db: Session, ticket: Ticket, person_id: str, typed: dt.datetime) -> None:
    _only(ticket)
    moment = tickets.contact_time(typed, dt.datetime.now(dt.timezone.utc))
    if moment != ticket.first_contact_at:
        detail = {"from": ticket.first_contact_at.isoformat(), "to": moment.isoformat()}
        ticket.first_contact_at = moment
        _event(db, ticket, "first_contact", person_id, detail)
        tickets.check_cover_again(db, ticket, person_id)
        tickets.sync_clocks(db, ticket, person_id)
