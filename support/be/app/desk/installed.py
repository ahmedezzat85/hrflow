"""Which version every system in use is on: what the release screens and the list of sites count."""
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.desk import history, systems
from app.desk.models import SiteSystem


@dataclass(frozen=True)
class Installed:
    system: SiteSystem
    line: clients.CoverLine  # its site is `line.counts_at`
    release_id: str | None  # null: not recorded


def in_use(db: Session) -> list[Installed]:
    """Every system in use, of clients that are not archived. The number of queries does not grow with them."""
    found = list(db.scalars(select(SiteSystem).where(SiteSystem.no_longer_in_use_since.is_(None))))
    lines = clients.cover_lines(db, {s.client_product_id for s in found})
    archived = clients.archived_ids(db, {line.client_id for line in lines.values()})
    records = systems.records_of(db, [s.id for s in found])
    return [Installed(s, lines[s.client_product_id], history.version_of(records.get(s.id, [])))
            for s in found if lines[s.client_product_id].client_id not in archived]
