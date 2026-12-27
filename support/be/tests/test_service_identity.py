"""MSG-2: a call without a valid identity, or to an unlisted endpoint, is refused; the log names service and person."""
import io
import json
import time

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from platform_kit.logs import configure_logging
from platform_kit.service_auth import ServiceSigner, ServiceVerifier
from app.config import Settings
from app.main import create_app
from app.service import internal
from tests.origins import TEST_ORIGIN


def _keypair():
    key = Ed25519PrivateKey.generate()
    private = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
    public = key.public_key().public_bytes(serialization.Encoding.PEM,
                                           serialization.PublicFormat.SubjectPublicKeyInfo)
    return private, public


HR_OLD, HR_OLD_PUB = _keypair()
HR_NEW, HR_NEW_PUB = _keypair()
OTHER, OTHER_PUB = _keypair()

hrflow_old = ServiceSigner("hrflow", "hrflow-old", HR_OLD)
hrflow_new = ServiceSigner("hrflow", "hrflow-new", HR_NEW)
other = ServiceSigner("reports", "reports-1", OTHER)


@pytest.fixture()
def client(app_engine, migrated):
    verifier = ServiceVerifier(
        "support",
        {"hrflow-old": ("hrflow", HR_OLD_PUB), "hrflow-new": ("hrflow", HR_NEW_PUB), "reports-1": ("reports", OTHER_PUB)},
        internal.ALLOWED,
    )
    settings = Settings(environment="test", public_origin=TEST_ORIGIN, database_url="unused", migration_database_url="", app_role="x")
    return TestClient(create_app(settings, app_engine, verifier))


def _ping(client, headers=None):
    return client.get("/internal/v1/ping", headers=headers or {})


def test_valid_identity_is_accepted_and_names_the_person(client):
    r = _ping(client, hrflow_new.headers("support", person_id="u-1001"))
    assert r.status_code == 200
    assert r.json() == {"service": "support", "caller": "hrflow", "person": "u-1001"}


def test_two_keys_of_one_service_are_valid_during_a_key_change(client):
    assert _ping(client, hrflow_old.headers("support")).status_code == 200
    assert _ping(client, hrflow_new.headers("support")).status_code == 200


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Basic aGk6dGhlcmU="},
        {"Authorization": "Bearer not-a-token"},
        {"Authorization": "Bearer " + hrflow_new.token("hrflow")},                      # meant for another service
        {"Authorization": "Bearer " + ServiceSigner("hrflow", "hrflow-unknown", _keypair()[0]).token("support")},
        {"Authorization": "Bearer " + ServiceSigner("hrflow", "hrflow-new", OTHER).token("support")},  # wrong key
        {"Authorization": "Bearer " + ServiceSigner("reports", "hrflow-new", HR_NEW).token("support")},  # wrong issuer
    ],
    ids=["none", "basic", "garbage", "wrong-audience", "unknown-key", "bad-signature", "issuer-mismatch"],
)
def test_invalid_identity_is_refused(client, headers):
    assert _ping(client, headers).status_code == 401


def test_expired_and_overlong_tokens_are_refused(client):
    now = int(time.time())
    key = serialization.load_pem_private_key(HR_NEW, password=None)
    hdr = {"kid": "hrflow-new", "typ": "service+jwt"}
    expired = jwt.encode({"iss": "hrflow", "aud": "support", "iat": now - 400, "exp": now - 100, "jti": "a"},
                         key, algorithm="EdDSA", headers=hdr)
    overlong = jwt.encode({"iss": "hrflow", "aud": "support", "iat": now, "exp": now + 3600, "jti": "b"},
                          key, algorithm="EdDSA", headers=hdr)
    assert _ping(client, {"Authorization": f"Bearer {expired}"}).status_code == 401
    assert _ping(client, {"Authorization": f"Bearer {overlong}"}).status_code == 401


def test_a_person_sign_in_token_is_not_a_service_identity(client):
    now = int(time.time())
    key = serialization.load_pem_private_key(HR_NEW, password=None)
    person = jwt.encode({"iss": "hrflow", "aud": "support", "iat": now, "exp": now + 60, "jti": "c", "sub": "u-1"},
                        key, algorithm="EdDSA", headers={"kid": "hrflow-new", "typ": "JWT"})
    assert _ping(client, {"Authorization": f"Bearer {person}"}).status_code == 401


def test_a_known_service_calling_an_unlisted_endpoint_is_refused(client):
    assert _ping(client, other.headers("support")).status_code == 403


def test_with_no_trusted_keys_every_internal_call_is_refused(app_engine):
    settings = Settings(environment="test", public_origin=TEST_ORIGIN, database_url="unused", migration_database_url="", app_role="x")
    c = TestClient(create_app(settings, app_engine))
    assert _ping(c, hrflow_new.headers("support")).status_code == 401


def test_the_log_shows_the_service_and_the_person_and_no_token(client):
    stream = io.StringIO()
    configure_logging("support-test", "INFO", stream)
    headers = hrflow_new.headers("support", person_id="u-1001")
    _ping(client, headers)
    _ping(client, other.headers("support"))
    lines = [json.loads(l) for l in stream.getvalue().splitlines()]
    accepted = [l for l in lines if l.get("event") == "request" and l["status"] == 200][0]
    assert accepted["actor"] == {"kind": "service", "person_id": "u-1001", "service": "hrflow"}
    refused = [l for l in lines if l.get("event") == "service_call_refused"][0]
    assert "reports may not call GET /internal/v1/ping" in refused["message"]
    assert headers["Authorization"][7:] not in stream.getvalue()


def test_every_internal_route_is_listed_for_at_least_one_service(client):
    listed = {route for routes in internal.ALLOWED.values() for _, route in routes}
    declared = {r.path for r in client.app.routes if getattr(r, "path", "").startswith(internal.PREFIX)}
    assert declared <= listed, declared - listed
