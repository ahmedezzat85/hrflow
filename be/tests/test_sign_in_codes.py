"""SIGN-2c: sign-in codes between HRFlow and the Support service (OAuth 2 code flow with `state` and PKCE, run by
oauthlib). Off by default and invisible. Made-up data only; no test talks to Google."""
import base64
import contextlib
import hashlib
import json
import logging
import os
import secrets
import subprocess
import sys
import threading
import uuid
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlencode, urlparse

import pytest

pytest.importorskip("platform_kit")

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, inspect, text  # noqa: E402

from platform_kit.person_auth import PersonVerifier  # noqa: E402
from platform_kit.service_auth import ServiceSigner, ServiceVerifier  # noqa: E402

BE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(BE)
RETURN = "https://support.demo.localhost/api/session/callback"
AUTHORIZE = "/api/auth/app/authorize"
TOKEN = "/internal/v1/sign-in/token"


def _keys():
    k = Ed25519PrivateKey.generate()
    return (
        k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()),
        k.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo),
    )


SUPPORT_KEY, SUPPORT_PUB = _keys()
OTHER_KEY, OTHER_PUB = _keys()
support = ServiceSigner("support", "support-1", SUPPORT_KEY)
reports = ServiceSigner("reports", "reports-1", OTHER_KEY)


@pytest.fixture()
def link_on(app_client, tmp_path, monkeypatch):
    """HRFlow's sign-in routes as main.py mounts them with the link on, over the test database of app_client."""
    from config import Config
    from db import get_db_context
    from platform_link import link
    from platform_link.person_tokens import make_person_signer, published_keys
    from platform_link.sign_in import build_authorize_router

    path = tmp_path / "person.pem"
    path.write_bytes(_keys()[0])
    monkeypatch.setattr(Config, "PLATFORM_PERSON_SIGNING_KEY_FILE", str(path))
    monkeypatch.setattr(Config, "PLATFORM_PERSON_SIGNING_KEY_ID", "hrflow-person-test")
    monkeypatch.setattr(Config, "PLATFORM_PERSON_PREVIOUS_KEYS_FILE", "")
    monkeypatch.setattr(Config, "PLATFORM_SUPPORT_RETURN_URLS", f"{RETURN}, https://support.other.localhost/cb")
    signer = make_person_signer()
    allowed = {**link.ALLOWED, "reports": {("POST", TOKEN)}}
    verifier = ServiceVerifier("hrflow", {"support-1": ("support", SUPPORT_PUB), "reports-1": ("reports", OTHER_PUB)},
                               allowed)
    app = FastAPI()
    app.include_router(link.build_router(verifier, get_db_context, published_keys(signer), signer))
    app.include_router(build_authorize_router())
    client = TestClient(app)
    client.person_verifier = PersonVerifier(
        "support", lambda: client.get("/internal/v1/sign-in/keys", headers=support.headers("hrflow")).json())
    return client


def _person(permissions=("desk.ticket.read", "contracts.agreement.read", "hr.employee.read"), name="Mona Example"):
    """A made-up user holding `permissions` through a made-up role, signed in: returns (user id, cookie, sid)."""
    from conftest import session_token_for
    from core.rbac_models import PermissionDB, RoleDB, RolePermissionDB, UserRoleDB
    from auth import decode_session_token
    from db import get_db_context
    from models_db import UserDB

    email = f"{uuid.uuid4().hex[:8]}@hrflow.test"
    with get_db_context() as db:
        user = UserDB(email=email, name=name)
        db.add(user)
        db.flush()
        if permissions:
            role = RoleDB(name=f"Made-up role {uuid.uuid4().hex[:6]}")
            db.add(role)
            db.flush()
            for key in permissions:
                perm = db.query(PermissionDB).filter(PermissionDB.key == key).first() or PermissionDB(key=key)
                db.add(perm)
                db.flush()
                db.add(RolePermissionDB(role_id=role.id, permission_id=perm.id))
            db.add(UserRoleDB(user_id=user.id, role_id=role.id))
        db.commit()
        uid = user.id
    token = session_token_for(uid, email, name=name)
    return uid, token, decode_session_token(token)["sid"]


def _pkce():
    verifier = secrets.token_urlsafe(48)
    return verifier, base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def _authorize(client, cookie, challenge, **changes):
    from config import Config

    params = {"response_type": "code", "client_id": "support", "redirect_uri": RETURN, "state": "made-up-state",
              "code_challenge": challenge, "code_challenge_method": "S256"}
    params.update(changes)
    client.cookies.clear()
    if cookie:
        client.cookies.set(Config.SESSION_COOKIE_NAME, cookie)
    try:
        return client.get(AUTHORIZE, params={k: v for k, v in params.items() if v is not None},
                          follow_redirects=False)
    finally:
        client.cookies.clear()


def _returned(response):
    assert response.status_code == 302, response.text
    location = response.headers["location"]
    assert location.startswith(RETURN + "?"), location
    return {k: v[0] for k, v in parse_qs(urlparse(location).query).items()}


def _code(client, cookie, challenge, **changes):
    returned = _returned(_authorize(client, cookie, challenge, **changes))
    assert returned["state"] == "made-up-state" and "error" not in returned, returned
    return returned["code"]


def _exchange(client, code, verifier, signer=support, **changes):
    form = {"grant_type": "authorization_code", "code": code, "redirect_uri": RETURN, "code_verifier": verifier}
    form.update(changes)
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    if signer is not None:
        headers.update(signer.headers("hrflow"))
    return client.post(TOKEN, content=urlencode({k: v for k, v in form.items() if v is not None}), headers=headers)


def _rows():
    from db import get_db_context
    from platform_link.models import AppGrant, AppSignInCode

    with get_db_context() as db:
        codes = [{c.name: getattr(r, c.name) for c in AppSignInCode.__table__.columns} for r in db.query(AppSignInCode)]
        grants = [{c.name: getattr(r, c.name) for c in AppGrant.__table__.columns} for r in db.query(AppGrant)]
    return codes, grants


# ---- the whole flow ---------------------------------------------------------------------------------------------

def test_a_person_with_app_permissions_signs_in_and_support_gets_a_token_and_a_renewal_credential(link_on):
    from db import get_db_context
    from models_db import UserDB

    uid, cookie, sid = _person()
    verifier, challenge = _pkce()
    response = _authorize(link_on, cookie, challenge)
    assert response.headers["cache-control"] == "no-store"
    returned = _returned(response)
    assert set(returned) == {"code", "state"} and returned["state"] == "made-up-state"
    code = returned["code"]

    (row,), grants = _rows()
    assert grants == [] and row["code_hash"] == hashlib.sha256(code.encode()).hexdigest()
    assert row["user_id"] == uid and row["auth_session_id"] == sid and row["service"] == "support"
    assert row["redirect_uri"] == RETURN and row["code_challenge"] == challenge and row["code_challenge_method"] == "S256"
    assert timedelta(seconds=59) <= row["expires_at"] - row["created_at"] <= timedelta(seconds=60)
    assert row["used_at"] is None

    r = _exchange(link_on, code, verifier)
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    body = r.json()
    assert body["token_type"] == "Bearer" and body["expires_in"] == 3600 and body["refresh_token"]
    person = link_on.person_verifier.verify(body["access_token"])
    with get_db_context() as db:
        public_id = db.get(UserDB, uid).public_id
    assert person.public_id == public_id and person.name == "Mona Example"
    assert person.permissions == {"desk.ticket.read", "contracts.agreement.read"}

    (row,), (grant,) = _rows()
    assert row["used_at"] is not None and row["grant_id"] == grant["id"] == person.grant_id
    assert grant["user_id"] == uid and grant["auth_session_id"] == sid and grant["service"] == "support"
    assert grant["renewal_hash"] == hashlib.sha256(body["refresh_token"].encode()).hexdigest()
    assert grant["ended_at"] is None
    stored = json.dumps(_rows(), default=str)
    for secret in (code, verifier, body["access_token"], body["refresh_token"]):
        assert secret not in stored


def test_the_return_address_must_match_exactly_or_hrflow_shows_an_error_and_never_redirects(link_on):
    _, cookie, _ = _person()
    challenge = _pkce()[1]
    for changes in ({"redirect_uri": "https://evil.example/api/session/callback"}, {"redirect_uri": RETURN + "/"},
                    {"redirect_uri": RETURN + "?next=/x"}, {"redirect_uri": RETURN.upper()},
                    {"redirect_uri": RETURN.replace("https", "http")}, {"redirect_uri": None},
                    {"client_id": "reports"}, {"client_id": None}):
        r = _authorize(link_on, cookie, challenge, **changes)
        assert r.status_code == 400 and "location" not in r.headers, changes
        assert "not valid" in r.text and "evil.example" not in r.text
    assert _rows() == ([], [])


def test_a_second_configured_return_address_works(link_on, monkeypatch):
    _, cookie, _ = _person()
    r = _authorize(link_on, cookie, _pkce()[1], redirect_uri="https://support.other.localhost/cb")
    assert r.status_code == 302 and r.headers["location"].startswith("https://support.other.localhost/cb?code=")


def test_no_return_address_configured_means_no_service_can_sign_in(link_on, monkeypatch):
    from config import Config

    monkeypatch.setattr(Config, "PLATFORM_SUPPORT_RETURN_URLS", "")
    _, cookie, _ = _person()
    assert _authorize(link_on, cookie, _pkce()[1]).status_code == 400


@pytest.mark.parametrize("changes", [
    {"code_challenge": None, "code_challenge_method": None},
    {"code_challenge_method": "plain"},
    {"code_challenge_method": None},
    {"code_challenge": "short"},
    {"code_challenge": "A" * 129},
    {"response_type": "token"},
    {"scope": "everything"},
])
def test_pkce_is_required_s256_only_and_errors_return_to_support_without_a_code(link_on, changes):
    _, cookie, _ = _person()
    returned = _returned(_authorize(link_on, cookie, _pkce()[1], **changes))
    assert "code" not in returned and returned["error"] and returned["state"] == "made-up-state"
    assert _rows() == ([], [])


def test_a_person_with_no_app_permission_returns_with_no_access_and_no_code(link_on):
    _, cookie, _ = _person(permissions=("hr.employee.read",))
    returned = _returned(_authorize(link_on, cookie, _pkce()[1]))
    assert returned["error"] == "access_denied" and "code" not in returned and returned["state"] == "made-up-state"
    assert _rows() == ([], [])


def _to_google(r):
    """Without a live HRFlow session the browser goes to Google first (SIGN-2d), with no code."""
    return r.status_code == 302 and urlparse(r.headers["location"]).netloc == "accounts.google.com"


def test_without_a_live_hrflow_session_there_is_no_code(link_on):
    from auth import revoke_session
    from db import get_db_context

    _, cookie, sid = _person()
    challenge = _pkce()[1]
    for no_session in (None, "not-a-session-token"):
        assert _to_google(_authorize(link_on, no_session, challenge))
    with get_db_context() as db:
        revoke_session(db, sid)
    assert _to_google(_authorize(link_on, cookie, challenge))
    assert _rows() == ([], [])


def test_an_api_token_is_not_an_hrflow_session_here(link_on):
    _, cookie, _ = _person()
    from config import Config

    link_on.cookies.set(Config.SESSION_COOKIE_NAME, cookie)
    try:
        r = link_on.get(AUTHORIZE, params={"response_type": "code", "client_id": "support", "redirect_uri": RETURN,
                                            "state": "s", "code_challenge": _pkce()[1], "code_challenge_method": "S256"},
                        headers={"Authorization": "Bearer hrf_made-up"}, follow_redirects=False)
    finally:
        link_on.cookies.clear()
    assert _to_google(r) and _rows() == ([], [])


# ---- the exchange -----------------------------------------------------------------------------------------------

def test_the_exchange_needs_support_s_service_identity(link_on):
    _, cookie, _ = _person()
    verifier, challenge = _pkce()
    code = _code(link_on, cookie, challenge)
    assert _exchange(link_on, code, verifier, signer=None).status_code == 401
    r = _exchange(link_on, code, verifier, signer=reports)  # a known service with no return address
    assert r.status_code == 401 and r.json()["error"] == "invalid_client"
    r = _exchange(link_on, code, verifier, client_id="reports")
    assert r.status_code == 401 and r.json()["error"] == "invalid_client"
    r = _exchange(link_on, code, verifier, client_secret="anything")
    assert r.status_code == 200, r.text  # a secret is neither needed nor used: the service identity decides


def test_a_wrong_or_missing_verifier_is_refused_and_does_not_use_the_code_up(link_on):
    _, cookie, _ = _person()
    verifier, challenge = _pkce()
    code = _code(link_on, cookie, challenge)
    for wrong in (_pkce()[0], None, challenge):
        r = _exchange(link_on, code, wrong)
        assert r.status_code == 400 and r.json()["error"] in ("invalid_grant", "invalid_request")
    assert _rows()[0][0]["used_at"] is None
    assert _exchange(link_on, code, verifier, redirect_uri="https://support.other.localhost/cb").status_code == 400
    assert _exchange(link_on, code, verifier).status_code == 200


def test_a_code_works_once_and_a_second_use_ends_the_grant_it_made(link_on):
    _, cookie, _ = _person()
    verifier, challenge = _pkce()
    code = _code(link_on, cookie, challenge)
    assert _exchange(link_on, code, verifier).status_code == 200
    assert _rows()[1][0]["ended_at"] is None
    r = _exchange(link_on, code, verifier)
    assert r.status_code == 400 and r.json()["error"] == "invalid_grant"
    assert code not in r.text and verifier not in r.text
    (grant,) = _rows()[1]
    assert grant["ended_at"] is not None


def test_a_code_lives_60_seconds(link_on):
    from db import get_db_context
    from platform_link.models import AppSignInCode

    _, cookie, _ = _person()
    verifier, challenge = _pkce()
    code = _code(link_on, cookie, challenge)
    with get_db_context() as db:
        db.query(AppSignInCode).update({"expires_at": datetime.utcnow() - timedelta(seconds=1)})
    r = _exchange(link_on, code, verifier)
    assert r.status_code == 400 and r.json()["error"] == "invalid_grant"
    assert _rows()[1] == []


def test_a_code_that_expires_between_its_check_and_its_use_is_refused_as_expired(link_on, monkeypatch, caplog):
    """The 60 seconds are checked again where the code is used up; running out is not a second use."""
    import logging

    from platform_link import sign_in

    _, cookie, _ = _person()
    verifier, challenge = _pkce()
    code = _code(link_on, cookie, challenge)
    (row,) = _rows()[0]
    clock = [row["created_at"] + timedelta(seconds=sign_in.CODE_SECONDS - 1)]
    monkeypatch.setattr(sign_in, "_now", lambda: clock[0])
    original = sign_in.SignInValidator.use_code

    def use_code_late(self, request):
        clock[0] = row["expires_at"] + timedelta(seconds=1)  # validation passed; the use comes a moment too late
        return original(self, request)

    monkeypatch.setattr(sign_in.SignInValidator, "use_code", use_code_late)
    logger = logging.getLogger("hrflow.platform_link.sign_in")
    logger.addHandler(caplog.handler)
    try:
        with caplog.at_level(logging.INFO):
            r = _exchange(link_on, code, verifier)
    finally:
        logger.removeHandler(caplog.handler)
    assert r.status_code == 400 and r.json()["error"] == "invalid_grant"
    codes, grants = _rows()
    assert codes[0]["used_at"] is None and grants == []
    assert "expired before use" in caplog.text and "used twice" not in caplog.text


def test_a_used_code_is_kept_while_its_grant_lives_so_a_late_second_use_still_ends_it(link_on, monkeypatch):
    from platform_link import sign_in

    uid, cookie, sid = _person()
    verifier, challenge = _pkce()
    used = _code(link_on, cookie, challenge)
    assert _exchange(link_on, used, verifier).status_code == 200
    unused = _code(link_on, cookie, _pkce()[1])
    later = datetime.utcnow() + sign_in._KEEP_USED_CODES + timedelta(minutes=5)
    monkeypatch.setattr(sign_in, "_now", lambda: later)

    _code(link_on, cookie, _pkce()[1])  # a new code cleans up old ones
    hashes = {c["code_hash"] for c in _rows()[0]}
    assert sign_in._hash(used) in hashes and sign_in._hash(unused) not in hashes
    r = _exchange(link_on, used, verifier)
    assert r.status_code == 400 and r.json()["error"] == "invalid_grant"
    (grant,) = _rows()[1]
    assert grant["ended_at"] is not None

    _code(link_on, cookie, _pkce()[1])  # its grant has ended: now it goes
    assert sign_in._hash(used) not in {c["code_hash"] for c in _rows()[0]}


def test_a_used_code_goes_once_its_hrflow_session_has_ended(link_on, monkeypatch):
    from platform_link import sign_in

    uid, cookie, sid = _person()
    verifier, challenge = _pkce()
    used = _code(link_on, cookie, challenge)
    assert _exchange(link_on, used, verifier).status_code == 200
    _, other_cookie, _ = _person()
    _end_session(uid, sid)
    monkeypatch.setattr(sign_in, "_now", lambda: datetime.utcnow() + sign_in._KEEP_USED_CODES + timedelta(minutes=5))
    _code(link_on, other_cookie, _pkce()[1])
    assert sign_in._hash(used) not in {c["code_hash"] for c in _rows()[0]}


def test_a_grant_is_deleted_30_days_after_it_or_its_hrflow_session_ended(link_on, monkeypatch):
    from platform_link import sign_in

    ended_uid, ended_cookie, ended_sid = _person()
    verifier, challenge = _pkce()
    assert _exchange(link_on, _code(link_on, ended_cookie, challenge), verifier).status_code == 200
    _, live_cookie, _ = _person()
    verifier, challenge = _pkce()
    assert _exchange(link_on, _code(link_on, live_cookie, challenge), verifier).status_code == 200
    _end_session(ended_uid, ended_sid)

    def grants_after(days):
        monkeypatch.setattr(sign_in, "_now", lambda: datetime.utcnow() + timedelta(days=days))
        _, cookie, _ = _person()
        _code(link_on, cookie, _pkce()[1])  # a new code cleans up
        return [g["user_id"] for g in _rows()[1]]

    assert ended_uid in grants_after(29) and len(grants_after(29)) == 2
    assert ended_uid not in grants_after(31) and len(grants_after(31)) == 1


def test_an_unknown_code_is_refused(link_on):
    r = _exchange(link_on, "made-up-code", _pkce()[0])
    assert r.status_code == 400 and r.json()["error"] == "invalid_grant"


def _archive(uid):
    from db import get_db_context
    from models_db import UserDB

    with get_db_context() as db:
        db.get(UserDB, uid).archived_at = datetime.utcnow()


def _end_session(uid, sid):
    from auth import revoke_session
    from db import get_db_context

    with get_db_context() as db:
        revoke_session(db, sid)


def _remove_app_permissions(uid, sid):
    from core.rbac_models import UserRoleDB
    from db import get_db_context

    with get_db_context() as db:
        db.query(UserRoleDB).filter(UserRoleDB.user_id == uid).delete()


@pytest.mark.parametrize("between", [lambda uid, sid: _archive(uid), _end_session, _remove_app_permissions],
                         ids=["archived", "hrflow-session-ended", "app-permissions-removed"])
def test_what_changes_between_the_two_steps_is_read_again_at_the_exchange(link_on, between):
    uid, cookie, sid = _person()
    verifier, challenge = _pkce()
    code = _code(link_on, cookie, challenge)
    between(uid, sid)
    r = _exchange(link_on, code, verifier)
    assert r.status_code == 400 and r.json()["error"] == "invalid_grant" and "access_token" not in r.text
    assert _rows()[1] == []


def test_permissions_in_the_token_are_those_at_the_exchange(link_on):
    from core.rbac_models import PermissionDB, RolePermissionDB, UserRoleDB
    from db import get_db_context

    uid, cookie, _ = _person(permissions=("desk.ticket.read",))
    verifier, challenge = _pkce()
    code = _code(link_on, cookie, challenge)
    with get_db_context() as db:
        role_id = db.query(UserRoleDB).filter(UserRoleDB.user_id == uid).one().role_id
        # Catalog keys only (SIGN-1a refuses unknown app keys); reuse the row when the catalog already made it.
        perm = db.query(PermissionDB).filter(PermissionDB.key == "contracts.client.read").first()
        if perm is None:
            perm = PermissionDB(key="contracts.client.read")
            db.add(perm)
            db.flush()
        db.add(RolePermissionDB(role_id=role_id, permission_id=perm.id))
    body = _exchange(link_on, code, verifier).json()
    assert link_on.person_verifier.verify(body["access_token"]).permissions == {"desk.ticket.read",
                                                                                 "contracts.client.read"}


def _race(make_session, signer, code, verifier, monkeypatch):
    """Two exchanges of one code at the same moment: both pass every check before either uses the code."""
    from platform_link import sign_in

    barrier = threading.Barrier(2, timeout=20)
    original = sign_in.SignInValidator.use_code

    def use_code_together(self, request):
        barrier.wait()
        return original(self, request)

    monkeypatch.setattr(sign_in.SignInValidator, "use_code", use_code_together)
    body = urlencode({"grant_type": "authorization_code", "code": code, "redirect_uri": RETURN,
                      "code_verifier": verifier})
    results = []

    def one():
        with make_session() as db:
            results.append(sign_in.exchange(db, signer, "support", body))

    threads = [threading.Thread(target=one) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    return sorted(status for status, _, _ in results)


def test_two_exchanges_of_one_code_at_the_same_moment_give_one_token(link_on, monkeypatch):
    from db import get_db_context
    from platform_link.person_tokens import make_person_signer

    _, cookie, _ = _person()
    verifier, challenge = _pkce()
    code = _code(link_on, cookie, challenge)
    assert _race(get_db_context, make_person_signer(), code, verifier, monkeypatch) == [200, 400]
    (grant,) = _rows()[1]
    assert grant["ended_at"] is not None  # the second use ended the grant the first one made


def test_two_exchanges_at_the_same_moment_on_a_throwaway_postgresql_database(link_on, monkeypatch):
    admin = os.environ.get("HRFLOW_TEST_PG_ADMIN_URL")
    if not admin:
        pytest.skip("set HRFLOW_TEST_PG_ADMIN_URL to a local test PostgreSQL to run this")
    from sqlalchemy.orm import sessionmaker

    from db import Base
    from models_db import AuthSessionDB, UserDB
    from platform_link.models import AppGrant, AppSignInCode
    from platform_link.person_tokens import make_person_signer

    name = f"hrflow_race_{uuid.uuid4().hex[:8]}"
    admin_engine = create_engine(admin, isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    engine = create_engine(admin.rsplit("/", 1)[0] + f"/{name}")
    try:
        Base.metadata.create_all(engine)
        make = sessionmaker(bind=engine)
        verifier, challenge = _pkce()
        code = secrets.token_urlsafe(24)
        now = datetime.utcnow()
        with make() as db:
            user = UserDB(email="race@hrflow.test", name="Made Up Race")
            db.add(user)
            db.flush()
            from core.rbac_models import PermissionDB, RoleDB, RolePermissionDB, UserRoleDB
            role = RoleDB(name="Made-up race role")
            perm = db.query(PermissionDB).filter(PermissionDB.key == "desk.ticket.read").first()
            if perm is None:
                perm = PermissionDB(key="desk.ticket.read")
            db.add_all([role, perm])
            db.flush()
            db.add_all([RolePermissionDB(role_id=role.id, permission_id=perm.id),
                        UserRoleDB(user_id=user.id, role_id=role.id),
                        AuthSessionDB(id="s" * 32, user_id=user.id, created_at=now, last_refreshed_at=now,
                                      absolute_expires_at=now + timedelta(days=1))])
            db.flush()
            db.add(AppSignInCode(code_hash=hashlib.sha256(code.encode()).hexdigest(), service="support",
                                 user_id=user.id, auth_session_id="s" * 32, redirect_uri=RETURN,
                                 code_challenge=challenge, code_challenge_method="S256", created_at=now,
                                 expires_at=now + timedelta(seconds=60)))
            db.commit()

        @contextlib.contextmanager
        def session():
            db = make()
            try:
                yield db
            finally:
                db.close()

        assert _race(session, make_person_signer(), code, verifier, monkeypatch) == [200, 400]
        with make() as db:
            (grant,) = db.query(AppGrant).all()
            assert grant.ended_at is not None
            assert db.query(AppSignInCode).one().grant_id == grant.id
    finally:
        engine.dispose()
        with admin_engine.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin_engine.dispose()


# ---- secrets stay secret ----------------------------------------------------------------------------------------

def test_codes_verifiers_tokens_and_renewal_credentials_never_reach_the_logs(link_on, caplog):
    caplog.set_level(logging.DEBUG)  # as with LOG_LEVEL=DEBUG
    hrflow = logging.getLogger("hrflow")  # HRFlow's own loggers do not pass records up to the root
    saved = hrflow.level
    hrflow.setLevel(logging.DEBUG)
    hrflow.addHandler(caplog.handler)
    try:
        _, cookie, _ = _person()
        verifier, challenge = _pkce()
        code = _code(link_on, cookie, challenge)
        _exchange(link_on, code, _pkce()[0])
        body = _exchange(link_on, code, verifier).json()
        again = _exchange(link_on, code, verifier)
    finally:
        hrflow.removeHandler(caplog.handler)
        hrflow.setLevel(saved)
    secrets_seen = (code, verifier, body["access_token"], body["refresh_token"])
    lines = "\n".join(f"{r.name} {r.getMessage()} {r.args!r}" for r in caplog.records)
    assert "sign-in code exchanged" in lines and "used again" in lines  # the flow did log
    for secret in secrets_seen:
        assert secret not in lines
        assert secret not in again.text


# ---- off by default ---------------------------------------------------------------------------------------------

def test_off_the_sign_in_routes_do_not_exist_and_nothing_is_written(app_client, tmp_path):
    from config import Config

    assert Config.PLATFORM_LINK_ENABLED is False
    _, cookie, _ = _person()
    app_client.cookies.set(Config.SESSION_COOKIE_NAME, cookie)
    r = app_client.get(AUTHORIZE, params={"response_type": "code", "client_id": "support", "redirect_uri": RETURN,
                                          "state": "s", "code_challenge": _pkce()[1], "code_challenge_method": "S256"},
                       follow_redirects=False)
    app_client.cookies.clear()
    assert r.status_code == 404
    assert app_client.post(TOKEN, content="grant_type=authorization_code&code=x",
                           headers=support.headers("hrflow")).status_code == 404
    assert _rows() == ([], [])
    env = {k: v for k, v in os.environ.items() if not k.startswith("PLATFORM_")}
    env.update(PLATFORM_LINK_ENABLED="false", DATABASE_URL=f"sqlite:///{tmp_path / 'off.db'}")
    probe = ("import sys, main; "
             "paths = [getattr(r, 'path', '') for r in main.app.routes]; "
             "assert not [p for p in paths if p.startswith(('/internal', '/api/auth/app'))], paths; "
             "assert not [m for m in sys.modules if m.startswith('platform_kit')], 'platform_kit was imported'; "
             "assert 'platform_link.sign_in' not in sys.modules")
    done = subprocess.run([sys.executable, "-c", probe], cwd=BE, env=env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]


def test_the_token_route_is_on_support_s_allowed_list():
    from platform_link.link import ALLOWED

    assert ("POST", TOKEN) in ALLOWED["support"]


def test_nginx_limits_the_app_sign_in_like_the_google_sign_in():
    conf = open(os.path.join(ROOT, "deploy", "prod", "nginx", "nginx.conf"), encoding="utf-8").read()
    block = conf.split("location ^~ /api/auth/app/ {", 1)[1].split("}", 1)[0]
    assert "limit_req zone=login" in block
    assert conf.index("location ^~ /api/auth/app/") < conf.index("location /api/ {")


# ---- migration --------------------------------------------------------------------------------------------------

def _migrate(url, monkeypatch, like_production):
    from alembic import command
    from alembic.config import Config as AlembicConfig
    import config as hr_config

    monkeypatch.setattr(hr_config.Config, "DATABASE_URL", url)
    cfg = AlembicConfig(os.path.join(BE, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BE, "migrations"))
    command.upgrade(cfg, "0095_user_public_id")
    engine = create_engine(url)
    if like_production:  # production's tables were built before these models existed; 0013 builds new ones
        with engine.begin() as c:
            c.execute(text("DROP TABLE app_grants"))
            c.execute(text("DROP TABLE app_sign_in_codes"))
    before = set(inspect(engine).get_table_names())
    with engine.begin() as c:
        c.execute(text("INSERT INTO users (id, email, name, public_id, access_version) VALUES "
                       "(9101, 'made-up@hrflow.test', 'Made Up', :p, 0)"), {"p": str(uuid.uuid4())})
    command.upgrade(cfg, "0096_app_sign_in_codes")
    after = inspect(engine)
    tables = set(after.get_table_names())
    columns = {t: {c["name"]: c for c in after.get_columns(t)} for t in ("app_sign_in_codes", "app_grants")}
    uniques = {t: [u["column_names"] for u in after.get_unique_constraints(t)]
               + [i["column_names"] for i in after.get_indexes(t) if i["unique"]] for t in columns}
    with engine.connect() as c:
        kept = c.execute(text("SELECT COUNT(*) FROM users WHERE id = 9101")).scalar()
    command.downgrade(cfg, "0095_user_public_id")
    after_down = set(inspect(engine).get_table_names())
    command.upgrade(cfg, "head")
    engine.dispose()
    assert kept == 1 and {"app_sign_in_codes", "app_grants"} <= tables
    assert tables - before == ({"app_sign_in_codes", "app_grants"} if like_production else set())
    assert set(columns["app_sign_in_codes"]) == {
        "id", "code_hash", "service", "user_id", "auth_session_id", "redirect_uri", "code_challenge",
        "code_challenge_method", "created_at", "expires_at", "used_at", "grant_id"}
    assert set(columns["app_grants"]) == {"id", "user_id", "auth_session_id", "service", "renewal_hash",
                                          "created_at", "ended_at"}
    assert ["code_hash"] in uniques["app_sign_in_codes"] and ["renewal_hash"] in uniques["app_grants"]
    assert after_down == before - {"app_sign_in_codes", "app_grants"}


@pytest.mark.parametrize("like_production", [True, False])
def test_migration_adds_the_two_tables(tmp_path, monkeypatch, like_production):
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


def test_the_test_stack_returns_to_support_through_the_front_door():
    """The test stack's front door (SIGN-2a) serves https://support.demo.localhost:58443; the return address must be
    exactly that origin."""
    import os

    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    with open(os.path.join(root, "deploy", "test", "compose.yml"), encoding="utf-8") as f:
        compose = f.read()
    assert "PLATFORM_SUPPORT_RETURN_URLS: https://support.demo.localhost:58443/api/session/callback" in compose
