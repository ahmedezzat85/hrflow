from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.config import Settings
from app.main import create_app
from tests.origins import TEST_ORIGIN


def _settings(url: str) -> Settings:
    return Settings(environment="test", public_origin=TEST_ORIGIN, database_url=url, migration_database_url="", app_role="unused")


def test_health_reports_up(app_engine, migrated):
    client = TestClient(create_app(_settings(migrated.app_url), app_engine))
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "service": "support"}


def test_ready_when_schema_matches_code(app_engine, migrated):
    from app.migrate import head_revision

    r = TestClient(create_app(_settings(migrated.app_url), app_engine)).get("/api/health/ready")
    assert r.status_code == 200
    assert r.json()["schema"] == head_revision()


def test_not_ready_while_migrations_pending(pg):
    """A database that was never migrated keeps the service not-ready; the service does not migrate itself."""
    # A fresh database, so the result does not depend on whether another test already migrated the main one.
    admin = create_engine(pg.admin_url, isolation_level="AUTOCOMMIT")
    fresh = pg.name + "_fresh"
    with admin.connect() as c:
        c.execute(text(f"CREATE DATABASE {fresh} OWNER {pg.owner}"))
    try:
        engine = create_engine(pg.url(pg.owner, pg.owner_password, fresh))
        r = TestClient(create_app(_settings("unused"), engine)).get("/api/health/ready")
        assert r.status_code == 503
        assert r.json() == {"status": "not ready", "reason": "migrations pending"}
        with engine.connect() as c:
            schemas = c.execute(text("SELECT count(*) FROM information_schema.schemata WHERE schema_name='desk'"))
            assert schemas.scalar() == 0, "the service must never create its own schema at start"
        engine.dispose()
    finally:
        with admin.connect() as c:
            c.execute(text(f"DROP DATABASE IF EXISTS {fresh} WITH (FORCE)"))
        admin.dispose()


def test_not_ready_when_database_unreachable(migrated):
    engine = create_engine(migrated.url(migrated.app, "wrong-password"))
    r = TestClient(create_app(_settings("unused"), engine)).get("/api/health/ready")
    assert r.status_code == 503
    assert r.json()["reason"] == "database unavailable"
