"""Keeps a client's product line, site and client in place while a system is recorded there (SYS-1a, decision 4).
app/main.py hands this to the clients module beside the contracts check (app.clients.api.set_guard).

A line with any system, also one no longer in use, keeps its product and site: the system's history is read through them.
It cannot be removed while a system on it is in use. The caller holds the client's lock, which every writer of systems
takes too. `line.family` also counts systems of joined sites (CON-12).
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.desk.models import SiteSystem

SYSTEM_HERE = "system is recorded"  # fixed texts the screens know
LINE_HAS_SYSTEM = "line has system"


def _has_system(db: Session, line_ids, in_use_only: bool) -> bool:
    query = select(SiteSystem.id).where(SiteSystem.client_product_id.in_(line_ids))
    if in_use_only:
        query = query.where(SiteSystem.no_longer_in_use_since.is_(None))
    return db.scalar(query.limit(1)) is not None


class SystemGuard:
    def line_change(self, db: Session, line: clients.Line) -> str | None:
        return LINE_HAS_SYSTEM if _has_system(db, line.family, in_use_only=False) else None

    def lines_archive(self, db: Session, lines: list[clients.Line]) -> str | None:
        ids = {line_id for line in lines for line_id in line.family}
        return SYSTEM_HERE if ids and _has_system(db, ids, in_use_only=True) else None

    def site_archive(self, db: Session, site_id: str, time_zone: str, lines: list[clients.Line]) -> str | None:
        # The lines of the site, archived ones too: a system never stays in use on a removed line.
        ids = clients.line_ids_counting_at(db, {site_id})
        return SYSTEM_HERE if ids and _has_system(db, set(ids), in_use_only=True) else None

    def client_archive(self, db: Session, client_id: str, lines: list[clients.Line]) -> str | None:
        return self.lines_archive(db, lines)
