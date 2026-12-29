"""Product releases (SYS-1).

- **Current** is the highest version number (decision 1), also when it is marked "known fault" or was released before a
  lower one. It is worked out, never stored.
- A product whose support is included in the subscription has no releases. A release is added only to a supported,
  active product; the releases a product has stay, and can still be marked, when it stops being one.
- A release is removed only while no history names it and no other release says it is fixed in it.
"""
import datetime as dt
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.clients import api as clients
from app.desk.models import KNOWN_FAULT, ProductRelease, VersionRecord
from app.desk.versions import version_parts

COMPANY_ZONE = ZoneInfo("Africa/Cairo")

# Fixed texts the screens know.
NOT_A_NUMBER = "not a version number"
NUMBER_USED = "number is used"
AFTER_TODAY = "after today"
FAULT_NEEDED = "fault is needed"
BAD_FIX = "not a release to be fixed in"
NOT_CHOOSABLE = "product cannot have versions"
ALREADY_ADDED = "already added"
USED = "release is used"
IS_A_FIX = "release is named as a fix"


class Refused(Exception):
    def __init__(self, why: str):
        super().__init__(why)
        self.why = why


class Unknown(Exception):
    """No such product or release, or a product that has no releases."""


class ChangedMeanwhile(Exception):
    def __init__(self, release_id: str):
        super().__init__(release_id)
        self.release_id = release_id


def today() -> dt.date:
    return dt.datetime.now(COMPANY_ZONE).date()


def product(db: Session, product_id: str, lock: bool = False) -> clients.SupportedProduct:
    """A product that may have releases."""
    found = clients.supported_product(db, product_id, lock=lock)
    if found is None or found.included_in_subscription:
        raise Unknown
    return found


def can_add(found: clients.SupportedProduct) -> bool:
    return found.is_active and found.is_supported


def releases_of(db: Session, *product_ids: str) -> list[ProductRelease]:
    """Highest number first."""
    return list(db.scalars(select(ProductRelease).where(ProductRelease.product_id.in_(product_ids))
                           .order_by(ProductRelease.parts.desc())))


def _values(db: Session, product_id: str, release_id: str, *, number: str, released_on: dt.date, note: str,
            state: str, fault: str, fixed_in_id: str) -> dict:
    """The columns to store, or why not. A release that is not "known fault" keeps no fault and no fix."""
    number, note, fault = number.strip(), note.strip(), fault.strip()
    parts = version_parts(number)
    if parts is None:
        raise Refused(NOT_A_NUMBER)
    if released_on > today():
        raise Refused(AFTER_TODAY)
    if state != KNOWN_FAULT:
        fault, fixed_in_id = "", ""
    elif not fault:
        raise Refused(FAULT_NEEDED)
    if fixed_in_id:
        fixed = db.get(ProductRelease, fixed_in_id)
        if fixed is None or fixed.product_id != product_id or fixed.id == release_id:
            raise Refused(BAD_FIX)
    used = db.scalar(select(ProductRelease.id).where(ProductRelease.product_id == product_id,
                                                     ProductRelease.parts == parts, ProductRelease.id != release_id))
    if used:
        raise Refused(NUMBER_USED)
    return {"number": number, "parts": parts, "released_on": released_on, "note": note or None, "state": state,
            "fault": fault or None, "fixed_in_id": fixed_in_id or None}


def add(db: Session, product_id: str, release_id: str, person_id: str, **typed) -> None:
    """The same id and values again change nothing. Other values with the same id are refused: the first press was
    stored although its answer was lost, and what was corrected since must not be dropped silently."""
    found = product(db, product_id, lock=True)
    already = db.get(ProductRelease, release_id)
    if already is not None:
        if already.product_id != product_id:
            raise Unknown
        stored = (already.number, already.released_on, already.note or "")
        if stored != (typed["number"].strip(), typed["released_on"], typed["note"].strip()):
            raise Refused(ALREADY_ADDED)
        return
    if not can_add(found):
        raise Refused(NOT_CHOOSABLE)
    values = _values(db, product_id, release_id, **typed)
    try:
        with db.begin_nested():
            db.add(ProductRelease(id=release_id, product_id=product_id, created_by=person_id, **values))
    except IntegrityError:  # someone added this number, or this press, a moment ago
        if db.get(ProductRelease, release_id, populate_existing=True) is None:
            raise Refused(NUMBER_USED) from None


def _seen(db: Session, release_id: str, version: int) -> ProductRelease:
    """The release, locked, as the person saw it. The product is locked first: writers of one product's releases take
    turns, so two that name each other as the fix cannot deadlock."""
    product_id = db.scalar(select(ProductRelease.product_id).where(ProductRelease.id == release_id))
    if product_id is None:
        raise Unknown
    product(db, product_id, lock=True)
    release = db.scalar(select(ProductRelease).where(ProductRelease.id == release_id).with_for_update()
                        .execution_options(populate_existing=True))
    if release is None:
        raise Unknown
    if release.version != version:
        raise ChangedMeanwhile(release_id)
    return release


def save(db: Session, release_id: str, version: int, **typed) -> str:
    """Returns the product's id."""
    release = _seen(db, release_id, version)
    values = _values(db, release.product_id, release_id, **typed)
    try:
        with db.begin_nested():
            for name, value in values.items():
                setattr(release, name, value)
    except IntegrityError:
        raise Refused(NUMBER_USED) from None
    return release.product_id


def remove(db: Session, release_id: str, version: int) -> str:
    """Returns the product's id."""
    release = _seen(db, release_id, version)
    product_id = release.product_id
    if db.scalar(select(VersionRecord.id).where(VersionRecord.release_id == release_id).limit(1)):
        raise Refused(USED)
    if db.scalar(select(ProductRelease.id).where(ProductRelease.fixed_in_id == release_id).limit(1)):
        raise Refused(IS_A_FIX)
    try:
        with db.begin_nested():
            db.delete(release)
    except IntegrityError:  # recorded at a site a moment ago
        raise Refused(USED) from None
    return product_id
