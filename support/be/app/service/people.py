"""Names of people for screens that say who did something. Other modules ask here, not in the staff table."""
import datetime as dt
from collections.abc import Collection

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.service.models import HolidayRef, StaffRef


_TICKET_WORKER = (StaffRef.is_active.is_(True), StaffRef.may_work_tickets.is_(True))


def is_active_staff(db: Session, person_id: str) -> bool:
    """Whether work can be given to this person."""
    return db.scalar(select(StaffRef.is_active).where(StaffRef.id == person_id)) is True


def active_staff(db: Session) -> list[tuple[str, str]]:
    """Id and name of everyone work can be given to, by name."""
    return [tuple(row) for row in db.execute(select(StaffRef.id, StaffRef.name).where(StaffRef.is_active.is_(True))
                                             .order_by(func.lower(StaffRef.name), StaffRef.id))]


def may_work_tickets(db: Session, person_id: str) -> bool:
    """Whether a ticket can be assigned to this person, or they can be mentioned: active and `desk.ticket.write`."""
    return db.scalar(select(StaffRef.id).where(StaffRef.id == person_id, *_TICKET_WORKER)) is not None


def ticket_workers(db: Session) -> list[tuple[str, str]]:
    """Id and name of everyone who may be assigned or mentioned on a ticket, by name."""
    return [tuple(row) for row in db.execute(select(StaffRef.id, StaffRef.name).where(*_TICKET_WORKER)
                                             .order_by(func.lower(StaffRef.name), StaffRef.id))]


def names_of(db: Session, person_ids: Collection[str | None]) -> dict[str, str]:
    """Names from our copy of HRFlow's staff. A person who is not in it is missing from the answer; the screen then
    shows only the date."""
    wanted = {p for p in person_ids if p}
    if not wanted:
        return {}
    return {person_id: name for person_id, name in
            db.execute(select(StaffRef.id, StaffRef.name).where(StaffRef.id.in_(wanted)))}


def holidays_between(db: Session, first: dt.date, last: dt.date) -> list[tuple[dt.date, dt.date]]:
    """The public holidays that touch these days, from our copy of HRFlow's list. Both ends of each are included."""
    return [(a, b) for a, b in db.execute(select(HolidayRef.first_day, HolidayRef.last_day)
                                          .where(HolidayRef.first_day <= last, HolidayRef.last_day >= first))]
