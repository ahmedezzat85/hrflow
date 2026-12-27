"""Test stack only (SIGN-2d): adds the made-up person `test.agent@example.test` with a made-up role holding two app
permissions and nothing of HRFlow's own. Run inside the HRFlow container by deploy/test/browser.sh; idempotent."""
from core.rbac_models import PermissionDB, RoleDB, RolePermissionDB, UserRoleDB
from db import get_db_context
from models_db import UserDB

EMAIL, NAME, ROLE = "test.agent@example.test", "Test Agent", "Test app role"
KEYS = ("desk.ticket.read", "contracts.client.read")

with get_db_context() as db:
    user = db.query(UserDB).filter(UserDB.email == EMAIL).first()
    if user is None:
        user = UserDB(email=EMAIL, name=NAME)
        db.add(user)
        db.flush()
    role = db.query(RoleDB).filter(RoleDB.name == ROLE).first()
    if role is None:
        role = RoleDB(name=ROLE, area="apps")  # an app role (D-077, SIGN-1b): app keys only
        db.add(role)
        db.flush()
    for key in KEYS:
        perm = db.query(PermissionDB).filter(PermissionDB.key == key).first()
        if perm is None:
            perm = PermissionDB(key=key)
            db.add(perm)
            db.flush()
        if not db.query(RolePermissionDB).filter_by(role_id=role.id, permission_id=perm.id).first():
            db.add(RolePermissionDB(role_id=role.id, permission_id=perm.id))
    if not db.query(UserRoleDB).filter_by(user_id=user.id, role_id=role.id).first():
        db.add(UserRoleDB(user_id=user.id, role_id=role.id, area=role.area))
print(f"app person ready: {EMAIL}")
