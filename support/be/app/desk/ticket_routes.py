"""The browser API of tickets (TKT-1): what "New ticket" offers, opening one and reading its page. Ticket texts are
only stored and shown; they are never logged."""
import datetime as dt
import uuid
from dataclasses import asdict
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import AwareDatetime, BaseModel, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.desk import around, clocks, life, tickets
from app.desk.models_tickets import Ticket, TicketClock as ClockRow
from app.service.api import Storable, names_of
from app.service.sign_in import SignedIn, require_permission

READ = require_permission("desk.ticket.read")
WRITE = require_permission("desk.ticket.write")
CLIENTS = require_permission("contracts.client.read")

WorkKind = Literal["problem", "request", "upgrade", "installation"]
CameBy = Literal["phone", "email", "chat", "internal"]
Priority = Literal["critical", "high", "normal"]

router = APIRouter(prefix="/api/desk")


class TicketCover(BaseModel):
    result: str
    reason_code: str
    kind: str | None
    agreement_id: str | None  # this and the number only for a person who may read contracts
    agreement_number: str | None
    covered_until: dt.date | None
    starts_on: dt.date | None
    ended_on: dt.date | None
    refused_on: dt.date | None


class Named(BaseModel):
    id: str
    name: str


class FormLine(BaseModel):
    id: str
    site_id: str
    product_id: str
    product_name: str
    bought: str
    distributor_name: str | None
    cover: TicketCover


class FormProduct(BaseModel):
    """A supported product the client does not have at every site: choosing it there adds it to the client."""

    id: str
    name: str
    cover: TicketCover


class Caller(BaseModel):
    id: str
    name: str
    distributor_name: str | None  # null: a person at the client


class TicketForm(BaseModel):
    client: Named
    sites: list[Named]
    lines: list[FormLine]
    products: list[FormProduct]
    contacts: list[Caller]
    may_add: bool  # a product or a contact to the client


class NewTicket(Storable):
    id: uuid.UUID  # made by the browser, one for each ticket it wants to open
    client_id: str = Field(min_length=1, max_length=36)
    site_id: str = Field("", max_length=36)
    product_id: str = Field("", max_length=36)  # empty: "I do not know yet"
    title: str = Field(max_length=200)
    description: str = Field("", max_length=10000)
    came_by: CameBy
    work_kind: WorkKind
    priority: Priority
    first_contact_at: AwareDatetime | None = None  # empty: now
    contact_id: str = Field("", max_length=36)
    contact_name: str = Field("", max_length=200)  # not in the list: saved as a contact of the client
    linked_to_id: str = Field("", max_length=36)  # "Open a linked ticket": the closed one it follows

    @field_validator("title")
    @classmethod
    def _written(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("title is needed")
        return value

    @model_validator(mode="after")
    def _one_caller(self):
        if self.contact_id and self.contact_name.strip():
            raise ValueError("one caller")
        return self


class TicketContact(BaseModel):
    name: str
    phone: str | None
    distributor_name: str | None


class TicketClock(BaseModel):
    state: Literal["met", "missed", "running", "overdue", "paused", "not_started"]
    due_at: dt.datetime | None  # none: paused or not started
    done_at: dt.datetime | None
    minutes: int  # counted minutes left, or late
    percent: int  # of the time used; 100 once stopped
    near: bool  # running, in its last quarter


class FirstReplyClock(TicketClock):
    replied: bool  # stopped by a reply, not by finishing the ticket


class TicketClocks(BaseModel):
    around_the_clock: bool  # critical counts every hour, the others support hours only
    first_reply: FirstReplyClock
    solution: TicketClock


class TicketPage(BaseModel):
    id: str
    number: str
    title: str
    description: str | None
    status: str
    priority: Priority
    came_by: CameBy
    work_kind: WorkKind
    client: Named | None
    site: Named | None
    product_name: str | None
    bought: str | None
    distributor_name: str | None
    contact: TicketContact | None
    first_contact_at: dt.datetime
    created_at: dt.datetime
    created_by: str | None  # null: the person is not in our copy of the staff
    cover: TicketCover
    version: int
    clocks: TicketClocks | None
    around: around.Around


def _cover(cover: tickets.Cover, who: SignedIn) -> TicketCover:
    shown = TicketCover(**asdict(cover))
    if "contracts.agreement.read" not in who.permissions:
        shown.agreement_id = shown.agreement_number = None
    return shown


def _clocks(db: Session, ticket: Ticket) -> TicketClocks | None:
    now = dt.datetime.now(dt.timezone.utc)
    found = clocks.read(db, [ticket], now).get(ticket.id)
    if found is None:
        return None

    def shown(clock: clocks.Clock) -> dict:
        return dict(state=clock.state, due_at=clock.due_at, done_at=clock.done_at, minutes=clock.minutes,
                    percent=clock.percent, near=clock.near(now))

    first, solution = found
    replied = db.get(ClockRow, ticket.id).replied
    return TicketClocks(around_the_clock=ticket.priority == "critical",
                        first_reply=FirstReplyClock(**shown(first), replied=replied),
                        solution=TicketClock(**shown(solution)))


def _form(db: Session, client_id: str, work_kind: str, first_contact_at: dt.datetime | None, site_id: str,
          who: SignedIn) -> TicketForm:
    names = clients.client_names(db, [client_id])
    if client_id not in names:
        raise tickets.Unknown
    if clients.archived_ids(db, [client_id]):
        raise tickets.Refused(tickets.ARCHIVED)
    now = dt.datetime.now(dt.timezone.utc)
    first_contact = tickets.contact_time(first_contact_at, now)
    sites = clients.active_sites(db, client_id)
    line_ids = clients.lines_in_use(db, client_id)
    places = clients.places(db, line_ids)
    covers = tickets.covers_for(db, line_ids, first_contact, work_kind)
    bought = clients.bought_through(db, line_ids)
    everywhere = {s.id for s in sites}
    # A product the client does not have is previewed at the chosen site; the screen asks for one where there are several.
    at = next((s for s in sites if s.id == site_id), sites[0] if sites else None)
    zone = at.time_zone if at else "Africa/Cairo"
    day, today = tickets.day_at(first_contact, zone), tickets.day_at(now, zone)
    removed = tickets.removed_lines(db, at.id) if at else {}

    def if_added(product: clients.SupportedProduct) -> tickets.Cover:
        return tickets.cover_if_added(db, product, removed.get(product.id), work_kind, day, today)

    def missing_somewhere(product_id: str) -> bool:
        return not everywhere <= {p.site_id for p in places.values() if p.product_id == product_id}

    owners = tickets.contact_owners(db, client_id)
    owner_names = clients.client_names(db, owners - {client_id})
    lines = [FormLine(id=p.id, site_id=p.site_id, product_id=p.product_id, product_name=p.product_name,
                      bought=bought[p.id][0], distributor_name=bought[p.id][1], cover=_cover(covers[p.id], who))
             for p in places.values()]
    return TicketForm(
        client=Named(id=client_id, name=names[client_id]),
        sites=[Named(id=s.id, name=s.name) for s in sites],
        lines=sorted(lines, key=lambda line: (line.product_name.casefold(), line.site_id)),
        products=[FormProduct(id=p.id, name=p.name,
                              cover=_cover(if_added(p), who))
                  for p in clients.supported_products(db)
                  if p.is_active and p.is_supported and missing_somewhere(p.id)],
        contacts=[Caller(id=c.id, name=c.name, distributor_name=owner_names.get(c.client_id))
                  for c in sorted(clients.contacts_of(db, owners), key=lambda c: c.client_id != client_id)],
        may_add="contracts.client.write" in who.permissions)


def _page(db: Session, ticket_id: str, who: SignedIn) -> TicketPage:
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise tickets.Unknown
    client = clients.client_names(db, [ticket.client_id]).get(ticket.client_id or "")
    site = clients.site_names(db, [ticket.site_id]).get(ticket.site_id) if ticket.site_id else None
    line_id = ticket.client_product_id
    product = clients.places(db, [line_id])[line_id].product_name if line_id else None
    bought, distributor = clients.bought_through(db, [line_id])[line_id] if line_id else (None, None)
    person = clients.contact_by_id(db, ticket.contact_id) if ticket.contact_id else None
    contact = None
    if person is not None:
        of = None
        if person.client_id != ticket.client_id:
            of = clients.client_names(db, [person.client_id]).get(person.client_id)
        contact = TicketContact(name=person.name, phone=person.phone, distributor_name=of)
    return TicketPage(
        id=ticket.id, number=ticket.number, title=ticket.title, description=ticket.description,
        status=life.status_now(db, [ticket])[ticket.id].status, around=around.around(db, ticket),
        priority=ticket.priority, came_by=ticket.came_by, work_kind=ticket.work_kind,
        client=Named(id=ticket.client_id, name=client) if client is not None else None,
        site=Named(id=ticket.site_id, name=site) if site is not None else None,
        product_name=product, bought=bought, distributor_name=distributor, contact=contact,
        first_contact_at=ticket.first_contact_at, created_at=ticket.created_at,
        created_by=names_of(db, [ticket.created_by]).get(ticket.created_by),
        cover=_cover(tickets.kept_cover(db, ticket), who), version=ticket.version, clocks=_clocks(db, ticket))


def _known(*ids: str) -> None:
    if any("\0" in value or len(value) > 36 for value in ids):
        raise HTTPException(status_code=404, detail="not found")


def _answer(work):
    try:
        return work()
    except (tickets.Unknown, clients.UnknownClient):
        raise HTTPException(status_code=404, detail="not found")
    except (tickets.Refused, life.Refused, clients.ProductRefused) as refused:
        raise HTTPException(status_code=422, detail=str(getattr(refused, "why", refused)))
    except tickets.NotAllowed:
        raise HTTPException(status_code=403, detail="may not change the client")


def _snapshot(db: Session) -> None:
    db.connection(execution_options={"isolation_level": "REPEATABLE READ"})  # one snapshot for all it says


@router.get("/ticket-form/{client_id}", response_model=TicketForm, dependencies=[Depends(CLIENTS)])
def read_form(client_id: str, request: Request, work_kind: WorkKind = "problem",
              first_contact_at: AwareDatetime | None = Query(None), site_id: str = "",
              who: SignedIn = Depends(WRITE)):
    """The client's sites, products with their cover for that day and kind of work, and people."""
    _known(client_id, site_id)
    with request.app.state.sessions() as db:
        _snapshot(db)
        return _answer(lambda: _form(db, client_id, work_kind, first_contact_at, site_id, who))


@router.post("/tickets", response_model=TicketPage)
def open_ticket(new: NewTicket, request: Request, who: SignedIn = Depends(WRITE)):
    """The same id again answers with the ticket already opened."""
    _known(new.client_id, new.site_id, new.product_id, new.contact_id, new.linked_to_id)
    with request.app.state.sessions() as db:
        def work():
            tickets.open_ticket(db, str(new.id), who.person_id, **new.model_dump(exclude={"id"}),
                                may_write_clients="contracts.client.write" in who.permissions)
            db.commit()
            return _page(db, str(new.id), who)

        return _answer(work)


@router.get("/tickets/{ticket_id}", response_model=TicketPage)
def read_ticket(ticket_id: str, request: Request, who: SignedIn = Depends(READ)):
    _known(ticket_id)
    with request.app.state.sessions() as db:
        _snapshot(db)
        return _answer(lambda: _page(db, ticket_id, who))
