"""The browser API of the ticket list (TKT-3). The search is in the body, never in an address: it can name a person."""
import datetime as dt
from dataclasses import asdict
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.desk import queue
from app.service.sign_in import SignedIn, require_permission

READ = require_permission("desk.ticket.read")

router = APIRouter(prefix="/api/desk")


class QueueAsk(BaseModel):
    tab: Literal["mine", "unassigned", "waiting", "open", "overdue", "done"] = "open"
    text: str = Field("", max_length=queue.LONGEST_SEARCH)
    priority: Literal["critical", "high", "normal"] | None = None
    sort: Literal["number", "title", "status", "priority", "owner", "cover", "start", "due"] | None = None
    descending: bool = False
    page: int = Field(1, ge=1, le=1_000_000)


class QueueDue(BaseModel):
    state: Literal["late", "near", "due", "paused", "not_started", "met", "missed", "none"]
    clock: Literal["first_reply", "solution"] | None
    due_at: dt.datetime | None
    minutes: int | None  # counted minutes left, or late


class QueueRow(BaseModel):
    id: str
    number: str
    title: str
    client_name: str | None
    site_name: str | None
    product_name: str | None
    status: Literal["new", "open", "waiting", "resolved", "closed"]
    wait_reason: Literal["client_reply", "price_or_payment", "remote_access"] | None
    priority: Literal["critical", "high", "normal"]
    owned: bool
    owner_name: str | None  # null with `owned`: the person is not in our copy of the staff
    cover: Literal["covered", "to_confirm", "not_covered"]
    may_start: bool
    paid: Literal["not_priced", "price_sent", "unpaid", "paid"] | None
    since: dt.datetime  # open or waiting from
    due: QueueDue


class QueueCounts(BaseModel):
    mine: int
    unassigned: int
    waiting: int
    open: int
    overdue: int
    done: int


class TicketQueue(BaseModel):
    rows: list[QueueRow]
    counts: QueueCounts
    total: int  # in the chosen tab, also beyond this page
    page: int
    page_size: int


@router.post("/tickets/search", response_model=TicketQueue)
def search_tickets(ask: QueueAsk, request: Request, who: SignedIn = Depends(READ)):
    with request.app.state.sessions() as db:
        db.connection(execution_options={"isolation_level": "REPEATABLE READ"})  # counts and rows agree
        found = queue.read_queue(db, who.person_id, ask.tab, ask.text, ask.priority, ask.sort, ask.descending,
                                 ask.page)
        return TicketQueue(rows=[QueueRow(**asdict(row)) for row in found.rows], counts=QueueCounts(**found.counts),
                           total=found.total, page=found.page, page_size=queue.PAGE_SIZE)
