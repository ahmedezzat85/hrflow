"""SIGN-5a: Support accepts browser requests only from its own pages. Made-up addresses only."""
import re

import pytest
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event

from app import request_checks as rc
from app.contracts.models import Agreement
from app.config import Settings
from app.main import create_app
from tests.origins import TEST_ORIGIN
from tests.test_clients_search import _client, db, owner  # noqa: F401  (fixtures)
from tests.test_sign_in import MONA, _browser, _settings, _sign_in, hrflow, sign_in  # noqa: F401  (fixtures)

CHANGES = ["POST", "PUT", "PATCH", "DELETE"]
REFUSED_ORIGINS = [
    None,  # missing
    "null",  # sandboxed frames, files, some redirects
    "https://hrflow.demo.localhost:58443",  # sibling under the same parent
    "https://support.demo.localhost:58444",  # other port
    "https://support.demo.localhost",  # no port
    "http://support.demo.localhost:58443",  # other scheme
    "https://support.demo.localhost:58443.evil.example",  # look-alikes
    "https://evil-support.demo.localhost:58443",
    "https://support.demo.localhost.evil.example:58443",
    "https://xsupport.demo.localhost:58443",
    "https://SUPPORT.demo.localhost:58443",
    "https://support.demo.localhost:58443/",
    TEST_ORIGIN + " ",
    f"{TEST_ORIGIN}, https://evil.example",
]


def _probe_router() -> APIRouter:
    """Stands in for later write and read routes; the checks run before any route."""
    router = APIRouter(prefix="/api/probe")

    @router.api_route("/change", methods=CHANGES)
    def change():
        return {"changed": True}

    @router.get("/read")
    def read():
        return {"read": True}

    @router.get("/cors")
    def cors():
        # A route that tries to allow other sites: the header never leaves the service.
        return JSONResponse({"ok": True}, headers={"Access-Control-Allow-Origin": "*",
                                                   "Access-Control-Allow-Credentials": "true"})

    return router


@pytest.fixture()
def client() -> TestClient:
    app = create_app(_settings(), create_engine("postgresql://unused@localhost/unused"))
    app.include_router(_probe_router())
    return TestClient(app, base_url=TEST_ORIGIN)


def _headers(**values) -> dict:
    return {k.replace("_", "-"): v for k, v in values.items() if v is not None}


# ---- changes need exactly the own Origin -------------------------------------------------------------------------


@pytest.mark.parametrize("method", CHANGES)
@pytest.mark.parametrize("origin", REFUSED_ORIGINS)
def test_a_change_without_the_exact_own_origin_is_refused(client, method, origin):
    r = client.request(method, "/api/probe/change", headers=_headers(origin=origin))
    assert r.status_code == 403
    assert r.json() == {"detail": "request refused"}


@pytest.mark.parametrize("method", CHANGES)
def test_a_change_with_the_own_origin_is_accepted(client, method):
    r = client.request(method, "/api/probe/change", headers={"Origin": TEST_ORIGIN, "Sec-Fetch-Site": "same-origin"})
    assert r.status_code == 200 and r.json() == {"changed": True}


def test_other_methods_are_changes_too(client):
    assert client.options("/api/probe/change", headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.options("/api/probe/change").status_code == 403


def test_a_change_to_an_unknown_api_address_is_refused_before_routing(client):
    assert client.post("/api/nothing-here").status_code == 403


# ---- reads from another site ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("site", ["same-site", "cross-site", "something-new"])
@pytest.mark.parametrize("mode", ["cors", "no-cors", "navigate"])
def test_a_read_from_another_site_is_refused(client, site, mode):
    r = client.get("/api/probe/read", headers={"Sec-Fetch-Site": site, "Sec-Fetch-Mode": mode})
    assert r.status_code == 403
    assert client.get("/api/session", headers={"Sec-Fetch-Site": site, "Sec-Fetch-Mode": mode}).status_code == 403


@pytest.mark.parametrize("origin", [o for o in REFUSED_ORIGINS if o is not None])
def test_a_read_with_another_origin_is_refused(client, origin):
    assert client.get("/api/probe/read", headers={"Origin": origin}).status_code == 403


@pytest.mark.parametrize("headers", [
    {},  # no browser: monitoring, scripts
    {"Sec-Fetch-Site": "same-origin", "Sec-Fetch-Mode": "cors"},  # the own pages
    {"Sec-Fetch-Site": "same-origin", "Origin": TEST_ORIGIN},
    {"Sec-Fetch-Site": "none", "Sec-Fetch-Mode": "navigate"},  # a person typing the address
])
def test_reads_from_the_own_pages_or_no_browser_pass(client, headers):
    r = client.get("/api/probe/read", headers=headers)
    assert r.status_code == 200 and r.json() == {"read": True}


@pytest.mark.parametrize("path", sorted(rc.SIGN_IN_PATHS))
@pytest.mark.parametrize("site", ["same-site", "cross-site"])
def test_the_sign_in_addresses_may_be_opened_from_another_site(client, path, site):
    """HRFlow sends the browser back to the callback; a link may open the start. Only as a navigation."""
    opened = client.get(path, headers={"Sec-Fetch-Site": site, "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"})
    assert opened.status_code != 403  # sign-in is not set up in this app, so it answers 503
    fetched = client.get(path, headers={"Sec-Fetch-Site": site, "Sec-Fetch-Mode": "cors"})
    assert fetched.status_code == 403


def test_the_sign_in_addresses_are_the_public_sign_in_routes():
    from app.service import sign_in as si

    assert {("GET", p) for p in rc.SIGN_IN_PATHS} <= si.PUBLIC_ROUTES
    assert rc.GET_ROUTES_THAT_WRITE <= {("GET", p) for p in rc.SIGN_IN_PATHS}


def test_a_refusal_is_logged_without_headers_or_query(client, caplog):
    with caplog.at_level("WARNING", logger="support.request_checks"):
        client.post("/api/probe/change?token=made-up-secret", headers={"Origin": "https://evil.example",
                                                                       "Cookie": "__Host-support_session=made-up"})
    text = caplog.text
    assert "browser request refused" in text
    assert "made-up" not in text and "evil.example" not in text


# ---- headers -------------------------------------------------------------------------------------------------------


def test_no_cors_headers_ever(client):
    for r in (
        client.get("/api/probe/cors", headers={"Origin": TEST_ORIGIN}),
        client.get("/api/probe/read", headers={"Origin": "https://evil.example"}),
        client.options("/api/probe/read", headers={"Origin": "https://evil.example",
                                                    "Access-Control-Request-Method": "POST"}),
        client.post("/api/probe/change", headers={"Origin": TEST_ORIGIN}),
    ):
        assert not [h for h in r.headers if h.lower().startswith("access-control-")]


@pytest.mark.parametrize("path", ["/api/health", "/api/probe/read", "/api/session", "/no-such-page"])
def test_answers_carry_the_strict_policy(client, path):
    r = client.get(path)
    assert r.headers["content-security-policy"] == rc.API_CSP
    assert r.headers["x-content-type-options"] == "nosniff"
    assert client.post("/api/probe/change").headers["content-security-policy"] == rc.API_CSP


def test_internal_is_left_to_the_service_identities(client):
    r = client.post("/internal/v1/messages", headers={"Origin": "https://evil.example"}, json={})
    assert r.status_code == 401  # refused by the service identity check, not by these checks
    assert r.json() != {"detail": "request refused"}
    assert "content-security-policy" not in r.headers


# ---- the setting ---------------------------------------------------------------------------------------------------


def _with_origin(value: str, environment: str = "test") -> Settings:
    return Settings(environment=environment, database_url="unused", migration_database_url="", app_role="x",
                    public_origin=value)


def test_the_service_does_not_start_without_its_origin():
    engine = create_engine("postgresql://unused@localhost/unused")
    with pytest.raises(RuntimeError, match="SUPPORT_PUBLIC_ORIGIN is not set"):
        create_app(_with_origin(""), engine)


@pytest.mark.parametrize("value, environment", [
    ("support.example.com", "test"),
    ("https://support.example.com/", "test"),
    ("https://support.example.com/app", "test"),
    ("https://support.example.com?x=1", "test"),
    ("https://user@support.example.com", "test"),
    ("ftp://support.example.com", "test"),
    ("https://Support.example.com", "test"),
    ("https://support.example.com:notaport", "test"),
    ("https://support.example.com:65536", "test"),
    ("https://support.example.com:443", "test"),
    ("http://localhost:80", "development"),
    ("https://support.example.com:058443", "test"),
    ("https://support.example.com:", "test"),
    ("https://[::1", "test"),
    ("https://support.example.com#x", "test"),
    ("http://support.example.com", "production"),
    ("http://support.example.com", "staging"),
])
def test_a_malformed_origin_stops_the_start(value, environment):
    with pytest.raises(RuntimeError, match="SUPPORT_PUBLIC_ORIGIN"):
        rc.public_origin(value, environment)


def test_a_plain_origin_is_accepted():
    assert rc.public_origin("https://support.example.com", "production") == "https://support.example.com"
    assert rc.public_origin("http://localhost:5173", "development") == "http://localhost:5173"
    assert rc.public_origin(TEST_ORIGIN, "test") == TEST_ORIGIN
    assert rc.public_origin("https://[::1]:8443", "production") == "https://[::1]:8443"


# ---- no GET route writes ---------------------------------------------------------------------------------------


def _writes(engine) -> list[str]:
    seen: list[str] = []

    @event.listens_for(engine, "before_cursor_execute")
    def record(conn, cursor, statement, parameters, context, executemany):
        if re.match(r"\s*(INSERT|UPDATE|DELETE|MERGE|TRUNCATE)\b", statement, flags=re.IGNORECASE):
            seen.append(statement.split(None, 3)[:3][-1])

    return seen


def _fill(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "x", path)


# What each current GET route answers to a valid signed-in request, so the handler surely ran. A new GET route must
# be added here (with a valid request) or the test fails.
SIGNED_IN_ANSWERS = {
    "/api/agreements/cover": 200,
    "/api/agreements/owners": 200,
    "/api/agreements/{agreement_id}": 200,
    "/api/agreements/{agreement_id}/end": 403,  # needs the release right
    "/api/agreements/{agreement_id}/files": 200,
    "/api/agreements/{agreement_id}/lines/suggestion": 422,  # the agreement here is not active
    "/api/agreements/{agreement_id}/page": 200,
    "/api/agreements/{agreement_id}/release": 200,
    "/api/agreements/{agreement_id}/sla": 200,
    "/api/dashboard": 200,
    "/api/dashboard/contracts": 200,
    "/api/desk/clients/{client_id}/tickets": 200,
    "/api/desk/sites/{site_id}/tickets": 404,  # no such site here
    "/api/desk/products": 200,
    "/api/desk/ticket-form/{client_id}": 200,
    "/api/desk/tickets/{ticket_id}": 404,  # no such ticket here
    "/api/contracts/hourly-rates": 403,  # pricing people only
    "/api/desk/tickets/{ticket_id}/offers": 404,  # no such ticket here
    "/api/desk/tickets/{ticket_id}/thread": 404,  # no such ticket here
    "/api/desk/tickets/{ticket_id}/sessions": 404,  # the same
    "/api/desk/tickets/{ticket_id}/report": 404, "/api/desk/tickets/{ticket_id}/fault-choices": 404,  # the same
    "/api/desk/decisions": 403, "/api/desk/trusted-clients": 403,
    "/api/desk/faults": 200, "/api/desk/faults/{fault_id}": 404,  # no such fault here
    "/api/desk/tickets/{ticket_id}/choices": 404, "/api/desk/tickets/{ticket_id}/same-client": 404,  # the same
    "/api/desk/products/{product_id}/releases": 404,  # no such product here
    "/api/desk/sites/{site_id}/systems": 404,  # no such site here
    "/api/desk/sites": 200, "/api/desk/systems/{system_id}/history": 404,  # no such system here
    "/api/agreements/clients": 200,
    "/api/grace": 403,  # these two need the release right, which the person here lacks
    "/api/manager-decisions": 403,
    "/api/billing": 200,
    "/api/billing/contracts/{agreement_id}": 200,
    "/api/billing/payers/{client_id}/unpaid": 200,
    "/api/billing/requests/{request_id}": 404,  # no refused request here
    "/api/clients/{client_id}": 200,
    "/api/contracts/clients/{client_id}/cover": 200,
    "/api/contracts/import/template": 200,
    "/api/distributors": 200,
    "/api/distributors/{client_id}": 200,
    "/api/contracts/waiting": 403,  # a manager's list; the test person is not one
    "/api/health": 200,
    "/api/health/ready": 200,
    "/api/products": 200,
    "/api/renewals": 200, "/api/renewals/prepare": 422,
    "/api/session": 200,
    "/api/session/start": 302,
    "/api/requests": 403,  # needs the release right and both read rights
    "/api/sla": 200,
    "/api/time-zones": 200,
    "/contracts": 200,
    "/contracts/{path:path}": 200,
    "/desk": 200,
    "/desk/{path:path}": 200,
}


QUERIES = {
    "/api/session/start": {"next": "/desk"},
    "/api/agreements/{agreement_id}/lines/suggestion": {"product_id": "x"},
    "/api/agreements/cover": {"client_id": "x", "start_date": "2027-01-01", "end_date": "2027-12-31"},
    "/api/dashboard/contracts": {"show": "covered"},
}


@pytest.fixture()
def built_pages(tmp_path):
    (tmp_path / "contracts.html").write_text("<!doctype html><title>contracts</title>")
    (tmp_path / "desk.html").write_text("<!doctype html><title>desk</title>")
    return tmp_path


def test_no_get_route_writes_except_the_listed_sign_in_ones(app_engine, sign_in, hrflow, built_pages, db):  # noqa: F811
    _client(db, "Example Hospital", id=_fill("{client_id}"))
    db.add(Agreement(id=_fill("{agreement_id}"), number="T-1", client_id=_fill("{client_id}"), created_by="u-1001"))
    db.commit()
    app = create_app(_settings(), app_engine, sign_in=sign_in, pages_dir=built_pages)
    writes = _writes(app_engine)
    signed_in = _browser(app)
    _sign_in(signed_in, hrflow, person=dict(MONA, permissions=[*MONA["permissions"], "contracts.client.read", "contracts.client.write",
                                                  "contracts.agreement.read", "contracts.agreement.write",
                                                  "desk.ticket.read", "desk.ticket.write"]))
    assert writes, "the sign-in callback writes the session: the detector must see it"

    routes = [r.path for r in app.routes if isinstance(r, APIRoute) and "GET" in r.methods
              and not r.path.startswith("/internal/")]
    assert {("GET", p) for p in routes} >= rc.GET_ROUTES_THAT_WRITE
    reads = [p for p in routes if ("GET", p) not in rc.GET_ROUTES_THAT_WRITE]
    assert sorted(reads) == sorted(SIGNED_IN_ANSWERS), "a GET route was added or removed: list its answer above"
    for path in reads:
        writes.clear()
        r = signed_in.get(_fill(path), params=QUERIES.get(path))
        assert r.status_code == SIGNED_IN_ANSWERS[path], f"GET {path} did not run as expected"
        assert writes == [], f"GET {path} wrote to the database"

        writes.clear()
        _browser(app).get(_fill(path))
        assert writes == [], f"GET {path} wrote to the database when signed out"
