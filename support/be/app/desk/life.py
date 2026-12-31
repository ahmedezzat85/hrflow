"""The life of a ticket (architecture plan, section 4): New, Open, Waiting, Resolved, Closed. There is no status menu;
every change of status goes through here, and writes one line of history (codes and ids in `detail`, typed text only in
`note`).

A resolved ticket closes by itself after 3 working days. Nothing has to run for that: every reader asks `status_now`,
and every writer takes the ticket with `lock`, which first stores the closing that is due.
"""
import datetime as dt
from collections.abc import Collection
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.contracts import api as contracts
from app.desk import deadlines
from app.desk.models_tickets import CLOSED, OPEN, RESOLVED, WAITING, Ticket, TicketEvent

CLOSES_AFTER_WORKING_DAYS = 3
SOLVED = "solved"
REOPENED, SET_OPEN, CLOSED_EVENT = "reopened", "set_open", "closed"
ARCHIVED = "client is archived"  # fixed texts the screens know
CHANGED = "changed meanwhile"


class Unknown(Exception):
    """No such ticket."""


class Refused(Exception):
    def __init__(self, why: str):
        super().__init__(why)
        self.why = why


class Changed(Exception):
    """Someone saved the ticket after the person read it."""

    def __init__(self, ticket_id: str):
        super().__init__(CHANGED)
        self.ticket_id = ticket_id


@dataclass(frozen=True)
class Status:
    status: str
    close_reason: str | None
    since: dt.datetime
    closes_at: dt.datetime | None = None  # only while resolved


def status_now(db: Session, tickets: Collection[Ticket]) -> dict[str, Status]:
    """Where each ticket stands at this moment, by id. Changes nothing."""
    due = contracts.end_of_working_day_after(
        db, {t.status_since for t in tickets if t.status == RESOLVED}, CLOSES_AFTER_WORKING_DAYS)
    now = dt.datetime.now(dt.timezone.utc)
    found = {}
    for ticket in tickets:
        closes = due.get(ticket.status_since) if ticket.status == RESOLVED else None
        if closes is not None and closes <= now:
            found[ticket.id] = Status(CLOSED, SOLVED, closes)
        else:
            found[ticket.id] = Status(ticket.status, ticket.close_reason, ticket.status_since, closes)
    return found


def move(db: Session, ticket: Ticket, status: str, kind: str, actor_id: str | None, *, wait_reason: str | None = None,
         close_reason: str | None = None, detail: dict | None = None, note: str | None = None,
         at: dt.datetime | None = None) -> None:
    """One change of status with its line of history. The caller holds the ticket (`lock`) and has checked the step."""
    before = ticket.status
    if status in (RESOLVED, CLOSED):
        ticket.held = False  # nothing is left to pause
    ticket.status, ticket.wait_reason, ticket.close_reason = status, wait_reason, close_reason
    ticket.status_since = at or dt.datetime.now(dt.timezone.utc)
    db.add(TicketEvent(ticket_id=ticket.id, kind=kind, actor_id=actor_id, detail=detail or {}, note=note,
                       **({"at": at} if at else {})))
    db.flush()
    deadlines.moved(db, ticket, before, status, wait_reason, ticket.status_since)


def lock(db: Session, ticket_id: str, version: int | None = None, *, archived_too: bool = False) -> Ticket:
    """The ticket, for a change: its client is locked first, then its row. With `version`, as the person saw it.
    A resolved ticket past its 3 working days is closed here, before the caller looks at it. `archived_too`: for
    what HRFlow says about money, which is stored also for an archived client."""
    client_id = db.scalar(select(Ticket.client_id).where(Ticket.id == ticket_id))
    if client_id is not None:
        try:
            clients.lock_client(db, client_id)
        except clients.RecordChanged:  # raised once the row is locked
            if not archived_too:
                raise Refused(ARCHIVED)
    ticket = db.scalar(select(Ticket).where(Ticket.id == ticket_id).with_for_update()
                       .execution_options(populate_existing=True))
    if ticket is None:
        raise Unknown
    if ticket.client_id != client_id or (version is not None and ticket.version != version):
        raise Changed(ticket_id)
    now = status_now(db, [ticket])[ticket.id]
    if now.status != ticket.status:
        move(db, ticket, CLOSED, CLOSED_EVENT, None, close_reason=SOLVED, detail={"reason": SOLVED, "auto": True},
             at=now.since)
    return ticket


def client_replied(db: Session, ticket: Ticket, person_id: str) -> bool:
    """What the client said was logged: a resolved ticket opens again (true). A closed one never does.
    The caller took the ticket with `lock`."""
    if ticket.status != RESOLVED:
        return False
    move(db, ticket, OPEN, REOPENED, person_id, detail={"by": "client"})
    return True


def set_open(db: Session, ticket: Ticket, person_id: str) -> bool:
    """"Set back to Open" for a waiting ticket (true); any other stays as it is. The caller took it with `lock`."""
    if ticket.status != WAITING or ticket.held:  # paused until paid: the clock stays still
        return False
    move(db, ticket, OPEN, SET_OPEN, person_id)
    return True