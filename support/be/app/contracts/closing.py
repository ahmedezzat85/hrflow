"""The support day a number of working days later, by the support hours (CON-7) and HRFlow's public holidays.
For a ticket that closes by itself after it was resolved (TKT-4)."""
import datetime as dt
from collections.abc import Collection
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contracts.models import BusinessCalendar
from app.service.api import holidays_between

LONGEST_BREAK = 60  # days; no run of days off is longer


def end_of_working_day_after(db: Session, moments: Collection[dt.datetime], working_days: int) -> dict[dt.datetime, dt.datetime]:
    """For each moment: the end of the support day on the `working_days`-th working day after the day of the moment.
    The number of queries does not grow with the number of moments."""
    if not moments:
        return {}
    calendar = db.scalars(select(BusinessCalendar)).one()  # one row, made by the migration
    zone = ZoneInfo(calendar.time_zone)
    days = {moment: moment.astimezone(zone).date() for moment in moments}
    reach = dt.timedelta(days=LONGEST_BREAK + 7 * working_days)
    holidays = holidays_between(db, min(days.values()), max(days.values()) + reach)

    def works(day: dt.date) -> bool:
        return day.isoweekday() in calendar.working_days and not any(a <= day <= b for a, b in holidays)

    found = {}
    for moment, day in days.items():
        left, last = working_days, day + reach
        while left and day < last:
            day += dt.timedelta(days=1)
            left -= works(day)
        found[moment] = dt.datetime.combine(day, calendar.day_end, zone).astimezone(dt.timezone.utc)
    return found