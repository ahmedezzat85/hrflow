"""
be/tests/test_app_permissions.py
SIGN-1a: the Contracts and Support Desk permissions in HRFlow's catalog (docs/platform/m2-story-plans.md).

- the 16 app keys exist, write includes read of the same item;
- app keys alone give the employee portal, app keys with an HR key give the admin portal;
- an app-only external user (no employee record) signs in without an error;
- no existing role changes; a Super Admin has every new key and nobody else has any (D-077 decision 2);
- no API token scope includes the new keys; an unknown app key is refused;
- the keys show in the Access catalog whether the platform link is on or off.
All people and addresses are made up.
"""
import pytest

import api_tokens
from config import Config
from core.permission_catalog import CATALOG, CATALOG_BY_KEY, all_keys, closure, is_app_key
from core.permissions import has_admin_surface, resolve_access
from core.rbac_models import PermissionDB, RoleDB, RolePermissionDB, UserRoleDB
from core.role_seed import DEFAULT_ROLES, sync_catalog
from db import get_db_context
from models_db import UserDB

APP_KEYS = {
    "contracts.client.read", "contracts.client.write",
    "contracts.agreement.read", "contracts.agreement.write",
    "contracts.billing.request", "contracts.cover.release", "contracts.trusted_client.manage",
    "contracts.unpaid.read", "contracts.sla.manage",
    "desk.ticket.read", "desk.ticket.write", "desk.charge.price", "desk.release.manage",
    "desk.connection.read", "desk.charge.waive", "desk.file.purge",
}

def _role_with(db, name, keys):
    role = RoleDB(name=name, description="made-up test role", is_locked=False)
    db.add(role)
    db.flush()
    for key in closure(keys):
        perm = db.query(PermissionDB).filter(PermissionDB.key == key).one()
        db.add(RolePermissionDB(role_id=role.id, permission_id=perm.id))
    db.flush()
    return role


def _external_user(db, email, role):
    user = UserDB(email=email, name="Sam Field", employee_id=None)
    db.add(user)
    db.flush()
    db.add(UserRoleDB(user_id=user.id, role_id=role.id))
    db.commit()
    return user


# ---------------------------------------------------------------------------
# Catalog
# ---------------------------------------------------------------------------

def test_catalog_holds_exactly_the_sixteen_app_keys():
    assert {p.key for p in CATALOG if is_app_key(p.key)} == APP_KEYS
    assert all(CATALOG_BY_KEY[k].assignable for k in APP_KEYS)
    assert {CATALOG_BY_KEY[k].group for k in APP_KEYS} == {"Contracts", "Support Desk"}


def test_write_includes_read_of_the_same_item():
    assert "contracts.client.read" in closure({"contracts.client.write"})
    assert "contracts.agreement.read" in closure({"contracts.agreement.write"})
    assert "desk.ticket.read" in closure({"desk.ticket.write"})
    # App keys never imply an HRFlow key.
    assert all(is_app_key(k) for k in closure(APP_KEYS))


# ---------------------------------------------------------------------------
# Portal
# ---------------------------------------------------------------------------

def test_app_keys_alone_give_the_employee_portal():
    assert has_admin_surface(set(APP_KEYS)) is False
    for key in APP_KEYS:
        assert has_admin_surface({key}) is False, key
    assert has_admin_surface(set(APP_KEYS) | {"self.profile.read", "hr.company_document.read"}) is False


def test_app_keys_with_an_hr_key_give_the_admin_portal():
    assert has_admin_surface(set(APP_KEYS) | {"hr.employee.read"}) is True
    assert has_admin_surface({"desk.ticket.read", "finance.report.read"}) is True


def test_resolved_portal_for_app_only_and_mixed_roles(app_client):
    with get_db_context() as db:
        sync_catalog(db)
        apps = _external_user(db, "apps.only@example.test", _role_with(db, "Apps only test", {"desk.ticket.write"}))
        mixed = _external_user(db, "apps.mixed@example.test",
                               _role_with(db, "Apps and HR test", {"desk.ticket.write", "hr.employee.read"}))
        apps_ctx = resolve_access(db, {"uid": apps.id})
        mixed_ctx = resolve_access(db, {"uid": mixed.id})
    assert apps_ctx.portal == "employee"
    assert apps_ctx.permissions == {"desk.ticket.write", "desk.ticket.read"}
    assert mixed_ctx.portal == "admin"


def test_app_only_external_user_signs_in_without_error(app_client, monkeypatch):
    with get_db_context() as db:
        sync_catalog(db)
        _external_user(db, "agent.field@example.test",
                       _role_with(db, "Agent sign-in test", {"desk.ticket.write", "contracts.client.read"}))
    monkeypatch.setattr("routers.auth.Config.PLATFORM_LINK_ENABLED", False)
    monkeypatch.setattr("routers.auth.Config.PLATFORM_SUPPORT_PUBLIC_URL", "")

    from oauth_helpers import fake_google, google_sign_in, login_error
    fake_google(monkeypatch, {"email": "agent.field@example.test", "name": "Sam Field", "email_verified": True})
    resp = google_sign_in(app_client)
    assert resp.status_code == 302 and login_error(resp) is None
    me = app_client.get("/api/auth/me")
    assert me.status_code == 200
    data = me.json()
    assert data["portal"] == "employee"
    assert data["employee_id"] is None
    assert set(data["permissions"]) == {"desk.ticket.write", "desk.ticket.read", "contracts.client.read"}
    assert data["app_links"] == []  # no Support browser address configured


def _desk_only_me(app_client, monkeypatch, link_on, url):
    with get_db_context() as db:
        sync_catalog(db)
        _external_user(db, "desk.only@example.test", _role_with(db, "Desk link test", {"desk.ticket.read"}))
    monkeypatch.setattr("routers.auth.Config.PLATFORM_LINK_ENABLED", link_on)
    monkeypatch.setattr("routers.auth.Config.PLATFORM_SUPPORT_PUBLIC_URL", url)
    from oauth_helpers import fake_google, google_sign_in
    fake_google(monkeypatch, {"email": "desk.only@example.test", "name": "Dana Desk", "email_verified": True})
    google_sign_in(app_client)
    return app_client.get("/api/auth/me").json()


@pytest.mark.parametrize("url,expected", [
    ("https://support.demo.localhost", "https://support.demo.localhost/desk"),
    ("https://support.demo.localhost/", "https://support.demo.localhost/desk"),
    ("https://support.demo.localhost:58443", "https://support.demo.localhost:58443/desk"),
])
def test_me_links_only_the_apps_the_person_has_when_the_link_is_on_and_the_address_set(
        app_client, monkeypatch, url, expected):
    data = _desk_only_me(app_client, monkeypatch, True, url)
    assert data["app_links"] == [{"app": "desk", "name": "Support Desk", "url": expected}]


def test_me_has_no_links_while_the_link_is_off_even_with_an_address(app_client, monkeypatch):
    data = _desk_only_me(app_client, monkeypatch, False, "https://support.demo.localhost:58443")
    assert data["app_links"] == []
    assert data["permissions"] == ["desk.ticket.read"]  # the plain page still lists the app


def test_me_has_no_links_while_the_link_is_on_without_an_address(app_client, monkeypatch):
    assert _desk_only_me(app_client, monkeypatch, True, "")["app_links"] == []


def test_me_has_no_links_for_a_person_without_app_keys(app_client, monkeypatch):
    from conftest import create_test_user
    monkeypatch.setattr("routers.auth.Config.PLATFORM_LINK_ENABLED", True)
    monkeypatch.setattr("routers.auth.Config.PLATFORM_SUPPORT_PUBLIC_URL", "https://support.demo.localhost")
    cookies = create_test_user("plain.employee@example.test", role_key="hr_admin")
    data = app_client.get("/api/auth/me", cookies=cookies).json()
    assert data["app_links"] == []


# ---------------------------------------------------------------------------
# Who holds the new keys
# ---------------------------------------------------------------------------

def test_no_existing_role_changes(app_client):
    for key, role in DEFAULT_ROLES.items():
        if key != "super_admin":
            assert not any(is_app_key(k) for k in role.permissions), key

    def grants(db):
        rows = (
            db.query(RoleDB.id, PermissionDB.key)
            .join(RolePermissionDB, RolePermissionDB.role_id == RoleDB.id)
            .join(PermissionDB, PermissionDB.id == RolePermissionDB.permission_id)
            .filter((RoleDB.system_key.is_(None)) | (RoleDB.system_key != "super_admin"))
            .all()
        )
        return sorted(rows)

    with get_db_context() as db:
        from conftest import seed_default_roles
        seed_default_roles(db)
        before = grants(db)
        sync_catalog(db)  # what every start does once the new keys are in the catalog
        sync_catalog(db)
        assert grants(db) == before
        assert before and not any(is_app_key(k) for _, k in before)


def test_super_admin_has_all_new_keys_and_nobody_else_has_any(app_client):
    with get_db_context() as db:
        sync_catalog(db)
        rows = (
            db.query(RoleDB.system_key, RoleDB.name, PermissionDB.key)
            .join(RolePermissionDB, RolePermissionDB.role_id == RoleDB.id)
            .join(PermissionDB, PermissionDB.id == RolePermissionDB.permission_id)
            .all()
        )
        holders = {(sk, name) for sk, name, key in rows if is_app_key(key)}
        sa_keys = {key for sk, _, key in rows if sk == "super_admin"}
        assert holders == {("super_admin", "Super-Admin")}
        assert APP_KEYS <= sa_keys
        assert APP_KEYS <= DEFAULT_ROLES["super_admin"].permissions

        from conftest import add_test_user
        sa_id = add_test_user(db, "sa.apps@example.test", role_key="super_admin", employee_id=None)
        hr_id = add_test_user(db, "hr.apps@example.test", role_key="hr_admin", employee_id=None)
        fin_id = add_test_user(db, "fin.apps@example.test", role_key="financial_admin", employee_id=None)
        emp_id = add_test_user(db, "emp.apps@example.test", role_key=None, employee_id=2)
        assert APP_KEYS <= resolve_access(db, {"uid": sa_id}).permissions
        for uid in (hr_id, fin_id, emp_id):
            assert not any(is_app_key(k) for k in resolve_access(db, {"uid": uid}).permissions)


# ---------------------------------------------------------------------------
# Fails safely
# ---------------------------------------------------------------------------

def test_no_api_token_scope_includes_the_new_keys(app_client):
    for scope, keys in api_tokens.SCOPES.items():
        assert not any(is_app_key(k) for k in keys), scope
    from conftest import add_test_user
    with get_db_context() as db:
        uid = add_test_user(db, "sa.token@example.test", role_key="super_admin", employee_id=1)
        _, secret = api_tokens.create_token(db, uid, "test", list(api_tokens.SCOPES), 1)
    me = app_client.get("/api/auth/me", headers={"Authorization": f"Bearer {secret}"})
    assert me.status_code == 200
    assert not any(is_app_key(k) for k in me.json()["permissions"])


def test_unknown_app_key_is_refused_on_role_save(app_client):
    from conftest import create_test_user
    admin = create_test_user("sa.save@example.test", role_key="super_admin")
    for bad in ("desk.ticket.delete", "contracts.everything.manage"):
        resp = app_client.post("/api/access/roles", json={"name": f"Bad {bad}", "permissions": [bad], "area": "apps"},
                               cookies=admin)
        assert resp.status_code == 422, bad
    # SIGN-1b: app keys live in an "apps" area role (D-077).
    ok = app_client.post("/api/access/roles",
                         json={"name": "Desk reader test", "permissions": ["desk.ticket.write"], "area": "apps"},
                         cookies=admin)
    assert ok.status_code == 201
    assert set(ok.json()["permissions"]) == {"desk.ticket.write", "desk.ticket.read"}


def test_unknown_app_key_stored_in_a_role_is_not_granted(app_client):
    with get_db_context() as db:
        sync_catalog(db)
        stale = PermissionDB(key="desk.ticket.delete", description="not in the catalog")
        db.add(stale)
        db.flush()
        role = _role_with(db, "Stale app key test", {"desk.ticket.read"})
        db.add(RolePermissionDB(role_id=role.id, permission_id=stale.id))
        user = _external_user(db, "stale.key@example.test", role)
        perms = resolve_access(db, {"uid": user.id}).permissions
    assert perms == {"desk.ticket.read"}


# ---------------------------------------------------------------------------
# Access page, link on or off
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("link_on", [False, True])
def test_access_catalog_shows_app_keys_with_link_on_or_off(app_client, monkeypatch, link_on):
    monkeypatch.setattr(Config, "PLATFORM_LINK_ENABLED", link_on)
    from conftest import create_test_user
    admin = create_test_user("sa.catalog@example.test", role_key="super_admin")
    resp = app_client.get("/api/access/catalog", cookies=admin)
    assert resp.status_code == 200
    shown = {p["key"] for g in resp.json() for p in g["permissions"]}
    assert APP_KEYS <= shown
    assert shown == all_keys()
