"""CON-6: the Renewals list, and "Not renewing". **What is on the list is decided here.**

On it is standing cover that ends within 60 days or has ended (`ending.ending_soon`), until one of these:
- someone marks it "not renewing", with a reason (there is no way back; a new contract can still be made);
- other standing cover that was given already runs on after it;
- a contract made by hand, not by renewing it, holds cover that runs on after it;
- the client is archived.

A renewal that is booked and not yet released keeps its line on the list, with the contract it is booked in.
Yearly contracts are one row for each client and currency; the other two tabs one row for each line.

A line shows the site it counts at today; where that site was joined, `original_site_name` is where it was made.
"Not renewing" names each cover with the versions the person saw, of the cover and of its contract.

**Renewing** makes a new contract through `deals.create`; the old ones keep their terms (only their version moves, so
an open screen is told). Yearly contracts and free first years on the list can be renewed, one client at a time. Each
line starts the day after the cover it renews, also when that is past; all end on one date. A cover can be renewed
once: the claim is the live contract line that names it, so a lost or cancelled renewal frees it.

The caller commits; a refusal leaves nothing behind.
"""
import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass, replace
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from platform_kit import context

from app.clients import api as clients
from app.contracts import changes, deals, events, prices
from app.contracts.ending import EndingCover, ending_soon, without_archived
from app.contracts.money import DEFAULT_CURRENCY
from app.service.people import is_active_staff
from app.contracts.models import Agreement, AgreementLine, Entitlement, Event, SlaPolicy
from app.service import audit

LISTED_DAYS = 60
MOST_SHOWN = 200
TAB_OF = {"annual": "yearly", "free_first_year": "free_year", "cloud": "cloud_free", "free": "cloud_free"}
TABS = ("yearly", "free_year", "cloud_free")
RENEWABLE = ("annual", "free_first_year")


class UnknownCover(Exception):
    pass


class AlreadyRenewed(Exception):
    """One of these covers is booked in a renewal already."""

    def __init__(self, agreement_id: str):
        super().__init__("already renewed")
        self.agreement_id = agreement_id


@dataclass(frozen=True)
class Booked:
    agreement_id: str
    number: str
    status: str  # "proposed" (saved as a deal), "agreed" or "active"


@dataclass(frozen=True)
class Line:
    entitlement_id: str
    version: int
    agreement_version: int | None
    kind: str
    site_id: str  # where it counts today
    site_name: str
    original_site_id: str  # where the product line is: another one after sites were joined
    original_site_name: str
    product_id: str
    product_name: str
    agreement_id: str | None
    agreement_number: str | None
    ends_on: dt.date
    days_left: int
    amount: Decimal | None  # on the contract it ends with
    grace_until: dt.date | None  # grace that still counts today or later
    renewal: Booked | None


@dataclass(frozen=True)
class Row:
    client_id: str
    client_name: str
    currency: str | None  # None: cover without a contract
    total: Decimal | None  # of the lines, as last billed; None: not every line has an amount
    lines: tuple[Line, ...]


@dataclass(frozen=True)
class Renewals:
    counts: dict[str, int]  # rows in each tab
    rows: list[Row]  # of the tab asked for, the one that ends first first


def _listed(db: Session, at: dt.datetime) -> list[EndingCover]:
    return without_archived(db, [e for e in ending_soon(db, LISTED_DAYS, include_ended=True, at=at)
                                 if e.kind in TAB_OF and not e.not_renewing and not e.replaced
                                 and (e.renewal_id or not e.followed)])


def _contracts_of(db: Session, entitlement_ids) -> dict[str, tuple[Decimal | None, str]]:
    """By cover: the amount of its contract line and the currency. Cover without a contract is left out."""
    return {cover_id: (amount, currency) for cover_id, amount, currency in db.execute(
        select(Entitlement.id, AgreementLine.amount, Agreement.currency)
        .join(AgreementLine, AgreementLine.id == Entitlement.agreement_line_id)
        .join(Agreement, Agreement.id == AgreementLine.agreement_id)
        .where(Entitlement.id.in_(entitlement_ids)))}


def _price_for_a_year(db: Session, entitlement_ids) -> dict[str, tuple[Decimal | None, int | None]]:
    """By cover with a price: `prices.full_year_price` of its contract line, for the period that price was for. A cover
    that was ended early was still priced for the whole period."""
    return {cover_id: prices.full_year_price(amount, currency, start, end)
            for cover_id, amount, currency, start, end in db.execute(
                select(Entitlement.id, AgreementLine.amount, Agreement.currency,
                       func.coalesce(AgreementLine.start_date, Agreement.start_date),
                       func.coalesce(AgreementLine.end_date, Agreement.end_date))
                .join(AgreementLine, AgreementLine.id == Entitlement.agreement_line_id)
                .join(Agreement, Agreement.id == AgreementLine.agreement_id)
                .where(Entitlement.id.in_(entitlement_ids), AgreementLine.amount.is_not(None)))}


def listed(db: Session, tab: str) -> Renewals:
    found = _listed(db, dt.datetime.now(dt.timezone.utc))
    of_contract = _contracts_of(db, [e.entitlement_id for e in found])
    groups: dict[tuple, list[EndingCover]] = {}
    for e in found:  # already in the order of their ends
        where = TAB_OF[e.kind]
        currency = of_contract.get(e.entitlement_id, (None, None))[1]
        key = (where, e.client_id, currency) if where == "yearly" else (where, e.client_id, currency, e.entitlement_id)
        groups.setdefault(key, []).append(e)
    counts = {name: sum(key[0] == name for key in groups) for name in TABS}
    names = clients.client_names(db, [key[1] for key in groups])
    shown = sorted((key for key in groups if key[0] == tab),
                   key=lambda key: (groups[key][0].ends_on, names[key[1]].casefold(), groups[key][0].entitlement_id))
    shown = shown[:MOST_SHOWN]

    covers = [e for key in shown for e in groups[key]]
    places = clients.places(db, [e.client_product_id for e in covers])
    sites = clients.site_names(db, [e.site_id for e in covers])
    booked = {row.id: Booked(row.id, row.number, row.status) for row in db.execute(
        select(Agreement.id, Agreement.number, Agreement.status)
        .where(Agreement.id.in_([e.renewal_id for e in covers if e.renewal_id])))}
    graces: dict[str, dt.date] = {}
    for source_id, end, capped in db.execute(
            select(Entitlement.grace_for_id, Entitlement.end_date, Entitlement.capped_on).where(
                Entitlement.grace_for_id.in_([e.entitlement_id for e in covers]), Entitlement.status == "active")):
        graces[source_id] = min(end, capped or end)

    def line(e: EndingCover) -> Line:
        place = places[e.client_product_id]
        today = e.ends_on - dt.timedelta(days=e.days_left)  # at its site
        grace = graces.get(e.entitlement_id)
        return Line(e.entitlement_id, e.version, e.agreement_version, e.kind, e.site_id, sites[e.site_id],
                    place.site_id, place.site_name, place.product_id, place.product_name,
                    e.agreement_id, e.agreement_number, e.ends_on, e.days_left,
                    of_contract.get(e.entitlement_id, (None, None))[0],
                    grace if grace and grace >= today else None, booked.get(e.renewal_id))

    rows = []
    for key in shown:
        lines = tuple(line(e) for e in groups[key])
        amounts = [each.amount for each in lines]
        rows.append(Row(key[1], names[key[1]], key[2],
                        None if None in amounts else sum(amounts, Decimal(0)), lines))
    return Renewals(counts, rows)


@dataclass(frozen=True)
class Taken:
    """What was taken off the list, for the answer to the person."""

    client_name: str
    reason: str
    at: dt.datetime
    by: str  # the person's id


@dataclass(frozen=True)
class Seen:
    """A cover as the person saw it on the list."""

    version: int
    agreement_version: int | None


def _of(db: Session, wanted: set[str]) -> tuple[str, dict[str, tuple[str, str | None]]]:
    """The one client of these covers, and by cover: its product line and its contract."""
    of = {cover_id: (line_id, agreement_id) for cover_id, line_id, agreement_id in db.execute(
        select(Entitlement.id, Entitlement.client_product_id, AgreementLine.agreement_id)
        .outerjoin(AgreementLine, AgreementLine.id == Entitlement.agreement_line_id)
        .where(Entitlement.id.in_(wanted)))}
    if len(of) != len(wanted):
        raise UnknownCover
    client_ids = {line.client_id for line in clients.cover_lines(db, [line_id for line_id, _ in of.values()]).values()}
    if len(client_ids) != 1:
        raise deals.Refused("one client at a time")
    return client_ids.pop(), of


def _locked(db: Session, of: dict) -> tuple[dict[str, int], Sequence[Entitlement]]:
    """Locks the contracts, in one order, then their cover: the versions and the covers as they are now."""
    versions = {agreement_id: db.scalar(select(Agreement.version).where(Agreement.id == agreement_id).with_for_update())
                for agreement_id in sorted({a for _, a in of.values() if a})}
    covers = db.scalars(select(Entitlement).where(Entitlement.id.in_(of)).order_by(Entitlement.id)
                        .with_for_update().execution_options(populate_existing=True)).all()
    return versions, covers


def _as_seen(covers: Sequence[Entitlement], of: dict, versions: dict[str, int], seen: dict[str, Seen]) -> None:
    for cover in covers:
        if Seen(cover.version, versions.get(of[cover.id][1])) != seen[cover.id]:
            raise StaleDataError("changed since it was seen")


def not_renewing(db: Session, seen: dict[str, Seen], reason: str) -> Taken:
    """Takes these covers of one client off the list, all or none. The same action sent again by the same person
    changes nothing. A cover or contract changed since the person saw it raises StaleDataError."""
    why = reason.strip()
    if not why:
        raise deals.Refused("reason is needed")
    wanted = set(seen)
    client_id, of = _of(db, wanted)
    clients.lock_client(db, client_id)  # before reading: a renewal being saved takes the same lock
    versions, covers = _locked(db, of)
    client_name = clients.client_names(db, [client_id])[client_id]
    person_id = context.current_actor().person_id

    if any(c.not_renewing_at is not None for c in covers):
        if _sent_before(db, covers, person_id, why):
            return Taken(client_name, why, covers[0].not_renewing_at, person_id)
        raise deals.Refused("already taken off")
    _as_seen(covers, of, versions, seen)
    now = dt.datetime.now(dt.timezone.utc)
    on_list = {e.entitlement_id: e for e in _listed(db, now)}
    if not wanted <= on_list.keys():
        raise deals.Refused("not on the list")
    if any(on_list[i].renewal_id for i in wanted):
        raise deals.Refused("already renewed")

    for agreement_id, version in versions.items():  # a screen that showed the contract before is told
        changes.touch_agreement(db, agreement_id, version)
    for cover in covers:
        cover.not_renewing_at, cover.not_renewing_by, cover.not_renewing_reason = now, person_id, why
    db.flush()
    # One event for each contract, so that each has it in its history; cover without a contract has one together.
    places = clients.places(db, [line_id for line_id, _ in of.values()])
    sites = clients.site_names(db, [e.site_id for e in on_list.values()])
    by_contract: dict[str | None, list[EndingCover]] = {}
    for cover in covers:
        e = on_list[cover.id]
        by_contract.setdefault(e.agreement_id, []).append(e)
    for agreement_id, group in by_contract.items():
        events.record(db, "not_renewing", note=why, client_id=client_id, agreement_id=agreement_id, detail={
            "client_name": client_name, "number": group[0].agreement_number,
            "lines": [{"entitlement_id": e.entitlement_id, "site_id": e.site_id, "site_name": sites[e.site_id],
                       "original_site_id": places[e.client_product_id].site_id,
                       "original_site_name": places[e.client_product_id].site_name,
                       "product_id": places[e.client_product_id].product_id,
                       "product_name": places[e.client_product_id].product_name, "end_date": e.ends_on}
                      for e in group]})
    return Taken(client_name, why, now, person_id)


def _sent_before(db: Session, covers: Sequence[Entitlement], person_id: str, why: str) -> bool:
    """Whether these are exactly the covers of one earlier action of this person, with this reason. One action marks
    its covers with one instant."""
    at = covers[0].not_renewing_at
    if any((c.not_renewing_at, c.not_renewing_by, c.not_renewing_reason) != (at, person_id, why) for c in covers):
        return False
    of_action = db.scalars(select(Entitlement.id).where(Entitlement.not_renewing_at == at,
                                                        Entitlement.not_renewing_by == person_id))
    return set(of_action) == {c.id for c in covers}


# ---- Renewing --------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Chosen:
    """A line of the list put into a renewal, as the person saw it."""

    entitlement_id: str
    seen: Seen
    client_product_id: str  # where `prepare` said it would be booked
    amount: Decimal | None = None


def _claim(db: Session, wanted: set[str]) -> None:
    taken = db.scalar(select(AgreementLine.agreement_id).where(
        AgreementLine.state == "live", AgreementLine.renews_entitlement_id.in_(wanted)).limit(1))
    if taken:
        raise AlreadyRenewed(taken)


def _booked_on(db: Session, client_id: str, of: dict) -> dict[str, clients.CoverLine | None]:
    """By cover: the client's line in use for that product at the site where the cover counts. A joined site's own line is
    archived (CON-12), so this may be another line than the cover's. None: the product was removed."""
    in_use = clients.cover_lines(db, clients.lines_in_use(db, client_id)).values()
    at = {(line.site_id, line.product_id): line for line in in_use}
    renewed = clients.cover_lines(db, [line_id for line_id, _ in of.values()])
    return {cover_id: at.get((renewed[line_id].counts_at, renewed[line_id].product_id))
            for cover_id, (line_id, _) in of.items()}


def _renewable(db: Session, of: dict, at: dt.datetime) -> dict[str, EndingCover]:
    on_list = {e.entitlement_id: e for e in _listed(db, at)}
    if not of.keys() <= on_list.keys():
        raise deals.Refused("not on the list")
    if any(on_list[i].kind not in RENEWABLE for i in of):
        raise deals.Refused("cannot be renewed")
    if None in _booked_on(db, on_list[next(iter(of))].client_id, of).values():
        raise deals.Refused("product removed")
    return {i: on_list[i] for i in of}


def _year_from(day: dt.date) -> dt.date:
    """The last day of a year that starts on `day`."""
    try:
        return day.replace(year=day.year + 1) - dt.timedelta(days=1)
    except ValueError:  # 29 February: the year ends on 28 February
        return day.replace(year=day.year + 1, day=28)


@dataclass(frozen=True)
class PreparedLine:
    entitlement_id: str
    version: int
    agreement_version: int | None
    site_name: str
    product_name: str
    agreement_number: str | None
    client_product_id: str  # the product line the renewal is booked on: sent back when saving
    ends_on: dt.date
    starts_on: dt.date
    amount: Decimal | None  # on the contract it ends with
    currency: str | None
    price: Decimal | None  # offered for a year: `amount`, or a suggestion if that was not for about a year
    priced_days: int | None  # the days `amount` was for, only if that was not about a year


@dataclass(frozen=True)
class Prepared:
    """What the form of a renewal is filled with. Everything but the lines' starts can be changed."""

    client_id: str
    client_name: str
    currency: str
    last_total: Decimal | None  # None: not every line has an amount in this currency
    total: Decimal | None  # of the lines' prices; None as above, or a line has no suggestion
    billed_to_id: str
    owner_id: str | None
    end_date: dt.date
    lines: tuple[PreparedLine, ...]


def prepare(db: Session, entitlement_ids: Sequence[str]) -> Prepared:
    """The renewal of these lines, filled from the old contracts. It changes nothing."""
    client_id, of = _of(db, set(entitlement_ids))
    _claim(db, set(of))
    found = sorted(_renewable(db, of, dt.datetime.now(dt.timezone.utc)).values(),
                   key=lambda e: (e.ends_on, e.entitlement_id))
    of_contract, for_a_year = _contracts_of(db, of), _price_for_a_year(db, of)
    places = clients.places(db, [e.client_product_id for e in found])
    sites = clients.site_names(db, [e.site_id for e in found])
    booked_on = _booked_on(db, client_id, of)
    lines = tuple(PreparedLine(
        e.entitlement_id, e.version, e.agreement_version, sites[e.site_id],
        places[e.client_product_id].product_name, e.agreement_number, booked_on[e.entitlement_id].id, e.ends_on,
        e.ends_on + dt.timedelta(days=1),
        *of_contract.get(e.entitlement_id, (None, None)), *for_a_year.get(e.entitlement_id, (None, None)))
        for e in found)
    # The contract that ends last says who pays, who follows it, and the currency.
    last = next((e for e in reversed(found) if e.agreement_id), None)
    billed_to_id, owner_id, currency = client_id, None, DEFAULT_CURRENCY
    if last is not None:
        payer, owner_id, currency = db.execute(select(Agreement.billed_to_id, Agreement.owner_id, Agreement.currency)
                                               .where(Agreement.id == last.agreement_id)).one()
        if payer and payer not in clients.archived_ids(db, [payer]):
            billed_to_id = payer
        if owner_id and not is_active_staff(db, owner_id):
            owner_id = None
    amounts, offered = [line.amount for line in lines], [line.price for line in lines]
    comparable = None not in amounts and {line.currency for line in lines} == {currency}  # never added across
    # A year from the first start; if that ends before another line starts, a year from the latest start.
    end_date = _year_from(lines[0].starts_on)
    if end_date < lines[-1].starts_on:
        end_date = _year_from(lines[-1].starts_on)
    return Prepared(client_id, clients.client_names(db, [client_id])[client_id], currency,
                    sum(amounts, Decimal(0)) if comparable else None,
                    sum(offered, Decimal(0)) if comparable and None not in offered else None, billed_to_id, owner_id,
                    end_date, lines)


def _request(client_id: str, chosen: Sequence[Chosen], terms: deals.Terms, agreed: bool) -> dict:
    """What was sent, as it is kept on the event of the first save: a second press is known by it."""
    def money(value: Decimal | None) -> str | None:
        return None if value is None else format(value.normalize(), "f")

    typed = {name: getattr(terms, name) for name in
             ("owner_id", "follow_up_on", "billed_to_id", "currency", "pricing", "end_date")}
    return audit.plain(typed | {
        "client_id": client_id, "agreed": agreed, "total": money(terms.total),
        # In the order sent: it decides who gets the odd piastre of a total that does not split evenly.
        "lines": [[c.entitlement_id, c.seen.version, c.seen.agreement_version, c.client_product_id, money(c.amount)]
                  for c in chosen]})


def _sent_already(db: Session, agreement_id: str, request: dict) -> Agreement | None:
    """The contract this very request saved, however it was changed since. None: the id is free."""
    saved = db.get(Agreement, agreement_id, populate_existing=True)
    if saved is None:
        return None
    first = db.scalar(select(Event.detail).where(Event.agreement_id == agreement_id).order_by(Event.at).limit(1))
    if saved.created_by != context.current_actor().person_id or (first or {}).get("request") != request:
        raise deals.SavedOtherwise
    return saved


def renew(db: Session, agreement_id: str, client_id: str, chosen: Sequence[Chosen], terms: deals.Terms, *,
          agreed: bool = False) -> Agreement:
    """A new contract, or deal, for these lines. `client_id` and each line's product line are those the form was filled
    for; `terms` is what the person typed, without start date and lines, which come from what is renewed. The same sent
    again is saved once. Anything changed since the person saw it raises StaleDataError."""
    request = _request(client_id, chosen, terms, agreed)
    if saved := _sent_already(db, agreement_id, request):
        return saved
    deals.lock_clients(db, client_id, terms.billed_to_id)  # first: two renewals at once take turns, and no move runs
    if saved := _sent_already(db, agreement_id, request):
        return saved
    wanted = {c.entitlement_id for c in chosen}
    now_of, of = _of(db, wanted)
    booked_on = _booked_on(db, now_of, of)
    if now_of != client_id or any(getattr(booked_on[c.entitlement_id], "id", None) != c.client_product_id
                                  for c in chosen):
        raise StaleDataError("the client or the product line is another one now")

    versions, covers = _locked(db, of)
    _claim(db, wanted)  # before the versions: the renewal that was first also moved them
    _as_seen(covers, of, versions, {c.entitlement_id: c.seen for c in chosen})
    found = _renewable(db, of, dt.datetime.now(dt.timezone.utc))
    for old_id, version in versions.items():
        changes.touch_agreement(db, old_id, version)
    lines = tuple(deals.Line(booked_on[c.entitlement_id].site_id, booked_on[c.entitlement_id].product_id, c.amount,
                             start_date=found[c.entitlement_id].ends_on + dt.timedelta(days=1),
                             renews_entitlement_id=c.entitlement_id) for c in chosen)
    agreement = deals.create(db, agreement_id, client_id,
                             replace(terms, start_date=min(line.start_date for line in lines), lines=lines),
                             agreed=agreed, may_add_products=False, request=request)
    # From the contract that ends last (cover without one says nothing): whether new installations are included, and a
    # special SLA policy unless that is archived.
    ordered = sorted(found.values(), key=lambda e: (e.ends_on, e.entitlement_id))
    if last := next((e for e in reversed(ordered) if e.agreement_id), None):
        agreement.includes_new_installations = db.scalar(
            select(Agreement.includes_new_installations).where(Agreement.id == last.agreement_id))
        policy_id = db.scalar(select(SlaPolicy.id).join(Agreement, Agreement.sla_policy_id == SlaPolicy.id)
                              .where(Agreement.id == last.agreement_id, SlaPolicy.archived_at.is_(None))
                              .with_for_update(read=True, of=SlaPolicy))
        if policy_id:
            agreement.sla_policy_id = policy_id
        db.flush()
    return agreement
