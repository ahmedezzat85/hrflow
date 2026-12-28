"""Starting the waiting cover of a contract (CON-3a): the one way for early release (CON-5a), the import (CON-9b) and,
from BIL-3, payment."""
import datetime as dt
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.clients import api as clients
from app.contracts.cover import covers, today_in
from app.contracts.models import Agreement, AgreementLine, Entitlement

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
    `day` (empty: today at each site), or from the start date when that is later. End dates never move.

    It takes the client's lock and the contract's, and the caller commits. `seen_version`: the contract as the person
    saw it; another version raises StaleDataError. Do not call changes.touch_agreement before: this does it. Nothing
    waiting (also a second call) changes nothing.

    A release is a manager's decision: call inside events.decision(db, "released", reason, ...), or the audit refuses
    it. The events are the caller's to write.
    """
    if start_kind not in STARTS_BY:
        raise ValueError(f"cover does not start by {start_kind}")
    client_id = db.scalar(select(Agreement.client_id).where(Agreement.id == agreement_id))
    if client_id is None:
        raise CannotStart("no such contract")
    clients.lock_client(db, client_id)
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
        _cap_grace(db, line, cover)
        started.append(cover.id)
    db.flush()
    return Started(tuple(started), tuple(expired))


def _cap_grace(db: Session, line: clients.CoverLine, renewal: Entitlement) -> None:
    """A renewal replaces grace of the same product at the same site from the day it covers. Grace never comes back."""
    last_day = renewal.covered_from - dt.timedelta(days=1)
    for found in covers(db, line.family):
        grace = found.row
        if (grace.kind == "grace" and grace.status != "cancelled" and grace.grace_for_id != renewal.id
                and grace.start_date <= renewal.end_date and found.last_day >= renewal.covered_from):
            grace.capped_on = last_day
