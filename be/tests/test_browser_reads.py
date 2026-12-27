"""SIGN-5b: HRFlow refuses reads under /api that a page on another hostname makes (be/browser_reads.py), only with
the link on. Made-up data only."""
import pytest

from browser_reads import listed_service_origins, origin_of, read_refusal
from config import Config

HRFLOW = "https://hrflow.example.test"
DEV_PAGES = "http://localhost:8080"  # the development setup: pages and API on two ports
SUPPORT = "https://support.example.test"
REFUSED = "Cross-site request refused."


def _refusal(headers, method="GET", path="/api/auth/me", host="hrflow.example.test", origins=(HRFLOW, DEV_PAGES)):
    return read_refusal(method, path, headers, host, origins)


# ---- the rule ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("headers", [
    {},  # no browser: API tokens, scripts, the MCP server
    {"sec-fetch-site": "same-origin", "sec-fetch-mode": "cors", "sec-fetch-dest": "empty"},  # HRFlow's own pages
    {"sec-fetch-site": "none", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document"},  # typed or bookmarked
    {"sec-fetch-site": "cross-site", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document"},  # back from Google
    {"sec-fetch-site": "same-site", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document"},  # a link opened
    {"sec-fetch-site": "same-site", "sec-fetch-mode": "navigate"},  # a download: no destination sent
    {"origin": DEV_PAGES, "sec-fetch-site": "same-site", "sec-fetch-mode": "cors"},  # development, two ports
    {"origin": HRFLOW + "/", "sec-fetch-site": "same-origin", "sec-fetch-mode": "cors"},
    {"origin": "https://hrflow.example.test", "sec-fetch-site": "same-origin"},  # own host
])
def test_allowed_reads(headers):
    assert _refusal(headers) is None


@pytest.mark.parametrize("headers, reason", [
    ({"origin": SUPPORT, "sec-fetch-site": "same-site", "sec-fetch-mode": "cors"}, "read from another origin"),
    ({"origin": "null", "sec-fetch-site": "cross-site", "sec-fetch-mode": "cors"}, "read from another origin"),
    ({"origin": "https://hrflow.example.test.evil.test"}, "read from another origin"),
    ({"origin": "https://hrflow.example.test:8443"}, "read from another origin"),
    ({"sec-fetch-site": "same-site", "sec-fetch-mode": "no-cors", "sec-fetch-dest": "image"}, "read from another site"),
    ({"sec-fetch-site": "cross-site", "sec-fetch-mode": "no-cors", "sec-fetch-dest": "script"},
     "read from another site"),
    ({"sec-fetch-site": "same-site", "sec-fetch-mode": "navigate", "sec-fetch-dest": "iframe"},
     "read from another site"),
    ({"sec-fetch-site": "cross-site", "sec-fetch-mode": "navigate", "sec-fetch-dest": "object"},
     "read from another site"),
    ({"sec-fetch-site": "made-up-value"}, "read from another site"),
])
def test_reads_from_another_site_are_refused(headers, reason):
    assert _refusal(headers) == reason
    assert _refusal(headers, method="HEAD") == reason


def test_only_reads_under_api_are_checked():
    foreign = {"origin": SUPPORT, "sec-fetch-site": "same-site", "sec-fetch-mode": "no-cors"}
    assert _refusal(foreign, method="POST") is None  # changes: refuse_cross_site_writes
    assert _refusal(foreign, path="/") is None
    assert _refusal(foreign, path="/apix") is None
    assert _refusal(foreign, path="/api") == "read from another origin"


def test_origin_of():
    assert origin_of("https://Support.Example.Test:443/api/session/callback") == "https://support.example.test"
    assert origin_of("http://localhost:8080/") == "http://localhost:8080"
    assert origin_of("not an address") is None
    assert origin_of("https://bad:port/") is None


def test_a_service_listed_in_allowed_origins_is_found():
    returns = f"{SUPPORT}/api/session/callback"
    assert listed_service_origins(f"{HRFLOW},{SUPPORT}/", returns) == [SUPPORT]
    assert listed_service_origins(f"{HRFLOW}, https://SUPPORT.example.test:443", returns) == [SUPPORT]
    assert listed_service_origins(HRFLOW, returns) == []
    assert listed_service_origins(f"{HRFLOW},{SUPPORT}", "") == []


# ---- HRFlow's API -----------------------------------------------------------------------------------------------

@pytest.fixture
def strict(monkeypatch):
    monkeypatch.setattr(Config, "ALLOWED_ORIGINS", "https://app.hrflow.example.com")


@pytest.fixture
def link_on(monkeypatch, strict):
    monkeypatch.setattr(Config, "PLATFORM_LINK_ENABLED", True)


SIBLING_SCRIPT = {"Sec-Fetch-Site": "same-site", "Sec-Fetch-Mode": "no-cors", "Sec-Fetch-Dest": "script"}
SIBLING_FETCH = {"Origin": SUPPORT, "Sec-Fetch-Site": "same-site", "Sec-Fetch-Mode": "cors", "Sec-Fetch-Dest": "empty"}
SIBLING_FRAME = {"Sec-Fetch-Site": "same-site", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "iframe"}


@pytest.mark.parametrize("headers", [SIBLING_SCRIPT, SIBLING_FETCH, SIBLING_FRAME])
def test_link_on_a_signed_in_read_from_another_site_is_refused(app_client, admin_cookies, link_on, headers):
    res = app_client.get("/api/auth/me", cookies=admin_cookies, headers=headers)
    assert res.status_code == 403 and res.json() == {"detail": REFUSED}
    assert "access-control-allow-origin" not in res.headers


def test_link_on_own_pages_links_and_api_tokens_still_read(app_client, admin_cookies, link_on):
    own = {"Sec-Fetch-Site": "same-origin", "Sec-Fetch-Mode": "cors", "Sec-Fetch-Dest": "empty"}
    link = {"Sec-Fetch-Site": "same-site", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"}
    listed = {"Origin": "https://app.hrflow.example.com", "Sec-Fetch-Site": "same-site", "Sec-Fetch-Mode": "cors"}
    for headers in (own, link, listed, {}):
        assert app_client.get("/api/auth/me", cookies=admin_cookies, headers=headers).status_code == 200, headers


def test_link_on_the_return_from_google_is_not_refused(app_client, link_on):
    res = app_client.get("/api/auth/google/callback", params={"state": "made-up", "code": "made-up"},
                         headers={"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate",
                                  "Sec-Fetch-Dest": "document"}, follow_redirects=False)
    assert res.status_code != 403 or res.json() != {"detail": REFUSED}


def test_link_off_nothing_changes(app_client, admin_cookies, strict):
    assert Config.PLATFORM_LINK_ENABLED is False
    for headers in (SIBLING_SCRIPT, SIBLING_FETCH, SIBLING_FRAME):
        assert app_client.get("/api/auth/me", cookies=admin_cookies, headers=headers).status_code == 200


def test_link_on_with_any_origin_allowed_the_check_is_skipped_like_the_write_check(app_client, admin_cookies,
                                                                                    monkeypatch):
    monkeypatch.setattr(Config, "PLATFORM_LINK_ENABLED", True)
    monkeypatch.setattr(Config, "ALLOWED_ORIGINS", "*")
    assert app_client.get("/api/auth/me", cookies=admin_cookies, headers=SIBLING_SCRIPT).status_code == 200


def test_the_refusal_log_holds_no_query(app_client, admin_cookies, link_on, caplog):
    import logging
    caplog.set_level(logging.WARNING)
    hrflow = logging.getLogger("hrflow")
    hrflow.addHandler(caplog.handler)
    try:
        app_client.get("/api/auth/me", params={"made_up_secret": "s3cr3t-value"}, cookies=admin_cookies,
                       headers=SIBLING_SCRIPT)
    finally:
        hrflow.removeHandler(caplog.handler)
    lines = "\n".join(r.getMessage() for r in caplog.records)
    assert "Refused cross-site GET /api/auth/me: read from another site" in lines
    assert "s3cr3t-value" not in lines


# ---- start-up ---------------------------------------------------------------------------------------------------

_FERNET_KEY = "".join("A" for _ in range(43)) + "="


def _production(monkeypatch, allowed, returns):
    for key, value in {"SECRET_KEY": "a-real-random-secret-value", "ENVIRONMENT": "production",
                       "IS_PRODUCTION": True, "GOOGLE_OAUTH_CLIENT_SECRET": "a-client-secret",
                       "TOKEN_ENCRYPTION_KEY": _FERNET_KEY, "ALLOWED_ORIGINS": allowed,
                       "PLATFORM_SUPPORT_RETURN_URLS": returns}.items():
        monkeypatch.setattr(Config, key, value)
    return Config


def test_production_refuses_to_start_with_the_support_address_in_allowed_origins(monkeypatch):
    cfg = _production(monkeypatch, f"{HRFLOW},{SUPPORT}", f"{SUPPORT}/api/session/callback")
    with pytest.raises(RuntimeError, match="ALLOWED_ORIGINS lists a company service"):
        cfg.validate()


def test_production_starts_when_support_is_not_in_allowed_origins(monkeypatch):
    _production(monkeypatch, HRFLOW, f"{SUPPORT}/api/session/callback").validate()
