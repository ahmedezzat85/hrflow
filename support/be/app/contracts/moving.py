"""CON-12: a manager moves everything of a duplicate client to the right one. **All the rules for it are here**; the
records of the clients module are changed by app/clients/moving.py.

- A preview first. It lists what each record looked like, and gives one identifier of all of it: which client goes to
  which, which sites are one, and those versions. If any of that differs when the move is saved, nothing moves.
- At joined sites, cover counts at the right client's site from that day there (`guard_site_id`, `guard_from`). Earlier
  days stay with the old identities, and no cover, line or import receipt is pointed elsewhere.
- Standing cover of one product that would overlap from that day stops the move.
- Contracts that name the duplicate, as client or payer, name the right client, whatever their status.
It cannot be undone. One transaction; the caller commits, and a refusal leaves nothing behind.
"""
import datetime as dt
import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass

from sqlalchemy import or_, select
from platform_kit import context
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.clients import api as clients
from app.contracts import events
from app.contracts.cover import DayChanged, today_in
from app.contracts.models import REQUEST_KINDS, STANDING_KINDS, Agreement, AgreementLine, Entitlement, Event
from app.contracts.starting import ask_again, cap_graces

SITE_UNKNOWN = "unknown site"  # fixed texts the screens know
SAME_CLIENT = "same client"
OVERLAP = "cover overlaps"
NO_REASON = "reason is needed"
NOT_ACTIVE = "client is archived"
NOT_PREVIEWED = "differs from the preview"
ALREADY_MOVED = "already moved differently"
SITE_TWICE = "site chosen twice"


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
    preview_id: str = ""  # of the clients in their roles, the joins and `seen`; the save names it again
    done: bool = False  # this very move was made already
    tickets: int = 0  # they move too; not part of "seen", as tickets change all day


def _named(db: Session, client_id: str) -> list[Agreement]:
    return list(db.scalars(select(Agreement).where(or_(Agreement.client_id == client_id,
                                                       Agreement.billed_to_id == client_id))
                           .order_by(Agreement.number).execution_options(populate_existing=True)))


def _digest(*facts) -> str:
    return hashlib.sha256(json.dumps(facts).encode()).hexdigest()


def preview_id_of(duplicate_id: str, right_id: str, joins: Mapping[str, str], seen: list[clients.Seen]) -> str:
    return _digest(duplicate_id, right_id, sorted(joins.items()), sorted((s.kind, s.id, s.version) for s in seen))


def _choice(duplicate_id: str, right_id: str, joins: Mapping[str, str]) -> str:
    """What makes a finished move "this move", whatever its records looked like."""
    return _digest(duplicate_id, right_id, sorted(joins.items()))


def _recorded(db: Session, duplicate_id: str, choice: str) -> Event | None:
    """The record of this very move, if it was made, also when the right client has moved on since. A client that was
    moved in any other way is refused."""
    event = db.scalar(select(Event).where(Event.kind == "client_moved",
                                          Event.detail["from_id"].astext == duplicate_id))
    if event is not None and event.detail["choice"] != choice:
        raise Refused(ALREADY_MOVED)
    return event


def _check(duplicate: clients.MoveClient, right: clients.MoveClient, joins: Mapping[str, str]) -> None:
    if duplicate.archived or right.archived:
        raise Refused(NOT_ACTIVE)
    if not (set(joins) <= {s.id for s in duplicate.sites} and set(joins.values()) <= {s.id for s in right.sites}):
        raise Refused(SITE_UNKNOWN)


def _days(right: clients.MoveClient, joins: Mapping[str, str]) -> dict[str, tuple[str, dt.date]]:
    """Each joined site to (its site, the day there from which the two are one)."""
    zones = {s.id: s.time_zone for s in right.sites}
    return {old: (new, today_in(zones[new])) for old, new in joins.items()}


def _cover_of(db: Session, line_ids: set[str]):
    return db.execute(
        select(Entitlement.id, Entitlement.version, Entitlement.client_product_id, Entitlement.kind,
               Entitlement.status, Entitlement.start_date, Entitlement.end_date, Entitlement.guard_site_id,
               Entitlement.guard_from, Agreement.id.label("agreement_id"), Agreement.number)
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
    """Standing cover that would be two at one place, compared as the database will after the move: by the site each
    counts at and from which day there. That includes two that both come with the duplicate."""
    if not joins:
        return []
    lines = _lines(db, duplicate, right)
    targets = {new for new, _ in joins.values()}
    places: dict[tuple[str, str], list] = {}  # (joined site, product): (first day, last day, moves, cover)
    for row in _cover_of(db, set(lines)):
        if row.kind not in STANDING_KINDS or row.status == "cancelled":
            continue
        line, last = lines[row.client_product_id], row.end_date or dt.date.max
        site_id, since = row.guard_site_id, row.guard_from
        moves = line.counts_at in joins and last >= joins[line.counts_at][1]
        if moves:
            site_id, since = joins[line.counts_at]
        first = max(row.start_date, since or dt.date.min)
        if site_id in targets and first <= last:
            places.setdefault((site_id, line.product_id), []).append((first, last, moves, row))
    names = {s.id: s.name for s in right.sites}
    mine = set(duplicate.line_ids)
    found = []
    for (site_id, _), covers in sorted(places.items()):
        clashing = {row.id: row for first, last, moves, row in covers
                    for other_first, other_last, other_moves, other in covers
                    if (moves or other_moves) and other.id != row.id
                    and max(first, other_first) <= min(last, other_last)}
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
    """What a move would do. Changes nothing. The caller reads all of it from one snapshot."""
    if duplicate_id == right_id:
        raise Refused(SAME_CLIENT)
    duplicate, right = clients.move_client(db, duplicate_id), clients.move_client(db, right_id)
    if event := _recorded(db, duplicate_id, _choice(duplicate_id, right_id, joins)):
        now_at = clients.move_client(db, duplicate.moved_to_id)  # further on if the right client has moved since
        return Preview(duplicate, now_at, event.detail["contracts"], 0, 0, 0, [], [], done=True)
    _check(duplicate, right, joins)
    named, seen = _named(db, duplicate_id), _seen(db, duplicate, right)
    return Preview(duplicate, right, [a.number for a in named], len(_named(db, right_id)),
                   len(clients.lines_bought_through(db, duplicate_id)),
                   sum(a.billed_to_id == duplicate_id for a in named),
                   _overlaps(db, duplicate, right, _days(right, joins)), seen,
                   preview_id_of(duplicate_id, right_id, joins, seen),
                   tickets=clients.records_of(db, duplicate_id).get("tickets", 0))


def _lock(db: Session, duplicate_id: str, right_id: str) -> None:
    named = _named(db, duplicate_id)
    others = {right_id} | {client_id for _, client_id in clients.lines_bought_through(db, duplicate_id)}
    others |= {a.client_id for a in named}
    clients.lock_for_move(db, duplicate_id, others)
    db.execute(select(Agreement.id).where(or_(Agreement.client_id.in_((duplicate_id, right_id)),
                                              Agreement.billed_to_id.in_((duplicate_id, right_id))))
               .order_by(Agreement.id).with_for_update())


def move(db: Session, duplicate_id: str, right_id: str, joins: Mapping[str, str], seen: list[clients.Seen],
         preview_id: str, reason: str) -> str:
    """Moves and archives the duplicate, and returns the client where its records are now. The same move made already by
    the same person for the same reason (a second press): nothing happens."""
    why = reason.strip()
    if not why:
        raise Refused(NO_REASON)
    if duplicate_id == right_id:
        raise Refused(SAME_CLIENT)
    if preview_id != preview_id_of(duplicate_id, right_id, joins, seen):
        raise Refused(NOT_PREVIEWED)
    _lock(db, duplicate_id, right_id)
    choice = _choice(duplicate_id, right_id, joins)
    if event := _recorded(db, duplicate_id, choice):
        if (event.actor_id, event.manager_reason) != (context.current_actor().person_id, why):
            raise Changed("client", duplicate_id)  # someone else's move, or another reason: not a second press
        return clients.move_client(db, duplicate_id).moved_to_id
    duplicate, right = clients.move_client(db, duplicate_id), clients.move_client(db, right_id)
    # What changed since the preview comes first: a site may be gone because someone archived it.
    then, now = {(s.kind, s.id): s.version for s in seen}, {(s.kind, s.id): s.version for s in _seen(db, duplicate, right)}
    if differs := sorted(k for k in then.keys() | now.keys() if then.get(k) != now.get(k)):
        raise Changed(*differs[0])
    _check(duplicate, right, joins)
    days = _days(right, joins)
    if overlaps := _overlaps(db, duplicate, right, days):
        raise Refused(OVERLAP, tuple(overlaps))

    lines = _lines(db, duplicate, right)
    named = _named(db, duplicate_id)
    facts = {"choice": choice, "from_id": duplicate_id, "from_name": duplicate.name, "client_name": right.name,
             "sites": len(duplicate.sites), "joined_sites": len(joins), "contacts": duplicate.contacts,
             "product_lines": duplicate.lines_in_use, "contracts": [a.number for a in named],
             "tickets": clients.records_of(db, duplicate_id).get("tickets", 0)}
    with events.decision(db, "client_moved", reason, detail=facts, client_id=right_id):
        theirs = {line.id for line in lines.values() if line.client_id == duplicate_id}
        covers = {cover.id: cover for cover in db.scalars(select(Entitlement).where(
            Entitlement.client_product_id.in_(theirs)).order_by(Entitlement.id).with_for_update()
            .execution_options(populate_existing=True))}
        before = {cover_id: cover.version for cover_id, cover in covers.items()}
        # Cover first: the database compares standing cover at the joined place as soon as it counts there.
        moved = {line.id: line for line in lines.values() if line.counts_at in days}
        for cover in db.scalars(select(Entitlement).where(
                Entitlement.client_product_id.in_(moved), Entitlement.status != "cancelled").order_by(Entitlement.id)
                .with_for_update().execution_options(populate_existing=True)):
            target, day = days[moved[cover.client_product_id].counts_at]
            if cover.end_date is None or cover.end_date >= day:
                cover.guard_site_id, cover.guard_from = target, day
        # Cover without a contract (CON-13) now belongs to another client, so a screen read before the move must not
        # change it: it moves to its next version also where nothing else in it changes.
        for cover in covers.values():
            if cover.kind in ("cloud", "free") and cover.status in ("active", "to_confirm"):
                flag_modified(cover, "status")
        db.flush()
        # What waits for a manager is asked again instead: an answer read before the move conflicts, a fresh one works.
        ask_again(db, {cover_id: c for cover_id, c in covers.items() if c.status == "pending_approval"}, before,
                  kinds=REQUEST_KINDS, why="asked again: the client was moved", always=True)
        for agreement in named:
            if agreement.client_id == duplicate_id:
                agreement.client_id = right_id
            if agreement.billed_to_id == duplicate_id:
                agreement.billed_to_id = right_id
        db.flush()
        clients.move_records(db, duplicate_id, right_id, days)
        # Both sides now count at one place: cover there replaces grace from now, and a grace that waits for a manager
        # and gets shorter is asked again.
        cap_graces(db, set(moved))
    if days != _days(right, joins):  # midnight passed at a site while saving: nothing is committed yet
        raise DayChanged
    return right_id
