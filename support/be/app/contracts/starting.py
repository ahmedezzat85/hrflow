"""Starting the waiting cover of a contract (CON-3a): the one way for early release (CON-5a), the import (CON-9b) and,
from BIL-3, payment."""
import datetime as dt
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.clients import api as clients
from app.contracts.cover import today_in
from app.contracts.models import STANDING_KINDS, Agreement, AgreementLine, Entitlement

STARTS_BY = ("release", "payment", "paid_outside")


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
    for line in lines.values():
        for renewal in saved:
            if renewal.client_product_id in line.family:
                cap_grace(graces, line, renewal)
    db.flush()


def cap_grace(graces: list[Entitlement], line: clients.CoverLine, renewal: Entitlement) -> None:
    """A renewal replaces grace of the same product at the same site from the day it covers. Grace never comes back.

    Grace that still waits for a manager is left as it was asked about, so it can still be answered; accepting it
    caps it (answering.py)."""
    for grace in graces:
        if grace.status != "pending_approval" and _replaces(grace, line, renewal):
            grace.capped_on = renewal.covered_from - dt.timedelta(days=1)


def _replaces(grace: Entitlement, line: clients.CoverLine, renewal: Entitlement) -> bool:
    return (grace.client_product_id in line.family and grace.grace_for_id != renewal.id
            and (renewal.end_date is None or grace.start_date <= renewal.end_date)
            and min(grace.end_date, grace.capped_on or dt.date.max) >= renewal.covered_from)


def grace_last_days(db: Session, graces: list[Entitlement]) -> dict[str, dt.date]:
    """The last day each grace would count if it were given now. A day before its start: it would give nothing."""
    lines = clients.cover_lines(db, {grace.client_product_id for grace in graces})
    saved = _standing_active(db, {member for line in lines.values() for member in line.family})
    last = {}
    for grace in graces:
        line = lines[grace.client_product_id]
        ends = [r.covered_from - dt.timedelta(days=1) for r in saved
                if r.client_product_id in line.family and _replaces(grace, line, r)]
        last[grace.id] = min(grace.end_date, grace.capped_on or dt.date.max, *ends)
    return last
