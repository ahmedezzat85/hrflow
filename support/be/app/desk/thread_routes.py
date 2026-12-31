"""The browser API of a ticket's conversation and team discussion (TKT-5)."""
import datetime as dt
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import AwareDatetime, BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from app.desk import files, life, offers, thread, tickets
from app.desk.offer_routes import sees_money
from app.desk.models_tickets import CLIENT_SIDE, IN, TEAM_SIDE, Ticket
from app.desk.ticket_routes import READ, WRITE, Named, _answer, _known, _snapshot
from app.service.api import Storable, names_of, ticket_workers
from app.service.sign_in import SignedIn

How = Literal["phone", "email", "chat"]

router = APIRouter(prefix="/api/desk/tickets/{ticket_id}")


class ThreadFile(BaseModel):
    id: str
    name: str | None  # null: deleted
    size: int
    state: Literal["waiting", "ready", "refused", "deleted"]
    deleted_reason: str | None


class ThreadEntry(BaseModel):
    id: str
    direction: Literal["in", "out"] | None  # null: a team comment
    how: How | None  # of what the client said
    text: str
    at: dt.datetime
    author: str | None  # who of us wrote it; null: not in our copy of the staff
    mentions: list[Named]
    mentions_me: bool
    file: ThreadFile | None  # this entry is a file; of a deleted one, `at` and `author` say when and by whom


class Thread(BaseModel):
    status: str
    client: list[ThreadEntry]
    team: list[ThreadEntry]
    people: list[Named]  # who can be mentioned; empty for a person who may only read


class NewEntry(Storable):
    id: uuid.UUID  # made by the browser, one for each entry it wants to add
    channel: Literal["client", "team"]
    direction: Literal["in", "out"] | None = None
    text: str = Field(max_length=10000)
    how: How | None = None
    said_at: AwareDatetime | None = None  # empty: now
    mentions: list[str] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def _fits(self):
        if not self.text.strip():
            raise ValueError("text is needed")
        if (self.channel == CLIENT_SIDE) != (self.direction is not None):
            raise ValueError("only the client conversation has a direction")
        if (self.direction == IN) != (self.how is not None):
            raise ValueError("how is for what the client said")
        if self.said_at is not None and self.direction != IN:
            raise ValueError("a time is for what the client said")
        if self.mentions and self.channel != TEAM_SIDE:
            raise ValueError("only a team comment mentions people")
        return self


def _thread_answer(work):
    try:
        return _answer(work)
    except life.Unknown:
        raise HTTPException(status_code=404, detail="not found")
    except life.Refused as refused:
        raise HTTPException(status_code=422, detail=refused.why)
    except life.Changed:
        raise HTTPException(status_code=409, detail=life.CHANGED)


def _thread(db: Session, ticket_id: str, who: SignedIn) -> Thread:
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise tickets.Unknown
    client, team = thread.entries(db, ticket_id)
    how = thread.channels_used(db, ticket_id)
    mentioned = thread.mentions_of(db, [m.id for m in team])
    attached = files.shown(db, ticket_id)
    names = names_of(db, [m.author_id for m in client + team] + [p for ids in mentioned.values() for p in ids]
                     + [f.removed_by for f in attached.values() if f.removed_by])

    # The message a price was sent with says the amount.
    hidden = set() if sees_money(who) else {o.id for o in offers.of_ticket(db, ticket_id)}

    def entry(m) -> ThreadEntry:
        ids = mentioned.get(m.id, [])
        file = attached.get(m.id)
        gone = file is not None and file.removed_at is not None
        return ThreadEntry(
            id=m.id, direction=m.direction, how=how.get(m.id), text="A price was sent." if m.id in hidden else m.text or "",
            at=file.removed_at if gone else m.sent_at, author=names.get(file.removed_by if gone else m.author_id),
            mentions=[Named(id=p, name=names[p]) for p in ids if p in names], mentions_me=who.person_id in ids,
            file=file and ThreadFile(id=file.id, name=file.name, size=file.size, state=file.state,
                                     deleted_reason=file.reason))

    def newest_first(found) -> list[ThreadEntry]:  # a deleted file's line stands where it was deleted
        return sorted((entry(m) for m in found), key=lambda one: one.at, reverse=True)

    people = []
    if "desk.ticket.write" in who.permissions:
        people = [Named(id=i, name=name) for i, name in ticket_workers(db) if i != who.person_id]
    return Thread(status=life.status_now(db, [ticket])[ticket_id].status, client=newest_first(client),
                  team=newest_first(team), people=people)


@router.get("/thread", response_model=Thread)
def read_thread(ticket_id: str, request: Request, who: SignedIn = Depends(READ)):
    _known(ticket_id)
    with request.app.state.sessions() as db:
        _snapshot(db)
        return _thread_answer(lambda: _thread(db, ticket_id, who))


@router.post("/messages", response_model=Thread)
def add_entry(ticket_id: str, new: NewEntry, request: Request, who: SignedIn = Depends(WRITE)):
    """The same id again adds nothing."""
    _known(ticket_id, *new.mentions)
    with request.app.state.sessions() as db:
        def work():
            thread.add(db, ticket_id, str(new.id), who.person_id, channel=new.channel, direction=new.direction,
                       text=new.text, how=new.how, said_at=new.said_at, mentions=new.mentions)
            db.commit()
            return _thread(db, ticket_id, who)

        return _thread_answer(work)
