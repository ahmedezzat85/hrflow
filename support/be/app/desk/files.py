"""The files of a ticket (TKT-6), attached in the client conversation or the team discussion.

- The bytes, the type check and the scan state are BASE-5's (app/service/files.py). A file opens only once a scan found
  it clean; without a scanner it waits.
- A file is one entry of the thread: a message without words and its `ticket_file`. The browser makes the entry's id, so
  a retry after a lost answer adds nothing twice.
- "Delete for good" removes the bytes of every copy on any ticket, forgets their names and keeps who and why in the
  ticket's history.
- File names and reasons are never logged or audited.
"""
import datetime as dt
import hashlib
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from platform_kit.storage import DOCX, JPEG, PDF, PNG, TEXT, XLSX, FileStore, Scanner, is_dicom, safe_display_name

from app.desk import life, tickets
from app.desk.models_tickets import CLIENT_SIDE, CLOSED, IN, Ticket, TicketEvent, TicketFile, TicketMessage
from app.service.files import CLEAN, INFECTED, Files, FileRefused, StoredFile, UploadRefused

MODULE = "desk"
MOST_BYTES = 20 * 1024 * 1024
PURGED = "file_purged"

# Fixed texts the screen knows.
CLOSED_TICKET = "ticket is closed"
ALREADY_ADDED = "already added"
EMPTY = "empty file"
MEDICAL_IMAGE = "medical image"
NOT_ACCEPTED = "type not accepted"
FAILED_CHECK = "did not pass the check"

# Names that say "program, script or archive". The content is checked too; this catches the scripts that are plain text.
_REFUSED_ENDINGS = (
    ".7z", ".bash", ".bat", ".cmd", ".com", ".dcm", ".dicom", ".dll", ".docm", ".exe", ".gz", ".hta", ".htm", ".html",
    ".jar", ".js", ".jse", ".lnk", ".mjs", ".msi", ".php", ".pl", ".ps1", ".psm1", ".py", ".pyw", ".rar", ".rb", ".reg",
    ".scr", ".sh", ".svg", ".tar", ".vbe", ".vbs", ".wsf", ".wsh", ".xlsm", ".zip")
# A name that does not end as its content does gets the right ending, so a download is opened as what it is.
_ENDINGS = {PDF: (".pdf",), PNG: (".png",), JPEG: (".jpg", ".jpeg"), DOCX: (".docx",), XLSX: (".xlsx",),
            TEXT: (".txt", ".log", ".csv", ".md", ".json", ".ini", ".cfg", ".conf", ".yaml", ".yml")}


@dataclass(frozen=True)
class Shown:
    """One file as the thread shows it. A deleted one has no name, and who deleted it, when and why."""

    id: str
    name: str | None
    size: int
    state: str  # waiting | ready | refused | deleted
    removed_by: str | None = None  # a person's id
    removed_at: dt.datetime | None = None
    reason: str | None = None


def files_for(store: FileStore, scanner: Scanner | None = None) -> Files:
    return Files(store, scanner, max_bytes=MOST_BYTES)


def shown(db: Session, ticket_id: str) -> dict[str, Shown]:
    """The files of a ticket, by the id of their thread entry."""
    purged = {e.detail["file_id"]: e for e in db.scalars(select(TicketEvent).where(
        TicketEvent.ticket_id == ticket_id, TicketEvent.kind == PURGED))}
    found = {}
    for file, stored in db.execute(select(TicketFile, StoredFile).join(StoredFile, StoredFile.id == TicketFile.stored_file_id)
                                   .where(TicketFile.ticket_id == ticket_id)):
        gone = purged.get(file.id)
        if gone is not None:
            found[file.message_id] = Shown(file.id, None, stored.size_bytes, "deleted", gone.actor_id, gone.at, gone.note)
        else:
            state = {CLEAN: "ready", INFECTED: "refused"}.get(stored.scan_status, "waiting")
            found[file.message_id] = Shown(file.id, stored.display_name, stored.size_bytes, state)
    return found


def _name(name: str) -> str:
    name = safe_display_name(name)
    if name.lower().endswith(_REFUSED_ENDINGS):
        raise tickets.Refused(NOT_ACCEPTED)
    return name


def add(db: Session, files: Files, ticket_id: str, entry_id: str, person_id: str, *, channel: str,
        direction: str | None, name: str, data: bytes) -> str | None:
    """Attaches one file as a thread entry, in the caller's transaction. Returns the key of the stored bytes, for the
    caller to remove if it cannot commit (None: the entry was already there). A file the client sent reopens a resolved
    ticket, as their words do; a closed ticket takes files in the team discussion only."""
    ticket = life.lock(db, ticket_id)  # also the second of two presses waits here for the first
    if not data:
        raise tickets.Refused(EMPTY)
    if is_dicom(data):
        raise tickets.Refused(MEDICAL_IMAGE)
    already = db.get(TicketMessage, entry_id)
    if already is not None:
        sha256 = db.scalar(select(StoredFile.sha256).join(TicketFile, TicketFile.stored_file_id == StoredFile.id)
                           .where(TicketFile.message_id == entry_id))
        if ((already.ticket_id, already.author_id, already.channel, already.direction, sha256)
                != (ticket_id, person_id, channel, direction, hashlib.sha256(data).hexdigest())):
            raise tickets.Refused(ALREADY_ADDED)  # no repeat: nothing chosen may be dropped silently
        return None
    if channel == CLIENT_SIDE and ticket.status == CLOSED:
        raise tickets.Refused(CLOSED_TICKET)
    try:
        row = files.upload(db, module=MODULE, record_id=ticket_id, filename=_name(name), data=data)
    except UploadRefused:
        raise tickets.Refused(NOT_ACCEPTED) from None
    try:
        if row.scan_status == INFECTED:
            raise tickets.Refused(FAILED_CHECK)
        endings = _ENDINGS[row.content_type]
        if not row.display_name.lower().endswith(endings):
            row.display_name = row.display_name[:190] + endings[0]
        db.add(TicketMessage(id=entry_id, ticket_id=ticket_id, channel=channel, direction=direction, text=None,
                             author_id=person_id))
        db.flush()
        db.add(TicketFile(ticket_id=ticket_id, message_id=entry_id, stored_file_id=row.id, no_patient_details=True,
                          added_by=person_id))
        if direction == IN:
            life.client_replied(db, ticket, person_id)
        db.flush()
    except Exception:
        files.store.delete(row.storage_key)
        raise
    return row.storage_key


def _of_ticket(db: Session, ticket_id: str, file_id: str) -> TicketFile:
    file = db.get(TicketFile, file_id)
    if file is None or file.ticket_id != ticket_id:
        raise tickets.Unknown
    return file


def open_file(db: Session, files: Files, ticket_id: str, file_id: str) -> tuple[str, str, bytes]:
    """The name, the type and the bytes, and a record of who opened it. Only a clean file (FileRefused otherwise)."""
    file = _of_ticket(db, ticket_id, file_id)
    try:
        row, data = files.download(db, file.stored_file_id, may_read=lambda _f: True)  # the route checked the permission
    except FileNotFoundError:
        raise tickets.Unknown from None
    return row.display_name, row.content_type, data


def purge(db: Session, files: Files, ticket_id: str, file_id: str, person_id: str, reason: str) -> None:
    """Deletes a file for good, with every stored copy of it on any ticket. Each gets its line in its thread. A file
    already deleted is only removed again, so a retry is harmless. The route checked `desk.file.purge`.

    The ticket is not taken with `life.lock`: patient details must be removable also when the client is archived."""
    chosen = _of_ticket(db, ticket_id, file_id)
    sha256 = db.scalar(select(StoredFile.sha256).where(StoredFile.id == chosen.stored_file_id))
    copies = db.execute(select(TicketFile.id, TicketFile.ticket_id, TicketFile.message_id, StoredFile.id)
                        .join(StoredFile, StoredFile.id == TicketFile.stored_file_id)
                        .where(StoredFile.module == MODULE, StoredFile.sha256 == sha256)
                        .order_by(StoredFile.id)).all()
    # Two purges of the same content take turns, so each copy gets one line.
    db.execute(select(StoredFile.id).where(StoredFile.id.in_([c[3] for c in copies]))
               .order_by(StoredFile.id).with_for_update())
    done = set(db.scalars(select(TicketEvent.detail["file_id"].astext).where(
        TicketEvent.kind == PURGED, TicketEvent.ticket_id.in_([c[1] for c in copies]))))
    for copy_id, copy_ticket, message_id, stored_id in copies:
        files.erase(db, stored_id, may_delete=lambda _f: True)
        if copy_id not in done:
            db.add(TicketEvent(ticket_id=copy_ticket, kind=PURGED, actor_id=person_id, note=reason,
                               detail={"file_id": copy_id, "message_id": message_id}))
    db.flush()


__all__ = ["FileRefused", "MOST_BYTES", "add", "files_for", "open_file", "purge", "shown"]
