"""TKT-6: files of a ticket, through the API. Made-up bytes only; the scanner is a test double."""
import io
import uuid
import zipfile
from urllib.parse import quote

import pytest
from sqlalchemy import select

from platform_kit.storage import EICAR, FakeScanner

from app.clients.models import ClientProduct
from app.desk import files as ticket_files
from app.desk.models_tickets import TicketEvent, TicketFile
from app.service.models import AuditLog, StoredFile
from tests.test_clients_products import client, products, seller  # noqa: F401
from tests.test_clients_search import _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_ticket_thread import _add, _now_status, _read, _status
from tests.test_tickets import AGENT, LOOKER, _open, agent  # noqa: F401

MANAGER = dict(AGENT, public_id="5f0c1d2e-0000-4000-8000-00000000d106", name="Dina Example",
               permissions=[*AGENT["permissions"], "desk.file.purge"])
NO_TICKETS = dict(AGENT, public_id="5f0c1d2e-0000-4000-8000-00000000d107", name="Nour Example",
                  permissions=["contracts.client.read", "desk.file.purge"])
SECRET_NAME = "made-up-viewer-log.txt"
SECRET_REASON = "Made-up reason: it showed a name"


def _log() -> bytes:
    return f"made-up log {uuid.uuid4()}\n".encode()  # each test its own content: copies are found by content


def _zip(*names: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name in names:
            z.writestr(name, "made-up")
    return out.getvalue()


@pytest.fixture()
def folder(app, tmp_path):  # noqa: F811
    app.state.files_root = str(tmp_path)
    return tmp_path


@pytest.fixture()
def ticket(db, agent, client, folder) -> dict:  # noqa: F811
    return _open(agent, client)


def _stored(folder) -> int:
    return sum(1 for path in folder.rglob("*") if path.is_file())


def _send(who, ticket, data: bytes, name=SECRET_NAME, channel="team", direction=None, checked=True, entry=None):
    params = {"id": entry or str(uuid.uuid4()), "channel": channel, "no_patient_details": checked}
    if direction or channel == "client":
        params["direction"] = direction or "out"
    return who.post(f"/api/desk/tickets/{ticket['id']}/files", params=params, content=data,
                    headers={"X-File-Name": quote(name), "Content-Type": "application/octet-stream"})


def _sent(who, ticket, data, **kw) -> dict:
    answer = _send(who, ticket, data, **kw)
    assert answer.status_code == 200, answer.text
    return answer.json()


def _file(who, ticket, data, **kw) -> dict:
    return _sent(who, ticket, data, **kw)["team"][0]["file"]


def _open_file(who, ticket, file_id):
    return who.post(f"/api/desk/tickets/{ticket['id']}/files/{file_id}/open")


def _purge(who, ticket, file_id, reason=SECRET_REASON):
    return who.post(f"/api/desk/tickets/{ticket['id']}/files/{file_id}/purge", json={"reason": reason})


@pytest.mark.parametrize("data, names", [
    (b"\x00" * 128 + b"DICM" + b"made-up", ["scan.dcm", "scan.pdf", "scan.txt"]),
    (b"MZ\x90\x00made-up program", ["tool.exe", "tool.txt", "tool.pdf"]),
    (b"\x7fELF\x02\x01\x01made-up", ["tool", "tool.log"]),
    (b"#!/bin/sh\necho made-up\n", ["run.sh", "run.txt"]),
    (b"@echo off\r\necho made-up\r\n", ["run.bat", "run.txt"]),
    (b"Write-Output 'made-up'\n", ["run.ps1", "RUN.PS1", "run.py", "run.ps1. "]),
    (b"<html><script>made_up()</script>", ["page.html", "page.log"]),
    (_zip("made-up.txt"), ["a.zip", "a.docx", "a.txt"]),
    (_zip("[Content_Types].xml", "word/document.xml", "word/vbaProject.bin"), ["macro.docm", "macro.docx"]),
    (b"made-up\x00binary", ["data.bin", "data.txt"]),
], ids=["dicom", "windows-program", "linux-program", "shell", "batch", "script-by-name", "web-page", "zip", "macros",
        "binary"])
def test_each_refused_type_is_refused_also_renamed(db, agent, ticket, folder, data, names):  # noqa: F811
    for name in names:
        answer = _send(agent, ticket, data, name=name)
        assert answer.status_code == 422, name
        assert answer.json()["detail"] in (ticket_files.NOT_ACCEPTED, ticket_files.MEDICAL_IMAGE)
    assert _stored(folder) == 0 and _read(agent, ticket)["team"] == []


@pytest.mark.parametrize("data, name, shown", [
    (b"%PDF-1.7\nmade-up", "report.pdf", "report.pdf"),
    (b"\x89PNG\r\n\x1a\nmade-up", "screen.png", "screen.png"),
    (b"\xff\xd8\xffmade-up", "screen.JPEG", "screen.JPEG"),
    (_zip("[Content_Types].xml", "word/document.xml"), "note.docx", "note.docx"),
    (_zip("[Content_Types].xml", "xl/workbook.xml"), "list.xlsx", "list.xlsx"),
    (b"made-up,1\n", "list.csv", "list.csv"),
    (b"made-up words", "عطل العارض.log", "عطل العارض.log"),
    (b"made-up words", "picture.png", "picture.png.txt"),  # named by what it is
    (b"%PDF-1.7\nmade-up", "report", "report.pdf"),
], ids=["pdf", "png", "jpeg", "word", "excel", "csv", "arabic-log", "text-named-png", "no-ending"])
def test_the_accepted_types_wait_to_be_checked_and_cannot_be_opened(db, app, agent, ticket, data, name, shown):  # noqa: F811
    assert app.state.file_scanner is None
    file = _file(agent, ticket, data, name=name)
    assert (file["name"], file["size"], file["state"]) == (shown, len(data), "waiting")
    refused = _open_file(agent, ticket, file["id"])
    assert (refused.status_code, refused.json()["detail"]) == (409, "waiting to be checked")
    assert refused.headers["content-type"] == "application/json"


def test_nothing_is_kept_without_the_tick_or_over_20_mb_or_empty(db, agent, ticket, folder):  # noqa: F811
    unticked = _send(agent, ticket, _log(), checked=False)
    assert (unticked.status_code, unticked.json()["detail"]) == (422, "not checked")
    assert _send(agent, ticket, b"a" * (20 * 1024 * 1024 + 1)).status_code == 413
    empty = _send(agent, ticket, b"")
    assert (empty.status_code, empty.json()["detail"]) == (422, ticket_files.EMPTY)
    assert _stored(folder) == 0 and _read(agent, ticket)["team"] == []
    assert _file(agent, ticket, b"a" * (20 * 1024 * 1024))["size"] == 20 * 1024 * 1024


def test_a_file_stands_in_its_tab_and_is_added_once(db, agent, ticket, folder):  # noqa: F811
    data, entry = _log(), str(uuid.uuid4())
    for _ in range(2):
        answer = _sent(agent, ticket, data, entry=entry)
    assert [e["file"]["name"] for e in answer["team"]] == [SECRET_NAME] and answer["client"] == []
    assert _stored(folder) == 1
    other = _send(agent, ticket, _log(), entry=entry)
    assert (other.status_code, other.json()["detail"]) == (422, "already added")
    sent = _sent(agent, ticket, data, channel="client")
    assert [(e["direction"], e["text"], e["file"]["state"]) for e in sent["client"]] == [("out", "", "waiting")]
    db.rollback()
    assert all(f.no_patient_details for f in db.scalars(select(TicketFile).where(TicketFile.ticket_id == ticket["id"])))


def test_a_file_from_the_client_reopens_a_resolved_ticket_and_a_closed_one_takes_team_files_only(
        db, agent, client, products, folder):  # noqa: F811
    line = ClientProduct(client_id=client.id, site_id=client.main_site, product_id=products("RadView Example"))
    db.add(line)  # a ticket can only be closed with a product line
    db.commit()
    ticket = _open(agent, client, line.product_id)
    _status(db, ticket, "resolved")
    _sent(agent, ticket, _log(), channel="client", direction="out")
    assert _now_status(db, ticket) == "resolved"
    assert _sent(agent, ticket, _log(), channel="client", direction="in")["status"] == "open"
    _status(db, ticket, "closed", close_reason="solved")
    refused = _send(agent, ticket, _log(), channel="client")
    assert (refused.status_code, refused.json()["detail"]) == (422, "ticket is closed")
    assert _sent(agent, ticket, _log())["team"][0]["file"]["state"] == "waiting"


def test_only_who_may_attach_and_open(db, app, hrflow, agent, ticket, folder):  # noqa: F811
    looker = _signed_in(app, hrflow, LOOKER)
    nobody = _signed_in(app, hrflow, NO_TICKETS)
    app.state.file_scanner = FakeScanner()
    file = _file(agent, ticket, _log())
    assert _send(looker, ticket, _log()).status_code == 403
    assert _send(nobody, ticket, _log()).status_code == 403
    assert _open_file(nobody, ticket, file["id"]).status_code == 403
    assert _open_file(looker, ticket, file["id"]).status_code == 200  # reading a ticket opens its files
    other = {"id": str(uuid.uuid4())}
    assert _open_file(agent, other, file["id"]).status_code == 404  # only under its own ticket
    assert _open_file(agent, ticket, str(uuid.uuid4())).status_code == 404


def test_a_clean_file_opens_as_a_download_and_every_opening_is_recorded(db, app, agent, ticket):  # noqa: F811
    app.state.file_scanner = FakeScanner()
    data = _log()
    file = _file(agent, ticket, data)
    assert file["state"] == "ready"
    for _ in range(2):
        got = _open_file(agent, ticket, file["id"])
        assert got.status_code == 200 and got.content == data
        assert got.headers["content-disposition"].startswith("attachment;")
        assert got.headers["cache-control"] == "no-store" and got.headers["x-content-type-options"] == "nosniff"
    db.rollback()
    stored = db.get(TicketFile, file["id"]).stored_file_id
    views = db.scalars(select(AuditLog).where(AuditLog.entity == "service.stored_file", AuditLog.entity_id == stored,
                                              AuditLog.action == "view")).all()
    assert [v.actor_person_id for v in views] == [AGENT["public_id"]] * 2


def test_an_infected_file_is_not_kept(db, app, agent, ticket, folder):  # noqa: F811
    app.state.file_scanner = FakeScanner()
    answer = _send(agent, ticket, EICAR)
    assert (answer.status_code, answer.json()["detail"]) == (422, ticket_files.FAILED_CHECK)
    assert _stored(folder) == 0 and _read(agent, ticket)["team"] == []


def test_a_purge_needs_its_permission_and_a_reason(db, app, hrflow, agent, ticket, folder):  # noqa: F811
    file = _file(agent, ticket, _log())
    manager = _signed_in(app, hrflow, MANAGER)
    assert _purge(agent, ticket, file["id"]).status_code == 403
    assert _purge(_signed_in(app, hrflow, NO_TICKETS), ticket, file["id"]).status_code == 403
    assert _purge(manager, ticket, file["id"], "  ").status_code == 422
    assert _purge(manager, {"id": str(uuid.uuid4())}, file["id"]).status_code == 404
    assert _stored(folder) == 1 and _read(agent, ticket)["team"][0]["file"]["state"] == "waiting"


def test_a_purged_file_is_gone_with_every_copy_and_leaves_a_line(db, app, hrflow, agent, client, ticket, folder):  # noqa: F811
    app.state.file_scanner = FakeScanner()
    data = _log()
    file = _file(agent, ticket, data)
    second = _open(agent, client)
    _sent(agent, ticket, data, channel="client")
    _sent(agent, second, data, name="copy.txt")
    _sent(agent, ticket, _log(), name="other.txt")
    _add(agent, ticket, "team", "Seen it.")
    assert _stored(folder) == 4
    manager = _signed_in(app, hrflow, MANAGER)
    for _ in range(2):  # a second press changes nothing
        answer = _purge(manager, ticket, file["id"])
        assert answer.status_code == 200, answer.text
    assert _stored(folder) == 1  # only the other file
    thread = answer.json()
    newest = thread["team"][0]  # the line stands at the time of the deletion
    assert (newest["file"]["state"], newest["file"]["name"], newest["file"]["deleted_reason"]) == (
        "deleted", None, SECRET_REASON)
    assert [e["file"]["state"] for e in thread["client"]] == ["deleted"]
    assert [e["file"]["state"] for e in _read(agent, second)["team"]] == ["deleted"]
    assert _open_file(agent, ticket, file["id"]).status_code == 404
    db.rollback()
    events = db.scalars(select(TicketEvent).where(TicketEvent.ticket_id.in_([ticket["id"], second["id"]]),
                                                  TicketEvent.kind == ticket_files.PURGED)).all()
    assert len(events) == 3 and {(e.actor_id, e.note) for e in events} == {(MANAGER["public_id"], SECRET_REASON)}
    names = db.scalars(select(StoredFile.display_name).where(StoredFile.record_id.in_([ticket["id"], second["id"]]))).all()
    assert sorted(names) == ["deleted file"] * 3 + ["other.txt"]
    elsewhere = str([(row.changes, row.reason) for row in db.scalars(select(AuditLog))])
    assert "made-up-viewer-log" not in elsewhere and SECRET_REASON not in elsewhere
    history = agent.get(f"/api/desk/tickets/{ticket['id']}").json()["around"]["history"]
    assert ticket_files.PURGED not in [line["kind"] for line in history]


def test_names_are_never_logged(db, agent, ticket, caplog):  # noqa: F811
    with caplog.at_level("DEBUG"):
        _sent(agent, ticket, _log())
        _send(agent, ticket, b"MZ made-up", name="made-up-viewer-log.exe")
    assert "made-up-viewer-log" not in caplog.text
