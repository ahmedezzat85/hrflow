"""CON-5b: a manager ends cover before its date, for a whole contract or for some of its lines, or cancels a contract
that never started. **All the rules for it are here.**

Only lines that still count today (cover or grace) can be chosen; what is over is never touched. With `last_day` as the
last covered day (today at the site, or later), for each chosen line:

- cover that has started by then ends on `last_day` (one that already ends sooner does not change);
- cover that has not started by then (waiting, or released for a later day) is cancelled and its line set aside;
- its grace ends the same day, and grace that would start later is cancelled.

Earlier days stay covered, and the contract's dates and total do not change: a refund is Finance's to record. A
contract left with no cover at all is **cancelled**. One ended as a whole otherwise stays active and keeps the last day
it really counts, which later reductions lower and later grace cannot pass (app/contracts/grace.py).
An open request about cover that changes is closed. Ending the whole contract or cancelling it tells Finance about
the invoice requests that are still out (`billing.cancelled`, BIL-2b). If a site's day turns over while the decision is being saved, all
of it is refused. The caller commits; a refusal leaves nothing behind.
"""
import datetime as dt
from collections.abc import Collection
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from platform_kit import context

from app.clients import api as clients
from app.contracts import billing, changes, deals, events
from app.contracts.cover import DayChanged, today_in
from app.contracts.models import Agreement, AgreementLine, Entitlement, ManagerRequest, ManagerRequestTarget

RUNNING = ("agreed", "active")


@dataclass(frozen=True)
class Endable:
    line_id: str
    site_name: str
    product_name: str
    ends_on: dt.date  # the last day it counts now, grace included
    starts_on: dt.date | None  # None: not released or paid. An end before this day cancels the line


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

    def grace_ends_on(self) -> dt.date | None:
        if self.grace is None or self.grace.status == "cancelled":
            return None
        return min(self.grace.end_date, self.grace.capped_on or dt.date.max)

    def ends_on(self) -> dt.date:
        return max(self.cover.end_date, self.grace_ends_on() or self.cover.end_date)

    def counts(self) -> bool:
        """Still counts today or later: what can be ended."""
        return self.ends_on() >= self.today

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
    # Each zone's day is read once: two lines of one zone must not be judged on different days.
    days = {zone: today_in(zone) for zone in {place.time_zone for place in places.values()}}
    return [_Line(line, places[cover.client_product_id], days[places[cover.client_product_id].time_zone], cover,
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


def _cutoff(found: _Line, last_day: dt.date | None) -> dt.date:
    """The last day the cover may count. `last_day` None: nothing has started, so all of it is cancelled."""
    return last_day or found.today - dt.timedelta(days=1)


def _changes(found: _Line, last_day: dt.date | None) -> bool:
    cutoff = _cutoff(found, last_day)
    return not found.started(cutoff) or found.ends_on() > cutoff


def _end_line(found: _Line, last_day: dt.date | None) -> None:
    cover, grace, cutoff = found.cover, found.grace, _cutoff(found, last_day)
    now, grace_ends = dt.datetime.now(dt.timezone.utc), found.grace_ends_on()
    if not found.started(cutoff):
        _cancel_cover(cover, "contract_cancelled")
        found.line.state = "void"
        if grace_ends is not None:
            grace.ended_early_at = now
            _cancel_cover(grace, "contract_cancelled")
        return
    if cutoff < cover.end_date:
        cover.end_date, cover.ended_early_at = cutoff, now
        cover.guard_site_id, cover.guard_from = deals.guard_of(found.place, cutoff)
    if grace_ends is not None and grace_ends > cutoff:
        grace.ended_early_at = now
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


def _ended_early(found: _Line) -> bool:
    """A manager ended its cover, or, after the cover's own end, its grace."""
    if found.cover.ended_early_at is not None:
        return True
    return found.cover.end_date < found.today and found.grace is not None and found.grace.ended_early_at is not None


def _record(found: _Line, place: clients.Place, ends_before: dt.date, grace_before: dt.date | None) -> dict:
    """What happened to one line, for the history. `old_end_date` and `end_date`: the last day that counted and counts,
    grace included. A cancelled line keeps its cover's own end."""
    cancelled = found.cover.status == "cancelled"
    said = {"line_id": found.line.id, "entitlement_id": found.cover.id, "site_id": place.site_id,
            "site_name": place.site_name, "product_id": place.product_id, "product_name": place.product_name,
            "old_end_date": ends_before, "end_date": found.cover.end_date if cancelled else found.ends_on(),
            "cancelled": cancelled}
    if grace_before is not None and grace_before != found.grace_ends_on():
        said["grace"] = {"grace_id": found.grace.id, "old_end_date": grace_before, "end_date": found.grace_ends_on(),
                         "cancelled": found.grace.status == "cancelled", "ended_at": found.grace.ended_early_at}
    return said


def _apply(db: Session, agreement: Agreement, chosen: list[_Line], every: list[_Line], last_day: dt.date | None,
           why: str, *, whole: bool) -> None:
    changed = [found for found in chosen if _changes(found, last_day)]
    if not changed and last_day is not None:  # a contract without any cover can still be cancelled
        raise deals.Refused("nothing to end")
    dropped = {found.cover.id for found in changed if not found.started(_cutoff(found, last_day))}
    # Cover that waited until it was over never was any.
    left = any(found.cover.id not in dropped and (found.cover.covered_from or found.counts()) for found in every)
    if not left:
        changed += [found for found in every if found not in changed]
    places = clients.places(db, [found.cover.client_product_id for found in changed])
    client_name = clients.client_names(db, [agreement.client_id])[agreement.client_id]
    detail: dict = {}
    person_id, now = context.current_actor().person_id, dt.datetime.now(dt.timezone.utc)
    with events.decision(db, "cover_ended" if left else "contract_cancelled", why, detail=detail,
                         client_id=agreement.client_id, agreement_id=agreement.id):
        before = {found.cover.id: (found.ends_on(), found.grace_ends_on()) for found in changed}
        for found in changed:
            _end_line(found, last_day)
        if not left:
            # Also a line that never had cover: its claim on the line it renews is given free.
            for line in db.scalars(select(AgreementLine).where(AgreementLine.agreement_id == agreement.id,
                                                               AgreementLine.state == "live")):
                line.state = "void"
            agreement.status, agreement.closed_reason = "cancelled", why
            agreement.closed_at, agreement.closed_by = now, person_id
            agreement.end_scheduled_on = agreement.end_scheduled_at = agreement.end_scheduled_by = None
        elif whole or agreement.end_scheduled_on is not None:
            real = max(found.ends_on() for found in every
                       if found.cover.status != "cancelled" and found.cover.covered_from)
            if agreement.end_scheduled_on is None or real < agreement.end_scheduled_on:
                agreement.end_scheduled_on = real
                agreement.end_scheduled_at, agreement.end_scheduled_by = now, person_id
        _close_requests(db, [c.id for f in changed for c in (f.cover, f.grace) if c is not None], why)
        detail.update({
            "number": agreement.number, "client_name": client_name, "whole": whole, "last_day": last_day,
            "lines": [_record(f, places[f.cover.client_product_id], *before[f.cover.id]) for f in changed]})
    # Ending some lines says nothing to Finance, until no line that still counts is left as it was agreed.
    if whole or not left or all(_ended_early(found) for found in every
                                if found.cover.status != "cancelled" and found.counts()):
        billing.tell_cancelled(db, agreement, why)
    # The last thing before the caller saves, the event written too: the day all was decided by must still be that day.
    # Raising here makes the caller roll the whole transaction back.
    if any(today_in(zone) != day for zone, day in {(found.place.time_zone, found.today) for found in every}):
        raise DayChanged


def end_early(db: Session, agreement_id: str, version: int, last_day: dt.date, reason: str,
              line_ids: Collection[str] | None = None) -> None:
    """Ends the cover of the whole contract, or of `line_ids`, with `last_day` as the last covered day."""
    why = _why(reason)
    agreement = _open(db, agreement_id, version)
    every = _lines(db, agreement_id, lock=True)
    running = [found for found in every if found.counts()]
    wanted = {found.line.id for found in running} if line_ids is None else set(line_ids)
    if wanted - {found.line.id for found in every}:
        raise deals.Refused("unknown line")
    chosen = [found for found in running if found.line.id in wanted]
    if not chosen or len(chosen) != len(wanted):
        raise deals.Refused("nothing to end")
    if any(last_day < found.today for found in chosen):
        raise deals.Refused("date before today")
    if last_day > max(found.ends_on() for found in chosen):
        raise deals.Refused("date after the end")
    _apply(db, agreement, chosen, every, last_day, why, whole=len(chosen) == len(running))


def cancel(db: Session, agreement_id: str, version: int, reason: str) -> None:
    """Cancels a contract none of whose cover has started."""
    why = _why(reason)
    agreement = _open(db, agreement_id, version)
    every = _lines(db, agreement_id, lock=True)
    if any(found.started(found.today) for found in every):
        raise deals.Refused("cover has started")
    _apply(db, agreement, every, every, None, why, whole=True)


def state(db: Session, agreement_id: str) -> EndState:
    """What the screens need to offer either. It changes nothing."""
    agreement = db.get(Agreement, agreement_id)
    if agreement is None:
        raise deals.UnknownAgreement
    every = _lines(db, agreement_id) if agreement.status in RUNNING else []
    open_ones = [found for found in every if found.counts()]
    places = {line.id: place for line, place in deals.lines_of(db, agreement_id)}
    lines = sorted((Endable(f.line.id, places[f.line.id].site_name, places[f.line.id].product_name, f.ends_on(),
                            f.cover.covered_from)
                    for f in open_ones), key=lambda e: (e.site_name, e.product_name, e.line_id))
    return EndState(agreement.version, max((f.today for f in open_ones), default=None),
                    agreement.status in RUNNING and not any(f.started(f.today) for f in every), lines)
