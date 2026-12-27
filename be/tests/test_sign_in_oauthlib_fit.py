"""SIGN-2c, first step: proves that oauthlib fits the planned sign-in code flow without a web framework.

Nothing here touches HRFlow's database or routes. The validator keeps codes in a dict and stands in for the real one
in platform_link/sign_in.py. What must hold:
- the code flow runs on oauthlib's own endpoints, given only a URL, method, body and headers;
- PKCE is required and only S256 is accepted (plain and missing are refused);
- a return address that is not configured is a fatal error, so the caller never redirects;
- Support proves itself with its verified service identity: there is no client secret;
- a hook runs after the PKCE check, so a code is used up only by a correct exchange;
- the token and the renewal credential come from our own generators.
Made-up data only.
"""
import base64
import hashlib
import json
import secrets
import time
from urllib.parse import parse_qs, urlencode, urlparse

import pytest
from oauthlib.oauth2 import BearerToken, RequestValidator
from oauthlib.oauth2.rfc6749 import errors
from oauthlib.oauth2.rfc6749.endpoints import AuthorizationEndpoint, TokenEndpoint
from oauthlib.oauth2.rfc6749.grant_types import AuthorizationCodeGrant
from oauthlib.oauth2.rfc6749.grant_types.authorization_code import code_challenge_method_s256

RETURN = "https://support.demo.localhost/api/session/callback"
AUTHORIZE = "https://hrflow.demo.localhost/api/auth/app/authorize"
TOKEN = "https://hrflow.demo.localhost/internal/v1/sign-in/token"


class Client:
    def __init__(self, client_id):
        self.client_id = client_id


class S256Only(AuthorizationCodeGrant):
    _code_challenge_methods = {"S256": code_challenge_method_s256}


class FakeValidator(RequestValidator):
    def __init__(self):
        self.codes, self.burned = {}, []

    def validate_client_id(self, client_id, request, *a, **k):
        return client_id == "support"

    def validate_redirect_uri(self, client_id, redirect_uri, request, *a, **k):
        return redirect_uri == RETURN

    def get_default_redirect_uri(self, client_id, request, *a, **k):
        return None

    def validate_response_type(self, client_id, response_type, client, request, *a, **k):
        return response_type == "code"

    def validate_scopes(self, client_id, scopes, client, request, *a, **k):
        return scopes == ["apps"]

    def get_default_scopes(self, client_id, request, *a, **k):
        return ["apps"]

    def is_pkce_required(self, client_id, request):
        return True

    def save_authorization_code(self, client_id, code, request, *a, **k):
        self.codes[hashlib.sha256(code["code"].encode()).hexdigest()] = {
            "challenge": request.code_challenge, "method": request.code_challenge_method,
            "return": request.redirect_uri, "expires": time.time() + 60, "used": False, "user": request.user}

    def client_authentication_required(self, request, *a, **k):
        return True

    def authenticate_client(self, request, *a, **k):
        if request.headers.get("X-Verified-Service") != "support":  # stands for the checked service identity
            return False
        request.client_id, request.client = "support", Client("support")
        return True

    def validate_grant_type(self, client_id, grant_type, client, request, *a, **k):
        return grant_type == "authorization_code"

    def validate_code(self, client_id, code, client, request, *a, **k):
        row = self.codes.get(hashlib.sha256(code.encode()).hexdigest())
        if not row or row["used"] or row["expires"] < time.time():
            return False
        request.row, request.user, request.scopes = row, row["user"], ["apps"]
        return True

    def get_code_challenge(self, code, request):
        return request.row["challenge"]

    def get_code_challenge_method(self, code, request):
        return request.row["method"]

    def confirm_redirect_uri(self, client_id, code, redirect_uri, client, request, *a, **k):
        return redirect_uri == request.row["return"]

    def save_bearer_token(self, token, request, *a, **k):
        pass

    def invalidate_authorization_code(self, client_id, code, request, *a, **k):
        pass


def _server():
    validator = FakeValidator()

    def burn(request):  # post_token: runs inside oauthlib's checks, after PKCE and the return address
        if request.row["used"]:
            raise errors.InvalidGrantError(request=request)
        request.row["used"] = True
        validator.burned.append(request.code)

    grant = S256Only(validator, post_token=[burn])
    bearer = BearerToken(validator, token_generator=lambda r: f"person-token-for-{r.user}", expires_in=3600,
                         refresh_token_generator=lambda r: "renewal-credential")
    authorize = AuthorizationEndpoint(default_response_type="code", default_token_type=bearer,
                                      response_types={"code": grant})
    token = TokenEndpoint(default_grant_type="authorization_code", default_token_type=bearer,
                          grant_types={"authorization_code": grant})
    return validator, authorize, token


def _pkce():
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def _query(challenge, **changes):
    q = {"response_type": "code", "client_id": "support", "redirect_uri": RETURN, "state": "made-up-state",
         "code_challenge": challenge, "code_challenge_method": "S256"}
    q.update(changes)
    return urlencode({k: v for k, v in q.items() if v is not None})


def _authorize(endpoint, query):
    uri = f"{AUTHORIZE}?{query}"
    scopes, _ = endpoint.validate_authorization_request(uri)
    headers, _, status = endpoint.create_authorization_response(uri, scopes=scopes, credentials={"user": "person-1"})
    return status, headers["Location"]


def _exchange(endpoint, code, verifier, service="support"):
    body = urlencode({"grant_type": "authorization_code", "code": code, "redirect_uri": RETURN,
                      "code_verifier": verifier})
    headers, body, status = endpoint.create_token_response(
        TOKEN, "POST", body, {"Content-Type": "application/x-www-form-urlencoded", "X-Verified-Service": service})
    return status, json.loads(body), headers


def test_the_code_flow_runs_on_oauthlib_with_our_generators_and_no_client_secret():
    validator, authorize, token = _server()
    verifier, challenge = _pkce()
    status, location = _authorize(authorize, _query(challenge))
    assert status == 302 and location.startswith(RETURN + "?")
    returned = parse_qs(urlparse(location).query)
    assert returned["state"] == ["made-up-state"] and set(returned) == {"code", "state"}
    code = returned["code"][0]
    assert code not in json.dumps(list(validator.codes))  # only the hash is kept

    status, body, headers = _exchange(token, code, verifier)
    assert status == 200
    assert body["access_token"] == "person-token-for-person-1" and body["refresh_token"] == "renewal-credential"
    assert body["token_type"] == "Bearer" and body["expires_in"] == 3600
    assert headers["Cache-Control"] == "no-store"
    assert validator.burned == [code]


@pytest.mark.parametrize("changes", [
    {"code_challenge": None, "code_challenge_method": None},
    {"code_challenge_method": "plain"},
    {"code_challenge_method": None},
])
def test_pkce_is_required_and_s256_only(changes):
    _, authorize, _ = _server()
    with pytest.raises(errors.OAuth2Error) as refused:
        _authorize(authorize, _query(_pkce()[1], **changes))
    assert not isinstance(refused.value, errors.FatalClientError)  # returned to Support with an error, no code
    assert "code=" not in refused.value.in_uri(RETURN)


@pytest.mark.parametrize("changes", [
    {"redirect_uri": "https://evil.example/callback"},
    {"redirect_uri": RETURN + "/"},
    {"redirect_uri": None},
    {"client_id": "reports"},
])
def test_an_unknown_return_address_or_service_is_fatal_so_nothing_redirects(changes):
    _, authorize, _ = _server()
    with pytest.raises(errors.FatalClientError):
        _authorize(authorize, _query(_pkce()[1], **changes))


def test_the_exchange_needs_the_service_identity_and_the_right_verifier_and_works_once():
    validator, authorize, token = _server()
    verifier, challenge = _pkce()
    code = parse_qs(urlparse(_authorize(authorize, _query(challenge))[1]).query)["code"][0]

    status, body, _ = _exchange(token, code, verifier, service="someone-else")
    assert status == 401 and body["error"] == "invalid_client"
    status, body, _ = _exchange(token, code, _pkce()[0])
    assert status == 400 and body["error"] == "invalid_grant"
    assert validator.burned == []  # a wrong verifier does not use the code up
    assert _exchange(token, code, verifier)[0] == 200
    status, body, _ = _exchange(token, code, verifier)
    assert status == 400 and body["error"] == "invalid_grant"
    assert code not in json.dumps(body) and verifier not in json.dumps(body)
