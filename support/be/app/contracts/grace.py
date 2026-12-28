"""Grace (CON-5a): a manager keeps a client covered for a while after cover ends. **All the grace rules are here.**

- **Which cover:** a contract's yearly cover or the free first year, that has been active and was not ended early.
- **When it may be given:** from the last 30 days of the cover (the days shown as "ending soon") until the latest day
  grace could reach has passed.
- **How long:** from the day after the cover ends, at most 30 days, the last day included; never ending before today.
- **Once** for each cover that ended.
- **A renewal replaces it:** none is given when a renewal covers from the very next day; a renewal that covers later
  cuts the grace at the day before (also one that starts afterwards: app/contracts/starting.py).

Each cover given grace is named with the version the person saw. The caller commits; a refusal leaves nothing behind.
"""
import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import or_, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from platform_kit import context

from app.clients import api as clients
from app.contracts import changes, deals, events
from app.contracts.cover import today_in
from app.contracts.listing import ENDING_DAYS
from app.contracts.models import STANDING_KINDS, Agreement, AgreementLine, Entitlement, Event
from app.contracts.starting import cap_grace
from app.service.people import names_of

GRACE_DAYS = 30
GRACE_KINDS = ("annual", "free_first_year")


class UnknownCover(Exception):
    pass


class ChangedCover(Exception):
    """Another version than the person saw. `cover_id`: the one that changed."""

    def __init__(self, cover_id: str):
        super().__init__(cover_id)
        self.cover_id = cover_id


@dataclass(frozen=True)
class Given:
    until: dt.date  # the last day it counts: earlier than chosen when a renewal replaced the rest
    by: str | None
    at: dt.datetime


@dataclass(frozen=True)
class Candidate:
    """A cover that may get grace now, or got it."""

    entitlement_id: str
    version: int
    agreement_id: str | None  # None: a free first year
    agreement_number: str | None
    site_name: str
    product_name: str
    ends_on: dt.date
    earliest_until: dt.date
    latest_until: dt.date
    given: Given | None


def _latest(source: Entitlement) -> dt.date:
    return source.end_date + dt.timedelta(days=GRACE_DAYS)


def _in_time(source: Entitlement, today: dt.date) -> bool:
    return (source.end_date - today).days <= ENDING_DAYS and today <= _latest(source)


def _can_have_grace(source: Entitlement) -> bool:
    return (source.kind in GRACE_KINDS and source.status == "active" and source.end_date is not None
            and source.ended_early_at is None)


def _renewal(db: Session, source: Entitlement, line: clients.CoverLine) -> Entitlement | None:
    """Active cover that follows this one at the same place: the one that covers first."""
    return db.scalar(select(Entitlement).where(
        Entitlement.client_product_id.in_(line.family), Entitlement.kind.in_(STANDING_KINDS),
        Entitlement.status == "active", Entitlement.id != source.id,
        or_(Entitlement.end_date.is_(None), Entitlement.end_date > source.end_date))
        .order_by(Entitlement.covered_from).limit(1))


def _renewed_at_once(renewal: Entitlement | None, source: Entitlement) -> bool:
    return renewal is not None and renewal.covered_from <= source.end_date + dt.timedelta(days=1)


def _given(db: Session, source_ids) -> dict[str, Entitlement]:
    """The grace each of these covers already had. A refused one does not count."""
    rows = db.scalars(select(Entitlement).where(
        Entitlement.grace_for_id.in_(source_ids), Entitlement.cancel_kind.is_distinct_from("refused")))
    return {row.grace_for_id: row for row in rows}


def _agreements(db: Session, covers: Sequence[Entitlement]) -> dict[str, tuple[str, str]]:
    """Agreement line id to the contract's id and number."""
    rows = db.execute(select(AgreementLine.id, Agreement.id, Agreement.number)
                      .join(Agreement, Agreement.id == AgreementLine.agreement_id)
                      .where(AgreementLine.id.in_({c.agreement_line_id for c in covers if c.agreement_line_id})))
    return {line_id: (agreement_id, number) for line_id, agreement_id, number in rows}


def candidates(db: Session, client_id: str) -> list[Candidate]:
    """For the screens: the client's covers that may get grace today, and those of the same days that had it."""
    line_ids = clients.lines_in_use(db, client_id)
    covers = [c for c in db.scalars(select(Entitlement).where(
        Entitlement.client_product_id.in_(line_ids), Entitlement.kind.in_(GRACE_KINDS),
        Entitlement.status == "active")) if _can_have_grace(c)]
    lines = clients.cover_lines(db, {c.client_product_id for c in covers})
    covers = [c for c in covers if _in_time(c, today_in(lines[c.client_product_id].time_zone))]
    given = _given(db, [c.id for c in covers])
    covers = [c for c in covers
              if c.id in given or not _renewed_at_once(_renewal(db, c, lines[c.client_product_id]), c)]
    places = clients.places(db, [c.client_product_id for c in covers])
    agreements = _agreements(db, covers)
    names = names_of(db, [grace.created_by for grace in given.values()])
    found = []
    for cover in covers:
        place, grace = places[cover.client_product_id], given.get(cover.id)
        today = today_in(lines[cover.client_product_id].time_zone)
        agreement_id, number = agreements.get(cover.agreement_line_id, (None, None))
        found.append(Candidate(
            cover.id, cover.version, agreement_id, number, place.site_name, place.product_name, cover.end_date,
            max(cover.end_date + dt.timedelta(days=1), today), _latest(cover),
            None if grace is None else Given(min(grace.end_date, grace.capped_on or dt.date.max),
                                             names.get(grace.created_by), grace.created_at)))
    return sorted(found, key=lambda c: (c.ends_on, c.site_name, c.product_name, c.entitlement_id))


def _repeated(db: Session, given: dict[str, Entitlement], wanted: dict[str, int], until: dt.date, why: str) -> bool:
    """Whether this very grace is saved already: the second press of one button."""
    person_id = context.current_actor().person_id
    if set(given) != set(wanted) or any(g.end_date != until or g.created_by != person_id for g in given.values()):
        return False
    details = db.scalars(select(Event.detail).where(
        Event.kind == "grace_given", Event.actor_id == person_id, Event.manager_reason == why))
    return any({line["entitlement_id"] for line in detail["lines"]} == set(wanted) for detail in details)


def give(db: Session, wanted: dict[str, int], until: dt.date, reason: str) -> None:
    """Grace until `until` for these covers, cover id to the version seen. They are of one contract (or one free first
    year) and end on one day, so that one date and one reason are true of all of them. All or none."""
    why = reason.strip()
    if not why:
        raise deals.Refused("reason is needed")
    line_ids = dict(db.execute(select(Entitlement.id, Entitlement.client_product_id)
                               .where(Entitlement.id.in_(wanted))).all())
    if not wanted or len(line_ids) != len(wanted):
        raise UnknownCover
    owners = set(clients.line_clients(db, set(line_ids.values())).values())
    if len(owners) != 1:
        raise deals.Refused("not one client")
    client_id = owners.pop()
    clients.lock_client(db, client_id)  # before looking: the second of two presses at once waits for the first
    sources = list(db.scalars(select(Entitlement).where(Entitlement.id.in_(wanted)).order_by(Entitlement.id)
                              .with_for_update().execution_options(populate_existing=True)))
    given = _given(db, list(wanted))
    if given:
        if _repeated(db, given, wanted, until, why):
            return
        raise deals.Refused("grace already given")
    for source in sources:
        if source.version != wanted[source.id]:
            raise ChangedCover(source.id)
    in_use = set(clients.lines_in_use(db, client_id))
    if not all(_can_have_grace(source) and source.client_product_id in in_use for source in sources):
        raise deals.Refused("no grace for this cover")
    if len({source.end_date for source in sources}) != 1:
        raise deals.Refused("different end dates")
    agreements = _agreements(db, sources)
    contracts = {agreements.get(source.agreement_line_id) for source in sources}
    if len(contracts) != 1:
        raise deals.Refused("not one contract")

    lines = clients.cover_lines(db, {source.client_product_id for source in sources})
    graces = []
    for source in sources:
        line, start = lines[source.client_product_id], source.end_date + dt.timedelta(days=1)
        today = today_in(line.time_zone)
        if not _in_time(source, today):
            raise deals.Refused("not the time for grace")
        if not max(start, today) <= until <= _latest(source):
            raise deals.Refused("grace date not allowed")
        renewal = _renewal(db, source, line)
        if _renewed_at_once(renewal, source):
            raise deals.Refused("already renewed")
        guard_site_id, guard_from = deals._guard_of(line, until)
        grace = Entitlement(client_product_id=source.client_product_id, site_id=source.site_id,
                            product_id=source.product_id, guard_site_id=guard_site_id, guard_from=guard_from,
                            kind="grace", grace_for_id=source.id, start_date=start, end_date=until,
                            covered_from=start, status="active", created_by=context.current_actor().person_id)
        if renewal is not None:
            cap_grace([grace], line, renewal)
        graces.append(grace)
    _record(db, client_id, contracts.pop(), sources, graces, until, why)


def _record(db: Session, client_id: str, contract: tuple[str, str] | None, sources: list[Entitlement],
            graces: list[Entitlement], until: dt.date, why: str) -> None:
    """Saves the grace as one decision, with the facts as they are now. Its contract (`contract`: id and number; none
    for a free first year) moves to a new version, so a screen that showed it before is told."""
    agreement_id, number = contract or (None, None)
    places = clients.places(db, [source.client_product_id for source in sources])
    detail: dict = {}
    with events.decision(db, "grace_given", why, detail=detail, client_id=client_id, agreement_id=agreement_id):
        if agreement_id is not None:
            version = db.scalar(select(Agreement.version).where(Agreement.id == agreement_id).with_for_update())
            changes.touch_agreement(db, agreement_id, version)
        db.add_all(graces)
        db.flush()
        detail.update({
            "number": number, "client_name": clients.client_names(db, [client_id])[client_id], "until": until,
            "lines": [{"line_id": source.agreement_line_id, "entitlement_id": source.id, "grace_id": grace.id,
                       "site_id": places[source.client_product_id].site_id,
                       "site_name": places[source.client_product_id].site_name,
                       "product_id": places[source.client_product_id].product_id,
                       "product_name": places[source.client_product_id].product_name,
                       "ends_on": source.end_date, "end_date": grace.end_date}
                      for source, grace in zip(sources, graces)]})
