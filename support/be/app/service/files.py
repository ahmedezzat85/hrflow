"""Stored files for every module of the Support service (BASE-5).

Modules attach files to their own records through this api, never through the file store directly:

    files = Files(store, scanner)
    row = files.upload(session, module="contracts", record_id=..., filename=..., data=...)
    row, data = files.download(session, file_id, may_read=lambda f: <the module's permission check>)

- Uploads are checked for size and real type (platform_kit.storage), and stored under a random key.
- A new file is `pending` until scanned; only a `clean` file can be downloaded. If the scanner is unavailable at
  upload, the file stays pending and `scan_pending` checks it later.
- Every download is recorded in the audit (who, which file), never the content, in its own transaction: the
  bytes have been read, so the record stays even if the caller's transaction is rolled back.
- Delete removes the bytes and keeps the row, so the audit trail still names the file.
- Erase is the real deletion of a file that should never have been stored: the bytes go at once and the name too.
"""
import datetime as dt
import hashlib
import logging
import time
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from platform_kit import context
from platform_kit.storage import (CLEAN, DEFAULT_ALLOWED, DEFAULT_MAX_BYTES, INFECTED, PENDING, FileStore, Scanner,
                                  UploadRefused, check_upload, safe_display_name)

from app.service import audit
from app.service.models import StoredFile

log = logging.getLogger("support.files")

MODULES = {"contracts", "desk", "clients", "service"}
ERASED_NAME = "deleted file"

__all__ = ["Files", "FileRefused", "UploadRefused", "StoredFile", "PENDING", "CLEAN", "INFECTED"]


class FileRefused(Exception):
    """A download or delete was refused. `status` is the HTTP answer to give; `reason` is safe to show."""

    def __init__(self, reason: str, status: int):
        super().__init__(reason)
        self.reason, self.status = reason, status


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


class Files:
    def __init__(self, store: FileStore, scanner: Scanner | None = None, *, max_bytes: int = DEFAULT_MAX_BYTES,
                 allowed: frozenset[str] = DEFAULT_ALLOWED):
        self.store, self.scanner, self.max_bytes, self.allowed = store, scanner, max_bytes, allowed

    def _scan(self, row: StoredFile, data: bytes) -> None:
        if self.scanner is None:
            return
        try:
            result = self.scanner.scan(data)
        except Exception as exc:  # the scanner being down must not lose the upload
            log.warning("scan postponed for file %s: %s", row.id, type(exc).__name__, extra={"event": "file_scan_later"})
            return
        if result not in (CLEAN, INFECTED):
            log.warning("scanner answered %r for file %s; kept pending", str(result)[:20], row.id)
            return
        row.scan_status, row.scanned_at = result, _now()
        if result == INFECTED:
            log.error("infected file blocked: %s", row.id, extra={"event": "file_infected"})

    def upload(self, session, *, module: str, record_id: str, filename: str, data: bytes,
               allowed: frozenset[str] | None = None) -> StoredFile:
        """Checks and stores a file in the caller's transaction. Raises UploadRefused with a reason to show."""
        if module not in MODULES:
            raise ValueError(f"unknown module {module!r}")
        checked = check_upload(data, max_bytes=self.max_bytes, allowed=allowed or self.allowed)
        key = self.store.put(data)
        row = StoredFile(
            id=str(uuid.uuid4()), module=module, record_id=str(record_id), display_name=safe_display_name(filename),
            content_type=checked.content_type, size_bytes=checked.size, sha256=checked.sha256, storage_key=key,
            scan_status=PENDING, uploaded_by=context.current_actor().person_id if context.current_actor() else None,
            created_at=_now(),
        )
        self._scan(row, data)
        session.add(row)
        session.flush()
        return row

    def scan_pending(self, session, limit: int = 50) -> int:
        """Scans files still pending (the scanner was down at upload). Returns how many got a result."""
        if self.scanner is None:
            return 0
        done = 0
        rows = session.scalars(select(StoredFile).where(StoredFile.scan_status == PENDING,
                                                        StoredFile.deleted_at.is_(None))
                               .order_by(StoredFile.created_at).limit(limit).with_for_update(skip_locked=True))
        for row in rows.all():
            self._scan(row, self.store.get(row.storage_key))
            done += row.scan_status != PENDING
        session.flush()
        return done

    def _get(self, session, file_id: str) -> StoredFile:
        row = session.get(StoredFile, file_id)
        if row is None or row.deleted_at is not None:
            raise FileRefused("file not found", 404)
        return row

    def download(self, session, file_id: str, *, may_read) -> tuple[StoredFile, bytes]:
        """Returns the file if the person may read it and the scan found it clean; records the download."""
        row = self._get(session, file_id)
        if not may_read(row):
            raise FileRefused("you cannot open this file", 403)
        if row.scan_status == PENDING:
            raise FileRefused("the file is still being checked for viruses; try again shortly", 409)
        if row.scan_status != CLEAN:
            raise FileRefused("the file was blocked by the virus check", 403)
        data = self.store.get(row.storage_key)
        if hashlib.sha256(data).hexdigest() != row.sha256:
            log.error("stored file %s does not match its checksum", row.id, extra={"event": "file_corrupt"})
            raise FileRefused("the file is damaged; ask an administrator", 500)
        with Session(bind=session.get_bind()) as own:
            audit.record_view(own, row, "storage_key")
            own.commit()
        return row, data

    def list_for(self, session, module: str, record_id: str) -> list[StoredFile]:
        return list(session.scalars(select(StoredFile).where(
            StoredFile.module == module, StoredFile.record_id == str(record_id), StoredFile.deleted_at.is_(None))
            .order_by(StoredFile.created_at)))

    def delete(self, session, file_id: str, *, may_delete) -> StoredFile:
        """Marks the file deleted (audited). Its bytes are removed later by `purge`, so a rolled-back delete
        never loses a file."""
        row = self._get(session, file_id)
        if not may_delete(row):
            raise FileRefused("you cannot delete this file", 403)
        row.deleted_at = _now()
        session.flush()
        return row

    def erase(self, session, file_id: str, *, may_delete) -> StoredFile:
        """For a file that should never have been stored: removes the bytes now and forgets its name; the row stays,
        so who added and removed it is still known. The bytes go before the caller commits: a failed commit leaves
        a row without bytes, and erasing again finishes it. Erasing twice is harmless."""
        row = session.get(StoredFile, file_id, with_for_update=True, populate_existing=True)
        if row is None:
            raise FileRefused("file not found", 404)
        if not may_delete(row):
            raise FileRefused("you cannot delete this file", 403)
        self.store.delete(row.storage_key)
        row.deleted_at = row.deleted_at or _now()
        row.display_name = ERASED_NAME
        session.flush()
        return row

    def purge(self, session, older_than_seconds: int = 3600) -> int:
        """Removes the bytes of deleted files, and bytes no row refers to (an upload whose transaction rolled
        back). Recent ones are kept, because their upload may still be finishing. The rows stay for the audit."""
        rows = session.execute(select(StoredFile.storage_key, StoredFile.deleted_at)).all()
        known = {key for key, deleted in rows if deleted is None}
        cutoff, removed = time.time() - older_than_seconds, 0
        for key in self.store.list():
            if key not in known and self.store.modified_at(key) < cutoff:
                self.store.delete(key)
                removed += 1
        return removed
