"""0097_role_area

Platform plan, SIGN-1b (D-077 decision 1). A user may hold one HRFlow role and,
next to it, one optional role for Contracts and Support Desk.

Adds roles.area and user_roles.area ("hrflow" or "apps"); every existing row is
"hrflow". If a role other than the locked Super-Admin holds a Contracts or Support
Desk key, the upgrade stops first with a message naming the role, and changes
nothing; the administrator removes the keys and runs it again. The unique rule changes from one
role per user to one role per user and area, and a composite key keeps
user_roles.area equal to the role's area. Nothing is dropped from existing data.

On a brand-new database migration 0013 may already have added the two columns
(nullable), so each step checks first.

The downgrade refuses while anyone holds two roles, instead of dropping one
silently.

Revision ID: 0097_role_area
Revises: 0096_app_sign_in_codes
Create Date: 2026-12-27

Numbered 0097 after SIGN-2b (0095) and SIGN-2c (0096).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import text

revision: str = '0097_role_area'
down_revision: Union[str, None] = '0096_app_sign_in_codes'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

AREA_CHECK = "area IN ('hrflow', 'apps')"
OLD_UNIQUE = 'uq_user_roles_user'
NEW_UNIQUE = 'uq_user_roles_user_area'
ROLES_UNIQUE = 'uq_roles_id_area'
AREA_FK = 'fk_user_roles_role_area'
ROLES_CHECK = 'ck_roles_area'
USER_ROLES_CHECK = 'ck_user_roles_area'


def _columns(table):
    return {c['name']: c for c in sa.inspect(op.get_bind()).get_columns(table)}


def _unique_names(table):
    return {u['name'] for u in sa.inspect(op.get_bind()).get_unique_constraints(table) if u.get('name')}


def _fk_names(table):
    return {f['name'] for f in sa.inspect(op.get_bind()).get_foreign_keys(table) if f.get('name')}


def _check_names(table):
    try:
        return {c['name'] for c in sa.inspect(op.get_bind()).get_check_constraints(table) if c.get('name')}
    except NotImplementedError:
        return set()


def _ensure_area_column(table):
    """Adds the area column, or completes the nullable one migration 0013 may have added."""
    cols = _columns(table)
    if 'area' not in cols:
        with op.batch_alter_table(table) as batch_op:
            batch_op.add_column(sa.Column('area', sa.String(16), nullable=False, server_default='hrflow'))
        return
    op.get_bind().execute(text(f"UPDATE {table} SET area = 'hrflow' WHERE area IS NULL"))
    if cols['area'].get('nullable', True):
        with op.batch_alter_table(table) as batch_op:
            batch_op.alter_column(
                'area', existing_type=sa.String(16), nullable=False, server_default='hrflow',
            )


def _refuse_app_keys_outside_super_admin():
    """Stops the upgrade when a role other than Super-Admin holds a Contracts or Support Desk key.

    Every existing role becomes an HRFlow role, and an HRFlow role may not hold app keys. Only the
    locked Super-Admin is the documented exception (D-077 decision 2). Nothing is changed or removed
    automatically: the administrator removes those keys from the role (and, after the upgrade, gives
    them to a new app role) and runs the upgrade again.
    """
    bind = op.get_bind()
    if 'role_permissions' not in sa.inspect(bind).get_table_names():
        return
    rows = bind.execute(text(
        "SELECT DISTINCT r.name FROM roles r "
        "JOIN role_permissions rp ON rp.role_id = r.id "
        "JOIN permissions p ON p.id = rp.permission_id "
        "WHERE (r.system_key IS NULL OR r.system_key <> 'super_admin') "
        "AND (p.key LIKE 'contracts.%' OR p.key LIKE 'desk.%') "
        "ORDER BY r.name"
    )).fetchall()
    if rows:
        names = ", ".join(f"'{r[0]}'" for r in rows)
        raise RuntimeError(
            f"0097_role_area stopped: role(s) {names} hold Contracts or Support Desk permissions. "
            "Every existing role becomes an HRFlow role, which may not hold them (only Super-Admin may). "
            "Remove those permissions from the role(s), run the upgrade again, then give them to a new "
            "app role on the Access page. Nothing was changed."
        )


def upgrade() -> None:
    _refuse_app_keys_outside_super_admin()
    _ensure_area_column('roles')
    _ensure_area_column('user_roles')

    roles_unique = _unique_names('roles')
    roles_checks = _check_names('roles')
    if ROLES_UNIQUE not in roles_unique or ROLES_CHECK not in roles_checks:
        with op.batch_alter_table('roles') as batch_op:
            if ROLES_UNIQUE not in roles_unique:
                batch_op.create_unique_constraint(ROLES_UNIQUE, ['id', 'area'])
            if ROLES_CHECK not in roles_checks:
                batch_op.create_check_constraint(ROLES_CHECK, AREA_CHECK)

    ur_unique = _unique_names('user_roles')
    ur_fks = _fk_names('user_roles')
    ur_checks = _check_names('user_roles')
    needs = (
        OLD_UNIQUE in ur_unique or NEW_UNIQUE not in ur_unique
        or AREA_FK not in ur_fks or USER_ROLES_CHECK not in ur_checks
    )
    if needs:
        with op.batch_alter_table('user_roles') as batch_op:
            if OLD_UNIQUE in ur_unique:
                batch_op.drop_constraint(OLD_UNIQUE, type_='unique')
            if NEW_UNIQUE not in ur_unique:
                batch_op.create_unique_constraint(NEW_UNIQUE, ['user_id', 'area'])
            if USER_ROLES_CHECK not in ur_checks:
                batch_op.create_check_constraint(USER_ROLES_CHECK, AREA_CHECK)
            if AREA_FK not in ur_fks:
                batch_op.create_foreign_key(
                    AREA_FK, 'roles', ['role_id', 'area'], ['id', 'area'], ondelete='CASCADE',
                )


def downgrade() -> None:
    bind = op.get_bind()
    holders = bind.execute(text(
        "SELECT COUNT(*) FROM (SELECT user_id FROM user_roles GROUP BY user_id HAVING COUNT(*) > 1) AS t"
    )).scalar()
    if holders:
        raise RuntimeError(
            f"0097_role_area downgrade refused: {holders} user(s) hold two roles. "
            "Clear the app role of each of them first; no role is dropped silently."
        )

    ur_unique = _unique_names('user_roles')
    ur_fks = _fk_names('user_roles')
    ur_checks = _check_names('user_roles')
    with op.batch_alter_table('user_roles') as batch_op:
        if AREA_FK in ur_fks:
            batch_op.drop_constraint(AREA_FK, type_='foreignkey')
        if NEW_UNIQUE in ur_unique:
            batch_op.drop_constraint(NEW_UNIQUE, type_='unique')
        if USER_ROLES_CHECK in ur_checks:
            batch_op.drop_constraint(USER_ROLES_CHECK, type_='check')
        if OLD_UNIQUE not in ur_unique:
            batch_op.create_unique_constraint(OLD_UNIQUE, ['user_id'])
        if 'area' in _columns('user_roles'):
            batch_op.drop_column('area')

    roles_unique = _unique_names('roles')
    roles_checks = _check_names('roles')
    with op.batch_alter_table('roles') as batch_op:
        if ROLES_UNIQUE in roles_unique:
            batch_op.drop_constraint(ROLES_UNIQUE, type_='unique')
        if ROLES_CHECK in roles_checks:
            batch_op.drop_constraint(ROLES_CHECK, type_='check')
        if 'area' in _columns('roles'):
            batch_op.drop_column('area')
