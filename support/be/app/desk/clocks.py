"""The two clocks of a ticket (SLA-1, architecture plan "SLA clocks"): first reply and solution.

- **Nothing runs in the background.** What is kept are the facts: first contact, when work was authorised, the pauses,
  and when a clock stopped. Where a clock stands is worked out from them whenever it is read.
- **Critical counts every hour.** High and normal count support hours, without HRFlow's holidays (D-095).
- **First reply** runs from the first contact and is never paused. The first reply sent to the client stops it; so does
  resolving or closing a ticket nobody had replied to.
- **Solution** runs from the moment work was authorised. Waiting pauses it; so does the time a reopened ticket was
  resolved.
"""
import datetime as dt
from collections.abc import Collection
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contracts import api as contracts
from app.desk.models_tickets import CRITICAL, FIRST_REPLY, SOLUTION, TicketClock, TicketPause
from app.service.api import holidays_between

MET, MISSED, RUNNING, OVERDUE, PAUSED, NOT_STARTED = "met", "missed", "running", "overdue", "paused", "not_started"
NEAR = 0.75  # "deadline near" is the last quarter of the time (M10, proposal B)
FURTHEST = dt.timedelta(days=3 * 366)  # no target reaches further
ZERO = dt.timedelta()


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


class Calendar:
    """The support hours, and the holidays."""

    def __init__(self, working_days, day_start: dt.time, day_end: dt.time, time_zone: str, holidays=()):
        self.days, self.start, self.end = set(working_days), day_start, day_end
        self.zone = ZoneInfo(time_zone)
        self.holidays = list(holidays)
        self._spans: dict[dt.date, tuple | None] = {}
        self._totals: dict[dt.date, dt.timedelta] = {}  # support time before each day, from the first one asked
        self._lowest = self._highest = dt.date.min

    @classmethod
    def read(cls, db: Session, first: dt.datetime) -> "Calendar":
        """Holidays from `first` on. Two queries, however many tickets it then serves."""
        hours = contracts.support_hours(db)
        day = first.astimezone(ZoneInfo(hours.time_zone)).date()
        holidays = holidays_between(db, day, _now().date() + FURTHEST)
        return cls(hours.working_days, hours.day_start, hours.day_end, hours.time_zone, holidays)

    def _span(self, day: dt.date):
        """The support hours of one day, in UTC, or None."""
        if day not in self._spans:
            works = day.isoweekday() in self.days and not any(a <= day <= b for a, b in self.holidays)
            self._spans[day] = tuple(dt.datetime.combine(day, at, self.zone).astimezone(dt.timezone.utc)
                                     for at in (self.start, self.end)) if works else None
        return self._spans[day]

    def stretches(self, since: dt.datetime, always: bool):
        """The stretches that count from `since` on."""
        if always:
            yield since, since + FURTHEST
            return
        day = since.astimezone(self.zone).date()
        last = day + FURTHEST
        while day <= last:
            span = self._span(day)
            if span and span[1] > since:
                yield max(span[0], since), span[1]
            day += dt.timedelta(days=1)

    def _length(self, day: dt.date) -> dt.timedelta:
        span = self._span(day)
        return span[1] - span[0] if span else ZERO

    def _upto(self, moment: dt.datetime) -> dt.timedelta:
        """Support time up to `moment`, from a fixed day. A running total, so that a long-open ticket costs no more
        than a new one: the list works out the clocks of every open ticket."""
        day = moment.astimezone(self.zone).date()
        one = dt.timedelta(days=1)
        if not self._totals:
            self._totals[day], self._lowest, self._highest = ZERO, day, day
        while self._highest < day:
            self._totals[self._highest + one] = self._totals[self._highest] + self._length(self._highest)
            self._highest += one
        while self._lowest > day:
            self._totals[self._lowest - one] = self._totals[self._lowest] - self._length(self._lowest - one)
            self._lowest -= one
        span = self._span(day)
        return self._totals[day] + (min(max(moment - span[0], ZERO), span[1] - span[0]) if span else ZERO)

    def between(self, first: dt.datetime, last: dt.datetime, always: bool) -> dt.timedelta:
        """The counted time from `first` to `last`."""
        if always:
            return max(last - first, ZERO)
        return max(self._upto(last) - self._upto(first), ZERO)

@dataclass(frozen=True)
class Pause:
    reason: str
    started_at: dt.datetime
    ended_at: dt.datetime | None


@dataclass(frozen=True)
class Clock:
    name: str
    state: str
    target: int  # minutes
    used: dt.timedelta = ZERO
    due_at: dt.datetime | None = None  # none: paused or not started
    done_at: dt.datetime | None = None
    near_at: dt.datetime | None = None  # running or overdue: when the last quarter began

    @property
    def stopped(self) -> bool:
        return self.done_at is not None

    @property
    def minutes(self) -> int:
        """Counted minutes left, or late."""
        return int(abs(dt.timedelta(minutes=self.target) - self.used).total_seconds() // 60)

    @property
    def percent(self) -> int:
        whole = self.target * 60
        return 100 if self.stopped or not whole else min(100, int(self.used.total_seconds() * 100 // whole))

    def near(self, now: dt.datetime) -> bool:
        return self.state == RUNNING and self.near_at is not None and self.near_at <= now


def _running(since: dt.datetime, pauses: Collection[Pause]):
    """The stretches from `since` on that no pause covers; the last one has no end unless a pause is still open."""
    for pause in sorted(pauses, key=lambda p: p.started_at):
        if pause.started_at > since:
            yield since, pause.started_at
        if pause.ended_at is None:
            return
        since = max(since, pause.ended_at)
    yield since, None


def _reached(calendar: Calendar, running, amount: dt.timedelta, always: bool) -> dt.datetime | None:
    """When `amount` of counted time has passed; None when the running stretches end first."""
    left = amount
    for first, last in running:
        for start, end in calendar.stretches(first, always):
            if last is not None:
                if start >= last:
                    break
                end = min(end, last)
            if end - start >= left:
                return start + left
            left -= end - start
    return None


def clock(calendar: Calendar, name: str, target: int, since: dt.datetime | None, always: bool,
          pauses: Collection[Pause] = (), done_at: dt.datetime | None = None, kept_due: dt.datetime | None = None,
          now: dt.datetime | None = None) -> Clock:
    if since is None:
        return Clock(name, NOT_STARTED, target, done_at=done_at)
    now = now or _now()
    until = done_at or now
    running = list(_running(since, pauses))
    used = sum((calendar.between(a, min(b or until, until), always) for a, b in running if a < until), ZERO)
    amount = dt.timedelta(minutes=target)
    due = kept_due or _reached(calendar, running, amount, always)
    if done_at is not None:
        late = done_at > due if due is not None else used > amount
        return Clock(name, MISSED if late else MET, target, used, due, done_at)
    paused = any(p.ended_at is None for p in pauses)
    if due is not None and due <= now:
        state = OVERDUE
    elif paused:
        return Clock(name, PAUSED, target, used)
    else:
        state = RUNNING
    return Clock(name, state, target, used, due, near_at=_reached(calendar, running, amount * NEAR, always))


def targets(row: TicketClock, priority: str) -> tuple[int, int]:
    return getattr(row, f"{priority}_first"), getattr(row, f"{priority}_solution")


def both(calendar: Calendar, row: TicketClock, pauses: Collection[Pause], priority: str,
         first_contact_at: dt.datetime, authorised_at: dt.datetime | None,
         now: dt.datetime | None = None) -> tuple[Clock, Clock]:
    """The first reply and the solution clock of one ticket."""
    always = priority == CRITICAL
    first, solution = targets(row, priority)
    return (clock(calendar, FIRST_REPLY, first, first_contact_at, always, done_at=row.first_reply_at,
                  kept_due=row.first_reply_due_at, now=now),
            clock(calendar, SOLUTION, solution, authorised_at, always, pauses, row.solved_at, row.solution_due_at,
                  now=now))


def next_due(clocks: Collection[Clock]) -> Clock | None:
    """The running clock whose deadline comes first; an overdue one has the earliest."""
    return min((c for c in clocks if not c.stopped and c.due_at is not None), key=lambda c: c.due_at, default=None)


def overdue(clocks: Collection[Clock]) -> bool:
    return any(c.state == OVERDUE for c in clocks)


def pauses_of(db: Session, ticket_ids: Collection[str]) -> dict[str, list[Pause]]:
    found: dict[str, list[Pause]] = {}
    for ticket_id, *rest in db.execute(select(TicketPause.ticket_id, TicketPause.reason, TicketPause.started_at,
                                              TicketPause.ended_at).where(TicketPause.ticket_id.in_(ticket_ids))):
        found.setdefault(ticket_id, []).append(Pause(*rest))
    return found


def read(db: Session, tickets: Collection, now: dt.datetime | None = None) -> dict[str, tuple[Clock, Clock]]:
    """The clocks of these tickets (rows with id, priority, first_contact_at and authorised_at), by id. A ticket
    without any is left out. Four queries, however many there are."""
    ids = [t.id for t in tickets]
    if not ids:
        return {}
    rows = {row.ticket_id: row for row in db.scalars(select(TicketClock).where(TicketClock.ticket_id.in_(ids))
                                                     .execution_options(populate_existing=True))}
    if not rows:
        return {}
    pauses = pauses_of(db, ids)
    calendar = Calendar.read(db, min(min(t.first_contact_at, t.authorised_at or t.first_contact_at) for t in tickets))
    now = now or _now()
    return {t.id: both(calendar, rows[t.id], pauses.get(t.id, ()), t.priority, t.first_contact_at, t.authorised_at, now)
            for t in tickets if t.id in rows}
