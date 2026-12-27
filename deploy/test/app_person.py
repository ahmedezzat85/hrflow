"""Test stack only (SIGN-2d): adds the made-up person `test.agent@example.test` with a made-up role holding two app
permissions and nothing of HRFlow's own. Run inside the HRFlow container by deploy/test/browser.sh; idempotent.
SIGN-4a: also adds `test.leaver@example.test` with one app permission, whom the access-removal test archives; each
run brings that person back."""
from core.rbac_models import PermissionDB, RoleDB, RolePermissionDB, UserRoleDB
from db import get_db_context
from models_db import UserDB

PEOPLE = (
    ("test.agent@example.test", "Test Agent", "Test app role", ("desk.ticket.read", "contracts.client.read")),
    ("test.leaver@example.test", "Test Leaver", "Test leaver role", ("desk.ticket.read",)),
)


def add(db, email, name, role_name, keys):
    user = db.query(UserDB).filter(UserDB.email == email).first()
    if user is None:
        user = UserDB(email=email, name=name)
        db.add(user)
        db.flush()
    user.archived_at = None
    role = db.query(RoleDB).filter(RoleDB.name == role_name).first()
    if role is None:
        role = RoleDB(name=role_name, area="apps")  # an app role (D-077, SIGN-1b): app keys only
        db.add(role)
        db.flush()
    for key in keys:
        perm = db.query(PermissionDB).filter(PermissionDB.key == key).first()
        if perm is None:
            perm = PermissionDB(key=key)
            db.add(perm)
            db.flush()
        if not db.query(RolePermissionDB).filter_by(role_id=role.id, permission_id=perm.id).first():
            db.add(RolePermissionDB(role_id=role.id, permission_id=perm.id))
    if not db.query(UserRoleDB).filter_by(user_id=user.id, role_id=role.id).first():
        db.add(UserRoleDB(user_id=user.id, role_id=role.id, area=role.area))
    print(f"app person ready: {email}")


with get_db_context() as db:
    for person in PEOPLE:
        add(db, *person)
