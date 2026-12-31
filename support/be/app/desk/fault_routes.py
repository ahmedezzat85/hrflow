"""The browser API of incident reports and shared faults (OPS-3). Typed text is only stored and shown; it is never
logged. Nothing here writes a client's name into another client's text."""
import datetime as dt
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import AwareDatetime, BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.desk import faults, life, reports, tickets
from app.desk.models_faults import IncidentReport, SharedFault
from app.desk.models_tickets import (CLOSED, CRITICAL, OUT, RESOLVED, TEAM_SIDE, Ticket, TicketEvent,
                                     TicketMessage)
from app.desk.ticket_routes import READ, WRITE, Named, _answer, _known, _snapshot
from app.service.api import ChangedByOther, Storable, changed_by_other, names_of, ticket_workers
from app.service.sign_in import SignedIn

router = APIRouter(prefix="/api/desk")

DONE = (RESOLVED, CLOSED)
CONFLICT = {409: {"model": ChangedByOther}}


class FaultRef(BaseModel):
    id: str
    number: str
    title: str


class ReportPage(BaseModel):
    ticket_id: str
    number: str
    title: str
    client: str | None
    site: str | None
    needed: bool  # critical: not resolved as solved without it
    takes: bool  # critical, in a shared fault, or written already
    complete: bool  # impact, cause and fix are written
    version: int  # 0: none yet
    impact: str
    timeline: str
    cause: str
    fix: str
    follow_up: str
    started_at: dt.datetime
    fixed_at: dt.datetime | None
    fault: FaultRef | None
    names_other_client: list[str]  # its text holds them: not to be copied to this client


class ReportSaved(Storable):
    version: int = Field(ge=0, lt=2**31)  # as read; 0: none yet
    impact: str = Field(max_length=10000)
    cause: str = Field(max_length=10000)
    fix: str = Field(max_length=10000)
    timeline: str = Field("", max_length=10000)
    follow_up: str = Field("", max_length=10000)
    started_at: AwareDatetime | None = None  # empty: the first contact
    fixed_at: AwareDatetime | None = None

    @field_validator("impact", "cause", "fix")
    @classmethod
    def _written(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("impact, cause and fix are needed")
        return value


class FaultRow(BaseModel):
    id: str
    number: str
    title: str
    product_name: str
    lead: str  # empty: not in our copy of the staff
    tickets: int
    open: bool
    since: dt.datetime | None  # the earliest first contact
    ended: dt.datetime | None  # when the last ticket was done


class FaultTicket(BaseModel):
    id: str
    number: str
    title: str
    client: str | None
    site: str | None
    contact: str | None
    status: str
    last_reply_at: dt.datetime | None  # of the last message to the client; none: not replied


class TeamNote(BaseModel):
    id: str
    ticket_number: str
    by: str
    at: dt.datetime
    text: str


class FaultPage(FaultRow):
    version: int
    clients: int
    working: int  # tickets resolved or closed
    first_fix_at: dt.datetime | None
    summary: str
    cause: str
    fix: str
    actions: str
    ticket_list: list[FaultTicket]
    notes: list[TeamNote]  # the team discussion of its tickets, newest first
    names_client: list[str]  # its texts hold them: not to be copied to clients


class CandidateTicket(BaseModel):
    id: str
    number: str
    title: str
    client: str | None
    site: str | None
    product_id: str | None


class OpenFault(FaultRef):
    product_id: str


class FaultChoices(BaseModel):
    fault: FaultRef | None  # the ticket's own
    product_id: str | None
    products: list[Named]
    workers: list[Named]
    faults: list[OpenFault]
    tickets: list[CandidateTicket]  # not closed and in no shared fault


class NewFault(Storable):
    id: uuid.UUID  # made by the browser
    title: str = Field(max_length=200)
    product_id: str = Field(min_length=1, max_length=36)
    lead_id: str = Field(min_length=1, max_length=64)
    ticket_ids: list[str] = Field(min_length=1, max_length=100)

    @field_validator("title")
    @classmethod
    def _written(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("title is needed")
        return value


class FaultTicketAdded(Storable):
    ticket_id: str = Field(min_length=1, max_length=36)


class CauseReportSaved(Storable):
    version: int = Field(ge=1, lt=2**31)
    summary: str = Field("", max_length=10000)
    cause: str = Field("", max_length=10000)
    fix: str = Field("", max_length=10000)
    actions: str = Field("", max_length=10000)


class UpdateAll(Storable):
    id: uuid.UUID  # one for each message the browser wants to record
    text: str = Field(max_length=10000)

    @field_validator("text")
    @classmethod
    def _written(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("text is needed")
        return value


class UpdatedAll(BaseModel):
    tickets: int


def _desk(work):
    try:
        return _answer(work)
    except (faults.Unknown, life.Unknown):
        raise HTTPException(status_code=404, detail="not found")
    except life.Changed:
        raise HTTPException(status_code=409, detail=life.CHANGED)


def _ref(fault: SharedFault | None) -> FaultRef | None:
    return FaultRef(id=fault.id, number=fault.number, title=fault.title) if fault else None


def _places(db: Session, found: list[Ticket]) -> tuple[dict[str, str], dict[str, str]]:
    return (clients.client_names(db, [t.client_id for t in found]),
            clients.site_names(db, {t.site_id for t in found if t.site_id}))


def _report(db: Session, ticket_id: str) -> ReportPage:
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise tickets.Unknown
    report = db.get(IncidentReport, ticket_id)
    names, sites = _places(db, [ticket])
    fault = db.get(SharedFault, ticket.shared_fault_id) if ticket.shared_fault_id else None
    return ReportPage(
        ticket_id=ticket.id, number=ticket.number, title=ticket.title, client=names.get(ticket.client_id),
        site=sites.get(ticket.site_id), needed=ticket.priority == CRITICAL, takes=reports.takes_report(ticket, report),
        complete=reports.complete(db, ticket_id), version=report.version if report else 0,
        **{name: (getattr(report, name) if report else None) or "" for name in reports.TEXTS},
        started_at=(report and report.started_at) or ticket.first_contact_at,
        fixed_at=report.fixed_at if report else None, fault=_ref(fault),
        names_other_client=reports.named_in(db, ticket, report))


@router.get("/tickets/{ticket_id}/report", response_model=ReportPage, dependencies=[Depends(READ)])
def read_report(ticket_id: str, request: Request):
    _known(ticket_id)
    with request.app.state.sessions() as db:
        _snapshot(db)
        return _desk(lambda: _report(db, ticket_id))


@router.put("/tickets/{ticket_id}/report", response_model=ReportPage, responses=CONFLICT)
def save_report(ticket_id: str, saved: ReportSaved, request: Request, who: SignedIn = Depends(WRITE)):
    """The same content again changes nothing."""
    _known(ticket_id)
    with request.app.state.sessions() as db:
        def work():
            ticket = life.lock(db, ticket_id)
            try:
                reports.save(db, ticket, who.person_id, saved.version,
                             texts={name: getattr(saved, name) for name in reports.TEXTS},
                             started_at=saved.started_at or ticket.first_contact_at, fixed_at=saved.fixed_at)
            except life.Changed:
                db.rollback()
                return changed_by_other(db, IncidentReport, ticket_id)
            db.commit()
            return _report(db, ticket_id)

        return _desk(work)


def _state(db: Session, found: list[Ticket]) -> dict:
    """Open while any ticket is still to be finished; a fault without tickets is over."""
    now = life.status_now(db, found)
    working = sum(now[t.id].status in DONE for t in found)
    is_open = working < len(found)
    return {"tickets": len(found), "open": is_open,
            "since": min((t.first_contact_at for t in found), default=None),
            "ended": None if is_open else max((now[t.id].since for t in found), default=None),
            "statuses": now, "working": working}


def _rows(db: Session, found: list[SharedFault]) -> list[tuple[SharedFault, list[Ticket]]]:
    held: dict[str, list[Ticket]] = {fault.id: [] for fault in found}
    for ticket in db.scalars(select(Ticket).where(Ticket.shared_fault_id.in_(held)).order_by(Ticket.number)):
        held[ticket.shared_fault_id].append(ticket)
    return [(fault, held[fault.id]) for fault in found]


def _head(fault: SharedFault, state: dict, products: dict[str, str], people: dict[str, str]) -> dict:
    return {"id": fault.id, "number": fault.number, "title": fault.title,
            "product_name": products.get(fault.product_id, ""), "lead": people.get(fault.lead_id, ""),
            **{name: state[name] for name in ("tickets", "open", "since", "ended")}}


def _all(db: Session) -> list[SharedFault]:
    return list(db.scalars(select(SharedFault).order_by(SharedFault.seq.desc())))


@router.get("/faults", response_model=list[FaultRow], dependencies=[Depends(READ)])
def read_faults(request: Request):
    """The newest first, those still open before the others."""
    with request.app.state.sessions() as db:
        _snapshot(db)
        found = _rows(db, _all(db))
        products = {p.id: p.name for p in clients.supported_products(db)}
        people = names_of(db, [fault.lead_id for fault, _ in found])
        rows = [FaultRow(**_head(fault, _state(db, held), products, people)) for fault, held in found]
        return sorted(rows, key=lambda row: not row.open)


def _page(db: Session, fault_id: str) -> FaultPage:
    fault = db.get(SharedFault, fault_id)
    if fault is None:
        raise faults.Unknown
    held = _rows(db, [fault])[0][1]
    ids = [t.id for t in held]
    state = _state(db, held)
    names, sites = _places(db, held)
    contacts = {i: clients.contact_by_id(db, i) for i in {t.contact_id for t in held if t.contact_id}}
    sent: dict[str, dt.datetime] = {}
    notes = []
    for message in db.scalars(select(TicketMessage).where(TicketMessage.ticket_id.in_(ids))
                              .order_by(TicketMessage.sent_at.desc(), TicketMessage.id)):
        if message.direction == OUT:
            sent.setdefault(message.ticket_id, message.sent_at)
        elif message.channel == TEAM_SIDE:
            notes.append(message)
    fixed = list(db.scalars(select(TicketEvent.at).where(TicketEvent.ticket_id.in_(ids),
                                                         TicketEvent.kind == "resolved")))
    fixed += [r.fixed_at for r in reports.rows(db, ids).values() if r.fixed_at]
    people = names_of(db, [fault.lead_id, *(m.author_id for m in notes)])
    numbers = {t.id: t.number for t in held}
    products = {p.id: p.name for p in clients.supported_products(db)}
    return FaultPage(
        **_head(fault, state, products, people), version=fault.version,
        clients=len({t.client_id for t in held if t.client_id}), working=state["working"],
        first_fix_at=min(fixed, default=None),
        **{name: getattr(fault, name) or "" for name in faults.TEXTS},
        ticket_list=[FaultTicket(
            id=t.id, number=t.number, title=t.title, client=names.get(t.client_id), site=sites.get(t.site_id),
            contact=contacts[t.contact_id].name if t.contact_id in contacts else None,
            status=state["statuses"][t.id].status, last_reply_at=sent.get(t.id)) for t in held],
        notes=[TeamNote(id=m.id, ticket_number=numbers[m.ticket_id], by=people.get(m.author_id, ""), at=m.sent_at,
                        text=m.text) for m in notes],
        names_client=faults.named_in(db, fault, held))


@router.get("/faults/{fault_id}", response_model=FaultPage, dependencies=[Depends(READ)])
def read_fault(fault_id: str, request: Request):
    _known(fault_id)
    with request.app.state.sessions() as db:
        _snapshot(db)
        return _desk(lambda: _page(db, fault_id))


def _choices(db: Session, ticket_id: str) -> FaultChoices:
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise tickets.Unknown
    found = list(db.scalars(select(Ticket).where(Ticket.status != CLOSED, Ticket.shared_fault_id.is_(None),
                                                 Ticket.client_id.is_not(None)).order_by(Ticket.number.desc())))
    now = life.status_now(db, found)
    found = [t for t in found if now[t.id].status != CLOSED]
    places = clients.places(db, {t.client_product_id for t in [*found, ticket] if t.client_product_id})

    def product_of(one: Ticket) -> str | None:
        return places[one.client_product_id].product_id if one.client_product_id in places else None

    names, sites = _places(db, found)
    offered = [fault for fault, held in _rows(db, _all(db)) if not held or _state(db, held)["open"]]
    own = db.get(SharedFault, ticket.shared_fault_id) if ticket.shared_fault_id else None
    return FaultChoices(
        fault=_ref(own), product_id=product_of(ticket),
        products=[Named(id=p.id, name=p.name) for p in clients.supported_products(db) if p.is_active and p.is_supported],
        workers=[Named(id=i, name=name) for i, name in ticket_workers(db)],
        faults=[OpenFault(id=f.id, number=f.number, title=f.title, product_id=f.product_id) for f in offered],
        tickets=[CandidateTicket(id=t.id, number=t.number, title=t.title, client=names.get(t.client_id),
                                 site=sites.get(t.site_id), product_id=product_of(t)) for t in found])


@router.get("/tickets/{ticket_id}/fault-choices", response_model=FaultChoices, dependencies=[Depends(WRITE)])
def read_fault_choices(ticket_id: str, request: Request):
    _known(ticket_id)
    with request.app.state.sessions() as db:
        _snapshot(db)
        return _desk(lambda: _choices(db, ticket_id))


def _change(request: Request, fault_id: str, change) -> FaultPage:
    with request.app.state.sessions() as db:
        def work():
            change(db)
            db.commit()
            return _page(db, fault_id)

        return _desk(work)


@router.post("/faults", response_model=FaultPage)
def start_fault(new: NewFault, request: Request, who: SignedIn = Depends(WRITE)):
    """The same id again answers with the fault already started."""
    _known(new.product_id, *new.ticket_ids)
    return _change(request, str(new.id), lambda db: faults.start(
        db, str(new.id), who.person_id, title=new.title, product_id=new.product_id, lead_id=new.lead_id,
        ticket_ids=new.ticket_ids))


@router.post("/faults/{fault_id}/tickets", response_model=FaultPage)
def add_fault_ticket(fault_id: str, added: FaultTicketAdded, request: Request, who: SignedIn = Depends(WRITE)):
    _known(fault_id, added.ticket_id)
    return _change(request, fault_id, lambda db: faults.add(db, fault_id, added.ticket_id, who.person_id))


@router.post("/faults/{fault_id}/tickets/{ticket_id}/remove", response_model=FaultPage)
def remove_fault_ticket(fault_id: str, ticket_id: str, request: Request, who: SignedIn = Depends(WRITE)):
    _known(fault_id, ticket_id)
    return _change(request, fault_id, lambda db: faults.remove(db, fault_id, ticket_id, who.person_id))


@router.put("/faults/{fault_id}/report", response_model=FaultPage, responses=CONFLICT)
def save_cause_report(fault_id: str, saved: CauseReportSaved, request: Request, who: SignedIn = Depends(WRITE)):
    _known(fault_id)
    with request.app.state.sessions() as db:
        def work():
            try:
                faults.save_report(db, fault_id, saved.version,
                                   {name: getattr(saved, name) for name in faults.TEXTS})
            except life.Changed as changed:
                if changed.ticket_id != fault_id:
                    raise
                db.rollback()
                return changed_by_other(db, SharedFault, fault_id)
            db.commit()
            return _page(db, fault_id)

        return _desk(work)


@router.post("/faults/{fault_id}/update", response_model=UpdatedAll)
def update_all_clients(fault_id: str, update: UpdateAll, request: Request, who: SignedIn = Depends(WRITE)):
    """Records the one message as sent on each ticket. The same id again adds nothing."""
    _known(fault_id)
    with request.app.state.sessions() as db:
        def work():
            count = faults.update_all(db, fault_id, update.id, who.person_id, update.text.strip())
            db.commit()
            return UpdatedAll(tickets=count)

        return _desk(work)
