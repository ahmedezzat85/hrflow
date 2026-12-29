"""CON-10: the signed file of a contract, through the API. Made-up bytes only; the scanner is a test double."""
import datetime as dt
from urllib.parse import quote

import pytest
from sqlalchemy import select

from platform_kit.storage import EICAR, FakeScanner

from app.contracts import documents
from app.service.models import AuditLog, StaffRef
from tests.test_contracts_deals import (LOOKER, OFFICER, READER, _new, _ok, _signed_in, app, client, db,  # noqa: F401
                                        hrflow, officer, owner, seller, sign_in, staff)

PDF = b"%PDF-1.7\nmade-up signed contract\n"


@pytest.fixture()
def files(app, tmp_path):
    app.state.files_root = str(tmp_path)
    return tmp_path


@pytest.fixture()
def named(db):  # noqa: F811
    """The officer's name in the staff copy, which other test files also write and nothing empties."""
    row = db.merge(StaffRef(id=OFFICER["public_id"], name="Dina Example", email="dina@example.test", is_active=True,
                            version=1, received_at=dt.datetime.now(dt.timezone.utc)))
    db.commit()
    yield
    db.delete(row)
    db.commit()


def _stored(folder) -> int:
    return sum(1 for path in folder.rglob("*") if path.is_file())


def _send(who, agreement_id, data=PDF, name="signed.pdf", checked=True):
    return who.post(f"/api/agreements/{agreement_id}/files", params={"no_patient_information": checked}, content=data,
                    headers={"X-File-Name": quote(name), "Content-Type": "application/pdf"})


def _open(who, agreement_id, file_id):
    return who.post(f"/api/agreements/{agreement_id}/files/{file_id}/open")


@pytest.fixture()
def contract(db, officer, client, files) -> str:  # noqa: F811
    return _ok(_new(officer, client))["id"]


def _listed(who, agreement_id) -> list[dict]:
    return _ok(who.get(f"/api/agreements/{agreement_id}/files"))["files"]


def _views(db, file_id: str) -> list[AuditLog]:  # noqa: F811  (the audit is add-only: ask for one file's)
    db.rollback()
    return list(db.scalars(select(AuditLog).where(AuditLog.entity == "service.stored_file", AuditLog.action == "view",
                                              AuditLog.entity_id == file_id)
                           .order_by(AuditLog.id)))


def test_a_new_file_waits_to_be_checked_and_cannot_be_opened(db, app, officer, contract):  # noqa: F811
    assert app.state.file_scanner is None
    [file] = _ok(_send(officer, contract))["files"]
    assert (file["name"], file["size"], file["state"]) == ("signed.pdf", len(PDF), "waiting")
    refused = _open(officer, contract, file["id"])
    assert (refused.status_code, refused.json()["detail"]) == (409, "waiting to be checked")
    assert refused.headers["content-type"] == "application/json" and _views(db, file["id"]) == []


def test_a_clean_file_opens_as_a_download_and_every_opening_is_recorded(db, app, officer, contract, named):  # noqa: F811
    app.state.file_scanner = FakeScanner()
    [file] = _ok(_send(officer, contract, name="عقد موقع.pdf"))["files"]
    assert (file["state"], file["added_by"]) == ("ready", "Dina Example")
    for _ in range(2):
        got = _open(officer, contract, file["id"])
        assert got.status_code == 200 and got.content == PDF
        assert got.headers["content-type"] == "application/pdf" and got.headers["cache-control"] == "no-store"
        assert got.headers["content-disposition"].startswith("attachment;")
        assert quote("عقد موقع.pdf", safe="") in got.headers["content-disposition"]
    assert [view.actor_person_id for view in _views(db, file["id"])] == [OFFICER["public_id"]] * 2


def test_replaced_twice_keeps_the_earlier_versions(app, officer, contract):
    app.state.file_scanner = FakeScanner()
    for n in (1, 2, 3):
        _ok(_send(officer, contract, data=PDF + str(n).encode(), name=f"v{n}.pdf"))
    listed = _listed(officer, contract)
    assert [file["name"] for file in listed] == ["v3.pdf", "v2.pdf", "v1.pdf"]
    assert _open(officer, contract, listed[2]["id"]).content == PDF + b"1"


def test_the_same_file_sent_again_is_one_version(officer, contract, files):
    _ok(_send(officer, contract))
    assert len(_ok(_send(officer, contract))["files"]) == 1 and _stored(files) == 1


@pytest.mark.parametrize("data", [b"", b"MZ\x90\x00 made-up program", b"\x89PNG\r\n\x1a\nmade-up", b"plain words",
                                  b"<html><script>1</script>"])
def test_only_a_pdf_is_taken_whatever_its_name(officer, contract, files, data):
    refused = _send(officer, contract, data=data, name="renamed.pdf")
    assert (refused.status_code, refused.json()["detail"]) == (422, "not a pdf")
    assert _listed(officer, contract) == [] and _stored(files) == 0


def test_the_name_always_ends_in_pdf(officer, contract):
    assert _ok(_send(officer, contract, name="../../run.exe"))["files"][0]["name"] == "run.exe.pdf"


def test_20_mb_is_the_most(officer, contract, files):
    most = documents.MOST_BYTES
    assert most == 20 * 1024 * 1024
    assert _send(officer, contract, data=PDF + b"0" * (most - len(PDF) + 1)).status_code == 413
    assert _stored(files) == 0
    _ok(_send(officer, contract, data=PDF + b"0" * (most - len(PDF))))


def test_without_the_patient_information_check_nothing_is_taken(officer, contract, files):
    refused = _send(officer, contract, checked=False)
    assert (refused.status_code, refused.json()["detail"]) == (422, "not checked")
    assert _stored(files) == 0


def test_a_file_the_check_refuses_is_not_saved(app, officer, contract, files):
    app.state.file_scanner = FakeScanner()
    refused = _send(officer, contract, data=PDF + EICAR)
    assert (refused.status_code, refused.json()["detail"]) == (422, "did not pass the check")
    assert _listed(officer, contract) == [] and _stored(files) == 0


def test_permissions(db, app, hrflow, officer, contract):  # noqa: F811
    app.state.file_scanner = FakeScanner()
    [file] = _ok(_send(officer, contract))["files"]
    looker = _signed_in(app, hrflow, LOOKER)
    assert _listed(looker, contract)[0]["id"] == file["id"]
    assert _open(looker, contract, file["id"]).status_code == 200
    assert _send(looker, contract, data=PDF + b"2").status_code == 403
    nobody = _signed_in(app, hrflow, READER)  # sees clients, not contracts
    assert nobody.get(f"/api/agreements/{contract}/files").status_code == 403
    assert _open(nobody, contract, file["id"]).status_code == 403
    assert _send(nobody, contract).status_code == 403
    nobody.cookies.clear()
    assert nobody.get(f"/api/agreements/{contract}/files").status_code == 401
    assert _open(nobody, contract, file["id"]).status_code == 401
    assert _send(nobody, contract).status_code == 401
    assert [view.actor_person_id for view in _views(db, file["id"])] == [LOOKER["public_id"]]


def test_a_file_opens_only_under_its_own_contract(db, app, officer, client, contract):  # noqa: F811
    app.state.file_scanner = FakeScanner()
    [file] = _ok(_send(officer, contract))["files"]
    other = _ok(_new(officer, client))["id"]
    assert _open(officer, other, file["id"]).status_code == 404
    assert _open(officer, "no-such", file["id"]).status_code == 404
    assert _send(officer, "no-such").status_code == 404
    assert officer.get("/api/agreements/no-such/files").status_code == 404
    assert _views(db, file["id"]) == []


def test_without_a_folder_for_files_nothing_is_taken(app, officer, contract):
    app.state.files_root = ""
    assert _send(officer, contract).status_code == 503
    assert _listed(officer, contract) == []
