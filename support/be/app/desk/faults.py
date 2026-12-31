"""Shared faults (OPS-3): one fault that hits several clients. It starts from a ticket; each ticket keeps its own
client, clocks and report. The cause and fix written here are copied into those reports, and one message goes to every
open ticket's conversation, naming no client.

Two changes of one fault wait for each other: the fault's row is locked first, then its tickets, always in the same
order."""
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.desk import life, naming, reports, thread
from app.desk.models_faults import SharedFault
from app.desk.models_tickets import CLIENT_SIDE, CLOSED, OUT, Ticket, TicketEvent, TicketMessage
from app.service.api import may_work_tickets

ADDED = "fault_added"  # history lines
REMOVED = "fault_removed"
TEXTS = ("summary", "cause", "fix", "actions")

# Fixed texts the screens know.
ALREADY_ADDED = "already added"
IN_ANOTHER = "in another shared fault"
NOT_A_PRODUCT = "unknown product"
NOT_A_WORKER = "person may not work tickets"
NO_CLIENT = "ticket has no client"
NUMBERS = 0x0FA017  # one number at a time


class Unknown(Exception):
    """No such shared fault."""


def tickets_of(db: Session, fault_id: str) -> list[Ticket]:
    """In the order they are locked."""
    return list(db.scalars(select(Ticket).where(Ticket.shared_fault_id == fault_id)
                           .order_by(Ticket.client_id, Ticket.id).execution_options(populate_existing=True)))


def lock(db: Session, fault_id: str) -> SharedFault:
    fault = db.scalar(select(SharedFault).where(SharedFault.id == fault_id).with_for_update()
                      .execution_options(populate_existing=True))
    if fault is None:
        raise Unknown
    return fault


def _clients(found: list[Ticket]) -> set[str]:
    return {t.client_id for t in found if t.client_id}


def named_in(db: Session, fault: SharedFault, found: list[Ticket]) -> list[str]:
    """Clients' names the fault's own texts hold: they go to every client, so none may be there."""
    return naming.found(db, _clients(found), [fault.title, *(getattr(fault, n) for n in TEXTS)])


def _join(db: Session, fault: SharedFault, ticket_id: str, person_id: str) -> None:
    ticket = life.lock(db, ticket_id)
    if ticket.shared_fault_id == fault.id:
        return
    if ticket.shared_fault_id is not None:
        raise life.Refused(IN_ANOTHER)
    if ticket.status == CLOSED:
        raise life.Refused(thread.CLOSED_TICKET)
    if ticket.client_id is None:
        raise life.Refused(NO_CLIENT)
    others = _clients(tickets_of(db, fault.id))
    if others - {ticket.client_id} and naming.found(
            db, {ticket.client_id}, [fault.title, *(getattr(fault, n) for n in TEXTS)]):
        raise life.Refused(naming.NAMES_A_CLIENT)
    ticket.shared_fault_id = fault.id
    db.add(TicketEvent(ticket_id=ticket.id, kind=ADDED, actor_id=person_id, detail={"to": fault.number}))
    db.flush()
    reports.copy_from_fault(db, [ticket.id], fault.cause, fault.fix)


def start(db: Session, fault_id: str, person_id: str, *, title: str, product_id: str, lead_id: str,
          ticket_ids: list[str]) -> SharedFault:
    """The same id again changes nothing."""
    title = " ".join(title.split())
    db.execute(select(func.pg_advisory_xact_lock(NUMBERS)))  # also the second of two presses waits here
    fault = db.get(SharedFault, fault_id)
    if fault is not None:
        same = (fault.title, fault.product_id, fault.lead_id, fault.created_by)
        if same != (title, product_id, lead_id, person_id):
            raise life.Refused(ALREADY_ADDED)
        return fault
    if clients.supported_product(db, product_id) is None:
        raise life.Refused(NOT_A_PRODUCT)
    if not may_work_tickets(db, lead_id):
        raise life.Refused(NOT_A_WORKER)
    found = list(db.execute(select(Ticket.client_id, Ticket.id).where(Ticket.id.in_(ticket_ids))))
    if len(found) != len(set(ticket_ids)):
        raise life.Unknown
    if naming.found(db, {client for client, _ in found}, [title]):
        raise life.Refused(naming.NAMES_A_CLIENT)
    seq = (db.scalar(select(func.max(SharedFault.seq))) or 0) + 1
    fault = SharedFault(id=fault_id, seq=seq, title=title, product_id=product_id, lead_id=lead_id,
                        created_by=person_id)
    db.add(fault)
    db.flush()
    for _, ticket_id in sorted(found, key=lambda row: (row[0] or "", row[1])):
        _join(db, fault, ticket_id, person_id)
    return fault


def add(db: Session, fault_id: str, ticket_id: str, person_id: str) -> SharedFault:
    fault = lock(db, fault_id)
    _join(db, fault, ticket_id, person_id)
    return fault


def remove(db: Session, fault_id: str, ticket_id: str, person_id: str) -> SharedFault:
    """A ticket that is not in the fault is left as it is."""
    fault = lock(db, fault_id)
    ticket = life.lock(db, ticket_id)
    if ticket.shared_fault_id == fault.id:
        ticket.shared_fault_id = None
        db.add(TicketEvent(ticket_id=ticket.id, kind=REMOVED, actor_id=person_id, detail={"from": fault.number}))
        db.flush()
        reports.take_back(db, ticket.id, fault.cause, fault.fix)
    return fault


def save_report(db: Session, fault_id: str, version: int, texts: dict[str, str]) -> SharedFault:
    """The one cause report. Cause and fix go into the report of every ticket, except where the client is archived."""
    fault = lock(db, fault_id)
    values = {name: texts.get(name, "").strip() or None for name in TEXTS}
    if all(getattr(fault, name) == value for name, value in values.items()):
        return fault
    if fault.version != version:
        raise life.Changed(fault_id)
    found = tickets_of(db, fault_id)
    if naming.found(db, _clients(found), [value for value in values.values() if value]):
        raise life.Refused(naming.NAMES_A_CLIENT)
    for name, value in values.items():
        setattr(fault, name, value)
    db.flush()
    archived = clients.archived_ids(db, _clients(found))
    held = [life.lock(db, t.id).id for t in found if t.client_id not in archived]
    reports.copy_from_fault(db, held, fault.cause, fault.fix)
    return fault


def update_all(db: Session, fault_id: str, batch: uuid.UUID, person_id: str, text: str) -> int:
    """Records one message as sent on every ticket still to be finished, and on a resolved one. Returns how many have
    it. The same batch again adds nothing."""
    fault = lock(db, fault_id)
    found = tickets_of(db, fault_id)
    if naming.found(db, _clients(found), [text]):
        raise life.Refused(naming.NAMES_A_CLIENT)
    count = 0
    for ticket in found:
        message_id = str(uuid.uuid5(batch, ticket.id))
        if db.get(TicketMessage, message_id) is None and life.status_now(db, [ticket])[ticket.id].status == CLOSED:
            continue
        thread.add(db, ticket.id, message_id, person_id, channel=CLIENT_SIDE, direction=OUT, text=text, how=None,
                   said_at=None, mentions=[])
        count += 1
    return count
