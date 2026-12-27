"""SIGN-3b: HRFlow renews person tokens for the Support service (OAuth 2 refresh grant, run by oauthlib). The
session check and the question to Google are the ones HRFlow's own renewal uses. Made-up data only; no test talks
to Google."""
import hashlib
import json
import logging
import os
import time
import uuid
from datetime import datetime, timedelta
from urllib.parse import urlencode

import pytest

pytest.importorskip("platform_kit")

from sqlalchemy import create_engine, inspect, text  # noqa: E402

import google_oauth  # noqa: E402
from test_sign_in_codes import (BE, _code, _exchange, _person, _pkce, link_on, reports,  # noqa: E402,F401
                                support)

RENEW = "/internal/v1/sign-in/renew"


@pytest.fixture()
def google(monkeypatch):
    """Google's answers to the renewal of the HRFlow session, faked: a list of calls and a switch."""
    class Calls(list):
        state = {"answer": "ok"}

    calls = Calls()
    state = calls.state = {"answer": "ok"}

    def refresh_grant(refresh_token):
        calls.append(refresh_token)
        if state["answer"] == "refused":
            raise google_oauth.GoogleGrantRevoked()
        if state["answer"] == "down":
            raise google_oauth.GoogleUnavailable()

    monkeypatch.setattr(google_oauth, "refresh_grant", refresh_grant)
    return calls


def _signed_in(client, permissions=("desk.ticket.read", "contracts.agreement.read", "hr.employee.read")):
    """A person signed in to Support: returns (user id, sid, exchange answer)."""
    uid, cookie, sid = _person(permissions)
    verifier, challenge = _pkce()
    answer = _exchange(client, _code(client, cookie, challenge), verifier)
    assert answer.status_code == 200, answer.text
    return uid, sid, answer.json()


def _renew(client, credential, signer=support, **extra):
    form = {"grant_type": "refresh_token", "refresh_token": credential, **extra}
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    if signer is not None:
        headers.update(signer.headers("hrflow"))
    return client.post(RENEW, content=urlencode({k: v for k, v in form.items() if v is not None}), headers=headers)


def _session(sid):
    from db import get_db_context
    from models_db import AuthSessionDB

    with get_db_context() as db:
        row = db.get(AuthSessionDB, sid)
        return {c.name: getattr(row, c.name) for c in AuthSessionDB.__table__.columns}


def _change_session(sid, **values):
    from db import get_db_context
    from models_db import AuthSessionDB

    with get_db_context() as db:
        row = db.get(AuthSessionDB, sid)
        for k, v in values.items():
            setattr(row, k, v)
        db.commit()


def _grant(grant_id):
    from db import get_db_context
    from platform_link.models import AppGrant

    with get_db_context() as db:
        row = db.get(AppGrant, grant_id)
        return {c.name: getattr(row, c.name) for c in AppGrant.__table__.columns}


def _due_at_google(sid):
    """Makes the HRFlow session's last check with Google older than a minute, so the next renewal asks Google."""
    _change_session(sid, last_refreshed_at=datetime.utcnow() - timedelta(hours=1))


def _set_permissions(uid, permissions):
    from core.rbac_models import PermissionDB, RoleDB, RolePermissionDB, UserRoleDB
    from db import get_db_context

    with get_db_context() as db:
        db.query(UserRoleDB).filter(UserRoleDB.user_id == uid).delete()
        role = RoleDB(name=f"Made-up role {uuid.uuid4().hex[:6]}")
        db.add(role)
        db.flush()
        for key in permissions:
            perm = db.query(PermissionDB).filter(PermissionDB.key == key).first() or PermissionDB(key=key)
            db.add(perm)
            db.flush()
            db.add(RolePermissionDB(role_id=role.id, permission_id=perm.id))
        db.add(UserRoleDB(user_id=uid, role_id=role.id))
        db.commit()


# ---- the four answers -------------------------------------------------------------------------------------------

def test_a_renewal_gives_a_new_token_with_the_permissions_read_again_and_keeps_the_credential(link_on, google):
    uid, sid, first = _signed_in(link_on)
    old = link_on.person_verifier.verify(first["access_token"])
    _set_permissions(uid, ["contracts.client.read", "hr.employee.read"])
    _due_at_google(sid)

    r = _renew(link_on, first["refresh_token"])
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    body = r.json()
    assert body["token_type"] == "Bearer" and body["expires_in"] == 3600
    assert body["refresh_token"] == first["refresh_token"]  # not replaced: a lost reply signs no one out
    person = link_on.person_verifier.verify(body["access_token"])
    assert person.permissions == {"contracts.client.read"}
    assert person.grant_id == old.grant_id and person.public_id == old.public_id
    assert len(google) == 1
    assert _grant(person.grant_id)["renewal_hash"] == hashlib.sha256(first["refresh_token"].encode()).hexdigest()
    # the same credential works again
    assert _renew(link_on, first["refresh_token"]).status_code == 200


def test_a_session_ended_in_hrflow_is_answered_session_ended_and_the_grant_ends(link_on, google):
    from auth import revoke_session
    from db import get_db_context

    _, sid, first = _signed_in(link_on)
    with get_db_context() as db:
        revoke_session(db, sid)
    r = _renew(link_on, first["refresh_token"])
    assert r.status_code == 400 and r.json()["error"] == "invalid_grant"
    grant_id = link_on.person_verifier.verify(first["access_token"]).grant_id
    assert _grant(grant_id)["ended_at"] is not None
    assert _renew(link_on, first["refresh_token"]).json()["error"] == "invalid_grant"
    assert google == []


def test_the_30_day_end_of_the_hrflow_session_ends_the_renewal(link_on, google):
    _, sid, first = _signed_in(link_on)
    _change_session(sid, absolute_expires_at=datetime.utcnow() - timedelta(seconds=1))
    r = _renew(link_on, first["refresh_token"])
    assert r.status_code == 400 and r.json()["error"] == "invalid_grant"


def test_google_refusing_ends_the_hrflow_session_and_the_grant(link_on, google):
    _, sid, first = _signed_in(link_on)
    _due_at_google(sid)
    google.state["answer"] = "refused"
    r = _renew(link_on, first["refresh_token"])
    assert r.status_code == 400 and r.json()["error"] == "invalid_grant"
    row = _session(sid)
    assert row["revoked_at"] is not None and row["refresh_token_enc"] is None
    assert _grant(link_on.person_verifier.verify(first["access_token"]).grant_id)["ended_at"] is not None
    google.state["answer"] = "ok"
    assert _renew(link_on, first["refresh_token"]).json()["error"] == "invalid_grant"


def test_no_app_permission_left_is_answered_no_access_and_the_grant_ends(link_on, google):
    uid, _, first = _signed_in(link_on)
    _set_permissions(uid, ["hr.employee.read"])
    r = _renew(link_on, first["refresh_token"])
    assert r.status_code == 403 and r.json()["error"] == "access_denied"
    assert "access_token" not in r.text
    assert _grant(link_on.person_verifier.verify(first["access_token"]).grant_id)["ended_at"] is not None


def test_an_archived_person_is_answered_session_ended(link_on, google):
    from db import get_db_context
    from models_db import UserDB

    uid, _, first = _signed_in(link_on)
    with get_db_context() as db:
        db.get(UserDB, uid).archived_at = datetime.utcnow()
        db.commit()
    assert _renew(link_on, first["refresh_token"]).json()["error"] == "invalid_grant"


def test_google_unreachable_is_answered_unavailable_and_nothing_ends(link_on, google):
    _, sid, first = _signed_in(link_on)
    _due_at_google(sid)
    google.state["answer"] = "down"
    r = _renew(link_on, first["refresh_token"])
    assert r.status_code == 503 and r.json()["error"] == "temporarily_unavailable"
    assert "access_token" not in r.text
    assert _session(sid)["revoked_at"] is None
    assert _grant(link_on.person_verifier.verify(first["access_token"]).grant_id)["ended_at"] is None
    google.state["answer"] = "ok"
    assert _renew(link_on, first["refresh_token"]).status_code == 200


def test_google_is_asked_at_most_once_a_minute_per_session_as_for_hrflow_s_own_renewal(link_on, google):
    _, sid, first = _signed_in(link_on)
    _due_at_google(sid)
    for _ in range(3):
        assert _renew(link_on, first["refresh_token"]).status_code == 200
    assert len(google) == 1


# ---- the credential ---------------------------------------------------------------------------------------------

def test_the_credential_works_only_with_support_s_service_identity(link_on, google, monkeypatch):
    from platform_link import link

    _, _, first = _signed_in(link_on)
    assert _renew(link_on, first["refresh_token"], signer=None).status_code == 401
    monkeypatch.setitem(link.ALLOWED, "reports", {("POST", RENEW)})
    # The verifier of the fixture holds its own copy of the allowed list: a service not allowed here is refused.
    assert _renew(link_on, first["refresh_token"], signer=reports).status_code in (401, 403)


def test_the_credential_of_one_service_does_not_work_for_another(link_on, google, monkeypatch):
    """A service allowed to call the endpoint cannot use a credential given to Support."""
    from db import get_db_context
    from platform_link.sign_in import renew
    from platform_link.person_tokens import make_person_signer

    _, _, first = _signed_in(link_on)
    with get_db_context() as db:
        status, _, body = renew(db, make_person_signer(), "support-but-not",
                                urlencode({"grant_type": "refresh_token", "refresh_token": first["refresh_token"]}))
    assert status in (400, 401) and "access_token" not in body


def test_an_unknown_credential_and_the_code_grant_are_refused(link_on, google):
    r = _renew(link_on, "made-up-credential-" + "x" * 30)
    assert r.status_code == 400 and r.json()["error"] == "invalid_grant"
    r = link_on.post(RENEW, content="grant_type=authorization_code&code=x",
                     headers={"Content-Type": "application/x-www-form-urlencoded", **support.headers("hrflow")})
    assert r.status_code == 400 and r.json()["error"] == "unsupported_grant_type"


def test_the_code_endpoint_does_not_renew(link_on, google):
    _, _, first = _signed_in(link_on)
    r = link_on.post("/internal/v1/sign-in/token",
                     content=urlencode({"grant_type": "refresh_token", "refresh_token": first["refresh_token"]}),
                     headers={"Content-Type": "application/x-www-form-urlencoded", **support.headers("hrflow")})
    assert r.status_code == 400 and "access_token" not in r.text


# ---- last action ------------------------------------------------------------------------------------------------

def test_hrflow_keeps_the_latest_last_action_and_ignores_older_future_and_bad_times(link_on, google):
    _, sid, first = _signed_in(link_on)
    assert _session(sid)["last_action_at"] is None
    now = int(time.time())
    cred = first["refresh_token"]
    assert _renew(link_on, cred, last_action_at=str(now - 120)).status_code == 200
    assert _session(sid)["last_action_at"] == datetime.utcfromtimestamp(now - 120)
    assert _renew(link_on, cred, last_action_at=str(now - 600)).status_code == 200  # older: kept the latest
    assert _session(sid)["last_action_at"] == datetime.utcfromtimestamp(now - 120)
    for bad in (str(now + 3600), "yesterday", "9" * 40, "-1e9", ""):
        assert _renew(link_on, cred, last_action_at=bad).status_code == 200
        assert _session(sid)["last_action_at"] == datetime.utcfromtimestamp(now - 120)
    assert _renew(link_on, cred).status_code == 200  # none sent
    assert _renew(link_on, cred, last_action_at=str(now - 5)).status_code == 200
    assert _session(sid)["last_action_at"] == datetime.utcfromtimestamp(now - 5)


def test_a_late_report_never_replaces_a_newer_last_action(link_on, google):
    """The row was read before a newer time was stored by another renewal; the older report must not win."""
    from db import get_db_context
    from models_db import AuthSessionDB
    from platform_link.sign_in import SignInValidator

    _, sid, first = _signed_in(link_on)
    now = int(time.time())
    with get_db_context() as db:
        stale = db.get(AuthSessionDB, sid)
        db.expunge(stale)
    assert stale.last_action_at is None
    assert _renew(link_on, first["refresh_token"], last_action_at=str(now - 10)).status_code == 200

    class Report:
        last_action_at = str(now - 300)

    with get_db_context() as db:
        db.add(stale)  # the old reading, not refreshed: a plain compare-and-assign would write it back
        SignInValidator(db)._note_last_action(stale, Report())
        db.commit()
    assert _session(sid)["last_action_at"] == datetime.utcfromtimestamp(now - 10)


# ---- one function for both renewals -----------------------------------------------------------------------------

def test_hrflow_s_own_renewal_and_the_service_renewal_use_the_same_session_check(link_on, google, monkeypatch):
    import auth
    import jwt
    from config import Config
    from fastapi import Depends, FastAPI
    from fastapi.testclient import TestClient

    used = []
    real = auth.confirm_session

    def spy(db, row, user_id, *, required):
        used.append(required)
        return real(db, row, user_id, required=required)

    monkeypatch.setattr(auth, "confirm_session", spy)
    _, _, first = _signed_in(link_on)
    assert _renew(link_on, first["refresh_token"]).status_code == 200

    _, token, _ = _person()
    payload = jwt.decode(token, Config.SECRET_KEY, algorithms=["HS256"])
    payload["exp"] = int(time.time()) + 60  # due for HRFlow's own renewal
    own = FastAPI()
    own.get("/me")(lambda user=Depends(auth.get_current_user): {"ok": True})
    client = TestClient(own)
    client.cookies.set(Config.SESSION_COOKIE_NAME, jwt.encode(payload, Config.SECRET_KEY, algorithm="HS256"))
    assert client.get("/me").status_code == 200
    assert used == [True, False]


# ---- secrets, link off, allowed list, migration -----------------------------------------------------------------

def test_credentials_and_tokens_never_reach_the_logs_or_an_error(link_on, google, caplog, monkeypatch):
    monkeypatch.setattr(logging.getLogger("hrflow"), "propagate", True)  # HRFlow's logger does not pass to caplog
    from platform_link import sign_in
    monkeypatch.setattr(sign_in.log, "disabled", False)  # a migration test's alembic log set-up may turn it off
    caplog.set_level(logging.DEBUG)
    _, sid, first = _signed_in(link_on)
    ok = _renew(link_on, first["refresh_token"]).json()
    _due_at_google(sid)
    google.state["answer"] = "down"
    down = _renew(link_on, first["refresh_token"]).text
    google.state["answer"] = "refused"
    refused = _renew(link_on, first["refresh_token"]).text
    logs = "\n".join(r.getMessage() + str(r.args) for r in caplog.records)
    # positive control: the renewal's own log lines are captured
    assert "person token renewed for support" in logs and "renewal not possible now: Google unreachable" in logs
    assert "HRFlow session ended; grant ended" in logs
    for secret in (first["refresh_token"], first["access_token"], ok["access_token"], "test-refresh-token"):
        assert secret not in logs
        assert secret not in down and secret not in refused
    from db import get_db_context
    from platform_link.models import AppGrant

    with get_db_context() as db:
        stored = json.dumps([{c.name: getattr(g, c.name) for c in AppGrant.__table__.columns}
                             for g in db.query(AppGrant)], default=str)
    assert first["refresh_token"] not in stored


def test_off_the_renewal_route_does_not_exist_and_nothing_is_written(app_client):
    from config import Config
    from test_sign_in_codes import _rows

    assert Config.PLATFORM_LINK_ENABLED is False
    _, _, sid = _person()
    form = urlencode({"grant_type": "refresh_token", "refresh_token": "made-up", "last_action_at": int(time.time())})
    r = app_client.post(RENEW, content=form, headers={"Content-Type": "application/x-www-form-urlencoded",
                                                      **support.headers("hrflow")})
    assert r.status_code == 404
    assert _session(sid)["last_action_at"] is None and _rows() == ([], [])


def test_the_renewal_route_is_on_support_s_allowed_list():
    from platform_link.link import ALLOWED

    assert ("POST", RENEW) in ALLOWED["support"]


def _migrate(url, monkeypatch, like_production):
    from alembic import command
    from alembic.config import Config as AlembicConfig
    import config as hr_config

    monkeypatch.setattr(hr_config.Config, "DATABASE_URL", url)
    cfg = AlembicConfig(os.path.join(BE, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BE, "migrations"))
    command.upgrade(cfg, "0096_app_sign_in_codes")
    engine = create_engine(url)
    if like_production:  # production's table was built before this column existed; 0013 builds it with the column
        with engine.begin() as c:
            c.execute(text("ALTER TABLE auth_sessions DROP COLUMN last_action_at"))
    before = {c["name"] for c in inspect(engine).get_columns("auth_sessions")}
    with engine.begin() as c:
        c.execute(text("INSERT INTO users (id, email, name, public_id, access_version) VALUES "
                       "(9102, 'made-up-2@hrflow.test', 'Made Up', :p, 0)"), {"p": str(uuid.uuid4())})
        c.execute(text("INSERT INTO auth_sessions (id, user_id, created_at, last_refreshed_at, absolute_expires_at) "
                       "VALUES ('made-up-session', 9102, :t, :t, :t)"), {"t": datetime(2026, 12, 1)})
    command.upgrade(cfg, "0098_auth_session_last_action")
    columns = {c["name"]: c for c in inspect(engine).get_columns("auth_sessions")}
    with engine.connect() as c:
        kept = c.execute(text("SELECT last_action_at FROM auth_sessions WHERE id = 'made-up-session'")).fetchall()
    command.downgrade(cfg, "0096_app_sign_in_codes")
    after_down = {c["name"] for c in inspect(engine).get_columns("auth_sessions")}
    command.upgrade(cfg, "head")
    engine.dispose()
    assert kept == [(None,)]
    assert set(columns) - before == ({"last_action_at"} if like_production else set())
    assert columns["last_action_at"]["nullable"] is True
    assert after_down == set(columns) - {"last_action_at"}


@pytest.mark.parametrize("like_production", [True, False])
def test_migration_adds_the_column(tmp_path, monkeypatch, like_production):
    _migrate(f"sqlite:///{tmp_path / 'mig.db'}", monkeypatch, like_production)


@pytest.mark.parametrize("like_production", [True, False])
def test_migration_on_a_throwaway_postgresql_database(monkeypatch, like_production):
    admin = os.environ.get("HRFLOW_TEST_PG_ADMIN_URL")
    if not admin:
        pytest.skip("set HRFLOW_TEST_PG_ADMIN_URL to a local test PostgreSQL to run this")
    name = f"hrflow_mig_{uuid.uuid4().hex[:8]}"
    admin_engine = create_engine(admin, isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        _migrate(admin.rsplit("/", 1)[0] + f"/{name}", monkeypatch, like_production)
    finally:
        with admin_engine.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin_engine.dispose()
