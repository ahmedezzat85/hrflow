"""SIGN-3a: Support's own sign-in, session and permission check. HRFlow is played by a fake that answers like its
/internal/v1/sign-in endpoints (SIGN-2c). Made-up people and keys only; nothing talks to Google or a real HRFlow."""
import base64
import datetime as dt
import hashlib
import io
import json
import os
import re
import secrets
import threading
import time
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from platform_kit import context
from platform_kit.logs import configure_logging
from platform_kit.person_auth import PersonSigner, PersonVerifier, key_set
from platform_kit.service_auth import ServiceAuthError, ServiceSigner, ServiceVerifier

from app.config import Settings
from app.main import create_app
from app.service import sign_in as si
from app.service.models import AppSession, AuditLog
from tests.origins import TEST_ORIGIN

# The test stack's front door origins (SIGN-2a).
SUPPORT = "https://support.demo.localhost:58443"
HRFLOW = "https://hrflow.demo.localhost:58443"
RETURN_URL = f"{SUPPORT}/api/session/callback"
MONA = dict(public_id="5f0c1d2e-0000-4000-8000-00000000abcd", name="Mona Example",
            permissions=["contracts.agreement.read", "desk.ticket.read", "hr.employee.read"],
            hrflow_areas=["hr", "finance"])
DESK_ONLY = dict(public_id="5f0c1d2e-0000-4000-8000-00000000beef", name="Karim Example",
                 permissions=["desk.ticket.read"])


def _private_pem(key: Ed25519PrivateKey) -> bytes:
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption())


def _public_pem(key: Ed25519PrivateKey) -> bytes:
    return key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


SUPPORT_KEY = Ed25519PrivateKey.generate()
support_signer = ServiceSigner("support", "support-test-1", _private_pem(SUPPORT_KEY))
person_signer = PersonSigner("hrflow-person-test", _private_pem(Ed25519PrivateKey.generate()))
# HRFlow's side of the service identity check: Support may call exactly these endpoints.
hrflow_checks = ServiceVerifier("hrflow", {"support-test-1": ("support", _public_pem(SUPPORT_KEY))},
                                {"support": {("POST", si.TOKEN_PATH), ("GET", si.KEYS_PATH), ("POST", si.RENEW_PATH),
                                             ("POST", si.END_PATH)}})


class FakeHRFlow:
    """Answers like HRFlow: the authorize step is done by the test (`approve`), the code exchange checks the service
    identity, the redirect address and the PKCE verifier, and a code works once. A renewal (SIGN-3b) answers with
    `renew_answer`: "token" (with `renew_permissions` when set), "ended", "no_access" or "unavailable"."""

    def __init__(self):
        self.codes: dict[str, tuple[str, dict]] = {}
        self.issued: list[dict] = []
        self.exchanges = 0
        self.token_status: int | None = None
        self.raise_error: Exception | None = None
        self.audience = "support"
        self.answer_override: dict | None = None
        self.grants: dict[str, tuple[str, dict]] = {}  # renewal credential -> (grant id, person)
        self.renewals: list[dict] = []
        self.renew_answer = "token"
        self.renew_permissions: list[str] | None = None
        self.renew_areas: list[str] | None = None
        self.renew_delay = 0.0
        self.renew_gate: threading.Event | None = None  # when set, renew waits for it (bounded)
        self.access_version = 7
        self.ends: list[dict] = []  # sign-out calls (SIGN-4b)
        self.end_answer = "ok"  # or "unavailable"

    def approve(self, authorize_url: str, person: dict) -> dict:
        q = {k: v[0] for k, v in parse_qs(urlparse(authorize_url).query).items()}
        code = secrets.token_urlsafe(32)
        self.codes[code] = (q["code_challenge"], person)
        return {"code": code, "state": q["state"]}

    def handler(self, request: httpx.Request) -> httpx.Response:
        try:
            hrflow_checks.verify(request.headers.get("authorization"), request.method, request.url.path)
        except ServiceAuthError as refused:
            return httpx.Response(refused.status, json={"detail": "service call refused"})
        if request.url.path == si.KEYS_PATH:
            return httpx.Response(200, json=key_set(person_signer))
        if request.url.path == si.RENEW_PATH:
            return self.renew(request)
        if request.url.path == si.END_PATH:
            return self.end(request)
        self.exchanges += 1
        if self.raise_error:
            raise self.raise_error
        if self.token_status:
            return httpx.Response(self.token_status, json={"error": "server_error"})
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        challenge, person = self.codes.pop(form.get("code"), (None, None))
        verifier = form.get("code_verifier", "")
        expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        if (person is None or challenge != expected or form.get("redirect_uri") != RETURN_URL
                or form.get("grant_type") != "authorization_code" or form.get("client_id") != "support"):
            return httpx.Response(400, json={"error": "invalid_grant"})
        grant_id, credential = f"g-{secrets.token_hex(4)}", secrets.token_urlsafe(32)
        self.grants[credential] = (grant_id, person)
        answer = {"access_token": person_signer.token(audience=self.audience, grant_id=grant_id,
                                                      access_version=self.access_version, **person),
                  "token_type": "Bearer", "expires_in": 3600, "refresh_token": credential,
                  "scope": "apps"}
        if self.answer_override is not None:
            answer.update(self.answer_override)
            answer = {k: v for k, v in answer.items() if v is not ...}
        self.issued.append(answer)
        return httpx.Response(200, json=answer)

    def end(self, request: httpx.Request) -> httpx.Response:
        """Like HRFlow's sign-in/end: ends the grant, or with everywhere=1 every grant of the person."""
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        self.ends.append(form)
        if self.raise_error:
            raise self.raise_error
        if self.end_answer == "unavailable":
            return httpx.Response(503, json={"error": "temporarily_unavailable"})
        grant = self.grants.pop(form.get("token"), None)
        if form.get("everywhere") != "1":
            return httpx.Response(200, json={"ended": "grant"})
        if grant is None:
            return httpx.Response(400, json={"error": "invalid_grant"})
        for credential, (_, person) in list(self.grants.items()):
            if person["public_id"] == grant[1]["public_id"]:
                del self.grants[credential]
        return httpx.Response(200, json={"ended": "everywhere", "hrflow_sessions": 1})

    def renew(self, request: httpx.Request) -> httpx.Response:
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        self.renewals.append(form)
        if self.renew_delay:
            time.sleep(self.renew_delay)
        if self.renew_gate is not None:
            assert self.renew_gate.wait(10), "made-up HRFlow: the other requests never joined"
        if self.raise_error:
            raise self.raise_error
        grant_id, person = self.grants.get(form.get("refresh_token"), (None, None))
        if person is None or form.get("grant_type") != "refresh_token" or self.renew_answer == "ended":
            return httpx.Response(400, json={"error": "invalid_grant"})
        if self.renew_answer == "no_access":
            return httpx.Response(403, json={"error": "access_denied"})
        if self.renew_answer == "unavailable":
            return httpx.Response(503, json={"error": "temporarily_unavailable"})
        if self.renew_permissions is not None:
            person = dict(person, permissions=self.renew_permissions)
        if self.renew_areas is not None:
            person = dict(person, hrflow_areas=self.renew_areas)
        answer = {"access_token": person_signer.token(audience=self.audience, grant_id=grant_id,
                                                      access_version=self.access_version, **person),
                  "token_type": "Bearer", "expires_in": 3600, "refresh_token": form["refresh_token"], "scope": "apps"}
        self.issued.append(answer)
        return httpx.Response(200, json=answer)


SESSION_SECRET = secrets.token_bytes(32)


def _settings() -> Settings:
    return Settings(environment="test", public_origin=TEST_ORIGIN, database_url="unused", migration_database_url="", app_role="x")


@pytest.fixture()
def hrflow():
    return FakeHRFlow()


@pytest.fixture()
def sign_in(hrflow):
    client = httpx.Client(transport=httpx.MockTransport(hrflow.handler))
    api = si.HRFlowSignIn("http://hrflow:8000", support_signer, client=client)
    return si.SignIn(HRFLOW, RETURN_URL, si.Crypto(SESSION_SECRET), api, PersonVerifier("support", api.keys))


def _contracts_router() -> APIRouter:
    """Stands in for the Contracts API (it comes in M3): the whole router needs a Contracts permission."""
    router = APIRouter(prefix="/api/contracts", dependencies=[Depends(si.require_app("contracts"))])
    known = {"c-1"}

    @router.get("/items/{contract_id}")
    def item(contract_id: str, who: si.SignedIn = Depends(si.require_permission("contracts.agreement.read"))):
        if contract_id not in known:
            return JSONResponse({"detail": "not found"}, status_code=404)
        return {"id": contract_id}

    return router


@pytest.fixture()
def app(app_engine, sign_in):
    app = create_app(_settings(), app_engine, sign_in=sign_in)
    app.include_router(_contracts_router())
    return app


def _browser(app) -> TestClient:
    return TestClient(app, base_url=SUPPORT, follow_redirects=False)


def _sign_in(browser: TestClient, hrflow: FakeHRFlow, person=MONA, wanted="/contracts/items/c-1"):
    start = browser.get("/api/session/start", params={"next": wanted})
    assert start.status_code == 302
    back = hrflow.approve(start.headers["location"], person)
    return start, browser.get("/api/session/callback", params=back)


def _set_cookies(response) -> dict[str, str]:
    return {h.split("=", 1)[0]: h for h in response.headers.get_list("set-cookie")}


# ---- the flow ---------------------------------------------------------------------------------------------------


def test_sign_in_makes_a_session_and_opens_the_wanted_page(app, hrflow):
    browser = _browser(app)
    start, done = _sign_in(browser, hrflow)
    url = urlparse(start.headers["location"])
    q = {k: v[0] for k, v in parse_qs(url.query).items()}
    assert f"{url.scheme}://{url.netloc}{url.path}" == f"{HRFLOW}/api/auth/app/authorize"
    assert q["response_type"] == "code" and q["client_id"] == "support" and q["redirect_uri"] == RETURN_URL
    assert q["code_challenge_method"] == "S256" and len(q["code_challenge"]) == 43 and len(q["state"]) >= 43
    assert q["scope"] == "apps"

    assert done.status_code == 302 and done.headers["location"] == "/contracts/items/c-1"
    cookie = _set_cookies(done)[si.SESSION_COOKIE]
    for part in ("HttpOnly", "Secure", "SameSite=lax", "Path=/"):
        assert part.lower() in cookie.lower()
    assert "domain=" not in cookie.lower()

    me = browser.get("/api/session")
    assert me.status_code == 200
    assert me.json() == {"name": "Mona Example", "permissions": ["contracts.agreement.read", "desk.ticket.read"],
                         "hrflow_areas": ["finance", "hr"], "hrflow_url": HRFLOW}
    assert browser.get("/api/contracts/items/c-1").json() == {"id": "c-1"}


def test_the_sign_in_cookie_is_short_encrypted_and_tied_to_this_browser(app, hrflow):
    start = _browser(app).get("/api/session/start")
    cookie = _set_cookies(start)[si.SIGN_IN_COOKIE]
    assert "max-age=600" in cookie.lower() and "httponly" in cookie.lower() and "secure" in cookie.lower()
    q = parse_qs(urlparse(start.headers["location"]).query)
    value = cookie.split("=", 1)[1].split(";", 1)[0]
    assert q["state"][0] not in value  # encrypted: the state and the PKCE verifier cannot be read from it


def test_a_callback_from_another_browser_is_refused(app, hrflow):
    start = _browser(app).get("/api/session/start")
    back = hrflow.approve(start.headers["location"], MONA)
    other = _browser(app)
    r = other.get("/api/session/callback", params=back)
    assert r.status_code == 400 and r.json() == {"detail": "sign-in refused"}
    assert si.SESSION_COOKIE not in _set_cookies(r)
    assert hrflow.exchanges == 0  # refused before the code is used
    assert other.get("/api/session").status_code == 401


def test_a_changed_state_is_refused(app, hrflow):
    browser = _browser(app)
    start = browser.get("/api/session/start")
    back = hrflow.approve(start.headers["location"], MONA)
    r = browser.get("/api/session/callback", params={**back, "state": back["state"][:-2] + "xy"})
    assert r.status_code == 400 and si.SESSION_COOKIE not in _set_cookies(r)
    assert hrflow.exchanges == 0
    # The sign-in cookie is cleared, so the right state does not work afterwards either.
    assert browser.get("/api/session/callback", params=back).status_code == 400


def test_a_callback_without_state_or_code_is_refused(app, hrflow):
    browser = _browser(app)
    start = browser.get("/api/session/start")
    back = hrflow.approve(start.headers["location"], MONA)
    assert browser.get("/api/session/callback", params={"code": back["code"]}).status_code == 400
    browser.get("/api/session/start")
    assert browser.get("/api/session/callback", params={"state": "x"}).status_code == 400


def test_an_old_sign_in_cookie_is_refused(app, hrflow, sign_in, monkeypatch):
    browser = _browser(app)
    start = browser.get("/api/session/start")
    back = hrflow.approve(start.headers["location"], MONA)
    monkeypatch.setattr(sign_in.crypto, "clock", lambda: time.time() + si.SIGN_IN_LIFETIME + 5)
    assert browser.get("/api/session/callback", params=back).status_code == 400
    assert hrflow.exchanges == 0


def test_a_code_works_once(app, hrflow):
    browser = _browser(app)
    start = browser.get("/api/session/start")
    back = hrflow.approve(start.headers["location"], MONA)
    assert browser.get("/api/session/callback", params=back).status_code == 302
    again = _browser(app)
    again.cookies.set(si.SIGN_IN_COOKIE, _set_cookies(start)[si.SIGN_IN_COOKIE].split("=", 1)[1].split(";")[0],
                      domain="support.demo.localhost")
    r = again.get("/api/session/callback", params=back)
    assert r.status_code == 400 and si.SESSION_COOKIE not in _set_cookies(r)


@pytest.mark.parametrize("wanted,opened", [
    ("/contracts", "/contracts"), ("/desk/tickets/42", "/desk/tickets/42"), ("/desk/?view=mine", "/desk/?view=mine"),
    ("https://evil.example/contracts", "/contracts"), ("//evil.example/desk", "/contracts"),
    ("/contracts/../admin", "/contracts"), ("/contractsx", "/contracts"), ("/desk\\..\\x", "/contracts"),
    ("/api/session", "/contracts"), ("/contracts/%2e%2e/x", "/contracts"), ("", "/contracts"), (None, "/contracts"),
    ("/desk/a b", "/contracts"),
])
def test_the_wanted_page_is_only_a_path_under_contracts_or_desk(app, hrflow, wanted, opened):
    _, done = _sign_in(_browser(app), hrflow, wanted=wanted)
    assert done.headers["location"] == opened


# ---- HRFlow's answers -------------------------------------------------------------------------------------------


def test_no_access_at_hrflow_makes_no_session(app, hrflow):
    browser = _browser(app)
    start = browser.get("/api/session/start")
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    r = browser.get("/api/session/callback", params={"error": "access_denied", "state": state})
    assert r.status_code == 403 and r.json() == {"detail": "no access"}
    assert si.SESSION_COOKIE not in _set_cookies(r)


@pytest.mark.parametrize("error,status", [("temporarily_unavailable", 503), ("invalid_request", 400)])
def test_other_hrflow_errors(app, hrflow, error, status):
    browser = _browser(app)
    start = browser.get("/api/session/start")
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    assert browser.get("/api/session/callback", params={"error": error, "state": state}).status_code == status


@pytest.mark.parametrize("setup,status", [
    (lambda h: setattr(h, "token_status", 500), 503),
    (lambda h: setattr(h, "token_status", 401), 503),
    (lambda h: setattr(h, "raise_error", httpx.ConnectError("down")), 503),
    (lambda h: setattr(h, "audience", "reports"), 400),
])
def test_a_failed_exchange_makes_no_session(app, hrflow, app_engine, setup, status):
    setup(hrflow)
    _, done = _sign_in(_browser(app), hrflow)
    assert done.status_code == status and si.SESSION_COOKIE not in _set_cookies(done)


@pytest.mark.parametrize("override", [
    {"refresh_token": 12345}, {"refresh_token": ""}, {"refresh_token": "   "}, {"refresh_token": ...},
    {"refresh_token": None}, {"access_token": ["a"]}, {"access_token": ""}, {"refresh_token": {"x": "y"}},
], ids=["number", "empty", "blank", "missing", "null", "list-token", "empty-token", "object"])
def test_an_inconsistent_answer_from_hrflow_is_unavailable_and_makes_no_session(app, hrflow, app_engine, override):
    hrflow.answer_override = override
    _, done = _sign_in(_browser(app), hrflow, person=dict(MONA, public_id="5f0c1d2e-0000-4000-8000-00000000a0a0"))
    assert done.status_code == 503 and done.json() == {"detail": "sign-in unavailable"}
    assert si.SESSION_COOKIE not in _set_cookies(done)
    with app_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM service.app_session WHERE person_id = :p"),
                         {"p": "5f0c1d2e-0000-4000-8000-00000000a0a0"}).scalar() == 0


def test_a_person_without_app_permissions_gets_no_session(app, hrflow):
    _, done = _sign_in(_browser(app), hrflow, person=dict(MONA, permissions=["hr.employee.read"]))
    assert done.status_code == 403 and si.SESSION_COOKIE not in _set_cookies(done)


def test_the_exchange_uses_the_service_identity(sign_in, hrflow):
    """The fake refuses calls without Support's identity, as HRFlow does; with another service's key it fails."""
    other = ServiceSigner("support", "unknown-kid", _private_pem(Ed25519PrivateKey.generate()))
    api = si.HRFlowSignIn("http://hrflow:8000", other, client=httpx.Client(transport=httpx.MockTransport(hrflow.handler)))
    with pytest.raises(si.SignInFailed) as failed:
        api.exchange("made-up", "v" * 43, RETURN_URL)
    assert failed.value.kind == "unavailable"
    assert sign_in.hrflow.keys()["keys"][0]["kid"] == "hrflow-person-test"


def test_sign_in_is_unavailable_when_not_set_up(app_engine):
    browser = _browser(create_app(_settings(), app_engine))
    assert browser.get("/api/session/start").status_code == 503
    assert browser.get("/api/session/callback", params={"state": "s", "code": "c"}).status_code == 503
    assert browser.get("/api/session").status_code == 401


def test_an_existing_session_is_signed_out_when_sign_in_is_no_longer_set_up(app, hrflow, app_engine, monkeypatch):
    browser = _browser(app)
    _sign_in(browser, hrflow)
    assert browser.get("/api/session").status_code == 200
    restarted = create_app(_settings(), app_engine)  # same database, sign-in settings removed
    restarted.include_router(_contracts_router())
    after = _browser(restarted)
    after.cookies = browser.cookies
    browser = after
    calls = []
    monkeypatch.setattr(si, "_load_session", lambda *a: calls.append(a))
    assert browser.get("/api/session").status_code == 401
    assert browser.get("/api/contracts/items/c-1").status_code == 401
    assert calls == []  # refused before the database is asked


# ---- failing safely ---------------------------------------------------------------------------------------------


def test_no_session_gives_401_and_no_permission_403_without_saying_what_exists(app, hrflow):
    stranger = _browser(app)
    assert stranger.get("/api/session").status_code == 401
    assert stranger.get("/api/contracts/items/c-1").status_code == 401
    stranger.cookies.set(si.SESSION_COOKIE, "made-up-session-id", domain="support.demo.localhost")
    assert stranger.get("/api/session").status_code == 401

    karim = _browser(app)
    _sign_in(karim, hrflow, person=DESK_ONLY, wanted="/desk")
    assert karim.get("/api/session").json()["permissions"] == ["desk.ticket.read"]
    known, unknown = karim.get("/api/contracts/items/c-1"), karim.get("/api/contracts/items/c-404")
    assert known.status_code == unknown.status_code == 403
    assert known.json() == unknown.json() == {"detail": "no access"}


def test_a_route_permission_is_checked_too(app, hrflow):
    """Any Contracts permission passes the router; the route still needs its own."""
    browser = _browser(app)
    _sign_in(browser, hrflow, person=dict(MONA, permissions=["contracts.client.read"]))
    assert browser.get("/api/contracts/items/c-1").status_code == 403


def _latest(s) -> AppSession:
    return s.scalars(select(AppSession).where(AppSession.person_id == MONA["public_id"])
                     .order_by(AppSession.created_at.desc())).first()


def test_an_ended_session_or_a_run_out_one_hrflow_will_not_renew_is_signed_out(app, hrflow):
    hrflow.renew_answer = "ended"
    sessions = app.state.sessions
    run_out, ended = _browser(app), _browser(app)
    token = context.set_actor(context.Actor(kind="system", service="support"))
    try:
        _sign_in(run_out, hrflow)
        with sessions() as s:
            _latest(s).token_expires_at = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=1)
            s.commit()
        _sign_in(ended, hrflow)
        with sessions() as s:
            si.end_session(s, _latest(s))
            s.commit()
    finally:
        context.reset_actor(token)
    assert run_out.get("/api/session").status_code == 401
    assert ended.get("/api/session").status_code == 401


def test_the_hrflow_areas_come_from_the_token_and_follow_a_renewal(app, hrflow):
    """SIGN-6b prep: an area missing from the token is missing from the reply; a renewal's token replaces the list.
    The reply holds area names only, never an HRFlow permission key."""
    karim = _browser(app)
    _sign_in(karim, hrflow, person=DESK_ONLY, wanted="/desk")
    assert karim.get("/api/session").json()["hrflow_areas"] == []

    mona = _browser(app)
    _sign_in(mona, hrflow)
    reply = mona.get("/api/session").json()
    assert reply["hrflow_areas"] == ["finance", "hr"] and "payroll" not in reply["hrflow_areas"]
    assert "hr.employee.read" not in json.dumps(reply)

    # Mona's role changed at HRFlow: the renewal's token says payroll and no longer finance.
    renewed = PersonVerifier("support", lambda: key_set(person_signer)).verify(person_signer.token(
        audience="support", grant_id="g-renewed", access_version=8, **dict(MONA, hrflow_areas=["hr", "payroll"])))
    token = context.set_actor(context.Actor(kind="system", service="support"))
    try:
        with app.state.sessions() as s:
            si.apply_person(_latest(s), renewed)
            s.commit()
    finally:
        context.reset_actor(token)
    assert mona.get("/api/session").json()["hrflow_areas"] == ["hr", "payroll"]


# ---- secrets ----------------------------------------------------------------------------------------------------


def test_no_token_or_credential_reaches_the_browser_or_the_log(app, hrflow):
    browser = _browser(app)
    replies = []
    start, done = _sign_in(browser, hrflow)
    replies += [start, done, browser.get("/api/session"), browser.get("/api/contracts/items/c-1")]
    stream = io.StringIO()
    configure_logging("support-test", "INFO", stream)
    s2, d2 = _sign_in(_browser(app), hrflow)
    replies += [s2, d2]
    secrets_seen = []
    for answer in hrflow.issued:
        secrets_seen += [answer["access_token"], answer["refresh_token"]]
    everything = "\n".join(r.text + json.dumps(dict(r.headers.multi_items())) for r in replies)
    for secret in secrets_seen:
        assert secret not in everything
        assert secret.split(".")[-1] not in everything
    logged = stream.getvalue()
    assert '"event": "sign_in"' in logged or '"event":"sign_in"' in logged
    session_id = _set_cookies(d2)[si.SESSION_COOKIE].split("=", 1)[1].split(";")[0]
    start_query = parse_qs(urlparse(s2.headers["location"]).query)
    for secret in secrets_seen[-2:] + [session_id, start_query["state"][0], start_query["code_challenge"][0]]:
        assert secret not in logged


def test_the_database_holds_no_readable_session_id_or_credential(app, hrflow, app_engine, sign_in):
    browser = _browser(app)
    _, done = _sign_in(browser, hrflow)
    session_id = _set_cookies(done)[si.SESSION_COOKIE].split("=", 1)[1].split(";")[0]
    answer = hrflow.issued[-1]
    with app_engine.connect() as c:
        dump = "\n".join(str(tuple(row)) for row in c.execute(text("SELECT * FROM service.app_session")))
        dump += "\n".join(str(tuple(row)) for row in c.execute(text("SELECT * FROM service.audit_log")))
        row = c.execute(text("SELECT session_hash, renewal_credential FROM service.app_session "
                             "WHERE session_hash = :h"), {"h": hashlib.sha256(session_id.encode()).hexdigest()}).one()
    for secret in (session_id, answer["access_token"], answer["refresh_token"],
                   answer["access_token"].split(".")[-1]):
        assert secret not in dump
    assert sign_in.crypto.open_credential(row.renewal_credential) == answer["refresh_token"]
    assert si.Crypto(secrets.token_bytes(32)).open_cookie(row.renewal_credential) is None


# ---- audit ------------------------------------------------------------------------------------------------------


def test_sign_in_and_session_end_are_audited_with_the_person_and_no_secrets(app, hrflow):
    browser = _browser(app)
    _sign_in(browser, hrflow)
    sessions = app.state.sessions
    with sessions() as s:
        row = _latest(s)
        token = context.set_actor(context.Actor(kind="person", person_id=MONA["public_id"]))
        try:
            si.end_session(s, row)
            s.commit()
        finally:
            context.reset_actor(token)
        entries = s.scalars(select(AuditLog).where(AuditLog.entity == "service.app_session",
                                                   AuditLog.entity_id == row.id).order_by(AuditLog.id)).all()
    assert [e.action for e in entries] == ["insert", "update"]
    started, ended = entries
    assert started.actor_kind == "person" and started.actor_person_id == MONA["public_id"]
    assert "session_hash" not in started.changes
    assert started.changes["renewal_credential"] == {"changed": True}
    assert started.changes["person_id"]["new"] == MONA["public_id"]
    assert ended.actor_person_id == MONA["public_id"] and ended.changes["ended_at"]["new"]


# ---- every route needs a permission -----------------------------------------------------------------------------


def test_every_route_needs_a_permission_unless_it_is_public(app):
    assert si.unguarded_routes(app) == []


def test_the_built_pages_and_their_assets_are_classified(app_engine, sign_in, tmp_path):
    """With a build in place, app/pages.py (SIGN-6a) adds the page routes and the /assets mount."""
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app-1234.js").write_text("// made-up build")
    for name in ("contracts", "desk"):
        (tmp_path / f"{name}.html").write_text(f"<!doctype html><title>made-up {name}</title>")
    app = create_app(_settings(), app_engine, pages_dir=tmp_path, sign_in=sign_in)
    paths = {getattr(r, "path", None) for r in app.routes}
    assert {"/contracts", "/contracts/{path:path}", "/desk", "/desk/{path:path}", "/assets"} <= paths
    assert si.unguarded_routes(app) == []
    browser = _browser(app)
    assert browser.get("/desk/tickets/7").status_code == 200  # the page itself; its screen then asks /api/session
    assert browser.get("/api/session").status_code == 401

    from starlette.staticfiles import StaticFiles

    app.mount("/uploads", StaticFiles(directory=tmp_path), name="uploads")
    assert si.unguarded_routes(app) == ["* /uploads"]


def test_a_route_on_neither_list_fails_the_check(app_engine, sign_in):
    app = create_app(_settings(), app_engine, sign_in=sign_in)

    @app.get("/api/contracts/forgotten")
    def forgotten():
        return {}

    @app.get("/internal/v1/unchecked")
    def unchecked():
        return {}

    @app.get("/api/desk/guarded")
    def guarded(who=Depends(si.require_permission("desk.ticket.read"))):
        return {}

    assert si.unguarded_routes(app) == ["GET /api/contracts/forgotten", "GET /internal/v1/unchecked"]


# ---- settings ---------------------------------------------------------------------------------------------------

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


def _support_variables() -> set[str]:
    with open(os.path.join(REPO, "support", "be", "app", "config.py"), encoding="utf-8") as f:
        return set(re.findall(r'os\.getenv\(\s*"([A-Z0-9_]+)"', f.read()))


@pytest.mark.parametrize("template", [".env.example", ".env.prod.example"])
def test_every_support_setting_is_in_the_env_templates(template):
    with open(os.path.join(REPO, template), encoding="utf-8") as f:
        listed = set(re.findall(r"^#?\s*([A-Z][A-Z0-9_]+)=", f.read(), flags=re.MULTILINE))
    assert _support_variables() - listed == set()


def test_the_test_stack_sets_up_sign_in_through_the_front_door():
    with open(os.path.join(REPO, "deploy", "test", "compose.yml"), encoding="utf-8") as f:
        compose = f.read()
    support = compose.split("\n  support:\n", 1)[1].split("\n  support-worker:", 1)[0]
    hrflow = compose.split("\n  hrflow:\n", 1)[1].split("\n  support-migrate:", 1)[0]

    def setting(block, name):
        match = re.search(rf"^\s+{name}: (\S+)", block, flags=re.MULTILINE)
        assert match, name
        return match.group(1)

    assert setting(support, "SUPPORT_HRFLOW_PUBLIC_URL") == HRFLOW
    assert setting(support, "SUPPORT_SIGN_IN_RETURN_URL") == RETURN_URL
    assert setting(support, "SUPPORT_SESSION_KEY_FILE").startswith("/keys/")
    # Exactly the address HRFlow returns codes to.
    assert setting(hrflow, "PLATFORM_SUPPORT_RETURN_URLS").split(",") == [RETURN_URL]
