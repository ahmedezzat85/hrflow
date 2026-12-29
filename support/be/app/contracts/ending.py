"""Cover that ends soon, for Renewals and the dashboard (CON-3a). Worked out from the dates when asked."""
import datetime as dt
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.contracts.cover import covers, today_in
from app.contracts.models import STANDING_KINDS, AgreementLine, Entitlement


@dataclass(frozen=True)
class EndingCover:
    entitlement_id: str
    client_id: str
    client_product_id: str
    site_id: str  # where it counts
    product_id: str
    kind: str
    agreement_id: str | None
    agreement_number: str | None
    ends_on: dt.date
    days_left: int  # 0: today is the last day; below 0: ended
    followed: bool  # a renewal is booked, or other standing cover runs on after it
    not_renewing: bool
    renewal_id: str | None = None  # the contract a renewal of it is booked in
    replaced: bool = False  # standing cover that was given already runs on after it
    version: int = 0  # of the cover, and of its contract, read together with the dates above
    agreement_version: int | None = None


def ending_soon(db: Session, within_days: int = 60, *, include_ended: bool = False,
                today: dt.date | None = None, at: dt.datetime | None = None) -> list[EndingCover]:
    """Standing cover that was given and whose last day is at most `within_days` away, soonest first. `include_ended`
    adds what already ended. `today` empty: today at each site, at the
    instant `at` or now. Grace is not listed: the cover it follows is."""
    at = at or dt.datetime.now(dt.timezone.utc)  # one instant for every site
    utc_today = today or today_in("UTC", at)
    day = dt.timedelta(days=1)  # a site's today is at most one day from UTC's
    query = select(Entitlement.client_product_id).where(
        Entitlement.status == "active", Entitlement.kind.in_(STANDING_KINDS),
        Entitlement.end_date <= utc_today + (within_days + 1) * day)
    if not include_ended:
        query = query.where(Entitlement.end_date >= utc_today - day)
    lines = clients.cover_lines(db, db.scalars(query).all())
    found = covers(db, {member for line in lines.values() for member in line.family})
    by_line: dict[str, list] = {}
    for cover in found:
        by_line.setdefault(cover.row.client_product_id, []).append(cover)
    booked = dict(db.execute(select(AgreementLine.renews_entitlement_id, AgreementLine.agreement_id).where(
        AgreementLine.state == "live", AgreementLine.renews_entitlement_id.in_([c.row.id for c in found]))).all())

    listed = []
    for line in lines.values():
        now = today or today_in(line.time_zone, at)
        for cover in by_line.get(line.id, ()):
            row = cover.row
            if row.status != "active" or row.kind not in STANDING_KINDS or row.end_date is None:
                continue
            left = (row.end_date - now).days
            if left > within_days or (left < 0 and not include_ended):
                continue
            runs_on = [other.row.status for member in line.family for other in by_line.get(member, ())
                       if other.row.id != row.id and other.row.status != "cancelled"
                       and other.row.kind in STANDING_KINDS and other.last_day > row.end_date]
            listed.append(EndingCover(
                row.id, line.client_id, line.id, line.counts_at, line.product_id, row.kind, cover.agreement_id,
                cover.agreement_number, row.end_date, left, row.id in booked or bool(runs_on),
                row.not_renewing_at is not None, booked.get(row.id), "active" in runs_on, row.version,
                row.agreement_version))
    return sorted(listed, key=lambda e: (e.ends_on, e.entitlement_id))


def without_archived(db: Session, found: list[EndingCover]) -> list[EndingCover]:
    """Without the cover of archived clients: nobody renews that. For Renewals and the dashboard."""
    archived = clients.archived_ids(db, [e.client_id for e in found])
    return [e for e in found if e.client_id not in archived]
