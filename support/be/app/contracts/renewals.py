"""CON-6: the Renewals list, and "Not renewing". **What is on the list is decided here.**

On it is standing cover that ends within 60 days or has ended (`ending.ending_soon`), until one of these:
- someone marks it "not renewing", with a reason (there is no way back; a new contract can still be made);
- other standing cover that was given already runs on after it;
- a contract made by hand, not by renewing it, holds cover that runs on after it;
- the client is archived.

A renewal that is booked and not yet released keeps its line on the list, with the contract it is booked in.
Yearly contracts are one row for each client and currency; the other two tabs one row for each line.

The caller commits; a refusal leaves nothing behind.
"""
import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from platform_kit import context

from app.clients import api as clients
from app.contracts import deals, events
from app.contracts.ending import EndingCover, ending_soon
from app.contracts.models import Agreement, AgreementLine, Entitlement

LISTED_DAYS = 60
MOST_SHOWN = 200
TAB_OF = {"annual": "yearly", "free_first_year": "free_year", "cloud": "cloud_free", "free": "cloud_free"}
TABS = ("yearly", "free_year", "cloud_free")


class UnknownCover(Exception):
    pass


@dataclass(frozen=True)
class Booked:
    agreement_id: str
    number: str
    status: str  # "proposed" (saved as a deal), "agreed" or "active"


@dataclass(frozen=True)
class Line:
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


def _listed(db: Session) -> list[EndingCover]:
    found = [e for e in ending_soon(db, LISTED_DAYS, include_ended=True)
             if e.kind in TAB_OF and not e.not_renewing and not e.replaced and (e.renewal_id or not e.followed)]
    archived = clients.archived_ids(db, [e.client_id for e in found])
    return [e for e in found if e.client_id not in archived]


def _contracts_of(db: Session, entitlement_ids) -> dict[str, tuple[Decimal | None, str]]:
    """By cover: the amount of its contract line and the currency. Cover without a contract is left out."""
    return {cover_id: (amount, currency) for cover_id, amount, currency in db.execute(
        select(Entitlement.id, AgreementLine.amount, Agreement.currency)
        .join(AgreementLine, AgreementLine.id == Entitlement.agreement_line_id)
        .join(Agreement, Agreement.id == AgreementLine.agreement_id)
        .where(Entitlement.id.in_(entitlement_ids)))}


def listed(db: Session, tab: str) -> Renewals:
    found = _listed(db)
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
        return Line(e.entitlement_id, e.kind, place.site_id, place.site_name, place.product_id, place.product_name,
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


def not_renewing(db: Session, entitlement_ids: Sequence[str], reason: str) -> Taken:
    """Takes these covers of one client off the list, all or none. The same again by the same person changes nothing."""
    why = reason.strip()
    if not why:
        raise deals.Refused("reason is needed")
    wanted = set(entitlement_ids)
    of = dict(db.execute(select(Entitlement.id, Entitlement.client_product_id)
                         .where(Entitlement.id.in_(wanted))).all())
    if len(of) != len(wanted):
        raise UnknownCover
    lines = clients.cover_lines(db, of.values())
    client_ids = {line.client_id for line in lines.values()}
    if len(client_ids) != 1:
        raise deals.Refused("one client at a time")
    client_id = client_ids.pop()
    clients.lock_client(db, client_id)  # before reading: a renewal being saved takes the same lock
    covers = db.scalars(select(Entitlement).where(Entitlement.id.in_(wanted)).order_by(Entitlement.id)
                        .with_for_update().execution_options(populate_existing=True)).all()
    client_name = clients.client_names(db, [client_id])[client_id]
    person_id = context.current_actor().person_id

    marked = [c for c in covers if c.not_renewing_at is not None]
    if marked:
        if len(marked) == len(covers) and all((c.not_renewing_by, c.not_renewing_reason) == (person_id, why)
                                              for c in covers):
            return Taken(client_name, why, covers[0].not_renewing_at, person_id)
        raise deals.Refused("already taken off")
    on_list = {e.entitlement_id: e for e in _listed(db)}
    if not wanted <= on_list.keys():
        raise deals.Refused("not on the list")
    if any(on_list[i].renewal_id for i in wanted):
        raise deals.Refused("already renewed")

    now = dt.datetime.now(dt.timezone.utc)
    for cover in covers:
        cover.not_renewing_at, cover.not_renewing_by, cover.not_renewing_reason = now, person_id, why
    db.flush()
    # One event for each contract, so that each has it in its history; cover without a contract has one together.
    places = clients.places(db, of.values())
    by_contract: dict[str | None, list[EndingCover]] = {}
    for cover in covers:
        e = on_list[cover.id]
        by_contract.setdefault(e.agreement_id, []).append(e)
    for agreement_id, group in by_contract.items():
        events.record(db, "not_renewing", note=why, client_id=client_id, agreement_id=agreement_id, detail={
            "client_name": client_name, "number": group[0].agreement_number,
            "lines": [{"entitlement_id": e.entitlement_id, "site_id": places[e.client_product_id].site_id,
                       "site_name": places[e.client_product_id].site_name,
                       "product_id": places[e.client_product_id].product_id,
                       "product_name": places[e.client_product_id].product_name, "end_date": e.ends_on}
                      for e in group]})
    return Taken(client_name, why, now, person_id)
