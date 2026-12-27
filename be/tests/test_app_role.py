"""
be/tests/test_app_role.py
SIGN-1b: a second, optional app role for Contracts and Support Desk next to the HRFlow role
(D-077 decision 1, docs/platform/m2-story-plans.md).

- a Finance user gains, changes and loses an app role while the Finance role stays untouched;
- two roles of one area are refused by the database; a role cannot sit in the other area's slot;
- a role with keys of the wrong area is refused with 422, on create and on update;
- the old protections stay: no change to your own access, the last Super Admin stays,
  an external user keeps at least one role of either area;
- both roles' permissions are combined at sign-in;
- the migration keeps every current role, and its downgrade refuses while anyone holds two roles
  (SQLite always; PostgreSQL when HRFLOW_TEST_PG_ADMIN_URL points at a throwaway server).
All people and addresses are made up.
"""
import os
import uuid

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError

from conftest import add_test_user, create_test_user
from core.permissions import resolve_access
from core.rbac_models import RoleDB, UserRoleDB
from db import get_db_context


def _new_role(client, admin, name, keys, area=None):
    body = {"name": name, "description": "made-up test role", "permissions": keys}
    if area:
        body["area"] = area
    return client.post("/api/access/roles", json=body, cookies=admin)


def _user_row(client, admin, user_id):
    rows = client.get("/api/access/users", cookies=admin).json()
    return next(r for r in rows if r["id"] == user_id)


def _finance_user(email="finance.person@example.test", employee_id=4101):
    with get_db_context() as db:
        return add_test_user(db, email, role_key="financial_admin", employee_id=employee_id, name="Nadia Finance")


# ---------------------------------------------------------------------------
# Gaining, changing and losing an app role
# ---------------------------------------------------------------------------

def test_finance_user_gains_changes_and_loses_app_role(app_client):
    admin = create_test_user("sa.approle@example.test", role_key="super_admin")
    uid = _finance_user()
    agent = _new_role(app_client, admin, "Support agent test", ["desk.ticket.write"], area="apps")
    officer = _new_role(app_client, admin, "Contracts officer test", ["contracts.client.write"], area="apps")
    assert agent.status_code == 201 and officer.status_code == 201
    assert agent.json()["area"] == "apps"

    before = _user_row(app_client, admin, uid)
    assert before["role"]["name"] == "Financial-Admin" and before["role"]["area"] == "hrflow"
    assert before["app_role"] is None

    # Gain: the role's area picks the slot; the Finance role stays.
    resp = app_client.put(f"/api/access/users/{uid}/role", json={"role_id": agent.json()["id"]}, cookies=admin)
    assert resp.status_code == 200, resp.text
    assert resp.json()["role"]["name"] == "Financial-Admin"
    assert resp.json()["app_role"]["name"] == "Support agent test"

    # Change: replaces only the app role.
    resp = app_client.put(f"/api/access/users/{uid}/role",
                          json={"role_id": officer.json()["id"], "area": "apps"}, cookies=admin)
    assert resp.status_code == 200, resp.text
    row = _user_row(app_client, admin, uid)
    assert row["role"]["name"] == "Financial-Admin"
    assert row["app_role"]["name"] == "Contracts officer test"

    # Lose: clearing the app slot leaves the Finance role untouched.
    resp = app_client.put(f"/api/access/users/{uid}/role", json={"role_id": None, "area": "apps"}, cookies=admin)
    assert resp.status_code == 200, resp.text
    row = _user_row(app_client, admin, uid)
    assert row["role"]["name"] == "Financial-Admin"
    assert row["app_role"] is None
    with get_db_context() as db:
        rows = db.query(UserRoleDB).filter(UserRoleDB.user_id == uid).all()
        assert [(r.area, r.role.system_key) for r in rows] == [("hrflow", "financial_admin")]


def test_changing_the_hrflow_role_keeps_the_app_role(app_client):
    admin = create_test_user("sa.keepapp@example.test", role_key="super_admin")
    uid = _finance_user("finance.keep@example.test", 4102)
    agent = _new_role(app_client, admin, "Agent keep test", ["desk.ticket.read"], area="apps").json()
    assert app_client.put(f"/api/access/users/{uid}/role", json={"role_id": agent["id"]}, cookies=admin).status_code == 200

    with get_db_context() as db:
        hr_admin_id = db.query(RoleDB).filter(RoleDB.system_key == "hr_admin").one().id
    resp = app_client.put(f"/api/access/users/{uid}/role", json={"role_id": hr_admin_id}, cookies=admin)
    assert resp.status_code == 200
    assert resp.json()["role"]["name"] == "HR-Admin"
    assert resp.json()["app_role"]["name"] == "Agent keep test"

    # Clearing without an area clears the HRFlow role, as before D-077.
    resp = app_client.put(f"/api/access/users/{uid}/role", json={"role_id": None}, cookies=admin)
    assert resp.status_code == 200
    assert resp.json()["role"] is None
    assert resp.json()["app_role"]["name"] == "Agent keep test"


def test_both_roles_are_combined_at_sign_in(app_client):
    admin = create_test_user("sa.combine@example.test", role_key="super_admin")
    uid = _finance_user("finance.combine@example.test", 4103)
    agent = _new_role(app_client, admin, "Agent combine test", ["desk.ticket.write"], area="apps").json()
    app_client.put(f"/api/access/users/{uid}/role", json={"role_id": agent["id"]}, cookies=admin)
    with get_db_context() as db:
        ctx = resolve_access(db, {"uid": uid, "email": "finance.combine@example.test"})
    assert {"desk.ticket.write", "desk.ticket.read", "finance.invoice.read"} <= set(ctx.permissions)
    assert ctx.portal == "admin"


def test_area_must_match_the_role(app_client):
    admin = create_test_user("sa.mismatch@example.test", role_key="super_admin")
    uid = _finance_user("finance.mismatch@example.test", 4104)
    with get_db_context() as db:
        hr_admin_id = db.query(RoleDB).filter(RoleDB.system_key == "hr_admin").one().id
    resp = app_client.put(f"/api/access/users/{uid}/role", json={"role_id": hr_admin_id, "area": "apps"}, cookies=admin)
    assert resp.status_code == 422
    resp = app_client.put(f"/api/access/users/{uid}/role", json={"role_id": None, "area": "other"}, cookies=admin)
    assert resp.status_code == 422
    assert _user_row(app_client, admin, uid)["role"]["name"] == "Financial-Admin"


# ---------------------------------------------------------------------------
# Database rules
# ---------------------------------------------------------------------------

def test_two_roles_of_one_area_refused_by_the_database(app_client):
    with get_db_context() as db:
        uid = add_test_user(db, "two.apps@example.test", employee_id=4105)
        a = RoleDB(name="Apps-A test", is_locked=False, area="apps")
        b = RoleDB(name="Apps-B test", is_locked=False, area="apps")
        db.add_all([a, b])
        db.flush()
        db.add(UserRoleDB(user_id=uid, role_id=a.id, area="apps"))
        db.commit()
        db.add(UserRoleDB(user_id=uid, role_id=b.id, area="apps"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_role_cannot_sit_in_the_other_areas_slot(app_client):
    with get_db_context() as db:
        uid = add_test_user(db, "wrong.slot@example.test", role_key="hr_admin", employee_id=4106)
        hr_admin = db.query(RoleDB).filter(RoleDB.system_key == "hr_admin").one()
        # hr_admin is an HRFlow role; placing it in the apps slot breaks the composite key.
        db.query(UserRoleDB).filter(UserRoleDB.user_id == uid).delete()
        db.commit()
        db.add(UserRoleDB(user_id=uid, role_id=hr_admin.id, area="apps"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        db.add(RoleDB(name="Bad area test", is_locked=False, area="desk"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


# ---------------------------------------------------------------------------
# Wrong-area keys
# ---------------------------------------------------------------------------

def test_super_admin_is_the_one_hrflow_role_that_holds_app_keys(app_client):
    """D-077 decision 2: the locked Super-Admin stays an HRFlow role and holds every key, app keys too."""
    from core.permission_catalog import all_keys, is_app_key
    with get_db_context() as db:
        from core.role_seed import sync_catalog
        sync_catalog(db)
        sa_role = db.query(RoleDB).filter(RoleDB.system_key == "super_admin").one()
        keys = {p.key for p in sa_role.permissions}
        assert sa_role.area == "hrflow" and sa_role.is_locked
        assert {k for k in all_keys() if is_app_key(k)} <= keys
        others = db.query(RoleDB).filter(RoleDB.system_key != "super_admin", RoleDB.area == "hrflow").all()
        assert all(not is_app_key(p.key) for r in others for p in r.permissions)


def test_wrong_area_key_refused(app_client):
    admin = create_test_user("sa.wrongkey@example.test", role_key="super_admin")
    # App key in an HRFlow role (area defaults to hrflow).
    assert _new_role(app_client, admin, "Wrong A", ["desk.ticket.read"]).status_code == 422
    # HRFlow key in an app role.
    assert _new_role(app_client, admin, "Wrong B", ["hr.employee.read"], area="apps").status_code == 422
    # Mixed.
    assert _new_role(app_client, admin, "Wrong C", ["hr.employee.read", "desk.ticket.read"], area="apps").status_code == 422
    assert _new_role(app_client, admin, "Wrong D", ["desk.ticket.read"], area="desk").status_code == 422

    app_role = _new_role(app_client, admin, "Right apps", ["desk.ticket.read"], area="apps").json()
    hr_role = _new_role(app_client, admin, "Right hrflow", ["hr.employee.read"]).json()
    assert hr_role["area"] == "hrflow"
    assert app_client.put(f"/api/access/roles/{app_role['id']}", json={"permissions": ["hr.employee.read"]},
                          cookies=admin).status_code == 422
    assert app_client.put(f"/api/access/roles/{hr_role['id']}", json={"permissions": ["contracts.client.read"]},
                          cookies=admin).status_code == 422
    # The area is fixed; a request cannot move a role to the other area.
    resp = app_client.put(f"/api/access/roles/{app_role['id']}", json={"permissions": ["desk.ticket.write"], "area": "hrflow"},
                          cookies=admin)
    assert resp.status_code == 200 and resp.json()["area"] == "apps"
    roles = {r["name"]: r for r in app_client.get("/api/access/roles", cookies=admin).json()}
    assert roles["Right apps"]["area"] == "apps"
    assert roles["Super-Admin"]["area"] == "hrflow"


def test_catalog_entries_carry_their_area(app_client):
    admin = create_test_user("sa.catarea@example.test", role_key="super_admin")
    groups = app_client.get("/api/access/catalog", cookies=admin).json()
    areas = {p["key"]: p["area"] for g in groups for p in g["permissions"]}
    assert areas["desk.ticket.read"] == "apps" and areas["contracts.client.read"] == "apps"
    assert areas["hr.employee.read"] == "hrflow" and areas["system.users.manage"] == "hrflow"


# ---------------------------------------------------------------------------
# Existing protections
# ---------------------------------------------------------------------------

def test_nobody_changes_their_own_app_role(app_client):
    admin = create_test_user("sa.self@example.test", role_key="super_admin")
    with get_db_context() as db:
        uid = db.execute(sa.text("SELECT id FROM users WHERE email = 'sa.self@example.test'")).scalar()
    agent = _new_role(app_client, admin, "Agent self test", ["desk.ticket.read"], area="apps").json()
    resp = app_client.put(f"/api/access/users/{uid}/role", json={"role_id": agent["id"]}, cookies=admin)
    assert resp.status_code == 409


def test_last_super_admin_stays_when_an_app_role_changes(app_client):
    """Giving or clearing an app role of the last Super Admin leaves Super Admin in place."""
    from fastapi import HTTPException
    from core.access_service import AccessService
    with get_db_context() as db:
        for row in (db.query(UserRoleDB).join(RoleDB, UserRoleDB.role_id == RoleDB.id)
                    .filter(RoleDB.system_key == "super_admin").all()):
            db.delete(row)
        db.commit()
        last_uid = add_test_user(db, "last.sa@example.test", role_key="super_admin", employee_id=4107)
        svc = AccessService(db)
        agent = svc.create_role("Agent sa test", "", ["desk.ticket.read"], "test", area="apps")
        # The service call stands for an actor who is not the target (R1).
        actor = {"email": "someone.else@example.test", "uid": None}
        out = svc.set_user_role(last_uid, agent["id"], actor)
        assert out["role"]["system_key"] == "super_admin" and out["app_role"]["name"] == "Agent sa test"
        out = svc.set_user_role(last_uid, None, actor, area="apps")
        assert out["role"]["system_key"] == "super_admin" and out["app_role"] is None
        with pytest.raises(HTTPException) as err:
            svc.set_user_role(last_uid, None, actor)
        assert err.value.status_code == 409 and "last active Super-Admin" in err.value.detail


def test_external_user_keeps_at_least_one_role_of_either_area(app_client):
    admin = create_test_user("sa.external@example.test", role_key="super_admin")
    agent = _new_role(app_client, admin, "Agent external test", ["desk.ticket.write"], area="apps").json()

    # An external user may start with an app role only.
    resp = app_client.post("/api/access/users", json={"email": "partner.agent@example.test", "name": "Omar Partner",
                                                      "role_id": agent["id"]}, cookies=admin)
    assert resp.status_code in (200, 201), resp.text
    ext = resp.json()
    assert ext["role"] is None and ext["app_role"]["name"] == "Agent external test"
    # Clearing the only role is refused.
    resp = app_client.put(f"/api/access/users/{ext['id']}/role", json={"role_id": None, "area": "apps"}, cookies=admin)
    assert resp.status_code == 409

    # With an HRFlow role added, the app role may go; then the HRFlow role is the last one.
    with get_db_context() as db:
        fin_id = db.query(RoleDB).filter(RoleDB.system_key == "financial_admin").one().id
    assert app_client.put(f"/api/access/users/{ext['id']}/role", json={"role_id": fin_id}, cookies=admin).status_code == 200
    assert app_client.put(f"/api/access/users/{ext['id']}/role", json={"role_id": None, "area": "apps"},
                          cookies=admin).status_code == 200
    resp = app_client.put(f"/api/access/users/{ext['id']}/role", json={"role_id": None}, cookies=admin)
    assert resp.status_code == 409
    row = _user_row(app_client, admin, ext["id"])
    assert row["role"]["name"] == "Financial-Admin" and row["app_role"] is None


# ---------------------------------------------------------------------------
# Migration 0097
# The revision 0097 builds on.
PREVIOUS_HEAD = "0096_app_sign_in_codes"
# ---------------------------------------------------------------------------

def _alembic_cfg(db_url, monkeypatch):
    from alembic.config import Config as AlembicConfig
    from config import Config
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    monkeypatch.setattr(Config, "DATABASE_URL", db_url)
    cfg = AlembicConfig(os.path.join(base_dir, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(base_dir, "migrations"))
    return cfg


def _perm_id(conn, key):
    pid = conn.execute(sa.text("SELECT id FROM permissions WHERE key = :k"), {"k": key}).scalar()
    if not pid:
        conn.execute(sa.text("INSERT INTO permissions (key) VALUES (:k)"), {"k": key})
        pid = conn.execute(sa.text("SELECT id FROM permissions WHERE key = :k"), {"k": key}).scalar()
    return pid


def _grant(conn, role_id, key):
    conn.execute(sa.text("INSERT INTO role_permissions (role_id, permission_id) VALUES (:r, :p)"),
                 {"r": role_id, "p": _perm_id(conn, key)})


def _seed_before_0097(conn):
    """Made-up data as it looks before SIGN-1b: one role per user. Super-Admin holds an app key
    (the documented exception); 'Desk test' is a custom role that holds one too."""
    role_ids = {k: i for i, k in conn.execute(sa.text("SELECT id, system_key FROM roles WHERE system_key IS NOT NULL"))}
    conn.execute(sa.text("INSERT INTO roles (name, is_locked, description) VALUES ('Plain test', false, 'x')"))
    conn.execute(sa.text("INSERT INTO roles (name, is_locked, description) VALUES ('Desk test', false, 'x')"))
    plain_id = conn.execute(sa.text("SELECT id FROM roles WHERE name = 'Plain test'")).scalar()
    desk_id = conn.execute(sa.text("SELECT id FROM roles WHERE name = 'Desk test'")).scalar()
    _grant(conn, role_ids["super_admin"], "desk.ticket.read")
    _grant(conn, plain_id, "hr.employee.read")
    _grant(conn, desk_id, "hr.employee.read")
    _grant(conn, desk_id, "desk.ticket.read")
    assignments = {1: role_ids["super_admin"], 2: role_ids["financial_admin"], 3: plain_id, 4: desk_id}
    for uid, rid in assignments.items():
        conn.execute(sa.text("INSERT INTO users (id, email, public_id) VALUES (:i, :e, :p)"),
                     {"i": uid, "e": f"m{uid}@example.test", "p": f"00000000-0000-4000-8000-00000000000{uid}"})
        conn.execute(sa.text("INSERT INTO user_roles (user_id, role_id) VALUES (:u, :r)"), {"u": uid, "r": rid})
    return assignments, role_ids["super_admin"], desk_id


def _role_keys(conn, role_id):
    return {k for (k,) in conn.execute(sa.text(
        "SELECT p.key FROM role_permissions rp JOIN permissions p ON p.id = rp.permission_id WHERE rp.role_id = :r"
    ), {"r": role_id})}


def _check_0097_roundtrip(url, cfg):
    from alembic import command
    command.upgrade(cfg, PREVIOUS_HEAD)
    engine = sa.create_engine(url)
    try:
        with engine.begin() as conn:
            assignments, sa_id, desk_id = _seed_before_0097(conn)
            roles_before = conn.execute(sa.text("SELECT COUNT(*) FROM roles")).scalar()
            grants_before = conn.execute(sa.text("SELECT COUNT(*) FROM role_permissions")).scalar()
        with engine.connect() as conn:
            schema_before = {t: [(c["name"], c["nullable"]) for c in sa.inspect(conn).get_columns(t)] for t in ("roles", "user_roles")}

        # A custom role holding an app key stops the upgrade, names the role and changes nothing.
        with pytest.raises(RuntimeError, match="'Desk test' hold Contracts or Support Desk permissions"):
            command.upgrade(cfg, "0097_role_area")
        with engine.connect() as conn:
            assert {t: [(c["name"], c["nullable"]) for c in sa.inspect(conn).get_columns(t)] for t in ("roles", "user_roles")} == schema_before
            assert conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar() == PREVIOUS_HEAD
            assert conn.execute(sa.text("SELECT COUNT(*) FROM role_permissions")).scalar() == grants_before
            assert "desk.ticket.read" in _role_keys(conn, desk_id)

        # The administrator removes the key from that role and runs it again.
        with engine.begin() as conn:
            conn.execute(sa.text("DELETE FROM role_permissions WHERE role_id = :r AND permission_id = :p"),
                         {"r": desk_id, "p": _perm_id(conn, "desk.ticket.read")})
        command.upgrade(cfg, "0097_role_area")
        with engine.begin() as conn:
            # Every role, grant and assignment is kept, and everything is an HRFlow role.
            assert conn.execute(sa.text("SELECT COUNT(*) FROM roles")).scalar() == roles_before
            assert conn.execute(sa.text("SELECT COUNT(*) FROM role_permissions")).scalar() == grants_before - 1
            assert dict(conn.execute(sa.text("SELECT user_id, role_id FROM user_roles")).fetchall()) == assignments
            assert {a for (a,) in conn.execute(sa.text("SELECT area FROM roles"))} == {"hrflow"}
            assert {a for (a,) in conn.execute(sa.text("SELECT area FROM user_roles"))} == {"hrflow"}
            # Super-Admin stays a locked HRFlow role and keeps its app key (the exception).
            assert "desk.ticket.read" in _role_keys(conn, sa_id)
            # A new app role can be added next to user 2's Finance role.
            conn.execute(sa.text("INSERT INTO roles (name, is_locked, description, area) "
                                 "VALUES ('New app test', false, 'x', 'apps')"))
            app_id = conn.execute(sa.text("SELECT id FROM roles WHERE name = 'New app test'")).scalar()
            conn.execute(sa.text("INSERT INTO user_roles (user_id, role_id, area) VALUES (2, :r, 'apps')"), {"r": app_id})
        # A second HRFlow role is still refused.
        with pytest.raises(IntegrityError):
            with engine.begin() as conn:
                conn.execute(sa.text("INSERT INTO user_roles (user_id, role_id, area) VALUES (2, :r, 'hrflow')"),
                             {"r": desk_id})
        # Downgrade refuses while user 2 holds two roles; nothing changes.
        with pytest.raises(RuntimeError, match="hold two roles"):
            command.downgrade(cfg, PREVIOUS_HEAD)
        with engine.connect() as conn:
            assert conn.execute(sa.text("SELECT COUNT(*) FROM user_roles WHERE user_id = 2")).scalar() == 2
            assert "area" in {c["name"] for c in sa.inspect(conn).get_columns("user_roles")}
        with engine.begin() as conn:
            conn.execute(sa.text("DELETE FROM user_roles WHERE user_id = 2 AND area = 'apps'"))
        command.downgrade(cfg, PREVIOUS_HEAD)
        with engine.connect() as conn:
            assert "area" not in {c["name"] for c in sa.inspect(conn).get_columns("user_roles")}
            assert "area" not in {c["name"] for c in sa.inspect(conn).get_columns("roles")}
            assert dict(conn.execute(sa.text("SELECT user_id, role_id FROM user_roles")).fetchall()) == assignments
        # The single-role rule is back after the downgrade.
        with pytest.raises(IntegrityError):
            with engine.begin() as conn:
                conn.execute(sa.text("INSERT INTO user_roles (user_id, role_id) VALUES (2, :r)"), {"r": desk_id})
        command.upgrade(cfg, "head")
    finally:
        engine.dispose()


def test_migration_0097_keeps_roles_and_downgrade_refuses_two_roles_sqlite(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'role_area.db'}"
    _check_0097_roundtrip(url, _alembic_cfg(url, monkeypatch))


def test_migration_0097_on_a_fresh_database_matches_the_model(tmp_path, monkeypatch):
    from alembic import command
    url = f"sqlite:///{tmp_path / 'fresh.db'}"
    command.upgrade(_alembic_cfg(url, monkeypatch), "head")
    engine = sa.create_engine(url)
    try:
        insp = sa.inspect(engine)
        assert {u["name"] for u in insp.get_unique_constraints("user_roles")} >= {"uq_user_roles_user_area", "uq_user_role"}
        assert "uq_user_roles_user" not in {u["name"] for u in insp.get_unique_constraints("user_roles")}
        assert "fk_user_roles_role_area" in {f["name"] for f in insp.get_foreign_keys("user_roles")}
        cols = {c["name"]: c for c in insp.get_columns("roles")}
        assert cols["area"]["nullable"] is False
    finally:
        engine.dispose()


PG_ADMIN_URL = os.getenv("HRFLOW_TEST_PG_ADMIN_URL")


from contextlib import contextmanager


@contextmanager
def _throwaway_pg(monkeypatch):
    name = f"hrflow_sign1b_{uuid.uuid4().hex[:10]}"
    admin_engine = sa.create_engine(PG_ADMIN_URL, isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as conn:
        conn.execute(sa.text(f'CREATE DATABASE "{name}"'))
    url = PG_ADMIN_URL.rsplit("/", 1)[0] + f"/{name}"
    try:
        yield url, _alembic_cfg(url, monkeypatch)
    finally:
        with admin_engine.connect() as conn:
            conn.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin_engine.dispose()


@pytest.mark.skipif(not PG_ADMIN_URL, reason="needs a throwaway PostgreSQL server (HRFLOW_TEST_PG_ADMIN_URL)")
def test_migration_0097_on_throwaway_postgresql(monkeypatch):
    with _throwaway_pg(monkeypatch) as (url, cfg):
        _check_0097_roundtrip(url, cfg)


@pytest.mark.skipif(not PG_ADMIN_URL, reason="needs a throwaway PostgreSQL server (HRFLOW_TEST_PG_ADMIN_URL)")
def test_two_role_changes_for_one_external_user_run_one_at_a_time_postgresql(monkeypatch):
    """Two admins clear different slots of the same external user at the same moment. The second
    change waits for the first one's lock and then sees that only one role is left (R3)."""
    from alembic import command
    from fastapi import HTTPException
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import sessionmaker
    from core.access_service import AccessService
    from models_db import UserDB

    with _throwaway_pg(monkeypatch) as (url, cfg):
        command.upgrade(cfg, "head")
        engine = sa.create_engine(url)
        Session = sessionmaker(bind=engine)
        try:
            with Session() as db:
                hr_role = RoleDB(name="Plain test", is_locked=False, description="x", area="hrflow")
                app_role = RoleDB(name="App test", is_locked=False, description="x", area="apps")
                actor = UserDB(email="admin.one@example.test", name="Admin One")
                target = UserDB(email="field.agent@example.test", name="Field Agent", employee_id=None)
                db.add_all([hr_role, app_role, actor, target])
                db.flush()
                db.add_all([UserRoleDB(user_id=target.id, role_id=hr_role.id, area="hrflow"),
                            UserRoleDB(user_id=target.id, role_id=app_role.id, area="apps")])
                db.commit()
                target_id, hr_role_id, actor_info = target.id, hr_role.id, {"email": actor.email, "uid": actor.id}

            first, second = Session(), Session()
            try:
                # First change: holds the user's lock and has removed the app role, not yet committed.
                AccessService(first)._lock_user_for_role_change(target_id)
                first.query(UserRoleDB).filter(UserRoleDB.user_id == target_id, UserRoleDB.area == "apps").delete()
                first.flush()

                # Second change (clear the HRFlow role) cannot read the roles while the first holds the lock.
                second.execute(sa.text("SET lock_timeout = '300ms'"))
                with pytest.raises(OperationalError):
                    AccessService(second).set_user_role(target_id, None, actor_info, area="hrflow")
                second.rollback()

                first.commit()

                # Run again after the first change: it now sees the HRFlow role is the last one.
                with pytest.raises(HTTPException) as refused:
                    AccessService(second).set_user_role(target_id, None, actor_info, area="hrflow")
                assert refused.value.status_code == 409
                second.rollback()
            finally:
                first.close()
                second.close()

            with Session() as db:
                left = {(r.area, r.role_id) for r in db.query(UserRoleDB).filter(UserRoleDB.user_id == target_id)}
                assert left == {("hrflow", hr_role_id)}
        finally:
            engine.dispose()
