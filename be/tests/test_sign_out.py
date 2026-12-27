"""SIGN-4b: signing out of the company services, of HRFlow, and everywhere (own and by an administrator). Made-up
data only; no test talks to Google or to a real Support service. Two cookies of one person stand for two browsers."""
import logging
from urllib.parse import urlencode

import pytest

pytest.importorskip("platform_kit")

from test_access_changed import _made_up, _of, _signed_in_to_support, on  # noqa: E402,F401
from test_sign_in_codes import _code, _exchange, _pkce, link_on, support  # noqa: E402,F401
from test_sign_in_renewal import _renew, google  # noqa: E402,F401

END = "/internal/v1/sign-in/end"


@pytest.fixture()
def out(on, monkeypatch):  # noqa: F811
    """The link on (as `on`), with HRFlow's own sign-out routes mounted as main.py does. A test that reloaded
    config.py earlier in this worker leaves modules holding an older Config class; the link is on for those too."""
    import sys

    from platform_link.sign_out import build_router

    for name in ("auth", "platform_link.access_changed", "platform_link.sign_out", "platform_link.link"):
        old = getattr(sys.modules.get(name), "Config", None)
        if old is not None:
            monkeypatch.setattr(old, "PLATFORM_LINK_ENABLED", True)

    on.app.include_router(build_router())
    return on


def _end(client, credential, everywhere=False, signer=support):
    form = {"token": credential}
    if everywhere:
        form["everywhere"] = "1"
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    if signer is not None:
        headers.update(signer.headers("hrflow"))
    return client.post(END, content=urlencode(form), headers=headers)


def _second_browser(client, uid):
    """Another HRFlow session of the same person, with its own Support grant: returns (cookie, sid, answer)."""
    from auth import decode_session_token
    from conftest import session_token_for
    from db import get_db_context
    from models_db import UserDB

    with get_db_context() as db:
        email = db.get(UserDB, uid).email
    cookie = session_token_for(uid, email, name="Made-up Person")
    verifier, challenge = _pkce()
    answer = _exchange(client, _code(client, cookie, challenge), verifier)
    assert answer.status_code == 200, answer.text
    return cookie, decode_session_token(cookie)["sid"], answer.json()


def _sessions(uid):
    from db import get_db_context
    from models_db import AuthSessionDB

    with get_db_context() as db:
        return {r.id: r.revoked_at is None for r in db.query(AuthSessionDB).filter(AuthSessionDB.user_id == uid)}


def _grants(uid):
    from db import get_db_context
    from platform_link.models import AppGrant

    with get_db_context() as db:
        return [r.ended_at is None for r in db.query(AppGrant).filter(AppGrant.user_id == uid).order_by(AppGrant.created_at)]


def _api_token(uid):
    import api_tokens
    from db import get_db_context

    with get_db_context() as db:
        row, _ = api_tokens.create_token(db, uid, "made-up MCP token", ["mcp:read"])
        return row.id


def _token_live(token_id):
    from db import get_db_context
    from models_db import ApiTokenDB

    with get_db_context() as db:
        return db.get(ApiTokenDB, token_id).revoked_at is None


def _audit(uid):
    from repositories.sql.audit import SqlAuditRepository

    rows, _ = SqlAuditRepository().list_page(action="user.sign_out_everywhere", target_id=str(uid))
    return [(r["actor_email"], r["details"]) for r in rows]


def _email(uid):
    from db import get_db_context
    from models_db import UserDB

    with get_db_context() as db:
        return db.get(UserDB, uid).email


# ---- sign out in Contracts or Support Desk ----------------------------------------------------------------------

def test_signing_out_of_support_ends_its_grant_and_hrflow_stays_signed_in(out):
    uid, sid, answer = _signed_in_to_support(out)
    _, other_sid, other = _second_browser(out, uid)
    r = _end(out, answer["refresh_token"])
    assert r.status_code == 200 and r.json() == {"ended": "grant"}
    assert r.headers["cache-control"] == "no-store"
    assert _renew(out, answer["refresh_token"]).json()["error"] == "invalid_grant"
    assert _grants(uid) == [False, True]  # the other browser's grant is untouched
    assert _sessions(uid) == {sid: True, other_sid: True}  # HRFlow stays signed in, so an app signs in again at once
    assert _end(out, answer["refresh_token"]).status_code == 200  # again: nothing more to end, same answer
    assert _of(uid) == []  # no HRFlow session ended, so nothing to tell


def test_an_unknown_credential_or_another_service_ends_nothing(out):
    from test_sign_in_codes import reports

    uid, _, answer = _signed_in_to_support(out)
    assert _end(out, "made-up-not-a-credential").json() == {"ended": "grant"}
    assert _end(out, "made-up-not-a-credential", everywhere=True).json() == {"error": "invalid_grant"}
    assert _end(out, answer["refresh_token"], signer=reports).status_code == 403  # not on the allowed list
    assert _end(out, answer["refresh_token"], signer=None).status_code == 401
    assert _end(out, "").status_code == 400
    assert _grants(uid) == [True]


# ---- sign out in HRFlow -----------------------------------------------------------------------------------------

def test_signing_out_of_hrflow_ends_that_session_and_the_support_sessions_opened_from_it(out, app_client):
    from config import Config

    uid, cookie, sid = _made_up()
    verifier, challenge = _pkce()
    answer = _exchange(out, _code(out, cookie, challenge), verifier).json()
    _, other_sid, other = _second_browser(out, uid)
    app_client.cookies.clear()
    app_client.cookies.set(Config.SESSION_COOKIE_NAME, cookie)
    assert app_client.post("/api/auth/logout").status_code == 200  # HRFlow's own sign-out, as today
    assert _sessions(uid) == {sid: False, other_sid: True}
    assert [m["payload"]["active"] for m in _of(uid)] == [True]  # Support asks again at the next request
    assert _renew(out, answer["refresh_token"]).json()["error"] == "invalid_grant"
    assert _renew(out, other["refresh_token"]).status_code == 200  # the other browser keeps going
    assert _grants(uid) == [False, True]


# ---- sign out everywhere ----------------------------------------------------------------------------------------

def test_sign_out_everywhere_from_support_ends_every_session_and_keeps_api_tokens(out):
    uid, sid, answer = _signed_in_to_support(out)
    _, other_sid, other = _second_browser(out, uid)
    token = _api_token(uid)
    r = _end(out, answer["refresh_token"], everywhere=True)
    assert r.status_code == 200 and r.json() == {"ended": "everywhere", "hrflow_sessions": 2}
    assert _sessions(uid) == {sid: False, other_sid: False}
    assert _grants(uid) == [False, False]
    assert _renew(out, other["refresh_token"]).json()["error"] == "invalid_grant"
    assert _token_live(token)
    assert [m["payload"]["active"] for m in _of(uid)] == [True]
    [(actor, details)] = _audit(uid)
    assert actor == _email(uid)
    assert details == "by=self; from=support; sessions_ended=2; API tokens kept"
    assert _end(out, answer["refresh_token"], everywhere=True).json() == {"error": "invalid_grant"}  # grant ended


def test_own_sign_out_everywhere_in_hrflow_signs_out_the_other_browser_too(out):
    from config import Config

    uid, cookie, sid = _made_up()
    other_cookie, other_sid, other = _second_browser(out, uid)
    token = _api_token(uid)
    out.cookies.clear()
    out.cookies.set(Config.SESSION_COOKIE_NAME, cookie)
    r = out.post("/api/auth/logout-everywhere")
    assert r.status_code == 200 and r.json() == {"message": "Signed out everywhere", "api_tokens_kept": True}
    assert Config.SESSION_COOKIE_NAME in r.headers.get("set-cookie", "")  # this browser's cookie is cleared
    assert _sessions(uid) == {sid: False, other_sid: False}
    assert _renew(out, other["refresh_token"]).json()["error"] == "invalid_grant"
    out.cookies.clear()
    out.cookies.set(Config.SESSION_COOKIE_NAME, other_cookie)
    assert out.post("/api/auth/logout-everywhere").status_code == 401  # the other browser's next request
    assert _token_live(token)
    [(actor, details)] = _audit(uid)
    assert actor == _email(uid) and details.startswith("by=self; from=hrflow; sessions_ended=2")


def test_own_sign_out_everywhere_needs_a_browser_session(out):
    import api_tokens
    from db import get_db_context

    uid, _, _ = _made_up()
    with get_db_context() as db:
        _, secret = api_tokens.create_token(db, uid, "made-up MCP token", ["mcp:read"])
    out.cookies.clear()
    r = out.post("/api/auth/logout-everywhere", headers={"Authorization": f"Bearer {secret}"})
    assert r.status_code in (401, 403)
    assert all(_sessions(uid).values())
    assert out.post("/api/auth/logout-everywhere").status_code == 401  # no cookie at all


def _admin(out, permissions=("system.users.manage",)):
    from config import Config

    uid, cookie, _ = _made_up(hrflow_keys=permissions, app_keys=())
    out.cookies.clear()
    out.cookies.set(Config.SESSION_COOKIE_NAME, cookie)
    return uid


def test_an_administrator_signs_a_person_out_everywhere_and_cancels_their_api_tokens(out):
    uid, sid, answer = _signed_in_to_support(out)
    _, other_sid, _ = _second_browser(out, uid)
    token = _api_token(uid)
    admin = _admin(out)
    r = out.post(f"/api/access/users/{uid}/sign-out-everywhere")
    assert r.status_code == 200, r.text
    assert r.json() == {"message": "Signed out everywhere", "sessions_ended": 2, "api_tokens_cancelled": True}
    assert _sessions(uid) == {sid: False, other_sid: False} and _grants(uid) == [False, False]
    assert not _token_live(token)
    assert _renew(out, answer["refresh_token"]).json()["error"] == "invalid_grant"
    [(actor, details)] = _audit(uid)
    assert actor == _email(admin)
    assert details == "by=administrator; from=hrflow; sessions_ended=2; API tokens cancelled"
    assert all(_sessions(admin).values())  # the administrator stays signed in


def test_an_administrator_without_the_permission_is_refused(out):
    uid, sid, _ = _signed_in_to_support(out)
    token = _api_token(uid)
    _admin(out, permissions=("hr.employee.read",))
    assert out.post(f"/api/access/users/{uid}/sign-out-everywhere").status_code == 403
    assert _sessions(uid) == {sid: True} and _token_live(token) and _audit(uid) == []
    _admin(out)
    assert out.post("/api/access/users/987654/sign-out-everywhere").status_code == 404


def test_a_later_write_failure_leaves_nothing_changed(out, monkeypatch):
    """Sessions, grants, API tokens, the message to Support and the audit entry commit together or not at all."""
    from db import get_db_context
    from models_db import UserDB
    from platform_link import sign_out
    from platform_link.models import PlatformOutbox

    uid, sid, answer = _signed_in_to_support(out)
    token = _api_token(uid)

    def failing_audit(db, *args):
        db.flush()  # what came before is written, then the last write fails
        raise RuntimeError("made-up audit write failure")

    monkeypatch.setattr(sign_out, "_audit", failing_audit)
    with get_db_context() as db:
        outbox_before = db.query(PlatformOutbox).count()
        with pytest.raises(RuntimeError):
            sign_out.everywhere(db, db.get(UserDB, uid), actor_email="made-up.admin@hrflow.test", by_admin=True,
                                via="hrflow")
    with get_db_context() as db:
        assert db.query(PlatformOutbox).count() == outbox_before
    assert _sessions(uid) == {sid: True} and _grants(uid) == [True] and _token_live(token) and _audit(uid) == []
    assert _renew(out, answer["refresh_token"]).status_code == 200  # still signed in to Support


def test_archiving_still_cancels_api_tokens(out):
    from core.access_service import AccessService
    from db import get_db_context

    uid, _, _ = _signed_in_to_support(out)
    token = _api_token(uid)
    with get_db_context() as db:
        AccessService(db).archive_user(uid, {"email": "made-up.admin@hrflow.test", "uid": -1})
    assert not _token_live(token) and not any(_sessions(uid).values())


def test_the_renewal_credential_never_reaches_a_log_or_a_reply(out, caplog, monkeypatch):
    from platform_link import sign_out

    monkeypatch.setattr(logging.getLogger("hrflow"), "propagate", True)  # HRFlow's logger does not pass to caplog
    monkeypatch.setattr(sign_out.log, "disabled", False)  # a migration test's alembic log set-up may turn it off
    caplog.set_level(logging.DEBUG)
    uid, _, answer = _signed_in_to_support(out)
    replies = [_end(out, answer["refresh_token"]).text, _end(out, answer["refresh_token"], everywhere=True).text]
    _, _, again = _second_browser(out, uid)
    replies.append(_end(out, again["refresh_token"], everywhere=True).text)
    logs = "\n".join(r.getMessage() + str(r.args) for r in caplog.records)
    assert "signed out everywhere (own, from support): 2 HRFlow session(s) ended" in logs  # the logs are seen
    for secret in (answer["refresh_token"], again["refresh_token"]):
        assert secret not in logs and all(secret not in reply for reply in replies)
        assert all(secret not in details for _, details in _audit(uid))


# ---- with the link off ------------------------------------------------------------------------------------------

def test_with_the_link_off_nothing_new_exists(app_client, admin_cookies):
    from config import Config

    assert Config.PLATFORM_LINK_ENABLED is False
    import main

    paths = {getattr(r, "path", "") for r in main.app.routes}
    assert "/api/auth/logout-everywhere" not in paths
    assert "/api/access/users/{user_id}/sign-out-everywhere" not in paths
    assert app_client.post("/api/auth/logout-everywhere", cookies=admin_cookies).status_code in (404, 405)
    assert app_client.post("/api/access/users/2/sign-out-everywhere", cookies=admin_cookies).status_code in (404, 405)
    assert app_client.post(END, headers=support.headers("hrflow")).status_code == 404
    assert app_client.get("/api/auth/me", cookies=admin_cookies).json()["sign_out_everywhere"] is False
