"""HRFlow read checks (SIGN-5b): a page on another hostname cannot read HRFlow's data.

Only when PLATFORM_LINK_ENABLED is on; with the link off HRFlow answers exactly as before. Under /api, a GET or HEAD
is refused when the browser says another site's page made it:
- an `Origin` that is neither this site nor in ALLOWED_ORIGINS, or
- `Sec-Fetch-Site: same-site` or `cross-site`, unless the `Origin` is in ALLOWED_ORIGINS or the browser is opening
  the address itself as a page (a person opening a link, a download, the return from Google).
Allowed as before: HRFlow's own pages (`same-origin`), a person typing an address (`none`), and requests with no
such header (API tokens and other clients that are not browsers). Changes are checked by `refuse_cross_site_writes`
in main.py.
"""
from typing import Iterable, Mapping, Optional
from urllib.parse import urlsplit

READS = frozenset({"GET", "HEAD"})
# A navigation into one of these is the page being framed by another site, not a person opening a link.
_FRAMED = frozenset({"iframe", "frame", "embed", "object", "fencedframe"})


def allowed_origins(value: str) -> set[str]:
    """ALLOWED_ORIGINS as a set of origins without a trailing slash ("*" stays "*")."""
    return {o.strip().rstrip("/") for o in (value or "").split(",") if o.strip()}


def origin_of(url: str) -> Optional[str]:
    """scheme://host[:port] of an absolute URL, lower case, or None."""
    try:
        parts = urlsplit((url or "").strip())
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    default = {"http": 80, "https": 443}[parts.scheme]
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    return f"{parts.scheme}://{host}" + (f":{port}" if port not in (None, default) else "")


def read_refusal(method: str, path: str, headers: Mapping[str, str], host: str,
                 origins: Iterable[str]) -> Optional[str]:
    """Why a browser read is refused, or None. `headers` has lower-case names; `host` is the Host header. The
    reason goes to the log only."""
    if method.upper() not in READS or not (path == "/api" or path.startswith("/api/")):
        return None
    origins = set(origins)
    origin = headers.get("origin")
    if origin is not None:
        try:
            same = urlsplit(origin).netloc.lower() == (host or "").lower()
        except ValueError:
            return "read from another origin"
        if same or "*" in origins or origin.rstrip("/") in origins:
            return None
        return "read from another origin"
    site = headers.get("sec-fetch-site")
    if site is None or site in ("same-origin", "none"):
        return None
    if headers.get("sec-fetch-mode") == "navigate" and headers.get("sec-fetch-dest", "document") not in _FRAMED:
        return None
    return "read from another site"


def listed_service_origins(allowed: str, return_urls: str) -> list[str]:
    """Origins of the company services' addresses (comma-separated: PLATFORM_SUPPORT_RETURN_URLS and
    PLATFORM_SUPPORT_PUBLIC_URL) that are also in ALLOWED_ORIGINS. They must never be there: that would let those pages read and change HRFlow's data."""
    listed = {origin_of(o) or o for o in allowed_origins(allowed)}
    services = {origin_of(u) for u in (return_urls or "").split(",") if u.strip()}
    return sorted(o for o in services if o and o in listed)
