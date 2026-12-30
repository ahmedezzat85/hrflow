"""The browser API for billing requests (BIL-1b, BIL-2b). Seeing them needs `contracts.agreement.read`; asking for an
invoice, sending again and asking to link also need `contracts.billing.request`;
noting a reversed payment needs `contracts.cover.release` (BIL-3b).
A change over someone else's answers 409, a broken rule 422."""
import datetime as dt
import uuid
from dataclasses import asdict
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm.exc import StaleDataError

from app.clients import api as clients
from app.contracts import billing, cover, deals, payments
from app.contracts.numbering import CAIRO
from app.contracts.deal_routes import ANSWERS, READ, RELEASE, DealRefused, _changed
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
    total: Decimal | None  # before tax; None: a link whose amounts the import did not give
    request_id: str | None  # None: not asked for yet
    asked_on: dt.date | None
    ended_on: list[dt.date]  # not asked for yet: the days cover of its lines was ended early
    refused: bool  # Finance refused `request_id`, and it was not sent again
    invoice: Literal["none", "draft", "sent", "void"]
    invoice_number: str | None
    payment: Literal["unpaid", "part_paid", "paid"]
    open: Decimal | None  # with tax; None: nothing is waited for that is known
    open_currency: str | None
    reversed: bool
    cover_started_on: dt.date | None
    link_number: str | None  # an open request to link this invoice


class LinkRefusal(BaseModel):
    request_id: str
    by: str | None
    on: dt.date
    reason: str | None


class ToLink(BaseModel):
    agreement_id: str
    number: str
    client_id: str
    client_name: str
    billed_to_id: str
    billed_to_name: str
    version: int
    currency: str
    invoice_number: str | None
    line_ids: list[str]
    total: Decimal | None  # before tax
    refusal: LinkRefusal | None


class BillingList(BaseModel):
    total: int  # `rows` holds only the first ones
    rows: list[BillingRow]
    to_link: list[ToLink]  # imported invoices that Finance can be asked to link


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


class LinkOne(BaseModel):
    id: uuid.UUID  # made by the browser
    invoice_number: str = Field(min_length=1, max_length=billing.MAX_NUMBER)
    line_ids: list[uuid.UUID] = Field(min_length=1, max_length=billing.MOST_ASKED)


class AskLink(SeenVersion):
    requests: list[LinkOne] = Field(min_length=1, max_length=50)


class Linked(BaseModel):
    asked: int


def _due(db, agreement_id: str) -> BillingDue:
    try:
        if "\0" in agreement_id:
            raise deals.UnknownAgreement
        return BillingDue.model_validate(asdict(billing.due(db, agreement_id)))
    except deals.UnknownAgreement:
        raise HTTPException(status_code=404, detail="not found")


@router.get("", response_model=BillingList)
def list_requests(request: Request, show: Literal["unpaid"] | None = None, _who: SignedIn = Depends(READ)):
    """`show=unpaid`: only the sent invoices that are not paid in full."""
    with request.app.state.sessions() as db:
        db.connection(execution_options={"isolation_level": "REPEATABLE READ"})  # one snapshot for all it says
        today = cover.today_in(CAIRO.key)
        return asdict(payments.billing_page(db, today, unpaid_only=show == "unpaid"))


class Owed(BaseModel):
    agreement_id: str
    number: str
    client_id: str
    client_name: str
    request_id: str
    invoice_number: str
    currency: str
    open: Decimal


class Amount(BaseModel):
    currency: str
    amount: Decimal


class PayerUnpaid(BaseModel):
    known: bool  # False: Finance has told of no invoice billed to them, so there is nothing to say
    totals: list[Amount]  # one for each currency
    rows: list[Owed]  # what the totals add up


@router.get("/payers/{client_id}/unpaid", response_model=PayerUnpaid)
def read_payer_unpaid(client_id: str, request: Request, _who: SignedIn = Depends(READ)):
    """What is unpaid on sent invoices billed to this client, such as a distributor (CLI-5)."""
    with request.app.state.sessions() as db:
        db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        try:
            if "\0" in client_id:
                raise clients.UnknownClient
            known, rows = payments.payer_unpaid(db, client_id)
        except clients.UnknownClient:
            raise HTTPException(status_code=404, detail="not found")
        return {"known": known, "totals": [asdict(one) for one in payments.totals(rows)],
                "rows": [asdict(one) for one in rows]}


class NoteReversal(SeenVersion):
    reason: str = Field(max_length=2000)


class Noted(BaseModel):
    alert_id: str


@router.post("/alerts/{alert_id}/note", response_model=Noted, responses=ANSWERS, dependencies=[Depends(READ)])
def note_reversal(alert_id: str, new: NoteReversal, request: Request, _who: SignedIn = Depends(RELEASE)):
    """A manager notes a reversed payment with a reason. The same note again answers as the first did."""
    with request.app.state.sessions() as db:
        try:
            if "\0" in alert_id:
                raise payments.UnknownAlert
            payments.note_reversal(db, alert_id, new.version, new.reason.replace("\0", ""))
            db.commit()
        except payments.UnknownAlert:
            raise HTTPException(status_code=404, detail="not found")
        except deals.Refused as refused:
            return JSONResponse(status_code=422, content=DealRefused(detail=refused.why).model_dump(mode="json"))
        except StaleDataError:
            db.rollback()
            return _changed(db, payments.agreement_of_alert(db, alert_id))
        return {"alert_id": alert_id}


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


@router.post("/contracts/{agreement_id}/link", response_model=Linked, responses=ANSWERS,
             dependencies=[Depends(READ)])
def ask_to_link(agreement_id: str, new: AskLink, request: Request, who: SignedIn = Depends(ASK)):
    """Asks Finance to link lines of the contract to invoices it has. The same ids again answer as the first time."""
    links = [billing.Link(str(one.id), one.invoice_number.replace("\0", ""), [str(line) for line in one.line_ids])
             for one in new.requests]
    with request.app.state.sessions() as db:
        try:
            if "\0" in agreement_id:
                raise deals.UnknownAgreement
            billing.ask_link(db, agreement_id, new.version, links, who.name)
            db.commit()
        except (deals.UnknownAgreement, clients.UnknownClient):
            raise HTTPException(status_code=404, detail="not found")
        except deals.Refused as refused:
            return JSONResponse(status_code=422, content=DealRefused(detail=refused.why).model_dump(mode="json"))
        except clients.RecordChanged as changed:
            db.rollback()
            return changed_by_other(db, changed.model, changed.record_id)
        except (StaleDataError, deals.SavedOtherwise):
            db.rollback()
            return _changed(db, agreement_id)
        return {"asked": len(links)}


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
