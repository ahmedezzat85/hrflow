"""Sign-in, session and permission check for the Support service (SIGN-3a).

The browser is sent to HRFlow with a random `state` and a PKCE challenge, comes back with a one-time code, and this
backend exchanges the code at HRFlow's /internal/v1/sign-in/token with its own service identity (MSG-2). The person
token is checked and not kept. The browser gets only a random session id in `__Host-support_session`; the database
keeps its hash and the renewal credential, encrypted. A short second cookie ties the sign-in to the browser that
started it.

Every route needs a permission, unless it is on the short public lists below; `unguarded_routes` finds any route on
neither, and a test fails on it.

Renewal (SIGN-3b): on a request, when the token has under 5 minutes left (or has run out) or the session is marked
"must renew", this backend asks HRFlow's /internal/v1/sign-in/renew for a new token with the kept renewal credential.
One request renews and the others in this process wait and share its outcome, also "unavailable". Between
processes a row lock lets one renew and the others then use its new token; each process learns "unavailable" for
itself. The next request after a failed renewal tries again.

| HRFlow answers         | Support does                                                                      |
|------------------------|-----------------------------------------------------------------------------------|
| a new token            | continues with the new permissions                                                |
| session ended          | ends its session: 401 "signed out"                                                |
| no app permission left | ends its session: 403 "no access"                                                 |
| unavailable            | continues until the token expires, then 503 "sign-in unavailable"; session kept |
|                        | (503 at once for a session marked "must renew")                                 |

Access removal (SIGN-4a): HRFlow's `access.changed` message ends every session of a person who is no longer active,
and marks the others "must renew", so their next request asks HRFlow first. A marked session is refused with 503
while HRFlow cannot answer. The message is only a signal; the truth comes from the renewal, so a late, repeated or
lost message does no harm.

A new session (the callback) takes the lock that `access.changed` holds while it is applied, and compares its token
with the last change applied: a token older than that change is marked "must renew" at once, so access removed while
the person was signing in is not missed. Signing in again ends the session this browser had, a sign-in that fails
after the exchange ends its grant at HRFlow, and sessions over for long are deleted.

Last action: a request is a real action unless the screen sends `X-Background-Refresh: 1`. Its time is saved at most
once a minute and sent with each renewal, for HRFlow's idle limit.
"""
import base64
import dataclasses
import datetime as dt
import hashlib
import hmac
import json
import logging
import re
import secrets
import threading
import time
import uuid
from collections.abc import Callable
from typing import Literal
from urllib.parse import urlencode

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from platform_kit import context
from platform_kit.messages import lock_record_version
from platform_kit.person_auth import PersonAuthError, PersonVerifier, http_key_source, known_areas
from platform_kit.service_auth import ServiceSigner

from app.service import audit
from app.service.internal import service_caller
from app.service.models import AppSession, RecordVersion

log = logging.getLogger("support.sign_in")

SERVICE = "support"
SESSION_COOKIE = "__Host-support_session"
SIGN_IN_COOKIE = "__Host-support_sign_in"
SIGN_IN_LIFETIME = 600  # seconds the person has to finish signing in at HRFlow
DEFAULT_PAGE = "/contracts"
AUTHORIZE_PATH = "/api/auth/app/authorize"
TOKEN_PATH = "/internal/v1/sign-in/token"
KEYS_PATH = "/internal/v1/sign-in/keys"
RENEW_PATH = "/internal/v1/sign-in/renew"
END_PATH = "/internal/v1/sign-in/end"
RENEW_BEFORE = dt.timedelta(minutes=5)  # renew when the token has less than this left
ACTION_EVERY = dt.timedelta(minutes=1)  # the last action is saved at most this often
KEEP_OVER = dt.timedelta(days=30)  # a session that ended, or whose token ran out, this long ago is deleted
CLEAN_UP_AT_ONCE = 50  # at most this many per sign-in
BACKGROUND_HEADER = "X-Background-Refresh"  # "1" on requests that are not a person's action

# Routes that need no permission. Keep these lists short; everything else needs require_permission/require_app.
PUBLIC_ROUTES = {
    ("GET", "/api/health"),
    ("GET", "/api/health/ready"),
    ("GET", "/api/session/start"),
    ("GET", "/api/session/callback"),
}
# The built Contracts and Support Desk pages (SIGN-6a, app/pages.py): static files with no data in them. The screen
# then asks /api/session and starts the sign-in on 401.
PAGE_ROUTES = {
    ("GET", "/contracts"),
    ("GET", "/contracts/{path:path}"),
    ("GET", "/desk"),
    ("GET", "/desk/{path:path}"),
}
# Mounted static folders: the built scripts and styles of those pages.
PUBLIC_MOUNTS = {"/assets"}
# Routes that need a session but no particular permission.
SIGNED_IN_ROUTES = {
    ("GET", "/api/session"),
}
# Sign-out (SIGN-4b): needs the browser's session id but no renewal, so a person can sign out while HRFlow is down.
SIGN_OUT_ROUTES = {
    ("POST", "/api/session/end"),
    ("POST", "/api/session/end-everywhere"),
}

# A wanted page: a plain path under /contracts or /desk, with an optional simple query. No other host, no "//",
# no backslash, no dot segments, no encoded characters in the path.
_WANTED = re.compile(r"^/(contracts|desk)(/[A-Za-z0-9_~\-][A-Za-z0-9._~\-]*)*/?(\?[A-Za-z0-9._~\-=&%+]*)?$")


def wanted_page(value: str | None) -> str:
    """The page to open after sign-in. Anything that is not a path under /contracts or /desk becomes the default."""
    if not value or len(value) > 500 or not _WANTED.match(value):
        return DEFAULT_PAGE
    if any(segment in (".", "..") for segment in value.split("?", 1)[0].split("/")):
        return DEFAULT_PAGE
    return value


def session_hash(session_id: str) -> str:
    return hashlib.sha256(session_id.encode()).hexdigest()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class Crypto:
    """Encrypts the renewal credential and the sign-in cookie. Each use gets its own key, derived from one secret."""

    def __init__(self, secret: bytes, clock: Callable[[], float] = time.time):
        self.clock = clock
        if len(secret) < 32:
            raise ValueError("the session key must hold at least 32 bytes")
        self._cookie = Fernet(self._derive(secret, b"support sign-in cookie"))
        self._credential = Fernet(self._derive(secret, b"support renewal credential"))

    @staticmethod
    def _derive(secret: bytes, purpose: bytes) -> bytes:
        key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=purpose).derive(secret)
        return base64.urlsafe_b64encode(key)

    @classmethod
    def from_file(cls, path: str) -> "Crypto":
        with open(path, "rb") as f:
            return cls(f.read().strip())

    def seal_cookie(self, data: dict) -> str:
        return self._cookie.encrypt(json.dumps(data, separators=(",", ":")).encode()).decode()

    def open_cookie(self, value: str | None, max_age: int = SIGN_IN_LIFETIME) -> dict | None:
        if not value:
            return None
        try:
            data = json.loads(self._cookie.decrypt_at_time(value.encode(), max_age, int(self.clock())))
        except (InvalidToken, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def seal_credential(self, credential: str) -> str:
        return self._credential.encrypt(credential.encode()).decode()

    def open_credential(self, sealed: str) -> str:
        return self._credential.decrypt(sealed.encode()).decode()


class SignInFailed(Exception):
    """`kind` is "refused" (the code or the person was refused), "no_access" (no app permission left, at renewal) or
    "unavailable" (HRFlow could not answer)."""

    def __init__(self, kind: str, reason: str):
        super().__init__(reason)
        self.kind, self.reason = kind, reason


class HRFlowSignIn:
    """Calls HRFlow's sign-in endpoints with this service's identity."""

    def __init__(self, internal_url: str, signer: ServiceSigner, client=None, timeout: float = 10.0):
        import httpx

        self.base = internal_url.rstrip("/")
        self.signer = signer
        self.client = client or httpx.Client(timeout=timeout)

    def keys(self) -> dict:
        r = self.client.get(f"{self.base}{KEYS_PATH}", headers=self.signer.headers("hrflow"))
        r.raise_for_status()
        return r.json()

    def exchange(self, code: str, code_verifier: str, redirect_uri: str) -> dict:
        import httpx

        form = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
                "code_verifier": code_verifier, "client_id": SERVICE}
        try:
            r = self.client.post(f"{self.base}{TOKEN_PATH}", data=form, headers=self.signer.headers("hrflow"))
        except httpx.HTTPError as exc:
            raise SignInFailed("unavailable", type(exc).__name__)
        if r.status_code == 200:
            try:
                body = r.json()
            except ValueError:
                raise SignInFailed("unavailable", "HRFlow answered with something other than JSON")
            if not isinstance(body, dict) or not all(isinstance(body.get(k), str) and body[k].strip()
                                                     for k in ("access_token", "refresh_token")):
                raise SignInFailed("unavailable", "HRFlow's answer lacks the token or the renewal credential")
            return body
        if r.status_code == 400:
            raise SignInFailed("refused", "HRFlow refused the code")
        if r.status_code in (401, 403, 404, 405):
            log.warning("HRFlow refused this service's identity (HTTP %s): check the keys, the address and that the "
                        "link is on there", r.status_code, extra={"event": "sign_in_setup_problem"})
        raise SignInFailed("unavailable", f"HTTP {r.status_code}")


    def renew(self, credential: str, last_action_at: dt.datetime, person_id: str) -> dict:
        """A new token for the renewal credential. The credential stays the same; HRFlow does not replace it."""
        import httpx

        form = {"grant_type": "refresh_token", "refresh_token": credential, "client_id": SERVICE,
                "last_action_at": str(int(last_action_at.timestamp()))}
        try:
            r = self.client.post(f"{self.base}{RENEW_PATH}", data=form,
                                 headers=self.signer.headers("hrflow", person_id))
        except httpx.HTTPError as exc:
            raise SignInFailed("unavailable", type(exc).__name__)
        try:
            body = r.json()
        except ValueError:
            body = None
        if r.status_code == 200:
            if not isinstance(body, dict) or not isinstance(body.get("access_token"), str) or not body["access_token"]:
                raise SignInFailed("unavailable", "HRFlow's answer lacks the token")
            return body
        error = body.get("error") if isinstance(body, dict) else None
        if r.status_code == 400 and error == "invalid_grant":
            raise SignInFailed("refused", "HRFlow: the session ended")
        if r.status_code == 403 and error == "access_denied":
            raise SignInFailed("no_access", "HRFlow: no app permission left")
        if r.status_code in (401, 403, 404, 405):
            log.warning("HRFlow refused this service's identity (HTTP %s): check the keys, the address and that the "
                        "link is on there", r.status_code, extra={"event": "sign_in_setup_problem"})
        raise SignInFailed("unavailable", f"HTTP {r.status_code}")

    def end(self, credential: str, person_id: str | None, everywhere: bool = False) -> None:
        """Tells HRFlow this session ended: HRFlow ends its grant, or with `everywhere` every session of the person.
        Raises SignInFailed: "refused" when HRFlow no longer knows the grant, "unavailable" when it did not answer."""
        import httpx

        form = {"token": credential, **({"everywhere": "1"} if everywhere else {})}
        try:
            r = self.client.post(f"{self.base}{END_PATH}", data=form, headers=self.signer.headers("hrflow", person_id))
        except httpx.HTTPError as exc:
            raise SignInFailed("unavailable", type(exc).__name__)
        if r.status_code == 200:
            return
        try:
            error = r.json().get("error")
        except (ValueError, AttributeError):
            error = None
        if r.status_code == 400 and error == "invalid_grant":
            raise SignInFailed("refused", "HRFlow: the grant had ended")
        if r.status_code in (401, 403, 404, 405):
            log.warning("HRFlow refused this service's identity (HTTP %s): check the keys, the address and that the "
                        "link is on there", r.status_code, extra={"event": "sign_in_setup_problem"})
        raise SignInFailed("unavailable", f"HTTP {r.status_code}")


@dataclasses.dataclass(frozen=True)
class SignIn:
    """What sign-in needs. Without it (settings missing), sign-in answers 503 and every protected route 401."""

    hrflow_public_url: str
    return_url: str
    crypto: Crypto
    hrflow: HRFlowSignIn
    verifier: PersonVerifier
    clock: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.timezone.utc)


def build_sign_in(settings) -> SignIn | None:
    needed = (settings.hrflow_public_url, settings.sign_in_return_url, settings.session_key_file,
              settings.hrflow_internal_url, settings.signing_key_file, settings.signing_key_id)
    if not all(needed):
        log.warning("sign-in is not set up: SUPPORT_HRFLOW_PUBLIC_URL, SUPPORT_SIGN_IN_RETURN_URL, "
                    "SUPPORT_SESSION_KEY_FILE, SUPPORT_HRFLOW_INTERNAL_URL and the signing key are needed",
                    extra={"event": "sign_in_not_set_up"})
        return None
    with open(settings.signing_key_file, "rb") as f:
        signer = ServiceSigner(SERVICE, settings.signing_key_id, f.read())
    hrflow = HRFlowSignIn(settings.hrflow_internal_url, signer)
    verifier = PersonVerifier(SERVICE, http_key_source(f"{hrflow.base}{KEYS_PATH}", lambda: signer.headers("hrflow")))
    return SignIn(settings.hrflow_public_url.rstrip("/"), settings.sign_in_return_url,
                  Crypto.from_file(settings.session_key_file), hrflow, verifier)


# ---- the signed-in person -------------------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class SignedIn:
    session_id: str  # the row id, never the browser's session id
    person_id: str
    name: str
    permissions: frozenset[str]
    grant_id: str
    hrflow_areas: frozenset[str] = frozenset()


def apply_person(row: AppSession, person) -> None:
    """Copies a checked person token onto the session row: at sign-in, and again at every renewal."""
    row.person_id = person.public_id
    row.person_name = person.name[:200]
    row.permissions = sorted(person.permissions)
    row.hrflow_areas = sorted(person.hrflow_areas)
    row.grant_id = person.grant_id
    row.token_expires_at = dt.datetime.fromtimestamp(person.expires_at, dt.timezone.utc)
    row.access_version = person.access_version
    if row.must_renew_version is not None and row.must_renew_version <= person.access_version:
        row.must_renew_version = None  # a newer mark stays (SIGN-3b)


def _set_cookie(response, name: str, value: str, max_age: int | None) -> None:
    response.set_cookie(name, value, max_age=max_age, path="/", secure=True, httponly=True, samesite="lax")


def _clear_cookie(response, name: str) -> None:
    response.delete_cookie(name, path="/", secure=True, httponly=True, samesite="lax")


def _no_store(response):
    response.headers["Cache-Control"] = "no-store"
    return response


def _signed_in(row: AppSession) -> SignedIn:
    return SignedIn(row.id, row.person_id, row.person_name, frozenset(row.permissions), row.grant_id,
                    frozenset(known_areas(row.hrflow_areas or [])))


def _renewal_due(row: AppSession, now: dt.datetime) -> bool:
    return row.must_renew_version is not None or row.token_expires_at - now < RENEW_BEFORE


def _action_due(row: AppSession, now: dt.datetime, background: bool) -> bool:
    return not background and now - row.last_action_at >= ACTION_EVERY


def _locked(s, row_id: str) -> AppSession | None:
    """The live session row, locked until the end of the transaction: other processes wait for it."""
    return s.scalars(select(AppSession).where(AppSession.id == row_id, AppSession.ended_at.is_(None))
                     .with_for_update()).first()


def _record_action(sessions, row_id: str, now: dt.datetime) -> None:
    """Saves the last action, checked again under the row lock, so concurrent requests write it once a minute."""
    with sessions() as s:
        row = _locked(s, row_id)
        if row is not None and _action_due(row, now, False):
            row.last_action_at = now
        s.commit()


class _Refused(Exception):
    def __init__(self, status: int, detail: str):
        self.status, self.detail = status, detail


class _Flight:
    """One renewal of one session in this process. Requests that arrive while it runs wait and share its outcome
    (a SignedIn or a _Refused). It is forgotten when it ends, so the next request after it may try again."""

    def __init__(self):
        self.done = threading.Event()
        self.outcome: SignedIn | _Refused | None = None


_flights: dict[str, _Flight] = {}
_flights_guard = threading.Lock()
FLIGHT_WAIT = 30  # seconds a request waits for another one's renewal


def _join_flight(row_id: str) -> tuple[_Flight, bool]:
    """The running renewal of this session and False, or a new one and True (this request then renews)."""
    with _flights_guard:
        flight = _flights.get(row_id)
        if flight is not None:
            return flight, False
        flight = _flights[row_id] = _Flight()
        return flight, True


def _land(row_id: str, flight: _Flight, outcome) -> None:
    flight.outcome = outcome
    with _flights_guard:
        if _flights.get(row_id) is flight:
            del _flights[row_id]
    flight.done.set()


def _unavailable_now(row: AppSession, sign_in: "SignIn") -> bool:
    """Whether a request must stop when HRFlow cannot renew: the token has run out (the clock is read again, as the
    call may have taken a while), or the session is marked "must renew" (its permissions may be out of date)."""
    return row.must_renew_version is not None or row.token_expires_at <= sign_in.clock()


def _renew(s, row: AppSession, sign_in: SignIn, now: dt.datetime) -> None:
    """Asks HRFlow for a new token and applies the answer. Raises _Refused after ending the session, or when HRFlow
    cannot answer and the session cannot go on with what it has (the session is then kept)."""
    try:
        answer = sign_in.hrflow.renew(sign_in.crypto.open_credential(row.renewal_credential), row.last_action_at,
                                      row.person_id)
        person = sign_in.verifier.verify(answer["access_token"])
    except SignInFailed as failed:
        if failed.kind in ("refused", "no_access"):
            end_session(s, row, now)
            s.commit()
            log.info("session ended at renewal: %s", failed.reason, extra={"event": "session_end"})
            if failed.kind == "no_access":
                raise _Refused(403, "no access")
            raise _Refused(401, "signed out")
        reason = failed.reason
    except PersonAuthError as refused:
        reason = f"token refused: {refused.reason}"
    else:
        if person.public_id != row.person_id or person.grant_id != row.grant_id:
            end_session(s, row, now)
            s.commit()
            log.warning("session ended at renewal: the token names another person or grant",
                        extra={"event": "session_end"})
            raise _Refused(401, "signed out")
        if not person.permissions:
            end_session(s, row, now)
            s.commit()
            log.info("session ended at renewal: no app permission left", extra={"event": "session_end"})
            raise _Refused(403, "no access")
        apply_person(row, person)
        log.info("session renewed", extra={"event": "session_renewed"})
        return
    log.warning("renewal not possible now: %s", reason, extra={"event": "renewal_unavailable"})
    if _unavailable_now(row, sign_in):
        s.commit()  # the last action, if it moved
        raise _Refused(503, "sign-in unavailable")


def _renew_leading(request: Request, row_id: str, background: bool) -> SignedIn:
    sign_in: SignIn = request.app.state.sign_in
    with request.app.state.sessions() as s:
        row = _locked(s, row_id)
        if row is None:
            raise _Refused(401, "signed out")
        now = sign_in.clock()
        if _action_due(row, now, background):
            row.last_action_at = now
        if _renewal_due(row, now):  # another process may have renewed it while this one waited for the lock
            _renew(s, row, sign_in, now)
        s.commit()
        return _signed_in(row)


def _load_session(request: Request, raw: str, background: bool) -> SignedIn:
    """The session behind the browser's id, renewed when due. Raises _Refused."""
    sign_in: SignIn = request.app.state.sign_in
    sessions = request.app.state.sessions
    now = sign_in.clock()
    with sessions() as s:
        row = s.scalars(select(AppSession).where(AppSession.session_hash == session_hash(raw),
                                                 AppSession.ended_at.is_(None))).first()
        if row is None:
            raise _Refused(401, "signed out")
        context.set_actor(context.Actor(kind="person", person_id=row.person_id))
        row_id, due, acted = row.id, _renewal_due(row, now), _action_due(row, now, background)
        signed_in = _signed_in(row)
    if not due:
        if acted:
            _record_action(sessions, row_id, now)
        return signed_in

    flight, leading = _join_flight(row_id)
    if leading:
        try:
            outcome = _renew_leading(request, row_id, background)
        except _Refused as refused:
            _land(row_id, flight, refused)
            raise
        except BaseException:
            _land(row_id, flight, _Refused(503, "sign-in unavailable"))
            raise
        _land(row_id, flight, outcome)
        return outcome
    if not flight.done.wait(FLIGHT_WAIT):
        raise _Refused(503, "sign-in unavailable")
    if isinstance(flight.outcome, _Refused):
        raise flight.outcome
    if acted:
        _record_action(sessions, row_id, sign_in.clock())
    return flight.outcome


async def current_session(request: Request) -> SignedIn:
    """The signed-in person, or 401 (403 when renewal found no app permission left, 503 when the token ran out and
    HRFlow cannot renew it). Async on purpose: the person it sets as actor reaches the request log."""
    raw = request.cookies.get(SESSION_COOKIE)
    if request.app.state.sign_in is None or not raw or len(raw) > 200:
        raise HTTPException(status_code=401, detail="signed out")
    background = request.headers.get(BACKGROUND_HEADER) == "1"
    try:
        signed_in = await run_in_threadpool(_load_session, request, raw, background)
    except _Refused as refused:
        raise HTTPException(status_code=refused.status, detail=refused.detail)
    context.set_actor(context.Actor(kind="person", person_id=signed_in.person_id))
    request.state.signed_in = signed_in
    return signed_in


def _guard(check: Callable[[frozenset[str]], bool], label: str):
    async def dependency(signed_in: SignedIn = Depends(current_session)) -> SignedIn:
        # Refused before the route runs, so the reply cannot say whether a record exists.
        if not check(signed_in.permissions):
            raise HTTPException(status_code=403, detail="no access")
        return signed_in

    dependency.__support_permission__ = label
    dependency.__name__ = f"require_{label}"
    return dependency


def require_permission(permission: str):
    """A route dependency: 401 without a session, 403 without `permission` (e.g. "contracts.view")."""
    return _guard(lambda perms: permission in perms, permission)


def require_any(*permissions: str):
    """A route dependency: 403 without at least one of these permissions."""
    wanted = frozenset(permissions)
    return _guard(lambda perms: bool(wanted & perms), " | ".join(permissions))


def require_app(app: str):
    """A router dependency for a whole module's API: at least one permission of the app ("contracts" or "desk")."""
    prefix = f"{app}."
    return _guard(lambda perms: any(p.startswith(prefix) for p in perms), f"{app}.*")


async def session_to_end(request: Request) -> str | None:
    """The browser's session id for sign-out, or None. No renewal: signing out works while HRFlow is down."""
    raw = request.cookies.get(SESSION_COOKIE)
    if request.app.state.sign_in is None or not raw or len(raw) > 200:
        return None
    return raw


def end_session(s, row: AppSession, now: dt.datetime | None = None) -> None:
    """Ends a session (sign-out, access removal, a refused renewal). The audit records it with the current actor."""
    if row.ended_at is None:
        row.ended_at = now or dt.datetime.now(dt.timezone.utc)
        row.renewal_credential = ""


def apply_access_change(s, envelope) -> None:
    """Handler of `access.changed` v1 (SIGN-4a), in the inbox transaction. Not active: ends all the person's
    sessions. Active: marks those whose token is older than this change "must renew". The rows are locked, so a
    renewal running at the same moment finishes first and keeps this newer mark (see apply_person)."""
    person_id, version = envelope.payload["person_id"], envelope.record_version
    if person_id != envelope.record_id:
        raise HTTPException(status_code=422, detail="message does not match its contract")
    rows = s.scalars(select(AppSession).where(AppSession.person_id == person_id, AppSession.ended_at.is_(None))
                     .order_by(AppSession.id).with_for_update()).all()
    if not envelope.payload["active"]:
        now = dt.datetime.now(dt.timezone.utc)
        for row in rows:
            end_session(s, row, now)
        log.info("access removed: %d session(s) ended", len(rows), extra={"event": "access_removed"})
        return
    marked = 0
    for row in rows:
        if row.access_version < version and (row.must_renew_version or 0) < version:
            row.must_renew_version = version
            marked += 1
    log.info("access changed: %d session(s) must renew", marked, extra={"event": "access_changed"})


def renew_every_session(s) -> int:
    """After HRFlow was restored from a backup (MSG-3d, app/snapshot.py), its access versions start lower than those
    held here. Every live session forgets its version and asks HRFlow at its next request, which ends it, or gives it
    the person's access and version of now. Returns how many. Nothing here gives access."""
    rows = s.scalars(select(AppSession).where(AppSession.ended_at.is_(None)).order_by(AppSession.id)
                     .with_for_update()).all()
    now = dt.datetime.now(dt.timezone.utc)
    for row in rows:
        row.access_version, row.must_renew_version = 0, None
        row.token_expires_at = min(row.token_expires_at, now)
    return len(rows)


# ---- route coverage ---------------------------------------------------------------------------------------------


def _calls(dependant):
    for dep in dependant.dependencies:
        yield dep.call
        yield from _calls(dep)


def unguarded_routes(app) -> list[str]:
    """Routes that are neither on the public lists nor protected. Empty means every route is covered."""
    problems = []
    for route in app.routes:
        methods = sorted(getattr(route, "methods", None) or {"*"})
        path = getattr(route, "path", repr(route))
        dependant = getattr(route, "dependant", None)
        calls = list(_calls(dependant)) if dependant is not None else []
        if dependant is None and getattr(route, "methods", None) is None:
            if path not in PUBLIC_MOUNTS:
                problems.append(f"* {path}")
            continue
        for method in methods:
            if path.startswith("/internal/"):
                ok = service_caller in calls
            elif (method, path) in PUBLIC_ROUTES or (method, path) in PAGE_ROUTES:
                ok = True
            elif (method, path) in SIGNED_IN_ROUTES:
                ok = current_session in calls
            elif (method, path) in SIGN_OUT_ROUTES:
                ok = session_to_end in calls
            else:
                ok = any(getattr(c, "__support_permission__", None) for c in calls)
            if not ok:
                problems.append(f"{method} {path}")
    return sorted(problems)


# ---- endpoints --------------------------------------------------------------------------------------------------

router = APIRouter(prefix="/api/session")


def _refuse(status: int, detail: str, reason: str) -> JSONResponse:
    log.warning("sign-in refused: %s", reason, extra={"event": "sign_in_refused"})
    response = JSONResponse({"detail": detail}, status_code=status)
    _clear_cookie(response, SIGN_IN_COOKIE)
    return _no_store(response)


def _unavailable() -> JSONResponse:
    return _no_store(JSONResponse({"detail": "sign-in unavailable"}, status_code=503))


@router.get("/start", include_in_schema=False)
def start(request: Request, next: str | None = None):
    """Sends the browser to HRFlow to sign in, remembering the wanted page in a short encrypted cookie."""
    sign_in: SignIn | None = request.app.state.sign_in
    if sign_in is None:
        return _unavailable()
    state = secrets.token_urlsafe(32)
    code_verifier = secrets.token_urlsafe(64)
    challenge = _b64(hashlib.sha256(code_verifier.encode("ascii")).digest())
    query = urlencode({"response_type": "code", "client_id": SERVICE, "redirect_uri": sign_in.return_url,
                       "state": state, "code_challenge": challenge, "code_challenge_method": "S256",
                       "scope": "apps"})
    response = RedirectResponse(f"{sign_in.hrflow_public_url}{AUTHORIZE_PATH}?{query}", status_code=302)
    cookie = sign_in.crypto.seal_cookie({"state": state, "verifier": code_verifier, "next": wanted_page(next)})
    _set_cookie(response, SIGN_IN_COOKIE, cookie, SIGN_IN_LIFETIME)
    return _no_store(response)


def _drop_grant(sign_in: SignIn, credential: str, person_id: str | None) -> None:
    """Ends a grant at HRFlow that no session here uses. If HRFlow does not answer, the grant stays there until its
    HRFlow session ends; nobody holds its credential."""
    try:
        sign_in.hrflow.end(credential, person_id)
    except SignInFailed as failed:
        log.warning("HRFlow not told that a grant is unused: %s", failed.reason, extra={"event": "grant_not_ended"})


def _tidy_after_sign_in(request: Request, sign_in: SignIn, old: str | None, now: dt.datetime) -> None:
    """Ends the session this browser had before, here and at HRFlow, and deletes sessions over for long. The person is
    signed in by now, so a failure is only logged."""
    try:
        replaced = _end_here(request, old, REPLACED_REASON) if old else None
        if replaced is not None and replaced[0] is not None:
            _drop_grant(sign_in, *replaced)
        _delete_old_sessions(request.app.state.sessions, now)
    except SQLAlchemyError as failed:
        log.warning("clean-up after a sign-in failed: %s", type(failed).__name__, extra={"event": "clean_up_failed"})


def _delete_old_sessions(sessions, now: dt.datetime) -> None:
    before = now - KEEP_OVER
    token = context.set_actor(context.Actor(kind="system", service=SERVICE))
    try:
        with sessions() as s:
            rows = s.scalars(select(AppSession).where(or_(AppSession.ended_at < before,
                                                          AppSession.token_expires_at < before))
                             .order_by(AppSession.id).limit(CLEAN_UP_AT_ONCE).with_for_update(skip_locked=True)).all()
            with audit.reason(s, "old session deleted"):
                for row in rows:
                    s.delete(row)
            s.commit()
    finally:
        context.reset_actor(token)


@router.get("/callback", include_in_schema=False)
def callback(request: Request, state: str | None = None, code: str | None = None, error: str | None = None):
    """Checks that this browser started the sign-in and that `state` is unchanged, exchanges the code, checks the
    token and makes the session. Neither the token nor the renewal credential reaches the browser."""
    sign_in: SignIn | None = request.app.state.sign_in
    if sign_in is None:
        return _unavailable()
    started = sign_in.crypto.open_cookie(request.cookies.get(SIGN_IN_COOKIE))
    if not started or not all(isinstance(started.get(k), str) for k in ("state", "verifier", "next")):
        return _refuse(400, "sign-in refused", "not started in this browser, or too long ago")
    if not state or not hmac.compare_digest(state.encode(), started["state"].encode()):
        return _refuse(400, "sign-in refused", "state does not match")
    if error:
        if error == "access_denied":
            return _refuse(403, "no access", "HRFlow: no access to this service")
        if error == "temporarily_unavailable":
            return _refuse(503, "sign-in unavailable", "HRFlow: temporarily unavailable")
        return _refuse(400, "sign-in refused", "HRFlow refused the request")
    if not code or len(code) > 512:
        return _refuse(400, "sign-in refused", "no code")

    try:
        answer = sign_in.hrflow.exchange(code, started["verifier"], sign_in.return_url)
    except SignInFailed as failed:
        if failed.kind == "refused":
            return _refuse(400, "sign-in refused", failed.reason)
        return _refuse(503, "sign-in unavailable", failed.reason)
    try:
        person = sign_in.verifier.verify(answer["access_token"])
    except PersonAuthError as refused:
        _drop_grant(sign_in, answer["refresh_token"], None)
        return _refuse(400, "sign-in refused", refused.reason)
    if not person.permissions:
        _drop_grant(sign_in, answer["refresh_token"], person.public_id)
        return _refuse(403, "no access", "no app permission")

    raw = secrets.token_urlsafe(32)
    now = sign_in.clock()
    context.set_actor(context.Actor(kind="person", person_id=person.public_id))
    try:
        with request.app.state.sessions() as s:
            applied = lock_record_version(s, RecordVersion, "hrflow", "access", person.public_id).version
            row = AppSession(id=str(uuid.uuid4()), session_hash=session_hash(raw),
                             renewal_credential=sign_in.crypto.seal_credential(answer["refresh_token"]),
                             last_action_at=now, created_at=now)
            apply_person(row, person)
            if applied > person.access_version:
                row.must_renew_version = applied  # access changed while the person was signing in
            s.add(row)
            s.commit()
    except Exception:
        _drop_grant(sign_in, answer["refresh_token"], person.public_id)
        raise
    log.info("signed in", extra={"event": "sign_in"})
    _tidy_after_sign_in(request, sign_in, request.cookies.get(SESSION_COOKIE), now)

    response = RedirectResponse(started["next"], status_code=302)
    _clear_cookie(response, SIGN_IN_COOKIE)
    _set_cookie(response, SESSION_COOKIE, raw, None)
    return _no_store(response)


class SessionInfo(BaseModel):
    name: str
    permissions: list[str]
    # The HRFlow areas the app shell may link to: names from finance, payroll, hr, system.
    hrflow_areas: list[str]
    # HRFlow's address as the browser sees it (SUPPORT_HRFLOW_PUBLIC_URL), for the shell's links; null hides them.
    hrflow_url: str | None


@router.get("", response_model=SessionInfo)
async def session_info(request: Request, response: Response,
                       signed_in: SignedIn = Depends(current_session)) -> SessionInfo:
    """The person's name, app permissions and HRFlow areas, and HRFlow's address, for the app shell (SIGN-6b)."""
    response.headers["Cache-Control"] = "no-store"
    return SessionInfo(name=signed_in.name, permissions=sorted(signed_in.permissions),
                       hrflow_areas=sorted(signed_in.hrflow_areas),
                       hrflow_url=request.app.state.sign_in.hrflow_public_url or None)


# ---- sign-out (SIGN-4b) -----------------------------------------------------------------------------------------


class SignedOut(BaseModel):
    # "apps": this session ended and HRFlow is still signed in, so opening an app signs in again at once.
    # "everywhere": every session of the person ended, in every browser and both services; API tokens stay.
    # "here_only": this session ended, but HRFlow did not answer, so the person may still be signed in elsewhere.
    signed_out: Literal["apps", "everywhere", "here_only"]


# The audit reason of each sign-out: the person is the actor and the ended session the row. This browser's session
# ends with its reason before HRFlow is asked, so "sign out everywhere" is recorded also when HRFlow does not answer.
SIGN_OUT_REASON = "sign out"
REPLACED_REASON = "signed in again in this browser"
EVERYWHERE_REASON = "sign out everywhere"
EVERYWHERE_OTHERS_REASON = "sign out everywhere: another session of the person"


def _end_here(request: Request, raw: str, reason: str) -> tuple[str | None, str] | None:
    """Ends this browser's session first and commits; returns (renewal credential, person id), or None when there
    was no live session. The credential is None when it cannot be read; the session ends all the same."""
    sign_in: SignIn = request.app.state.sign_in
    with request.app.state.sessions() as s:
        row = s.scalars(select(AppSession).where(AppSession.session_hash == session_hash(raw),
                                                 AppSession.ended_at.is_(None)).with_for_update()).first()
        if row is None:
            return None
        context.set_actor(context.Actor(kind="person", person_id=row.person_id))
        try:
            credential: str | None = sign_in.crypto.open_credential(row.renewal_credential)
        except (InvalidToken, ValueError, TypeError, AttributeError):
            credential = None
        person_id = row.person_id
        with audit.reason(s, reason):
            end_session(s, row, sign_in.clock())
        s.commit()
    return credential, person_id


def _end_others(request: Request, person_id: str) -> int:
    sign_in: SignIn = request.app.state.sign_in
    with request.app.state.sessions() as s:
        rows = s.scalars(select(AppSession).where(AppSession.person_id == person_id, AppSession.ended_at.is_(None))
                         .order_by(AppSession.id).with_for_update()).all()
        with audit.reason(s, EVERYWHERE_OTHERS_REASON):
            for row in rows:
                end_session(s, row, sign_in.clock())
        s.commit()
    return len(rows)



def _signed_out(kind: str) -> JSONResponse:
    response = JSONResponse({"signed_out": kind})
    _clear_cookie(response, SESSION_COOKIE)
    return _no_store(response)


@router.post("/end", response_model=SignedOut)
def sign_out(request: Request, raw: str | None = Depends(session_to_end)):
    """Signs this browser out of Contracts and Support Desk (one session serves both). HRFlow stays signed in; it is
    asked to end this session's grant, and when it does not answer the session here is ended all the same."""
    ended = _end_here(request, raw, SIGN_OUT_REASON) if raw else None
    if ended is not None:
        credential, person_id = ended
        try:
            if credential is None:
                raise SignInFailed("unavailable", "the renewal credential could not be read")
            request.app.state.sign_in.hrflow.end(credential, person_id)
        except SignInFailed as failed:
            log.warning("signed out; HRFlow not told: %s", failed.reason, extra={"event": "sign_out_not_told"})
        log.info("signed out", extra={"event": "sign_out"})
    return _signed_out("apps")


@router.post("/end-everywhere", response_model=SignedOut)
def sign_out_everywhere(request: Request, raw: str | None = Depends(session_to_end)):
    """Signs the person out everywhere: this session ends first, then HRFlow ends every HRFlow session and grant of
    the person, and the person's other sessions here end too. If HRFlow does not answer, the reply says that only
    this browser is signed out."""
    ended = _end_here(request, raw, EVERYWHERE_REASON) if raw else None
    if ended is None:
        return _no_store(JSONResponse({"detail": "signed out"}, status_code=401))
    credential, person_id = ended
    try:
        if credential is None:
            raise SignInFailed("unavailable", "the renewal credential could not be read")
        request.app.state.sign_in.hrflow.end(credential, person_id, everywhere=True)
    except SignInFailed as failed:
        log.warning("signed out here only: %s", failed.reason, extra={"event": "sign_out_here_only"})
        return _signed_out("here_only")
    others = _end_others(request, person_id)
    log.info("signed out everywhere: %d other session(s) here ended", others,
             extra={"event": "sign_out_everywhere"})
    return _signed_out("everywhere")
