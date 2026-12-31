"""Recording a change of an installed system (SYS-3). History is only added to."""
import datetime as dt

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.desk import history, systems
from app.desk.models import ProductRelease, SiteSystem, VersionRecord

SETTINGS = "settings_change"
UPGRADE, DOWNGRADE = "upgrade", "downgrade"
NEEDS_NOTE = (systems.FOUND, SETTINGS, history.CORRECTION)

NOTE_NEEDED = "note is needed"
DATE_NEEDED = "date is needed"
NOT_HIGHER = "upgrade is not higher"
NOT_LOWER = "downgrade is not lower"
NO_ENTRY = "not an entry to correct"


def record(db: Session, system_id: str, record_id: str, person_id: str, *, kind: str, release_id: str,
           happened_on: dt.date | None, note: str, corrects_id: str, ticket_id: str | None = None) -> None:
    """The same id and values again change nothing."""
    line_id = db.scalar(select(SiteSystem.client_product_id).where(SiteSystem.id == system_id))
    if line_id is None:
        raise systems.Unknown
    # Writers of one client take turns, so each sees what the one before recorded.
    systems.lock_client(db, clients.cover_lines(db, [line_id])[line_id].client_id)
    system = db.scalar(select(SiteSystem).where(SiteSystem.id == system_id).with_for_update()
                       .execution_options(populate_existing=True))
    line = clients.cover_lines(db, [system.client_product_id])[system.client_product_id]
    records = systems.records_of(db, [system_id]).get(system_id, [])
    note = note.strip()

    replaced = None
    if kind == history.CORRECTION:
        replaced = next((r for r in records if r.id == corrects_id), None)
        if replaced is None:
            raise systems.Refused(NO_ENTRY)
        happened_on = replaced.happened_on
    wants_release = (history.originals(records)[replaced.id].kind if replaced else kind) != SETTINGS
    release_id = release_id if wants_release else ""
    values = (kind, release_id or None, happened_on, note or None, replaced.id if replaced else None)

    already = db.get(VersionRecord, record_id)
    if already is not None:
        if already.system_id != system_id or (already.kind, already.release_id, already.happened_on, already.note,
                                              already.corrects_id) != values:
            raise systems.Refused(systems.ALREADY_ADDED)
        return
    if system.no_longer_in_use_since is not None:
        raise systems.Refused(systems.OUT_OF_USE)
    if replaced is not None and any(r.corrects_id == replaced.id for r in records):
        raise systems.Refused(NO_ENTRY)  # someone corrected it first
    if happened_on is None:
        raise systems.Refused(DATE_NEEDED)
    if happened_on > systems.today_at(line.time_zone):
        raise systems.Refused(systems.AFTER_TODAY)
    if kind in NEEDS_NOTE and not note:
        raise systems.Refused(NOTE_NEEDED)
    if wants_release:
        # Locked: the release is not removed before this is stored.
        clients.supported_product(db, line.product_id, lock=True)
        release = db.get(ProductRelease, release_id) if release_id else None
        if release is None or release.product_id != line.product_id:
            raise systems.Refused(systems.NOT_A_RELEASE)
        if kind in (UPGRADE, DOWNGRADE):
            _direction(db, records, kind, release, happened_on)
    db.add(VersionRecord(id=record_id, system_id=system_id, kind=kind, release_id=release_id or None,
                         happened_on=happened_on, note=note or None,
                         corrects_id=replaced.id if replaced else None, recorded_by=person_id, ticket_id=ticket_id))
    db.flush()


def _direction(db: Session, records: list[VersionRecord], kind: str, release: ProductRelease,
               happened_on: dt.date) -> None:
    """Against the version before it on that date. None recorded before: nothing to compare with."""
    before = history.version_of([r for r in records if r.happened_on <= happened_on])
    if before is None:
        return
    parts = db.get(ProductRelease, before).parts
    if kind == UPGRADE and not release.parts > parts:
        raise systems.Refused(NOT_HIGHER)
    if kind == DOWNGRADE and not release.parts < parts:
        raise systems.Refused(NOT_LOWER)
