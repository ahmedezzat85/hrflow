"""The monthly list of manager decisions (CON-5a): releases, grace and free cover, with who and why. Read only, from
the events, so it keeps saying what was true when each decision was made."""
import datetime as dt
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contracts.cover import today_in
from app.contracts.models import Event
from app.contracts.numbering import CAIRO
from app.service.people import names_of

# Event kind to the tab it is listed under. "Keep waiting" changes no cover and is not listed.
LISTED = {"released": "release", "grace_given": "grace", "free_given": "free", "free_changed": "free"}


@dataclass(frozen=True)
class Item:
    site_name: str
    product_name: str
    end_date: dt.date | None


@dataclass(frozen=True)
class Decision:
    id: str
    at: dt.datetime
    day: dt.date  # in Cairo
    decision: str  # release, grace, free
    client_id: str | None
    client_name: str | None
    agreement_id: str | None
    agreement_number: str | None
    lines: list[Item]
    reason: str
    by: str | None


@dataclass(frozen=True)
class Month:
    month: str  # "2027-05"
    this_month: str
    rows: list[Decision]


def month_of(db: Session, month: str | None) -> Month:
    """The decisions of one month of the Cairo calendar, newest first. `month`: "YYYY-MM", this month when not given."""
    this_month = today_in(CAIRO.key).strftime("%Y-%m")
    first = dt.datetime.strptime(month or this_month, "%Y-%m").replace(tzinfo=CAIRO)
    after = (first + dt.timedelta(days=32)).replace(day=1)
    events = list(db.scalars(select(Event).where(Event.kind.in_(LISTED), Event.at >= first, Event.at < after)
                             .order_by(Event.at.desc(), Event.id.desc())))
    names = names_of(db, [event.actor_id for event in events])
    rows = []
    for event in events:
        facts = event.detail
        rows.append(Decision(
            event.id, event.at, event.at.astimezone(CAIRO).date(), LISTED[event.kind], event.client_id,
            facts.get("client_name"), event.agreement_id, facts.get("number"),
            [Item(line["site_name"], line["product_name"], line.get("end_date")) for line in facts.get("lines", ())],
            event.manager_reason, names.get(event.actor_id)))
    return Month(first.strftime("%Y-%m"), this_month, rows)
