"""A manager's answer to what an import left waiting (CON-9b): a grace, or free cover without a contract.

Accept starts exactly the cover the request names, as a manager's own import of those rows would have: from the
dates in the sheet. Refuse cancels it, the grace and the term it follows together. The one exception is a term that
is over at its site and unchanged since it was asked about: it did happen, so it is kept as history. Nothing current
or still to come starts on a refusal.

Early release is answered on the contract (releasing.py). Cloud rows follow with the rules of CON-13.

Each function takes the client's lock, then the contract's, then the request's, and only then changes anything. The
caller commits; a refusal leaves nothing behind.
"""
import datetime as dt
import hashlib
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from platform_kit import context

from app.clients import api as clients
from app.contracts import deals, events
from app.contracts.cover import DayChanged, today_in
from app.contracts.models import Agreement, Entitlement, ManagerRequest, ManagerRequestTarget
from app.contracts.starting import cap_graces, grace_last_days, last_days_among, standing_active
from app.service.people import names_of

KINDS = ("grace", "free")
GIVEN = {"grace": "grace_given", "free": "free_given"}  # the decision an accepted request is recorded as


class UnknownRequest(Exception):
    pass


class SeenChanged(Exception):
    """What the answer was given on is not what the list would say now: a term has ended at its site, or changed."""


@dataclass(frozen=True)
class Term:
    """The annual term a grace follows, which is answered with it. Accepting starts it on these dates."""

    start_date: dt.date
    end_date: dt.date
    if_refused: str  # kept (over already: recorded as history), cancelled, no_change (no longer waiting)


@dataclass(frozen=True)
class Line:
    """Cover that accepting would give."""

    site_name: str
    product_name: str
    start_date: dt.date
    end_date: dt.date | None
    no_days: bool  # a grace that other cover replaces entirely: accepting it gives no day of grace
    term: Term | None  # grace only


@dataclass(frozen=True)
class Request:
    id: str
    version: int  # sent back with the answer
    kind: str
    client_id: str
    client_name: str
    agreement_id: str | None
    number: str | None
    reason: str  # why it was asked for
    by: str | None
    at: dt.datetime
    out_of_date: bool  # what was asked about has changed: it can only be refused
    seen: str  # sent back with the answer: what refusing does with each term, as listed
    lines: list[Line]


def _targets(db: Session, request_ids) -> dict[str, list[tuple[ManagerRequestTarget, Entitlement]]]:
    """For each request, what it named and the cover as it is now."""
    found: dict[str, list] = {request_id: [] for request_id in request_ids}
    for target, cover in db.execute(
            select(ManagerRequestTarget, Entitlement)
            .join(Entitlement, Entitlement.id == ManagerRequestTarget.entitlement_id)
            .where(ManagerRequestTarget.request_id.in_(found)).order_by(Entitlement.start_date, Entitlement.id)
            .execution_options(populate_existing=True)):
        found[target.request_id].append((target, cover))
    return found


def _unchanged(target: ManagerRequestTarget, cover: Entitlement, archived: set[str]) -> bool:
    """Whether this cover still waits, as it was asked about, for a client and a product line that are not archived."""
    return (cover.status == "pending_approval" and cover.client_product_id not in archived
            and (cover.version, cover.start_date, cover.end_date)
            == (target.entitlement_version, target.proposed_start, target.proposed_end))


def _holds(targets, archived: set[str]) -> bool:
    return bool(targets) and all(_unchanged(target, cover, archived) for target, cover in targets)


def _if_refused(target: ManagerRequestTarget, term: Entitlement, archived: set[str], today: dt.date) -> str:
    """What refusing a grace does with the term it follows. Only one that is over at its site, unchanged since it was
    asked about, is kept: it did happen."""
    if term.status != "pending_approval":
        return "no_change"
    return "kept" if _unchanged(target, term, archived) and term.end_date < today else "cancelled"


def _seen(request_id: str, outcomes: dict[str, str], ends: dict[str, dt.date]) -> str:
    """Of what the list says: what refusing does with each term, and the last day accepting gives each grace."""
    said = [request_id, *(f"{term}:{outcomes[term]}" for term in sorted(outcomes)),
            *(f"{grace}:{ends[grace]}" for grace in sorted(ends))]
    return hashlib.sha256(",".join(said).encode()).hexdigest()


def waiting(db: Session) -> list[Request]:
    """The open requests, oldest first."""
    requests = db.scalars(select(ManagerRequest).where(ManagerRequest.status == "open", ManagerRequest.kind.in_(KINDS))
                          .order_by(ManagerRequest.asked_at, ManagerRequest.id)).all()
    targets = _targets(db, [request.id for request in requests])
    line_ids = {cover.client_product_id for named in targets.values() for _, cover in named}
    owners, places = clients.line_clients(db, line_ids), clients.places(db, line_ids)
    client_names = clients.client_names(db, set(owners.values()))
    numbers = dict(db.execute(select(Agreement.id, Agreement.number).where(
        Agreement.id.in_({request.agreement_id for request in requests}))).all())
    names = names_of(db, [request.asked_by for request in requests])

    cover_lines = clients.cover_lines(db, line_ids)
    archived = clients.gone_among(db, cover_lines)
    sites = clients.site_names(db, {line.counts_at for line in cover_lines.values()})  # the joined-into one (CON-12)
    graced = any(cover.kind == "grace" for named in targets.values() for _, cover in named)
    active = standing_active(db, cover_lines) if graced else []
    at = dt.datetime.now(dt.timezone.utc)  # one instant for the whole list

    listed = []
    for request in requests:
        named = targets[request.id]
        client_id = owners[named[0][1].client_product_id]
        terms = {cover.id: (target, cover) for target, cover in named if cover.kind != "grace"}
        asked = [cover for _, cover in named if request.kind != "grace" or cover.kind == "grace"]
        last_days = last_days_among(cover_lines, active, [c for c in asked if c.kind == "grace"],
                                    [cover for _, cover in terms.values()])
        outcomes = {}  # of each term, if refused
        if request.kind == "grace":
            for term_id, (target, source) in terms.items():
                today = today_in(cover_lines[source.client_product_id].time_zone, at)
                outcomes[term_id] = _if_refused(target, source, archived, today)
        lines = []
        for cover in asked:
            end, term = last_days.get(cover.id, cover.end_date), None
            if cover.grace_for_id in terms:
                _, source = terms[cover.grace_for_id]
                term = Term(source.start_date, source.end_date, outcomes[source.id])
            no_days = end is not None and end < cover.start_date
            lines.append(Line(sites[cover_lines[cover.client_product_id].counts_at],
                              places[cover.client_product_id].product_name, cover.start_date, None if no_days else end, no_days, term))
        listed.append(Request(
            request.id, request.version, request.kind, client_id, client_names[client_id], request.agreement_id,
            numbers.get(request.agreement_id), request.reason, names.get(request.asked_by), request.asked_at,
            not _holds(named, archived), _seen(request.id, outcomes, last_days), lines))
    return listed


def answer(db: Session, request_id: str, version: int, seen: str, reason: str, *, accept: bool) -> None:
    why = reason.strip()
    if not why:
        raise deals.Refused("reason is needed")
    request = db.get(ManagerRequest, request_id)
    if request is None or request.kind not in KINDS:
        raise UnknownRequest
    line_ids = {cover.client_product_id for _, cover in _targets(db, [request_id])[request_id]}
    [client_id] = set(clients.line_clients(db, line_ids).values())
    try:
        clients.lock_client(db, client_id)  # before looking: the second of two answers at once waits for the first
        archived_client = None
    except clients.RecordChanged as changed:  # archived; the row is locked all the same, and refusing is still safe
        archived_client = changed
    agreement = None if request.agreement_id is None else db.scalar(
        select(Agreement).where(Agreement.id == request.agreement_id).with_for_update()
        .execution_options(populate_existing=True))
    request = db.scalar(select(ManagerRequest).where(ManagerRequest.id == request_id).with_for_update()
                        .execution_options(populate_existing=True))
    person, status = context.current_actor().person_id, "accepted" if accept else "refused"
    if (request.version, request.status, request.answered_by, request.answer_reason) == (version + 1, status, person,
                                                                                         why):
        return  # the second press
    if request.version != version or request.status != "open":
        raise StaleDataError("the request was answered meanwhile")
    if accept and archived_client:
        raise archived_client

    db.scalars(select(Entitlement.id).where(Entitlement.client_product_id.in_(line_ids))
               .order_by(Entitlement.id).with_for_update()).all()
    named = _targets(db, [request_id])[request_id]
    lines = clients.cover_lines(db, line_ids)
    archived = clients.gone_among(db, lines)
    if accept and not _holds(named, archived):
        raise deals.Refused("request is out of date")
    pending = [cover for _, cover in named if cover.status == "pending_approval"]
    days: dict[str, dt.date] = {}  # today at each site that decided what refusing does
    outcomes: dict[str, str] = {}  # of each term a grace follows, if refused
    if request.kind == "grace":
        for target, cover in named:
            if cover.kind != "grace":
                zone = lines[cover.client_product_id].time_zone
                days.setdefault(zone, today_in(zone))
                outcomes[cover.id] = _if_refused(target, cover, archived, days[zone])
    graces = [cover for _, cover in named if cover.kind == "grace"]
    ends = grace_last_days(db, graces, [cover for _, cover in named if cover.kind != "grace"])
    if seen != _seen(request.id, outcomes, ends):  # either answer is given on what the list showed
        raise SeenChanged
    if accept:
        started = pending
        asked = [cover for cover in pending if request.kind != "grace" or cover.kind == "grace"]
        outcomes = {cover.id: "started" for cover in pending if cover.kind != "grace"}
    else:
        started = [cover for _, cover in named if outcomes.get(cover.id) == "kept"]
        asked = [cover for cover in pending if cover not in started]

    last_days = grace_last_days(db, [cover for cover in asked if cover.kind == "grace"], started)
    facts = _facts(db, client_id, agreement, request, named, asked, last_days, outcomes)
    if not facts:  # nothing left to cancel: refusing only closes the request
        facts = [(None, {"request_id": request.id, "client_name": _client_name(db, client_id), "lines": [],
                         "number": agreement and agreement.number, "line_id": None,
                         "terms": [_term_facts(cover, outcomes[cover.id]) for cover in started]})]
    # One event for each cover answered, naming it: the cover answer reads the day of a refusal from there.
    for position, (one, detail) in enumerate(facts):
        with events.decision(db, GIVEN[request.kind] if accept else "import_refused", why, detail=detail,
                             client_id=client_id, agreement_id=request.agreement_id,
                             agreement_line_id=detail.pop("line_id"), entitlement_id=one and one.id):
            if position == 0:  # the request is written once, so its version moves once
                request.status, request.answer_reason = status, why
                request.answered_by, request.answered_at = person, dt.datetime.now(dt.timezone.utc)
                _activate(db, started)
            if one is not None and not accept:
                one.status, one.cancel_kind = "cancelled", "refused"
    if started:  # also a term kept as history can replace a grace that was given before
        cap_graces(db, line_ids)
    if agreement is not None:
        if agreement.status == "agreed" and started:
            agreement.status = "active"
        agreement.updated_at = dt.datetime.now(dt.timezone.utc)  # a screen that showed it before is told
    db.flush()
    if any(today_in(zone) != day for zone, day in days.items()):
        raise DayChanged


def _activate(db: Session, covers: list[Entitlement]) -> None:
    for cover in sorted(covers, key=lambda c: c.kind == "grace"):  # the term a grace follows first
        cover.status, cover.covered_from, cover.start_kind = "active", cover.start_date, "direct"
        db.flush()


def _client_name(db: Session, client_id: str) -> str:
    return clients.client_names(db, [client_id])[client_id]


def _term_facts(term: Entitlement, outcome: str) -> dict:
    return {"entitlement_id": term.id, "start_date": term.start_date, "end_date": term.end_date, "outcome": outcome}


def _facts(db: Session, client_id: str, agreement: Agreement | None, request: ManagerRequest, named,
           asked: list[Entitlement], last_days: dict[str, dt.date],
           outcomes: dict[str, str]) -> list[tuple[Entitlement, dict]]:
    """For each cover answered, the facts its event keeps, in the shape an import's own decision has."""
    places = clients.places(db, {cover.client_product_id for _, cover in named})
    name = _client_name(db, client_id)
    sources = {cover.id: cover for _, cover in named}
    found = []
    for cover in asked:
        place, end = places[cover.client_product_id], last_days.get(cover.id, cover.end_date)
        line = {"entitlement_id": cover.grace_for_id or cover.id, "site_id": place.site_id,
                "site_name": place.site_name, "product_id": place.product_id, "product_name": place.product_name,
                "end_date": end}
        more = {}
        if cover.grace_for_id:
            if end < cover.start_date:  # said outright, never as a last day before the first
                end = line["end_date"] = None
                line["no_days"] = more["no_days"] = True
            line["grace_id"], more["until"] = cover.id, end
        # A grace names no contract line of its own: it is that of the term it follows.
        source = sources.get(cover.grace_for_id) if cover.grace_for_id else cover
        if cover.grace_for_id and source is not None:
            more["term"] = _term_facts(source, outcomes[source.id])
        found.append((cover, {"request_id": request.id, "start_date": cover.start_date, "end_date": end,
                              "client_name": name, "number": agreement and agreement.number, "lines": [line],
                              "line_id": (source or db.get(Entitlement, cover.grace_for_id)).agreement_line_id} | more))
    return found
