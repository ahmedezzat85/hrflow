"""SIGN-2d: a signed-out person who opens a company service signs in with Google once and lands back in the service.
The app sign-in request waits in HRFlow's signed sign-in cookie, and is checked again after Google. Made-up data
only; Google's side is faked and no test reaches the network."""
import logging
import time
import uuid
from urllib.parse import parse_qs, urlparse

import jwt
import pytest

pytest.importorskip("platform_kit")

import google_oauth  # noqa: E402
from config import Config  # noqa: E402
from oauth_helpers import fake_google, login_error  # noqa: E402
from routers.auth import APP_AUTHORIZE_PATH, OAUTH_STATE_COOKIE, WAITING_KEYS  # noqa: E402
from test_sign_in_codes import AUTHORIZE, RETURN, _exchange, _pkce, _rows, link_on  # noqa: E402,F401

CALLBACK = "/api/auth/google/callback"


@pytest.fixture()
def waiting_on(link_on, monkeypatch):  # noqa: F811
    """link_on plus HRFlow's own Google sign-in routes, with the link on."""
    from routers.auth import router

    monkeypatch.setattr(Config, "PLATFORM_LINK_ENABLED", True)
    link_on.app.include_router(router)
    return link_on


def _made_up_person(permissions=("desk.ticket.read", "contracts.client.read")):
    """A made-up user with app permissions and no session yet. Returns their email."""
    from core.rbac_models import PermissionDB, RoleDB, RolePermissionDB, UserRoleDB
    from db import get_db_context
    from models_db import UserDB

    email = f"{uuid.uuid4().hex[:8]}@hrflow.test"
    with get_db_context() as db:
        user = UserDB(email=email, name="Mona Example")
        role = RoleDB(name=f"Made-up role {uuid.uuid4().hex[:6]}")
        db.add_all([user, role])
        db.flush()
        for key in permissions:
            perm = db.query(PermissionDB).filter(PermissionDB.key == key).first() or PermissionDB(key=key)
            db.add(perm)
            db.flush()
            db.add(RolePermissionDB(role_id=role.id, permission_id=perm.id))
        db.add(UserRoleDB(user_id=user.id, role_id=role.id))
        db.commit()
    return email


def _open_app_signed_out(client, challenge, **changes):
    """The browser, signed out of HRFlow, arrives at the app sign-in address. Returns the response."""
    params = {"response_type": "code", "client_id": "support", "redirect_uri": RETURN, "state": "made-up-state",
              "code_challenge": challenge, "code_challenge_method": "S256"}
    params.update(changes)
    client.cookies.clear()
    return client.get(AUTHORIZE, params=params, follow_redirects=False)


def _google_state(response):
    assert response.status_code == 302, response.text
    location = urlparse(response.headers["location"])
    assert location.netloc == "accounts.google.com"
    return parse_qs(location.query)["state"][0]


def _saved(client):
    return jwt.decode(client.cookies.get(OAUTH_STATE_COOKIE), Config.SECRET_KEY, algorithms=["HS256"])


def _state_cookie_cleared(response):
    cleared = [c for c in response.headers.get_list("set-cookie") if c.startswith(f"{OAUTH_STATE_COOKIE}=")]
    return bool(cleared) and all("max-age=0" in c.lower() or 'hrflow_oauth_state=""' in c for c in cleared)


def _back_from_google(client, state, **params):
    return client.get(CALLBACK, params={"state": state, **params}, follow_redirects=False)


# ---- the whole path ---------------------------------------------------------------------------------------------

def test_a_signed_out_person_signs_in_with_google_once_and_lands_in_the_service(waiting_on, monkeypatch):
    email = _made_up_person()
    fake_google(monkeypatch, {"email": email, "name": "Mona Example", "email_verified": True})
    verifier, challenge = _pkce()

    state = _google_state(_open_app_signed_out(waiting_on, challenge))
    back = _back_from_google(waiting_on, state, code="one-time-code")
    assert back.status_code == 302
    location = urlparse(back.headers["location"])
    assert not location.scheme and not location.netloc and location.path == APP_AUTHORIZE_PATH
    assert _state_cookie_cleared(back)
    assert waiting_on.cookies.get(Config.SESSION_COOKIE_NAME)

    landed = waiting_on.get(back.headers["location"], follow_redirects=False)
    assert landed.status_code == 302 and landed.headers["location"].startswith(RETURN + "?")
    returned = {k: v[0] for k, v in parse_qs(urlparse(landed.headers["location"]).query).items()}
    assert returned["state"] == "made-up-state" and "error" not in returned
    token = _exchange(waiting_on, returned["code"], verifier)
    assert token.status_code == 200, token.text
    assert waiting_on.person_verifier.verify(token.json()["access_token"]).name == "Mona Example"
    waiting_on.cookies.clear()


def test_the_cookie_keeps_only_the_request_s_values_and_no_free_return_address(waiting_on):
    _google_state(_open_app_signed_out(waiting_on, _pkce()[1], extra="https://evil.example/", next="/admin"))
    saved = _saved(waiting_on)
    assert set(saved["waiting"]) <= set(WAITING_KEYS)
    assert saved["waiting"]["redirect_uri"] == RETURN  # one of the configured addresses, matched exactly
    assert saved["return_origin"] == "http://testserver"  # a refused sign-in comes back to HRFlow itself
    assert "evil" not in str(saved) and "/admin" not in str(saved)
    waiting_on.cookies.clear()


def test_a_person_already_signed_in_gets_a_code_without_google(waiting_on):
    from conftest import session_token_for
    from db import get_db_context
    from models_db import UserDB

    email = _made_up_person()
    with get_db_context() as db:
        uid = db.query(UserDB).filter(UserDB.email == email).one().id
    waiting_on.cookies.set(Config.SESSION_COOKIE_NAME, session_token_for(uid, email))
    r = waiting_on.get(AUTHORIZE, params={"response_type": "code", "client_id": "support", "redirect_uri": RETURN,
                                          "state": "s", "code_challenge": _pkce()[1], "code_challenge_method": "S256"},
                       follow_redirects=False)
    waiting_on.cookies.clear()
    returned = parse_qs(urlparse(r.headers["location"]).query)
    assert r.headers["location"].startswith(RETURN + "?") and returned["code"] and returned["state"] == ["s"]
    assert not any(c.startswith(f"{OAUTH_STATE_COOKIE}=") for c in r.headers.get_list("set-cookie"))


# ---- what is refused --------------------------------------------------------------------------------------------

def test_an_outside_return_address_is_refused_before_google(waiting_on):
    r = _open_app_signed_out(waiting_on, _pkce()[1], redirect_uri="https://evil.example/api/session/callback")
    assert r.status_code == 400 and "location" not in r.headers
    assert not any(c.startswith(f"{OAUTH_STATE_COOKIE}=") for c in r.headers.get_list("set-cookie"))


def test_a_cookie_holding_an_outside_address_never_redirects_there(waiting_on, monkeypatch):
    """Even a correctly signed cookie with an outside address only continues at HRFlow's own address, which
    checks the address again and shows its error page."""
    email = _made_up_person()
    fake_google(monkeypatch, {"email": email, "name": "Mona Example", "email_verified": True})
    state = _google_state(_open_app_signed_out(waiting_on, _pkce()[1]))
    saved = _saved(waiting_on)
    saved["waiting"]["redirect_uri"] = "https://evil.example/api/session/callback"
    saved["return_origin"] = "http://testserver"
    waiting_on.cookies.set(OAUTH_STATE_COOKIE, jwt.encode(saved, Config.SECRET_KEY, algorithm="HS256"),
                           path="/api/auth/google")
    back = _back_from_google(waiting_on, state, code="one-time-code")
    assert urlparse(back.headers["location"]).path == APP_AUTHORIZE_PATH and "evil" in back.headers["location"]
    shown = waiting_on.get(back.headers["location"], follow_redirects=False)
    assert shown.status_code == 400 and "location" not in shown.headers
    assert _rows()[0] == []
    waiting_on.cookies.clear()


def test_a_changed_cookie_is_refused(waiting_on, monkeypatch):
    email = _made_up_person()
    fake_google(monkeypatch, {"email": email, "name": "Mona Example", "email_verified": True})
    state = _google_state(_open_app_signed_out(waiting_on, _pkce()[1]))
    saved = _saved(waiting_on)
    saved["waiting"]["redirect_uri"] = "https://evil.example/api/session/callback"
    waiting_on.cookies.set(OAUTH_STATE_COOKIE, jwt.encode(saved, "not-hrflow-s-key-" + "x" * 32, algorithm="HS256"),
                           path="/api/auth/google")
    back = _back_from_google(waiting_on, state, code="one-time-code")
    assert login_error(back) == "failed" and back.headers["location"].startswith("http://testserver/")
    assert not waiting_on.cookies.get(Config.SESSION_COOKIE_NAME)
    waiting_on.cookies.clear()


@pytest.mark.parametrize("how, error", [("refused", "failed"), ("cancelled", "denied"), ("unavailable", "unavailable"),
                                        ("expired", "failed"), ("not registered", "not_registered")])
def test_a_failed_google_sign_in_shows_today_s_login_page_and_the_waiting_request_ends(waiting_on, monkeypatch, how,
                                                                                         error):
    email = _made_up_person()
    fake_google(monkeypatch, {"email": email if how != "not registered" else "nobody@hrflow.test",
                              "name": "Mona Example", "email_verified": True})
    if how == "refused":
        monkeypatch.setattr(google_oauth, "exchange_code", lambda *a: (_ for _ in ()).throw(
            google_oauth.GoogleGrantRevoked()))
    if how == "unavailable":
        monkeypatch.setattr(google_oauth, "exchange_code", lambda *a: (_ for _ in ()).throw(
            google_oauth.GoogleUnavailable()))
    state = _google_state(_open_app_signed_out(waiting_on, _pkce()[1]))
    if how == "expired":
        saved = _saved(waiting_on)
        saved["exp"] = int(time.time()) - 5
        waiting_on.cookies.set(OAUTH_STATE_COOKIE, jwt.encode(saved, Config.SECRET_KEY, algorithm="HS256"),
                               path="/api/auth/google")
    params = {"error": "access_denied"} if how == "cancelled" else {"code": "one-time-code"}
    back = _back_from_google(waiting_on, state, **params)
    assert back.status_code == 302 and back.headers["location"] == f"http://testserver/?login_error={error}"
    assert _state_cookie_cleared(back)
    assert _rows() == ([], [])
    # the waiting request is gone with the cookie: coming back from Google again continues nowhere
    waiting_on.cookies.delete(OAUTH_STATE_COOKIE, path="/api/auth/google")
    again = _back_from_google(waiting_on, state, code="one-time-code")
    assert login_error(again) == "failed" and APP_AUTHORIZE_PATH not in again.headers["location"]
    waiting_on.cookies.clear()


def test_google_not_configured_shows_today_s_login_page(waiting_on, monkeypatch):
    monkeypatch.setattr(Config, "GOOGLE_OAUTH_CLIENT_SECRET", "")
    r = _open_app_signed_out(waiting_on, _pkce()[1])
    assert r.headers["location"] == "http://testserver/?login_error=not_configured"


def test_secrets_of_the_waiting_sign_in_never_reach_the_logs(waiting_on, monkeypatch, caplog):
    email = _made_up_person()
    fake_google(monkeypatch, {"email": email, "name": "Mona Example", "email_verified": True})
    caplog.set_level(logging.DEBUG)  # as with LOG_LEVEL=DEBUG
    hrflow = logging.getLogger("hrflow")  # HRFlow's own loggers do not pass records up to the root
    level = hrflow.level
    hrflow.setLevel(logging.DEBUG)
    hrflow.addHandler(caplog.handler)
    from platform_link import sign_in
    monkeypatch.setattr(sign_in.log, "disabled", False)  # a migration test's alembic log set-up may turn it off
    try:
        verifier, challenge = _pkce()
        state = _google_state(_open_app_signed_out(waiting_on, challenge))
        google_verifier = _saved(waiting_on)["verifier"]
        back = _back_from_google(waiting_on, state, code="one-time-code")
        landed = waiting_on.get(back.headers["location"], follow_redirects=False)
        code = parse_qs(urlparse(landed.headers["location"]).query)["code"][0]
        session = waiting_on.cookies.get(Config.SESSION_COOKIE_NAME)
        assert _exchange(waiting_on, code, verifier).status_code == 200
    finally:
        hrflow.removeHandler(caplog.handler)
        hrflow.setLevel(level)
        waiting_on.cookies.clear()
    # the test client's own request lines (httpx) show the addresses it opened; HRFlow's lines must not
    lines = "\n".join(f"{r.name} {r.getMessage()} {r.args!r}" for r in caplog.records if r.name != "httpx")
    assert "Google first" in lines and "code given" in lines  # the flow did log
    for secret in (verifier, google_verifier, code, "one-time-code", state, session):
        assert secret and secret not in lines


# ---- with the link off, nothing changes ---------------------------------------------------------------------------

def test_with_the_link_off_a_waiting_value_in_the_cookie_is_ignored(app_client, monkeypatch):
    """HRFlow as today: the start never adds a waiting request, and the callback never continues at the app
    address, even with a correctly signed cookie that holds one."""
    assert Config.PLATFORM_LINK_ENABLED is False
    email = _made_up_person()
    fake_google(monkeypatch, {"email": email, "name": "Mona Example", "email_verified": True})
    start = app_client.get("/api/auth/google/start", params={"return_to": "http://localhost:5173"},
                           follow_redirects=False)
    assert "waiting" not in _saved(app_client)
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    saved = _saved(app_client)
    saved["waiting"] = {"response_type": "code", "client_id": "support", "redirect_uri": RETURN, "state": "s"}
    app_client.cookies.set(OAUTH_STATE_COOKIE, jwt.encode(saved, Config.SECRET_KEY, algorithm="HS256"),
                           path="/api/auth/google")
    back = app_client.get(CALLBACK, params={"code": "one-time-code", "state": state}, follow_redirects=False)
    assert back.headers["location"] == "http://localhost:5173/"


def test_the_app_address_here_is_the_one_the_link_serves():
    from platform_link.sign_in import AUTHORIZE_PATH

    assert APP_AUTHORIZE_PATH == AUTHORIZE_PATH
