"""Is it covered? (CON-3a). The only place that decides it: screens, the import and later tickets ask here.

Covered on a day means active cover, the day inside its dates and not before "covered from" (the day of release or
payment, when that is after the start). Standing cover answers before grace. "Ended" is never stored.

On-demand work is cover for one ticket, not for a product, so it does not count here (M10).
"""
import datetime as dt
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from sqlalchemy import Row, select
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.contracts.free_year import free_year_end
from app.contracts.models import (STANDING_KINDS, WORK_KINDS, Agreement, AgreementLine, CoverageDecision, Entitlement,
                                  Event)

COVERED, NOT_COVERED, TO_CONFIRM = "covered", "not_covered", "to_confirm"
# Why. The screens, tickets and stored decisions know these codes.
ACTIVE = "active"  # covered; `kind` says by what
CONFIRMATION = "to_confirm"  # a cloud subscription a manager has not confirmed: work can start
CHARGEABLE = "installation_chargeable"
WAITS_RELEASE = "waits_release"  # agreed, waits for release or payment
WAITS_MANAGER = "waits_manager"  # an imported row a manager has not accepted
NOT_YET = "not_yet_covered"  # inside the dates, but before the day of release or payment
STARTS_LATER = "starts_later"
ENDED = "ended"
NEVER_STARTED = "never_started"  # its dates passed while it still waited
REFUSED = "refused"
NO_COVER = "no_cover"
FREE_YEAR_OVER = "free_year_over"  # never had cover, and the free first year after installation has passed


class UnknownLine(Exception):
    """There is no such product line."""


@dataclass(frozen=True)
class CoverAnswer:
    result: str
    reason_code: str
    kind: str | None = None
    entitlement_id: str | None = None
    agreement_id: str | None = None
    agreement_number: str | None = None
    covered_until: dt.date | None = None  # covered and to confirm; empty: no end date
    starts_on: dt.date | None = None  # starts later, or covered only from a later day
    ended_on: dt.date | None = None
    refused_on: dt.date | None = None


# Columns, not Entitlement objects: a session keeps those after a commit and would answer from what it loaded before.
_READ = (Entitlement.id, Entitlement.client_product_id, Entitlement.site_id, Entitlement.kind, Entitlement.status,
         Entitlement.start_date, Entitlement.end_date, Entitlement.covered_from, Entitlement.capped_on,
         Entitlement.cancel_kind, Entitlement.not_renewing_at, Entitlement.version, Entitlement.agreement_line_id,
         Entitlement.ended_early_at)


@dataclass(frozen=True)
class Cover:
    """One entitlement as read for an answer."""

    row: Row  # the columns of _READ
    agreement_id: str | None
    agreement_number: str | None
    installations: bool  # its contract includes new installations

    @property
    def last_day(self) -> dt.date:
        """The last day it counts; `date.max` without an end date. Grace can be cut short by a renewal."""
        return min(self.row.end_date or dt.date.max, self.row.capped_on or dt.date.max)


class DayChanged(Exception):
    """Midnight passed at a site between checking the dates and saving: what was allowed may not be any more. Nothing
    is to be saved; the routes answer 409 "the day changed"."""


def today_in(time_zone: str, at: dt.datetime | None = None) -> dt.date:
    """The day in this zone, now or at the instant `at`: one request gives all its sites the same instant."""
    zone = ZoneInfo(time_zone)
    return (at.astimezone(zone) if at else dt.datetime.now(zone)).date()


def includes(cover: Cover, work_kind: str) -> bool:
    """What cover includes. Every kind includes problems, requests and upgrades. New installations are charged, except
    on a yearly contract that includes them. The only place to change this."""
    return work_kind != "installation" or (cover.row.kind == "annual" and cover.installations)


def covers(db: Session, line_ids) -> list[Cover]:
    """The cover of these lines as the database has it now (a change not yet flushed is not seen)."""
    rows = db.execute(
        select(*_READ, Agreement.id.label("agreement_id"), Agreement.number, Agreement.includes_new_installations,
               Agreement.version.label("agreement_version"))
        .outerjoin(AgreementLine, AgreementLine.id == Entitlement.agreement_line_id)
        .outerjoin(Agreement, Agreement.id == AgreementLine.agreement_id)
        .where(Entitlement.client_product_id.in_(set(line_ids)), Entitlement.kind != "on_demand")).all()
    return [Cover(row, row.agreement_id, row.number, bool(row.includes_new_installations)) for row in rows]


def days_covered(cover: Cover, time_zone: str, today: dt.date) -> tuple[dt.date, dt.date] | None:
    """The first and the last day this cover has really counted, up to today at its site. None: it never has.

    Cover ended early or replaced counted up to the day that was done, if it had started by then.
    """
    row = cover.row
    if row.status == "active":
        last = min(cover.last_day, today)
    elif row.cancel_kind in ("ended_early", "replaced") and row.ended_early_at is not None:
        last = min(cover.last_day, row.ended_early_at.astimezone(ZoneInfo(time_zone)).date(), today)
    else:
        return None
    return (row.covered_from, last) if row.covered_from and row.covered_from <= last else None


def _answer(result: str, reason_code: str, cover: Cover, **more) -> CoverAnswer:
    return CoverAnswer(result, reason_code, kind=cover.row.kind, entitlement_id=cover.row.id,
                       agreement_id=cover.agreement_id, agreement_number=cover.agreement_number, **more)


def _until(cover: Cover) -> dt.date | None:
    return None if cover.last_day == dt.date.max else cover.last_day


def judge(line: clients.CoverLine, found: list[Cover], day: dt.date, work_kind: str,
          refused: dict[str, dt.datetime]) -> CoverAnswer:
    """The answer from the cover of one line's family. Reads nothing."""
    def best(rows: list[Cover]) -> Cover:
        # The site's own cover before that of a joined site, then the latest end.
        return max(rows, key=lambda c: (c.row.site_id == line.counts_at, c.last_day, c.row.id))

    live = [c for c in found if c.row.status != "cancelled" and c.row.start_date <= c.last_day]
    inside = [c for c in live if c.row.start_date <= day <= c.last_day]
    running = [c for c in inside if c.row.status == "active" and c.row.covered_from <= day]
    to_confirm = [c for c in inside if c.row.status == "to_confirm"]
    for result, reason, rows in ((COVERED, ACTIVE, [c for c in running if c.row.kind in STANDING_KINDS]),
                                 (COVERED, ACTIVE, [c for c in running if c.row.kind == "grace"]),
                                 (TO_CONFIRM, CONFIRMATION, to_confirm)):
        if rows:
            including = [c for c in rows if includes(c, work_kind)]
            if not including:
                return _answer(NOT_COVERED, CHARGEABLE, best(rows))
            chosen = best(including)
            return _answer(result, reason, chosen, covered_until=_until(chosen))

    for status, reason in (("active", NOT_YET), ("waiting", WAITS_RELEASE), ("pending_approval", WAITS_MANAGER)):
        rows = [c for c in inside if c.row.status == status]
        if rows:
            chosen = best(rows)
            return _answer(NOT_COVERED, reason, chosen, starts_on=chosen.row.covered_from)

    later = [c for c in live if c.row.start_date > day]
    if later:
        chosen = min(later, key=lambda c: (c.row.covered_from or c.row.start_date, c.row.id))
        reason = {"waiting": WAITS_RELEASE, "pending_approval": WAITS_MANAGER}.get(chosen.row.status, STARTS_LATER)
        return _answer(NOT_COVERED, reason, chosen, starts_on=chosen.row.covered_from or chosen.row.start_date)

    # Nothing now or later: say what was last.
    past = [(c.last_day, c.row.id, c) for c in live if c.last_day < day]
    zone = ZoneInfo(line.time_zone)  # of the site that counts
    refused_days = {entitlement_id: at.astimezone(zone).date() for entitlement_id, at in refused.items()}
    past += [(refused_days[c.row.id], c.row.id, c) for c in found
             if c.row.id in refused_days and refused_days[c.row.id] <= day]
    if past:
        when, _, chosen = max(past, key=lambda p: p[:2])
        if chosen.row.id in refused:
            return _answer(NOT_COVERED, REFUSED, chosen, refused_on=when)
        reason = ENDED if chosen.row.status == "active" else NEVER_STARTED
        return _answer(NOT_COVERED, reason, chosen, ended_on=when)

    free_year_over = (line.installed_on is not None and not line.in_subscription and not found
                      and day > free_year_end(line.installed_on))
    return CoverAnswer(NOT_COVERED, FREE_YEAR_OVER if free_year_over else NO_COVER)


def _refusals(db: Session, found: list[Cover]) -> dict[str, dt.datetime]:
    """When each refused cloud or free cover was refused."""
    ids = [c.row.id for c in found if c.row.cancel_kind == "refused"]
    if not ids:
        return {}
    return dict(db.execute(
        select(Event.entitlement_id, Event.at)
        .where(Event.entitlement_id.in_(ids), Event.kind.in_(("cloud_refused", "import_refused")))
        .order_by(Event.at)).all())


def check_cover_many(db: Session, client_product_ids, day: dt.date | None = None,
                     work_kind: str = "problem", at: dt.datetime | None = None) -> dict[str, CoverAnswer]:
    """The answer for each product line, by id. `day` empty: today at each line's site, at the instant `at` when one is
    given. Changes nothing. The number of
    queries does not grow with the number of lines. An unknown id raises UnknownLine."""
    return _answers(db, client_product_ids, day, work_kind, at)[1]


def _answers(db: Session, client_product_ids, day: dt.date | None, work_kind: str,
             at: dt.datetime | None = None) -> tuple[dict[str, clients.CoverLine], dict[str, CoverAnswer]]:
    """The lines as read, and the answer for each."""
    if work_kind not in WORK_KINDS:
        raise ValueError(f"not a kind of work: {work_kind}")
    ids = set(client_product_ids)
    lines = clients.cover_lines(db, ids)
    if lines.keys() != ids:
        raise UnknownLine
    found = covers(db, {member for line in lines.values() for member in line.family})
    refused = _refusals(db, found)
    by_line: dict[str, list[Cover]] = {}
    for cover in found:
        by_line.setdefault(cover.row.client_product_id, []).append(cover)
    return lines, {line.id: judge(line, [c for member in line.family for c in by_line.get(member, ())],
                                  day or today_in(line.time_zone, at), work_kind, refused)
                   for line in lines.values()}


def check_cover(db: Session, client_product_id: str, day: dt.date, work_kind: str) -> CoverAnswer:
    """The answer for one product line on one day. Changes nothing."""
    return check_cover_many(db, [client_product_id], day, work_kind)[client_product_id]


def decide_cover(db: Session, client_product_id: str, day: dt.date, work_kind: str, *,
                 decided_by: str | None = None, decided_rule: str | None = None) -> CoverageDecision:
    """The same as check_cover, and keeps the answer. Name the person or the rule that decided, one of the two."""
    if (decided_by is None) == (decided_rule is None):
        raise ValueError("a decision is made by a person or by a rule")
    lines, answers = _answers(db, [client_product_id], day, work_kind)
    line, answer = lines[client_product_id], answers[client_product_id]
    decision = CoverageDecision(
        client_product_id=line.id, site_id=line.site_id, product_id=line.product_id, day=day, work_kind=work_kind,
        result=answer.result, reason_code=answer.reason_code, entitlement_id=answer.entitlement_id,
        covered_until=answer.covered_until, decided_by=decided_by, decided_rule=decided_rule)
    db.add(decision)
    db.flush()
    return decision


KIND_NAMES = {"annual": "contract", "free_first_year": "free first year", "cloud": "cloud subscription",
              "free": "free cover, by our decision", "grace": "grace"}


def _date(day: dt.date) -> str:
    return f"{day.day} {day:%B %Y}"


def explain(answer: CoverAnswer) -> str:
    """One sentence for a person: never only "Not covered"."""
    what = KIND_NAMES.get(answer.kind, "")
    if answer.kind == "annual" and answer.agreement_number:
        what = f"contract {answer.agreement_number}"
    reason = answer.reason_code
    if reason == ACTIVE:
        until = answer.covered_until
        return f"Covered: {what}" + (f" until {_date(until)}" if until else ", no end date")
    text = {
        CONFIRMATION: lambda: f"To confirm: {what}; work can start",
        CHARGEABLE: lambda: f"Not covered: new installations are charged, also under {what}",
        WAITS_RELEASE: lambda: f"Not covered yet: {what} is agreed and waits for release",
        WAITS_MANAGER: lambda: f"Not covered yet: {what} waits for a manager",
        NOT_YET: lambda: f"Not covered: {what} covers from {_date(answer.starts_on)}",
        STARTS_LATER: lambda: f"Not covered yet: {what} starts on {_date(answer.starts_on)}",
        ENDED: lambda: f"Not covered: {what} ended on {_date(answer.ended_on)}",
        NEVER_STARTED: lambda: f"Not covered: {what} was never released and ended on {_date(answer.ended_on)}",
        REFUSED: lambda: f"Not covered: {what} refused on {_date(answer.refused_on)}",
        NO_COVER: lambda: "Not covered: no cover yet",
        FREE_YEAR_OVER: lambda: "Not covered: never had a contract; the free first year is over",
    }
    return text[reason]()
