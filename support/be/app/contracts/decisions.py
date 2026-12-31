"""The monthly list of manager decisions (CON-5a): releases, grace and free cover, with who and why. Read only, from
the events, so it keeps saying what was true when each decision was made.

**What an event of a listed kind should keep in `detail`:** `client_name`, `number` (the contract's, or none) and
`lines`, each with `entitlement_id`, `site_id`, `site_name`, `product_id`, `product_name` and `end_date`. Older shapes
are read too: one site and product named on the event itself (`site`, `product`, `end_date`), or only dates. What such
an event does not keep is looked up as it is today.
"""
import datetime as dt
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.contracts.cover import today_in
from app.contracts.models import Agreement, Entitlement, Event
from app.contracts.numbering import CAIRO
from app.service.people import names_of

# Event kind to the tab it is listed under. "Keep waiting" changes no cover and is not listed.
LISTED = {"released": "release", "grace_given": "grace", "free_given": "free", "free_changed": "free",
          "charge_waived": "waiver", "trust_limit_set": "trust", "reversal_continued": "reversal",
          "reversal_paused": "reversal"}


@dataclass(frozen=True)
class Item:
    site_name: str
    product_name: str
    end_date: dt.date | None
    no_days: bool = False  # a grace that other cover replaced entirely; its empty end date is not "no end"


@dataclass(frozen=True)
class Decision:
    id: str
    at: dt.datetime
    day: dt.date  # in Cairo
    decision: str  # release, grace, free, waiver, trust, reversal
    client_id: str | None
    client_name: str | None
    agreement_id: str | None
    agreement_number: str | None
    lines: list[Item]
    reason: str
    by: str | None
    about: str | None = None  # the ticket and the amount of a decision about money
    choice: str | None = None  # after a reversed payment: "continued" or "paused"


@dataclass(frozen=True)
class Month:
    month: str  # "2027-05"
    this_month: str
    rows: list[Decision]


def _lines(facts: dict, cover: Entitlement | None, places: dict) -> list[Item]:
    if "lines" in facts:
        return [Item(line["site_name"], line["product_name"], line.get("end_date"), line.get("no_days", False))
                for line in facts["lines"]]
    end = facts["end_date"] if "end_date" in facts else cover and cover.end_date
    if "site" in facts:
        return [Item(facts["site"], facts["product"], end)]
    if cover is None:
        return []
    place = places[cover.client_product_id]
    return [Item(place.site_name, place.product_name, end)]


def month_of(db: Session, month: str | None) -> Month:
    """The decisions of one month of the Cairo calendar, newest first. `month`: "YYYY-MM", this month when not given."""
    this_month = today_in(CAIRO.key).strftime("%Y-%m")
    first = dt.datetime.strptime(month or this_month, "%Y-%m").replace(tzinfo=CAIRO)
    after = (first + dt.timedelta(days=32)).replace(day=1)
    events = list(db.scalars(select(Event).where(Event.kind.in_(LISTED), Event.at >= first, Event.at < after)
                             .order_by(Event.at.desc(), Event.id.desc())))
    names = names_of(db, [event.actor_id for event in events])
    # For events that did not keep them: read once for the whole month.
    bare = [event for event in events if "lines" not in event.detail]
    covers = {cover.id: cover for cover in db.scalars(select(Entitlement).where(
        Entitlement.id.in_({event.entitlement_id for event in bare if event.entitlement_id})))}
    places = clients.places(db, {cover.client_product_id for cover in covers.values()})
    client_names = clients.client_names(db, [e.client_id for e in events if "client_name" not in e.detail])
    numbers = dict(db.execute(select(Agreement.id, Agreement.number).where(
        Agreement.id.in_({e.agreement_id for e in events if e.agreement_id and "number" not in e.detail}))).all())
    rows = []
    for event in events:
        facts = event.detail
        rows.append(Decision(
            event.id, event.at, event.at.astimezone(CAIRO).date(), LISTED[event.kind], event.client_id,
            facts.get("client_name", client_names.get(event.client_id)), event.agreement_id,
            facts.get("number", numbers.get(event.agreement_id)),
            _lines(facts, covers.get(event.entitlement_id), places), event.manager_reason, names.get(event.actor_id),
            facts.get("about"),
            event.kind.removeprefix("reversal_") if event.kind.startswith("reversal_") else None))
    return Month(first.strftime("%Y-%m"), this_month, rows)
