"""The browser API of "Decisions and unpaid" and of the trusted clients (M10-5: PAY-2). The page is for whoever releases
work (`contracts.cover.release`) or may see what is owed (`contracts.unpaid.read`): each gets their own part, and
amounts only with a money permission."""
import datetime as dt
from dataclasses import asdict, replace
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.contracts import api as contracts
from app.desk import charges, decision_lists, life, owed
from app.desk.models_charges import TrustedLimit
from app.desk.offer_routes import sees_money
from app.desk.ticket_routes import _answer, _known, _snapshot
from app.service.api import Storable, names_of
from app.service.sign_in import SignedIn, require_any, require_permission

SEE = require_any("contracts.cover.release", "contracts.unpaid.read")
TRUST = require_permission("contracts.trusted_client.manage")

router = APIRouter(prefix="/api/desk")


class WaitingRow(BaseModel):
    kind: str
    ticket_id: str
    number: str
    title: str
    client_name: str | None
    offer_id: str
    charge_id: str | None
    request_id: str | None
    amount: Decimal | None
    currency: str | None
    asked_by: str | None
    at: dt.datetime
    reason: str | None
    owes: Decimal | None
    trusted: bool
    worked_seconds: int
    started_at: dt.datetime | None


class UnpaidRow(BaseModel):
    ticket_id: str
    number: str
    title: str
    client_name: str | None
    charge_id: str | None
    why: str
    amount: Decimal | None
    currency: str | None
    priced: bool
    since: dt.datetime
    settle_by: dt.date
    overdue: bool
    owner_name: str | None
    closed: bool
    money: str | None
    invoice_sent: bool


class WaivedRow(BaseModel):
    ticket_id: str
    number: str
    client_name: str | None
    amount: Decimal | None
    currency: str | None
    reason: str
    by: str | None
    at: dt.datetime


class ClosedRow(BaseModel):
    ticket_id: str
    number: str
    client_name: str | None
    reason: str | None
    by: str | None
    at: dt.datetime


class LateRow(BaseModel):
    ticket_id: str
    number: str
    title: str
    client_name: str | None
    clock: str | None
    minutes: int | None
    owner_name: str | None


class CurrencyTotal(BaseModel):
    currency: str
    amount: Decimal


class DeskDecisions(BaseModel):
    may_release: bool  # decide, release, continue or pause
    may_waive: bool
    may_ask_invoice: bool
    waiting: list[WaitingRow]
    overdue: list[LateRow]
    unpaid: list[UnpaidRow] | None  # only with contracts.unpaid.read, like the two below
    waived: list[WaivedRow] | None
    waived_totals: list[CurrencyTotal]
    not_our_work: list[ClosedRow]


def _totals(rows) -> list[CurrencyTotal]:
    totals: dict[str, Decimal] = {}
    for row in rows:
        if row.amount is not None:
            totals[row.currency] = totals.get(row.currency, Decimal("0.00")) + row.amount
    return [CurrencyTotal(currency=c, amount=a) for c, a in sorted(totals.items())]


def _decisions(db: Session, who: SignedIn) -> DeskDecisions:
    today = dt.datetime.now(contracts.CAIRO).date()
    money, release = sees_money(who), "contracts.cover.release" in who.permissions
    reads = "contracts.unpaid.read" in who.permissions

    def rows(model, found, *hidden):
        return [model(**asdict(one if money else replace(one, **{name: None for name in hidden}))) for one in found]

    waived = decision_lists.waived(db, today) if reads else None
    return DeskDecisions(
        may_release=release, may_waive="desk.charge.waive" in who.permissions,
        may_ask_invoice="desk.charge.price" in who.permissions,
        waiting=rows(WaitingRow, decision_lists.waiting(db) if release else [], "amount", "currency", "owes"),
        overdue=rows(LateRow, decision_lists.late(db, who.person_id)),
        unpaid=rows(UnpaidRow, decision_lists.unpaid(db, today), "amount", "currency") if reads else None,
        waived=None if waived is None else rows(WaivedRow, waived, "amount", "currency"),
        waived_totals=_totals(waived) if waived and money else [],
        not_our_work=rows(ClosedRow, decision_lists.not_our_work(db, today)))


@router.get("/decisions", response_model=DeskDecisions)
def read_decisions(request: Request, who: SignedIn = Depends(SEE)):
    with request.app.state.sessions() as db:
        _snapshot(db)
        return _decisions(db, who)


class TrustedClient(BaseModel):
    client_id: str
    client_name: str
    currency: str
    limit: Decimal
    used: Decimal | None  # unpaid now; only with a money permission
    set_by: str | None
    set_at: dt.datetime
    version: int


class TrustedClients(BaseModel):
    rows: list[TrustedClient]
    currencies: list[str]


class NewLimit(Storable):
    limit: Decimal
    reason: str = Field(max_length=2000)
    version: int = Field(ge=0)


def _trusted(db: Session, who: SignedIn) -> TrustedClients:
    limits = list(db.scalars(select(TrustedLimit)))
    archived = clients.archived_ids(db, [one.client_id for one in limits])
    limits = [one for one in limits if one.client_id not in archived]
    names = clients.client_names(db, [one.client_id for one in limits])
    people = names_of(db, [one.set_by for one in limits])
    used: dict[tuple, Decimal] = {}
    for one in owed.open_charges(db):
        if one.offer is not None:
            key = (one.charge.client_id, one.offer.currency)
            used[key] = used.get(key, Decimal("0.00")) + one.offer.amount
    rows = [TrustedClient(
        client_id=one.client_id, client_name=names[one.client_id], currency=one.currency, limit=one.amount,
        used=used.get((one.client_id, one.currency), Decimal("0.00")) if sees_money(who) else None,
        set_by=people.get(one.set_by), set_at=one.set_at, version=one.version) for one in limits]
    return TrustedClients(rows=sorted(rows, key=lambda r: (r.client_name.lower(), r.currency)),
                          currencies=list(contracts.CURRENCIES))


@router.get("/trusted-clients", response_model=TrustedClients)
def read_trusted(request: Request, who: SignedIn = Depends(TRUST)):
    with request.app.state.sessions() as db:
        _snapshot(db)
        return _trusted(db, who)


@router.put("/trusted-clients/{client_id}/{currency}", response_model=TrustedClients)
def save_limit(client_id: str, currency: str, new: NewLimit, request: Request, who: SignedIn = Depends(TRUST)):
    _known(client_id)
    with request.app.state.sessions() as db:
        def work():
            try:
                charges.set_limit(db, client_id, currency, new.limit, new.reason, new.version)
            except contracts.ContractRefused as refused:
                raise HTTPException(status_code=422, detail=refused.why)
            except clients.RecordChanged:
                raise HTTPException(status_code=422, detail=life.CHANGED)
            db.commit()
            return _trusted(db, who)

        return _answer(work)
