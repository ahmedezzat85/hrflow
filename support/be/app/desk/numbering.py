"""Ticket numbers: SUP-2027-0001, by the year in Cairo in which the ticket was opened. Never used twice."""
import datetime as dt
from zoneinfo import ZoneInfo

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.desk.models_tickets import TicketNumber

CAIRO = ZoneInfo("Africa/Cairo")


def next_number(db: Session, now: dt.datetime | None = None) -> str:
    """Takes the next number. The year's row stays locked until the commit, so two people saving at once get different
    numbers, and a save that fails gives its number back."""
    year = (now or dt.datetime.now(dt.timezone.utc)).astimezone(CAIRO).year
    last = db.execute(insert(TicketNumber).values(year=year, last=1)
                      .on_conflict_do_update(index_elements=[TicketNumber.year],
                                             set_={"last": TicketNumber.last + 1})
                      .returning(TicketNumber.last)).scalar_one()
    return f"SUP-{year}-{last:04d}"
