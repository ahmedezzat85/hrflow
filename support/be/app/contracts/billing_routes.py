"""The browser API for billing requests (BIL-1b, BIL-2b). Seeing them needs `contracts.agreement.read`; asking for an
invoice and sending again also need `contracts.billing.request`. An ask over someone else's change answers 409, a broken rule 422."""
import datetime as dt
import uuid
from dataclasses import asdict
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm.exc import StaleDataError

from app.clients import api as clients
from app.contracts import billing, deals
from app.contracts.deal_routes import ANSWERS, READ, DealRefused, _changed
from app.service.api import SeenVersion, changed_by_other
from app.service.sign_in import SignedIn, require_permission

ASK = require_permission("contracts.billing.request")

router = APIRouter(prefix="/api/billing")


class BillingRow(BaseModel):
    agreement_id: str
    number: str
    client_id: str
    client_name: str
    billed_to_id: str
    billed_to_name: str
    currency: str
    total: Decimal  # before tax
    request_id: str | None  # None: not asked for yet
    asked_on: dt.date | None
    ended_on: list[dt.date]  # not asked for yet: the days cover of its lines was ended early
    refused: bool  # Finance refused `request_id`, and it was not sent again


class BillingList(BaseModel):
    total: int  # `rows` holds only the first ones
    rows: list[BillingRow]


class AskableLine(BaseModel):
    line_id: str
    site_name: str
    product_name: str
    start_date: dt.date | None
    end_date: dt.date | None
    amount: Decimal
    ended_on: dt.date | None  # the cover was ended early, and this was its last day


class Refusal(BaseModel):
    request_id: str
    by: str | None
    on: dt.date
    reason: str | None


class Payable(BaseModel):
    id: str
    name: str


class RefusedRequest(BaseModel):
    refusal: Refusal
    agreement_id: str
    number: str
    client_id: str
    client_name: str
    version: int
    currency: str
    billed_to_id: str | None
    payers: list[Payable]
    total: Decimal  # before tax
    lines: list[AskableLine]  # empty: nothing waits to be sent
    later: int


class BillingDue(BaseModel):
    version: int
    billed_to_name: str | None
    currency: str
    total: Decimal  # before tax
    lines: list[AskableLine]  # what one request takes; empty: nothing to ask for
    later: int  # lines left for a later request
    refused: list[Refusal]  # refused requests that wait to be sent again


class AskInvoice(SeenVersion):
    id: uuid.UUID  # made by the browser, one for each request it wants to make


class SendAgain(AskInvoice):
    billed_to_id: uuid.UUID
    note: str | None = Field(None, max_length=2000)


def _due(db, agreement_id: str) -> BillingDue:
    try:
        if "\0" in agreement_id:
            raise deals.UnknownAgreement
        return BillingDue.model_validate(asdict(billing.due(db, agreement_id)))
    except deals.UnknownAgreement:
        raise HTTPException(status_code=404, detail="not found")


@router.get("", response_model=BillingList)
def list_requests(request: Request, _who: SignedIn = Depends(READ)):
    with request.app.state.sessions() as db:
        db.connection(execution_options={"isolation_level": "REPEATABLE READ"})  # one snapshot for all it says
        return asdict(billing.listed(db))


@router.get("/contracts/{agreement_id}", response_model=BillingDue)
def read_due(agreement_id: str, request: Request, _who: SignedIn = Depends(READ)):
    """What can be asked for on this contract now."""
    with request.app.state.sessions() as db:
        db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        return _due(db, agreement_id)


@router.post("/contracts/{agreement_id}", response_model=BillingDue, responses=ANSWERS,
             dependencies=[Depends(READ)])
def ask_for_invoice(agreement_id: str, new: AskInvoice, request: Request, who: SignedIn = Depends(ASK)):
    """The same id again answers as the first time did. Answers with what is left to ask for."""
    with request.app.state.sessions() as db:
        try:
            if "\0" in agreement_id:
                raise deals.UnknownAgreement
            billing.ask(db, str(new.id), agreement_id, new.version, who.name)
            db.commit()
        except (deals.UnknownAgreement, clients.UnknownClient):
            raise HTTPException(status_code=404, detail="not found")
        except deals.Refused as refused:
            return JSONResponse(status_code=422, content=DealRefused(detail=refused.why).model_dump(mode="json"))
        except clients.RecordChanged as changed:
            db.rollback()  # gives the client's row free
            return changed_by_other(db, changed.model, changed.record_id)
        except (StaleDataError, deals.SavedOtherwise):
            db.rollback()
            return _changed(db, agreement_id)
        return _due(db, agreement_id)


def _refused(db, request_id: str) -> RefusedRequest:
    try:
        if "\0" in request_id:
            raise billing.UnknownRequest
        return RefusedRequest.model_validate(asdict(billing.refused(db, request_id)))
    except billing.UnknownRequest:
        raise HTTPException(status_code=404, detail="not found")


@router.get("/requests/{request_id}", response_model=RefusedRequest)
def read_refused(request_id: str, request: Request, _who: SignedIn = Depends(READ)):
    """Who refused a request, when and why, and what can be sent again."""
    with request.app.state.sessions() as db:
        db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        return _refused(db, request_id)


@router.post("/requests/{request_id}/send-again", response_model=RefusedRequest, responses=ANSWERS,
             dependencies=[Depends(READ)])
def send_again(request_id: str, new: SendAgain, request: Request, who: SignedIn = Depends(ASK)):
    """The same id again answers as the first time did. A `note` with a null character is left out of it."""
    note = new.note and new.note.replace("\0", "")
    with request.app.state.sessions() as db:
        try:
            if "\0" in request_id:
                raise billing.UnknownRequest
            billing.send_again(db, str(new.id), request_id, new.version, str(new.billed_to_id), note, who.name)
            db.commit()
        except (billing.UnknownRequest, clients.UnknownClient):
            raise HTTPException(status_code=404, detail="not found")
        except deals.Refused as refused:
            return JSONResponse(status_code=422, content=DealRefused(detail=refused.why).model_dump(mode="json"))
        except clients.RecordChanged as changed:
            db.rollback()
            return changed_by_other(db, changed.model, changed.record_id)
        except (StaleDataError, deals.SavedOtherwise):
            db.rollback()
            return _changed(db, billing.agreement_of(db, request_id))
        return _refused(db, request_id)
