"""Copies of HRFlow's staff and public holidays, kept by messages (MSG-3c).

Loaded by app.registry.load_message_handlers.
"""
import datetime as dt

from sqlalchemy import select

from app.service.inbox import CannotStore, register
from app.service.models import HolidayRef, StaffRef

HOLIDAYS = "holidays"  # the one record id of the holiday list


def store_staff(session, record_id: str, version: int, content: dict) -> None:
    """Saves HRFlow's content of one person, with its version. The caller has locked the record's version and decided
    that this content is to be kept. A person who is no longer active stays, so old records still show the name."""
    row = session.get(StaffRef, record_id)
    if row is None:
        row = StaffRef(id=record_id)
        session.add(row)
    row.name, row.email, row.is_active = content["name"], content["email"], content["active"]
    row.may_work_tickets = content.get("may_work_tickets", False)  # not offered until HRFlow has said
    row.version, row.received_at = version, dt.datetime.now(dt.timezone.utc)


def _days(position: int, holiday: dict) -> tuple[dt.date, dt.date]:
    try:
        first, last = dt.date.fromisoformat(holiday["first_day"]), dt.date.fromisoformat(holiday["last_day"])
    except ValueError:
        raise CannotStore(f"holiday {position} has a date that does not exist") from None
    if last < first:
        raise CannotStore(f"holiday {position} ends before it starts")
    return first, last


def store_holidays(session, version: int, content: dict) -> None:
    """Replaces the whole list, which may be empty. One wrong entry refuses the list, and the old one stays as it is.
    A holiday that is in both lists keeps its row, so the audit shows only what really changed."""
    wanted = [(h["name"], *_days(n, h)) for n, h in enumerate(content["holidays"], start=1)]
    now = dt.datetime.now(dt.timezone.utc)
    for row in session.scalars(select(HolidayRef)).all():
        key = (row.name, row.first_day, row.last_day)
        if key in wanted:
            wanted.remove(key)
            row.version, row.received_at = version, now
        else:
            session.delete(row)
    session.add_all(HolidayRef(name=name, first_day=first, last_day=last, version=version, received_at=now)
                    for name, first, last in wanted)


@register("staff.changed", 1)
def apply_staff_change(session, envelope) -> None:
    store_staff(session, envelope.record_id, envelope.record_version, envelope.payload)


@register("holidays.changed", 1)
def apply_holidays_change(session, envelope) -> None:
    # Order and repeats are decided per record id, so a second id could put an older list over a newer one.
    if envelope.record_id != HOLIDAYS:
        raise CannotStore("the record id is not the one of the holiday list")
    store_holidays(session, envelope.record_version, envelope.payload)
