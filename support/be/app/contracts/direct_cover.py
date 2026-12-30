"""Cover without a contract (CON-13): a cloud subscription and free cover by our decision, on one product line. No
contract and no billing request is made.

A product whose support is included in the subscription starts "to confirm" when a client gets it, so work can start.
Everything else here is a manager's decision with a written reason. Every function takes the client's lock, and the
caller commits.
"""
import datetime as dt
from collections.abc import Callable
from dataclasses import replace
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from platform_kit import context

from app.clients import api as clients
from app.contracts import events
from app.contracts.cover import Cover, CoverAnswer, covers, judge, refusals, today_in
from app.contracts.deals import Clash, clashes_of, guard_of
from app.contracts.models import BusinessCalendar, Entitlement, Event
from app.contracts.starting import cap_graces
from app.service.api import holidays_between
from app.service.people import names_of

KINDS = ("cloud", "free")
GRANTS = {"cloud": "cloud_set", "free": "free_given"}  # the event of setting each
# Used only if the support calendar is missing: Sunday to Thursday, Cairo (CON-1a's starting data).
USUAL_DAYS, USUAL_ZONE = (7, 1, 2, 3, 4), "Africa/Cairo"
LONGEST_BREAK = 60  # days; further than this no working day is looked for


class UnknownCover(Exception):
    """No such product line or cover of these kinds."""


class Refused(Exception):
    """A rule is broken. `why` is a fixed text the screens know; `clashes` names the cover in the way."""

    def __init__(self, why: str, clashes: tuple[Clash, ...] = ()):
        super().__init__(why)
        self.why, self.clashes = why, clashes


def _same_day(line: clients.CoverLine, today: dt.date) -> None:
    """Call when everything is saved and nothing committed: what was checked against `today` must still hold."""
    if today_in(line.time_zone) != today:
        raise clients.DayChanged


def ask_for_confirmation(db: Session, line_id: str) -> None:
    """A client got this product. If its support comes with the subscription, cover waits for a manager to confirm the
    subscription. The caller holds the client's lock."""
    line = clients.cover_lines(db, [line_id])[line_id]
    if not line.in_subscription:
        return
    today = today_in(line.time_zone)
    if clashes_of(db, line, today, dt.date.max):  # already covered at this place, as after a join
        _same_day(line, today)  # what covered it yesterday may not today
        return
    guard_site_id, guard_from = guard_of(line, dt.date.max)
    db.add(Entitlement(client_product_id=line.id, site_id=line.site_id, product_id=line.product_id,
                       guard_site_id=guard_site_id, guard_from=guard_from, kind="cloud", start_date=today,
                       status="to_confirm", created_by=context.current_actor().person_id))
    db.flush()
    _same_day(line, today)


def check_cover_added_again(db: Session, removed_line_id: str, day: dt.date, work_kind: str) -> CoverAnswer:
    """What a product removed from a site will answer once it is added there again (TKT-1): the cover of the earlier
    lines counts for the new one, and the cloud cover that adding it asks for is put beside them. Changes nothing."""
    line = clients.cover_lines(db, [removed_line_id])[removed_line_id]
    today = today_in(line.time_zone)
    found = covers(db, line.family)
    new = replace(line, installed_on=None)  # the line added again has no installation date
    if line.in_subscription and not clashes_of(db, line, today, dt.date.max):  # as ask_for_confirmation
        asked = SimpleNamespace(id="", client_product_id=line.id, site_id=line.site_id, kind="cloud",
                                status="to_confirm", start_date=today, end_date=None, covered_from=None,
                                capped_on=None, cancel_kind=None)
        found.append(Cover(asked, None, None, False))
    return judge(new, found, day, work_kind, refusals(db, [c for c in found if c.row.id]))


def _reason(reason: str) -> str:
    if not reason.strip():
        raise Refused("reason is needed")
    return reason


def _line(db: Session, line_id: str) -> clients.CoverLine:
    """The line, with its client locked."""
    line = clients.cover_lines(db, [line_id]).get(line_id)
    if line is None:
        raise UnknownCover
    clients.lock_client(db, line.client_id)
    return clients.cover_lines(db, [line_id])[line_id]  # as it is now that nobody else can change it


def _open(db: Session, cover_id: str, version: int, status: str) -> tuple[Entitlement, clients.CoverLine]:
    """The cover as the person saw it, locked, in the status the step starts from."""
    line_id = db.scalar(select(Entitlement.client_product_id)
                        .where(Entitlement.id == cover_id, Entitlement.kind.in_(KINDS)))
    if line_id is None:
        raise UnknownCover
    line = _line(db, line_id)
    cover = db.scalar(select(Entitlement).where(Entitlement.id == cover_id).with_for_update()
                      .execution_options(populate_existing=True))
    if cover.version != version:
        raise StaleDataError("the cover was changed meanwhile")
    if cover.status != status:
        raise Refused("wrong status")
    return cover, line


def _free_of_clashes(db: Session, line: clients.CoverLine, start: dt.date, end: dt.date | None,
                     but: str | None = None) -> None:
    if clashes := clashes_of(db, line, start, end or dt.date.max, but):
        raise Refused("already covered", tuple(clashes))


def _check_dates(today: dt.date, start: dt.date, end: dt.date | None) -> None:
    """An end before today would take away days that were covered; that is what "end cover" refuses too."""
    if end is not None and (end < start or end < today):
        raise Refused("dates")


def _detail(db: Session, line: clients.CoverLine, cover: Entitlement, **more) -> dict:
    """For the history and the list of decisions, names included. `more` adds to the cover's dates or replaces them."""
    place = clients.places(db, [line.id])[line.id]
    detail = {"kind": cover.kind, "site_id": place.site_id, "site": place.site_name, "product_id": place.product_id,
              "product": place.product_name, "start_date": cover.start_date, "end_date": cover.end_date} | more
    return detail | {  # the same keys as a contract's decisions; there is no contract, so no number
        "client_name": clients.client_names(db, [line.client_id])[line.client_id], "number": None,
        "lines": [{"entitlement_id": cover.id, "site_id": place.site_id, "site_name": place.site_name,
                   "product_id": place.product_id, "product_name": place.product_name,
                   "end_date": detail["end_date"]}]}


def _activate(db: Session, line: clients.CoverLine, cover: Entitlement) -> None:
    """Cloud and free cover count from their start date, also an earlier one: the manager says why. Like a renewal, it
    replaces grace of the same product from the day it covers; grace that waits for a manager is asked about again."""
    cover.status, cover.covered_from, cover.start_kind = "active", cover.start_date, "direct"
    db.flush()  # the rule below reads the saved cover
    cap_graces(db, [line.id])


def _check_same_grant(db: Session, cover: Entitlement, line_id: str, kind: str, start: dt.date,
                      end: dt.date | None, why: str) -> None:
    """A repeat is only the same person sending the same grant again, with the same reason and terms. Any other use of
    an id that is taken is refused: it must not look as if it had been saved."""
    said = db.scalar(select(Event).where(Event.entitlement_id == cover.id, Event.kind.in_(GRANTS.values())))
    if said is None or (said.kind, said.actor_id, said.manager_reason, cover.client_product_id,
                        said.detail["start_date"], said.detail["end_date"]) != (
            GRANTS[kind], context.current_actor().person_id, why.strip(), line_id, str(start),
            None if end is None else str(end)):
        raise Refused("already saved otherwise")


def give(db: Session, cover_id: str, line_id: str, version: int, kind: str, start: dt.date, end: dt.date | None,
         reason: str) -> Entitlement:
    """Sets cloud or free cover on a line. `version`: the product line as the person saw it, so that a line changed to
    another product meanwhile gets nothing. The same id again answers with the cover already set."""
    why = _reason(reason)
    line = _line(db, line_id)
    before = db.get(Entitlement, cover_id)
    if before is not None:
        _check_same_grant(db, before, line_id, kind, start, end, why)
        return before
    if line_id not in clients.lines_in_use(db, line.client_id):
        raise Refused("line is archived")
    clients.seen_line(db, line.client_id, line_id, version)
    today = today_in(line.time_zone)
    _check_dates(today, start, end)
    _free_of_clashes(db, line, start, end)
    guard_site_id, guard_from = guard_of(line, end or dt.date.max)
    cover = Entitlement(id=cover_id, client_product_id=line.id, site_id=line.site_id, product_id=line.product_id,
                        guard_site_id=guard_site_id, guard_from=guard_from, kind=kind, start_date=start, end_date=end,
                        status="active", covered_from=start, created_by=context.current_actor().person_id)
    with events.decision(db, GRANTS[kind], why, client_id=line.client_id,
                         entitlement_id=cover_id, detail=_detail(db, line, cover)):
        db.add(cover)
        _activate(db, line, cover)
    _same_day(line, today)
    return cover


def change(db: Session, cover_id: str, version: int, start: dt.date, end: dt.date | None, reason: str) -> Entitlement:
    """The days up to today stay covered: a start that has come cannot move later. An end that comes earlier is an
    early end and is marked as one, as "end cover" does."""
    why = _reason(reason)
    cover, line = _open(db, cover_id, version, "active")
    today = today_in(line.time_zone)
    if cover.end_date is not None and cover.end_date < today:
        raise Refused("cover has ended")
    _check_dates(today, start, end)
    if cover.start_date <= today and start > cover.start_date:
        raise Refused("days already covered")
    _free_of_clashes(db, line, start, end, but=cover.id)
    old = {"old_start_date": cover.start_date, "old_end_date": cover.end_date}
    with events.decision(db, "cloud_changed" if cover.kind == "cloud" else "free_changed", why,
                         client_id=line.client_id, entitlement_id=cover.id,
                         detail=_detail(db, line, cover, **old, start_date=start, end_date=end)):
        if end != cover.end_date:
            shorter = end is not None and (cover.end_date is None or end < cover.end_date)
            cover.ended_early_at = dt.datetime.now(dt.timezone.utc) if shorter else None
        cover.start_date, cover.end_date = start, end
        cover.guard_site_id, cover.guard_from = guard_of(line, end or dt.date.max)
        _activate(db, line, cover)
    _same_day(line, today)
    return cover


def end_cover(db: Session, cover_id: str, version: int, last_day: dt.date, reason: str) -> Entitlement:
    """`last_day` is still covered: today or later. Cover that would not have started by then is cancelled."""
    why = _reason(reason)
    cover, line = _open(db, cover_id, version, "active")
    today = today_in(line.time_zone)
    if cover.end_date is not None and cover.end_date < today:
        raise Refused("cover has ended")
    if last_day < today or (cover.end_date is not None and last_day >= cover.end_date):
        raise Refused("dates")
    cancelled = last_day < cover.start_date  # it never ran: its own end is kept
    detail = _detail(db, line, cover, old_end_date=cover.end_date, last_day=last_day,
                     end_date=cover.end_date if cancelled else last_day)
    detail["lines"][0] |= {"old_end_date": cover.end_date, "cancelled": cancelled}
    with events.decision(db, "cover_ended", why, client_id=line.client_id, entitlement_id=cover.id, detail=detail):
        cover.ended_early_at = dt.datetime.now(dt.timezone.utc)
        if cancelled:
            cover.status, cover.cancel_kind = "cancelled", "ended_early"
        else:
            cover.end_date = last_day
            cover.guard_site_id, cover.guard_from = guard_of(line, last_day)
    _same_day(line, today)
    return cover


def confirm(db: Session, cover_id: str, version: int, start: dt.date, check_note: str, reason: str) -> Entitlement:
    """The subscription is real; `start` is the day it started."""
    why = _reason(reason)
    cover, line = _open(db, cover_id, version, "to_confirm")
    today = today_in(line.time_zone)
    _free_of_clashes(db, line, start, None, but=cover.id)
    with events.decision(db, "cloud_confirmed", why, client_id=line.client_id, entitlement_id=cover.id,
                         detail=_detail(db, line, cover, start_date=start)):
        cover.start_date = start
        cover.check_note = check_note.strip() or None
        _activate(db, line, cover)
    _same_day(line, today)
    return cover


def refuse(db: Session, cover_id: str, version: int, reason: str) -> Entitlement:
    why = _reason(reason)
    cover, line = _open(db, cover_id, version, "to_confirm")
    with events.decision(db, "cloud_refused", why, client_id=line.client_id, entitlement_id=cover.id,
                         detail=_detail(db, line, cover)):
        cover.status, cover.cancel_kind = "cancelled", "refused"
    return cover


def _working_days(db: Session, first: dt.date) -> tuple[ZoneInfo, Callable[[dt.date], bool]]:
    calendar = db.scalar(select(BusinessCalendar).limit(1))
    zone = ZoneInfo(calendar.time_zone if calendar else USUAL_ZONE)
    weekdays = set(calendar.working_days if calendar else USUAL_DAYS)
    holidays = holidays_between(db, first, dt.datetime.now(zone).date() + dt.timedelta(days=LONGEST_BREAK))
    return zone, lambda day: day.isoweekday() in weekdays and not any(a <= day <= b for a, b in holidays)


def answer_by(added: dt.date, today: dt.date, works) -> tuple[dt.date, int]:
    """The next working day after the day of adding, and how many working days have passed since that one."""
    due = added + dt.timedelta(days=1)
    while not works(due) and (due - added).days < LONGEST_BREAK:
        due += dt.timedelta(days=1)
    late = sum(1 for n in range(1, (today - due).days + 1) if works(due + dt.timedelta(days=n)))
    return due, late


def waiting(db: Session) -> list[dict]:
    """The subscriptions a manager has not answered, oldest first."""
    found = db.execute(select(Entitlement.id, Entitlement.version, Entitlement.client_product_id,
                              Entitlement.created_at, Entitlement.created_by, Entitlement.start_date)
                       .where(Entitlement.status == "to_confirm", Entitlement.kind == "cloud")
                       .order_by(Entitlement.created_at, Entitlement.id)).all()
    if not found:
        return []
    lines = clients.cover_lines(db, [row.client_product_id for row in found])
    # A line of a site that was joined into another stays behind, archived: the list names the site that counts today
    # and the line in use there.
    ids = {member for line in lines.values() for member in (line.id, *line.family)}
    places, bought = clients.places(db, ids), clients.bought_through(db, ids)
    gone = clients.archived_among(db, ids)
    counting = clients.site_names(db, [line.counts_at for line in lines.values()])
    client_names = clients.client_names(db, [line.client_id for line in lines.values()])
    people = names_of(db, [row.created_by for row in found])
    zone, works = _working_days(db, found[0].created_at.date() - dt.timedelta(days=1))
    today = dt.datetime.now(zone).date()
    rows = []
    for row in found:
        line = lines[row.client_product_id]
        place, joined = places[line.id], line.counts_at != line.site_id
        shown = next((member for member in line.family
                      if joined and member not in gone and places[member].site_id == line.counts_at), line.id)
        added = row.created_at.astimezone(zone).date()
        due, late = answer_by(added, today, works)
        how, distributor = bought[shown]
        rows.append({"id": row.id, "version": row.version, "line_id": shown, "client_id": line.client_id,
                     "client_name": client_names[line.client_id], "site_name": counting[line.counts_at],
                     "joined_from_site_name": place.site_name if joined else None,
                     "product_name": place.product_name, "bought": how, "distributor_name": distributor,
                     "added_on": added, "start_date": row.start_date, "added_by": people.get(row.created_by), "answer_by": due,
                     "late_working_days": late})
    return rows
