"""The browser API of a ticket's steps and changes (TKT-4). One route takes every step, with the ticket as it was
read: whoever saves second is told so."""
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import AwareDatetime, BaseModel, Field, model_validator

from app.clients import api as clients
from app.desk import actions, around, life, tickets
from app.desk.models_tickets import Ticket
from app.desk.ticket_routes import (READ, WRITE, Priority, TicketPage, WorkKind, _answer, _known, _page,
                                    _snapshot)
from app.service.api import ChangedByOther, SeenVersion, changed_by_other
from app.service.sign_in import SignedIn

router = APIRouter(prefix="/api/desk/tickets/{ticket_id}")

Step = Literal["take", "assign", "wait", "open", "resolve", "reopen", "close", "duplicate", "priority", "work_kind",
               "product", "first_contact"]
NEEDS = {"assign": "person_id", "wait": "wait_reason", "close": "close_reason", "duplicate": "of_id",
         "priority": "priority", "work_kind": "work_kind", "product": "product_id", "first_contact": "first_contact_at"}


class TicketStep(SeenVersion):
    step: Step
    person_id: str = Field("", max_length=36)
    of_id: str = Field("", max_length=36)
    wait_reason: Literal["client_reply", "price_or_payment", "remote_access"] | None = None
    close_reason: Literal["solved", "client_declined", "not_our_work", "no_answer", "cancelled"] | None = None
    note: str = Field("", max_length=2000)
    priority: Priority | None = None
    work_kind: WorkKind | None = None
    first_contact_at: AwareDatetime | None = None
    site_id: str = Field("", max_length=36)
    product_id: str = Field("", max_length=36)
    bought: Literal["", "direct", "distributor"] = ""
    distributor_id: str = Field("", max_length=36)

    @model_validator(mode="after")
    def _complete(self):
        if (needed := NEEDS.get(self.step)) and not getattr(self, needed):
            raise ValueError(f"{needed} is needed")
        return self


class Assignee(BaseModel):
    id: str
    name: str
    open: int


class DistributorChoice(BaseModel):
    id: str
    name: str


class StepChoices(BaseModel):
    version: int
    owner_id: str | None
    assignees: list[Assignee]
    distributors: list[DistributorChoice]


def _ticket(db, ticket_id: str) -> Ticket:
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise tickets.Unknown
    return ticket


def _do(db, ticket: Ticket, step: TicketStep, who: SignedIn) -> None:
    person, note = who.person_id, step.note.strip()
    may_write = "contracts.client.write" in who.permissions
    product = {"site_id": step.site_id, "product_id": step.product_id, "bought": step.bought,
               "distributor_id": step.distributor_id, "may_write_clients": may_write}
    {
        "take": lambda: actions.take(db, ticket, person),
        "assign": lambda: actions.assign(db, ticket, person, step.person_id, note),
        "wait": lambda: actions.wait(db, ticket, person, step.wait_reason, note),
        "open": lambda: actions.set_open(db, ticket, person),
        "resolve": lambda: actions.resolve(db, ticket, person, note, **product),
        "reopen": lambda: actions.reopen(db, ticket, person),
        "close": lambda: actions.close(db, ticket, person, step.close_reason, note, **product),
        "duplicate": lambda: actions.duplicate(db, ticket, person, step.of_id, note, **product),
        "priority": lambda: actions.set_priority(db, ticket, person, step.priority),
        "work_kind": lambda: actions.set_work_kind(db, ticket, person, step.work_kind),
        "product": lambda: actions.set_product(db, ticket, person, note=note, **product),
        "first_contact": lambda: actions.set_first_contact(db, ticket, person, step.first_contact_at),
    }[step.step]()


@router.post("/steps", response_model=TicketPage, responses={409: {"model": ChangedByOther}})
def take_step(ticket_id: str, step: TicketStep, request: Request, who: SignedIn = Depends(WRITE)):
    _known(ticket_id, step.person_id, step.of_id, step.site_id, step.product_id, step.distributor_id)
    with request.app.state.sessions() as db:
        def work():
            try:
                _do(db, life.lock(db, ticket_id, step.version), step, who)
            except life.Changed:
                db.rollback()
                return changed_by_other(db, Ticket, ticket_id)
            except life.Unknown:
                raise tickets.Unknown
            db.commit()
            return _page(db, ticket_id, who)

        return _answer(work)


@router.get("/choices", response_model=StepChoices, dependencies=[Depends(WRITE)])
def read_choices(ticket_id: str, request: Request):
    """Who may be assigned, and the distributors a product may have been bought through."""
    _known(ticket_id)
    with request.app.state.sessions() as db:
        _snapshot(db)

        def work():
            ticket = _ticket(db, ticket_id)
            return StepChoices(
                version=ticket.version, owner_id=ticket.owner_id,
                assignees=[Assignee(id=i, name=name, open=count) for i, name, count in around.assignees(db)],
                distributors=[DistributorChoice(id=d.id, name=d.name) for d in clients.distributors(db)
                              if d.id != ticket.client_id])

        return _answer(work)


@router.get("/same-client", response_model=list[around.LinkedTicket], dependencies=[Depends(READ)])
def read_same_client(ticket_id: str, request: Request, q: str = Query("", max_length=100)):
    _known(ticket_id)
    with request.app.state.sessions() as db:
        _snapshot(db)
        return _answer(lambda: around.of_client(db, _ticket(db, ticket_id), q.replace("\0", "")))
