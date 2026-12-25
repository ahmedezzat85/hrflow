"""BASE-4: every log line carries a correlation id, and logs hold no tokens or personal details."""
import base64
import io
import json
import logging

from fastapi.testclient import TestClient

from platform_kit import context
from platform_kit.logs import configure_logging, redact
from app.config import Settings
from app.main import create_app

# A made-up token with the shape of a JWT, built here so no token-like text is stored in the repository.
_FAKE_JWT = ".".join(base64.urlsafe_b64encode(p.encode()).decode().rstrip("=") for p in (
    '{"alg":"none"}', '{"sub":"u-1001"}', "not-a-signature"))

SECRETS = [
    _FAKE_JWT,
    "Bearer abcdefghijklmnop123",
    "jane.doe@example.com",
    "+20 100 555 1234",
    "01005551234",
    "password=hunter22",
    "postgresql://support_app:s3cret-pw@db:5432/support",
]


def _capture():
    stream = io.StringIO()
    configure_logging("support-test", "INFO", stream)
    return stream


def _lines(stream):
    return [json.loads(line) for line in stream.getvalue().splitlines() if line.strip()]


def test_redact_removes_each_kind_of_secret():
    for secret in SECRETS:
        out = redact(f"value: {secret} end")
        assert "end" in out
        for piece in (_FAKE_JWT.split(".")[1], "abcdefghijklmnop123", "jane.doe", "555", "hunter22", "s3cret-pw"):
            assert piece not in out, (secret, out)


def test_redact_keeps_dates_amounts_and_ids():
    text = "on 2026-12-25 invoice 123456 amount 1500.0000 id 3f2b9c1e"
    assert redact(text) == text


def test_log_lines_hold_no_secrets_even_when_code_passes_them():
    stream = _capture()
    log = logging.getLogger("app.example")
    for secret in SECRETS:
        log.info("received %s from caller", secret)
    try:
        raise ValueError("bad login for jane.doe@example.com with token=abc123secret")
    except ValueError:
        log.exception("failed")
    dump = stream.getvalue()
    for piece in (_FAKE_JWT.split(".")[1], "abcdefghijklmnop123", "jane.doe", "555 1234", "5551234", "hunter22", "s3cret-pw",
                  "abc123secret"):
        assert piece not in dump, piece


def test_requests_carry_a_correlation_id_and_log_no_query_or_headers(app_engine, migrated):
    settings = Settings(environment="test", database_url=migrated.app_url, migration_database_url="", app_role="x")
    client = TestClient(create_app(settings, app_engine))
    stream = _capture()  # after create_app, which configures logging itself

    r = client.get("/api/health?email=jane.doe@example.com&token=abc", headers={
        "Authorization": "Bearer abcdefghijklmnop123", "X-Correlation-Id": "caller-chosen-id-01"})
    assert r.headers["x-correlation-id"] == "caller-chosen-id-01"
    r2 = client.get("/api/health", headers={"X-Correlation-Id": "bad id\nwith newline"})
    assert r2.headers["x-correlation-id"] != "bad id\nwith newline" and len(r2.headers["x-correlation-id"]) == 32

    lines = [l for l in _lines(stream) if l.get("event") == "request"]
    assert len(lines) == 2
    assert lines[0]["correlation_id"] == "caller-chosen-id-01"
    assert lines[0]["path"] == "/api/health" and lines[0]["status"] == 200
    dump = stream.getvalue()
    assert "jane.doe" not in dump and "abcdefghijklmnop" not in dump and "token=abc" not in dump


def test_log_lines_name_the_actor():
    stream = _capture()
    token = context.set_actor(context.Actor(kind="service", person_id="u-7", service="hrflow"))
    try:
        logging.getLogger("app.example").info("synced")
    finally:
        context.reset_actor(token)
    line = _lines(stream)[-1]
    assert line["actor"] == {"kind": "service", "person_id": "u-7", "service": "hrflow"}
