"""Starting the waiting cover of a contract (CON-3a): the one way for early release (CON-5a), the import (CON-9b) and,
from BIL-3, payment."""
import datetime as dt
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from platform_kit import context

from app.clients import api as clients
from app.contracts.cover import today_in
from app.contracts.models import (STANDING_KINDS, Agreement, AgreementLine, Entitlement, ManagerRequest,
                                  ManagerRequestTarget)

STARTS_BY = ("release", "payment", "paid_outside")


_listeners: list = []


def on_cover_started(listener) -> None:
    """`listener(db, agreement_id, start_kind)` is called in the transaction that starts cover. The desk registers one,
    because work on a ticket may wait for the money: contracts never calls desk itself."""
    if listener not in _listeners:
        _listeners.append(listener)


class CannotStart(Exception):
    """Only an agreed or active contract has cover to start."""


@dataclass(frozen=True)
class Started:
    started: tuple[str, ...]  # entitlement ids
    expired: tuple[str, ...]  # still waiting: their end date had passed


def start_cover(db: Session, agreement_id: str, *, start_kind: str, day: dt.date | None = None,
                line_ids=None, seen_version: int | None = None) -> Started:
    """Makes the contract's waiting cover active; the whole contract, or the given agreement lines. It is covered from
    today at each site, or from the start date when that is later. End dates never move.

    `day`: only for payment and paid outside, the day the money came; cover is then from that day, and whether it had
    already ended is judged on that day. A release is always today (a `day` is refused).

    It takes the client's lock and the contract's, and the caller commits. `seen_version`: the contract as the person
    saw it; another version raises StaleDataError. Do not call changes.touch_agreement before: this does it. Nothing
    waiting (also a second call) changes nothing.

    A release is a manager's decision: call inside events.decision(db, "released", reason, ...), or the audit refuses
    it. The events are the caller's to write.
    """
    if start_kind not in STARTS_BY:
        raise ValueError(f"cover does not start by {start_kind}")
    if start_kind == "release" and day is not None:
        raise ValueError("a release covers from today; no day can be given")
    client_id = db.scalar(select(Agreement.client_id).where(Agreement.id == agreement_id))
    if client_id is None:
        raise CannotStart("no such contract")
    clients.lock_client(db, client_id)
    db.flush()  # the locked reads below refresh rows: what the caller changed must be saved first
    agreement = db.scalar(select(Agreement).where(Agreement.id == agreement_id).with_for_update()
                          .execution_options(populate_existing=True))
    if agreement.client_id != client_id:  # moved to another client while we waited (CON-12)
        raise StaleDataError("the contract was changed meanwhile")
    if seen_version is not None and agreement.version != seen_version:
        raise StaleDataError("the contract was changed meanwhile")
    if agreement.status not in ("agreed", "active"):
        raise CannotStart(f"the contract is {agreement.status}")

    wanted = select(Entitlement).join(AgreementLine, AgreementLine.id == Entitlement.agreement_line_id).where(
        AgreementLine.agreement_id == agreement_id, AgreementLine.state == "live", Entitlement.status == "waiting")
    if line_ids is not None:
        wanted = wanted.where(AgreementLine.id.in_(set(line_ids)))
    waiting = db.scalars(wanted.order_by(Entitlement.id).with_for_update(of=Entitlement)
                         .execution_options(populate_existing=True)).all()
    lines = clients.cover_lines(db, {cover.client_product_id for cover in waiting})

    # All the grace a renewal could replace: read once, locked and fresh, before any cover is changed.
    renewed = {member for cover in waiting if cover.kind in STANDING_KINDS
               for member in lines[cover.client_product_id].family}
    graces = db.scalars(select(Entitlement).where(
        Entitlement.client_product_id.in_(renewed), Entitlement.kind == "grace", Entitlement.status != "cancelled")
        .order_by(Entitlement.id).with_for_update().execution_options(populate_existing=True)).all()
    asked = _asked_about(graces)

    started, expired = [], []
    for cover in waiting:
        line = lines[cover.client_product_id]
        covered_from = max(cover.start_date, day or today_in(line.time_zone))
        if covered_from > cover.end_date:
            expired.append(cover.id)
            continue
        if not started:  # the screen that showed the contract before is told (changes.touch_agreement)
            agreement.status = "active"
            agreement.updated_at = dt.datetime.now(dt.timezone.utc)
        cover.status = "active"
        cover.covered_from = cover.covered_from or covered_from  # the first activation is never overwritten
        cover.start_kind = start_kind
        cover.released_early = start_kind == "release"
        if cover.kind in STANDING_KINDS:  # work for one ticket replaces nothing
            cap_grace(graces, line, cover)
        started.append(cover.id)
    db.flush()
    _ask_again(db, graces, asked)
    if started:
        for listener in _listeners:
            listener(db, agreement_id, start_kind)
    return Started(tuple(started), tuple(expired))


def _standing_active(db: Session, line_ids: set[str]) -> list[Entitlement]:
    return list(db.scalars(select(Entitlement).where(
        Entitlement.client_product_id.in_(line_ids), Entitlement.status == "active",
        Entitlement.kind.in_(STANDING_KINDS)).order_by(Entitlement.covered_from, Entitlement.id)))


def cap_graces(db: Session, line_ids) -> None:
    """The same rule for cover that did not start through `start_cover`: at these product lines, grace ends where
    standing cover that is active begins, whichever of the two was saved first. The caller holds the client's lock."""
    lines = clients.cover_lines(db, set(line_ids))
    family = {member for line in lines.values() for member in line.family}
    saved = _standing_active(db, family)
    graces = db.scalars(select(Entitlement).where(
        Entitlement.client_product_id.in_(family), Entitlement.kind == "grace", Entitlement.status != "cancelled")
        .order_by(Entitlement.id).with_for_update()).all()
    asked = _asked_about(graces)
    for line in lines.values():
        for renewal in saved:
            if renewal.client_product_id in line.family:
                cap_grace(graces, line, renewal)
    db.flush()
    _ask_again(db, graces, asked)


def _asked_about(graces: list[Entitlement]) -> dict[str, tuple]:
    """Each grace that waits for a manager, as it is before any cap."""
    return {g.id: (g.version, g.capped_on) for g in graces if g.status == "pending_approval"}


def _ask_again(db: Session, graces: list[Entitlement], before: dict[str, tuple]) -> None:
    """Call after the caps are saved. A cap on grace that waits for a manager changes what accepting it gives, and its
    request can no longer be answered as asked."""
    capped = {g.id: g for g in graces if g.id in before and g.capped_on != before[g.id][1]}
    ask_again(db, capped, {cover_id: before[cover_id][0] for cover_id in capped}, kinds=("grace",),
              why="asked again: a renewal shortened the grace")


def ask_again(db: Session, covers: dict[str, Entitlement], before: dict[str, int], *, kinds: tuple[str, ...], why: str,
              always: bool = False) -> None:
    """Closes each open request that names one of `covers` and asks it again, so that a screen that showed the old one
    is told. What was asked about is add only; in the new one only a cover that nothing changed but what the caller just
    did (`before`: its version until then) is brought up to date, and whatever else was out of date stays so.
    `always`: also when nothing can be brought up to date. The caller holds the client's lock and has saved the covers."""
    if not covers:
        return
    named = select(ManagerRequestTarget.request_id).where(ManagerRequestTarget.entitlement_id.in_(covers))
    for old in db.scalars(select(ManagerRequest).where(
            ManagerRequest.id.in_(named), ManagerRequest.status == "open", ManagerRequest.kind.in_(kinds))
            .order_by(ManagerRequest.id).with_for_update().execution_options(populate_existing=True)).all():
        targets = db.scalars(select(ManagerRequestTarget).where(ManagerRequestTarget.request_id == old.id)).all()
        fresh = {t.entitlement_id: covers[t.entitlement_id].version for t in targets
                 if t.entitlement_id in covers and t.entitlement_version == before[t.entitlement_id]
                 and (t.proposed_start, t.proposed_end)
                 == (covers[t.entitlement_id].start_date, covers[t.entitlement_id].end_date)}
        if not fresh and not always:
            continue
        actor = context.current_actor()
        old.status, old.answered_at = "closed", dt.datetime.now(dt.timezone.utc)
        old.answered_by = actor.person_id or old.asked_by
        old.answer_reason = why
        db.flush()  # one open request for a contract and kind
        new = ManagerRequest(id=str(uuid.uuid4()), kind=old.kind, agreement_id=old.agreement_id, reason=old.reason,
                             asked_by=old.asked_by, asked_at=old.asked_at)
        db.add(new)
        db.flush()
        db.add_all(ManagerRequestTarget(
            request_id=new.id, entitlement_id=t.entitlement_id,
            entitlement_version=fresh.get(t.entitlement_id, t.entitlement_version),
            proposed_start=t.proposed_start, proposed_end=t.proposed_end) for t in targets)
        db.flush()


def cap_grace(graces: list[Entitlement], line: clients.CoverLine, renewal: Entitlement) -> None:
    """A renewal replaces grace of the same product at the same site from the day it covers. Grace never comes back."""
    for grace in graces:
        if first := _replaces(grace, line, renewal, renewal.covered_from):
            grace.capped_on = first - dt.timedelta(days=1)


def _replaces(grace: Entitlement, line: clients.CoverLine, renewal: Entitlement,
              covered_from: dt.date) -> dt.date | None:
    """The first day of the grace that the renewal replaces; None: none. Across joined sites (CON-12) a renewal counts
    only from the day both are one place: days before it, and cover that ended before it, take nothing from a grace."""
    if grace.client_product_id not in line.family or grace.grace_for_id == renewal.id:
        return None
    first = max(covered_from, line.shared_from(grace.client_product_id, renewal.client_product_id))
    if renewal.end_date is not None and max(first, grace.start_date) > renewal.end_date:
        return None
    return first if min(grace.end_date, grace.capped_on or dt.date.max) >= first else None


def grace_last_days(db: Session, graces: list[Entitlement],
                    starting: list[Entitlement] = ()) -> dict[str, dt.date]:
    """The last day each grace would count if it were given now, together with the waiting cover `starting`, from its
    own first day. A day before the grace's start: it would give nothing."""
    lines = clients.cover_lines(db, {grace.client_product_id for grace in graces})
    return last_days_among(lines, standing_active(db, lines), graces, starting)


def standing_active(db: Session, lines: dict[str, clients.CoverLine]) -> list[Entitlement]:
    """The standing cover that is active at these lines' products and sites, for `last_days_among`."""
    return _standing_active(db, {member for line in lines.values() for member in line.family})


def last_days_among(lines: dict[str, clients.CoverLine], active: list[Entitlement], graces: list[Entitlement],
                    starting: list[Entitlement] = ()) -> dict[str, dt.date]:
    """`grace_last_days` from what is already read, for a list of many requests. Reads nothing."""
    renewals = [(r, r.covered_from) for r in active]
    renewals += [(r, r.start_date) for r in starting if r.kind in STANDING_KINDS]
    last = {}
    for grace in graces:
        line = lines[grace.client_product_id]
        ends = [day - dt.timedelta(days=1) for r, first in renewals
                if r.client_product_id in line.family and (day := _replaces(grace, line, r, first))]
        last[grace.id] = min(grace.end_date, grace.capped_on or dt.date.max, *ends)
    return last
