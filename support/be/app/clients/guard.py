"""What may stop a change of a product line, a site or a client. Contracts and cover hang on them, and the clients module
may not call that module, so app/main.py hands the check in (set_guard).

A guard has `line_change(db, line)`, `lines_archive(db, lines)`, `site_archive(db, site_id, time_zone, lines)` and
`client_archive(db, client_id, lines)`; each answers a fixed text the screens know, or None. Without a guard every such
change fails: cover must never be moved because something was not connected.
"""
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients.models import ClientProduct, ClientSite

_guard = None


class Refused(Exception):
    """The change breaks a rule. `why` is a fixed text without anything typed; the screens know it."""

    def __init__(self, why: str):
        super().__init__(why)
        self.why = why


@dataclass(frozen=True)
class Line:
    id: str
    site_id: str
    product_id: str
    time_zone: str  # of its site


def set_guard(guard) -> None:
    global _guard
    _guard = guard


def lines_where(db: Session, *where) -> list[Line]:
    found = db.execute(select(ClientProduct.id, ClientProduct.site_id, ClientProduct.product_id, ClientSite.time_zone)
                       .join(ClientSite, ClientSite.id == ClientProduct.site_id).where(*where))
    return [Line(*row) for row in found]


def check(change: str, db: Session, *args) -> None:
    """Call before the change, with the client's row locked."""
    if _guard is None:
        raise RuntimeError("no guard is connected (app.clients.api.set_guard)")
    why = getattr(_guard, change)(db, *args)
    if why:
        raise Refused(why)
