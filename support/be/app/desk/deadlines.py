"""What writes a ticket's clocks (SLA-1). The caller holds the ticket (`life.lock`, or is opening it) and commits.

- `sync` after anything that can change the targets or whether work may start: opening, and a change of product,
  priority, kind of work or first contact.
- `moved` with every change of status, `replied` with every reply sent to the client.
"""
import datetime as dt

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contracts import api as contracts
from app.desk import clocks, owed, paid
from app.desk.models_tickets import (CLOSED, CRITICAL, RESOLVED, WAITING, Ticket, TicketClock, TicketEvent,
                                     TicketPause)

TARGETS_CHANGED = "targets"  # a line of history: the old and the new times, in minutes


def may_start(priority: str, cover_result: str, paid_for: bool) -> bool:
    """Covered, or still to confirm; a critical fault whatever its cover (M9, proposal A); or work the client has paid
    for, a manager has released, or a trusted client accepted within its limit (`paid_for`)."""
    return cover_result != "not_covered" or priority == CRITICAL or paid_for


def _copy(db: Session, row: TicketClock, agreement_id: str | None) -> None:
    for priority, (first, solution) in contracts.sla_targets(db, agreement_id).items():
        setattr(row, f"{priority}_first", first)
        setattr(row, f"{priority}_solution", solution)


def _keep_due(db: Session, ticket: Ticket, row: TicketClock) -> None:
    """For each stopped clock: the deadline it had. One already kept stays; `sync` drops them when the targets change."""
    if row.first_reply_at is None and row.solved_at is None:
        return
    calendar = clocks.Calendar.read(db, ticket.first_contact_at)
    pauses = clocks.pauses_of(db, [ticket.id]).get(ticket.id, [])
    first, solution = clocks.both(calendar, row, pauses, ticket.priority, ticket.first_contact_at, ticket.authorised_at)
    row.first_reply_due_at = first.due_at if first.stopped else None
    row.solution_due_at = solution.due_at if solution.stopped else None


def sync(db: Session, ticket: Ticket, person_id: str, cover_result: str, agreement_id: str | None, *,
         priority_before: str | None = None, may_withdraw: bool = True) -> None:
    """The targets are copied when the ticket is opened, and again only when its product line or its contract is no
    longer the one they came from: a policy changed later changes nothing. `may_withdraw` false: the ticket is being
    finished, so work that was authorised stays so."""
    owed.note_critical(db, ticket, cover_result, paid.accepted(db, ticket))
    authorised = ticket.authorised_at
    agreement_id = agreement_id if cover_result != "not_covered" else None
    row = db.get(TicketClock, ticket.id)
    before = None if row is None else clocks.targets(row, priority_before or ticket.priority)
    if row is None:
        row = TicketClock(ticket_id=ticket.id, line_id=ticket.client_product_id, agreement_id=agreement_id)
        _copy(db, row, agreement_id)
        db.add(row)
    elif (row.line_id, row.agreement_id) != (ticket.client_product_id, agreement_id):
        row.line_id, row.agreement_id = ticket.client_product_id, agreement_id
        _copy(db, row, agreement_id)
    if may_start(ticket.priority, cover_result, paid.paid_for(db, ticket)):
        if ticket.authorised_at is None:
            ticket.authorised_at = dt.datetime.now(dt.timezone.utc)
    elif may_withdraw and ticket.status != RESOLVED:
        ticket.authorised_at = None
    after = clocks.targets(row, ticket.priority)
    if before != after or ticket.authorised_at != authorised:
        row.first_reply_due_at = row.solution_due_at = None
    if before is not None and before != after:
        db.add(TicketEvent(ticket_id=ticket.id, kind=TARGETS_CHANGED, actor_id=person_id,
                           detail={"from": list(before), "to": list(after)}))
    db.flush()
    _keep_due(db, ticket, row)
    db.flush()


def moved(db: Session, ticket: Ticket, before: str, status: str, wait_reason: str | None, at: dt.datetime) -> None:
    row = db.get(TicketClock, ticket.id)
    if row is None:
        return
    for pause in db.scalars(select(TicketPause).where(TicketPause.ticket_id == ticket.id,
                                                      TicketPause.ended_at.is_(None))):
        pause.ended_at = max(at, pause.started_at)
    db.flush()  # before the next pause: a ticket has one open at a time
    if status == WAITING:
        db.add(TicketPause(ticket_id=ticket.id, reason=wait_reason, started_at=at))
    stops = status in (RESOLVED, CLOSED)
    if stops:
        row.solved_at = row.solved_at or at
        row.first_reply_at = row.first_reply_at or at
    elif before == RESOLVED and row.solved_at is not None:  # reopened: it goes on from the time already used
        db.add(TicketPause(ticket_id=ticket.id, reason="resolved", started_at=row.solved_at,
                           ended_at=max(at, row.solved_at)))
        row.solved_at = None
    db.flush()
    if stops or before == RESOLVED:
        _keep_due(db, ticket, row)
        db.flush()


def replied(db: Session, ticket: Ticket) -> None:
    row = db.get(TicketClock, ticket.id)
    if row is None or row.first_reply_at is not None:
        return
    row.first_reply_at, row.replied = dt.datetime.now(dt.timezone.utc), True
    _keep_due(db, ticket, row)
    db.flush()
