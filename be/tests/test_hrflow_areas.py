"""SIGN-6b prep: the HRFlow areas in the person token. The Python rule (core.permissions.hrflow_areas) and the
strip's own rule (fe/public/js/admin-nav.js canSeeModule) must give the same answer for every permission and every
default role. Made-up data only."""
import json
import os
import shutil
import subprocess
import uuid

import pytest

from core.permission_catalog import all_keys
from core.permissions import closure, has_admin_surface, hrflow_areas
from core.role_seed import DEFAULT_ROLES

BE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAV = os.path.join(BE, "..", "fe", "public", "js", "admin-nav.js")
AREAS = ["finance", "hr", "payroll", "system"]

# Loads admin-nav.js with a stand-in page and asks canSeeModule for each permission set read from stdin.
_PROBE = r"""
const fs = require('fs'), vm = require('vm');
const sets = JSON.parse(fs.readFileSync(0, 'utf8'));
let current = [];
const document = { readyState: 'complete', getElementById: () => null, querySelector: () => null,
                   querySelectorAll: () => [], addEventListener() {} };
const window = { addEventListener() {} };
const ctx = { window, document, SessionInfo: { getPermissions: () => current, isKnown: () => true } };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), ctx);
console.log(JSON.stringify(sets.map((s) => { current = s;
  return ['finance', 'hr', 'payroll', 'system'].filter((m) => ctx.window.AdminNav.canSeeModule(m)); })));
"""


def _strip_rule(sets):
    node = shutil.which("node")
    if node is None:
        if os.getenv("CI"):
            pytest.fail("node is needed to check the strip's rule")
        pytest.skip("node is not installed")
    out = subprocess.run([node, "-e", _PROBE, NAV], input=json.dumps(sets), capture_output=True, text=True,
                         check=True, timeout=60)
    return json.loads(out.stdout)


def test_the_token_rule_matches_the_strip_for_every_permission_and_role():
    keys = sorted(all_keys())
    sets = [[]] + [[k] for k in keys] + [[k, "self.profile.read"] for k in keys]
    sets += [sorted(role.permissions) for role in DEFAULT_ROLES.values()]
    sets += [sorted(closure({k})) for k in keys]
    sets.append(keys)
    strip = _strip_rule(sets)
    for perms, shown in zip(sets, strip):
        # The strip lives only in the admin portal.
        expected = shown if has_admin_surface(set(perms)) else []
        assert hrflow_areas(set(perms)) == expected, perms


def test_areas_are_names_only():
    assert hrflow_areas(set(all_keys())) == AREAS
    assert hrflow_areas({"self.profile.read", "hr.company_document.read"}) == []
    assert hrflow_areas({"finance.payroll.read"}) == ["payroll"]
    assert hrflow_areas({"desk.ticket.read"}) == []


@pytest.fixture()
def signer(tmp_path, monkeypatch):
    pytest.importorskip("platform_kit")
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from config import Config
    from platform_link.person_tokens import make_person_signer

    key = Ed25519PrivateKey.generate()
    path = tmp_path / "person.pem"
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                       serialization.NoEncryption()))
    monkeypatch.setattr(Config, "PLATFORM_PERSON_SIGNING_KEY_FILE", str(path))
    monkeypatch.setattr(Config, "PLATFORM_PERSON_SIGNING_KEY_ID", "hrflow-person-test")
    return make_person_signer()


def _claims(token):
    import jwt

    return jwt.decode(token, options={"verify_signature": False})


def test_the_token_follows_the_role_and_holds_no_hrflow_permission_key(app_client, signer):
    from core.rbac_models import PermissionDB, RoleDB, RolePermissionDB, UserRoleDB
    from db import get_db_context
    from models_db import UserDB
    from platform_link.person_tokens import person_token

    with get_db_context() as db:
        role = RoleDB(name=f"Made-up areas role {uuid.uuid4().hex[:6]}")
        db.add(role)
        db.flush()

        def grant(key):
            perm = db.query(PermissionDB).filter(PermissionDB.key == key).first() or PermissionDB(key=key)
            db.add(perm)
            db.flush()
            db.add(RolePermissionDB(role_id=role.id, permission_id=perm.id))
            db.flush()

        for key in ("desk.ticket.read", "hr.employee.read"):
            grant(key)
        user = UserDB(email=f"{uuid.uuid4().hex[:8]}@hrflow.test", name="Nour Example")
        db.add(user)
        db.flush()
        db.add(UserRoleDB(user_id=user.id, role_id=role.id))
        db.commit()

        first = _claims(person_token(db, signer, user, grant_id="g-1"))
        assert first["hrflow_areas"] == ["hr"]
        # Payroll is not in the token, so the shell does not show it.
        assert "payroll" not in first["hrflow_areas"]

        # The role changes; the next token (a renewal) has the new list.
        grant("finance.payroll.read")
        db.commit()
        second = _claims(person_token(db, signer, user, grant_id="g-1"))
        assert second["hrflow_areas"] == ["hr", "payroll"]

    for claims in (first, second):
        text = json.dumps(claims)
        assert not [k for k in all_keys() if not k.startswith(("contracts.", "desk.")) and k in text]
        assert set(claims["hrflow_areas"]) <= set(AREAS)


def test_an_employee_with_app_keys_has_no_hrflow_area(app_client, signer):
    """The Employee baseline (self.*, hr.company_document.read) with an app key stays in the employee portal, so
    the token names no HRFlow area, and only the app key travels."""
    from core.rbac_models import PermissionDB, RoleDB, RolePermissionDB, UserRoleDB
    from core.permissions import get_user_permissions
    from db import get_db_context
    from models_db import UserDB
    from platform_link.person_tokens import person_token

    with get_db_context() as db:
        role = RoleDB(name=f"Made-up desk role {uuid.uuid4().hex[:6]}")
        db.add(role)
        db.flush()
        perm = db.query(PermissionDB).filter(PermissionDB.key == "desk.ticket.read").first()
        db.add(RolePermissionDB(role_id=role.id, permission_id=perm.id))
        user = UserDB(email=f"{uuid.uuid4().hex[:8]}@hrflow.test", name="Salma Example", employee_id=2)
        db.add(user)
        db.flush()
        db.add(UserRoleDB(user_id=user.id, role_id=role.id))
        db.commit()

        held = get_user_permissions(user.id, db)
        assert "hr.company_document.read" in held and "desk.ticket.read" in held
        assert not has_admin_surface(held)
        claims = _claims(person_token(db, signer, user, grant_id="g-2"))

    assert claims["hrflow_areas"] == []
    assert claims["permissions"] == ["desk.ticket.read"]
