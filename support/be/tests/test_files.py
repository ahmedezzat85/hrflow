"""BASE-5: files are checked by their content, stored under random names, downloadable only when clean and
permitted, and every change and download is audited. Made-up files only."""
import io
import os
import time
import zipfile

import pytest
from sqlalchemy import create_engine, select, text

from platform_kit import context, storage
from platform_kit.storage import (CLEAN, EICAR, INFECTED, PENDING, FakeScanner, LocalFolderStore, UploadRefused,
                                  check_upload, detect_type, safe_display_name)
from app.service.files import FileRefused, Files
from app.service.models import AuditLog, StoredFile
from app.service.session import make_session_factory

PDF = b"%PDF-1.7\n made-up contract text\n%%EOF"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
DICOM = b"\x00" * 128 + b"DICM" + b"\x02\x00made-up"
EXE = b"MZ\x90\x00 made-up program"
ELF = b"\x7fELF\x02\x01 made-up program"


def _office(folder: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr(f"{folder}/document.xml", "<made-up/>")
    return buf.getvalue()


def _zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("anything.bin", "made-up")
    return buf.getvalue()


@pytest.mark.parametrize("data,kind", [
    (PDF, storage.PDF), (PNG, storage.PNG), (b"\xff\xd8\xff\xe0 made-up", storage.JPEG),
    (_office("word"), storage.DOCX), (_office("xl"), storage.XLSX), ("Made-up note, ünïcode".encode(), storage.TEXT),
    (DICOM, None), (EXE, None), (ELF, None), (b"#!/bin/sh\necho made-up", None), (_zip(), None),
    (b"\x00\x01\x02 binary", None),
])
def test_the_type_comes_from_the_content(data, kind):
    assert detect_type(data) == kind


@pytest.mark.parametrize("data,reason", [
    (b"", "empty"), (DICOM, "DICOM"), (EXE, "programs"), (ELF, "programs"), (_zip(), "not accepted"),
    (b"%PDF-" + b"x" * 2048, "larger"),
])
def test_uploads_are_refused_with_a_reason(data, reason):
    with pytest.raises(UploadRefused, match=reason):
        check_upload(data, max_bytes=1024)


@pytest.mark.parametrize("data", [
    b"<html><body>made-up</body></html>", b"<!DOCTYPE html><p>made-up</p>", b"\xef\xbb\xbf  <svg onload=x></svg>",
    b"<?xml version='1.0'?><made-up/>", b"<?php echo 'made-up';", b"Made-up note\n<script>alert(1)</script>",
    b"see <IMG src=x onerror=y> made-up", b"click javascript:alert(1) made-up",
])
def test_web_pages_and_scripts_are_refused(data):
    assert detect_type(data) is None
    with pytest.raises(UploadRefused, match="web pages and scripts"):
        check_upload(data)


@pytest.mark.parametrize("data", [b"Made-up note: 3 < 5 and 7 > 2", b"<3 made-up thanks", b"onboarding = done, on time"])
def test_plain_text_with_angle_brackets_is_still_text(data):
    assert check_upload(data).content_type == storage.TEXT


def test_a_download_is_recorded_even_if_the_caller_does_not_save(sessions, store):
    files = Files(store, FakeScanner())
    row = _upload(files, sessions)
    with sessions() as s:
        files.download(s, row.id, may_read=_yes)
        s.rollback()
    with sessions() as s:
        trail = s.scalars(select(AuditLog).where(AuditLog.entity_id == row.id).order_by(AuditLog.id)).all()
    assert [a.action for a in trail] == ["insert", "view"] and trail[1].actor_person_id == "u-7"


def test_a_pdf_renamed_or_a_program_named_pdf_is_judged_by_content():
    assert check_upload(PDF).content_type == storage.PDF
    with pytest.raises(UploadRefused):
        check_upload(EXE)  # whatever the name or the browser says
    with pytest.raises(UploadRefused, match="not accepted"):
        check_upload(PNG, allowed=frozenset({storage.PDF}))


def test_display_names_cannot_carry_paths_or_control_characters():
    assert safe_display_name("../../etc/passwd") == "passwd"
    assert safe_display_name("C:\\Users\\x\\contract.pdf") == "contract.pdf"
    assert safe_display_name("a\x00b\r\n.pdf") == "ab.pdf"
    assert safe_display_name("") == "file"


def test_the_folder_store_uses_random_keys_and_refuses_outside_paths(tmp_path):
    store = LocalFolderStore(str(tmp_path))
    k1, k2 = store.put(b"one"), store.put(b"two")
    assert k1 != k2 and store.get(k1) == b"one" and sorted(store.list()) == sorted([k1, k2])
    for bad in ("../x", "/etc/passwd", "ab/../../x", "", "ab/" + "g" * 32):
        with pytest.raises(KeyError):
            store.get(bad)
    store.delete(k1)
    store.delete(k1)  # deleting twice is fine
    assert store.list() == [k2]
    assert not [n for _, _, files in os.walk(tmp_path) for n in files if n.endswith(".part")]


@pytest.fixture()
def sessions(app_engine, migrated):
    owner = create_engine(migrated.owner_url)
    with owner.begin() as c:
        c.execute(text("DELETE FROM service.stored_file"))
    owner.dispose()
    token = context.set_actor(context.Actor(kind="person", person_id="u-7"))
    yield make_session_factory(app_engine)
    context.reset_actor(token)


@pytest.fixture()
def store(tmp_path):
    return LocalFolderStore(str(tmp_path / "files"))


def _upload(files, sessions, data=PDF, name="contract.pdf", record="c-1"):
    with sessions() as s:
        row = files.upload(s, module="contracts", record_id=record, filename=name, data=data)
        s.commit()
        return row


def _yes(_):
    return True


def test_a_clean_file_can_be_downloaded_by_a_permitted_person(sessions, store):
    files = Files(store, FakeScanner())
    row = _upload(files, sessions)
    assert row.scan_status == CLEAN and row.content_type == storage.PDF and row.uploaded_by == "u-7"
    assert row.storage_key != "contract.pdf" and "contract" not in row.storage_key
    with sessions() as s:
        got, data = files.download(s, row.id, may_read=_yes)
        s.commit()
    assert data == PDF and got.display_name == "contract.pdf"


def test_download_is_refused_without_permission(sessions, store):
    files = Files(store, FakeScanner())
    row = _upload(files, sessions)
    with sessions() as s, pytest.raises(FileRefused) as refused:
        files.download(s, row.id, may_read=lambda f: f.record_id == "someone-else")
    assert refused.value.status == 403


def test_a_file_waits_for_the_scan_and_an_infected_one_is_blocked(sessions, store):
    down = FakeScanner(available=False)
    files = Files(store, down)
    pending = _upload(files, sessions)
    infected = _upload(files, sessions, data=b"made-up note " + EICAR, name="note.txt")
    assert pending.scan_status == PENDING and infected.scan_status == PENDING
    with sessions() as s, pytest.raises(FileRefused) as wait:
        files.download(s, pending.id, may_read=_yes)
    assert wait.value.status == 409

    files.scanner = FakeScanner()
    with sessions() as s:
        assert files.scan_pending(s) == 2
        s.commit()
    with sessions() as s:
        assert s.get(StoredFile, infected.id).scan_status == INFECTED
        assert files.download(s, pending.id, may_read=_yes)[1] == PDF
        with pytest.raises(FileRefused) as blocked:
            files.download(s, infected.id, may_read=_yes)
    assert blocked.value.status == 403


def test_with_no_scanner_nothing_can_be_downloaded(sessions, store):
    files = Files(store, None)
    row = _upload(files, sessions)
    assert row.scan_status == PENDING
    with sessions() as s, pytest.raises(FileRefused):
        files.download(s, row.id, may_read=_yes)


def test_a_damaged_file_is_not_served(sessions, store):
    files = Files(store, FakeScanner())
    row = _upload(files, sessions)
    with open(store._path(row.storage_key), "wb") as fh:
        fh.write(b"%PDF-changed")
    with sessions() as s, pytest.raises(FileRefused) as damaged:
        files.download(s, row.id, may_read=_yes)
    assert damaged.value.status == 500


def test_refused_uploads_leave_nothing(sessions, store):
    files = Files(store, FakeScanner())
    for data in (DICOM, EXE):
        with sessions() as s, pytest.raises(UploadRefused):
            files.upload(s, module="contracts", record_id="c-1", filename="x.pdf", data=data)
    assert store.list() == []
    with sessions() as s:
        assert s.scalars(select(StoredFile)).all() == []


def test_upload_change_download_and_delete_are_audited_without_content(sessions, store):
    files = Files(store, FakeScanner())
    row = _upload(files, sessions, name="made-up salary letter.pdf")
    with sessions() as s:
        files.download(s, row.id, may_read=_yes)
        files.delete(s, row.id, may_delete=_yes)
        s.commit()
        trail = s.scalars(select(AuditLog).where(AuditLog.entity == "service.stored_file",
                                                 AuditLog.entity_id == row.id).order_by(AuditLog.id)).all()
    assert [a.action for a in trail] == ["insert", "view", "update"]
    assert all(a.actor_person_id == "u-7" for a in trail)
    assert trail[1].changes == {"storage_key": {"downloaded": True}}
    dumped = repr([a.changes for a in trail])
    assert "salary" not in dumped and row.storage_key not in dumped and "PDF" not in dumped


def test_deleted_files_disappear_and_their_bytes_are_purged_later(sessions, store):
    files = Files(store, FakeScanner())
    keep, gone = _upload(files, sessions), _upload(files, sessions, name="old.pdf")
    with sessions() as s:
        files.delete(s, gone.id, may_delete=_yes)
        s.commit()
        assert [f.id for f in files.list_for(s, "contracts", "c-1")] == [keep.id]
        with pytest.raises(FileRefused) as missing:
            files.download(s, gone.id, may_read=_yes)
        assert missing.value.status == 404
        assert files.purge(s) == 0  # too recent
        old = time.time() - 7200
        os.utime(store._path(gone.storage_key), (old, old))
        orphan = store.put(b"%PDF- from a rolled-back upload")
        os.utime(store._path(orphan), (old, old))
        assert files.purge(s) == 2
    assert store.list() == [keep.storage_key]


def test_a_rolled_back_delete_keeps_the_file(sessions, store):
    files = Files(store, FakeScanner())
    row = _upload(files, sessions)
    with sessions() as s:
        files.delete(s, row.id, may_delete=_yes)
        s.rollback()
    with sessions() as s:
        old = time.time() - 7200
        os.utime(store._path(row.storage_key), (old, old))
        assert files.purge(s) == 0
        assert files.download(s, row.id, may_read=_yes)[1] == PDF


def test_the_database_refuses_unknown_scan_states(sessions, store):
    from sqlalchemy.exc import IntegrityError

    files = Files(store, FakeScanner())
    row = _upload(files, sessions)
    with sessions() as s:
        s.get(StoredFile, row.id).scan_status = "maybe"
        with pytest.raises(IntegrityError):
            s.commit()
