"""The browser API of the Contracts start page (CON-8): three numbers, what needs attention, and the list each number
opens. Everyone who sees contracts may read it; it changes nothing. The rules are in dashboard.py and listing.py.
"""
import datetime as dt
from dataclasses import asdict
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app.contracts import dashboard, listing
from app.contracts.deal_routes import ListRow
from app.service.sign_in import SignedIn, require_permission

READ = require_permission("contracts.agreement.read")

router = APIRouter(prefix="/api/dashboard")


class AttentionItem(BaseModel):
    kind: Literal["release_asked", "follow_up", "ending", "released_unpaid"]
    client_id: str
    client_name: str
    agreement_id: str | None
    number: str | None
    on: dt.date | None
    days: int | None
    by: str | None
    sites: list[str]
    lines: int


class Dashboard(BaseModel):
    today: dt.date
    covered: int  # contracts covered today
    not_covered: int  # agreed, waiting for release
    ending: int  # covered, and ending within 30 days
    attention: list[AttentionItem]


class Behind(BaseModel):
    total: int  # `rows` holds only the first ones
    rows: list[ListRow]


@router.get("", response_model=Dashboard)
def read_dashboard(request: Request, who: SignedIn = Depends(READ)):
    with request.app.state.sessions() as db:
        return {"today": dashboard.today(), **listing.numbers(db),
                "attention": [asdict(item) for item in dashboard.attention(db, who.permissions)]}


@router.get("/contracts", response_model=Behind)
def read_behind(request: Request, show: Literal["covered", "not_covered", "ending"], _who: SignedIn = Depends(READ)):
    with request.app.state.sessions() as db:
        total, rows = listing.behind(db, show)
        return {"total": total, "rows": [asdict(row) for row in rows]}
