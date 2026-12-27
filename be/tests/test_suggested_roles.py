"""SIGN-1c: the four suggested app roles added by migration 0098_suggested_app_roles. All data is made up."""
import importlib.util
import os
import re

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker

from tests.test_app_role import PG_ADMIN_URL, _alembic_cfg, _grant, _role_keys, _throwaway_pg

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PLAN = os.path.join(BASE_DIR, "..", "docs", "platform", "m2-story-plans.md")
NAMES = {"Agent": "Support agent", "Manager": "Support manager", "Officer": "Contracts officer", "Viewer": "Viewer"}
REVISION = "0098_suggested_app_roles"
PREVIOUS = "0097_role_area"


def _migration_module():
    path = os.path.join(BASE_DIR, "migrations", "versions", f"{REVISION}.py")
    spec = importlib.util.spec_from_file_location("m0098", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _plan_table():
    """Role name -> keys, read from the approved table in the story plan (SIGN-1a)."""
    with open(PLAN, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith("| Key | Allows | Agent |"))
    columns = [c.strip() for c in lines[start].strip("|").split("|")][2:]
    roles = {NAMES[c]: set() for c in columns}
    for line in lines[start + 2:]:
        if not line.startswith("| `"):
            break
        cells = [c.strip() for c in line.strip("|").split("|")]
        key = re.sub(r"`", "", cells[0])
        for column, cell in zip(columns, cells[2:]):
            if cell == "Yes":
                roles[NAMES[column]].add(key)
    return roles


def _roles(conn):
    return {r.name: r for r in conn.execute(sa.text(
        "SELECT id, name, area, is_locked, system_key, description FROM roles"))}


def test_suggested_roles_follow_the_plan_and_the_catalog():
    from core.access_service import _check_role_area_keys
    from core.permission_catalog import CATALOG, closure
    m = _migration_module()
    plan = _plan_table()
    assert {n: set(keys) for n, (_d, keys) in m.SUGGESTED_ROLES.items()} == plan
    app_keys = {p.key: p.description for p in CATALOG if p.key.startswith(("contracts.", "desk."))}
    assert m.KEY_DESCRIPTIONS == app_keys
    for name, keys in plan.items():
        assert closure(keys) == keys, name
        _check_role_area_keys("apps", keys)


def _check_upgrade(url, cfg):
    from alembic import command
    command.upgrade(cfg, "head")
    engine = sa.create_engine(url)
    try:
        with engine.connect() as conn:
            roles = _roles(conn)
            for name, keys in _plan_table().items():
                role = roles[name]
                assert (role.area, bool(role.is_locked), role.system_key) == ("apps", False, None)
                assert _role_keys(conn, role.id) == keys
                assert conn.execute(sa.text("SELECT COUNT(*) FROM user_roles WHERE role_id = :r"),
                                    {"r": role.id}).scalar() == 0
    finally:
        engine.dispose()


def test_four_app_roles_with_their_permissions_and_no_users_sqlite(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'suggested.db'}"
    _check_upgrade(url, _alembic_cfg(url, monkeypatch))


@pytest.mark.skipif(not PG_ADMIN_URL, reason="needs a throwaway PostgreSQL server (HRFLOW_TEST_PG_ADMIN_URL)")
def test_four_app_roles_on_throwaway_postgresql(monkeypatch):
    with _throwaway_pg(monkeypatch) as (url, cfg):
        _check_upgrade(url, cfg)
        _check_downgrade(url, cfg)


def test_a_name_clash_changes_nothing(tmp_path, monkeypatch):
    from alembic import command
    url = f"sqlite:///{tmp_path / 'clash.db'}"
    cfg = _alembic_cfg(url, monkeypatch)
    command.upgrade(cfg, PREVIOUS)
    engine = sa.create_engine(url)
    try:
        with engine.begin() as conn:
            conn.execute(sa.text("INSERT INTO roles (name, is_locked, description, area) "
                                 "VALUES ('Viewer', false, 'Made-up HRFlow viewer', 'hrflow')"))
            viewer_id = conn.execute(sa.text("SELECT id FROM roles WHERE name = 'Viewer'")).scalar()
            _grant(conn, viewer_id, "hr.employee.read")
        command.upgrade(cfg, REVISION)
        with engine.connect() as conn:
            roles = _roles(conn)
            assert (roles["Viewer"].id, roles["Viewer"].area, roles["Viewer"].description) == (
                viewer_id, "hrflow", "Made-up HRFlow viewer")
            assert _role_keys(conn, viewer_id) == {"hr.employee.read"}
            assert {"Support agent", "Support manager", "Contracts officer"} <= set(roles)
        # Going back leaves the administrator's own 'Viewer' alone.
        command.downgrade(cfg, PREVIOUS)
        with engine.connect() as conn:
            roles = _roles(conn)
            assert "Viewer" in roles and _role_keys(conn, viewer_id) == {"hr.employee.read"}
            assert not {"Support agent", "Support manager", "Contracts officer"} & set(roles)
    finally:
        engine.dispose()


def test_a_deleted_role_stays_deleted_after_a_restart(tmp_path, monkeypatch):
    from alembic import command
    from core.access_service import AccessService
    from core.role_seed import sync_catalog
    url = f"sqlite:///{tmp_path / 'restart.db'}"
    command.upgrade(_alembic_cfg(url, monkeypatch), "head")
    engine = sa.create_engine(url)
    Session = sessionmaker(bind=engine)
    try:
        with Session() as db:
            agent_id = _roles(db.connection())["Support agent"].id
            AccessService(db).delete_role(agent_id, "admin@example.test")
            db.commit()
            manager_id = _roles(db.connection())["Support manager"].id
            # An administrator may also change a suggested role.
            db.execute(sa.text("DELETE FROM role_permissions WHERE role_id = :r AND permission_id = "
                               "(SELECT id FROM permissions WHERE key = 'desk.file.purge')"), {"r": manager_id})
            db.commit()
        with Session() as db:  # what every start runs for roles
            sync_catalog(db)
            db.commit()
        with engine.connect() as conn:
            roles = _roles(conn)
            assert "Support agent" not in roles
            assert "desk.file.purge" not in _role_keys(conn, manager_id)
            assert {"Support manager", "Contracts officer", "Viewer"} <= set(roles)
    finally:
        engine.dispose()


def _check_downgrade(url, cfg):
    """Downgrade removes only untouched suggested roles that nobody holds."""
    from alembic import command
    engine = sa.create_engine(url)
    try:
        with engine.begin() as conn:
            roles = _roles(conn)
            conn.execute(sa.text("INSERT INTO users (id, email, public_id) VALUES "
                                 "(901, 'agent.person@example.test', '00000000-0000-4000-8000-000000000901')"))
            conn.execute(sa.text("INSERT INTO user_roles (user_id, role_id, area) VALUES (901, :r, 'apps')"),
                         {"r": roles["Support agent"].id})
            conn.execute(sa.text("DELETE FROM role_permissions WHERE role_id = :r AND permission_id = "
                                 "(SELECT id FROM permissions WHERE key = 'desk.file.purge')"),
                         {"r": roles["Support manager"].id})
        command.downgrade(cfg, PREVIOUS)
        with engine.connect() as conn:
            left = set(_roles(conn))
            assert {"Support agent", "Support manager"} <= left
            assert not {"Contracts officer", "Viewer"} & left
            assert conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar() == PREVIOUS
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            # The kept ones are not touched again; the removed ones come back as suggested.
            roles = _roles(conn)
            assert "desk.file.purge" not in _role_keys(conn, roles["Support manager"].id)
            assert {"Contracts officer", "Viewer"} <= set(roles)
    finally:
        engine.dispose()


def test_downgrade_removes_only_untouched_unassigned_roles_sqlite(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'down.db'}"
    cfg = _alembic_cfg(url, monkeypatch)
    _check_upgrade(url, cfg)
    _check_downgrade(url, cfg)
