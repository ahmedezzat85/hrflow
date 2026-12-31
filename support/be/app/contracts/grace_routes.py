"""The browser API for grace and the monthly list of manager decisions (CON-5a). Only a person with
`contracts.cover.release` uses it, and needs the read right too, as it names clients and contracts.

A grace that breaks a rule answers 422 with a fixed text the screens know; one given over someone else's change
answers 409. The rules are in app/contracts/grace.py.
"""
import datetime as dt
from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm.exc import StaleDataError

from app.clients import api as clients
from app.contracts import deals, decisions, grace
from app.contracts.cover import DayChanged
from app.contracts.models import Entitlement
from app.service.api import ChangedByOther, Storable, changed_by_other
from app.service.sign_in import require_permission

READ = require_permission("contracts.agreement.read")
RELEASE = require_permission("contracts.cover.release")

router = APIRouter(prefix="/api", dependencies=[Depends(READ), Depends(RELEASE)])

ID = r"^[0-9A-Za-z-]{1,36}$"
MONTH = r"^20\d{2}-(0[1-9]|1[0-2])$"


class GraceGiven(BaseModel):
    until: dt.date
    by: str | None
    at: dt.datetime


class GraceCover(BaseModel):
    entitlement_id: str
    line_id: str
    version: int
    agreement_id: str | None
    agreement_number: str | None
    site_name: str
    product_name: str
    ends_on: dt.date
    earliest_until: dt.date
    latest_until: dt.date
    given: GraceGiven | None
    ended: bool


class ClientGrace(BaseModel):
    longest_days: int
    covers: list[GraceCover]


class SeenCover(Storable):
    entitlement_id: str = Field(pattern=ID)
    version: int = Field(ge=1)


class GiveGrace(Storable):
    covers: list[SeenCover] = Field(min_length=1, max_length=200)
    until: dt.date
    reason: str = Field(max_length=2000)


class GraceRefused(BaseModel):
    detail: str


class DecisionLine(BaseModel):
    site_name: str
    product_name: str
    end_date: dt.date | None
    no_days: bool


class ManagerDecision(BaseModel):
    id: str
    at: dt.datetime
    day: dt.date
    decision: str  # release, grace, free, waiver, trust, reversal
    client_id: str | None
    client_name: str | None
    agreement_id: str | None
    agreement_number: str | None
    lines: list[DecisionLine]
    reason: str
    by: str | None
    about: str | None  # a decision about a ticket's money: ticket and amount
    choice: str | None  # "continued" or "paused"


class DecisionMonth(BaseModel):
    month: str
    this_month: str
    rows: list[ManagerDecision]


def _state(db, client_id: str) -> dict:
    return {"longest_days": grace.GRACE_DAYS, "covers": [asdict(c) for c in grace.candidates(db, client_id)]}


@router.get("/grace", response_model=ClientGrace)
def read_grace(request: Request, client_id: str = Query(pattern=ID)):
    """The client's covers that may get grace today, or already got it."""
    with request.app.state.sessions() as db:
        return _state(db, client_id)


@router.post("/grace", response_model=ClientGrace,
             responses={409: {"model": ChangedByOther}, 422: {"model": GraceRefused}})
def give_grace(new: GiveGrace, request: Request):
    """Answers with the client's covers as they are now. The same grace sent twice is saved once."""
    wanted = {cover.entitlement_id: cover.version for cover in new.covers}
    with request.app.state.sessions() as db:
        try:
            grace.give(db, wanted, new.until, new.reason)
            db.commit()
        except (grace.UnknownCover, clients.UnknownClient):
            raise HTTPException(status_code=404, detail="not found")
        except deals.Refused as refused:
            return JSONResponse(status_code=422, content={"detail": refused.why})
        except grace.ChangedCover as changed:
            db.rollback()  # gives the client's row free
            return changed_by_other(db, Entitlement, changed.cover_id)
        except DayChanged:
            raise HTTPException(status_code=409, detail="the day changed")
        except StaleDataError:
            db.rollback()
            return changed_by_other(db, Entitlement, next(iter(wanted)))
        client_id = clients.line_clients(db, {db.get(Entitlement, next(iter(wanted))).client_product_id})
        return _state(db, next(iter(client_id.values())))


@router.get("/manager-decisions", response_model=DecisionMonth)
def manager_decisions(request: Request, month: str | None = Query(None, pattern=MONTH)):
    """Releases, grace and free cover of one month, newest first."""
    with request.app.state.sessions() as db:
        return asdict(decisions.month_of(db, month))
