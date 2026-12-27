"""SIGN-2b: person tokens are checked strictly, kept apart from service tokens, and keys can change. Made-up data."""
import base64
import json
import time

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from platform_kit import person_auth
from platform_kit.person_auth import PersonAuthError, PersonSigner, PersonVerifier, app_permissions, key_set
from platform_kit.service_auth import ServiceAuthError, ServiceSigner, ServiceVerifier


def _keypair():
    key = Ed25519PrivateKey.generate()
    private = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
    public = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    return private, public


OLD, OLD_PUB = _keypair()
NEW, NEW_PUB = _keypair()
OTHER, OTHER_PUB = _keypair()
old_signer = PersonSigner("hrflow-person-old", OLD)
new_signer = PersonSigner("hrflow-person-new", NEW)
PERSON = dict(audience="support", public_id="5f0c1d2e-0000-4000-8000-00000000abcd", name="Mona Example",
              permissions=["hr.employees.view", "desk.tickets.reply", "contracts.view", "finance.bills.view"],
              grant_id="g-123", access_version=3)


def _verifier(signer, previous=()):
    """A verifier whose key source publishes `signer` plus `previous` (kid, public PEM) pairs."""
    return PersonVerifier("support", lambda: key_set(signer, [{"kid": k, "public_key_pem": p.decode()}
                                                              for k, p in previous]))


def _claims(token):
    return jwt.decode(token, options={"verify_signature": False})


def _forge(key, claims=None, headers=None, alg="EdDSA"):
    base = _claims(old_signer.token(**PERSON))
    base.update(claims or {})
    h = {"kid": old_signer.kid, "typ": "person+jwt"}
    h.update(headers or {})
    return jwt.encode(base, key, algorithm=alg, headers=h)


def test_a_token_carries_only_the_app_permissions_and_no_private_details():
    token = old_signer.token(**PERSON)
    person = _verifier(old_signer).verify(token)
    assert person.public_id == PERSON["public_id"] and person.name == "Mona Example"
    assert person.permissions == {"contracts.view", "desk.tickets.reply"}
    assert person.grant_id == "g-123" and person.access_version == 3
    claims = _claims(token)
    assert set(claims) == {"iss", "aud", "sub", "iat", "exp", "jti", "name", "permissions", "grant_id",
                           "access_version", "hrflow_areas"}
    assert claims["hrflow_areas"] == [] and person.hrflow_areas == frozenset()
    assert claims["iss"] == "hrflow" and claims["aud"] == "support" and claims["exp"] - claims["iat"] == 3600
    assert jwt.get_unverified_header(token)["typ"] == "person+jwt"
    assert app_permissions(["desk.a", "hr.b", "contractsx.c", "contracts.d", 7]) == ["contracts.d", "desk.a"]


def test_hrflow_areas_are_names_from_the_known_set():
    """SIGN-6b prep: the token says which HRFlow areas the person may open, by name only."""
    token = old_signer.token(**PERSON, hrflow_areas=["system", "hr"])
    assert _claims(token)["hrflow_areas"] == ["hr", "system"]
    assert _verifier(old_signer).verify(token).hrflow_areas == {"hr", "system"}
    with pytest.raises(ValueError):
        old_signer.token(**PERSON, hrflow_areas=["hr", "hr.employee.read"])
    # A token from before the field (or without it) means no HRFlow areas.
    claims = _claims(token)
    del claims["hrflow_areas"]
    older = jwt.encode(claims, serialization.load_pem_private_key(OLD, None), algorithm="EdDSA",
                       headers={"kid": old_signer.kid, "typ": "person+jwt"})
    assert "hrflow_areas" not in _claims(older)
    assert _verifier(old_signer).verify(older).hrflow_areas == frozenset()


def test_unknown_area_names_are_dropped_and_logged_once(caplog):
    key = serialization.load_pem_private_key(OLD, None)
    person_auth._unknown_areas_logged.discard("reports")
    with caplog.at_level("WARNING", logger="platform_kit.person_auth"):
        for _ in range(3):
            person = _verifier(old_signer).verify(_forge(key, {"hrflow_areas": ["finance", "reports"]}))
            assert person.hrflow_areas == {"finance"}
    assert [r.getMessage() for r in caplog.records if "unknown HRFlow area" in r.getMessage()] == \
        ["person token names an unknown HRFlow area 'reports'; it is ignored"]


@pytest.mark.parametrize("areas", [None, "hr", {"hr": 1}, [1], ["hr"] * 17, [["hr"]]])
def test_a_malformed_area_list_refuses_the_token(areas):
    with pytest.raises(PersonAuthError, match="invalid"):
        _verifier(old_signer).verify(_forge(serialization.load_pem_private_key(OLD, None), {"hrflow_areas": areas}))


@pytest.mark.parametrize("change,reason", [
    (dict(claims={"aud": "hrflow"}), "another service"),
    (dict(claims={"iss": "reports"}), "another issuer"),
    (dict(headers={"typ": "JWT"}), "not a person token"),
    (dict(headers={"typ": "service+jwt"}), "not a person token"),
    (dict(claims={"exp": int(time.time()) - 120, "iat": int(time.time()) - 3720}), "expired"),
    (dict(claims={"exp": int(time.time()) + 7200}), "lives too long"),
    (dict(claims={"permissions": ["contracts.view", "hr.employees.view"]}), "another app"),
    (dict(claims={"access_version": "3"}), "invalid"),
    (dict(headers={"kid": "nobody"}), "unknown signing key"),
])
def test_wrong_tokens_are_refused(change, reason):
    with pytest.raises(PersonAuthError, match=reason):
        _verifier(old_signer).verify(_forge(serialization.load_pem_private_key(OLD, None), **change))


@pytest.mark.parametrize("claims", [
    {"aud": ["support"]}, {"aud": ["support", "hrflow"]}, {"aud": 7},
    {"iat": "soon"}, {"iat": True}, {"exp": float(time.time() + 600)}, {"access_version": True},
    {"permissions": [1]}, {"permissions": [None]}, {"permissions": [["contracts.view"]]}, {"permissions": "desk.x"},
    {"permissions": [{"k": "desk.x"}]}, {"sub": 123}, {"sub": ""}, {"grant_id": ""}, {"grant_id": ["g"]},
    {"jti": 5}, {"name": None},
])
def test_malformed_claims_are_always_refused_the_same_way(claims):
    with pytest.raises(PersonAuthError):
        _verifier(old_signer).verify(_forge(serialization.load_pem_private_key(OLD, None), claims=claims))


@pytest.mark.parametrize("missing", ["sub", "grant_id", "access_version", "permissions", "jti"])
def test_a_token_missing_a_claim_is_refused(missing):
    base = _claims(old_signer.token(**PERSON))
    del base[missing]
    token = jwt.encode(base, serialization.load_pem_private_key(OLD, None), algorithm="EdDSA",
                       headers={"kid": old_signer.kid, "typ": "person+jwt"})
    with pytest.raises(PersonAuthError):
        _verifier(old_signer).verify(token)


def test_a_wrong_key_another_algorithm_or_an_altered_token_is_refused():
    verifier = _verifier(old_signer)
    with pytest.raises(PersonAuthError, match="invalid"):  # signed by another key under a known key id
        verifier.verify(_forge(serialization.load_pem_private_key(OTHER, None)))
    with pytest.raises(PersonAuthError, match="not a person token"):  # HMAC with the public key as secret
        verifier.verify(_forge("a-made-up-shared-secret-of-enough-length", alg="HS256"))
    unsigned = jwt.encode(_claims(old_signer.token(**PERSON)), None, algorithm="none",
                          headers={"kid": old_signer.kid, "typ": "person+jwt"})
    with pytest.raises(PersonAuthError, match="not a person token"):
        verifier.verify(unsigned)
    head, body, sig = old_signer.token(**PERSON).split(".")
    claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    claims["permissions"] = ["contracts.view", "contracts.admin"]
    altered = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    with pytest.raises(PersonAuthError, match="invalid"):
        verifier.verify(f"{head}.{altered}.{sig}")
    for bad in (None, "", "not-a-token"):
        with pytest.raises(PersonAuthError):
            verifier.verify(bad)


def test_service_and_person_tokens_are_never_accepted_for_each_other():
    service_signer = ServiceSigner("hrflow", "hrflow-service-1", OLD)  # even with the very same key pair
    service_token = service_signer.token("support")
    with pytest.raises(PersonAuthError, match="not a person token"):
        _verifier(old_signer).verify(service_token)
    service_verifier = ServiceVerifier("support", {old_signer.kid: ("hrflow", OLD_PUB)},
                                       {"hrflow": {("GET", "/internal/v1/ping")}})
    with pytest.raises(ServiceAuthError, match="not a service identity"):
        service_verifier.verify(f"Bearer {old_signer.token(**PERSON)}", "GET", "/internal/v1/ping")


def test_both_keys_work_during_a_change():
    verifier = _verifier(new_signer, previous=[(old_signer.kid, OLD_PUB)])
    assert verifier.verify(old_signer.token(**PERSON)).grant_id == "g-123"
    assert verifier.verify(new_signer.token(**PERSON)).grant_id == "g-123"
    published = key_set(new_signer, [{"kid": old_signer.kid, "public_key_pem": OLD_PUB.decode()}])
    assert [k["kid"] for k in published["keys"]] == [new_signer.kid, old_signer.kid]
    assert all(set(k) == {"kty", "crv", "x", "kid", "alg", "use"} for k in published["keys"])  # public part only


def test_keys_are_cached_and_asked_again_at_most_once_a_minute():
    now = [1000.0]
    calls = []
    current = [old_signer]

    def fetch():
        calls.append(now[0])
        return key_set(current[0])

    verifier = PersonVerifier("support", fetch, clock=lambda: now[0])
    verifier.verify(old_signer.token(**PERSON))
    verifier.verify(old_signer.token(**PERSON))
    assert len(calls) == 1
    current[0] = new_signer  # HRFlow changed its key
    now[0] += 30
    with pytest.raises(PersonAuthError, match="unknown signing key"):
        verifier.verify(new_signer.token(**PERSON))
    assert len(calls) == 1  # too soon: no new request
    for _ in range(5):
        with pytest.raises(PersonAuthError):
            verifier.verify(_forge(serialization.load_pem_private_key(OTHER, None), headers={"kid": "made-up"}))
    assert len(calls) == 1
    now[0] += 31
    assert verifier.verify(new_signer.token(**PERSON)).public_id == PERSON["public_id"]
    assert len(calls) == 2


def test_known_keys_are_refreshed_after_five_minutes_and_a_withdrawn_key_stops_working():
    now = [0.0]
    calls = []
    published = [key_set(old_signer)]

    def fetch():
        calls.append(now[0])
        return published[0]

    verifier = PersonVerifier("support", fetch, clock=lambda: now[0])
    token = old_signer.token(**PERSON)
    verifier.verify(token)
    now[0] = 299
    verifier.verify(token)
    assert calls == [0.0]  # still fresh: no request
    published[0] = key_set(new_signer)  # HRFlow withdrew the old key
    now[0] = 300
    with pytest.raises(PersonAuthError, match="unknown signing key"):
        verifier.verify(token)
    assert calls == [0.0, 300]
    now[0] = 330  # within the minute: no new request, even for unknown or stale keys
    with pytest.raises(PersonAuthError):
        verifier.verify(token)
    assert verifier.verify(new_signer.token(**PERSON)).grant_id == "g-123"
    assert calls == [0.0, 300]


def test_stale_keys_still_work_while_hrflow_cannot_be_reached_and_retries_wait_a_minute():
    now = [0.0]
    calls = []

    def fetch():
        calls.append(now[0])
        if len(calls) > 1:
            raise OSError("HRFlow unavailable")
        return key_set(old_signer)

    verifier = PersonVerifier("support", fetch, clock=lambda: now[0])
    token = old_signer.token(**PERSON)
    verifier.verify(token)
    now[0] = 400
    verifier.verify(token)
    now[0] = 430
    verifier.verify(token)
    now[0] = 461
    verifier.verify(token)
    assert calls == [0.0, 400, 461]


def test_with_no_usable_key_no_token_is_accepted():
    def down():
        raise OSError("HRFlow unavailable")

    token = old_signer.token(**PERSON)
    for fetch in (down, lambda: {"keys": []}, lambda: {}, lambda: {"keys": [{"kty": "RSA", "kid": old_signer.kid},
                                                                            {"kty": "OKP", "crv": "Ed25519",
                                                                             "kid": old_signer.kid, "x": "!!"}]}):
        with pytest.raises(PersonAuthError, match="unknown signing key"):
            PersonVerifier("support", fetch).verify(token)


def test_a_failed_fetch_keeps_the_known_keys():
    now = [0.0]
    answers = [key_set(old_signer)]

    def fetch():
        if not answers:
            raise OSError("HRFlow unavailable")
        return answers.pop()

    verifier = PersonVerifier("support", fetch, clock=lambda: now[0])
    verifier.verify(old_signer.token(**PERSON))
    now[0] += 120
    with pytest.raises(PersonAuthError):
        verifier.verify(new_signer.token(**PERSON))
    assert verifier.verify(old_signer.token(**PERSON)).access_version == 3


def test_the_signer_refuses_bad_input():
    with pytest.raises(ValueError):
        old_signer.token(**dict(PERSON, grant_id=""))
    with pytest.raises(ValueError):
        old_signer.token(**PERSON, lifetime=3601)
    with pytest.raises(ValueError):
        PersonSigner("", OLD)


def test_the_http_key_source_sends_the_service_identity(monkeypatch):
    seen = {}

    class Answer:
        def raise_for_status(self):
            pass

        def json(self):
            return key_set(old_signer)

    def fake_get(url, headers, timeout):
        seen.update(url=url, headers=headers)
        return Answer()

    import httpx

    monkeypatch.setattr(httpx, "get", fake_get)
    fetch = person_auth.http_key_source("http://hrflow.test/internal/v1/sign-in/keys",
                                        headers=lambda: {"Authorization": "Bearer made-up"})
    assert PersonVerifier("support", fetch).verify(old_signer.token(**PERSON)).name == "Mona Example"
    assert seen == {"url": "http://hrflow.test/internal/v1/sign-in/keys", "headers": {"Authorization": "Bearer made-up"}}


def test_generate_writes_a_private_key_only_its_owner_can_read(tmp_path):
    import os
    import stat

    kid = person_auth.generate(str(tmp_path))
    mode = stat.S_IMODE(os.stat(tmp_path / "hrflow-person.key").st_mode)
    assert mode == 0o600
    entries = person_auth.load_public_keys(str(tmp_path / "hrflow-person.pub.json"))
    assert entries[0]["kid"] == kid == (tmp_path / "hrflow-person.kid").read_text()
    signer = PersonSigner(kid, (tmp_path / "hrflow-person.key").read_bytes())
    verifier = PersonVerifier("support", lambda: key_set(signer))
    assert verifier.verify(signer.token(**PERSON)).public_id == PERSON["public_id"]
