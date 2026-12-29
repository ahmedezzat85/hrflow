"""Deals and their rules (CON-1b): saving a deal or contract and moving it along.

| From | To | Rule |
|---|---|---|
| new | proposed | a client is enough; owner and follow-up date are asked for |
| proposed | agreed | lines, price, dates and "billed to"; one waiting cover per line |
| proposed | lost | with a reason; final |
| agreed | proposed | for corrections, while no cover has started and no invoice is asked; the waiting cover is cancelled |

Active and cancelled are reached elsewhere (CON-5a, CON-5b, billing). Lines and prices change only while proposed.

Every function takes the clients' locks first (in the order of their ids), then the contract's, and only then changes
anything. The caller commits; a refusal leaves nothing behind.
"""
import datetime as dt
from dataclasses import dataclass, replace
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from platform_kit import context

from app.clients import api as clients
from app.contracts import changes, events, numbering, prices
from app.contracts.models import (STANDING_KINDS, Agreement, AgreementLine, BillingRequest, Entitlement, Event,
                                  ImportRow, ManagerRequest)
from app.contracts.money import CURRENCIES
from app.service.people import is_active_staff


class Refused(Exception):
    """A rule is broken. `why` is a fixed text the screens know; `missing` and `clashes` say more."""

    def __init__(self, why: str, missing: tuple[str, ...] = (), clashes: tuple["Clash", ...] = ()):
        super().__init__(why)
        self.why, self.missing, self.clashes = why, missing, clashes


class UnknownAgreement(Exception):
    pass


class MayNotAddProducts(Exception):
    """The deal names a product the client does not have, and this person may not change clients."""


class SavedOtherwise(Exception):
    """The id is taken by a contract with other contents: not a second press of the same save."""


@dataclass(frozen=True)
class Line:
    site_id: str
    product_id: str
    amount: Decimal | None = None
    bought: str = "not_set"  # with `distributor_id`: how it was bought, for a product the client does not have yet
    distributor_id: str | None = None
    start_date: dt.date | None = None  # a renewed line: the day after what it renews; never typed
    renews_entitlement_id: str | None = None
    had: tuple[str | None, int | None] | None = None  # (id, version) of the client's line as read; see `create`


@dataclass(frozen=True)
class Terms:
    """Everything of a deal that the person types."""

    owner_id: str | None
    follow_up_on: dt.date | None
    billed_to_id: str | None
    currency: str
    pricing: str  # "total" or "per_line"
    total: Decimal | None  # only with "total"
    start_date: dt.date | None
    end_date: dt.date | None
    lines: tuple[Line, ...]


@dataclass(frozen=True)
class Clash:
    """Cover that already stands where a line of this contract would."""

    site_id: str
    product_id: str
    kind: str
    agreement_id: str | None  # None: cover without a contract
    number: str | None
    start_date: dt.date
    end_date: dt.date | None


def _priced(terms: Terms) -> tuple[Decimal | None, list[Decimal | None]]:
    """The total and the amount of each line, checked. One total is split unless the person gave the whole split."""
    if terms.currency not in CURRENCIES:
        raise Refused("unknown currency")
    given = [line.amount for line in terms.lines]
    try:
        amounts = [None if a is None else prices.amount(a) for a in given]
        if terms.pricing == "per_line":
            if terms.total is not None:
                raise Refused("total not with line prices")
            if not amounts or None in amounts:
                return None, amounts
            return prices.amount(sum(amounts, Decimal(0))), amounts
        if terms.pricing != "total":
            raise Refused("unknown way of pricing")
        if terms.total is None:
            if any(a is not None for a in amounts):
                raise Refused("split without a total")
            return None, amounts
        total = prices.amount(terms.total)
        if not amounts:
            return total, []
        if all(a is None for a in amounts):
            return total, prices.split_total(total, len(amounts))
        if None in amounts:
            raise Refused("split is incomplete")
        return total, prices.check_split(total, amounts)
    except prices.PriceError:
        raise Refused("amounts do not fit") from None


def _check(terms: Terms, proposed: bool) -> None:
    if terms.start_date and terms.end_date and terms.end_date < terms.start_date:
        raise Refused("end before start")
    if terms.end_date and any(line.start_date and line.start_date > terms.end_date for line in terms.lines):
        raise Refused("end before start")
    if len({(line.site_id, line.product_id) for line in terms.lines}) != len(terms.lines):
        raise Refused("product twice")
    if proposed and (terms.owner_id is None or terms.follow_up_on is None):
        raise Refused("owner and follow-up are needed")


def _check_owner(db: Session, owner_id: str | None, before: str | None = None) -> None:
    """Someone who has left stays the owner of their deals, but cannot be chosen anew."""
    if owner_id is not None and owner_id != before and not is_active_staff(db, owner_id):
        raise Refused("owner cannot be chosen")


def lock_clients(db: Session, client_id: str, billed_to_id: str | None) -> None:
    for locked in sorted({client_id, billed_to_id or client_id}):
        try:
            clients.lock_client(db, locked)
        except (clients.UnknownClient, clients.RecordChanged):
            if locked == client_id:
                raise
            raise Refused("payer cannot be chosen") from None


def _live_lines(db: Session, agreement_id: str) -> list[AgreementLine]:
    return list(db.scalars(select(AgreementLine).where(
        AgreementLine.agreement_id == agreement_id, AgreementLine.state == "live")))


def lines_of(db: Session, agreement_id: str) -> list[tuple[AgreementLine, clients.Place]]:
    """The live lines, each with its site and product."""
    live = _live_lines(db, agreement_id)
    found = clients.places(db, [line.client_product_id for line in live])
    return sorted(((line, found[line.client_product_id]) for line in live),
                  key=lambda pair: (pair[1].site_id, pair[1].product_id))


def _set_lines(db: Session, agreement: Agreement, terms: Terms, amounts: list[Decimal | None],
               may_add_products: bool) -> dict[tuple[str, str], dict]:
    """A line is known by its site and product: one already on the deal keeps its product line at the client, also when
    that site has since been joined into another one. What is no longer named is kept as removed.

    Returns, by site and product, how each product this save added to the client was bought."""
    old = {(place.site_id, place.product_id): line for line, place in lines_of(db, agreement.id)}
    had = set(clients.lines_in_use(db, agreement.client_id))
    added = {}
    for typed, amount in zip(terms.lines, amounts):
        line = old.pop((typed.site_id, typed.product_id), None)
        if line is None:
            product_line = clients.line_for(db, agreement.client_id, typed.site_id, typed.product_id,
                                            bought=typed.bought, distributor_id=typed.distributor_id,
                                            may_add=may_add_products)
            if product_line is None:
                raise MayNotAddProducts
            if product_line not in had:
                added[typed.site_id, typed.product_id] = purchase(typed)
            db.add(AgreementLine(agreement_id=agreement.id, client_product_id=product_line, amount=amount,
                                 start_date=typed.start_date, renews_entitlement_id=typed.renews_entitlement_id,
                                 created_by=context.current_actor().person_id))
        else:
            line.amount = amount
    for line in old.values():
        line.state = "removed"
    db.flush()
    return added


def purchase(line: Line) -> dict:
    """How a product was bought, as it is stored: a distributor counts only when bought through one."""
    return {"bought": line.bought,
            "distributor_id": (line.distributor_id or None) if line.bought == "distributor" else None}


def _fill(agreement: Agreement, terms: Terms, total: Decimal | None) -> None:
    for name in ("owner_id", "follow_up_on", "billed_to_id", "currency", "pricing", "start_date", "end_date"):
        setattr(agreement, name, getattr(terms, name))
    agreement.total = total
    agreement.updated_at = dt.datetime.now(dt.timezone.utc)


def record_event(db: Session, kind: str, agreement: Agreement, note: str | None = None,
                 cover: list[Entitlement] | None = None, added: dict[tuple[str, str], dict] | None = None,
                 request: dict | None = None) -> None:
    """The facts of the contract as they are now, names included, for its history. `cover`: the rows this step made or
    cancelled. `added`: see `_set_lines`. `request`: what was sent, where a second press is known by it (CON-4)."""
    held = {row.agreement_line_id: row.id for row in cover or ()}
    lines = [{"line_id": line.id, "entitlement_id": held.get(line.id), "site_id": place.site_id,
              "site_name": place.site_name, "product_id": place.product_id, "product_name": place.product_name,
              "amount": line.amount}
             # A line with days of its own (added later, imported) says them; the others have the contract's.
             | ({"start_date": line.start_date, "end_date": line.end_date or agreement.end_date}
                if line.start_date else {})
             | ({"renews_entitlement_id": line.renews_entitlement_id} if line.renews_entitlement_id else {})
             for line, place in lines_of(db, agreement.id)]
    names = clients.client_names(db, [agreement.client_id, agreement.billed_to_id])
    facts = {name: getattr(agreement, name) for name in
             ("number", "status", "currency", "pricing", "total", "start_date", "end_date", "billed_to_id", "owner_id",
              "follow_up_on")}
    bought = [{"site_id": site_id, "product_id": product_id} | how
              for (site_id, product_id), how in (added or {}).items()]
    events.record(db, kind, note=note, client_id=agreement.client_id, agreement_id=agreement.id,
                  detail=facts | ({"added": bought} if bought else {}) |
                  ({"request": request} if request else {}) |
                  {"lines": lines, "client_name": names[agreement.client_id],
                                   "billed_to_name": names.get(agreement.billed_to_id)})


def _bought_as_before(db: Session, agreement_id: str, terms: Terms) -> bool:
    """Whether the products the first save added to the client are sent as bought the same way. For a product the client
    already had, what is sent about buying counts for nothing."""
    first = db.scalar(select(Event.detail).where(Event.agreement_id == agreement_id).order_by(Event.at).limit(1))
    added = {(row["site_id"], row["product_id"]): {"bought": row["bought"], "distributor_id": row["distributor_id"]}
             for row in first.get("added", ())}
    return all(added.get((line.site_id, line.product_id)) in (None, purchase(line)) for line in terms.lines)


def _same(db: Session, agreement: Agreement, client_id: str, terms: Terms, agreed: bool) -> bool:
    total, amounts = _priced(terms)
    typed = {(line.site_id, line.product_id): amount for line, amount in zip(terms.lines, amounts)}
    stored = {(place.site_id, place.product_id): line.amount for line, place in lines_of(db, agreement.id)}
    return (agreement.client_id, agreement.status, agreement.total, stored) == (
        client_id, "agreed" if agreed else "proposed", total, typed) and _bought_as_before(db, agreement.id, terms) and all(
        getattr(agreement, name) == getattr(terms, name) for name in
        ("owner_id", "follow_up_on", "billed_to_id", "currency", "pricing", "start_date", "end_date"))


def create(db: Session, agreement_id: str, client_id: str, terms: Terms, *, agreed: bool = False,
           may_add_products: bool = True, request: dict | None = None) -> Agreement:
    """A new deal, or with `agreed` a contract agreed at once. The browser makes the id, so a second press of Save finds
    what the first one saved."""
    lock_clients(db, client_id, terms.billed_to_id)
    _check(terms, proposed=not agreed)  # before comparing: two lines of one product must not pass as one
    saved = db.get(Agreement, agreement_id)
    if saved is not None:
        if saved.created_by != context.current_actor().person_id or not _same(db, saved, client_id, terms, agreed):
            raise SavedOtherwise
        return saved
    # Under the client's lock, and only for a save not stored yet: a line archived or changed since the form read it
    # would be added anew, or billed as it no longer is.
    for line in terms.lines:
        if line.had is not None and clients.line_now(db, client_id, line.site_id, line.product_id) != (
                None if line.had[0] is None else line.had):
            raise Refused("client products changed")
    _check_owner(db, terms.owner_id)
    total, amounts = _priced(terms)
    agreement = Agreement(id=agreement_id, number=numbering.next_number(db), client_id=client_id, status="proposed",
                          created_by=context.current_actor().person_id)
    _fill(agreement, terms, total)
    db.add(agreement)
    db.flush()
    added = _set_lines(db, agreement, terms, amounts, may_add_products)
    if agreed:
        _agree(db, agreement, added, request)  # one event: two of one save would have no order in the history
    else:
        record_event(db, "deal_saved", agreement, added=added, request=request)
    return agreement


def _open(db: Session, agreement_id: str, version: int, status: str, payer: str | None = None) -> Agreement:
    """The contract as the person saw it, locked, in the status the step starts from. `payer`: who the step bills."""
    client_id = db.scalar(select(Agreement.client_id).where(Agreement.id == agreement_id))
    if client_id is None:
        raise UnknownAgreement
    lock_clients(db, client_id, payer)
    agreement = changes.touch_agreement(db, agreement_id, version)
    if agreement.status != status:
        raise Refused("wrong status")
    return agreement


def change(db: Session, agreement_id: str, version: int, terms: Terms, *, may_add_products: bool = True) -> Agreement:
    """Saves a proposed deal again, with all its terms."""
    agreement = _open(db, agreement_id, version, "proposed", terms.billed_to_id)
    terms = _from_renewed(db, agreement, terms)  # before the dates are checked
    _check(terms, proposed=True)
    _check_owner(db, terms.owner_id, before=agreement.owner_id)
    total, amounts = _priced(terms)
    _fill(agreement, terms, total)
    added = _set_lines(db, agreement, terms, amounts, may_add_products)
    # The terms are typed anew, so a line cancelled under the old ones is no part of them. History keeps it.
    for line in db.scalars(select(AgreementLine).where(
            AgreementLine.agreement_id == agreement.id, AgreementLine.state == "void")):
        line.state = "removed"
    _check_renewed(db, agreement)
    record_event(db, "deal_saved", agreement, added=added)
    return agreement


def _renewal_start(db: Session, entitlement_id: str) -> dt.date | None:
    """The day after the renewed cover, as it is now. None: it was cancelled, and nothing follows it."""
    old = db.get(Entitlement, entitlement_id, populate_existing=True)
    if old.status == "cancelled" or old.end_date is None:
        return None
    return old.end_date + dt.timedelta(days=1)


def _from_renewed(db: Session, agreement: Agreement, terms: Terms) -> Terms:
    """A deal of only renewed lines starts with the earliest of those it keeps, whatever start is sent."""
    renewed = {(place.site_id, place.product_id): line
               for line, place in lines_of(db, agreement.id) if line.renews_entitlement_id}
    kept = [renewed.get((line.site_id, line.product_id)) for line in terms.lines]
    if not kept or None in kept:
        return terms
    return replace(terms, start_date=min(
        _renewal_start(db, line.renews_entitlement_id) or line.start_date for line in kept))


def _check_renewed(db: Session, agreement: Agreement) -> None:
    """A renewed line starts the day after what it renews: saving the deal takes that day again. The contract's dates
    must still hold it."""
    renewed = [line for line in _live_lines(db, agreement.id) if line.renews_entitlement_id]
    for line in renewed:
        line.start_date = _renewal_start(db, line.renews_entitlement_id) or line.start_date
    starts = [line.start_date for line in renewed]
    if starts and agreement.start_date and agreement.start_date > min(starts):
        raise Refused("renewal starts are fixed")
    if starts and agreement.end_date and agreement.end_date < max(starts):
        raise Refused("end before start")
    db.flush()


def follow_up(db: Session, agreement_id: str, version: int, owner_id: str, follow_up_on: dt.date) -> Agreement:
    """Who follows a deal, and when. Nothing else changes."""
    agreement = _open(db, agreement_id, version, "proposed")
    _check_owner(db, owner_id, before=agreement.owner_id)
    agreement.owner_id, agreement.follow_up_on = owner_id, follow_up_on
    db.flush()
    record_event(db, "deal_saved", agreement)
    return agreement


def _standing(db: Session, line_ids, start: dt.date, end: dt.date, but: str | None = None) -> list:
    """Standing cover of these product lines on any of these days, the earliest first."""
    return db.execute(
        select(Entitlement.client_product_id, Entitlement.site_id, Entitlement.kind, Entitlement.start_date,
               Entitlement.end_date, Agreement.id, Agreement.number)
        .outerjoin(AgreementLine, AgreementLine.id == Entitlement.agreement_line_id)
        .outerjoin(Agreement, Agreement.id == AgreementLine.agreement_id)
        .where(Entitlement.client_product_id.in_(line_ids), Entitlement.kind.in_(STANDING_KINDS),
               Entitlement.status != "cancelled", Entitlement.start_date <= end, Entitlement.id != (but or ""),
               or_(Entitlement.end_date.is_(None), Entitlement.end_date >= start))
        .order_by(Entitlement.start_date, Entitlement.id)).all()


def _clash(line: clients.CoverLine, row) -> Clash:
    return Clash(row.site_id, line.product_id, row.kind, row.id, row.number, row.start_date, row.end_date)


def clashes_of(db: Session, line: clients.CoverLine, start: dt.date, end: dt.date,
               but: str | None = None) -> list[Clash]:
    """Standing cover of this product at this place on any of these days: every line of the family, also at sites joined
    into it and also before the day of the join, where the database does not compare the two sites (CON-12)."""
    return [_clash(line, row) for row in _standing(db, line.family, start, end, but)]


def covered_for(db: Session, client_id: str, start: dt.date, end: dt.date) -> list[Clash]:
    """For the new contract form (CON-1d): which of the client's products are covered on any of these days. The same
    rule as for agreeing, but each answer names the site of the client's line, also when the cover stands at another
    site of the family."""
    if end < start:
        raise Refused("end before start")
    lines = clients.cover_lines(db, clients.lines_in_use(db, client_id)).values()
    found = _standing(db, {member for line in lines for member in line.family}, start, end)
    by_line: dict[str, list] = {}
    for row in found:
        by_line.setdefault(row.client_product_id, []).append(row)
    return [replace(_clash(line, row), site_id=line.site_id)
            for line in sorted(lines, key=lambda line: (line.site_id, line.product_id))
            for row in sorted((r for member in line.family for r in by_line.get(member, ())),
                              key=lambda r: r.start_date)]


def guard_of(line: clients.CoverLine, end: dt.date | None) -> tuple[str, dt.date | None]:
    """Where the database counts a cover row for overlap: on a joined site, at the canonical site from the join on."""
    if line.joined_from is None or (end is not None and end < line.joined_from):
        return line.site_id, None
    return line.counts_at, line.joined_from


def _missing(agreement: Agreement, lines: list) -> tuple[str, ...]:
    return tuple(name for name, is_missing in (
        ("products", not lines),
        ("price", not agreement.total),
        ("dates", agreement.start_date is None or agreement.end_date is None),
        ("billed_to", agreement.billed_to_id is None)) if is_missing)


def _agree(db: Session, agreement: Agreement, added: dict[tuple[str, str], dict] | None = None,
           request: dict | None = None) -> None:
    lines = lines_of(db, agreement.id)
    if missing := _missing(agreement, lines):
        raise Refused("not ready to agree", missing=missing)
    if any(line.start_date != _renewal_start(db, line.renews_entitlement_id)
           for line, _ in lines if line.renews_entitlement_id):
        raise Refused("renewed cover changed")  # saving the deal again takes the new day
    joined = clients.cover_lines(db, [place.id for _, place in lines])  # where each line counts today
    if len({(at.counts_at, at.product_id) for at in joined.values()}) != len(lines):
        raise Refused("product twice")  # two lines of what has become one site
    periods = [(line, place, line.start_date or agreement.start_date, line.end_date or agreement.end_date)
               for line, place in lines]
    clashes = [clash for _, place, start, end in periods for clash in clashes_of(db, joined[place.id], start, end)]
    if clashes:
        raise Refused("already covered", clashes=tuple(clashes))
    agreement.status = "agreed"
    agreement.updated_at = dt.datetime.now(dt.timezone.utc)
    cover = []
    for line, place, start, end in periods:
        guard_site_id, guard_from = guard_of(joined[place.id], end)
        cover.append(Entitlement(client_product_id=place.id, site_id=place.site_id, product_id=place.product_id,
                                 guard_site_id=guard_site_id, guard_from=guard_from, kind="annual",
                                 agreement_line_id=line.id, start_date=start, end_date=end, status="waiting",
                                 created_by=context.current_actor().person_id))
    db.add_all(cover)
    db.flush()
    record_event(db, "agreed", agreement, cover=cover, added=added, request=request)


def agree(db: Session, agreement_id: str, version: int) -> Agreement:
    agreement = _open(db, agreement_id, version, "proposed", db.scalar(
        select(Agreement.billed_to_id).where(Agreement.id == agreement_id)))
    _agree(db, agreement)
    return agreement


def _cover_of(db: Session, agreement_id: str) -> list[Entitlement]:
    return list(db.scalars(
        select(Entitlement).join(AgreementLine, AgreementLine.id == Entitlement.agreement_line_id)
        .where(AgreementLine.agreement_id == agreement_id, Entitlement.status != "cancelled")
        .order_by(Entitlement.id).with_for_update(of=Entitlement).execution_options(populate_existing=True)))


def _billed(db: Session, agreement: Agreement) -> bool:
    """Whether an invoice or a payment stands behind it. Before billing (M6) only an import can say so, and cover that
    still waits does not show it."""
    return agreement.pricing == "from_invoice" or db.scalar(
        select(ImportRow.id).join(AgreementLine, AgreementLine.id == ImportRow.agreement_line_id)
        .where(AgreementLine.agreement_id == agreement.id, ImportRow.settlement.is_not(None)).limit(1)) is not None


def back_to_proposed(db: Session, agreement_id: str, version: int, owner_id: str | None = None,
                     follow_up_on: dt.date | None = None) -> Agreement:
    """For corrections. Refused once it is invoiced or paid, or any cover has started (released or active). A deal has
    an owner and a follow-up date: a contract saved as agreed may have none, and then they are asked for here."""
    agreement = _open(db, agreement_id, version, "agreed")
    cover = _cover_of(db, agreement_id)
    if _billed(db, agreement):
        raise Refused("already invoiced or paid")
    if db.scalar(select(BillingRequest.id).where(
            BillingRequest.agreement_id == agreement_id, BillingRequest.state == "open").limit(1)):
        raise Refused("invoice asked")  # Finance refuses the request first
    if any(row.status != "waiting" or row.covered_from or row.released_early for row in cover):
        raise Refused("cover has started")
    if owner_id is not None:
        _check_owner(db, owner_id, before=agreement.owner_id)
        agreement.owner_id = owner_id
    agreement.follow_up_on = follow_up_on or agreement.follow_up_on
    if agreement.owner_id is None or agreement.follow_up_on is None:
        raise Refused("owner and follow-up are needed")
    for row in cover:
        row.status, row.cancel_kind = "cancelled", "deal_reopened"
    now = dt.datetime.now(dt.timezone.utc)
    for request in db.scalars(select(ManagerRequest).where(
            ManagerRequest.agreement_id == agreement_id, ManagerRequest.status == "open")):
        request.status, request.answered_at = "closed", now
        request.answered_by, request.answer_reason = context.current_actor().person_id, "back to proposed"
    agreement.status = "proposed"
    db.flush()
    record_event(db, "back_to_proposed", agreement, cover=cover)
    return agreement


def lose(db: Session, agreement_id: str, version: int, reason: str) -> Agreement:
    agreement = _open(db, agreement_id, version, "proposed")
    why = reason.strip()
    if not why:
        raise Refused("reason is needed")
    agreement.status, agreement.closed_reason = "lost", why
    agreement.closed_at = dt.datetime.now(dt.timezone.utc)
    agreement.closed_by = context.current_actor().person_id
    record_event(db, "lost", agreement, note=why)  # before its lines are set aside, so the history names them
    for line in _live_lines(db, agreement_id):
        line.state = "void"
    db.flush()
    return agreement
