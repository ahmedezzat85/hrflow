"""Browser request checks for the Support service (SIGN-5a): Support accepts browser requests only from its own pages.

Under /api:
- POST, PUT, PATCH, DELETE (anything but GET and HEAD) need an `Origin` exactly equal to SUPPORT_PUBLIC_ORIGIN.
  A missing, `null` or other origin is refused.
- Reads that another site's page makes are refused by `Sec-Fetch-Site` (and by a foreign `Origin`). Requests from
  this service's own pages, a person typing an address, and clients that send no such header (no browser) pass.
  The sign-in addresses may also be opened by a top-level navigation from another site: HRFlow sends the browser
  back to the callback.

Every response outside /internal gets a Content Security Policy (the pages their own, in app/pages.py; everything
else the strict API policy) and no CORS header at all. /internal is left as it is: service identities guard it.
"""
import logging
from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

log = logging.getLogger("support.request_checks")

READS = frozenset({"GET", "HEAD"})
# Opened by the browser itself (a navigation), also when another site sends it there.
SIGN_IN_PATHS = frozenset({"/api/session/start", "/api/session/callback"})
# The only GET routes that may write to the database (a test checks every other one).
GET_ROUTES_THAT_WRITE = frozenset({("GET", "/api/session/callback")})

# Pages load only their own scripts, styles and API; nothing may frame them.
PAGE_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
    "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)
# API answers and anything else: nothing may run, load or frame.
API_CSP = "default-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"


def public_origin(value: str, environment: str) -> str:
    """The service's own origin exactly as browsers send it, e.g. https://support.example.com. Refuses to start
    without it, or with a value no browser would send (a path, upper case, a bad or default port)."""
    value = (value or "").strip()
    if not value:
        raise RuntimeError("SUPPORT_PUBLIC_ORIGIN is not set: the address browsers use for this service")
    wrong = RuntimeError("SUPPORT_PUBLIC_ORIGIN must be scheme://host[:port] exactly as browsers send it, e.g. "
                         "https://support.example.com")
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        raise wrong from None
    if parts.scheme not in ("https", "http") or not parts.hostname or parts.username is not None:
        raise wrong
    if port == {"https": 443, "http": 80}[parts.scheme]:
        raise wrong  # browsers leave the default port out
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    if value != f"{parts.scheme}://{host}" + (f":{port}" if port is not None else ""):
        raise wrong  # a path, query, fragment, trailing slash, upper case or a padded port
    if parts.scheme != "https" and environment not in ("development", "test"):
        raise RuntimeError("SUPPORT_PUBLIC_ORIGIN must use https outside development and tests")
    return value


def _is_under(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(prefix + "/")


def refusal(method: str, path: str, headers: Headers, own_origin: str) -> str | None:
    """Why an /api request is refused, or None. The reason goes to the log, never to the browser."""
    origin = headers.get("origin")
    if method not in READS:
        if origin is None:
            return "change without Origin"
        if origin != own_origin:
            return "change from another origin"
        return None
    if origin is not None and origin != own_origin:
        return "read from another origin"
    site = headers.get("sec-fetch-site")
    if site is None or site in ("same-origin", "none"):
        return None
    if site in ("same-site", "cross-site") and path in SIGN_IN_PATHS and headers.get("sec-fetch-mode") == "navigate":
        return None
    return "read from another site"


class RequestChecks:
    def __init__(self, app: ASGIApp, own_origin: str):
        self.app = app
        self.own_origin = own_origin

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or _is_under(scope["path"], "/internal"):
            await self.app(scope, receive, send)
            return

        path = scope["path"]
        if _is_under(path, "/api"):
            reason = refusal(scope["method"], path, Headers(scope=scope), self.own_origin)
            if reason:
                log.warning("browser request refused", extra={"event": "request_refused", "reason": reason,
                                                               "method": scope["method"], "path": path})
                response = JSONResponse({"detail": "request refused"}, status_code=403)
                await response(scope, receive, self._headers(send))
                return

        await self.app(scope, receive, self._headers(send))

    @staticmethod
    def _headers(send: Send) -> Send:
        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name in {k.lower() for k in headers.keys() if k.lower().startswith("access-control-")}:
                    del headers[name]
                if "content-security-policy" not in headers:
                    headers["Content-Security-Policy"] = API_CSP
                headers.setdefault("X-Content-Type-Options", "nosniff")
            await send(message)

        return send_with_headers
