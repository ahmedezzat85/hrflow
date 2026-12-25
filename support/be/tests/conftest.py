"""Test set-up on a real PostgreSQL server, with made-up data only.

SUPPORT_TEST_ADMIN_URL points at a throwaway server (the CI service container, or a local test container).
Each test run creates its own logins and databases with random names and passwords, and drops them afterwards.
It never uses a database that already exists.
"""
import os
import secrets
from dataclasses import dataclass

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url

from platform_kit.db import make_engine


@dataclass
class TestDatabase:
    admin_url: str
    name: str
    owner: str
    owner_password: str
    app: str
    app_password: str
    hrflow_db: str

    def url(self, user: str, password: str, database: str | None = None) -> str:
        return (
            make_url(self.admin_url)
            .set(username=user, password=password, database=database or self.name)
            .render_as_string(hide_password=False)
        )

    @property
    def owner_url(self) -> str:
        return self.url(self.owner, self.owner_password)

    @property
    def app_url(self) -> str:
        return self.url(self.app, self.app_password)


def _admin_engine(url: str) -> Engine:
    return create_engine(url, isolation_level="AUTOCOMMIT")


@pytest.fixture(scope="session")
def pg() -> TestDatabase:
    admin_url = os.getenv("SUPPORT_TEST_ADMIN_URL")
    if not admin_url:
        pytest.skip("SUPPORT_TEST_ADMIN_URL is not set: these tests need a throwaway PostgreSQL server")
    tag = secrets.token_hex(4)
    db = TestDatabase(
        admin_url=admin_url,
        name=f"support_test_{tag}",
        owner=f"support_owner_{tag}",
        owner_password=secrets.token_urlsafe(16),
        app=f"support_app_{tag}",
        app_password=secrets.token_urlsafe(16),
        hrflow_db=f"hrflow_test_{tag}",
    )
    admin = _admin_engine(admin_url)
    with admin.connect() as c:
        # Same shape as deploy/test/postgres-init: one database and owner per service, no access for PUBLIC.
        c.execute(text(f"CREATE ROLE {db.owner} LOGIN PASSWORD :p NOSUPERUSER NOCREATEDB NOCREATEROLE"),
                  {"p": db.owner_password})
        c.execute(text(f"CREATE ROLE {db.app} LOGIN PASSWORD :p NOSUPERUSER NOCREATEDB NOCREATEROLE"),
                  {"p": db.app_password})
        c.execute(text(f"CREATE DATABASE {db.name} OWNER {db.owner}"))
        c.execute(text(f"REVOKE ALL ON DATABASE {db.name} FROM PUBLIC"))
        c.execute(text(f"GRANT CONNECT ON DATABASE {db.name} TO {db.app}"))
        c.execute(text(f"CREATE DATABASE {db.hrflow_db}"))
        c.execute(text(f"REVOKE ALL ON DATABASE {db.hrflow_db} FROM PUBLIC"))
    os.environ["SUPPORT_APP_ROLE"] = db.app
    try:
        yield db
    finally:
        with admin.connect() as c:
            for name in (db.name, db.hrflow_db):
                c.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
            for role in (db.app, db.owner):
                c.execute(text(f"DROP ROLE IF EXISTS {role}"))
        admin.dispose()


@pytest.fixture(scope="session")
def migrated(pg: TestDatabase) -> TestDatabase:
    from app.migrate import upgrade

    upgrade(pg.owner_url)
    return pg


@pytest.fixture()
def app_engine(migrated: TestDatabase):
    engine = make_engine(migrated.app_url, application_name="support-tests")
    yield engine
    engine.dispose()
