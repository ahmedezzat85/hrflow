"""SIGN-6a: the built Contracts and Support Desk pages are served next to the API, on the same hostname."""
import json
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.config import Settings
from app.main import create_app
from app.request_checks import PAGE_CSP
from tests.origins import TEST_ORIGIN
from tools import export_openapi

FE = os.path.join(os.path.dirname(__file__), "..", "..", "fe")


def _client(pages_dir) -> TestClient:
    settings = Settings(environment="test", database_url="unused", migration_database_url="", app_role="unused",
                        public_origin=TEST_ORIGIN)
    # Never connects: these routes do not use the database.
    return TestClient(create_app(settings, create_engine("postgresql://unused@localhost/unused"), pages_dir=pages_dir))


@pytest.fixture
def built(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "contracts.html").write_text("<!doctype html><title>contracts page</title>")
    (tmp_path / "desk.html").write_text("<!doctype html><title>desk page</title>")
    (tmp_path / "assets" / "app-1a2b3c.js").write_text("console.log(1)")
    return tmp_path


@pytest.mark.parametrize(
    "path, page",
    [("/contracts", "contracts"), ("/contracts/", "contracts"), ("/contracts/clients/42", "contracts"),
     ("/desk", "desk"), ("/desk/tickets/7", "desk")],
)
def test_each_app_path_returns_its_page(built, path, page):
    r = _client(built).get(path)
    assert r.status_code == 200
    assert f"{page} page" in r.text
    assert r.headers["content-type"].startswith("text/html")


@pytest.mark.parametrize("query", ["?_name=desk", "?name=desk&path=desk", "?_name=../secret"])
def test_query_values_never_change_the_entry_page(built, query):
    client = _client(built)
    for path in ("/contracts", "/contracts/x"):
        r = client.get(path + query)
        assert r.status_code == 200
        assert "contracts page" in r.text


def test_pages_are_never_cached_and_cannot_be_framed(built):
    h = _client(built).get("/desk").headers
    assert h["cache-control"] == "no-cache"
    assert "frame-ancestors 'none'" in h["content-security-policy"]
    assert "script-src 'self'" in h["content-security-policy"]
    assert h["content-security-policy"] == PAGE_CSP
    assert h["x-frame-options"] == "DENY"
    assert h["x-content-type-options"] == "nosniff"


def test_built_files_are_cached_for_long(built):
    r = _client(built).get("/assets/app-1a2b3c.js")
    assert r.status_code == 200
    assert r.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert _client(built).get("/assets/missing.js").status_code == 404


def test_no_file_outside_the_build_is_served(built, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside") / "secret.txt"
    outside.write_text("not for browsers")
    client = _client(built)
    for path in ("/assets/../contracts.html", "/assets/%2e%2e/%2e%2e/secret.txt", f"/assets/{outside}"):
        r = client.get(path)
        assert "not for browsers" not in r.text


def test_without_a_build_pages_answer_404_and_the_api_still_works(tmp_path):
    client = _client(tmp_path)
    assert client.get("/contracts").status_code == 404
    assert client.get("/desk/x").status_code == 404
    assert client.get("/assets/x.js").status_code == 404
    assert client.get("/api/health").status_code == 200


def test_pages_do_not_cover_the_api_or_internal(built):
    client = _client(built)
    assert client.get("/api/health").json() == {"status": "ok", "service": "support"}
    assert client.get("/").status_code == 404
    assert "page" not in client.get("/internal/v1/anything").text


def test_browser_schema_has_only_api_paths():
    paths = export_openapi.browser_schema()["paths"]
    assert paths and all(p.startswith("/api/") for p in paths)
    assert not any(p.startswith(("/contracts", "/desk", "/assets")) for p in paths)


def test_committed_schema_matches_the_backend():
    """The same check as `npm run api:check`, first step: support/fe/openapi.json is what the backend builds now."""
    with open(os.path.join(FE, "openapi.json"), encoding="utf-8") as fh:
        assert json.loads(fh.read()) == json.loads(export_openapi.render())
