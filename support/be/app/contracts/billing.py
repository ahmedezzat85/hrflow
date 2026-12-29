"""Asking Finance for an invoice (BIL-1b). **What can be asked for is decided here.**

- An agreed or active contract. A line is asked for once: not while it is in a request that is open or was refused
  (a refused one is sent again by BIL-2b). The first request is the contract's; a later one holds added lines.
- A line without a price has nothing to invoice. An imported line is asked for only if the spreadsheet said it was not
  invoiced yet: one with an invoice in HRFlow is linked instead (BIL-3d), one settled outside is never offered. That
  holds too when a later import of the same row says so, although the import changes nothing else.
- A line whose cover was ended early keeps its amount and period (CON-5b keeps the total): it is offered, and says so.
- One request holds at most `MOST_ASKED` lines, as the message allows. The rest go in a later one.
- The request, its lines and the message to HRFlow are saved in one transaction, so it works while HRFlow is down.

The caller commits; a refusal leaves nothing behind.
"""
import datetime as dt
from collections.abc import Collection
from dataclasses import asdict, dataclass
from decimal import Decimal

from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session

from platform_kit import context

from app.clients import api as clients
from app.contracts import changes, deals, events
from app.contracts.models import (Agreement, AgreementLine, BillingRequest, BillingRequestLine, Entitlement,
                                  ImportRow)
from app.contracts.numbering import CAIRO
from app.service import messages
from app.service.people import names_of

BILLABLE = ("agreed", "active")
MOST_SHOWN = 200  # of each of the two groups of the page
MOST_ASKED = 500  # `lines.maxItems` of billing.requested.v1
NOTHING = "nothing to invoice"  # fixed text the screens know


@dataclass(frozen=True)
class Askable:
    line_id: str
    site_id: str  # where it counts now
    site_name: str
    product_id: str
    product_name: str
    start_date: dt.date | None
    end_date: dt.date | None
    amount: Decimal
    added_later: bool
    ended_on: dt.date | None  # the cover was ended early, and this was its last day


@dataclass(frozen=True)
class Due:
    """What can be asked for on one contract now."""

    version: int  # of the contract: sent back with the request
    billed_to_name: str | None
    currency: str
    total: Decimal
    lines: list[Askable]  # what one request takes; empty: nothing to ask for
    later: int  # lines left for a later request


@dataclass(frozen=True)
class Row:
    """One line of the Billing requests page: a request sent, or a contract that can be asked for."""

    agreement_id: str
    number: str
    client_id: str
    client_name: str
    billed_to_id: str
    billed_to_name: str
    currency: str
    total: Decimal
    request_id: str | None  # None: not asked for yet
    asked_on: dt.date | None
    ended_on: list[dt.date]  # not asked for yet: the days cover of its lines was ended early


@dataclass(frozen=True)
class Listed:
    total: int  # `rows` holds only the first ones
    rows: list[Row]


def _askable(*where):
    """Lines that can be asked for, with their contracts."""
    asked = exists().where(BillingRequestLine.agreement_line_id == AgreementLine.id,
                           BillingRequest.id == BillingRequestLine.request_id, BillingRequest.state != "withdrawn")
    settled = exists().where(ImportRow.agreement_line_id == AgreementLine.id, or_(
        ImportRow.settlement.is_not(None),
        ImportRow.result.in_(("created", "waiting", "changed")) & (ImportRow.situation != "not_invoiced")))
    return (select(AgreementLine, Agreement).join(Agreement, Agreement.id == AgreementLine.agreement_id)
            .where(Agreement.status.in_(BILLABLE), Agreement.billed_to_id.is_not(None), AgreementLine.state == "live",
                   AgreementLine.amount > 0, ~asked, ~settled, *where))


def _ended(db: Session, line_ids: Collection[str]) -> dict[str, dt.date]:
    """Line id to the last day of its cover, for cover that was ended early."""
    return dict(db.execute(select(Entitlement.agreement_line_id, Entitlement.end_date).where(
        Entitlement.agreement_line_id.in_(line_ids), Entitlement.status != "cancelled",
        Entitlement.ended_early_at.is_not(None))).all())


def _lines(db: Session, agreement: Agreement) -> list[Askable]:
    """Every line that can be asked for, in the order requests take them."""
    found = [line for line, _ in db.execute(_askable(Agreement.id == agreement.id))]
    ended = _ended(db, [line.id for line in found])
    booked = {line.client_product_id for line in found}
    places, counting = clients.places(db, booked), clients.cover_lines(db, booked)
    site_names = clients.site_names(db, {one.counts_at for one in counting.values()})
    lines = []
    for line in found:
        place, site_id = places[line.client_product_id], counting[line.client_product_id].counts_at
        lines.append(Askable(line.id, site_id, site_names[site_id], place.product_id, place.product_name,
                             line.start_date or agreement.start_date, line.end_date or agreement.end_date,
                             line.amount, line.added_later, ended.get(line.id)))
    return sorted(lines, key=lambda one: (one.site_name, one.product_name, one.line_id))


def _total(amounts: Collection[Decimal]) -> Decimal:
    return sum(amounts, Decimal("0.00"))


def due(db: Session, agreement_id: str) -> Due:
    agreement = db.get(Agreement, agreement_id)
    if agreement is None:
        raise deals.UnknownAgreement
    every = _lines(db, agreement)
    lines = every[:MOST_ASKED]
    names = clients.client_names(db, [agreement.billed_to_id])
    return Due(agreement.version, names.get(agreement.billed_to_id or ""), agreement.currency,
               _total([line.amount for line in lines]), lines, len(every) - len(lines))


def _date(day: dt.date) -> str:
    return f"{day.day} {day:%b %Y}"


def _description(line: Askable, client_name: str) -> str:
    """Product, client, site and period, as the invoice line says it. Long names are cut, never the period."""
    period = ""
    if line.start_date and line.end_date:
        period = f", {_date(line.start_date)} to {_date(line.end_date)}"
    return f"{line.product_name} support, {client_name}, {line.site_name}"[:255 - len(period)] + period


def _payload(request: BillingRequest, agreement: Agreement, client_name: str, payer: clients.Payer,
             rows: list[tuple[Askable, str]], asked_by: dict) -> dict:
    return {
        "kind": request.kind, "agreement_id": agreement.id, "agreement_number": agreement.number,
        "client_name": client_name, "currency": request.currency,
        "payer": asdict(payer) | {"merged_ids": list(payer.merged_ids)},
        "lines": [{"agreement_line_id": line.line_id, "product_id": line.product_id, "product_name": line.product_name,
                   "site_name": line.site_name, "description": description,
                   "period_start": line.start_date and line.start_date.isoformat(),
                   "period_end": line.end_date and line.end_date.isoformat(),
                   "amount": f"{line.amount:.2f}"} for line, description in rows],
        "asked_by": asked_by, "asked_at": request.asked_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "note": request.note, "replaces": request.replaces_id,
        "existing_invoice_number": request.existing_invoice_number,
    }


def ask(db: Session, request_id: str, agreement_id: str, version: int, asked_by_name: str) -> BillingRequest:
    """Asks for the lines that `due` shows. The browser makes the id, so a second press finds the first one."""
    found = db.execute(select(Agreement.client_id, Agreement.billed_to_id)
                       .where(Agreement.id == agreement_id)).first()
    if found is None:
        raise deals.UnknownAgreement
    deals.lock_clients(db, *found)
    person_id = context.current_actor().person_id
    saved = db.get(BillingRequest, request_id)
    if saved is not None:  # before the version: the first press moved the contract on
        if (saved.agreement_id, saved.asked_by) != (agreement_id, person_id):
            raise deals.SavedOtherwise
        return saved
    agreement = changes.touch_agreement(db, agreement_id, version)
    if agreement.status not in BILLABLE:
        raise deals.Refused("wrong status")
    lines = _lines(db, agreement)[:MOST_ASKED]
    if not lines:
        raise deals.Refused(NOTHING)
    earlier = db.scalar(select(BillingRequest.id).where(
        BillingRequest.agreement_id == agreement_id, BillingRequest.state != "withdrawn").limit(1))
    request = BillingRequest(
        id=request_id, agreement_id=agreement.id,
        kind="added_lines" if earlier or all(line.added_later for line in lines) else "contract",
        billed_to_id=agreement.billed_to_id, currency=agreement.currency, asked_by=person_id,
        asked_at=dt.datetime.now(dt.timezone.utc))
    db.add(request)
    db.flush()
    names = clients.client_names(db, [agreement.client_id, agreement.billed_to_id])
    client_name = names[agreement.client_id]
    rows = [(line, _description(line, client_name)) for line in lines]
    db.add_all(BillingRequestLine(
        request_id=request.id, agreement_line_id=line.line_id, product_id=line.product_id, site_id=line.site_id,
        description=description, period_start=line.start_date, period_end=line.end_date, amount=line.amount)
        for line, description in rows)
    db.flush()
    events.record(db, "billing_asked", client_id=agreement.client_id, agreement_id=agreement.id, detail={
        "number": agreement.number, "request_id": request.id, "kind": request.kind, "currency": request.currency,
        "total": _total([line.amount for line in lines]), "billed_to_id": request.billed_to_id,
        "billed_to_name": names[agreement.billed_to_id], "client_name": client_name,
        "lines": [{"line_id": line.line_id, "site_name": line.site_name, "product_name": line.product_name,
                   "amount": line.amount} for line in lines]})
    messages.send(db, type="billing.requested", schema_version=1, record_id=request.id,
                  record_version=request.version, payload=_payload(
                      request, agreement, client_name, clients.payer(db, request.billed_to_id), rows,
                      {"id": person_id, "name": names_of(db, [person_id]).get(person_id, asked_by_name)[:255]}))
    return request


def listed(db: Session) -> Listed:
    """Contracts not asked for first, the newest number first; then the open requests, the newest first. Each group is
    cut on its own, so that neither hides the other."""
    waiting: dict[str, tuple[Agreement, list[AgreementLine]]] = {}
    for line, agreement in db.execute(_askable()):
        waiting.setdefault(agreement.id, (agreement, []))[1].append(line)
    to_ask = sorted(waiting.values(), key=lambda one: one[0].number, reverse=True)[:MOST_SHOWN]
    is_open = BillingRequest.state == "open"
    sent = db.execute(
        select(BillingRequest, Agreement).join(Agreement, Agreement.id == BillingRequest.agreement_id)
        .where(is_open).order_by(BillingRequest.asked_at.desc(), BillingRequest.id).limit(MOST_SHOWN)).all()
    total = len(waiting) + db.scalar(select(func.count()).select_from(BillingRequest).where(is_open))
    ended = _ended(db, [line.id for _, lines in to_ask for line in lines])
    asked: dict[str, list[Decimal]] = {}
    for request_id, amount in db.execute(select(BillingRequestLine.request_id, BillingRequestLine.amount).where(
            BillingRequestLine.request_id.in_([request.id for request, _ in sent]))):
        asked.setdefault(request_id, []).append(amount)
    found = [(agreement, None, agreement.billed_to_id, agreement.currency, [line.amount for line in lines],
              sorted({ended[line.id] for line in lines if line.id in ended})) for agreement, lines in to_ask]
    found += [(agreement, request, request.billed_to_id, request.currency,
               [a for a in asked.get(request.id, ()) if a is not None], []) for request, agreement in sent]
    names = clients.client_names(db, [who for agreement, _, payer, *_ in found for who in (agreement.client_id, payer)])
    return Listed(total, [Row(
        agreement.id, agreement.number, agreement.client_id, names[agreement.client_id], payer, names[payer], currency,
        _total(amounts), request and request.id, request and request.asked_at.astimezone(CAIRO).date(), days)
        for agreement, request, payer, currency, amounts, days in found])
