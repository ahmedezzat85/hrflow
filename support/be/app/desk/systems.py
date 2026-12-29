"""The systems installed at a site (SYS-2a): adding, naming and taking one out of use, and what each one is at.

- A system belongs to the client's product line; its site and client are read from that line.
- **The version is never typed or stored.** It is the release of the newest history record by the day it happened, then
  by when it was recorded. A change of settings says nothing about the version.
- Every writer locks the client first (as writers of its product lines do) and reads after that.
"""
import datetime as dt
from collections.abc import Collection
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.desk import releases
from app.desk.models import ProductRelease, SiteSystem, VersionRecord

FIRST_INSTALLATION = "first_installation"
FOUND = "found_on_inspection"

NOT_CHOOSABLE = "product cannot be chosen"
NOT_A_RELEASE = "not a version of the product"
AFTER_TODAY = "after today"
ALREADY_ADDED = "already added"
ARCHIVED = "client is archived"
SITE_GONE = "site is not in use"
OUT_OF_USE = "system is no longer in use"


class Unknown(Exception):
    """No such site or system."""


class Refused(Exception):
    def __init__(self, why: str):
        super().__init__(why)
        self.why = why


class NotAllowed(Exception):
    """The product is new to the client, and the person may not add products to clients."""


class ChangedMeanwhile(Exception):
    def __init__(self, system_id: str):
        super().__init__(system_id)
        self.system_id = system_id


def today_at(time_zone: str) -> dt.date:
    return dt.datetime.now(ZoneInfo(time_zone)).date()


def choosable(product: clients.SupportedProduct) -> bool:
    return releases.can_add(product) and not product.included_in_subscription


def site(db: Session, site_id: str) -> clients.SiteAt:
    found = clients.site_at(db, site_id)
    if found is None or not found.in_use:
        raise Unknown
    return found


def systems_at(db: Session, site_id: str) -> tuple[list[SiteSystem], dict[str, str]]:
    """The systems shown at this site, also those of sites joined into it, and the product line ids counting there."""
    lines = clients.line_ids_counting_at(db, [site_id])
    found = db.scalars(select(SiteSystem).where(SiteSystem.client_product_id.in_(lines))
                       .order_by(SiteSystem.created_at, SiteSystem.id))
    return list(found), lines


def records_of(db: Session, system_ids: Collection[str]) -> dict[str, list[VersionRecord]]:
    """Each system's history, oldest first. One query."""
    found = db.scalars(select(VersionRecord).where(VersionRecord.system_id.in_(set(system_ids)))
                       .order_by(VersionRecord.happened_on, VersionRecord.recorded_at))
    history: dict[str, list[VersionRecord]] = {}
    for record in found:
        history.setdefault(record.system_id, []).append(record)
    return history


def version_of(records: list[VersionRecord]) -> str | None:
    """The release the system is on; `records` oldest first."""
    return next((r.release_id for r in reversed(records) if r.release_id is not None), None)


def _lock_client(db: Session, client_id: str) -> None:
    try:
        clients.lock_client(db, client_id)
    except clients.RecordChanged:
        raise Refused(ARCHIVED)


def add(db: Session, site_id: str, system_id: str, person_id: str, *, product_id: str, release_id: str,
        installed_on: dt.date | None, name: str, may_add_product: bool) -> None:
    """The same id and values again change nothing. A product new to the client is added to its products, in the same
    transaction and without cover. An empty installation date of the product line takes the one typed here."""
    at = site(db, site_id)
    _lock_client(db, at.client_id)
    at = site(db, site_id)  # read again: joined or archived while this waited
    name = name.strip() or None
    already = db.get(SiteSystem, system_id)
    if already is not None:
        _same(db, already, at, product_id, release_id, installed_on, name)
        return
    # Locked: its releases are not removed, and it is not archived, before this is stored.
    product = clients.supported_product(db, product_id, lock=True)
    if product is None or not choosable(product):
        raise Refused(NOT_CHOOSABLE)
    if release_id:
        release = db.get(ProductRelease, release_id)
        if release is None or release.product_id != product_id:
            raise Refused(NOT_A_RELEASE)
    today = today_at(at.time_zone)
    if installed_on is not None and installed_on > today:
        raise Refused(AFTER_TODAY)
    line_id = clients.line_for(db, at.client_id, site_id, product_id, may_add=may_add_product)
    if line_id is None:
        raise NotAllowed
    if installed_on is not None:
        clients.set_installed_on(db, line_id, installed_on)
    db.add(SiteSystem(id=system_id, client_product_id=line_id, name=name, created_by=person_id))
    db.flush()
    if release_id:
        db.add(VersionRecord(system_id=system_id, release_id=release_id, recorded_by=person_id,
                             kind=FIRST_INSTALLATION if installed_on else FOUND, happened_on=installed_on or today))
        db.flush()


def _same(db: Session, system: SiteSystem, at: clients.SiteAt, product_id: str, release_id: str,
          installed_on: dt.date | None, name: str | None) -> None:
    """A second press, or a retry after a lost answer. With other values it is no repeat: nothing typed is dropped."""
    line = clients.places(db, [system.client_product_id])[system.client_product_id]
    if system.client_product_id not in clients.line_ids_counting_at(db, [at.id]):
        raise Unknown
    records = records_of(db, [system.id]).get(system.id, [])
    first = records[0] if records else None
    if (line.product_id, system.name, first.release_id if first else "") != (product_id, name, release_id) or (
            first is not None and installed_on != (first.happened_on if first.kind == FIRST_INSTALLATION else None)):
        raise Refused(ALREADY_ADDED)


def _seen(db: Session, system_id: str, version: int) -> tuple[SiteSystem, clients.CoverLine]:
    """The system, locked, as the person saw it, and its product line."""
    line_id = db.scalar(select(SiteSystem.client_product_id).where(SiteSystem.id == system_id))
    if line_id is None:
        raise Unknown
    line = clients.cover_lines(db, [line_id])[line_id]
    _lock_client(db, line.client_id)
    system = db.scalar(select(SiteSystem).where(SiteSystem.id == system_id).with_for_update()
                       .execution_options(populate_existing=True))
    line = clients.cover_lines(db, [system.client_product_id])[system.client_product_id]
    if system.version != version:
        raise ChangedMeanwhile(system_id)
    if system.no_longer_in_use_since is not None:
        raise Refused(OUT_OF_USE)
    return system, line


def rename(db: Session, system_id: str, version: int, name: str) -> str:
    """The id of the site it is shown at."""
    system, line = _seen(db, system_id, version)
    system.name = name.strip() or None
    db.flush()
    return line.counts_at


def retire(db: Session, system_id: str, version: int) -> str:
    system, line = _seen(db, system_id, version)
    system.no_longer_in_use_since = today_at(line.time_zone)
    db.flush()
    return line.counts_at
