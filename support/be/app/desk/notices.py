"""Notices to staff about tickets (TKT-7), in the app only.

- **Written with what caused them**, in the same transaction: a new ticket (to everyone who works tickets), an
  assignment and a mention. Nobody is told of their own action.
- **The waiting reminder** (M9, decision 6) is one to the owner of a waiting ticket after 3 working days with nothing
  logged, unless the client has replied. No job writes it: it is made when the owner's screen next asks for notices,
  so it is right whether or not anything ran in between, and nobody could have seen it earlier. One for each time the
  ticket is set waiting.
- **A price with no answer** (M10, proposal F) is one to the ticket's owner after 3 working days, made the same way,
  once for each price sent. It stands in for the waiting reminder of that ticket.
- **Deadline near and deadline missed** (SLA-2, M10 proposal B) are made the same way, from the clocks: to the owner,
  or to everyone who works tickets while there is none. Once for each target of each clock.
- **The table holds no text.** Who it is from and what was said are read from the ticket, its history and its thread.
"""
import datetime as dt
from dataclasses import dataclass

from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.contracts import api as contracts
from app.desk import clocks
from app.desk.models_offers import SENT, TicketOffer
from app.desk.models_tickets import (ASSIGNED, DEADLINE_MISSED, DEADLINE_NEAR, MENTIONED, NEW, NEW_TICKET, OPEN, PRICE_REMINDER, WAITING, WAITING_REMINDER, Mention, Notice,
                                     Ticket, TicketEvent, TicketFile, TicketMessage)
from app.service.api import may_work_tickets, names_of, ticket_workers

QUIET_WORKING_DAYS = 3
PAGE_SIZE = 50
LONGEST_EXCERPT = 300


def _tell(db: Session, ticket_id: str, kind: str, people, but: str) -> None:
    db.add_all(Notice(person_id=person, ticket_id=ticket_id, kind=kind) for person in people if person != but)
    db.flush()


def new_ticket(db: Session, ticket: Ticket) -> None:
    """Nobody owns a ticket that was just logged."""
    _tell(db, ticket.id, NEW_TICKET, [person for person, _ in ticket_workers(db)], ticket.created_by)


def assigned(db: Session, ticket: Ticket, by: str, to: str) -> None:
    """Called after the line of history is written, which says who did it."""
    _tell(db, ticket.id, ASSIGNED, [to], by)


def mentioned(db: Session, ticket_id: str, author: str, people: list[str]) -> None:
    _tell(db, ticket_id, MENTIONED, people, author)


def _last_logged(db: Session, waiting: list) -> dict[str, dt.datetime]:
    """For each ticket, the last time anything was written on it."""
    last = {ticket.id: ticket.status_since for ticket in waiting}
    for model, at in ((TicketEvent, TicketEvent.at), (TicketMessage, TicketMessage.sent_at),
                      (TicketFile, TicketFile.added_at)):
        query = select(model.ticket_id, func.max(at)).where(model.ticket_id.in_(last)).group_by(model.ticket_id)
        for ticket_id, moment in db.execute(query):
            last[ticket_id] = max(last[ticket_id], moment)
    return last


def remind(db: Session, person_id: str, now: dt.datetime | None = None) -> None:
    """Makes the notices that have become due to this person. The caller commits."""
    now = now or dt.datetime.now(dt.timezone.utc)
    _waiting_reminders(db, person_id, now)
    _price_reminders(db, person_id, now)
    _deadline_notices(db, person_id, now)


def _lock(db: Session, person_id: str) -> None:
    """Two screens of one person may ask at once: the second waits, then sees what the first made."""
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"desk.notice:{person_id}"))))


def _deadline_notices(db: Session, person_id: str, now: dt.datetime) -> None:
    theirs = Ticket.owner_id == person_id
    if may_work_tickets(db, person_id):
        theirs = or_(theirs, Ticket.owner_id.is_(None))
    found = db.execute(select(Ticket.id, Ticket.priority, Ticket.first_contact_at, Ticket.authorised_at)
                       .where(Ticket.status.in_((NEW, OPEN, WAITING)), theirs)).all()
    due = {}
    for ticket_id, both in clocks.read(db, found, now).items():
        for clock in both:
            if clock.stopped:
                continue
            if clock.state == clocks.OVERDUE:
                due[ticket_id, DEADLINE_MISSED, clock.name, clock.target] = clock.due_at
            elif clock.near(now):
                due[ticket_id, DEADLINE_NEAR, clock.name, clock.target] = clock.near_at
    if not due:
        return

    def unmade() -> dict:
        made = db.execute(select(Notice.ticket_id, Notice.kind, Notice.clock, Notice.target_minutes)
                          .where(Notice.person_id == person_id, Notice.clock.is_not(None),
                                 Notice.ticket_id.in_({key[0] for key in due})))
        seen = {tuple(row) for row in made}
        return {key: at for key, at in due.items() if key not in seen}

    if not unmade():
        return
    _lock(db, person_id)
    db.add_all(Notice(person_id=person_id, ticket_id=ticket_id, kind=kind, clock=clock, target_minutes=target,
                      created_at=at) for (ticket_id, kind, clock, target), at in unmade().items())
    db.flush()


def _waiting_reminders(db: Session, person_id: str, now: dt.datetime) -> None:
    # What the client said since the ticket was set waiting is the reply: there is nothing to remind about.
    replied = exists().where(TicketMessage.ticket_id == Ticket.id, TicketMessage.direction == "in",
                             TicketMessage.sent_at >= Ticket.status_since)
    waiting = db.execute(select(Ticket.id, Ticket.status_since)
                         .where(Ticket.status == WAITING, Ticket.owner_id == person_id, ~replied,
                                ~exists().where(TicketOffer.ticket_id == Ticket.id, TicketOffer.state == SENT))).all()
    if not waiting:
        return
    last = _last_logged(db, waiting)
    due = contracts.end_of_working_day_after(db, set(last.values()), QUIET_WORKING_DAYS)
    ready = {ticket_id: due[at] for ticket_id, at in last.items() if due[at] <= now}
    if not ready:
        return
    _lock(db, person_id)
    since = {ticket.id: ticket.status_since for ticket in waiting}
    made = db.execute(select(Notice.ticket_id, func.max(Notice.created_at))
                      .where(Notice.kind == WAITING_REMINDER, Notice.ticket_id.in_(ready))
                      .group_by(Notice.ticket_id))
    for ticket_id, at in made:
        if at >= since[ticket_id]:
            ready.pop(ticket_id, None)
    db.add_all(Notice(person_id=person_id, ticket_id=ticket_id, kind=WAITING_REMINDER, created_at=at)
               for ticket_id, at in ready.items())
    db.flush()


def _price_reminders(db: Session, person_id: str, now: dt.datetime) -> None:
    sent = dict(db.execute(select(TicketOffer.ticket_id, func.min(TicketOffer.sent_at))
                           .join(Ticket, Ticket.id == TicketOffer.ticket_id)
                           .where(TicketOffer.state == SENT, Ticket.owner_id == person_id,
                                  Ticket.status.in_((NEW, OPEN, WAITING)))
                           .group_by(TicketOffer.ticket_id)).all())
    if not sent:
        return
    due = contracts.end_of_working_day_after(db, set(sent.values()), QUIET_WORKING_DAYS)
    ready = {ticket_id: due[at] for ticket_id, at in sent.items() if due[at] <= now}
    if not ready:
        return
    _lock(db, person_id)
    made = db.execute(select(Notice.ticket_id, func.max(Notice.created_at))
                      .where(Notice.kind == PRICE_REMINDER, Notice.ticket_id.in_(ready)).group_by(Notice.ticket_id))
    for ticket_id, at in made:
        if at >= sent[ticket_id]:
            ready.pop(ticket_id, None)
    db.add_all(Notice(person_id=person_id, ticket_id=ticket_id, kind=PRICE_REMINDER, created_at=at)
               for ticket_id, at in ready.items())
    db.flush()


def unread(db: Session, person_id: str) -> int:
    return db.scalar(select(func.count()).select_from(Notice)
                     .where(Notice.person_id == person_id, Notice.read_at.is_(None)))


def mark_read(db: Session, person_id: str, ticket_id: str) -> None:
    """The person opened the ticket: what they were told about it is read."""
    for notice in db.scalars(select(Notice).where(Notice.person_id == person_id, Notice.ticket_id == ticket_id,
                                                  Notice.read_at.is_(None)).with_for_update()):
        notice.read_at = dt.datetime.now(dt.timezone.utc)
    db.flush()


@dataclass(frozen=True)
class Row:
    id: str
    kind: str
    ticket_id: str
    number: str
    title: str
    client_name: str | None
    owned: bool
    wait_reason: str | None
    author: str | None  # who caused it; null for a reminder, or a person not in our copy of the staff
    text: str | None  # what was said, for a mention
    mentions: list[tuple[str, str]]
    read: bool
    at: dt.datetime
    clock: str | None = None  # of a deadline notice


def _latest(entries: list, ticket_id: str, before: dt.datetime):
    """The last of the ticket's entries (oldest first) written before the notice: the one that caused it."""
    return next((e for e in reversed(entries) if e.ticket_id == ticket_id and e.at <= before), None)


def read_notices(db: Session, person_id: str, page: int = 1) -> tuple[list[Row], int, int]:
    """This person's notices, newest first; how many there are; and the page given."""
    mine = Notice.person_id == person_id
    total = db.scalar(select(func.count()).select_from(Notice).where(mine))
    page = min(max(page, 1), max(1, -(-total // PAGE_SIZE)))
    found = list(db.scalars(select(Notice).where(mine).order_by(Notice.created_at.desc(), Notice.id)
                            .limit(PAGE_SIZE).offset((page - 1) * PAGE_SIZE)))

    def of(kind: str) -> set[str]:
        return {n.ticket_id for n in found if n.kind == kind}

    tickets = {t.id: t for t in db.execute(
        select(Ticket.id, Ticket.number, Ticket.title, Ticket.client_id, Ticket.owner_id, Ticket.wait_reason,
               Ticket.created_by).where(Ticket.id.in_({n.ticket_id for n in found})))}
    given = db.execute(select(TicketEvent.ticket_id, TicketEvent.actor_id, TicketEvent.at)
                       .where(TicketEvent.ticket_id.in_(of(ASSIGNED)), TicketEvent.kind == "assigned",
                              TicketEvent.detail["to"].astext == person_id)
                       .order_by(TicketEvent.at)).all()
    said = db.execute(select(TicketMessage.id, TicketMessage.ticket_id, TicketMessage.author_id, TicketMessage.text,
                             TicketMessage.sent_at.label("at"))
                      .join(Mention, Mention.message_id == TicketMessage.id)
                      .where(TicketMessage.ticket_id.in_(of(MENTIONED)), Mention.person_id == person_id)
                      .order_by(TicketMessage.sent_at)).all()
    causes = {}
    for notice in found:
        if notice.kind == ASSIGNED:
            causes[notice.id] = _latest(given, notice.ticket_id, notice.created_at)
        elif notice.kind == MENTIONED:
            causes[notice.id] = _latest(said, notice.ticket_id, notice.created_at)

    named: dict[str, list[str]] = {}
    for message_id, person in db.execute(select(Mention.message_id, Mention.person_id)
                                         .where(Mention.message_id.in_([m.id for m in said]))):
        named.setdefault(message_id, []).append(person)
    authors = {n.id: (tickets[n.ticket_id].created_by if n.kind == NEW_TICKET
                      else causes[n.id].actor_id if n.kind == ASSIGNED and causes[n.id]
                      else causes[n.id].author_id if n.kind == MENTIONED and causes[n.id]
                      else None) for n in found}
    names = names_of(db, [*authors.values(), *(p for people in named.values() for p in people)])
    client_names = clients.client_names(db, [t.client_id for t in tickets.values()])

    rows = []
    for notice in found:
        ticket = tickets[notice.ticket_id]
        message = causes.get(notice.id) if notice.kind == MENTIONED else None
        rows.append(Row(
            id=notice.id, kind=notice.kind, ticket_id=ticket.id, number=ticket.number, title=ticket.title,
            client_name=client_names.get(ticket.client_id), owned=ticket.owner_id is not None,
            wait_reason=ticket.wait_reason, author=names.get(authors[notice.id]),
            text=(message.text or "")[:LONGEST_EXCERPT] if message else None,
            mentions=[(p, names[p]) for p in named.get(message.id, []) if p in names] if message else [],
            read=notice.read_at is not None, at=notice.created_at, clock=notice.clock))
    return rows, total, page
