"""The browser API of the hourly rates (M10, D-095), shown on the Support Desk's settings page."""
import datetime as dt
from dataclasses import asdict
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.contracts import deals, paid
from app.service.sign_in import require_any, require_permission

SEE = require_any("desk.charge.price", "contracts.trusted_client.manage")
SET = require_permission("contracts.trusted_client.manage")

router = APIRouter(prefix="/api/contracts/hourly-rates")


class HourlyRate(BaseModel):
    currency: str
    rate: Decimal | None
    set_by: str | None
    set_at: dt.datetime | None
    version: int  # 0: none saved yet


class HourlyRates(BaseModel):
    rates: list[HourlyRate]


class NewRate(BaseModel):
    rate: Decimal
    version: int = Field(ge=0)


def _view(db) -> HourlyRates:
    return HourlyRates(rates=[HourlyRate(**asdict(one)) for one in paid.rates(db)])


@router.get("", response_model=HourlyRates, dependencies=[Depends(SEE)])
def read_rates(request: Request):
    with request.app.state.sessions() as db:
        return _view(db)


@router.put("/{currency}", response_model=HourlyRates, dependencies=[Depends(SET)])
def save_rate(currency: str, new: NewRate, request: Request):
    with request.app.state.sessions() as db:
        try:
            paid.set_rate(db, currency, new.rate, new.version)
        except deals.Refused as refused:
            raise HTTPException(status_code=422, detail=refused.why)
        db.commit()
        return _view(db)
