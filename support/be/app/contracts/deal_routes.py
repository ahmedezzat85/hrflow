"""The browser API for deals and contracts (CON-1b). Reading needs `contracts.agreement.read`; saving a deal, moving
it along and asking for an early release need `contracts.agreement.write`; releasing cover and answering such a request
(CON-5a) need `contracts.cover.release`. All three of those also need the read right, as each
answers with the contract and its prices. Every answer is the contract as it is now.

A save that breaks a rule answers 422 with a fixed text the screens know; "not ready to agree" also names what is
missing, "already covered" the cover that stands in the way. A save over someone else's answers 409.
"""
import datetime as dt
import uuid
from dataclasses import asdict
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import ConfigDict, BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.clients import api as clients
from app.contracts import adding, deals, ending_early, listing, page, releasing
from app.contracts.cover import DayChanged
from app.contracts.models import Agreement, Event
from app.contracts.money import DEFAULT_CURRENCY
from app.service.api import ChangedByOther, SeenVersion, Storable, changed_by_other
from app.service.people import active_staff
from app.service.sign_in import SignedIn, require_permission

READ = require_permission("contracts.agreement.read")
WRITE = require_permission("contracts.agreement.write")
RELEASE = require_permission("contracts.cover.release")
READ_CLIENTS = require_permission("contracts.client.read")

router = APIRouter(prefix="/api/agreements")

ID = r"^[0-9A-Za-z-]{1,36}$"
AMOUNT = r"^\d{1,12}(\.\d{1,2})?$"  # money travels as text, never as a floating point number
MOST_LINES = 200


class LineTyped(Storable):
    site_id: str = Field(pattern=ID)
    product_id: str = Field(pattern=ID)
    amount: str | None = Field(None, pattern=AMOUNT)  # empty with a total: an equal share
    # For a product the client does not have yet: saving the deal adds it to the client, with this.
    bought: Literal["not_set", "direct", "distributor"] = "not_set"
    distributor_id: str | None = Field(None, pattern=ID)


class ClientLineSeen(Storable):
    """The client's product line as the form read it. No id: the client did not have the product there."""

    id: str | None = Field(None, pattern=ID)
    version: int | None = None


class NewDealLine(LineTyped):
    had: ClientLineSeen | None = None  # None: not compared


class TermsTyped(Storable):
    """Every field, not only the changed ones."""

    owner_id: str | None = Field(None, pattern=ID)
    follow_up_on: dt.date | None = None
    billed_to_id: str | None = Field(None, pattern=ID)
    currency: str = Field(DEFAULT_CURRENCY, max_length=3)
    pricing: Literal["total", "per_line"] = "total"
    total: str | None = Field(None, pattern=AMOUNT)  # only with "total"
    start_date: dt.date | None = None
    end_date: dt.date | None = None
    lines: list[LineTyped] = Field(default_factory=list, max_length=MOST_LINES)

    def terms(self) -> deals.Terms:
        lines = tuple(deals.Line(line.site_id, line.product_id, None if line.amount is None else Decimal(line.amount),
                                 line.bought, line.distributor_id,
                                 had=(had.id, had.version) if (had := getattr(line, "had", None)) else None)
                      for line in self.lines)
        return deals.Terms(self.owner_id, self.follow_up_on, self.billed_to_id, self.currency, self.pricing,
                           None if self.total is None else Decimal(self.total), self.start_date, self.end_date, lines)


class NewDeal(TermsTyped):
    id: uuid.UUID  # made by the browser, one for each deal it wants to add
    client_id: str = Field(pattern=ID)
    agreed: bool = False  # "Save as agreed"
    lines: list[NewDealLine] = Field(default_factory=list, max_length=MOST_LINES)


class DealChange(TermsTyped, SeenVersion):
    pass


class FollowUp(SeenVersion):
    owner_id: str = Field(pattern=ID)
    follow_up_on: dt.date


class Reopen(SeenVersion):
    """Who follows the deal and when: needed only if the contract has none ("save as agreed")."""

    owner_id: str | None = Field(None, pattern=ID)
    follow_up_on: dt.date | None = None


class Lost(SeenVersion):
    reason: str = Field(max_length=2000)


class Release(SeenVersion):
    reason: str = Field(max_length=2000)
    request_id: str | None = Field(None, pattern=ID)  # the answer "release" to this request


class AskRelease(SeenVersion):
    reason: str = Field(max_length=2000)


class KeepWaiting(SeenVersion):
    reason: str = Field(max_length=2000)
    request_id: str = Field(pattern=ID)


class AddedLine(Storable):
    model_config = ConfigDict(extra="forbid")  # nothing sent may be dropped silently, such as a currency

    id: uuid.UUID  # made by the browser, one for each line it wants to add
    site_id: str = Field(pattern=ID)
    product_id: str = Field(pattern=ID)
    amount: str = Field(pattern=AMOUNT)
    starts_on: dt.date  # as the suggestion answered: another day by now saves nothing
    end_date: dt.date | None = None  # None: the day the contract ends
    bought: Literal["not_set", "direct", "distributor"] = "not_set"
    distributor_id: str | None = Field(None, pattern=ID)


class AddedSite(Storable):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    name: str = Field(max_length=255)
    time_zone: str = Field(max_length=64)


class AddLines(SeenVersion):
    model_config = ConfigDict(extra="forbid")

    new_site: AddedSite | None = None
    lines: list[AddedLine] = Field(min_length=1, max_length=MOST_LINES)


class LineSuggestion(BaseModel):
    currency: str
    starts_on: dt.date
    ends_on: dt.date
    days: int
    amount: Decimal | None


class EndEarly(SeenVersion):
    last_day: dt.date
    reason: str = Field(max_length=2000)
    line_ids: list[str] | None = Field(None, min_length=1, max_length=MOST_LINES)  # None: the whole contract


class CancelContract(SeenVersion):
    reason: str = Field(max_length=2000)


class EndableLine(BaseModel):
    line_id: str
    site_name: str
    product_name: str
    ends_on: dt.date
    starts_on: dt.date | None


class EndState(BaseModel):
    version: int
    earliest_day: dt.date | None
    can_cancel: bool
    lines: list[EndableLine]


class WaitingLine(BaseModel):
    site_name: str
    product_name: str
    starts_on: dt.date
    end_date: dt.date
    asked: bool


class ReleaseRequest(BaseModel):
    id: str
    reason: str
    by: str | None
    at: dt.datetime
    out_of_date: bool


class ReleaseKept(BaseModel):
    reason: str
    by: str | None
    at: dt.datetime


class ReleaseState(BaseModel):
    version: int
    started_before: bool
    waiting: list[WaitingLine]
    request: ReleaseRequest | None
    kept: ReleaseKept | None


class DealLine(BaseModel):
    id: str
    site_id: str
    product_id: str
    amount: Decimal | None


class Deal(BaseModel):
    id: str
    number: str
    version: int
    status: str
    client_id: str
    owner_id: str | None
    follow_up_on: dt.date | None
    billed_to_id: str | None
    currency: str
    pricing: str
    total: Decimal | None
    start_date: dt.date | None
    end_date: dt.date | None
    closed_reason: str | None
    lines: list[DealLine]


class Clash(BaseModel):
    site_id: str
    product_id: str
    kind: str
    agreement_id: str | None
    number: str | None
    start_date: dt.date
    end_date: dt.date | None


class DealRefused(BaseModel):
    detail: str
    missing: list[str] = []  # "products", "price", "dates", "billed_to"
    clashes: list[Clash] = []


ANSWERS = {409: {"model": ChangedByOther}, 422: {"model": DealRefused}}


def _deal(db: Session, agreement_id: str) -> Deal:
    agreement = db.get(Agreement, agreement_id)
    if agreement is None:
        raise HTTPException(status_code=404, detail="not found")
    lines = [DealLine(id=line.id, site_id=place.site_id, product_id=place.product_id, amount=line.amount)
             for line, place in deals.lines_of(db, agreement_id)]
    return Deal(lines=lines, **{name: getattr(agreement, name) for name in Deal.model_fields if name != "lines"})


def _changed(db: Session, agreement_id: str) -> JSONResponse:
    """A change of a line or of cover leaves the contract's own audit trail as it was; its history has it."""
    event = db.execute(select(Event.at, Event.actor_id).where(Event.agreement_id == agreement_id)
                       .order_by(Event.at.desc()).limit(1)).first()
    return changed_by_other(db, Agreement, agreement_id, also=event and (event.at, event.actor_id))


def _save(request: Request, agreement_id: str, step):
    with request.app.state.sessions() as db:
        try:
            if "\0" in agreement_id:
                raise deals.UnknownAgreement
            step(db)
            db.commit()
        except (deals.UnknownAgreement, clients.UnknownClient):
            raise HTTPException(status_code=404, detail="not found")
        except deals.MayNotAddProducts:
            raise HTTPException(status_code=403, detail="no access")
        except deals.Refused as refused:
            body = DealRefused(detail=refused.why, missing=list(refused.missing),
                               clashes=[Clash(**vars(clash)) for clash in refused.clashes])
            return JSONResponse(status_code=422, content=body.model_dump(mode="json"))
        except clients.ProductRefused as refused:
            return JSONResponse(status_code=422, content=DealRefused(detail=refused.why).model_dump())
        except clients.RecordChanged as changed:
            db.rollback()  # gives the client's row free
            return changed_by_other(db, changed.model, changed.record_id)
        except DayChanged:
            raise HTTPException(status_code=409, detail="the day changed")
        except (StaleDataError, deals.SavedOtherwise):
            db.rollback()
            return _changed(db, agreement_id)
        return _deal(db, agreement_id)


def _may_add_products(who: SignedIn) -> bool:
    """Whether saving a deal may add a product to the client: that changes the client (CON-1d)."""
    return "contracts.client.write" in who.permissions


class OwnerChoice(BaseModel):
    id: str
    name: str


class OwnerChoices(BaseModel):
    me: str  # the signed-in person, who may or may not be among them
    people: list[OwnerChoice]


class CoveredProducts(BaseModel):
    covered: list[Clash]


class ListWanted(Storable):
    tab: Literal["proposed", "agreed", "active", "ended", "lost", "cancelled", "paid_jobs"] | None = None  # None: all
    text: str = Field("", max_length=255)  # part of a contract number, or of a client's name or phone


class Standing(BaseModel):
    state: Literal["covered", "ending", "waiting", "none"]
    note: str
    on: dt.date | None
    days: int | None


class Money(BaseModel):
    invoice: Literal["none", "draft", "sent", "void"]
    payment: Literal["unpaid", "part_paid", "paid"]
    reversed: bool


class PaymentShown(BaseModel):
    id: str
    date: dt.date
    amount: Decimal
    withheld: Decimal
    currency: str
    paid_by: Literal["bank_transfer", "stripe_link", "other"]
    recorded_by: str
    reversed: bool
    reversed_on: dt.date | None
    reversed_by: str | None


class AlertShown(BaseModel):
    id: str
    version: int
    amount: Decimal
    currency: str
    reversed_on: dt.date | None


class Bill(BaseModel):
    request_id: str
    money: Money
    billed_to_name: str
    asked_on: dt.date
    number: str | None
    currency: str
    total: Decimal | None  # with tax
    paid: Decimal | None
    withheld: Decimal | None
    open: Decimal | None  # None: nothing is waited for that is known
    previous_numbers: list[str]
    payments: list[PaymentShown]
    alerts: list[AlertShown]  # reversed payments a manager has not noted
    link_number: str | None  # the invoice Finance was asked to link


class ListRow(BaseModel):
    id: str
    number: str
    status: str
    client_id: str
    client_name: str
    sites: list[str]
    products: list[str]
    cover: Standing
    end_date: dt.date | None
    total: Decimal | None
    currency: str
    money: Money | None  # None: nothing is known of an invoice


class ContractList(BaseModel):
    counts: dict[str, int]  # per tab, of all contracts
    total: int  # that match; `rows` holds only the first ones
    rows: list[ListRow]


@router.post("/search", response_model=ContractList)
def search_agreements(wanted: ListWanted, request: Request, _who: SignedIn = Depends(READ)):
    """The contract list. It changes nothing; a POST so that a typed name stays out of addresses and logs."""
    with request.app.state.sessions() as db:
        return asdict(listing.listed(db, wanted.tab, wanted.text))


class DealClient(BaseModel):
    client_id: str
    name: str
    name_ar: str | None
    city: str | None
    main_contact: str | None
    stands: Literal["contract", "proposed"]
    number: str
    until: dt.date | None
    follow_up_on: dt.date | None


class DealClients(BaseModel):
    total: int  # `rows` holds only the first ones
    rows: list[DealClient]


@router.get("/clients", response_model=DealClients, dependencies=[Depends(READ_CLIENTS)])
def clients_with_deals(request: Request, _who: SignedIn = Depends(READ)):
    """The clients with a contract or a proposed deal, where the Clients page starts (CON-1c)."""
    with request.app.state.sessions() as db:
        return asdict(listing.clients_with_deals(db))


@router.get("/owners", response_model=OwnerChoices)
def deal_owners(request: Request, who: SignedIn = Depends(WRITE)):
    """Who can be chosen to follow a deal."""
    with request.app.state.sessions() as db:
        return {"me": who.person_id, "people": [{"id": i, "name": name} for i, name in active_staff(db)]}


@router.get("/cover", response_model=CoveredProducts, responses={422: {"model": DealRefused}})
def covered_products(request: Request, client_id: str = Query(pattern=ID), start_date: dt.date = Query(),
                     end_date: dt.date = Query(), _who: SignedIn = Depends(WRITE)):
    """Which of a client's products are covered between two days: those cannot be ticked for a new contract."""
    with request.app.state.sessions() as db:
        try:
            found = deals.covered_for(db, client_id, start_date, end_date)
        except deals.Refused as refused:
            return JSONResponse(status_code=422, content=DealRefused(detail=refused.why).model_dump())
        return {"covered": [vars(clash) for clash in found]}


class ContractLine(BaseModel):
    id: str
    site_id: str
    site_name: str
    product_id: str
    product_name: str
    start_date: dt.date | None
    end_date: dt.date | None
    amount: Decimal | None
    cover: Standing
    grace_from: dt.date | None
    grace_until: dt.date | None


class HistoryEntry(BaseModel):
    on: dt.date
    kind: str
    by: str | None
    note: str | None
    billed_to: str | None


class ContractPage(BaseModel):
    id: str
    number: str
    version: int
    status: str
    client_id: str
    client_name: str
    billed_to_id: str | None
    billed_to_name: str | None
    owner_id: str | None
    owner_name: str | None
    follow_up_on: dt.date | None
    currency: str
    pricing: str
    total: Decimal | None
    start_date: dt.date | None
    end_date: dt.date | None
    cover: Standing
    sla_policy_name: str | None
    closed_reason: str | None
    closed_by_name: str | None
    closed_on: dt.date | None
    lines: list[ContractLine]
    history: list[HistoryEntry]
    money: Money | None
    bills: list[Bill]
    closed_alerts: list[AlertShown]  # reversed payments of an invoice that was unlinked since


@router.get("/{agreement_id}/page", response_model=ContractPage)
def read_page(agreement_id: str, request: Request, _who: SignedIn = Depends(READ)):
    with request.app.state.sessions() as db:
        db.connection(execution_options={"isolation_level": "REPEATABLE READ"})  # one snapshot for all it says
        try:
            if "\0" in agreement_id:
                raise deals.UnknownAgreement
            return asdict(page.contract_page(db, agreement_id))
        except deals.UnknownAgreement:
            raise HTTPException(status_code=404, detail="not found")


@router.get("/{agreement_id}", response_model=Deal)
def read_deal(agreement_id: str, request: Request, _who: SignedIn = Depends(READ)):
    with request.app.state.sessions() as db:
        if "\0" in agreement_id:
            raise HTTPException(status_code=404, detail="not found")
        return _deal(db, agreement_id)


@router.post("", response_model=Deal, responses=ANSWERS)
def add_deal(new: NewDeal, request: Request, who: SignedIn = Depends(WRITE)):
    """The same id again, with the same contents, answers with the deal already saved."""
    agreement_id = str(new.id)
    return _save(request, agreement_id,
                 lambda db: deals.create(db, agreement_id, new.client_id, new.terms(), agreed=new.agreed,
                                         may_add_products=_may_add_products(who)))


@router.put("/{agreement_id}", response_model=Deal, responses=ANSWERS)
def save_deal(agreement_id: str, new: DealChange, request: Request, who: SignedIn = Depends(WRITE)):
    return _save(request, agreement_id, lambda db: deals.change(
        db, agreement_id, new.version, new.terms(), may_add_products=_may_add_products(who)))


@router.put("/{agreement_id}/follow-up", response_model=Deal, responses=ANSWERS)
def save_follow_up(agreement_id: str, new: FollowUp, request: Request, _who: SignedIn = Depends(WRITE)):
    return _save(request, agreement_id, lambda db: deals.follow_up(
        db, agreement_id, new.version, new.owner_id, new.follow_up_on))


@router.post("/{agreement_id}/agree", response_model=Deal, responses=ANSWERS)
def agree_deal(agreement_id: str, seen: SeenVersion, request: Request, _who: SignedIn = Depends(WRITE)):
    return _save(request, agreement_id, lambda db: deals.agree(db, agreement_id, seen.version))


@router.post("/{agreement_id}/back-to-proposed", response_model=Deal, responses=ANSWERS)
def deal_back_to_proposed(agreement_id: str, seen: Reopen, request: Request, _who: SignedIn = Depends(WRITE)):
    return _save(request, agreement_id, lambda db: deals.back_to_proposed(
        db, agreement_id, seen.version, seen.owner_id, seen.follow_up_on))


@router.post("/{agreement_id}/lost", response_model=Deal, responses=ANSWERS)
def lose_deal(agreement_id: str, lost: Lost, request: Request, _who: SignedIn = Depends(WRITE)):
    return _save(request, agreement_id, lambda db: deals.lose(db, agreement_id, lost.version, lost.reason))


@router.get("/{agreement_id}/release", response_model=ReleaseState)
def read_release(agreement_id: str, request: Request, _who: SignedIn = Depends(READ)):
    """What waits for release, and the request about it."""
    with request.app.state.sessions() as db:
        try:
            if "\0" in agreement_id:
                raise deals.UnknownAgreement
            return asdict(releasing.state(db, agreement_id))
        except deals.UnknownAgreement:
            raise HTTPException(status_code=404, detail="not found")


@router.post("/{agreement_id}/release", response_model=Deal, responses=ANSWERS, dependencies=[Depends(READ)])
def release_cover(agreement_id: str, new: Release, request: Request, _who: SignedIn = Depends(RELEASE)):
    return _save(request, agreement_id, lambda db: releasing.release(
        db, agreement_id, new.version, new.reason, new.request_id))


@router.post("/{agreement_id}/release/ask", response_model=Deal, responses=ANSWERS, dependencies=[Depends(READ)])
def ask_release(agreement_id: str, new: AskRelease, request: Request, _who: SignedIn = Depends(WRITE)):
    return _save(request, agreement_id, lambda db: releasing.ask(db, agreement_id, new.version, new.reason))


@router.post("/{agreement_id}/release/keep-waiting", response_model=Deal, responses=ANSWERS, dependencies=[Depends(READ)])
def keep_waiting(agreement_id: str, new: KeepWaiting, request: Request, _who: SignedIn = Depends(RELEASE)):
    return _save(request, agreement_id, lambda db: releasing.keep_waiting(
        db, agreement_id, new.version, new.reason, new.request_id))


@router.get("/{agreement_id}/end", response_model=EndState, dependencies=[Depends(READ)])
def read_end(agreement_id: str, request: Request, _who: SignedIn = Depends(RELEASE)):
    """What can be ended early, and whether the contract can be cancelled."""
    with request.app.state.sessions() as db:
        try:
            if "\0" in agreement_id:
                raise deals.UnknownAgreement
            return asdict(ending_early.state(db, agreement_id))
        except deals.UnknownAgreement:
            raise HTTPException(status_code=404, detail="not found")


@router.post("/{agreement_id}/end", response_model=Deal, responses=ANSWERS, dependencies=[Depends(READ)])
def end_early(agreement_id: str, new: EndEarly, request: Request, _who: SignedIn = Depends(RELEASE)):
    return _save(request, agreement_id, lambda db: ending_early.end_early(
        db, agreement_id, new.version, new.last_day, new.reason, new.line_ids))


@router.post("/{agreement_id}/cancel", response_model=Deal, responses=ANSWERS, dependencies=[Depends(READ)])
def cancel_contract(agreement_id: str, new: CancelContract, request: Request, _who: SignedIn = Depends(RELEASE)):
    return _save(request, agreement_id, lambda db: ending_early.cancel(db, agreement_id, new.version, new.reason))


@router.get("/{agreement_id}/lines/suggestion", response_model=LineSuggestion,
            responses={422: {"model": DealRefused}}, dependencies=[Depends(READ)])
def suggest_line_price(agreement_id: str, request: Request, product_id: str = Query(pattern=ID),
                       site_id: str | None = Query(None, pattern=ID), time_zone: str | None = Query(None, max_length=64),
                       end_date: dt.date | None = Query(None),
                       _who: SignedIn = Depends(WRITE)):
    """The period and the suggested price of a line to add (CON-4). No `site_id`: a site not saved yet, in `time_zone`."""
    with request.app.state.sessions() as db:
        try:
            if "\0" in agreement_id:
                raise deals.UnknownAgreement
            return asdict(adding.suggestion(db, agreement_id, product_id, site_id, time_zone, end_date))
        except deals.UnknownAgreement:
            raise HTTPException(status_code=404, detail="not found")
        except deals.Refused as refused:
            return JSONResponse(status_code=422, content=DealRefused(detail=refused.why).model_dump())


@router.post("/{agreement_id}/lines", response_model=Deal, responses=ANSWERS, dependencies=[Depends(READ)])
def add_lines(agreement_id: str, new: AddLines, request: Request, who: SignedIn = Depends(WRITE)):
    """The same line ids again, with the same contents, answer with the lines already added."""
    lines = [adding.NewLine(str(line.id), line.site_id, line.product_id, Decimal(line.amount), line.starts_on,
                            line.end_date,
                            line.bought, line.distributor_id) for line in new.lines]
    site = new.new_site and adding.NewSite(str(new.new_site.id), new.new_site.name, new.new_site.time_zone)
    return _save(request, agreement_id, lambda db: adding.add_lines(
        db, agreement_id, new.version, lines, new_site=site, may_change_clients=_may_add_products(who)))
