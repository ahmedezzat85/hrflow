"""Early release (CON-5a): a manager starts a contract's waiting cover before payment, or an officer asks for it.

A release covers **everything that waits** on the contract: the whole contract the first time, later the lines added
since. A request is **accepted** only when every cover it names is still waiting, as the person asking saw it, and can
still be released; answering "release" then releases exactly those. A release that does not name the request closes it
when it no longer holds. "Keep waiting" answers a request and changes no cover.

Each function takes the client's lock, then the contract's, and only then changes anything. The caller commits; a
refusal leaves nothing behind.
"""
import datetime as dt
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from platform_kit import context

from app.clients import api as clients
from app.contracts import changes, deals, events
from app.contracts.cover import today_in
from app.contracts.models import Agreement, AgreementLine, Entitlement, ManagerRequest, ManagerRequestTarget
from app.contracts.starting import start_cover
from app.service.people import names_of

RUNNING = ("agreed", "active")  # the statuses that can have waiting cover


@dataclass(frozen=True)
class Waiting:
    """One line's cover that a release would start now."""

    site_name: str
    product_name: str
    starts_on: dt.date  # today at the site, or the start date when that is later
    end_date: dt.date
    asked: bool  # the open request names it


@dataclass(frozen=True)
class Asked:
    id: str
    reason: str
    by: str | None  # a name, when we know it
    at: dt.datetime
    out_of_date: bool  # what was asked for has changed or ended since: it cannot be accepted


@dataclass(frozen=True)
class Kept:
    """The last answer, when it was "keep waiting"."""

    reason: str
    by: str | None
    at: dt.datetime


@dataclass(frozen=True)
class ReleaseState:
    version: int  # of the contract: sent back with a release, a request or an answer
    started_before: bool  # some cover has started: what waits was added later
    waiting: list[Waiting]
    request: Asked | None
    kept: Kept | None


def _why(reason: str) -> str:
    why = reason.strip()
    if not why:
        raise deals.Refused("reason is needed")
    return why


def _lock_client(db: Session, agreement_id: str) -> str:
    client_id = db.scalar(select(Agreement.client_id).where(Agreement.id == agreement_id))
    if client_id is None:
        raise deals.UnknownAgreement
    clients.lock_client(db, client_id)
    return client_id


def _locked(db: Session, agreement_id: str, version: int) -> Agreement:
    """The contract as the person saw it, with its client and itself locked."""
    client_id = _lock_client(db, agreement_id)
    agreement = db.scalar(select(Agreement).where(Agreement.id == agreement_id).with_for_update()
                          .execution_options(populate_existing=True))
    if agreement.version != version or agreement.client_id != client_id:
        raise StaleDataError("the contract was changed meanwhile")
    if agreement.status not in RUNNING:
        raise deals.Refused("wrong status")
    return agreement


def _covers(db: Session, agreement_id: str) -> list[Entitlement]:
    """The cover of the contract's live lines, cancelled cover left out."""
    return list(db.scalars(
        select(Entitlement).join(AgreementLine, AgreementLine.id == Entitlement.agreement_line_id)
        .where(AgreementLine.agreement_id == agreement_id, AgreementLine.state == "live",
               Entitlement.status != "cancelled").order_by(Entitlement.id)))


def _releasable(db: Session, covers: list[Entitlement]) -> list[tuple[Entitlement, dt.date]]:
    """The waiting cover that has not ended, each with the day a release today would cover it from."""
    waiting = [cover for cover in covers if cover.status == "waiting"]
    lines = clients.cover_lines(db, {cover.client_product_id for cover in waiting})
    starts = [(cover, max(cover.start_date, today_in(lines[cover.client_product_id].time_zone))) for cover in waiting]
    return [(cover, day) for cover, day in starts if day <= cover.end_date]


def _open_request(db: Session, agreement_id: str) -> ManagerRequest | None:
    """Call with the client locked."""
    return db.scalar(select(ManagerRequest).where(
        ManagerRequest.agreement_id == agreement_id, ManagerRequest.kind == "release",
        ManagerRequest.status == "open").with_for_update().execution_options(populate_existing=True))


def _targets(db: Session, request: ManagerRequest) -> dict[str, int]:
    """The covers the request names, each with the version the person asking saw."""
    return dict(db.execute(select(ManagerRequestTarget.entitlement_id, ManagerRequestTarget.entitlement_version)
                           .where(ManagerRequestTarget.request_id == request.id)).all())


def _still_holds(targets: dict[str, int], releasable: list[Entitlement]) -> bool:
    """Whether every cover named can still be released, unchanged."""
    now = {cover.id: cover.version for cover in releasable}
    return all(now.get(cover_id) == version for cover_id, version in targets.items())


def _answer(request: ManagerRequest, status: str, why: str) -> None:
    request.status, request.answer_reason = status, why
    request.answered_by = context.current_actor().person_id
    request.answered_at = dt.datetime.now(dt.timezone.utc)


def release_facts(db: Session, agreement: Agreement, covers: list[Entitlement]) -> dict:
    """The contract and these covers as they are now, names included, for the history and the list of decisions.
    Also for the releases and requests of an import (CON-9b)."""
    places = {line.id: place for line, place in deals.lines_of(db, agreement.id)}
    return {"number": agreement.number, "client_name": clients.client_names(db, [agreement.client_id])[agreement.client_id],
            "lines": [{"line_id": cover.agreement_line_id, "entitlement_id": cover.id,
                       "site_id": places[cover.agreement_line_id].site_id,
                       "site_name": places[cover.agreement_line_id].site_name,
                       "product_id": places[cover.agreement_line_id].product_id,
                       "product_name": places[cover.agreement_line_id].product_name,
                       "covered_from": cover.covered_from, "end_date": cover.end_date} for cover in covers]}


def release(db: Session, agreement_id: str, version: int, reason: str, request_id: str | None = None) -> None:
    """A manager starts cover now. `request_id`: the answer "release" to that request."""
    agreement = _locked(db, agreement_id, version)
    why = _why(reason)
    covers = _covers(db, agreement_id)
    releasable = [cover for cover, _ in _releasable(db, covers)]
    request = _open_request(db, agreement_id)
    targets = {} if request is None else _targets(db, request)
    holds = request is not None and _still_holds(targets, releasable)
    line_ids = None
    if request_id is not None:
        if request is None or request.id != request_id:
            raise deals.Refused("already answered")
        if not holds:
            raise deals.Refused("request is out of date")
        line_ids = {cover.agreement_line_id for cover in releasable if cover.id in targets}
    if not releasable:
        raise deals.Refused("nothing to release")
    detail: dict = {}
    with events.decision(db, "released", why, detail=detail, client_id=agreement.client_id,
                         agreement_id=agreement_id):
        started = set(start_cover(db, agreement_id, start_kind="release", line_ids=line_ids,
                                  seen_version=version).started)
        # Midnight may pass between looking and starting: an accepted request has all it named started, or nothing.
        if request_id is not None and started != set(targets):
            raise deals.Refused("request is out of date")
        if not started:
            raise deals.Refused("nothing to release")
        if request is not None:
            accepted = holds and set(targets) <= started
            _answer(request, "accepted" if accepted else "closed", why)
            if accepted:
                detail["request_id"] = request.id
        detail.update(release_facts(db, agreement, [cover for cover in covers if cover.id in started]))


def ask(db: Session, agreement_id: str, version: int, reason: str) -> None:
    """An officer asks a manager for an early release of all that waits now. One open request for each contract."""
    person_id = context.current_actor().person_id
    why = reason.strip()
    _lock_client(db, agreement_id)  # before looking: the second of two presses at once waits for the first
    found = _open_request(db, agreement_id)
    if found is not None and (found.asked_by, found.reason) == (person_id, why):
        # A second press, only if what would be asked for now is what was asked for, as it was.
        now = {cover.id: cover.version for cover, _ in _releasable(db, _covers(db, agreement_id))}
        if _targets(db, found) == now:
            return
    agreement = _locked(db, agreement_id, version)
    why = _why(why)
    if _open_request(db, agreement_id) is not None:
        raise deals.Refused("already asked")
    waiting = [cover for cover, _ in _releasable(db, _covers(db, agreement_id))]
    if not waiting:
        raise deals.Refused("nothing to release")
    changes.touch_agreement(db, agreement_id, version)
    request = ManagerRequest(kind="release", agreement_id=agreement_id, reason=why, asked_by=person_id)
    db.add(request)
    db.flush()
    db.add_all(ManagerRequestTarget(request_id=request.id, entitlement_id=cover.id, entitlement_version=cover.version)
               for cover in waiting)
    events.record(db, "release_asked", note=why, client_id=agreement.client_id, agreement_id=agreement_id,
                  detail=release_facts(db, agreement, waiting) | {"request_id": request.id})


def keep_waiting(db: Session, agreement_id: str, version: int, reason: str, request_id: str) -> None:
    """A manager answers a request with "keep waiting"."""
    agreement = _locked(db, agreement_id, version)
    why = _why(reason)
    request = _open_request(db, agreement_id)
    if request is None or request.id != request_id:
        raise deals.Refused("already answered")
    targets = _targets(db, request)
    named = [cover for cover in _covers(db, agreement_id) if cover.id in targets]
    detail = release_facts(db, agreement, named) | {"request_id": request.id}
    with events.decision(db, "release_kept_waiting", why, detail=detail, client_id=agreement.client_id,
                         agreement_id=agreement_id):
        changes.touch_agreement(db, agreement_id, version)
        _answer(request, "refused", why)


def state(db: Session, agreement_id: str) -> ReleaseState:
    """What the screens need to offer a release, a request or an answer. It changes nothing."""
    agreement = db.get(Agreement, agreement_id)
    if agreement is None:
        raise deals.UnknownAgreement
    covers = _covers(db, agreement_id)
    releasable = _releasable(db, covers) if agreement.status in RUNNING else []
    requests = db.scalars(select(ManagerRequest).where(
        ManagerRequest.agreement_id == agreement_id, ManagerRequest.kind == "release")).all()
    open_one = next((r for r in requests if r.status == "open"), None)
    last = max((r for r in requests if r.status != "open"), key=lambda r: r.answered_at, default=None)
    targets = {} if open_one is None else _targets(db, open_one)
    places = {line.id: place for line, place in deals.lines_of(db, agreement_id)}
    waiting = sorted((Waiting(places[cover.agreement_line_id].site_name, places[cover.agreement_line_id].product_name,
                              day, cover.end_date, cover.id in targets) for cover, day in releasable),
                     key=lambda line: (line.site_name, line.product_name))
    kept = last if waiting and open_one is None and last is not None and last.status == "refused" else None
    names = names_of(db, [open_one and open_one.asked_by, kept and kept.answered_by])
    return ReleaseState(
        agreement.version, any(cover.covered_from for cover in covers), waiting,
        None if open_one is None else Asked(open_one.id, open_one.reason, names.get(open_one.asked_by),
                                            open_one.asked_at,
                                            not _still_holds(targets, [cover for cover, _ in releasable])),
        None if kept is None else Kept(kept.answer_reason, names.get(kept.answered_by), kept.answered_at))
