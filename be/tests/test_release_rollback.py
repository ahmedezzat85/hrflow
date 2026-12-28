"""A release that changed the database can be rolled back (DEP-1): the app never migrates when it starts, the separate
migration step is all-or-nothing, and an older version runs on a newer database."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text

import db as db_module

ROOT = Path(__file__).resolve().parents[2]
PROD = ROOT / "deploy" / "prod"


def _read(*parts):
    return ROOT.joinpath(*parts).read_text(encoding="utf-8")


# ---- The migration step ----------------------------------------------------------------------------------------------

MIGRATION = """
from alembic import op
revision = "{rev}"
down_revision = {down}
branch_labels = depends_on = None
def upgrade():
    op.execute("CREATE TABLE t_{rev} (id INTEGER)")
def downgrade():
    pass
"""


@pytest.fixture
def app_dir(tmp_path):
    """A small app with its own migrations, laid out like /app in the image."""
    versions = tmp_path / "app" / "migrations" / "versions"
    versions.mkdir(parents=True)
    app = tmp_path / "app"
    url = f"sqlite:///{(tmp_path / 'app.db').as_posix()}"
    (app / "config.py").write_text(f"class Config:\n    DATABASE_URL = {url!r}\n", encoding="utf-8")
    (app / "alembic.ini").write_text("[alembic]\nscript_location = migrations\n", encoding="utf-8")
    (app / "migrations" / "env.py").write_text(
        "from alembic import context\nfrom sqlalchemy import create_engine\nfrom config import Config\n"
        "with create_engine(Config.DATABASE_URL).connect() as c:\n"
        "    context.configure(connection=c)\n"
        "    with context.begin_transaction():\n        context.run_migrations()\n", encoding="utf-8")
    (versions / "one.py").write_text(MIGRATION.format(rev="one", down=None), encoding="utf-8")
    (versions / "two.py").write_text(MIGRATION.format(rev="two", down="'one'"), encoding="utf-8")
    return app, url


def _migrate(app, *args):
    return subprocess.run([sys.executable, str(PROD / "scripts" / "migrate.py"), *args], capture_output=True, text=True,
                          env=dict(os.environ, HRFLOW_APP_DIR=str(app)))


def _revision(url):
    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            return conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    finally:
        engine.dispose()


def test_migrate_upgrades_and_can_run_again(app_dir):
    app, url = app_dir
    for _ in range(2):
        done = _migrate(app)
        assert done.returncode == 0, done.stderr
        assert _revision(url) == "two"


def test_only_going_back_accepts_a_newer_database(app_dir):
    app, url = app_dir
    assert _migrate(app).returncode == 0
    (app / "migrations" / "versions" / "two.py").unlink()  # the older version does not know "two"
    refused = _migrate(app)
    assert refused.returncode == 3 and "REFUSED" in refused.stderr
    assert _migrate(app, "--allow-newer").returncode == 0
    assert _revision(url) == "two"


# ---- The app and its health check ------------------------------------------------------------------------------------

@pytest.fixture
def stamped(tmp_path):
    url = f"sqlite:///{(tmp_path / 'health.db').as_posix()}"
    db_module.reset_engine_for_testing(url)

    def stamp(revision):
        with db_module.get_engine().begin() as conn:
            conn.execute(text("CREATE TABLE IF NOT EXISTS alembic_version (version_num VARCHAR(255))"))
            conn.execute(text("DELETE FROM alembic_version"))
            conn.execute(text("INSERT INTO alembic_version VALUES (:r)"), {"r": revision})

    yield stamp
    db_module.reset_engine_for_testing(None)


def test_health_waits_for_migrations_but_accepts_a_newer_database(stamped):
    stamped("0058_value_checks")
    assert db_module.check_schema_version(db_module.get_engine()) == "behind"
    assert db_module.database_problem() == "database update pending"
    stamped("9999_from_a_later_release")
    assert db_module.check_schema_version(db_module.get_engine()) == "newer"
    assert db_module.database_problem() is None


def test_health_answers_503_without_details_when_the_database_is_gone(app_client):
    assert app_client.get("/api/health").status_code == 200
    db_module.reset_engine_for_testing("sqlite:////no/such/folder/private-name.db")
    response = app_client.get("/api/health")
    assert response.status_code == 503
    assert response.json() == {"status": "database unavailable"}


# ---- The production files --------------------------------------------------------------------------------------------

def _service(name):
    compose = _read("deploy", "prod", "docker-compose.yml")
    return re.search(rf"\n  {name}:\n(.*?)(?=\n  [a-z]+:\n|\n[a-z]+:\n)", compose, flags=re.S).group(1)


def test_starting_the_app_never_migrates():
    entrypoint = _read("deploy", "prod", "scripts", "entrypoint.sh")
    assert "alembic" not in entrypoint
    # Compose repeats the command, because images up to v1.4.17 migrate in their own entrypoint.
    started = json.loads(re.search(r"entrypoint: (\[.*\])", _service("app")).group(1))
    in_image = entrypoint.split("\nexec ", 1)[1].replace("\\\n", " ").replace('"', "").split()
    assert started == in_image


def test_the_migration_step_never_starts_by_itself():
    migrate = _service("migrate")
    assert "profiles: [migrate]" in migrate
    assert 'entrypoint: ["python", "/migrate.py"]' in migrate


def test_only_final_versions_reach_production():
    workflow = _read(".github", "workflows", "deploy-prod.yml")
    assert "tags: ['v[0-9]+.[0-9]+.[0-9]+']" in workflow
    pattern = re.search(r"grep -Eq '([^']+)'", workflow).group(1)
    script = re.search(r"ValidatePattern\('([^']+)'\)", _read("deploy", "prod", "scripts", "deploy.ps1")).group(1)
    for rule in (pattern, script):
        assert re.match(rule, "v1.4.18")
        assert not re.match(rule, "v1.4.18-rc.1")
        assert not re.match(rule, "v1.4.18.1")


# ---- The migrations --------------------------------------------------------------------------------------------------

# Required columns that get their value in another way when an earlier release adds a row.
FILLED_BY_POSTGRESQL = {"users.public_id", "finance_products.public_id"}  # migrations 0100 and 0101


def test_an_earlier_release_can_still_add_rows(tmp_path):
    """After a rollback the old code leaves out every column it does not know, so each needs a default or NULL."""
    url = f"sqlite:///{(tmp_path / 'columns.db').as_posix()}"

    def columns_at(revision):
        done = subprocess.run([sys.executable, "-m", "alembic", "upgrade", revision], cwd=ROOT / "be",
                              env=dict(os.environ, DATABASE_URL=url), capture_output=True, text=True)
        assert done.returncode == 0, done.stderr[-1500:]
        engine = create_engine(url)
        try:
            found = inspect(engine)
            return {t: {c["name"]: c for c in found.get_columns(t)} for t in found.get_table_names()}
        finally:
            engine.dispose()

    before = columns_at("0093_vendor_default_taxable")  # v1.4.17, the last release that migrated at start
    after = columns_at("head")
    blocking = {f"{table}.{name}" for table in before.keys() & after.keys() for name, c in after[table].items()
                if name not in before[table] and not c["nullable"] and c["default"] is None}
    assert blocking <= FILLED_BY_POSTGRESQL, "Give these columns a server_default, or make them required in a later release"
