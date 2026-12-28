"""Start the free first year on a product line (CON-11, decision 2 of the M5 plan): one year from the installation date,
for a product that has no cover and never had any. No contract and no billing request is made. It is staff's one click,
not a manager's decision, so no reason is asked."""
import datetime as dt
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from platform_kit import context

from app.clients import api as clients
from app.contracts import events
from app.contracts.cover import today_in
from app.contracts.deals import guard_of
from app.contracts.free_year import free_year_end
from app.contracts.import_preview import CANCELLED_AFTER_GIVING, counts_as_cover
from app.contracts.models import Entitlement, Event


class UnknownLine(Exception):
    """No such product line."""


class MayNotSaveDate(Exception):
    """Saving a missing installation date changes the client's product line, which needs the right to change clients."""


# The last date any cover may be typed with. A later saved installation date is a mistake on the client's page.
LAST_DATE = dt.date(2100, 12, 31)


class DayChanged(Exception):
    """Midnight passed at the site between checking the dates and saving: what was allowed may not be any more."""


class Refused(Exception):
    """A rule is broken. `why` is a fixed text the screens know. `installed_on` and `free_until` go with a free year
    that is already over, for the screen to say the dates."""

    def __init__(self, why: str, installed_on: dt.date | None = None, free_until: dt.date | None = None):
        super().__init__(why)
        self.why, self.installed_on, self.free_until = why, installed_on, free_until


def _said_before(db: Session, cover: Entitlement, line_id: str, typed: dt.date | None) -> bool:
    """Whether this is the same person sending the same request again."""
    said = db.scalar(select(Event).where(Event.entitlement_id == cover.id, Event.kind == "free_year_started"))
    # An imported free year has the same kind of event without what was typed: no request of ours repeats it.
    return said is not None and "typed_installed_on" in said.detail and (
        said.actor_id, cover.client_product_id, said.detail["typed_installed_on"]) == (
        context.current_actor().person_id, line_id, None if typed is None else str(typed))


def _check_never_covered(db: Session, line: clients.CoverLine) -> None:
    """Booked cover counts as cover, also for a later day. Cancelled cover counts only if it had started. Every site of
    the line's family counts: a joined site's history is the history of the site that stays."""
    found = db.scalars(select(Entitlement).where(
        Entitlement.client_product_id.in_(line.family),
        or_(Entitlement.status != "cancelled", Entitlement.cancel_kind.in_(CANCELLED_AFTER_GIVING)))).all()
    counts = [counts_as_cover(cover, ZoneInfo(line.time_zone)) for cover in found]
    if any(counts):
        raise Refused("has had cover")
    if None in counts:  # cancelled with no end time stored: it cannot be told whether it ran
        raise Refused("earlier cover unclear")


def start(db: Session, cover_id: str, line_id: str, version: int, typed: dt.date | None, *,
          may_save_date: bool) -> Entitlement:
    """`version`: the product line as the person saw it, so that a line changed to another product meanwhile gets
    nothing. `typed`: the installation date, asked for when the line has none; it is then saved on the line. The same id
    again answers with the year already started. The caller commits."""
    line = clients.cover_lines(db, [line_id]).get(line_id)
    if line is None:
        raise UnknownLine
    clients.lock_client(db, line.client_id)
    line = clients.cover_lines(db, [line_id])[line_id]  # as it is now that nobody else can change it
    before = db.get(Entitlement, cover_id)
    if before is not None:
        if not _said_before(db, before, line_id, typed):
            raise Refused("already saved otherwise")
        return before
    clients.seen_line(db, line.client_id, line_id, version)  # also refuses an archived line
    if line.in_subscription:
        raise Refused("support is included")
    _check_never_covered(db, line)
    installed_on = line.installed_on or typed
    if installed_on is None:
        raise Refused("installation date needed")
    if typed not in (None, installed_on):
        raise Refused("installation date differs", installed_on=installed_on)
    if installed_on > LAST_DATE:
        raise Refused("installation date out of range", installed_on=installed_on)
    end = free_year_end(installed_on)
    today = today_in(line.time_zone)
    if end < today:
        raise Refused("free year is over", installed_on=installed_on, free_until=end)
    if line.installed_on is None:
        if not may_save_date:
            raise MayNotSaveDate
        clients.set_installed_on(db, line.id, installed_on)
    guard_site_id, guard_from = guard_of(line, end)
    person = context.current_actor().person_id
    cover = Entitlement(id=cover_id, client_product_id=line.id, site_id=line.site_id, product_id=line.product_id,
                        guard_site_id=guard_site_id, guard_from=guard_from, kind="free_first_year",
                        start_date=installed_on, end_date=end, status="active", covered_from=installed_on,
                        start_kind="direct", created_by=person)
    db.add(cover)
    db.flush()
    place = clients.places(db, [line.id])[line.id]
    events.record(db, "free_year_started", client_id=line.client_id, entitlement_id=cover.id, detail={
        "site_id": place.site_id, "site": place.site_name, "product_id": place.product_id,
        "product": place.product_name, "start_date": installed_on, "end_date": end, "typed_installed_on": typed})
    if today_in(line.time_zone) != today:  # everything is saved, nothing committed: asking again gives today's answer
        raise DayChanged
    return cover
