"""What needs attention on the Contracts start page (CON-8). Worked out when asked; nothing is stored or changed.

A person sees only the lines they can act on. Support does not know yet what was paid (BIL-3, M6): "released, not paid"
is every contract with cover that was released early and still runs.
"""
import datetime as dt
from dataclasses import dataclass, replace

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.contracts import cover, listing
from app.contracts.ending import ending_soon
from app.contracts.models import Agreement, AgreementLine, Entitlement, Event, ManagerRequest
from app.contracts.numbering import CAIRO
from app.service.people import names_of

WRITE = "contracts.agreement.write"
RELEASE = "contracts.cover.release"


@dataclass(frozen=True)
class Item:
    """One line of "Needs attention". `on`: the day asked, the follow-up date, the last day of cover, or the day of the
    release. Without a contract (a free year, cloud or free cover that ends) there is no number: open the client."""

    kind: str  # release_asked, follow_up, ending, released_unpaid
    client_id: str
    agreement_id: str | None = None
    number: str | None = None
    on: dt.date | None = None
    days: int | None = None  # ending: days left, 0 is today
    by: str | None = None  # release_asked: who asked
    sites: tuple[str, ...] = ()
    lines: int = 0
    client_name: str = ""


def today() -> dt.date:
    return cover.today_in(CAIRO.key)


def _with_lines(db: Session, items: list[Item]) -> list[Item]:
    """Fills in the sites and the number of live lines of the items that name a contract."""
    found: dict[str, list[str]] = {}
    for agreement_id, line_id in db.execute(
            select(AgreementLine.agreement_id, AgreementLine.client_product_id).where(
                AgreementLine.state == "live",
                AgreementLine.agreement_id.in_({item.agreement_id for item in items}))):
        found.setdefault(agreement_id, []).append(line_id)
    places = clients.places(db, {line_id for lines in found.values() for line_id in lines})
    return [replace(item, lines=len(own), sites=tuple(sorted({places[line_id].site_name for line_id in own})))
            for item in items for own in [found.get(item.agreement_id, [])]]


def _release_asked(db: Session) -> list[Item]:
    asked = db.execute(select(ManagerRequest, Agreement).join(Agreement, Agreement.id == ManagerRequest.agreement_id)
                       .where(ManagerRequest.kind == "release", ManagerRequest.status == "open")
                       .order_by(ManagerRequest.asked_at, ManagerRequest.id)).all()
    names = names_of(db, [request.asked_by for request, _ in asked])
    return _with_lines(db, [
        Item("release_asked", agreement.client_id, agreement.id, agreement.number,
             request.asked_at.astimezone(CAIRO).date(), by=names.get(request.asked_by))
        for request, agreement in asked])


def _follow_ups(db: Session) -> list[Item]:
    due = db.scalars(select(Agreement).where(Agreement.status == "proposed", Agreement.follow_up_on <= today())
                     .order_by(Agreement.follow_up_on, Agreement.number)).all()
    return _with_lines(db, [Item("follow_up", a.client_id, a.id, a.number, a.follow_up_on) for a in due])


def _ending(db: Session) -> list[Item]:
    """Cover that ends soon with no renewal and nothing that runs on: one line per contract, or per client and kind
    for cover without a contract. The soonest end counts."""
    groups: dict[tuple, list] = {}
    for one in ending_soon(db, listing.ENDING_DAYS):  # soonest first
        if not one.followed and not one.not_renewing:
            key = one.agreement_id or (one.client_id, one.kind)
            groups.setdefault(key, []).append(one)
    places = clients.places(db, {one.client_product_id for group in groups.values() for one in group})
    return [Item("ending", first.client_id, first.agreement_id, first.agreement_number, first.ends_on, first.days_left,
                 sites=tuple(sorted({places[one.client_product_id].site_name for one in group})), lines=len(group))
            for group in groups.values() for first in group[:1]]


def _released_unpaid(db: Session) -> list[Item]:
    earliest = dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=1)  # a site's day is at most one behind
    released = db.execute(
        select(Entitlement.client_product_id, Entitlement.end_date, Agreement)
        .join(AgreementLine, AgreementLine.id == Entitlement.agreement_line_id)
        .join(Agreement, Agreement.id == AgreementLine.agreement_id)
        .where(Entitlement.status == "active", Entitlement.released_early, Entitlement.end_date >= earliest)).all()
    lines = clients.cover_lines(db, {line_id for line_id, _, _ in released})
    running = {agreement.id: agreement for line_id, end_date, agreement in released
               if end_date >= cover.today_in(lines[line_id].time_zone)}
    when = dict(db.execute(select(Event.agreement_id, func.max(Event.at))
                           .where(Event.kind == "released", Event.agreement_id.in_(running))
                           .group_by(Event.agreement_id)).all())
    items = [Item("released_unpaid", a.client_id, a.id, a.number,
                  when[a.id].astimezone(CAIRO).date() if a.id in when else None) for a in running.values()]
    return _with_lines(db, sorted(items, key=lambda item: (item.on or dt.date.min, item.number)))


def attention(db: Session, permissions: frozenset[str]) -> list[Item]:
    """In the order of the screen: what waits for an answer first."""
    items: list[Item] = []
    if RELEASE in permissions:
        items += _release_asked(db)
    if WRITE in permissions:
        items += _follow_ups(db) + _ending(db)
    if WRITE in permissions or RELEASE in permissions:
        items += _released_unpaid(db)
    names = clients.client_names(db, [item.client_id for item in items])
    return [replace(item, client_name=names[item.client_id]) for item in items]
