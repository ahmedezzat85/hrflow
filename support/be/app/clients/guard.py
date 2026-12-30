"""What may stop a change of a product line, a site or a client. Contracts and cover hang on them, and the clients module
may not call those modules, so app/main.py hands the checks in (set_guard): contracts for cover, desk for installed
systems. The first one that objects decides.

A guard has `line_change(db, line)`, `lines_archive(db, lines)`, `site_archive(db, site_id, time_zone, lines)` and
`client_archive(db, client_id, lines)`; each answers a fixed text the screens know, or None. Without a guard every such
change fails: cover must never be moved because something was not connected. A guard with `line_added(db, line)` is also
told of a product that is new to a client (CON-13).

Moving a duplicate client (CON-12): `client_records(db, client_id)` counts, by name, what a guard's module holds of a
client, for the preview, and `client_moved(db, duplicate_id, right_id)` moves it in the same transaction.
"""
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients.models import ClientProduct, ClientSite

_guards: tuple = ()


class Refused(Exception):
    """The change breaks a rule. `why` is a fixed text without anything typed; the screens know it."""

    def __init__(self, why: str):
        super().__init__(why)
        self.why = why


class DayChanged(Exception):
    """Midnight passed at the site while something that depends on its day was being saved: nothing of it may be
    kept."""


@dataclass(frozen=True)
class Line:
    id: str
    site_id: str
    product_id: str
    time_zone: str  # of its site
    family: tuple[str, ...]  # its id and the lines of the same product at sites joined into its site


def set_guard(*guards) -> None:
    global _guards
    _guards = guards


def lines_where(db: Session, *where) -> list[Line]:
    found = db.execute(select(ClientProduct.id, ClientProduct.site_id, ClientProduct.product_id, ClientSite.time_zone)
                       .join(ClientSite, ClientSite.id == ClientProduct.site_id).where(*where))
    return [Line(*row, _family(db, row.id, row.site_id, row.product_id)) for row in found.all()]


def _family(db: Session, line_id: str, site_id: str, product_id: str) -> tuple[str, ...]:
    """A joined site keeps its lines and what hangs on them (CON-12); joins can follow one another."""
    joined = select(ClientSite.id).where(ClientSite.merged_into_id == site_id).cte(recursive=True)
    joined = joined.union_all(select(ClientSite.id).join(joined, ClientSite.merged_into_id == joined.c.id))
    earlier = db.scalars(select(ClientProduct.id).where(ClientProduct.site_id.in_(select(joined.c.id)),
                                                        ClientProduct.product_id == product_id))
    return (line_id, *earlier)


def site_time_zones(db: Session, site_ids: set[str]) -> dict[str, str]:
    return dict(db.execute(select(ClientSite.id, ClientSite.time_zone).where(ClientSite.id.in_(site_ids))).all())


def site_zone(db: Session, client_id: str, site_id: str) -> str | None:
    """The time zone of this client's site. None: not a site of this client, or archived: no line can be added there."""
    return db.scalar(select(ClientSite.time_zone).where(
        ClientSite.id == site_id, ClientSite.client_id == client_id, ClientSite.archived_at.is_(None)))


def check(change: str, db: Session, *args) -> None:
    """Call before the change, with the client's row locked."""
    if not _guards:
        raise RuntimeError("no guard is connected (app.clients.api.set_guard)")
    for guard in _guards:
        why = getattr(guard, change)(db, *args)
        if why:
            raise Refused(why)


def records_of(db: Session, client_id: str) -> dict[str, int]:
    """What other modules hold of a client, by name."""
    if not _guards:
        raise RuntimeError("no guard is connected (app.clients.api.set_guard)")
    return {name: count for guard in _guards if hasattr(guard, "client_records")
            for name, count in guard.client_records(db, client_id).items()}


def tell(news: str, db: Session, *args) -> None:
    """Call after the change, in the same transaction, with the client's row locked."""
    if not _guards:
        raise RuntimeError("no guard is connected (app.clients.api.set_guard)")
    for guard in _guards:
        if hasattr(guard, news):
            getattr(guard, news)(db, *args)
