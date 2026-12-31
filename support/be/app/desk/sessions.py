"""Remote sessions (OPS-1): a running timer, or typed times for one that is over.

- **A session starts only when work may start** (proposal C).
- **One running session for each person**; the database holds that too.
- **An end is never before its start or in the future.** Corrected times keep the old ones in the ticket's history.
- Every writer takes the ticket with `life.lock` first. A repeated press changes nothing.
"""
import datetime as dt

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.desk import life, ticket_versions, tickets
from app.desk.models_sessions import ONE_RUNNING, WorkSession
from app.desk.models_tickets import (CLOSED, CRITICAL, NEW, RESOLVED, TEAM_SIDE, WAITING, Ticket, TicketEvent,
                                     TicketMessage)

# Fixed texts the screens know.
MAY_NOT_START = "work may not start"
RUNNING_ALREADY = "a session is already running"
SUMMARY_NEEDED = "a summary is needed"
END_BEFORE_START = "end is before start"
LATER_THAN_NOW = "time is later than now"
TOO_OLD = "time is too long ago"
ENDED_ALREADY = "session already ended"
STILL_RUNNING = "session is still running"
ALREADY_ADDED = "already added"


class Unknown(Exception):
    """No such session on this ticket."""


class ChangedMeanwhile(Exception):
    def __init__(self, session_id: str):
        super().__init__(session_id)
        self.session_id = session_id


def may_start(db: Session, ticket: Ticket) -> bool:
    """"May work start?" as the ticket page says it, from the cover kept with the ticket."""
    return tickets.kept_cover(db, ticket).result != "not_covered" or ticket.priority == CRITICAL


def of_ticket(db: Session, ticket_id: str) -> list[WorkSession]:
    return list(db.scalars(select(WorkSession).where(WorkSession.ticket_id == ticket_id)
                           .order_by(WorkSession.started_at, WorkSession.id)))


def running_of(db: Session, person_id: str) -> WorkSession | None:
    return db.scalar(select(WorkSession).where(WorkSession.engineer_id == person_id, WorkSession.ended_at.is_(None)))


def _moment(typed: dt.datetime, now: dt.datetime) -> dt.datetime:
    if typed > now + tickets.CLOCKS_APART:
        raise life.Refused(LATER_THAN_NOW)
    if typed < tickets.OLDEST_CONTACT:
        raise life.Refused(TOO_OLD)
    return min(typed, now)


def _contact(db: Session, ticket: Ticket, contact_id: str) -> str | None:
    """Empty: who contacted us about the ticket."""
    if not contact_id:
        return ticket.contact_id
    if contact_id not in {c.id for c in clients.contacts_of(db, tickets.contact_owners(db, ticket.client_id))}:
        raise life.Refused(tickets.UNKNOWN_CONTACT)
    return contact_id


def _event(db: Session, ticket: Ticket, kind: str, person_id: str, detail: dict) -> None:
    db.add(TicketEvent(ticket_id=ticket.id, kind=kind, actor_id=person_id, detail=detail))
    db.flush()


def _span(start: dt.datetime, end: dt.datetime | None) -> str:
    return f"{start.isoformat()}/{end.isoformat() if end else ''}"


def _note(db: Session, ticket: Ticket, person_id: str, summary: str) -> None:
    """What was done is a team note as well; the client never sees it."""
    db.add(TicketMessage(ticket_id=ticket.id, channel=TEAM_SIDE, text=summary, author_id=person_id))


def _check_may(db: Session, ticket: Ticket) -> None:
    if not may_start(db, ticket):
        raise life.Refused(MAY_NOT_START)


def _add(db: Session, session: WorkSession) -> None:
    db.add(session)
    try:
        db.flush()
    except IntegrityError as error:
        if ONE_RUNNING in str(error.orig):  # started on another ticket at the same moment
            raise life.Refused(RUNNING_ALREADY)
        raise


def start(db: Session, ticket: Ticket, session_id: str, person_id: str, *, tool: str, contact_id: str) -> None:
    already = db.get(WorkSession, session_id)
    if already is not None:
        if (already.ticket_id, already.created_by, already.tool) != (ticket.id, person_id, tool):
            raise life.Refused(ALREADY_ADDED)
        return
    if ticket.status == CLOSED:
        raise life.Refused("ticket is closed")
    if ticket.status in (NEW, RESOLVED):
        raise life.Refused("not possible in this status")
    _check_may(db, ticket)
    if running_of(db, person_id) is not None:
        raise life.Refused(RUNNING_ALREADY)
    _add(db, WorkSession(id=session_id, ticket_id=ticket.id, engineer_id=person_id, tool=tool,
                         contact_id=_contact(db, ticket, contact_id),
                         started_at=dt.datetime.now(dt.timezone.utc), created_by=person_id))
    _event(db, ticket, "session_started", person_id, {"session_id": session_id, "tool": tool})
    if ticket.status == WAITING:  # we are working on it now
        life.set_open(db, ticket, person_id)


def _finished(db: Session, ticket: Ticket, session: WorkSession, person_id: str, kind: str) -> None:
    minutes = round((session.ended_at - session.started_at).total_seconds() / 60)
    _note(db, ticket, person_id, session.summary)
    _event(db, ticket, kind, person_id, {"session_id": session.id, "to": str(minutes)})


def _record(db: Session, ticket: Ticket, person_id: str, at: dt.datetime, change: dict | None,
            may_add_product: bool) -> None:
    if change:
        ticket_versions.record(db, ticket, person_id, str(change["record_id"]), kind=change["kind"],
                               release_id=change["release_id"], system_id=change["system_id"], at=at,
                               may_add_product=may_add_product)


def add_past(db: Session, ticket: Ticket, session_id: str, person_id: str, *, tool: str, contact_id: str,
             started_at: dt.datetime, ended_at: dt.datetime, summary: str, change: dict | None,
             may_add_product: bool) -> None:
    """A session that is over, with typed times."""
    summary = summary.strip()
    already = db.get(WorkSession, session_id)
    if already is not None:
        if (already.ticket_id, already.created_by, already.tool, already.started_at, already.ended_at,
                already.summary) != (ticket.id, person_id, tool, started_at, ended_at, summary):
            raise life.Refused(ALREADY_ADDED)
        return
    if ticket.status == CLOSED:
        raise life.Refused("ticket is closed")
    _check_may(db, ticket)
    if not summary:
        raise life.Refused(SUMMARY_NEEDED)
    now = dt.datetime.now(dt.timezone.utc)
    started_at, ended_at = _moment(started_at, now), _moment(ended_at, now)
    if ended_at < started_at:
        raise life.Refused(END_BEFORE_START)
    session = WorkSession(id=session_id, ticket_id=ticket.id, engineer_id=person_id, tool=tool,
                          contact_id=_contact(db, ticket, contact_id), started_at=started_at, ended_at=ended_at,
                          summary=summary, created_by=person_id)
    _add(db, session)
    _finished(db, ticket, session, person_id, "session_typed")
    _record(db, ticket, person_id, ended_at, change, may_add_product)


def _session(db: Session, ticket: Ticket, session_id: str) -> WorkSession:
    session = db.get(WorkSession, session_id)
    if session is None or session.ticket_id != ticket.id:
        raise Unknown
    return session


def end(db: Session, ticket: Ticket, session_id: str, person_id: str, *, started_at: dt.datetime | None,
        ended_at: dt.datetime | None, summary: str, change: dict | None, may_add_product: bool) -> None:
    """Stops the timer, whatever became of the ticket meanwhile. `started_at` empty: as it was; `ended_at` empty: now.
    Both are typed for a forgotten timer."""
    session = _session(db, ticket, session_id)
    summary = summary.strip()
    if session.ended_at is not None:
        if (session.summary != summary or ended_at not in (None, session.ended_at)
                or started_at not in (None, session.started_at)):
            raise life.Refused(ENDED_ALREADY)
        return
    if not summary:
        raise life.Refused(SUMMARY_NEEDED)
    now = dt.datetime.now(dt.timezone.utc)
    before = _span(session.started_at, None)
    started = _moment(started_at, now) if started_at else session.started_at
    ended = _moment(ended_at, now) if ended_at else now
    if ended < started:
        raise life.Refused(END_BEFORE_START)
    if started != session.started_at:
        _event(db, ticket, "session_times", person_id,
               {"session_id": session.id, "from": before, "to": _span(started, None)})
    session.started_at, session.ended_at, session.summary = started, ended, summary
    db.flush()
    _finished(db, ticket, session, person_id, "session_ended")
    _record(db, ticket, person_id, ended, change, may_add_product)


def correct(db: Session, ticket: Ticket, session_id: str, person_id: str, *, version: int,
            started_at: dt.datetime, ended_at: dt.datetime | None) -> None:
    """New times for a session. A running one has only a start; it is ended with `end`."""
    session = _session(db, ticket, session_id)
    if (session.started_at, session.ended_at) == (started_at, ended_at or session.ended_at):
        return
    if session.version != version:
        raise ChangedMeanwhile(session.id)
    now = dt.datetime.now(dt.timezone.utc)
    before = _span(session.started_at, session.ended_at)
    if session.ended_at is None and ended_at is not None:
        raise life.Refused(STILL_RUNNING)
    started = _moment(started_at, now)
    ended = _moment(ended_at, now) if ended_at else session.ended_at
    if ended is not None and ended < started:
        raise life.Refused(END_BEFORE_START)
    session.started_at, session.ended_at = started, ended
    db.flush()
    _event(db, ticket, "session_times", person_id,
           {"session_id": session.id, "from": before, "to": _span(started, ended)})
