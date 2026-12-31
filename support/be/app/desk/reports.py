"""The incident report of a ticket (OPS-3): impact, timeline, cause, fix, dates and follow-up actions. A critical ticket
has one before it is resolved as solved (proposal D). The cause and fix written on a shared fault are copied into the
reports of its tickets; impact is written for each client."""
import datetime as dt
from collections.abc import Collection

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.desk import life, naming, tickets
from app.desk.models_faults import IncidentReport
from app.desk.models_tickets import CRITICAL, Ticket, TicketEvent

REPORTED = "report"  # the history line
TEXTS = ("impact", "timeline", "cause", "fix", "follow_up")
NEEDED = ("impact", "cause", "fix")
REPORT_NEEDED = "incident report is needed"  # fixed texts the screens know
NOT_FOR_THIS = "ticket takes no report"
TIMES_WRONG = "fixed before it started"
TIME_LATER = "time is later than now"


def complete(db: Session, ticket_id: str) -> bool:
    report = db.get(IncidentReport, ticket_id)
    return report is not None and all(getattr(report, name) for name in NEEDED)


def required(db: Session, ticket: Ticket) -> None:
    """Refuses to finish a critical ticket as solved without its report. The caller holds the ticket."""
    if ticket.priority == CRITICAL and not complete(db, ticket.id):
        raise life.Refused(REPORT_NEEDED)


def takes_report(ticket: Ticket, report: IncidentReport | None) -> bool:
    return ticket.priority == CRITICAL or ticket.shared_fault_id is not None or report is not None


def sharing(db: Session, ticket: Ticket) -> set[str]:
    """The clients of the other tickets of its shared fault."""
    if ticket.shared_fault_id is None:
        return set()
    return set(db.scalars(select(Ticket.client_id).where(Ticket.shared_fault_id == ticket.shared_fault_id,
                                                         Ticket.client_id.is_not(None))))


def named_in(db: Session, ticket: Ticket, report: IncidentReport | None) -> list[str]:
    """The other clients' names its text holds, of those it shares a fault with."""
    if report is None:
        return []
    return naming.found(db, sharing(db, ticket), [ticket.title, *(getattr(report, n) for n in TEXTS)],
                        own=ticket.client_id)


def save(db: Session, ticket: Ticket, person_id: str, version: int, *, texts: dict[str, str],
         started_at: dt.datetime | None, fixed_at: dt.datetime | None) -> None:
    """`version` is the one the person read, 0 for none yet. The same content again changes nothing. The caller took
    the ticket with `life.lock`."""
    report = db.get(IncidentReport, ticket.id)
    if not takes_report(ticket, report):
        raise life.Refused(NOT_FOR_THIS)
    values = {name: texts.get(name, "").strip() or None for name in TEXTS}
    values |= {"started_at": started_at, "fixed_at": fixed_at}
    if report is not None and all(getattr(report, name) == value for name, value in values.items()):
        return
    if (report.version if report else 0) != version:
        raise life.Changed(ticket.id)
    now = dt.datetime.now(dt.timezone.utc)
    if any(at and at > now + tickets.CLOCKS_APART for at in (started_at, fixed_at)):
        raise life.Refused(TIME_LATER)
    if started_at and fixed_at and fixed_at < started_at:
        raise life.Refused(TIMES_WRONG)
    if naming.found(db, sharing(db, ticket), values_of(values), own=ticket.client_id):
        raise life.Refused(naming.NAMES_A_CLIENT)
    if report is None:
        db.add(IncidentReport(ticket_id=ticket.id, **values))
    else:
        for name, value in values.items():
            setattr(report, name, value)
    db.add(TicketEvent(ticket_id=ticket.id, kind=REPORTED, actor_id=person_id, detail={}))
    db.flush()


def values_of(values: dict) -> list[str]:
    return [values[name] for name in TEXTS if values[name]]


def rows(db: Session, ticket_ids: Collection[str]) -> dict[str, IncidentReport]:
    return {r.ticket_id: r for r in db.scalars(select(IncidentReport).where(IncidentReport.ticket_id.in_(ticket_ids)))}


def copy_from_fault(db: Session, ticket_ids: Collection[str], cause: str | None, fix: str | None) -> None:
    """What the fault says replaces what each report says; an empty one leaves it. The caller holds the fault."""
    values = {name: value for name, value in (("cause", cause), ("fix", fix)) if value}
    if not values or not ticket_ids:
        return
    known = rows(db, ticket_ids)
    for ticket_id in ticket_ids:
        report = known.get(ticket_id)
        if report is None:
            db.add(IncidentReport(ticket_id=ticket_id, **values))
        else:
            for name, value in values.items():
                setattr(report, name, value)
    db.flush()


def take_back(db: Session, ticket_id: str, cause: str | None, fix: str | None) -> None:
    """A ticket left the fault: what is still word for word what was copied goes with it."""
    report = db.get(IncidentReport, ticket_id)
    if report is None:
        return
    for name, value in (("cause", cause), ("fix", fix)):
        if value and getattr(report, name) == value:
            setattr(report, name, None)
    db.flush()
