"""The browser API for Renewals (CON-6). The rules are in app/contracts/renewals.py.

Reading needs the read right; taking lines off the list the write right too. A rule that is broken answers 422 with a
fixed text the screens know.
"""
import datetime as dt
from dataclasses import asdict
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.clients import api as clients
from app.contracts import deals, renewals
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
    kind: str
    site_id: str
    site_name: str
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


class NotRenewing(Storable):
    model_config = ConfigDict(extra="forbid")

    entitlement_ids: list[str] = Field(min_length=1, max_length=200)
    reason: str = Field(max_length=2000)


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
            if any("\0" in cover_id for cover_id in new.entitlement_ids):
                raise renewals.UnknownCover
            taken = renewals.not_renewing(db, new.entitlement_ids, new.reason)
            db.commit()
        except (renewals.UnknownCover, clients.UnknownClient):
            raise HTTPException(status_code=404, detail="not found")
        except deals.Refused as refused:
            return JSONResponse(status_code=422, content={"detail": refused.why})
        except clients.RecordChanged:  # the client was archived meanwhile
            return JSONResponse(status_code=422, content={"detail": "not on the list"})
        return {**asdict(taken), "by": names_of(db, [taken.by]).get(taken.by)}
