"""CON-5b: a manager ends cover before its date, for a whole contract or for some of its lines, or cancels a contract
that never started. **All the rules for it are here.**

With `last_day` as the last covered day (today at the site, or later), for each chosen line:

- cover that is over is left as it is;
- cover that has started by then ends on `last_day` (one that already ends sooner does not change);
- cover that has not started by then (waiting, or released for a later day) is cancelled and its line set aside;
- its grace ends the same day, and grace that would start later is cancelled.

Earlier days stay covered, and the contract's dates and total do not change: a refund is Finance's to record. A
contract left with no cover at all is **cancelled**; one ended as a whole otherwise stays active and keeps its last day.
An open request about cover that changes is closed. The caller commits; a refusal leaves nothing behind.
"""
import datetime as dt
from collections.abc import Collection
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from platform_kit import context

from app.clients import api as clients
from app.contracts import changes, deals, events
from app.contracts.cover import today_in
from app.contracts.models import Agreement, AgreementLine, Entitlement, ManagerRequest, ManagerRequestTarget

RUNNING = ("agreed", "active")


@dataclass(frozen=True)
class Endable:
    line_id: str
    site_name: str
    product_name: str
    ends_on: dt.date  # the last day it counts now, grace included


@dataclass(frozen=True)
class EndState:
    version: int  # of the contract: sent back with the decision
    earliest_day: dt.date | None  # the first day that may be chosen for all of `lines`
    can_cancel: bool  # nothing has started: the contract can be cancelled without a date
    lines: list[Endable]


@dataclass
class _Line:
    line: AgreementLine
    place: clients.CoverLine
    today: dt.date
    cover: Entitlement
    grace: Entitlement | None

    def ends_on(self) -> dt.date:
        ends = self.cover.end_date
        if self.grace is not None:
            ends = max(ends, min(self.grace.end_date, self.grace.capped_on or dt.date.max))
        return ends

    def started(self, by: dt.date) -> bool:
        return self.cover.covered_from is not None and self.cover.covered_from <= by


def _lines(db: Session, agreement_id: str, *, lock: bool = False) -> list[_Line]:
    """The contract's live lines that have cover, with their grace."""
    wanted = (select(AgreementLine, Entitlement)
              .join(Entitlement, Entitlement.agreement_line_id == AgreementLine.id)
              .where(AgreementLine.agreement_id == agreement_id, AgreementLine.state == "live",
                     Entitlement.status != "cancelled").order_by(Entitlement.id))
    if lock:
        wanted = wanted.with_for_update(of=Entitlement).execution_options(populate_existing=True)
    rows = db.execute(wanted).all()
    graces_wanted = select(Entitlement).where(
        Entitlement.grace_for_id.in_([cover.id for _, cover in rows]), Entitlement.status != "cancelled"
    ).order_by(Entitlement.id)
    if lock:
        graces_wanted = graces_wanted.with_for_update().execution_options(populate_existing=True)
    graces = {grace.grace_for_id: grace for grace in db.scalars(graces_wanted)}
    places = clients.cover_lines(db, {cover.client_product_id for _, cover in rows})
    return [_Line(line, places[cover.client_product_id], today_in(places[cover.client_product_id].time_zone), cover,
                  graces.get(cover.id)) for line, cover in rows]


def _open(db: Session, agreement_id: str, version: int) -> Agreement:
    """The contract as the person saw it, with its client and itself locked, moved to its next version."""
    client_id = db.scalar(select(Agreement.client_id).where(Agreement.id == agreement_id))
    if client_id is None:
        raise deals.UnknownAgreement
    clients.lock_client(db, client_id)
    agreement = changes.touch_agreement(db, agreement_id, version)
    if agreement.status not in RUNNING:
        raise deals.Refused("wrong status")
    return agreement


def _why(reason: str) -> str:
    why = reason.strip()
    if not why:
        raise deals.Refused("reason is needed")
    return why


def _cancel_cover(cover: Entitlement, kind: str) -> None:
    cover.status, cover.cancel_kind = "cancelled", kind
    if kind == "ended_early":
        cover.ended_early_at = dt.datetime.now(dt.timezone.utc)


def _cutoff(found: _Line, last_day: dt.date | None) -> dt.date:
    """The last day the cover may count. `last_day` None: nothing has started, so all of it is cancelled."""
    return last_day or found.today - dt.timedelta(days=1)


def _changes(found: _Line, last_day: dt.date | None) -> bool:
    cutoff = _cutoff(found, last_day)
    return not found.started(cutoff) or found.ends_on() > cutoff


def _end_line(found: _Line, last_day: dt.date | None) -> None:
    cover, grace, cutoff = found.cover, found.grace, _cutoff(found, last_day)
    if not found.started(cutoff):
        _cancel_cover(cover, "contract_cancelled")
        found.line.state = "void"
        if grace is not None:
            _cancel_cover(grace, "contract_cancelled")
        return
    if cutoff < cover.end_date:
        cover.end_date, cover.ended_early_at = cutoff, dt.datetime.now(dt.timezone.utc)
        cover.guard_site_id, cover.guard_from = deals._guard_of(found.place, cutoff)
    if grace is not None and min(grace.end_date, grace.capped_on or dt.date.max) > cutoff:
        if grace.start_date > cutoff:
            _cancel_cover(grace, "ended_early")
        else:
            grace.capped_on = cutoff


def _close_requests(db: Session, cover_ids: Collection[str], why: str) -> None:
    """Open requests about cover that changed: nothing is left to answer as it was asked."""
    named = select(ManagerRequestTarget.request_id).where(ManagerRequestTarget.entitlement_id.in_(cover_ids))
    for request in db.scalars(select(ManagerRequest).where(ManagerRequest.id.in_(named),
                                                           ManagerRequest.status == "open").with_for_update()):
        request.status, request.answer_reason = "closed", why
        request.answered_by = context.current_actor().person_id
        request.answered_at = dt.datetime.now(dt.timezone.utc)


def _apply(db: Session, agreement: Agreement, chosen: list[_Line], every: list[_Line], last_day: dt.date | None,
           why: str) -> None:
    changed = [found for found in chosen if _changes(found, last_day)]
    if not changed and last_day is not None:  # a contract without any cover can still be cancelled
        raise deals.Refused("nothing to end")
    whole = len(chosen) == len(every)
    left = len(every) > sum(not found.started(_cutoff(found, last_day)) for found in changed)
    places = clients.places(db, [found.cover.client_product_id for found in changed])
    client_name = clients.client_names(db, [agreement.client_id])[agreement.client_id]
    detail: dict = {}
    with events.decision(db, "cover_ended" if left else "contract_cancelled", why, detail=detail,
                         client_id=agreement.client_id, agreement_id=agreement.id):
        before = {found.cover.id: found.cover.end_date for found in changed}
        for found in changed:
            _end_line(found, last_day)
        if not left:
            # Also a line that never had cover: its claim on the line it renews is given free.
            for line in db.scalars(select(AgreementLine).where(AgreementLine.agreement_id == agreement.id,
                                                               AgreementLine.state == "live")):
                line.state = "void"
            agreement.status, agreement.closed_reason = "cancelled", why
            agreement.closed_at = dt.datetime.now(dt.timezone.utc)
            agreement.closed_by = context.current_actor().person_id
            agreement.end_scheduled_on = agreement.end_scheduled_at = agreement.end_scheduled_by = None
        elif whole:
            agreement.end_scheduled_on = last_day
            agreement.end_scheduled_at = dt.datetime.now(dt.timezone.utc)
            agreement.end_scheduled_by = context.current_actor().person_id
        _close_requests(db, [c.id for f in changed for c in (f.cover, f.grace) if c is not None], why)
        detail.update({
            "number": agreement.number, "client_name": client_name, "whole": whole, "last_day": last_day,
            "lines": [{"line_id": f.line.id, "entitlement_id": f.cover.id,
                       "site_id": places[f.cover.client_product_id].site_id,
                       "site_name": places[f.cover.client_product_id].site_name,
                       "product_id": places[f.cover.client_product_id].product_id,
                       "product_name": places[f.cover.client_product_id].product_name,
                       "old_end_date": before[f.cover.id], "end_date": f.cover.end_date,
                       "cancelled": f.cover.status == "cancelled"} for f in changed]})


def end_early(db: Session, agreement_id: str, version: int, last_day: dt.date, reason: str,
              line_ids: Collection[str] | None = None) -> None:
    """Ends the cover of the whole contract, or of `line_ids`, with `last_day` as the last covered day."""
    why = _why(reason)
    agreement = _open(db, agreement_id, version)
    every = _lines(db, agreement_id, lock=True)
    wanted = {found.line.id for found in every} if line_ids is None else set(line_ids)
    chosen = [found for found in every if found.line.id in wanted]
    if not chosen or len(chosen) != len(wanted):
        raise deals.Refused("unknown line")
    if any(last_day < found.today for found in chosen):
        raise deals.Refused("date before today")
    _apply(db, agreement, chosen, every, last_day, why)


def cancel(db: Session, agreement_id: str, version: int, reason: str) -> None:
    """Cancels a contract none of whose cover has started."""
    why = _why(reason)
    agreement = _open(db, agreement_id, version)
    every = _lines(db, agreement_id, lock=True)
    if any(found.started(found.today) for found in every):
        raise deals.Refused("cover has started")
    _apply(db, agreement, every, every, None, why)


def state(db: Session, agreement_id: str) -> EndState:
    """What the screens need to offer either. It changes nothing."""
    agreement = db.get(Agreement, agreement_id)
    if agreement is None:
        raise deals.UnknownAgreement
    every = _lines(db, agreement_id) if agreement.status in RUNNING else []
    open_ones = [found for found in every if found.ends_on() >= found.today]
    places = {line.id: place for line, place in deals.lines_of(db, agreement_id)}
    lines = sorted((Endable(f.line.id, places[f.line.id].site_name, places[f.line.id].product_name, f.ends_on())
                    for f in open_ones), key=lambda e: (e.site_name, e.product_name, e.line_id))
    return EndState(agreement.version, max((f.today for f in open_ones), default=None),
                    agreement.status in RUNNING and not any(f.started(f.today) for f in every), lines)
