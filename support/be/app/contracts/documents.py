"""The signed file of a contract (CON-10): PDF only, up to 20 MB, every earlier version kept. The bytes and the scan
state are BASE-5's (app/service/files.py): a file can be opened only once a scan found it clean.
"""
import hashlib

from sqlalchemy import select
from sqlalchemy.orm import Session

from platform_kit.storage import PDF, FileStore, LocalFolderStore, Scanner

from app.contracts.models import Agreement
from app.service.files import CLEAN, INFECTED, Files, FileRefused, StoredFile, UploadRefused
from app.service.people import names_of

MODULE = "contracts"
MOST_BYTES = 20 * 1024 * 1024
_STATES = {CLEAN: "ready", INFECTED: "refused"}  # anything else is still waiting to be checked


class UnknownFile(LookupError):
    """No such contract, or no such file of it."""


class Refused(ValueError):
    """The file is not taken. `why` is a fixed text the screens know."""

    def __init__(self, why: str):
        super().__init__(why)
        self.why = why


def files_for(store: FileStore, scanner: Scanner | None = None) -> Files:
    return Files(store, scanner, max_bytes=MOST_BYTES, allowed=frozenset({PDF}))


def store_at(root: str) -> FileStore:
    return LocalFolderStore(root)


def _contract(db: Session, agreement_id: str, *, lock: bool = False) -> None:
    wanted = select(Agreement.id).where(Agreement.id == agreement_id)
    if "\0" in agreement_id or db.scalar(wanted.with_for_update() if lock else wanted) is None:
        raise UnknownFile


def _rows(db: Session, agreement_id: str) -> list[StoredFile]:
    """Newest first: the first is the signed file, the rest are the earlier versions."""
    return list(db.scalars(select(StoredFile).where(
        StoredFile.module == MODULE, StoredFile.record_id == agreement_id, StoredFile.deleted_at.is_(None))
        .order_by(StoredFile.created_at.desc(), StoredFile.id)))


def listed(db: Session, agreement_id: str) -> list[dict]:
    _contract(db, agreement_id)
    rows = _rows(db, agreement_id)
    names = names_of(db, [row.uploaded_by for row in rows])
    return [{"id": row.id, "name": row.display_name, "size": row.size_bytes, "added_at": row.created_at,
             "added_by": names.get(row.uploaded_by), "state": _STATES.get(row.scan_status, "waiting")} for row in rows]


def add(db: Session, files: Files, agreement_id: str, name: str, data: bytes) -> None:
    """Adds a version. The same bytes as the newest one add nothing: a save sent again after a lost answer, or
    pressed twice, stays one version."""
    _contract(db, agreement_id, lock=True)  # two uploads of one contract take turns
    newest = next(iter(_rows(db, agreement_id)), None)
    if newest is not None and newest.scan_status != INFECTED and newest.sha256 == hashlib.sha256(data).hexdigest():
        return
    if not name.lower().endswith(".pdf"):
        name = f"{name[:196]}.pdf"
    try:
        row = files.upload(db, module=MODULE, record_id=agreement_id, filename=name, data=data)
    except UploadRefused:
        raise Refused("not a pdf") from None
    if row.scan_status == INFECTED:  # not saved: the caller's transaction is not committed
        files.store.delete(row.storage_key)
        raise Refused("did not pass the check")


def open_file(db: Session, files: Files, agreement_id: str, file_id: str) -> tuple[str, bytes]:
    """The name and the bytes, and a record of who opened it. Only a clean file (FileRefused otherwise)."""
    _contract(db, agreement_id)
    row = None if "\0" in file_id else db.get(StoredFile, file_id)
    if row is None or row.module != MODULE or row.record_id != agreement_id or row.deleted_at is not None:
        raise UnknownFile
    row, data = files.download(db, file_id, may_read=lambda _f: True)  # the route checked the permission
    return row.display_name, data


__all__ = ["FileRefused", "MOST_BYTES", "Refused", "UnknownFile", "add", "files_for", "listed", "open_file",
           "store_at"]
