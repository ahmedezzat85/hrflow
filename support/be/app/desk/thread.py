"""The client conversation and the team discussion of a ticket (TKT-5).

- The two are separate lists, in the answer and on the screen: a team comment is never part of the client's.
- Entries are added and never changed or deleted. The browser makes an entry's id, so a second press, or a retry after
  a lost answer, adds nothing twice.
- How the client reached us ("phone", "email", "chat") is kept in the history, beside the entry's id.
- Message text is only stored and shown; it is never logged or audited.
"""
import datetime as dt

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.desk import deadlines, life, notices, tickets
from app.desk.models_tickets import CLIENT_SIDE, CLOSED, IN, OUT, TEAM_SIDE, Mention, Ticket, TicketEvent, TicketMessage
from app.service.api import may_work_tickets

LOGGED = "message_logged"

# Fixed texts the screen knows.
CLOSED_TICKET = "ticket is closed"
NOT_MENTIONABLE = "cannot be mentioned"
LATER = "said later than now"
TOO_OLD = "said too long ago"
ALREADY_ADDED = "already added"


def entries(db: Session, ticket_id: str) -> tuple[list[TicketMessage], list[TicketMessage]]:
    """The client conversation and the team discussion, newest first."""
    found = list(db.scalars(select(TicketMessage).where(TicketMessage.ticket_id == ticket_id)
                            .order_by(TicketMessage.sent_at.desc(), TicketMessage.id)))
    return ([m for m in found if m.channel == CLIENT_SIDE], [m for m in found if m.channel == TEAM_SIDE])


def channels_used(db: Session, ticket_id: str) -> dict[str, str]:
    """How each logged entry reached us, by its id."""
    details = db.scalars(select(TicketEvent.detail).where(TicketEvent.ticket_id == ticket_id,
                                                          TicketEvent.kind == LOGGED))
    return {d["message_id"]: d["how"] for d in details}


def _logged(db: Session, ticket_id: str, message_id: str) -> dict | None:
    return db.scalar(select(TicketEvent.detail).where(
        TicketEvent.ticket_id == ticket_id, TicketEvent.kind == LOGGED,
        TicketEvent.detail["message_id"].astext == message_id))


def mentions_of(db: Session, message_ids: list[str]) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for message_id, person_id in db.execute(select(Mention.message_id, Mention.person_id)
                                            .where(Mention.message_id.in_(message_ids))):
        found.setdefault(message_id, []).append(person_id)
    return found


def _said_at(typed: dt.datetime | None, now: dt.datetime) -> dt.datetime:
    if typed is None:
        return now
    if typed > now + tickets.CLOCKS_APART:
        raise tickets.Refused(LATER)
    if typed < tickets.OLDEST_CONTACT:
        raise tickets.Refused(TOO_OLD)
    return min(typed, now)


def add(db: Session, ticket_id: str, message_id: str, person_id: str, *, channel: str, direction: str | None,
        text: str, how: str | None, said_at: dt.datetime | None, mentions: list[str]) -> Ticket:
    """Adds one entry. What the client said on a resolved ticket reopens it; a closed ticket takes team comments
    only."""
    ticket = life.lock(db, ticket_id)  # also the second of two presses waits here for the first
    text = text.strip()
    mentions = list(dict.fromkeys(mentions))
    # What was typed besides the words, kept in the history (a time, never text): a repeat must match it too.
    try:
        said = said_at.astimezone(dt.timezone.utc).isoformat() if said_at else None
    except OverflowError:  # a time at the very end or start of the calendar has none in UTC
        raise tickets.Refused(LATER if said_at.year > tickets.OLDEST_CONTACT.year else TOO_OLD)
    logged = {"message_id": message_id, "how": how, "said_at": said}
    already = db.get(TicketMessage, message_id)
    if already is not None:
        same = (already.ticket_id, already.author_id, already.channel, already.direction, already.text)
        if (same != (ticket_id, person_id, channel, direction, text)
                or set(mentions_of(db, [message_id]).get(message_id, [])) != set(mentions)
                or (direction == IN and _logged(db, ticket_id, message_id) != logged)):
            raise tickets.Refused(ALREADY_ADDED)  # no repeat: nothing typed may be dropped silently
        return ticket
    if channel == CLIENT_SIDE and ticket.status == CLOSED:
        raise tickets.Refused(CLOSED_TICKET)
    if not all(may_work_tickets(db, mentioned) for mentioned in mentions):
        raise tickets.Refused(NOT_MENTIONABLE)
    message = TicketMessage(id=message_id, ticket_id=ticket_id, channel=channel, direction=direction, text=text,
                            author_id=person_id)
    if direction == IN:
        message.sent_at = _said_at(said_at, dt.datetime.now(dt.timezone.utc))
    db.add(message)
    db.flush()
    db.add_all(Mention(message_id=message_id, person_id=mentioned) for mentioned in mentions)
    notices.mentioned(db, ticket_id, person_id, mentions)
    if direction == OUT:
        deadlines.replied(db, ticket)
    if direction == IN:
        db.add(TicketEvent(ticket_id=ticket_id, kind=LOGGED, actor_id=person_id,
                           detail=logged))
        life.client_replied(db, ticket, person_id)
    db.flush()
    return ticket