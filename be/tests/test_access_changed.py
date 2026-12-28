"""SIGN-4a: HRFlow tells the Support service when a person's access changed (access.changed v1), in the same
transaction as the change, and sends it at once after the commit. Made-up data only; no test talks to Google or to
a real Support service."""
import os
import subprocess
import sys
import uuid
from datetime import datetime, timedelta

import pytest

pytest.importorskip("platform_kit")

from test_sign_in_codes import BE, _code, _exchange, _pkce, link_on  # noqa: E402,F401
from test_sign_in_renewal import _due_at_google, _renew, google  # noqa: E402,F401

ACTOR = {"email": "made-up.admin@hrflow.test", "uid": -1}


@pytest.fixture()
def on(link_on, monkeypatch):  # noqa: F811
    """The link on, with the delivery right after the commit recorded instead of sent."""
    from config import Config
    from platform_link import access_changed

    monkeypatch.setattr(Config, "PLATFORM_LINK_ENABLED", True)
    sent: list[list[str]] = []
    monkeypatch.setattr(access_changed, "deliver", lambda ids: sent.append(list(ids)))
    link_on.sent = sent
    return link_on


def _made_up(hrflow_keys=("hr.employee.read",), app_keys=("desk.ticket.read",)):
    """A made-up user signed in to HRFlow, with an HRFlow role of HRFlow keys and an app role of app keys (D-077;
    either may be left out): returns (user id, cookie, sid)."""
    from auth import decode_session_token
    from conftest import session_token_for
    from core.rbac_models import UserRoleDB
    from db import get_db_context
    from models_db import UserDB

    email = f"{uuid.uuid4().hex[:8]}@hrflow.test"
    with get_db_context() as db:
        user = UserDB(email=email, name="Made-up Person")
        db.add(user)
        db.flush()
        for area, keys in (("hrflow", hrflow_keys), ("apps", app_keys)):
            if keys:
                db.add(UserRoleDB(user_id=user.id, role_id=_role(db, *keys, area=area), area=area))
        db.commit()
        uid = user.id
    token = session_token_for(uid, email, name="Made-up Person")
    return uid, token, decode_session_token(token)["sid"]


def _signed_in_to_support(client, hrflow_keys=("hr.employee.read",), app_keys=("desk.ticket.read",)):
    """A made-up person with a live Support grant: returns (user id, sid, exchange answer)."""
    uid, cookie, sid = _made_up(hrflow_keys, app_keys)
    verifier, challenge = _pkce()
    answer = _exchange(client, _code(client, cookie, challenge), verifier)
    assert answer.status_code == 200, answer.text
    return uid, sid, answer.json()


def _user(uid):
    from db import get_db_context
    from models_db import UserDB

    with get_db_context() as db:
        user = db.get(UserDB, uid)
        return None if user is None else {"public_id": user.public_id, "access_version": user.access_version}


def _messages():
    from db import get_db_context
    from platform_link.models import PlatformOutbox

    with get_db_context() as db:
        rows = db.query(PlatformOutbox).filter(PlatformOutbox.type == "access.changed").order_by(
            PlatformOutbox.created_at).all()
        return [{"id": r.id, "record_id": r.record_id, "version": r.record_version, "payload": r.payload,
                 "destination": r.destination, "state": r.state, "schema_version": r.schema_version} for r in rows]


def _of(uid):
    public_id = _user(uid)["public_id"] if _user(uid) else None
    return [m for m in _messages() if m["record_id"] == public_id] if public_id else []


def _service(db):
    from core.access_service import AccessService

    return AccessService(db)


def _role(db, *keys, area="apps"):
    """A made-up role of one area (D-077: an app role holds app keys only, an HRFlow role HRFlow keys only)."""
    from core.rbac_models import PermissionDB, RoleDB, RolePermissionDB

    role = RoleDB(name=f"Made-up {area} role {uuid.uuid4().hex[:6]}", area=area)
    db.add(role)
    db.flush()
    for key in keys:
        perm = db.query(PermissionDB).filter(PermissionDB.key == key).first() or PermissionDB(key=key)
        db.add(perm)
        db.flush()
        db.add(RolePermissionDB(role_id=role.id, permission_id=perm.id))
    db.commit()
    return role.id


# ---- each cause ---------------------------------------------------------------------------------------------------

def test_archiving_a_person_sends_one_message_not_active_in_the_same_commit(on):
    from db import get_db_context

    uid, _, _ = _signed_in_to_support(on)
    before = _user(uid)
    with get_db_context() as db:
        _service(db).archive_user(uid, ACTOR)
    [message] = _of(uid)
    assert message["payload"] == {"person_id": before["public_id"], "active": False}
    assert message["record_id"] == before["public_id"] and message["schema_version"] == 1
    assert message["destination"] == "support" and message["state"] == "pending"
    assert message["version"] == before["access_version"] + 1 == _user(uid)["access_version"]
    assert on.sent == [[message["id"]]]  # sent at once after the commit, the worker retries if that fails


def test_archiving_an_employee_ends_their_access_too(on, app_client, admin_cookies):
    from db import get_db_context
    from models_db import UserDB

    emp = app_client.post("/api/employees", json={
        "name": "Leaving Example", "email": "leaving.example@hrflow.test", "legal_name": "Leaving Example",
        "phone": "01000000000", "address_line_1": "1 Made-up Street"}, cookies=admin_cookies)
    assert emp.status_code in (200, 201), emp.text
    with get_db_context() as db:
        uid = db.query(UserDB.id).filter(UserDB.employee_id == emp.json()["id"]).scalar()
        role = _role(db, "desk.ticket.read")
        _service(db).set_user_role(uid, role, ACTOR)
    _sign_in_as(on, uid, "leaving.example@hrflow.test")
    assert app_client.post(f"/api/employees/{emp.json()['id']}/archive", cookies=admin_cookies).status_code == 200
    assert [m["payload"]["active"] for m in _of(uid)] == [False]


def test_deleting_the_employee_of_a_person_with_a_live_grant_sends_not_active(on, app_client, admin_cookies):
    """An app role is cleared (the grant lives until the next renewal), then the employee is deleted at once."""
    from db import get_db_context
    from models_db import UserDB

    emp = app_client.post("/api/employees", json={
        "name": "Short Stay", "email": "short.stay@hrflow.test", "legal_name": "Short Stay",
        "phone": "01000000000", "address_line_1": "1 Made-up Street"}, cookies=admin_cookies)
    emp_id = emp.json()["id"]
    with get_db_context() as db:
        uid = db.query(UserDB.id).filter(UserDB.employee_id == emp_id).scalar()
        _service(db).set_user_role(uid, _role(db, "desk.ticket.read"), ACTOR)
    _sign_in_as(on, uid, "short.stay@hrflow.test")
    public_id, version = _user(uid)["public_id"], _user(uid)["access_version"]
    with get_db_context() as db:
        _service(db).set_user_role(uid, None, ACTOR, area="apps")
    assert app_client.delete(f"/api/employees/{emp_id}", cookies=admin_cookies).status_code == 200
    assert _user(uid) is None
    messages = [m for m in _messages() if m["record_id"] == public_id]
    assert [(m["version"], m["payload"]["active"]) for m in messages] == [(version + 1, True), (version + 2, False)]


def _sign_in_as(client, uid, email):
    from auth import decode_session_token
    from conftest import session_token_for

    cookie = session_token_for(uid, email, name="Made-up Person")
    verifier, challenge = _pkce()
    assert _exchange(client, _code(client, cookie, challenge), verifier).status_code == 200
    return decode_session_token(cookie)["sid"]


def test_a_role_change_sends_active(on):
    from db import get_db_context

    uid, _, _ = _signed_in_to_support(on)
    with get_db_context() as db:
        _service(db).set_user_role(uid, _role(db, "contracts.client.read"), ACTOR)
    [message] = _of(uid)
    assert message["payload"]["active"] is True


def test_a_role_used_by_several_people_sends_one_message_each_and_a_rename_sends_none(on):
    from db import get_db_context

    people = [_signed_in_to_support(on)[0] for _ in range(3)]
    without_grant, _, _ = _made_up()
    with get_db_context() as db:
        role = _role(db, "desk.ticket.read")
        for uid in people + [without_grant]:
            _service(db).set_user_role(uid, role, ACTOR)
    seen = {uid: len(_of(uid)) for uid in people}
    with get_db_context() as db:
        _service(db).update_role(role, "Renamed made-up role", None, None, ACTOR["email"])
    assert {uid: len(_of(uid)) for uid in people} == seen  # the permissions did not change
    with get_db_context() as db:
        _service(db).update_role(role, None, None, ["desk.ticket.read", "contracts.client.read"], ACTOR["email"])
    assert {uid: len(_of(uid)) - seen[uid] for uid in people} == {uid: 1 for uid in people}
    assert _of(without_grant) == []  # no live Support grant: no message


def test_signing_out_of_hrflow_or_ending_every_session_sends_active(on):
    from auth import revoke_session, revoke_user_sessions
    from db import get_db_context

    uid, sid, _ = _signed_in_to_support(on)
    with get_db_context() as db:
        revoke_session(db, sid)
    assert [m["payload"]["active"] for m in _of(uid)] == [True]
    other, _, _ = _signed_in_to_support(on)
    with get_db_context() as db:
        revoke_user_sessions(db, other, cancel_api_tokens=False)
    assert [m["payload"]["active"] for m in _of(other)] == [True]


def test_google_ending_the_hrflow_session_sends_a_message(on, google):  # noqa: F811
    uid, sid, first = _signed_in_to_support(on)
    _due_at_google(sid)
    google.state["answer"] = "refused"
    assert _renew(on, first["refresh_token"]).json()["error"] == "invalid_grant"
    assert [m["payload"]["active"] for m in _of(uid)] == [True]


def test_without_a_live_support_grant_nothing_is_sent_and_the_version_stays(on):
    from auth import revoke_session
    from db import get_db_context

    uid, _, _ = _made_up()  # signed in to HRFlow only
    with get_db_context() as db:
        _service(db).set_user_role(uid, _role(db, "contracts.client.read"), ACTOR)
    ended, ended_sid, _ = _signed_in_to_support(on)
    with get_db_context() as db:
        revoke_session(db, ended_sid)
    count = len(_of(ended))
    with get_db_context() as db:
        _service(db).set_user_role(ended, _role(db, "contracts.client.read"), ACTOR)  # the grant's session is over
    assert _of(uid) == [] and _user(uid)["access_version"] == 0
    assert len(_of(ended)) == count


def test_a_change_rolled_back_writes_and_sends_nothing(on):
    from db import get_db_context
    from platform_link import access_changed

    uid, _, _ = _signed_in_to_support(on)
    version = _user(uid)["access_version"]
    with get_db_context() as db:
        access_changed.note(db, uid)
        db.rollback()
        db.commit()
    assert _of(uid) == [] and _user(uid)["access_version"] == version and on.sent == []


# ---- delivery -----------------------------------------------------------------------------------------------------

def _archive_in(db, uid):
    """The change and its note, without a commit: as access_service does it."""
    from models_db import UserDB
    from platform_link import access_changed

    access_changed.note(db, uid)
    db.get(UserDB, uid).archived_at = datetime.utcnow()


def _state(uid):
    """(archived, access version, versions and active state of the messages), read by another session."""
    from db import get_session_factory
    from models_db import UserDB

    with get_session_factory()() as db:
        user = db.get(UserDB, uid)
        return user.archived_at is not None, user.access_version, [
            (m["version"], m["payload"]["active"]) for m in _of(uid)]


@pytest.mark.parametrize("fails_at", [1, 2])
def test_an_access_change_and_its_message_are_saved_together(on, monkeypatch, fails_at):
    from db import get_session_factory
    from platform_link import link as link_module

    people = [_signed_in_to_support(on)[0] for _ in range(2)]
    before, send, calls = [_state(uid) for uid in people], link_module.send, []

    def broken(*args, **kw):
        if kw["type"] == "access.changed":
            calls.append(1)
            if len(calls) == fails_at:
                raise RuntimeError("made-up failure")
        return send(*args, **kw)

    monkeypatch.setattr(link_module, "send", broken)
    with get_session_factory()() as db:
        for uid in people:
            _archive_in(db, uid)
        with pytest.raises(RuntimeError, match="made-up failure"):
            db.commit()
        for _ in range(2):
            with pytest.raises(RuntimeError, match="roll back"):
                db.commit()
        db.rollback()
        assert [_state(uid) for uid in people] == before and on.sent == []
        for uid in people:
            _archive_in(db, uid)
        db.commit()
    for uid, (_, version, _) in zip(people, before):
        assert _state(uid) == (True, version + 1, [(version + 1, False)])
    assert [len(ids) for ids in on.sent] == [2]


@pytest.mark.parametrize("end, saved", [
    ("release", True), ("commit with it open", True), ("rollback", False), ("close", False),
    ("release, then close the outer one", False)])
def test_an_access_change_in_a_savepoint_is_sent_when_it_is_saved(on, end, saved):
    from db import get_session_factory

    uid = _signed_in_to_support(on)[0]
    _, version, _ = _state(uid)
    with get_session_factory()() as db:
        outer = db.begin_nested()
        inner = db.begin_nested()
        _archive_in(db, uid)
        db.flush()
        if end.startswith("release"):
            inner.commit()
        elif end in ("rollback", "close"):
            getattr(inner, end)()
        if end.endswith("close the outer one"):
            outer.close()
        assert on.sent == []  # not before the transaction itself is saved
        db.commit()
        assert _state(uid) == ((True, version + 1, [(version + 1, False)]) if saved else (False, version, []))
        assert len(on.sent) == saved
        if not saved:  # the same session can still make the change
            _archive_in(db, uid)
            db.commit()
            assert _state(uid) == (True, version + 1, [(version + 1, False)])


@pytest.mark.parametrize("depth", [0, 1, 2])
def test_an_access_change_in_a_begin_block(on, depth):
    from db import get_session_factory

    uid = _signed_in_to_support(on)[0]
    before = _state(uid)

    def archive(db, levels):
        with db.begin():
            for _ in range(levels):
                db.begin_nested()
            _archive_in(db, uid)

    with get_session_factory()() as db:
        if depth:
            with pytest.raises(RuntimeError, match="savepoint is still open"):
                archive(db, depth)
        assert _state(uid) == before and on.sent == []
        archive(db, 0)
    assert _state(uid) == (True, before[1] + 1, [(before[1] + 1, False)]) and len(on.sent) == 1


def test_a_kind_registered_during_a_save_leaves_the_save_as_it_is(on, monkeypatch):
    from db import get_session_factory
    from platform_link import access_changed, save_notes

    uid = _signed_in_to_support(on)[0]
    _, version, _ = _state(uid)
    monkeypatch.setattr(save_notes, "_KINDS", dict(save_notes._KINDS))
    write, after_save = save_notes._KINDS[access_changed._KIND]

    def write_and_register(session, notes):
        save_notes.register("example", lambda session, notes: None)
        return write(session, notes)

    save_notes.register(access_changed._KIND, write_and_register, after_save)
    with get_session_factory()() as db:
        _archive_in(db, uid)
        db.commit()
    assert _state(uid) == (True, version + 1, [(version + 1, False)])


def test_a_crash_between_the_change_and_the_delivery_loses_nothing(on):
    """Nothing is sent right after the commit (the process stopped): the worker delivers the message later."""
    from db import get_session_factory
    from platform_kit.delivery import Delivered, Worker
    from platform_link.link import PRODUCER
    from platform_link.models import PlatformOutbox

    from db import get_db_context

    uid, _, _ = _signed_in_to_support(on)
    with get_db_context() as db:
        _service(db).archive_user(uid, ACTOR)
    [message] = _of(uid)
    got = []
    Worker(get_session_factory(), PlatformOutbox, PRODUCER,
           lambda envelope, destination: got.append((envelope, destination)) or Delivered()).run_once()
    # The new person and the archiving are also sent as staff.changed (MSG-3b), which is not this test.
    assert [(e["id"], e["type"], e["payload"], d) for e, d in got if e["type"] != "staff.changed"] == [
        (message["id"], "access.changed", message["payload"], "support")]
    assert _of(uid)[0]["state"] == "delivered"


def test_send_now_delivers_at_once_and_leaves_a_failure_to_the_worker(on, monkeypatch):
    from db import get_db_context, get_session_factory
    from platform_kit.delivery import Delivered, Failed, Worker
    from platform_link import access_changed
    from platform_link.link import PRODUCER
    from platform_link.models import PlatformOutbox

    answers = [Failed("HTTP 503"), Delivered()]
    worker = Worker(get_session_factory(), PlatformOutbox, PRODUCER, lambda envelope, destination:
                    answers.pop(0) if envelope["type"] == "access.changed" else Delivered())
    monkeypatch.setattr(access_changed, "_get_worker", lambda: worker)
    uid, _, _ = _signed_in_to_support(on)
    with get_db_context() as db:
        _service(db).archive_user(uid, ACTOR)
    [ids] = on.sent
    access_changed.send_now(ids)
    assert _of(uid)[0]["state"] == "pending"  # the worker retries
    with get_db_context() as db:
        db.get(PlatformOutbox, ids[0]).next_attempt_at = datetime.utcnow() - timedelta(seconds=1)
        db.commit()
    worker.run_once()
    assert _of(uid)[0]["state"] == "delivered"


def test_send_now_without_the_delivery_settings_leaves_it_to_the_worker(on, monkeypatch):
    from config import Config
    from platform_link import access_changed

    monkeypatch.setattr(Config, "PLATFORM_SUPPORT_URL", "")
    monkeypatch.setattr(access_changed, "_worker", None)
    access_changed.send_now(["not-a-message"])  # no error, nothing sent


def test_the_background_delivery_runs_after_the_commit_off_the_request(on, monkeypatch):
    import threading

    from db import get_db_context
    from platform_link import access_changed

    done = threading.Event()
    seen = {}

    def send_now(ids):
        seen["ids"], seen["thread"] = ids, threading.current_thread().name
        done.set()

    monkeypatch.setattr(access_changed, "deliver", access_changed._in_background)
    monkeypatch.setattr(access_changed, "send_now", send_now)
    uid, _, _ = _signed_in_to_support(on)
    with get_db_context() as db:
        _service(db).archive_user(uid, ACTOR)
    assert done.wait(10)
    assert seen["ids"] == [_of(uid)[0]["id"]] and seen["thread"].startswith("access-send")


# ---- link off -----------------------------------------------------------------------------------------------------

def test_with_the_link_off_nothing_is_written(link_on, monkeypatch):  # noqa: F811
    from config import Config
    from db import get_db_context

    uid, _, _ = _signed_in_to_support(link_on)
    monkeypatch.setattr(Config, "PLATFORM_LINK_ENABLED", False)
    version = _user(uid)["access_version"]
    with get_db_context() as db:
        _service(db).archive_user(uid, ACTOR)
    assert _of(uid) == [] and _user(uid)["access_version"] == version


def test_with_the_link_off_archiving_and_signing_out_import_no_platform_code(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("PLATFORM_")}
    env.update(PLATFORM_LINK_ENABLED="false", DATABASE_URL=f"sqlite:///{tmp_path / 'off.db'}")
    probe = ("import sys, auth, core.access_service; "
             "from auth import _note_access_change as a; from core.access_service import _note_access_change as b; "
             "a(None, 1); b(None, 1); "
             "assert not [m for m in sys.modules if m.startswith('platform_kit')], 'platform_kit was imported'; "
             "assert 'platform_link.access_changed' not in sys.modules")
    done = subprocess.run([sys.executable, "-c", probe], cwd=BE, env=env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]


# ---- the Employee baseline, linking, no-ops ----------------------------------------------------------------------

def _without_commit(db, monkeypatch):
    """Runs the service in `db` without ending its transaction, so a shared role is never really changed."""
    monkeypatch.setattr(db, "commit", db.flush)


def test_changing_the_employee_role_notes_everyone_linked_to_an_employee(on, app_client, admin_cookies, monkeypatch):
    """The Employee baseline comes from the employee link, not from an assignment: those people are noted too."""
    from core.rbac_models import PermissionDB, RoleDB, RolePermissionDB
    from db import get_db_context
    from models_db import UserDB
    from platform_link import access_changed, save_notes

    emp = app_client.post("/api/employees", json={
        "name": "Linked Example", "email": "linked.example@hrflow.test", "legal_name": "Linked Example",
        "phone": "01000000000", "address_line_1": "1 Made-up Street"}, cookies=admin_cookies)
    assert emp.status_code in (200, 201), emp.text
    with get_db_context() as db:
        uid = db.query(UserDB.id).filter(UserDB.employee_id == emp.json()["id"]).scalar()
        _service(db).set_user_role(uid, _role(db, "desk.ticket.read"), ACTOR)  # an app role, no Employee row
    _sign_in_as(on, uid, "linked.example@hrflow.test")
    unlinked, _, _ = _signed_in_to_support(on)
    with get_db_context() as db:
        employee = db.query(RoleDB).filter(RoleDB.system_key == "employee").one()
        keys = [k for (k,) in db.query(PermissionDB.key).join(
            RolePermissionDB, RolePermissionDB.permission_id == PermissionDB.id).filter(
            RolePermissionDB.role_id == employee.id).all()]
        _without_commit(db, monkeypatch)
        _service(db).update_role(employee.id, None, None, keys, ACTOR["email"])  # the same keys: no change
        assert uid not in save_notes.noted(db, access_changed._KIND)
        assert "self.salary.read" in keys
        _service(db).update_role(employee.id, None, None, [k for k in keys if k != "self.salary.read"],
                                 ACTOR["email"])
        noted = save_notes.noted(db, access_changed._KIND)
        db.rollback()
    assert uid in noted and unlinked not in noted


def test_an_existing_user_linked_to_a_new_employee_sends_active(on, app_client, admin_cookies):
    from db import get_db_context
    from models_db import UserDB

    uid, _, _ = _signed_in_to_support(on)
    with get_db_context() as db:
        email = db.get(UserDB, uid).email
    emp = app_client.post("/api/employees", json={
        "name": "Now Employed", "email": email, "legal_name": "Now Employed",
        "phone": "01000000000", "address_line_1": "1 Made-up Street"}, cookies=admin_cookies)
    assert emp.status_code in (200, 201), emp.text
    assert [m["payload"]["active"] for m in _of(uid)] == [True]


def test_saving_the_same_role_or_clearing_an_empty_slot_sends_nothing(on):
    from db import get_db_context

    uid, _, _ = _signed_in_to_support(on)
    with get_db_context() as db:
        role = _role(db, "desk.ticket.read")
        _service(db).set_user_role(uid, role, ACTOR)
    count, version = len(_of(uid)), _user(uid)["access_version"]
    with get_db_context() as db:
        _service(db).set_user_role(uid, role, ACTOR)
    other, _, _ = _signed_in_to_support(on, hrflow_keys=())  # an app role only; the HRFlow slot is empty
    with get_db_context() as db:
        _service(db).set_user_role(other, None, ACTOR, area="hrflow")
    assert len(_of(uid)) == count and _user(uid)["access_version"] == version
    assert _of(other) == [] and _user(other)["access_version"] == 0


def test_a_failure_to_start_the_background_send_leaves_it_to_the_worker(on, monkeypatch):
    from db import get_db_context, get_session_factory
    from platform_kit.delivery import Delivered, Worker
    from platform_link import access_changed
    from platform_link.link import PRODUCER
    from platform_link.models import PlatformOutbox

    def broken(ids):
        raise RuntimeError("cannot start a thread")

    monkeypatch.setattr(access_changed, "deliver", broken)
    uid, _, _ = _signed_in_to_support(on)
    with get_db_context() as db:
        _service(db).archive_user(uid, ACTOR)  # no error reaches the caller
    [message] = _of(uid)
    assert message["state"] == "pending" and message["payload"]["active"] is False
    Worker(get_session_factory(), PlatformOutbox, PRODUCER, lambda envelope, destination: Delivered()).run_once()
    assert _of(uid)[0]["state"] == "delivered"
