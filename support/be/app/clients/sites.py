"""Adding, changing and archiving a site of a client (CLI-2)."""
import datetime as dt
from functools import lru_cache
from zoneinfo import available_timezones

from sqlalchemy import select
from sqlalchemy.orm import Session

from platform_kit.names import clean_name

from app.clients import guard
from app.clients.models import ClientProduct, ClientSite
from app.clients.records import Refused, added_before, lock, read

REGIONS = ("Africa/", "America/", "Antarctica/", "Asia/", "Atlantic/", "Australia/", "Europe/", "Indian/", "Pacific/")


@lru_cache
def time_zones() -> tuple[str, ...]:
    """The time zones that can be chosen: places, without technical names such as "Etc/GMT+2"."""
    return tuple(sorted(zone for zone in available_timezones() if zone.startswith(REGIONS)))


def _checked(db: Session, client_id: str, site: ClientSite | None, typed: dict[str, str]) -> dict[str, str | None]:
    fields = {name: value.strip() or None for name, value in typed.items()}
    cleaned = clean_name(fields["name"])
    if not cleaned:
        raise Refused("name is needed")
    # A zone saved before stays allowed, also when the list no longer has it.
    if fields["time_zone"] not in time_zones() and not (site and fields["time_zone"] == site.time_zone):
        raise Refused("unknown time zone")
    same_name = select(ClientSite.id).where(ClientSite.client_id == client_id, ClientSite.name_clean == cleaned,
                                            ClientSite.archived_at.is_(None))
    if site is not None:
        same_name = same_name.where(ClientSite.id != site.id)
    if db.scalar(same_name.limit(1)):
        raise Refused("site name is used")
    return fields


def add_site(db: Session, client_id: str, site_id: str, **typed: str) -> None:
    lock(db, client_id)
    if added_before(db, ClientSite, client_id, site_id, {name: value.strip() or None for name, value in typed.items()}):
        return
    db.add(ClientSite(id=site_id, client_id=client_id, **_checked(db, client_id, None, typed)))
    db.flush()


def save_site(db: Session, client_id: str, site_id: str, version: int, **typed: str) -> None:
    lock(db, client_id)
    site = read(db, ClientSite, client_id, site_id, version)
    for field, value in _checked(db, client_id, site, typed).items():
        setattr(site, field, value)
    db.flush()


def archive_site(db: Session, client_id: str, site_id: str, version: int) -> None:
    """Old records and contacts keep it; its product lines are archived with it. A client always has one active site:
    tickets and product lines are for a site."""
    lock(db, client_id)
    site = read(db, ClientSite, client_id, site_id, version)
    if db.scalar(select(ClientSite.id).where(ClientSite.client_id == client_id, ClientSite.id != site_id,
                                             ClientSite.archived_at.is_(None)).limit(1)) is None:
        raise Refused("last site")
    lines = guard.lines_where(db, ClientProduct.site_id == site_id, ClientProduct.archived_at.is_(None))
    guard.check("site_archive", db, site_id, site.time_zone, lines)
    site.archived_at = dt.datetime.now(dt.timezone.utc)
    for line in db.scalars(select(ClientProduct).where(ClientProduct.site_id == site_id,
                                                       ClientProduct.archived_at.is_(None))):
        line.archived_at = site.archived_at
    db.flush()
