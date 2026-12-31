"""
routers/auth.py
Authentication endpoints: Google sign-in (OAuth 2.0 authorization-code flow with PKCE), session check, logout.

Sign-in is two top-level browser navigations, so the browser never handles a Google token:
  GET /api/auth/google/start    -> redirects to Google; a short-lived signed cookie remembers state + PKCE verifier
  GET /api/auth/google/callback -> Google returns here with a one-time code; the backend exchanges it, stores the
                                   refresh token (encrypted), sets the session cookie and redirects to the app.
A refused sign-in redirects back to the app with ?login_error=<code>; the codes are fixed, never free text.

A waiting app sign-in (SIGN-2d, link on only): a signed-out person who opens a company service reaches
/api/auth/app/authorize, which starts Google here with the request's own values kept in the signed sign-in cookie.
After Google, the browser continues at that fixed HRFlow address, which checks the values again. The cookie holds no
address to return to; a refused, cancelled or expired sign-in shows the login page and the waiting request ends
with the cookie.
"""
import secrets
import time
from typing import Optional
from urllib.parse import urlencode, urlparse

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

import google_oauth
from config import Config, support_public_url
from logging_config import get_logger
from auth import (
    clear_session_cookie, decode_session_token, get_current_user, revoke_session, set_session_cookie,
    sign_in_with_google_code,
)
from models import LoginResponse
from repositories.interfaces import UserRepository
from repositories.deps import get_user_repo
from db import get_db
from core.permission_catalog import is_app_key
from core.permissions import AccessContext, hrflow_areas, resolve_access

logger = get_logger("main")
router = APIRouter(prefix="/api/auth", tags=["Auth"])

CALLBACK_PATH = "/api/auth/google/callback"
OAUTH_STATE_COOKIE = "hrflow_oauth_state"
_OAUTH_STATE_SECONDS = 600
# SIGN-2d: served by platform_link.sign_in when the link is on. Kept here so this module never imports the link.
APP_AUTHORIZE_PATH = "/api/auth/app/authorize"
# The only values a waiting app sign-in keeps; anything else is dropped.
WAITING_KEYS = ("response_type", "client_id", "redirect_uri", "scope", "state", "code_challenge",
                "code_challenge_method")


def _origin(url: str) -> Optional[str]:
    parts = urlparse(url or "")
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}"


def _origin_allowed(origin: Optional[str], request: Request) -> bool:
    """An origin may receive the browser back from Google when it is the one serving this request, a configured
    frontend origin, or (outside production, where ALLOWED_ORIGINS may be '*') a local development address."""
    if not origin:
        return False
    if origin == f"{request.url.scheme}://{request.url.netloc}":
        return True
    allowed = [o.strip().rstrip("/") for o in Config.ALLOWED_ORIGINS.split(",") if o.strip()]
    if origin in allowed:
        return True
    return not Config.IS_PRODUCTION and urlparse(origin).hostname in ("localhost", "127.0.0.1", "::1")


def _login_error_code(exc: HTTPException) -> str:
    detail = str(exc.detail).lower()
    if exc.status_code == 403:
        return "archived" if "archived" in detail else "no_access"
    if exc.status_code == 401 and "not verified" in detail:
        return "unverified"
    return "failed"


def _return_to_app(return_origin: str, error: Optional[str] = None) -> RedirectResponse:
    target = f"{return_origin}/" + (f"?login_error={error}" if error else "")
    response = RedirectResponse(target, status_code=302)
    response.delete_cookie(key=OAUTH_STATE_COOKIE, path="/api/auth/google")
    return response


@router.get("/google/start")
def api_google_start(request: Request, return_to: str = ""):
    """Starts the Google sign-in: redirects the browser to Google. `return_to` is the app origin to come back to."""
    api_origin = f"{request.url.scheme}://{request.url.netloc}"
    return_origin = _origin(return_to)
    if not _origin_allowed(return_origin, request):
        return_origin = api_origin
    return _start_google(request, return_origin)


def start_google_for_waiting_sign_in(request: Request, waiting: dict) -> RedirectResponse:
    """SIGN-2d: starts Google for a signed-out person whose app sign-in request is waiting. Only WAITING_KEYS are
    kept, in the signed sign-in cookie; a refused sign-in comes back to HRFlow's own login page."""
    kept = {k: str(waiting[k]) for k in WAITING_KEYS if waiting.get(k) is not None}
    return _start_google(request, f"{request.url.scheme}://{request.url.netloc}", waiting=kept)


def _start_google(request: Request, return_origin: str, waiting: Optional[dict] = None) -> RedirectResponse:
    api_origin = f"{request.url.scheme}://{request.url.netloc}"
    if not Config.GOOGLE_OAUTH_CLIENT_ID or not Config.GOOGLE_OAUTH_CLIENT_SECRET:
        logger.error("Google sign-in is not configured (GOOGLE_OAUTH_CLIENT_ID / GOOGLE_OAUTH_CLIENT_SECRET)")
        return _return_to_app(return_origin, "not_configured")

    redirect_uri = api_origin + CALLBACK_PATH
    state, verifier = google_oauth.new_state_and_verifier()
    claims = {"state": state, "verifier": verifier, "redirect_uri": redirect_uri, "return_origin": return_origin,
              "exp": int(time.time()) + _OAUTH_STATE_SECONDS}
    if waiting:
        claims["waiting"] = waiting
    state_token = jwt.encode(claims, Config.SECRET_KEY, algorithm="HS256")
    response = RedirectResponse(google_oauth.build_auth_url(redirect_uri, state, verifier), status_code=302)
    response.set_cookie(
        key=OAUTH_STATE_COOKIE, value=state_token, max_age=_OAUTH_STATE_SECONDS, httponly=True,
        secure=Config.COOKIE_SECURE, samesite=Config.COOKIE_SAMESITE, path="/api/auth/google",
    )
    return response


def _continue_waiting_sign_in(saved: dict) -> Optional[str]:
    """The fixed HRFlow address a waiting app sign-in continues at, with its kept values; None when there is none.
    That address checks every value again."""
    waiting = saved.get("waiting")
    if not Config.PLATFORM_LINK_ENABLED or not isinstance(waiting, dict):
        return None
    kept = [(k, waiting[k]) for k in WAITING_KEYS if isinstance(waiting.get(k), str)]
    return f"{APP_AUTHORIZE_PATH}?{urlencode(kept)}" if kept else None


@router.get("/google/callback")
def api_google_callback(
    request: Request,
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = None,
    user_repo: UserRepository = Depends(get_user_repo),
    db: Session = Depends(get_db),
):
    """Google sends the browser back here. Completes the sign-in and redirects to the app."""
    api_origin = f"{request.url.scheme}://{request.url.netloc}"
    try:
        saved = jwt.decode(request.cookies.get(OAUTH_STATE_COOKIE, ""), Config.SECRET_KEY, algorithms=["HS256"])
    except jwt.PyJWTError:
        logger.warning("Google callback without a valid sign-in state cookie")
        return _return_to_app(api_origin, "failed")
    return_origin = saved["return_origin"]

    if not state or not secrets.compare_digest(state, saved["state"]):
        logger.warning("Google callback state mismatch")
        return _return_to_app(return_origin, "failed")
    if error or not code:
        logger.info("Google sign-in not completed: %s", error or "no code")
        return _return_to_app(return_origin, "denied" if error == "access_denied" else "failed")

    try:
        result = sign_in_with_google_code(code, saved["redirect_uri"], saved["verifier"], db, user_repo=user_repo)
    except HTTPException as exc:
        logger.warning("Google login refused: %s", exc.detail)
        return _return_to_app(return_origin, _login_error_code(exc))
    except google_oauth.GoogleGrantRevoked:
        return _return_to_app(return_origin, "failed")
    except google_oauth.GoogleUnavailable:
        return _return_to_app(return_origin, "unavailable")

    if not result:
        logger.warning("Google login rejected: credential valid but no matching HRFlow user found")
        return _return_to_app(return_origin, "not_registered")

    logger.info("Google login successful: employee_id=%s", result.get("employee_id"))
    waiting = _continue_waiting_sign_in(saved)
    if waiting:
        response = RedirectResponse(waiting, status_code=302)
        response.delete_cookie(key=OAUTH_STATE_COOKIE, path="/api/auth/google")
    else:
        response = _return_to_app(return_origin)
    set_session_cookie(response, result["token"], result["max_age"])
    return response


@router.get("/me", response_model=LoginResponse)
def api_get_current_session(
    request: Request,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ctx: AccessContext = getattr(request.state, "access_context", None)
    if not ctx:
        ctx = resolve_access(db, current_user)

    return LoginResponse(
        portal=ctx.portal,
        roles=ctx.role_names,
        employee_id=ctx.employee_id,
        name=current_user.get("name"),
        permissions=sorted(list(ctx.permissions)),
        app_links=_app_links(ctx.permissions),
        **_home(ctx),
        sign_out_everywhere=Config.PLATFORM_LINK_ENABLED,
    )


# Contracts and Support Desk pages on the Support service, by key prefix (SIGN-1a).
_APP_PAGES = (("contracts", "Contracts", "contracts."), ("desk", "Support Desk", "desk."))


def _app_links(permissions):
    """Links to the apps the person has, only while the link is on and PLATFORM_SUPPORT_PUBLIC_URL is set."""
    if not Config.PLATFORM_LINK_ENABLED:
        return []
    base = support_public_url(Config.PLATFORM_SUPPORT_PUBLIC_URL)
    if not base:
        return []
    return [
        {"app": app, "name": name, "url": f"{base}/{app}"}
        for app, name, prefix in _APP_PAGES
        if any(p.startswith(prefix) for p in permissions)
    ]


# The menu of each app on the Support site, in order: (path, rule, primary). A rule is a tuple of keys (any of them),
# a set of keys (all of them) or a key prefix ending in "." (any key with it). Kept equal to MENUS in support/fe/src/shared/nav.ts (SIGN-6b);
# be/tests/test_home_apps.py reads that file and checks it.
_APP_MENUS = {
    "contracts": (
        ("", "contracts.", False),
        ("contracts", ("contracts.agreement.read",), False),
        ("renewals", ("contracts.agreement.read",), False),
        ("waiting", {"contracts.cover.release", "contracts.client.read", "contracts.agreement.read"}, False),
        ("decisions", {"contracts.cover.release", "contracts.agreement.read"}, False),
        ("billing", ("contracts.agreement.read",), False),
        ("clients", ("contracts.client.read",), False),
        ("distributors", ("contracts.client.read",), False),
        ("import", ("contracts.agreement.write",), False),
        ("settings", ("contracts.agreement.read", "contracts.client.write", "contracts.sla.manage",
                      "contracts.trusted_client.manage", "desk.release.manage"), False),
    ),
    "desk": (
        ("new", ("desk.ticket.write",), True),
        ("", ("desk.ticket.read",), False),
        ("sites", ("desk.ticket.read",), False),
        ("faults", ("desk.ticket.read",), False),
        ("decisions", ("contracts.unpaid.read", "contracts.cover.release"), False),
        ("settings", ("desk.release.manage", "contracts.trusted_client.manage"), False),
    ),
}


def _app_home_path(app, perms):
    """Where an app opens for this person, the rule of nav.ts appHome: the first menu page they may open (the main
    button only when it is the only one), so a person whose only key is desk.release.manage opens Settings."""
    def allowed(rule):
        if isinstance(rule, str):
            return any(p.startswith(rule) for p in perms)
        return rule <= perms if isinstance(rule, set) else any(k in perms for k in rule)
    items = [(path, primary) for path, rule, primary in _APP_MENUS[app] if allowed(rule)]
    first = next((path for path, primary in items if not primary), items[0][0] if items else "")
    return f"/{app}/{first}"


def _home(ctx):
    """The home page fields of /api/auth/me (SIGN-6c), worked out here so the page only follows them.

    - HRFlow is one app for a person with the admin portal or an employee record, however many areas they see.
    - Employee-portal people keep the employee portal ("portal"); they reach the apps from its side menu (6d).
    - A person with HRFlow and an app they can open gets "home"; otherwise "portal" (no change for today's users).
    - A person with apps only (no HRFlow) opens their one app directly when its address is set ("app"), else
      sees the home page; with the link off, the home page has no cards.
    - An app's url is its first page this person may open (_app_home_path), as the Support site's own menu.
    """
    perms = set(ctx.permissions)
    has_hrflow = ctx.portal == "admin" or ctx.employee_id is not None
    has_app = any(is_app_key(p) for p in perms)
    if not Config.PLATFORM_LINK_ENABLED:
        return {"apps": [], "hrflow_areas": [], "landing": "portal" if has_hrflow or not has_app else "home"}
    base = support_public_url(Config.PLATFORM_SUPPORT_PUBLIC_URL)
    apps = [{"id": "hrflow", "name": "HRFlow", "url": None}] if has_hrflow else []
    apps += [
        {"id": app, "name": name, "url": f"{base}{_app_home_path(app, perms)}" if base else None}
        for app, name, prefix in _APP_PAGES
        if any(p.startswith(prefix) for p in perms)
    ]
    # An app without its address cannot be opened from here, so it does not count towards the home page.
    can_open = [a for a in apps if a["id"] == "hrflow" or a["url"]]
    if ctx.portal != "admin" and ctx.employee_id is not None:
        landing = "portal"
    elif not has_hrflow:
        landing = "app" if len(can_open) == 1 else ("home" if apps else "portal")
    else:
        landing = "home" if len(can_open) > 1 else "portal"
    return {"apps": apps, "hrflow_areas": hrflow_areas(perms) if ctx.portal == "admin" else [], "landing": landing}


@router.post("/logout")
def api_logout(request: Request, response: Response, db: Session = Depends(get_db)):
    payload = decode_session_token(request.cookies.get(Config.SESSION_COOKIE_NAME, ""))
    if payload and payload.get("sid"):
        revoke_session(db, payload["sid"])
    clear_session_cookie(response)
    return {"message": "Signed out"}
