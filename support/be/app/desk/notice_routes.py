"""The browser API of notices (TKT-7). All are POST: asking may write a reminder that is due. The screen asks by
itself now and then and marks those requests as background ones, so they do not count as activity."""
import datetime as dt
from dataclasses import asdict
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.desk import notices
from app.desk.ticket_routes import READ, Named, _known
from app.service.sign_in import SignedIn

router = APIRouter(prefix="/api/desk/notices")


class NoticeAsk(BaseModel):
    page: int = Field(1, ge=1, le=1_000_000)


class NoticeOpened(BaseModel):
    ticket_id: str


class NoticeCount(BaseModel):
    unread: int


class NoticeRow(BaseModel):
    id: str
    kind: Literal["new_ticket", "assigned", "mentioned", "waiting_reminder", "deadline_near", "deadline_missed",
                  "price_reminder"]
    clock: Literal["first_reply", "solution"] | None  # of a deadline notice
    ticket_id: str
    number: str
    title: str
    client_name: str | None
    owned: bool  # somebody owns the ticket now
    wait_reason: Literal["client_reply", "price_or_payment", "remote_access"] | None
    author: str | None  # null: a reminder, or a person not in our copy of the staff
    text: str | None  # what was said, for a mention
    mentions: list[Named]
    read: bool
    at: dt.datetime


class NoticeList(BaseModel):
    rows: list[NoticeRow]
    unread: int
    total: int
    page: int
    page_size: int


def _remind(db, person_id: str) -> None:
    notices.remind(db, person_id)
    db.commit()


@router.post("/count", response_model=NoticeCount)
def count_notices(request: Request, who: SignedIn = Depends(READ)):
    with request.app.state.sessions() as db:
        _remind(db, who.person_id)
        return NoticeCount(unread=notices.unread(db, who.person_id))


@router.post("/search", response_model=NoticeList)
def search_notices(ask: NoticeAsk, request: Request, who: SignedIn = Depends(READ)):
    with request.app.state.sessions() as db:
        _remind(db, who.person_id)
        rows, total, page = notices.read_notices(db, who.person_id, ask.page)
        return NoticeList(
            rows=[NoticeRow(**{**asdict(row), "mentions": [Named(id=i, name=n) for i, n in row.mentions]})
                  for row in rows],
            unread=notices.unread(db, who.person_id), total=total, page=page, page_size=notices.PAGE_SIZE)


@router.post("/read", response_model=NoticeCount)
def read_ticket_notices(opened: NoticeOpened, request: Request, who: SignedIn = Depends(READ)):
    """Marks what the person was told about one ticket as read."""
    _known(opened.ticket_id)
    with request.app.state.sessions() as db:
        notices.mark_read(db, who.person_id, opened.ticket_id)
        db.commit()
        return NoticeCount(unread=notices.unread(db, who.person_id))
