"""The browser API for Renewals (CON-6). The rules are in app/contracts/renewals.py.

Reading needs the read right; taking lines off the list the write right too. A rule that is broken answers 422 with a
fixed text the screens know; cover or a contract changed since it was listed answers 409. A renewal that someone else
saved first answers 409 with who did it and the contract's number.
"""
import datetime as dt
import uuid
from dataclasses import asdict
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm.exc import StaleDataError

from app.clients import api as clients
from app.contracts import deals, renewals
from app.contracts.deal_routes import AMOUNT, ANSWERS, Deal, _save
from app.contracts.models import Agreement
from app.contracts.money import DEFAULT_CURRENCY
from app.service.api import Storable
from app.service.people import names_of
from app.service.sign_in import SignedIn, require_permission

READ = require_permission("contracts.agreement.read")
WRITE = require_permission("contracts.agreement.write")

router = APIRouter(prefix="/api/renewals", dependencies=[Depends(READ)])

ID = r"^[0-9A-Za-z-]{1,36}$"


class Booked(BaseModel):
    agreement_id: str
    number: str
    status: str


class RenewalLine(BaseModel):
    entitlement_id: str
    version: int
    agreement_version: int | None
    kind: str
    site_id: str
    site_name: str
    original_site_id: str
    original_site_name: str
    product_id: str
    product_name: str
    agreement_id: str | None
    agreement_number: str | None
    ends_on: dt.date
    days_left: int
    amount: Decimal | None
    grace_until: dt.date | None
    renewal: Booked | None


class RenewalRow(BaseModel):
    client_id: str
    client_name: str
    currency: str | None
    total: Decimal | None
    lines: list[RenewalLine]


class RenewalList(BaseModel):
    counts: dict[str, int]
    rows: list[RenewalRow]


class SeenLine(Storable):
    """A line as it was listed."""

    model_config = ConfigDict(extra="forbid")

    entitlement_id: str
    version: int
    agreement_version: int | None


def _each_once(lines):
    if len({line.entitlement_id for line in lines}) != len(lines):
        raise ValueError("a line is there twice")
    return lines


class NotRenewing(Storable):
    model_config = ConfigDict(extra="forbid")

    lines: list[SeenLine] = Field(min_length=1, max_length=200)
    reason: str = Field(max_length=2000)

    _once = field_validator("lines")(_each_once)


class ChosenLine(SeenLine):
    client_product_id: str = Field(pattern=ID)  # as `prepare` answered it
    amount: str | None = Field(None, pattern=AMOUNT)


class NewRenewal(Storable):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID  # made by the browser, one for each renewal it wants to add
    client_id: str = Field(pattern=ID)  # as `prepare` answered it
    lines: list[ChosenLine] = Field(min_length=1, max_length=200)
    agreed: bool = False  # "Save as agreed"
    owner_id: str | None = Field(None, max_length=36)
    follow_up_on: dt.date | None = None
    billed_to_id: str | None = Field(None, pattern=ID)
    currency: str = Field(DEFAULT_CURRENCY, max_length=3)
    pricing: Literal["total", "per_line"] = "total"
    total: str | None = Field(None, pattern=AMOUNT)  # only with "total"
    end_date: dt.date  # one for all lines; each starts the day after what it renews

    _once = field_validator("lines")(_each_once)


class PreparedLine(BaseModel):
    entitlement_id: str
    version: int
    agreement_version: int | None
    site_name: str
    product_name: str
    agreement_number: str | None
    client_product_id: str
    ends_on: dt.date
    starts_on: dt.date
    amount: Decimal | None
    currency: str | None
    price: Decimal | None  # for a year; not `amount` when that was for another period
    priced_days: int | None  # the days `amount` was for, if that was not about a year


class Prepared(BaseModel):
    client_id: str
    client_name: str
    currency: str
    last_total: Decimal | None
    total: Decimal | None
    billed_to_id: str
    owner_id: str | None
    end_date: dt.date
    lines: list[PreparedLine]


class RenewalTaken(BaseModel):
    detail: str  # "already renewed"
    agreement_id: str
    number: str
    by: str | None
    at: dt.datetime


class TakenOff(BaseModel):
    client_name: str
    reason: str
    at: dt.datetime
    by: str | None


class RenewalRefused(BaseModel):
    detail: str


@router.get("", response_model=RenewalList)
def read_renewals(request: Request, tab: Literal["yearly", "free_year", "cloud_free"] = Query("yearly")):
    """Cover that ends within 60 days, or ended and was not renewed."""
    with request.app.state.sessions() as db:
        return asdict(renewals.listed(db, tab))


@router.post("/not-renewing", response_model=TakenOff, responses={422: {"model": RenewalRefused}})
def not_renewing(new: NotRenewing, request: Request, _who: SignedIn = Depends(WRITE)):
    """Takes lines of one client off the list, with a reason. The same sent twice is saved once."""
    with request.app.state.sessions() as db:
        try:
            if any("\0" in line.entitlement_id for line in new.lines):
                raise renewals.UnknownCover
            seen = {line.entitlement_id: renewals.Seen(line.version, line.agreement_version) for line in new.lines}
            taken = renewals.not_renewing(db, seen, new.reason)
            db.commit()
        except (renewals.UnknownCover, clients.UnknownClient):
            raise HTTPException(status_code=404, detail="not found")
        except StaleDataError:
            raise HTTPException(status_code=409, detail="changed meanwhile")
        except deals.Refused as refused:
            return JSONResponse(status_code=422, content={"detail": refused.why})
        except clients.RecordChanged:  # the client was archived meanwhile
            return JSONResponse(status_code=422, content={"detail": "not on the list"})
        return {**asdict(taken), "by": names_of(db, [taken.by]).get(taken.by)}


def _taken(request: Request, agreement_id: str) -> JSONResponse:
    with request.app.state.sessions() as db:
        other = db.get(Agreement, agreement_id)
        body = RenewalTaken(detail="already renewed", agreement_id=other.id, number=other.number,
                            by=names_of(db, [other.created_by]).get(other.created_by), at=other.created_at)
    return JSONResponse(status_code=409, content=body.model_dump(mode="json"))


@router.get("/prepare", response_model=Prepared, responses={409: {"model": RenewalTaken},
                                                             422: {"model": RenewalRefused}})
def prepare_renewal(request: Request, entitlement_id: list[str] = Query(min_length=1, max_length=200),
                    _who: SignedIn = Depends(WRITE)):
    """What the form of a renewal of these lines is filled with."""
    with request.app.state.sessions() as db:
        db.connection(execution_options={"isolation_level": "REPEATABLE READ"})  # one snapshot for all it says
        try:
            if any("\0" in cover_id for cover_id in entitlement_id):
                raise renewals.UnknownCover
            return asdict(renewals.prepare(db, entitlement_id))
        except renewals.UnknownCover:
            raise HTTPException(status_code=404, detail="not found")
        except deals.Refused as refused:
            return JSONResponse(status_code=422, content={"detail": refused.why})
        except renewals.AlreadyRenewed as taken:
            return _taken(request, taken.agreement_id)


@router.post("", response_model=Deal, responses=ANSWERS | {409: {"model": RenewalTaken}})
def renew(new: NewRenewal, request: Request, _who: SignedIn = Depends(WRITE)):
    """A new contract or deal for lines of the list. The same id again, with the same contents, answers with what that
    saved, as it is now."""
    agreement_id = str(new.id)
    chosen = [renewals.Chosen(line.entitlement_id, renewals.Seen(line.version, line.agreement_version),
                              line.client_product_id, None if line.amount is None else Decimal(line.amount)) for line in new.lines]
    terms = deals.Terms(new.owner_id, new.follow_up_on, new.billed_to_id, new.currency, new.pricing,
                        None if new.total is None else Decimal(new.total), None, new.end_date, ())

    def step(db):
        if any("\0" in c.entitlement_id for c in chosen) or "\0" in (new.owner_id or ""):
            raise renewals.UnknownCover
        try:
            renewals.renew(db, agreement_id, new.client_id, chosen, terms, agreed=new.agreed)
        except StaleDataError:  # here: `_save` would answer as if the new contract had been changed
            raise HTTPException(status_code=409, detail="changed meanwhile")

    try:
        return _save(request, agreement_id, step)
    except renewals.UnknownCover:
        raise HTTPException(status_code=404, detail="not found")
    except renewals.AlreadyRenewed as taken:
        return _taken(request, taken.agreement_id)
