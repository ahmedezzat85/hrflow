"""Asking Finance for an invoice (BIL-1b, BIL-2b) or to link one it has (BIL-3d). **What can be asked for is decided
here.**

- An agreed or active contract. A line is asked for once: not while it is in an open request. The first request is
  the contract's; a later one holds added lines.
- A refused request is answered by "Send again" only (BIL-2b): a new request, linked to it, with the lines and amounts
  as they are now. Its lines are not offered by "Ask for invoice". A refused request of the contract itself also takes
  the lines of the contract's terms that were never asked for (terms changed after the refusal). Lines added later are
  still asked on their own. A refused request is sent again once; what replaces it can be refused and sent again.
- Ending a whole contract (CON-5b) tells Finance about each open request (`billing.cancelled`). Nothing is closed
  here: Finance answers with `billing.state`.
- A line without a price has nothing to invoice. An imported line is asked for only if the spreadsheet said it was not
  invoiced yet: one with an invoice in HRFlow is linked instead (BIL-3d), one settled outside is never offered. That
  holds too when a later import of the same row says so, although the import changes nothing else.
- A line whose cover was ended early keeps its amount and period (CON-5b keeps the total): it is offered, and says so.
- **Linking (BIL-3d).** An imported line whose invoice is in HRFlow is not invoiced again: Finance is asked to link
  it, and the accountant confirms. One request names one invoice number; lines of a contract with the same number go
  together. The number is sent as typed, so a wrong one from the spreadsheet is corrected here: after a refusal the
  line is offered again with what was last sent. Lines of a refused request can be linked too, when they turn out to be
  invoiced already. Linking states no amount where the import had none.
- One request holds at most `MOST_ASKED` lines, as the message allows. The rest go in a later one.
- The request, its lines and the message to HRFlow are saved in one transaction, so it works while HRFlow is down.

The caller commits; a refusal leaves nothing behind.
"""
import datetime as dt
from collections.abc import Collection
from dataclasses import asdict, dataclass, field, replace
from decimal import Decimal

from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session, aliased

from platform_kit import context

from app.clients import api as clients
from app.contracts import changes, deals, events
from app.contracts.models import (Agreement, AgreementLine, BillingRequest, BillingRequestLine, Entitlement,
                                  ImportBatch, ImportRow, PAID_JOB)
from app.contracts.numbering import CAIRO
from app.service import messages
from app.service.people import names_of

BILLABLE = ("agreed", "active")
MOST_SHOWN = 200  # of each of the two groups of the page
MOST_ASKED = 500  # `lines.maxItems` of billing.requested.v1
NOTHING = "nothing to invoice"  # fixed text the screens know
LINK = "existing_invoice"  # the kind of a request to link
MAX_NUMBER = 50  # `existing_invoice_number` of billing.requested.v1
SENT_ALREADY = "already sent again"


class UnknownRequest(Exception):
    """No refused request has this id."""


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
    refused: "list[Refusal]"  # refused requests that wait to be sent again


@dataclass(frozen=True)
class Refusal:
    request_id: str
    by: str | None  # the person of Finance, as its message names them
    on: dt.date
    reason: str | None


@dataclass(frozen=True)
class Payable:
    id: str
    name: str


@dataclass(frozen=True)
class Refused:
    """One refused request, and what "Send again" would send now."""

    refusal: Refusal
    agreement_id: str
    number: str
    client_id: str
    client_name: str
    version: int  # of the contract: sent back with the request
    currency: str
    billed_to_id: str | None  # chosen at first, if still a choice: see `refused`
    payers: list[Payable]
    total: Decimal
    lines: list[Askable]  # empty: nothing waits to be sent (sent already, or the lines are gone)
    later: int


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
    total: Decimal | None  # None: a link to an invoice, whose amounts the import did not give
    request_id: str | None  # None: not asked for yet
    asked_on: dt.date | None
    ended_on: list[dt.date]  # not asked for yet: the days cover of its lines was ended early
    refused: bool = False  # Finance refused `request_id`, and it was not sent again
    # Filled in by payments.py (BIL-3b); these are what a row without an invoice says.
    invoice: str = "none"
    invoice_number: str | None = None
    payment: str = "unpaid"
    open: Decimal | None = None  # with tax, in `open_currency`; None: nothing is waited for that is known
    open_currency: str | None = None
    reversed: bool = False
    cover_started_on: dt.date | None = None  # by this request's payment
    link_number: str | None = None  # an open request to link this invoice


@dataclass(frozen=True)
class ToLink:
    """Lines of one contract that wait for Finance to be asked to link them to one invoice."""

    agreement_id: str
    number: str  # of the contract
    client_id: str
    client_name: str
    billed_to_id: str
    billed_to_name: str
    version: int  # of the contract: sent back with the request
    currency: str
    invoice_number: str | None  # what the import said, or what was last sent
    line_ids: list[str]
    total: Decimal | None  # before tax; None: the import gave no price
    refusal: Refusal | None  # Finance refused to link these


@dataclass(frozen=True)
class Listed:
    total: int  # `rows` holds only the first ones
    rows: list[Row]
    to_link: list[ToLink] = field(default_factory=list)


def _askable(*where):
    """Lines that can be asked for, with their contracts."""
    asked = exists().where(BillingRequestLine.agreement_line_id == AgreementLine.id,
                           BillingRequest.id == BillingRequestLine.request_id, BillingRequest.state == "open")
    settled = exists().where(ImportRow.agreement_line_id == AgreementLine.id, or_(
        ImportRow.settlement.is_not(None),
        ImportRow.result.in_(("created", "waiting", "changed")) & (ImportRow.situation != "not_invoiced")))
    return (select(AgreementLine, Agreement).join(Agreement, Agreement.id == AgreementLine.agreement_id)
            .where(Agreement.status.in_(BILLABLE), Agreement.billed_to_id.is_not(None), AgreementLine.state == "live",
                   AgreementLine.amount > 0, ~asked, ~settled, *where))


def _linkable(*where):
    """Lines that can be asked to be linked to an invoice, with their contracts: an imported line whose invoice is in
    HRFlow, and one whose link Finance refused."""
    asked = exists().where(BillingRequestLine.agreement_line_id == AgreementLine.id,
                           BillingRequest.id == BillingRequestLine.request_id, BillingRequest.state == "open")
    outside = exists().where(ImportRow.agreement_line_id == AgreementLine.id, ImportRow.settlement == "outside")
    imported = exists().where(ImportRow.agreement_line_id == AgreementLine.id, or_(
        ImportRow.settlement == "hrflow_unmatched",
        ImportRow.result.in_(("created", "waiting", "changed")) & (ImportRow.situation == "hrflow_invoice")))
    refused_link = exists().where(BillingRequestLine.agreement_line_id == AgreementLine.id,
                                  BillingRequest.id == BillingRequestLine.request_id,
                                  BillingRequest.state == "refused", BillingRequest.kind == LINK)
    return (select(AgreementLine, Agreement).join(Agreement, Agreement.id == AgreementLine.agreement_id)
            .where(Agreement.status.in_(BILLABLE), Agreement.billed_to_id.is_not(None), AgreementLine.state == "live",
                   ~asked, or_(refused_link, imported & ~outside), *where)
            .order_by(Agreement.number.desc(), AgreementLine.id))


def _to_link(db: Session) -> list[ToLink]:
    found = db.execute(_linkable()).all()
    if not found:
        return []
    line_ids = [line.id for line, _ in found]
    # A line imported twice: the number of the latest import
    imported = dict(db.execute(
        select(ImportRow.agreement_line_id, ImportRow.external_ref)
        .join(ImportBatch, ImportBatch.id == ImportRow.batch_id)
        .where(ImportRow.agreement_line_id.in_(line_ids), ImportRow.settlement == "hrflow_unmatched")
        .order_by(ImportBatch.imported_at, ImportRow.row_number, ImportRow.id)).all())
    refused: dict[str, BillingRequest] = {}  # the latest refused link of each line
    for line_id, request in db.execute(
            select(BillingRequestLine.agreement_line_id, BillingRequest)
            .join(BillingRequest, BillingRequest.id == BillingRequestLine.request_id)
            .where(BillingRequestLine.agreement_line_id.in_(line_ids), BillingRequest.state == "refused",
                   BillingRequest.kind == LINK).order_by(BillingRequest.asked_at, BillingRequest.id)):
        refused[line_id] = request
    groups: dict[tuple, tuple[Agreement, BillingRequest | None, list[AgreementLine]]] = {}
    for line, agreement in found:
        before = refused.get(line.id)
        number = before.existing_invoice_number if before else imported.get(line.id)
        key = (agreement.id, number, before and before.id)
        groups.setdefault(key, (agreement, before, []))[2].append(line)
    shown = list(groups.items())[:MOST_SHOWN]
    names = clients.client_names(db, [who for _, (a, _, _) in shown for who in (a.client_id, a.billed_to_id)])
    return [ToLink(a.id, a.number, a.client_id, names[a.client_id], a.billed_to_id, names[a.billed_to_id], a.version,
                   a.currency, number, [line.id for line in lines[:MOST_ASKED]],
                   _known_total([line.amount for line in lines[:MOST_ASKED]]), before and _refusal(before))
            for (_, number, _), (a, before, lines) in shown]


def linkable_contracts(db: Session, agreement_ids: Collection[str]) -> set[str]:
    """Those of these contracts with a line that waits to be linked to an invoice Finance has."""
    return {agreement.id for _, agreement in db.execute(_linkable(Agreement.id.in_(agreement_ids)))}


def askable_contracts(db: Session, agreement_ids: Collection[str]) -> set[str]:
    """Those of these contracts with a line that waits to be asked for, or to be sent again."""
    return {agreement.id for _, agreement in db.execute(_askable(Agreement.id.in_(agreement_ids)))}


def waiting_to_ask(db: Session) -> tuple[list[tuple[Agreement, list[AgreementLine]]],
                                         list[tuple[Agreement, BillingRequest, list[AgreementLine]]]]:
    """Of every contract: the lines "Ask for invoice" offers, and the refused requests that wait to be sent again."""
    waiting: dict[str, tuple[Agreement, list[AgreementLine]]] = {}
    for line, agreement in db.execute(_askable()):
        waiting.setdefault(agreement.id, (agreement, []))[1].append(line)
    refused_of = _waiting_again(db, list(waiting))
    fresh, again = [], []
    for agreement, lines in waiting.values():
        new, refused_ones = _split(lines, refused_of.get(agreement.id, []))
        if new:
            fresh.append((agreement, new))
        again += [(agreement, request, mine) for request, mine in refused_ones]
    return fresh, again


def _ended(db: Session, line_ids: Collection[str]) -> dict[str, dt.date]:
    """Line id to the last day of its cover, for cover that was ended early."""
    return dict(db.execute(select(Entitlement.agreement_line_id, Entitlement.end_date).where(
        Entitlement.agreement_line_id.in_(line_ids), Entitlement.status != "cancelled",
        Entitlement.ended_early_at.is_not(None))).all())


def _waiting_again(db: Session, agreement_ids: Collection[str]) -> dict[str, list[tuple[BillingRequest, set[str]]]]:
    """Contract id to its refused requests that were not sent again, the oldest first, each with its lines. A refused
    link to an existing invoice is not one of them: it is asked to be linked again (BIL-3d)."""
    later = aliased(BillingRequest)
    rows = db.execute(
        select(BillingRequest, BillingRequestLine.agreement_line_id)
        .join(BillingRequestLine, BillingRequestLine.request_id == BillingRequest.id)
        .where(BillingRequest.agreement_id.in_(agreement_ids), BillingRequest.state == "refused",
               BillingRequest.kind != "existing_invoice", ~exists().where(later.replaces_id == BillingRequest.id))
        .order_by(BillingRequest.asked_at, BillingRequest.id)).all()
    found: dict[str, dict[str, tuple[BillingRequest, set[str]]]] = {}
    for request, line_id in rows:
        found.setdefault(request.agreement_id, {}).setdefault(request.id, (request, set()))[1].add(line_id)
    return {agreement_id: list(requests.values()) for agreement_id, requests in found.items()}


def _split(lines: list[AgreementLine], refused: list[tuple[BillingRequest, set[str]]]
           ) -> tuple[list[AgreementLine], list[tuple[BillingRequest, list[AgreementLine]]]]:
    """The lines that can be asked for, parted: those "Ask for invoice" offers, and those each refused request sends
    again. A refused request with nothing left is left out."""
    owner = {line_id: request.id for request, line_ids in refused for line_id in line_ids}
    of_contract = next((request.id for request, _ in reversed(refused) if request.kind == "contract"), None)
    fresh, again = [], {}
    for line in lines:
        request_id = owner.get(line.id) or (None if line.added_later else of_contract)
        (fresh if request_id is None else again.setdefault(request_id, [])).append(line)
    return fresh, [(request, again[request.id]) for request, _ in refused if request.id in again]


def _parted(db: Session, agreement: Agreement):
    found = [line for line, _ in db.execute(_askable(Agreement.id == agreement.id))]
    return _split(found, _waiting_again(db, [agreement.id]).get(agreement.id, []))


def _lines(db: Session, agreement: Agreement, found: list[AgreementLine] | None = None) -> list[Askable]:
    """The lines "Ask for invoice" offers, or those of `found`, in the order requests take them."""
    if found is None:
        found = _parted(db, agreement)[0]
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


def _known_total(amounts: Collection[Decimal | None]) -> Decimal | None:
    """None when a price is missing: a part of the sum would mislead."""
    return None if not amounts or None in amounts else _total(amounts)


def due(db: Session, agreement_id: str) -> Due:
    agreement = db.get(Agreement, agreement_id)
    if agreement is None:
        raise deals.UnknownAgreement
    fresh, again = _parted(db, agreement)
    every = _lines(db, agreement, fresh)
    lines = every[:MOST_ASKED]
    names = clients.client_names(db, [agreement.billed_to_id])
    return Due(agreement.version, names.get(agreement.billed_to_id or ""), agreement.currency,
               _total([line.amount for line in lines]), lines, len(every) - len(lines),
               [_refusal(request) for request, _ in again])


def _refusal(request: BillingRequest) -> Refusal:
    return Refusal(request.id, request.closed_by_name, request.closed_at.astimezone(CAIRO).date(),
                   request.closed_reason)


def _payers(db: Session, agreement: Agreement, request: BillingRequest, lines: list[AgreementLine]) -> list[Payable]:
    """Who can be billed: the client, who is billed now or was on the refused request, and the distributors these
    products were bought through. Never an archived client."""
    ids = [agreement.client_id, agreement.billed_to_id, request.billed_to_id,
           *sorted(clients.distributors_of(db, [line.client_product_id for line in lines]))]
    ids = list(dict.fromkeys(one for one in ids if one))
    archived, names = clients.archived_ids(db, ids), clients.client_names(db, ids)
    return [Payable(one, names[one]) for one in ids if one not in archived]


def agreement_of(db: Session, request_id: str) -> str:
    return db.scalar(select(BillingRequest.agreement_id).where(BillingRequest.id == request_id))


def _request(db: Session, request_id: str) -> tuple[BillingRequest, Agreement]:
    request = db.get(BillingRequest, request_id)
    if request is None or request.state != "refused":
        raise UnknownRequest
    return request, db.get(Agreement, request.agreement_id)


def refused(db: Session, request_id: str) -> Refused:
    """What Finance refused, and what can be sent again now."""
    request, agreement = _request(db, request_id)
    found = next((lines for one, lines in _parted(db, agreement)[1] if one.id == request.id), [])
    every = _lines(db, agreement, found)
    lines = every[:MOST_ASKED]
    payers = _payers(db, agreement, request, found)
    names = clients.client_names(db, [agreement.client_id])
    # A request that was itself sent again keeps the payer chosen then; the first one follows the contract.
    usual = request.billed_to_id if request.replaces_id else agreement.billed_to_id
    chosen = usual if any(one.id == usual for one in payers) else None
    return Refused(_refusal(request), agreement.id, agreement.number, agreement.client_id, names[agreement.client_id],
                   agreement.version, agreement.currency, chosen, payers,
                   _total([line.amount for line in lines]), lines, len(every) - len(lines))


def _date(day: dt.date) -> str:
    return f"{day.day} {day:%b %Y}"


def _description(line: Askable, client_name: str, kind: str) -> str:
    """Product, client, site and period, as the invoice line says it. Long names are cut, never the period."""
    period = ""
    if line.start_date and line.end_date:
        period = f", {_date(line.start_date)} to {_date(line.end_date)}"
    what = "support work" if kind == PAID_JOB else "support"
    return f"{line.product_name} {what}, {client_name}, {line.site_name}"[:255 - len(period)] + period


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
                   "amount": None if line.amount is None else f"{line.amount:.2f}"} for line, description in rows],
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
        BillingRequest.agreement_id == agreement_id, BillingRequest.state != "withdrawn",
        BillingRequest.kind != LINK).limit(1))  # a link to an old invoice is not the contract's first request
    request = BillingRequest(
        id=request_id, agreement_id=agreement.id,
        kind="added_lines" if earlier or all(line.added_later for line in lines) else "contract",
        billed_to_id=agreement.billed_to_id, currency=agreement.currency, asked_by=person_id,
        asked_at=dt.datetime.now(dt.timezone.utc))
    _save(db, request, agreement, lines, asked_by_name)
    return request


def send_again(db: Session, request_id: str, replaced_id: str, version: int, billed_to_id: str, note: str | None,
               asked_by_name: str) -> BillingRequest:
    """A new request in place of a refused one, with what `refused` shows. Who is billed may be changed for this
    request only: the contract's terms are not touched. The browser makes the id, so a second press finds the first
    one."""
    agreement_id = db.scalar(select(BillingRequest.agreement_id).where(BillingRequest.id == replaced_id,
                                                                       BillingRequest.state == "refused"))
    if agreement_id is None:
        raise UnknownRequest
    client_id = db.scalar(select(Agreement.client_id).where(Agreement.id == agreement_id))
    deals.lock_clients(db, client_id, billed_to_id)
    note = (note or "").strip() or None
    person_id = context.current_actor().person_id
    saved = db.get(BillingRequest, request_id)
    if saved is not None:
        if (saved.replaces_id, saved.asked_by, saved.billed_to_id, saved.note) != (
                replaced_id, person_id, billed_to_id, note):
            raise deals.SavedOtherwise
        return saved
    agreement = changes.touch_agreement(db, agreement_id, version)
    if agreement.status not in BILLABLE:
        raise deals.Refused("wrong status")
    before = db.get(BillingRequest, replaced_id)
    if db.scalar(select(BillingRequest.id).where(BillingRequest.replaces_id == replaced_id)) is not None:
        raise deals.Refused(SENT_ALREADY)
    found = next((lines for one, lines in _parted(db, agreement)[1] if one.id == replaced_id), [])
    lines = _lines(db, agreement, found)[:MOST_ASKED]
    if not lines:
        raise deals.Refused(NOTHING)
    if billed_to_id not in {one.id for one in _payers(db, agreement, before, found)}:
        raise deals.Refused("payer cannot be chosen")
    request = BillingRequest(
        id=request_id, agreement_id=agreement.id, kind=before.kind, billed_to_id=billed_to_id,
        currency=agreement.currency, note=note, replaces_id=replaced_id, asked_by=person_id,
        asked_at=dt.datetime.now(dt.timezone.utc))
    _save(db, request, agreement, lines, asked_by_name)
    return request


@dataclass(frozen=True)
class Link:
    """One request to link, as the officer sends it."""

    request_id: str  # made by the browser, so a second press finds the first one
    invoice_number: str
    line_ids: list[str]


def ask_link(db: Session, agreement_id: str, version: int, links: list[Link], asked_by_name: str) -> None:
    """Asks Finance to link lines of one contract to invoices it has, one request for each."""
    found = db.execute(select(Agreement.client_id, Agreement.billed_to_id)
                       .where(Agreement.id == agreement_id)).first()
    if found is None:
        raise deals.UnknownAgreement
    deals.lock_clients(db, *found)
    person_id = context.current_actor().person_id
    # The same request twice in one call is one request; two different ones under one id are refused
    by_id: dict[str, Link] = {}
    for one in links:
        if by_id.setdefault(one.request_id, one) != one:
            raise deals.SavedOtherwise
    links = list(by_id.values())
    saved = [db.get(BillingRequest, one.request_id) for one in links]
    if any(saved):  # before the version: the first press moved the contract on
        if not all(one is not None and (one.agreement_id, one.asked_by, one.existing_invoice_number)
                   == (agreement_id, person_id, link.invoice_number.strip()) for one, link in zip(saved, links)):
            raise deals.SavedOtherwise
        return
    agreement = changes.touch_agreement(db, agreement_id, version)
    if agreement.status not in BILLABLE:
        raise deals.Refused("wrong status")
    # Lines that wait to be linked, and lines of a refused request that turn out to be invoiced already
    may = {line.id: line for line, _ in db.execute(_linkable(Agreement.id == agreement_id))}
    again = _parted(db, agreement)[1]
    may |= {line.id: line for _, lines in again for line in lines}
    waiting_again = [request.id for request, _ in again]
    taken: set[str] = set()
    replaced: set[str] = set()
    for link in links:
        number = link.invoice_number.strip()
        ids = set(link.line_ids)
        if not number or len(number) > MAX_NUMBER:
            raise deals.Refused("invoice number is needed")
        if not ids or len(ids) > MOST_ASKED or ids & taken or not ids <= may.keys():
            raise deals.Refused(NOTHING)
        taken |= ids
        held = db.scalars(
            select(BillingRequest.id).join(BillingRequestLine, BillingRequestLine.request_id == BillingRequest.id)
            .where(BillingRequestLine.agreement_line_id.in_(ids), BillingRequest.state == "refused")
            .order_by(BillingRequest.asked_at.desc(), BillingRequest.id)).all()
        later = set(db.scalars(select(BillingRequest.replaces_id).where(BillingRequest.replaces_id.in_(held))))
        replaces = next((one for one in held if one not in later | replaced
                         and (one in waiting_again or db.get(BillingRequest, one).kind == LINK)), None)
        replaced.add(replaces)
        request = BillingRequest(
            id=link.request_id, agreement_id=agreement.id, kind=LINK, billed_to_id=agreement.billed_to_id,
            currency=agreement.currency, existing_invoice_number=number, replaces_id=replaces, asked_by=person_id,
            asked_at=dt.datetime.now(dt.timezone.utc))
        _save(db, request, agreement, _lines(db, agreement, [may[one] for one in ids]), asked_by_name)


def tell_cancelled(db: Session, agreement: Agreement, reason: str, by_name: str = "") -> None:
    """The whole contract was ended or cancelled: Finance is told of each request that is still out, once. The request
    stays open until Finance answers. The caller holds the contract's lock and commits."""
    person_id = context.current_actor().person_id
    out = db.scalars(select(BillingRequest).where(
        BillingRequest.agreement_id == agreement.id, BillingRequest.state == "open",
        BillingRequest.cancel_asked_at.is_(None)).order_by(BillingRequest.asked_at, BillingRequest.id)
        .with_for_update().execution_options(populate_existing=True)).all()
    if not out:
        return
    name = names_of(db, [person_id]).get(person_id, by_name)[:255]
    for request in out:
        request.cancel_asked_by, request.cancel_reason = person_id, reason[:2000]
        request.cancel_asked_at = dt.datetime.now(dt.timezone.utc)
        db.flush()  # moves the request to its next version, which the message carries
        events.record(db, "billing_cancel_asked", client_id=agreement.client_id, agreement_id=agreement.id,
                      detail={"number": agreement.number, "request_id": request.id})
        messages.send(db, type="billing.cancelled", schema_version=1, record_id=request.id,
                      record_version=request.version,
                      payload={"reason": reason[:2000], "cancelled_by": {"id": person_id, "name": name}})


def _save(db: Session, request: BillingRequest, agreement: Agreement, lines: list[Askable],
          asked_by_name: str) -> None:
    """The request, its lines, the history and the message to HRFlow, in the caller's transaction."""
    person_id = request.asked_by
    db.add(request)
    db.flush()
    names = clients.client_names(db, [agreement.client_id, request.billed_to_id])
    client_name = names[agreement.client_id]
    if agreement.kind == PAID_JOB:  # work on one ticket has no period
        lines = [replace(line, start_date=None, end_date=None) for line in lines]
    rows = [(line, _description(line, client_name, agreement.kind)) for line in lines]
    db.add_all(BillingRequestLine(
        request_id=request.id, agreement_line_id=line.line_id, product_id=line.product_id, site_id=line.site_id,
        description=description, period_start=line.start_date, period_end=line.end_date, amount=line.amount)
        for line, description in rows)
    db.flush()
    linking = request.kind == LINK
    events.record(db, "billing_link_asked" if linking else "billing_asked", client_id=agreement.client_id,
                  agreement_id=agreement.id, detail={
        "number": agreement.number, "request_id": request.id, "kind": request.kind, "currency": request.currency,
        "total": _known_total([line.amount for line in lines]), "billed_to_id": request.billed_to_id,
        "billed_to_name": names[request.billed_to_id], "client_name": client_name,
        **({"invoice_number": request.existing_invoice_number} if linking else {}),
        **({"replaces": request.replaces_id, "note": request.note,
            "other_payer": request.billed_to_id != agreement.billed_to_id} if request.replaces_id else {}),
        "lines": [{"line_id": line.line_id, "site_name": line.site_name, "product_name": line.product_name,
                   "amount": line.amount} for line in lines]})
    messages.send(db, type="billing.requested", schema_version=1, record_id=request.id,
                  record_version=request.version, payload=_payload(
                      request, agreement, client_name, clients.payer(db, request.billed_to_id), rows,
                      {"id": person_id, "name": names_of(db, [person_id]).get(person_id, asked_by_name)[:255]}))


def listed(db: Session, only: Collection[str] | None = None) -> Listed:
    """Refused requests first, the newest refusal first; then contracts not asked for, the newest number first; then
    the open requests, the newest first. Each group is cut on its own, so that none hides another. `only`: just the
    open requests with these ids."""
    fresh, again = waiting_to_ask(db) if only is None else ([], [])
    to_ask = sorted(fresh, key=lambda one: one[0].number, reverse=True)[:MOST_SHOWN]
    shown = sorted(again, key=lambda one: (one[1].closed_at, one[1].id), reverse=True)[:MOST_SHOWN]
    is_open = BillingRequest.state == "open"
    if only is not None:
        is_open &= BillingRequest.id.in_(only)
    sent = db.execute(
        select(BillingRequest, Agreement).join(Agreement, Agreement.id == BillingRequest.agreement_id)
        .where(is_open).order_by(BillingRequest.asked_at.desc(), BillingRequest.id).limit(MOST_SHOWN)).all()
    to_link = _to_link(db) if only is None else []
    total = len(again) + len(fresh) + db.scalar(select(func.count()).select_from(BillingRequest).where(is_open))
    ended = _ended(db, [line.id for _, lines in to_ask for line in lines])
    asked: dict[str, list[Decimal | None]] = {}
    for request_id, amount in db.execute(select(BillingRequestLine.request_id, BillingRequestLine.amount).where(
            BillingRequestLine.request_id.in_([request.id for request, _ in sent]))):
        asked.setdefault(request_id, []).append(amount)
    found = [(agreement, request, request.billed_to_id, agreement.currency, [line.amount for line in lines], [], True)
             for agreement, request, lines in shown]
    found += [(agreement, None, agreement.billed_to_id, agreement.currency, [line.amount for line in lines],
               sorted({ended[line.id] for line in lines if line.id in ended}), False) for agreement, lines in to_ask]
    found += [(agreement, request, request.billed_to_id, request.currency,
               asked.get(request.id, []), [], False) for request, agreement in sent]
    names = clients.client_names(db, [who for agreement, _, payer, *_ in found for who in (agreement.client_id, payer)])
    return Listed(total, [Row(
        agreement.id, agreement.number, agreement.client_id, names[agreement.client_id], payer, names[payer], currency,
        _known_total(amounts) if request and request.kind == LINK else _total([a for a in amounts if a is not None]),
        request and request.id,
        None if request is None or was_refused else request.asked_at.astimezone(CAIRO).date(), days, was_refused,
        link_number=None if request is None or was_refused else request.existing_invoice_number)
        for agreement, request, payer, currency, amounts, days, was_refused in found], to_link)
