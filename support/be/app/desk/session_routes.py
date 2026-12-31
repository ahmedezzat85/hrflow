"""The browser API of a ticket's sessions and of the version recorded from it (OPS-1, OPS-2). Every answer is the
ticket's sessions as they stand then. What was done is only stored and shown, never logged."""
import datetime as dt
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.desk import history, life, releases, sessions, systems, ticket_versions, tickets
from app.desk.models_sessions import WorkSession
from app.desk.models_tickets import Ticket
from app.desk.ticket_routes import READ, WRITE, _answer, _known, _snapshot
from app.service.api import ChangedByOther, SeenVersion, Storable, changed_by_other, names_of
from app.service.sign_in import SignedIn

router = APIRouter(prefix="/api/desk/tickets/{ticket_id}")
CHANGED = {409: {"model": ChangedByOther}}
Tool = Literal["remote_desktop", "screen_share", "phone_only"]


class VersionChange(BaseModel):
    record_id: uuid.UUID  # made by the browser, so a second press records once
    kind: Literal["first_installation", "upgrade", "downgrade"]
    release_id: str = Field("", max_length=36)
    system_id: str = Field("", max_length=36)  # empty: a new system (a first installation)


class StartSession(BaseModel):
    id: uuid.UUID
    tool: Tool
    contact_id: str = Field("", max_length=36)  # empty: the ticket's contact
    agreed: Literal[True]  # "I called the IT room and they agreed"
    no_patient_screens: Literal[True]


class PastSession(Storable):
    id: uuid.UUID
    tool: Tool
    contact_id: str = Field("", max_length=36)
    started_at: AwareDatetime
    ended_at: AwareDatetime
    summary: str = Field(max_length=2000)
    change: VersionChange | None = None


class EndSession(Storable):
    started_at: AwareDatetime | None = None  # empty: as it was
    ended_at: AwareDatetime | None = None  # empty: now
    summary: str = Field(max_length=2000)
    change: VersionChange | None = None


class SessionTimes(SeenVersion):
    started_at: AwareDatetime
    ended_at: AwareDatetime | None = None


class TicketSession(BaseModel):
    id: str
    engineer: str | None
    mine: bool
    contact: str | None
    tool: Tool
    started_at: dt.datetime
    ended_at: dt.datetime | None
    summary: str | None
    version: int


class SessionName(BaseModel):
    id: str
    name: str


class SessionSystem(BaseModel):
    id: str
    name: str | None
    number: str | None


class SessionRelease(BaseModel):
    id: str
    number: str
    current: bool


class VersionChoices(BaseModel):
    """Null for a product without versions (a cloud one) and a ticket without a product."""

    product_name: str
    systems: list[SessionSystem]
    releases: list[SessionRelease]  # highest first
    may_install: bool  # a new system may be added at the site
    missing: bool  # this install or upgrade cannot be resolved yet


class TicketSessions(BaseModel):
    may_start: bool  # "May work start?"
    sessions: list[TicketSession]  # oldest first
    total_seconds: int  # of the ended ones
    running_elsewhere: SessionName | None  # the reader's timer on another ticket: its id and number
    contacts: list[SessionName]
    contact_id: str | None  # who contacted us
    versions: VersionChoices | None
    now: dt.datetime  # of the server, for the timer


def _versions(db: Session, ticket: Ticket) -> VersionChoices | None:
    product = ticket_versions.product_of(db, ticket)
    if product is None:
        return None
    found = ticket_versions.systems_of(db, ticket)
    known = releases.releases_of(db, product.id)
    recorded = systems.records_of(db, [s.id for s in found])
    number = {r.id: r.number for r in known}
    return VersionChoices(
        product_name=product.name,
        systems=[SessionSystem(id=s.id, name=s.name,
                              number=number.get(history.version_of(recorded.get(s.id, []))))
                 for s in found],
        releases=[SessionRelease(id=r.id, number=r.number, current=place == 0) for place, r in enumerate(known)],
        may_install=systems.choosable(product), missing=ticket_versions.missing(db, ticket))


def _view(db: Session, ticket_id: str, who: SignedIn) -> TicketSessions:
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise tickets.Unknown
    found = sessions.of_ticket(db, ticket_id)
    people = names_of(db, [s.engineer_id for s in found])
    contacts = []
    if ticket.client_id is not None:
        contacts = clients.contacts_of(db, tickets.contact_owners(db, ticket.client_id))
    contact_names = {c.id: c.name for c in contacts}
    for session in found:  # a contact of a distributor the product no longer names
        if session.contact_id and session.contact_id not in contact_names:
            person = clients.contact_by_id(db, session.contact_id)
            contact_names[session.contact_id] = person.name if person else None
    mine = sessions.running_of(db, who.person_id)
    elsewhere = None
    if mine is not None and mine.ticket_id != ticket_id:
        elsewhere = SessionName(id=mine.ticket_id, name=db.get(Ticket, mine.ticket_id).number)
    return TicketSessions(
        may_start=sessions.may_start(db, ticket),
        sessions=[TicketSession(id=s.id, engineer=people.get(s.engineer_id), mine=s.engineer_id == who.person_id,
                           contact=contact_names.get(s.contact_id), tool=s.tool, started_at=s.started_at,
                           ended_at=s.ended_at, summary=s.summary, version=s.version) for s in found],
        total_seconds=int(sum((s.ended_at - s.started_at).total_seconds() for s in found if s.ended_at)),
        running_elsewhere=elsewhere, contacts=[SessionName(id=c.id, name=c.name) for c in contacts],
        contact_id=ticket.contact_id, versions=_versions(db, ticket), now=dt.datetime.now(dt.timezone.utc))


def _change(request: Request, who: SignedIn, ticket_id: str, change):
    """`change` gets the locked ticket. The answer is what is stored then."""
    with request.app.state.sessions() as db:
        def work():
            try:
                change(db, life.lock(db, ticket_id))
                db.commit()
            except life.Unknown:
                raise tickets.Unknown
            except life.Changed:
                raise HTTPException(status_code=422, detail=life.CHANGED)
            except sessions.Unknown:
                raise HTTPException(status_code=404, detail="not found")
            except systems.Refused as refused:
                raise HTTPException(status_code=422, detail=refused.why)
            except systems.NotAllowed:
                raise HTTPException(status_code=403, detail="may not add a product to a client")
            except sessions.ChangedMeanwhile as changed:
                db.rollback()
                return changed_by_other(db, WorkSession, changed.session_id)
            return _view(db, ticket_id, who)

        return _answer(work)


def _may_add(who: SignedIn) -> bool:
    return "contracts.client.write" in who.permissions


@router.get("/sessions", response_model=TicketSessions)
def read_sessions(ticket_id: str, request: Request, who: SignedIn = Depends(READ)):
    _known(ticket_id)
    with request.app.state.sessions() as db:
        _snapshot(db)
        return _answer(lambda: _view(db, ticket_id, who))


@router.post("/sessions", response_model=TicketSessions)
def start_session(ticket_id: str, new: StartSession, request: Request, who: SignedIn = Depends(WRITE)):
    """Starts the timer. The same id again changes nothing."""
    _known(ticket_id, new.contact_id)
    return _change(request, who, ticket_id, lambda db, ticket: sessions.start(
        db, ticket, str(new.id), who.person_id, tool=new.tool, contact_id=new.contact_id))


@router.post("/sessions/past", response_model=TicketSessions)
def add_past_session(ticket_id: str, new: PastSession, request: Request, who: SignedIn = Depends(WRITE)):
    _known(ticket_id, new.contact_id)
    return _change(request, who, ticket_id, lambda db, ticket: sessions.add_past(
        db, ticket, str(new.id), who.person_id, **new.model_dump(exclude={"id"}), may_add_product=_may_add(who)))


@router.post("/sessions/{session_id}/end", response_model=TicketSessions)
def end_session(ticket_id: str, session_id: str, new: EndSession, request: Request,
                who: SignedIn = Depends(WRITE)):
    _known(ticket_id, session_id)
    return _change(request, who, ticket_id, lambda db, ticket: sessions.end(
        db, ticket, session_id, who.person_id, **new.model_dump(), may_add_product=_may_add(who)))


@router.put("/sessions/{session_id}", response_model=TicketSessions, responses=CHANGED)
def correct_session(ticket_id: str, session_id: str, new: SessionTimes, request: Request,
                    who: SignedIn = Depends(WRITE)):
    _known(ticket_id, session_id)
    return _change(request, who, ticket_id, lambda db, ticket: sessions.correct(
        db, ticket, session_id, who.person_id, version=new.version, started_at=new.started_at,
        ended_at=new.ended_at))


@router.post("/version", response_model=TicketSessions)
def record_version(ticket_id: str, new: VersionChange, request: Request, who: SignedIn = Depends(WRITE)):
    """"Record the version", without a session."""
    _known(ticket_id, new.release_id, new.system_id)

    def change(db, ticket):
        ticket_versions.record(db, ticket, who.person_id, str(new.record_id), kind=new.kind,
                               release_id=new.release_id, system_id=new.system_id, at=None,
                               may_add_product=_may_add(who))

    return _change(request, who, ticket_id, change)
