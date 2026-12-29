"""CON-12: a manager moves everything of a duplicate client to the right one. **All the rules for it are here**; the
records of the clients module are changed by app/clients/moving.py.

- A preview first. It lists what each record looked like; if anything differs when the move is saved, nothing moves.
- At joined sites, cover counts at the right client's site from that day there (`guard_site_id`, `guard_from`). Earlier
  days stay with the old identities, and no cover, line or import receipt is pointed elsewhere.
- Standing cover of one product that would overlap from that day stops the move.
- Contracts that name the duplicate, as client or payer, name the right client, whatever their status.
It cannot be undone. One transaction; the caller commits, and a refusal leaves nothing behind.
"""
import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.contracts import events
from app.contracts.cover import DayChanged, today_in
from app.contracts.models import STANDING_KINDS, Agreement, AgreementLine, Entitlement

SITE_UNKNOWN = "unknown site"  # fixed texts the screens know
SAME_CLIENT = "same client"
OVERLAP = "cover overlaps"
NO_REASON = "reason is needed"
NOT_ACTIVE = "client is archived"


class Refused(Exception):
    def __init__(self, why: str, overlaps: tuple = ()):
        super().__init__(why)
        self.why, self.overlaps = why, overlaps


class Changed(Exception):
    """Something differs from the preview: `kind` and `record_id` name the first such record."""

    def __init__(self, kind: str, record_id: str):
        super().__init__("changed by someone else")
        self.kind, self.record_id = kind, record_id


@dataclass(frozen=True)
class OverlapCover:
    client_name: str
    line_id: str
    agreement_id: str | None
    agreement_number: str | None
    kind: str
    start_date: dt.date
    end_date: dt.date | None


@dataclass(frozen=True)
class Overlap:
    site_name: str  # the right client's
    product_name: str
    covers: list[OverlapCover]


@dataclass(frozen=True)
class Preview:
    duplicate: clients.MoveClient
    right: clients.MoveClient
    contracts: list[str]  # numbers of the contracts that name the duplicate
    right_contracts: int
    bought_through: int  # product lines of anyone that name the duplicate as distributor
    billed_to: int  # contracts that bill the duplicate
    overlaps: list[Overlap]
    seen: list[clients.Seen]
    done: bool = False  # already moved


def _named(db: Session, client_id: str) -> list[Agreement]:
    return list(db.scalars(select(Agreement).where(or_(Agreement.client_id == client_id,
                                                       Agreement.billed_to_id == client_id))
                           .order_by(Agreement.number).execution_options(populate_existing=True)))


def _checked(db: Session, duplicate_id: str, right_id: str, joins: Mapping[str, str]):
    if duplicate_id == right_id:
        raise Refused(SAME_CLIENT)
    duplicate, right = clients.move_client(db, duplicate_id), clients.move_client(db, right_id)
    if duplicate.moved_to_id != right_id and (duplicate.archived or right.archived):
        raise Refused(NOT_ACTIVE)
    own, theirs = {s.id for s in duplicate.sites}, {s.id for s in right.sites}
    if not duplicate.archived and not (set(joins) <= own and set(joins.values()) <= theirs):
        raise Refused(SITE_UNKNOWN)
    return duplicate, right


def _days(right: clients.MoveClient, joins: Mapping[str, str]) -> dict[str, tuple[str, dt.date]]:
    """Each joined site to (its site, the day there from which the two are one)."""
    zones = {s.id: s.time_zone for s in right.sites}
    return {old: (new, today_in(zones[new])) for old, new in joins.items()}


def _cover_of(db: Session, line_ids: set[str]):
    return db.execute(
        select(Entitlement.id, Entitlement.version, Entitlement.client_product_id, Entitlement.kind,
               Entitlement.status, Entitlement.start_date, Entitlement.end_date, Agreement.id.label("agreement_id"),
               Agreement.number)
        .outerjoin(AgreementLine, AgreementLine.id == Entitlement.agreement_line_id)
        .outerjoin(Agreement, Agreement.id == AgreementLine.agreement_id)
        .where(Entitlement.client_product_id.in_(line_ids))
        .order_by(Entitlement.start_date, Entitlement.id)).all()


def _lines(db: Session, *both: clients.MoveClient) -> dict[str, clients.CoverLine]:
    """Every line of both, and of sites joined into theirs before."""
    lines = clients.cover_lines(db, [line_id for client in both for line_id in client.line_ids])
    return lines | clients.cover_lines(db, {member for line in lines.values() for member in line.family})


def _overlaps(db: Session, duplicate: clients.MoveClient, right: clients.MoveClient,
              joins: dict[str, tuple[str, dt.date]]) -> list[Overlap]:
    """Standing cover that would be two at one place from the day of the join."""
    if not joins:
        return []
    lines = _lines(db, duplicate, right)
    # By (site it counts at after the move, product): the lines of each place that becomes one.
    places: dict[tuple[str, str], dict[str, list]] = {}
    for line in lines.values():
        target = joins[line.counts_at][0] if line.counts_at in joins else line.counts_at
        if any(target == new for new, _ in joins.values()):
            places.setdefault((target, line.product_id), {}).setdefault(line.counts_at, []).append(line.id)
    cover = _cover_of(db, {line_id for groups in places.values() if len(groups) > 1
                           for members in groups.values() for line_id in members})
    days = dict(joins.values())
    names = {s.id: s.name for s in right.sites}
    mine = set(duplicate.line_ids)
    found = []
    for (site_id, product_id), groups in sorted(places.items()):
        rows = [(at, row) for at, members in groups.items() for row in cover
                if row.client_product_id in members and row.kind in STANDING_KINDS and row.status != "cancelled"
                and (row.end_date or dt.date.max) >= days[site_id]]
        clashing = {row.id: row for at, row in rows for other_at, other in rows if at != other_at
                    and max(row.start_date, other.start_date, days[site_id])
                    <= min(row.end_date or dt.date.max, other.end_date or dt.date.max)}
        if clashing:
            product = clients.places(db, [next(iter(clashing.values())).client_product_id])
            found.append(Overlap(names[site_id], next(iter(product.values())).product_name, [
                OverlapCover(duplicate.name if row.client_product_id in mine else right.name, row.client_product_id,
                             row.agreement_id, row.number, row.kind, row.start_date, row.end_date)
                for row in sorted(clashing.values(), key=lambda r: (r.client_product_id in mine, r.start_date, r.id))]))
    return found


def _seen(db: Session, duplicate: clients.MoveClient, right: clients.MoveClient) -> list[clients.Seen]:
    seen = clients.seen_records(db, duplicate.id, right.id)
    agreements = {a.id: a for client in (duplicate, right) for a in _named(db, client.id)}
    seen += [clients.Seen("agreement", a.id, a.version) for a in agreements.values()]
    cover = _cover_of(db, set(_lines(db, duplicate, right)))
    seen += [clients.Seen("cover", row.id, row.version) for row in cover]
    return sorted(seen, key=lambda s: (s.kind, s.id))


def preview(db: Session, duplicate_id: str, right_id: str, joins: Mapping[str, str]) -> Preview:
    """What a move would do. Changes nothing."""
    duplicate, right = _checked(db, duplicate_id, right_id, joins)
    named = _named(db, duplicate_id)
    return Preview(duplicate, right, [a.number for a in named], len(_named(db, right_id)),
                   len(clients.lines_bought_through(db, duplicate_id)),
                   sum(a.billed_to_id == duplicate_id for a in named),
                   _overlaps(db, duplicate, right, _days(right, joins)), _seen(db, duplicate, right),
                   done=duplicate.moved_to_id == right_id)


def _lock(db: Session, duplicate_id: str, right_id: str) -> None:
    named = _named(db, duplicate_id)
    others = {right_id} | {client_id for _, client_id in clients.lines_bought_through(db, duplicate_id)}
    others |= {a.client_id for a in named}
    clients.lock_for_move(db, duplicate_id, others)
    db.execute(select(Agreement.id).where(or_(Agreement.client_id.in_((duplicate_id, right_id)),
                                              Agreement.billed_to_id.in_((duplicate_id, right_id))))
               .order_by(Agreement.id).with_for_update())


def move(db: Session, duplicate_id: str, right_id: str, joins: Mapping[str, str], seen: list[clients.Seen],
         reason: str) -> None:
    """Moves and archives the duplicate. Moved there already (a second press): nothing happens."""
    if not reason.strip():
        raise Refused(NO_REASON)
    if duplicate_id == right_id:
        raise Refused(SAME_CLIENT)
    _lock(db, duplicate_id, right_id)
    duplicate, right = _checked(db, duplicate_id, right_id, joins)
    if duplicate.moved_to_id == right_id:
        return
    then, now = {(s.kind, s.id): s.version for s in seen}, {(s.kind, s.id): s.version for s in _seen(db, duplicate, right)}
    if differs := sorted(k for k in then.keys() | now.keys() if then.get(k) != now.get(k)):
        raise Changed(*differs[0])
    days = _days(right, joins)
    if overlaps := _overlaps(db, duplicate, right, days):
        raise Refused(OVERLAP, tuple(overlaps))

    lines = _lines(db, duplicate, right)
    named = _named(db, duplicate_id)
    facts = {"from_id": duplicate_id, "from_name": duplicate.name, "client_name": right.name,
             "sites": len(duplicate.sites), "joined_sites": len(joins), "contacts": duplicate.contacts,
             "product_lines": duplicate.lines_in_use, "contracts": [a.number for a in named]}
    with events.decision(db, "client_moved", reason, detail=facts, client_id=right_id):
        # Cover first: the database compares standing cover at the joined place as soon as it counts there.
        moved = {line.id: line for line in lines.values() if line.counts_at in days}
        for cover in db.scalars(select(Entitlement).where(
                Entitlement.client_product_id.in_(moved), Entitlement.status != "cancelled").order_by(Entitlement.id)
                .with_for_update().execution_options(populate_existing=True)):
            target, day = days[moved[cover.client_product_id].counts_at]
            if cover.end_date is None or cover.end_date >= day:
                cover.guard_site_id, cover.guard_from = target, day
        for agreement in named:
            if agreement.client_id == duplicate_id:
                agreement.client_id = right_id
            if agreement.billed_to_id == duplicate_id:
                agreement.billed_to_id = right_id
        db.flush()
        clients.move_records(db, duplicate_id, right_id, days)
    if days != _days(right, joins):  # midnight passed at a site while saving: nothing is committed yet
        raise DayChanged
