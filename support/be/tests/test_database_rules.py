"""The database rules from BASE-1: separate logins, one schema per module, no schema changes at run time."""
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError, ProgrammingError

from app.db import MODULE_SCHEMAS


def test_runtime_login_cannot_connect_to_the_hrflow_database(migrated):
    engine = create_engine(migrated.url(migrated.app, migrated.app_password, migrated.hrflow_db))
    with pytest.raises(OperationalError, match="permission denied"):
        with engine.connect():
            pass
    engine.dispose()


def test_each_module_has_its_own_schema(app_engine):
    with app_engine.connect() as c:
        found = set(c.execute(text("SELECT schema_name FROM information_schema.schemata")).scalars())
    assert set(MODULE_SCHEMAS) <= found


@pytest.mark.parametrize("schema", list(MODULE_SCHEMAS) + ["public"])
def test_runtime_login_cannot_change_the_schema(app_engine, schema):
    with app_engine.connect() as c:
        with pytest.raises(ProgrammingError, match="permission denied"):
            c.execute(text(f"CREATE TABLE {schema}.not_allowed (id int)"))


def test_alembic_version_is_kept_in_the_service_schema(app_engine):
    with app_engine.connect() as c:
        assert c.execute(text("SELECT to_regclass('public.alembic_version')")).scalar() is None
        assert c.execute(text("SELECT to_regclass('service.alembic_version')")).scalar() is not None


def test_migrations_can_be_rerun_and_rolled_back(migrated):
    """Running the step twice changes nothing, and the first migration can be undone and redone."""
    from alembic import command

    from app.migrate import alembic_config, upgrade

    upgrade(migrated.owner_url)
    cfg = alembic_config(migrated.owner_url)
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
