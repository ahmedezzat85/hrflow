"""Sign-in codes for company services (SIGN-2c). Imported only when the link is on.

The standard OAuth 2 code flow with `state` and PKCE, run by oauthlib's own endpoints:
  GET  /api/auth/app/authorize      browser: checks the HRFlow session and app permissions, then returns the browser
                                    to the service with a one-time code (or with an error and no code)
  POST /internal/v1/sign-in/token   the service's backend: exchanges the code for a person token and a renewal
                                    credential (mounted by link.build_router)
  POST /internal/v1/sign-in/renew   the service's backend: a new person token for a renewal credential (SIGN-3b)

Rules:
- A code lives 60 seconds and works once. Only its SHA-256 is stored, as is the renewal credential's.
- The return address must match one in PLATFORM_SUPPORT_RETURN_URLS exactly. An unknown one shows an error page in
  HRFlow and never redirects.
- PKCE is required, S256 only.
- A signed-out person signs in with Google first; the checked request waits in the signed sign-in cookie and is
  checked again here afterwards (SIGN-2d, routers/auth.py).
- The service proves itself with its service identity (checked by link.build_router); there is no client secret.
- Permissions, the person and the HRFlow session are read again at the exchange, with the person's row locked, so a
  change of access at the same moment is either seen here or sends its message to the service (access_changed.py).
- The code is used up by one atomic update after the PKCE check, so two exchanges at the same moment give one token.
  A code used again is refused and the grant it made is ended.

Renewal (OAuth 2 refresh grant, SIGN-3b): the grant, the HRFlow session, its 30-day end and Google are checked by
auth.confirm_session, exactly as for HRFlow's own renewal; then the person and the permissions are read again.
The renewal credential is not replaced, so a lost reply signs no one out; it works only with the service identity.
Answers: a new token; `invalid_grant` (400) when the session ended; `access_denied` (403) when no app permission is
left; `temporarily_unavailable` (503) when the session cannot be confirmed now. The service may send
`last_action_at` (Unix seconds): the latest is kept on the HRFlow session, a time in the future is ignored.

Codes, verifiers, tokens and renewal credentials are never logged or returned in an error.
"""
import hashlib
import logging
import re
import secrets
import uuid
from datetime import datetime, timedelta
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from oauthlib.oauth2 import BearerToken, RequestValidator
from oauthlib.oauth2.rfc6749 import errors
from oauthlib.oauth2.rfc6749.endpoints import AuthorizationEndpoint, TokenEndpoint
from oauthlib.oauth2.rfc6749.grant_types import AuthorizationCodeGrant, RefreshTokenGrant
from oauthlib.oauth2.rfc6749.grant_types.authorization_code import code_challenge_method_s256
from platform_kit.person_auth import LIFETIME, PersonSigner, app_permissions
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from config import Config
from db import get_db
from models_db import AuthSessionDB, UserDB
from platform_link.models import AppGrant, AppSignInCode
from platform_link.person_tokens import person_token

log = logging.getLogger("hrflow.platform_link.sign_in")
# oauthlib's debug lines show codes and requests in full. They are never wanted, even with LOG_LEVEL=DEBUG.
logging.getLogger("oauthlib").setLevel(logging.WARNING)

AUTHORIZE_PATH = "/api/auth/app/authorize"
TOKEN_PATH = "/internal/v1/sign-in/token"
RENEW_PATH = "/internal/v1/sign-in/renew"
# oauthlib reads only the query or body of these addresses. TLS ends at the front door, so the address the app sees
# is plain HTTP; a fixed https base keeps oauthlib's transport check without trusting forwarded headers.
_BASE = "https://hrflow"
CODE_SECONDS = 60
SCOPE = "apps"
_CHALLENGE = re.compile(r"^[A-Za-z0-9_-]{43}$")  # base64url of a SHA-256, without padding
# Old codes are deleted a day after they expire, unless they made a grant that may still be live: a second use of
# such a code must still end that grant. Those stay until the grant or its HRFlow session has ended.
_KEEP_USED_CODES = timedelta(days=1)
# A grant that can no longer be renewed (it or its HRFlow session ended) is deleted after this long.
_KEEP_ENDED_GRANTS = timedelta(days=30)


def return_addresses() -> dict[str, frozenset[str]]:
    """The services that may sign in, with their exact return addresses. Without one, a service cannot sign in."""
    support = frozenset(u.strip() for u in Config.PLATFORM_SUPPORT_RETURN_URLS.split(",") if u.strip())
    return {"support": support} if support else {}


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def _now() -> datetime:
    return datetime.utcnow()


class _Service:
    def __init__(self, client_id: str):
        self.client_id = client_id


class _S256Only(AuthorizationCodeGrant):
    _code_challenge_methods = {"S256": code_challenge_method_s256}


class _NoAppPermission(errors.AccessDeniedError):
    status_code = 403


class _Unavailable(errors.TemporarilyUnavailableError):
    status_code = 503


class SignInValidator(RequestValidator):
    """oauthlib's questions, answered from HRFlow's database. One per request. `caller_service` is the service
    identity already checked for the token request; it is the only way a service authenticates."""

    def __init__(self, db: Session, signer: PersonSigner | None = None, caller_service: str | None = None,
                 grant_type: str = "authorization_code"):
        self.db, self.signer, self.caller_service, self.grant_type = db, signer, caller_service, grant_type
        self.services = return_addresses()

    # ---- authorize ----------------------------------------------------------------------------------------------
    def validate_client_id(self, client_id, request, *args, **kwargs):
        return client_id in self.services

    def validate_redirect_uri(self, client_id, redirect_uri, request, *args, **kwargs):
        return redirect_uri in self.services.get(client_id, ())

    def get_default_redirect_uri(self, client_id, request, *args, **kwargs):
        return None  # the return address is always given and matched exactly

    def validate_response_type(self, client_id, response_type, client, request, *args, **kwargs):
        return response_type == "code"

    def validate_scopes(self, client_id, scopes, client, request, *args, **kwargs):
        return list(scopes) == [SCOPE]

    def get_default_scopes(self, client_id, request, *args, **kwargs):
        return [SCOPE]

    def is_pkce_required(self, client_id, request):
        return True

    def save_authorization_code(self, client_id, code, request, *args, **kwargs):
        now = _now()
        self._clean_up(now)
        self.db.add(AppSignInCode(
            code_hash=_hash(code["code"]), service=client_id, user_id=request.user.id,
            auth_session_id=request.auth_session_id, redirect_uri=request.redirect_uri,
            code_challenge=request.code_challenge, code_challenge_method=request.code_challenge_method,
            created_at=now, expires_at=now + timedelta(seconds=CODE_SECONDS)))

    def _clean_up(self, now: datetime) -> None:
        old = now - _KEEP_ENDED_GRANTS
        over = select(AuthSessionDB.id).where((AuthSessionDB.revoked_at < old) | (AuthSessionDB.absolute_expires_at < old))
        self.db.execute(AppGrant.__table__.delete().where(
            (AppGrant.ended_at < old) | AppGrant.auth_session_id.in_(over)))
        ended_grants = (select(AppGrant.id).join(AuthSessionDB, AuthSessionDB.id == AppGrant.auth_session_id)
                        .where((AppGrant.ended_at.isnot(None)) | (AuthSessionDB.revoked_at.isnot(None))
                               | (AuthSessionDB.absolute_expires_at <= now)))
        self.db.execute(AppSignInCode.__table__.delete().where(
            AppSignInCode.expires_at < now - _KEEP_USED_CODES,
            AppSignInCode.grant_id.is_(None) | AppSignInCode.grant_id.in_(ended_grants)
            | AppSignInCode.grant_id.not_in(select(AppGrant.id))))

    # ---- token --------------------------------------------------------------------------------------------------
    def client_authentication_required(self, request, *args, **kwargs):
        return True

    def authenticate_client(self, request, *args, **kwargs):
        service = self.caller_service
        if not service or service not in self.services:
            return False
        if request.client_id not in (None, service):
            return False
        request.client_id, request.client = service, _Service(service)
        return True

    def authenticate_client_id(self, client_id, request, *args, **kwargs):
        return False  # never without the service identity

    def validate_grant_type(self, client_id, grant_type, client, request, *args, **kwargs):
        return grant_type == self.grant_type

    def validate_code(self, client_id, code, client, request, *args, **kwargs):
        row = self.db.execute(select(AppSignInCode).where(AppSignInCode.code_hash == _hash(code))).scalar_one_or_none()
        if row is None or row.service != client_id:
            log.warning("sign-in code refused: unknown")
            return False
        if row.used_at is not None:
            self._end_grant(row.id, "used again")
            return False
        if row.expires_at <= _now():
            log.info("sign-in code refused: expired")
            return False
        request.sign_in_code, request.user, request.scopes = row, row.user_id, [SCOPE]
        return True

    def get_code_challenge(self, code, request):
        return request.sign_in_code.code_challenge

    def get_code_challenge_method(self, code, request):
        return request.sign_in_code.code_challenge_method

    def confirm_redirect_uri(self, client_id, code, redirect_uri, client, request, *args, **kwargs):
        return redirect_uri == request.sign_in_code.redirect_uri

    def use_code(self, request):
        """Runs inside oauthlib's checks, after PKCE and the return address: uses the code up with one atomic update,
        then reads the person, the HRFlow session and the permissions again and makes the grant. The person's row is
        locked first and until the commit, as in access_changed.note_many."""
        code = request.sign_in_code
        user = self.db.get(UserDB, code.user_id, populate_existing=True, with_for_update={"key_share": True})
        now = _now()
        used = self.db.execute(update(AppSignInCode).where(AppSignInCode.id == code.id, AppSignInCode.used_at.is_(None),
                                                           AppSignInCode.expires_at > now)
                               .values(used_at=now).execution_options(synchronize_session=False))
        if used.rowcount != 1:
            used_at = self.db.execute(select(AppSignInCode.used_at).where(AppSignInCode.id == code.id)).scalar()
            if used_at is not None:
                self._end_grant(code.id, "used twice at once")
            else:
                log.info("sign-in code refused: expired before use")
            raise errors.InvalidGrantError(request=request)
        session = self.db.get(AuthSessionDB, code.auth_session_id, populate_existing=True)
        if user is None or user.archived_at is not None:
            log.info("sign-in code refused: person archived or removed")
            raise errors.InvalidGrantError(request=request)
        if session is None or session.revoked_at is not None or session.absolute_expires_at <= now:
            log.info("sign-in code refused: HRFlow session ended")
            raise errors.InvalidGrantError(request=request)
        from core.permissions import get_user_permissions

        if not app_permissions(get_user_permissions(user.id, self.db)):
            log.info("sign-in code refused: no app permission left")
            raise errors.InvalidGrantError(request=request)
        renewal = secrets.token_urlsafe(32)
        grant = AppGrant(id=str(uuid.uuid4()), user_id=user.id, auth_session_id=session.id, service=code.service,
                         renewal_hash=_hash(renewal), created_at=now)
        self.db.add(grant)
        self.db.execute(update(AppSignInCode).where(AppSignInCode.id == code.id).values(grant_id=grant.id)
                        .execution_options(synchronize_session=False))
        request.person, request.grant_id, request.renewal_credential = user, grant.id, renewal

    def _end_grant(self, code_id: int, why: str) -> None:
        grant_id = self.db.execute(select(AppSignInCode.grant_id).where(AppSignInCode.id == code_id)).scalar()
        if grant_id:
            self.db.execute(update(AppGrant).where(AppGrant.id == grant_id, AppGrant.ended_at.is_(None))
                            .values(ended_at=_now()).execution_options(synchronize_session=False))
        log.warning("sign-in code refused: %s; its grant ended", why)

    # ---- renewal ------------------------------------------------------------------------------------------------
    def validate_refresh_token(self, refresh_token, client, request, *args, **kwargs):
        grant = self.db.execute(select(AppGrant).where(AppGrant.renewal_hash == _hash(refresh_token))).scalar_one_or_none()
        if grant is None or grant.service != client.client_id:
            log.warning("renewal refused: unknown credential")
            return False
        if grant.ended_at is not None:
            log.info("renewal refused: grant ended")
            return False
        request.app_grant, request.user, request.grant_id = grant, grant.user_id, grant.id
        return True

    def get_original_scopes(self, refresh_token, request, *args, **kwargs):
        return [SCOPE]

    def rotate_refresh_token(self, request):
        return False  # a lost reply must not sign anyone out

    def renew(self, request):
        """Runs after the credential is checked: the HRFlow session and Google (as for HRFlow's own renewal), then
        the person and the permissions. Ends the grant when the session or the app permissions are gone."""
        from auth import _renew_lock, confirm_session
        from core.permissions import get_user_permissions

        grant = request.app_grant
        session = self.db.get(AuthSessionDB, grant.auth_session_id)
        user = self.db.get(UserDB, grant.user_id)
        if session is None or user is None or user.archived_at is not None:
            self._end(grant, "session or person gone")
            raise errors.InvalidGrantError(request=request)
        lock = _renew_lock(session.id)
        if not lock.acquire(timeout=15):
            log.warning("renewal not possible now: session busy")
            raise _Unavailable(request=request)
        try:
            confirm_session(self.db, session, user.id, required=True)
        except HTTPException as refused:
            if refused.status_code == 503:
                log.warning("renewal not possible now: Google unreachable")
                raise _Unavailable(request=request)
            self._end(grant, "HRFlow session ended")
            raise errors.InvalidGrantError(request=request)
        finally:
            lock.release()
        if not app_permissions(get_user_permissions(user.id, self.db)):
            self._end(grant, "no app permission left")
            raise _NoAppPermission(request=request)
        self._note_last_action(session, request)
        request.person = user

    def _note_last_action(self, session, request) -> None:
        raw = getattr(request, "last_action_at", None)
        try:
            at = datetime.utcfromtimestamp(int(raw)) if raw and len(raw) <= 12 else None
        except (ValueError, OverflowError, OSError):
            at = None
        if at is None or at > _now():
            return  # missing, not a time or in the future: ignored
        # One conditional update, so a late report never replaces a newer time sent at the same moment.
        self.db.execute(update(AuthSessionDB).where(AuthSessionDB.id == session.id,
                                                    (AuthSessionDB.last_action_at.is_(None))
                                                    | (AuthSessionDB.last_action_at < at))
                        .values(last_action_at=at).execution_options(synchronize_session=False))

    def _end(self, grant: AppGrant, why: str) -> None:
        if grant.ended_at is None:
            grant.ended_at = _now()
        log.info("renewal refused: %s; grant ended", why)

    def save_bearer_token(self, token, request, *args, **kwargs):
        pass  # the grant was stored by use_code; the token itself is never kept

    def invalidate_authorization_code(self, client_id, code, request, *args, **kwargs):
        pass  # already used up by use_code


def _check_challenge(request):
    if request.code_challenge is not None and not _CHALLENGE.match(request.code_challenge):
        raise errors.InvalidRequestError(description="Invalid code_challenge.", request=request)
    return {}


def endpoints(validator: SignInValidator) -> tuple[AuthorizationEndpoint, TokenEndpoint]:
    grant = _S256Only(validator, post_auth=[_check_challenge], post_token=[validator.use_code])

    def token_for(request) -> str:
        return person_token(validator.db, validator.signer, request.person, grant_id=request.grant_id,
                            audience=request.client_id)

    bearer = BearerToken(validator, token_generator=token_for, expires_in=LIFETIME,
                         refresh_token_generator=lambda request: request.renewal_credential)
    return (AuthorizationEndpoint(default_response_type="code", default_token_type=bearer,
                                  response_types={"code": grant}),
            TokenEndpoint(default_grant_type="authorization_code", default_token_type=bearer,
                          grant_types={"authorization_code": grant}))


def renewal_endpoint(validator: SignInValidator) -> TokenEndpoint:
    grant = RefreshTokenGrant(validator, post_token=[validator.renew])

    def token_for(request) -> str:
        return person_token(validator.db, validator.signer, request.person, grant_id=request.grant_id,
                            audience=request.client_id)

    bearer = BearerToken(validator, token_generator=token_for, expires_in=LIFETIME)
    return TokenEndpoint(default_grant_type="refresh_token", default_token_type=bearer,
                         grant_types={"refresh_token": grant})


def renew(db: Session, signer: PersonSigner, caller_service: str, body: str) -> tuple[int, dict, str]:
    """The renewal request of a service whose identity is already checked. Returns (status, headers, JSON body) and
    commits what it did: the last action, or the ending of a grant."""
    validator = SignInValidator(db, signer, caller_service, grant_type="refresh_token")
    headers, response, status = renewal_endpoint(validator).create_token_response(
        _BASE + RENEW_PATH, "POST", body, {"Content-Type": "application/x-www-form-urlencoded"})
    db.commit()
    if status == 200:
        log.info("person token renewed for %s", caller_service)
    return status, headers, response


def exchange(db: Session, signer: PersonSigner, caller_service: str, body: str) -> tuple[int, dict, str]:
    """The token request of a service whose identity is already checked. Returns (status, headers, JSON body) and
    commits what it did: a grant, or the ending of one when a code is used again."""
    validator = SignInValidator(db, signer, caller_service)
    _, token_endpoint = endpoints(validator)
    headers, response, status = token_endpoint.create_token_response(
        _BASE + TOKEN_PATH, "POST", body, {"Content-Type": "application/x-www-form-urlencoded"})
    db.commit()
    if status == 200:
        log.info("sign-in code exchanged for %s", caller_service)
    return status, headers, response


# ---- the browser's step -----------------------------------------------------------------------------------------

_NOT_VALID = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Sign-in link not valid</title></head>
<body><h1>This sign-in link is not valid</h1><p>Close this tab and open the app again from HRFlow.</p></body></html>"""


def _no_store(response):
    response.headers["Cache-Control"] = "no-store"
    return response


def _signed_in(request: Request, db: Session):
    """The HRFlow session behind the cookie, checked (and renewed when due) as for HRFlow's own pages. Returns
    (user row, session id, access context), or None when there is no valid session. API tokens do not count. Raises 503 when the
    session cannot be confirmed with Google."""
    from auth import decode_session_token, get_current_user

    cookie = request.cookies.get(Config.SESSION_COOKIE_NAME)
    if not cookie or request.headers.get("authorization"):
        return None
    try:
        current = get_current_user(request, db)
    except HTTPException as refused:
        if refused.status_code == 503:
            raise
        return None
    payload = decode_session_token(cookie)
    user = db.get(UserDB, current["user_id"])
    if not payload or user is None or user.archived_at is not None:
        return None
    return user, payload["sid"], request.state.access_context


def build_authorize_router() -> APIRouter:
    router = APIRouter(include_in_schema=False)

    @router.get(AUTHORIZE_PATH)
    def authorize(request: Request, db: Session = Depends(get_db)):
        query = urlencode(list(request.query_params.multi_items()))
        uri = f"{_BASE}{AUTHORIZE_PATH}?{query}"
        authorize_endpoint, _ = endpoints(SignInValidator(db))
        try:
            scopes, info = authorize_endpoint.validate_authorization_request(uri)
        except errors.FatalClientError as refused:
            log.warning("app sign-in refused: %s (unknown service or return address)", refused.error)
            return _no_store(HTMLResponse(_NOT_VALID, status_code=400))
        except errors.OAuth2Error as refused:
            log.info("app sign-in refused: %s", refused.error)
            return _no_store(RedirectResponse(refused.in_uri(refused.redirect_uri), status_code=302))

        oauth_request = info["request"]
        try:
            signed_in = _signed_in(request, db)
        except HTTPException:
            unavailable = errors.TemporarilyUnavailableError(request=oauth_request)
            return _no_store(RedirectResponse(unavailable.in_uri(oauth_request.redirect_uri), status_code=302))
        if signed_in is None:
            # SIGN-2d: sign in with Google first; the checked request waits in the signed sign-in cookie.
            from routers.auth import start_google_for_waiting_sign_in

            log.info("app sign-in: not signed in to HRFlow; Google first")
            waiting = {"response_type": "code", "client_id": oauth_request.client_id,
                       "redirect_uri": oauth_request.redirect_uri, "scope": " ".join(scopes),
                       "state": oauth_request.state, "code_challenge": oauth_request.code_challenge,
                       "code_challenge_method": oauth_request.code_challenge_method}
            return _no_store(start_google_for_waiting_sign_in(request, waiting))
        user, session_id, access = signed_in
        if not app_permissions(access.permissions):
            log.info("app sign-in: no app permission; no code")
            denied = errors.AccessDeniedError(request=oauth_request)
            return _no_store(RedirectResponse(denied.in_uri(oauth_request.redirect_uri), status_code=302))

        headers, _, status = authorize_endpoint.create_authorization_response(
            uri, scopes=scopes, credentials={"user": user, "auth_session_id": session_id})
        db.commit()
        log.info("app sign-in: code given to %s", oauth_request.client_id)
        return _no_store(RedirectResponse(headers["Location"], status_code=status))

    return router
