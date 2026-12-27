"""0097_role_area

Platform plan, SIGN-1b (D-077 decision 1). A user may hold one HRFlow role and,
next to it, one optional role for Contracts and Support Desk.

Adds roles.area and user_roles.area ("hrflow" or "apps"); every existing row is
"hrflow". A custom role whose keys are all Contracts or Support Desk keys becomes
an "apps" role, together with its assignments. The unique rule changes from one
role per user to one role per user and area, and a composite key keeps
user_roles.area equal to the role's area. Nothing is dropped from existing data.

On a brand-new database migration 0013 may already have added the two columns
(nullable), so each step checks first.

The downgrade refuses while anyone holds two roles, instead of dropping one
silently.

Revision ID: 0097_role_area
Revises: 0095_user_public_id
Create Date: 2026-12-27

Numbered 0097 after SIGN-2b (0095) and SIGN-2c (0096). Until SIGN-2c merges it revises main's
head (0095); afterwards down_revision becomes 0096.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import text

revision: str = '0097_role_area'
down_revision: Union[str, None] = '0095_user_public_id'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

AREA_CHECK = "area IN ('hrflow', 'apps')"
APP_KEY_PREFIXES = ('contracts.', 'desk.')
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


def _mark_app_roles():
    """A custom role whose keys are all Contracts or Support Desk keys belongs to the apps area."""
    bind = op.get_bind()
    rows = bind.execute(text(
        "SELECT r.id, p.key FROM roles r "
        "JOIN role_permissions rp ON rp.role_id = r.id "
        "JOIN permissions p ON p.id = rp.permission_id "
        "WHERE r.system_key IS NULL"
    )).fetchall()
    keys_by_role = {}
    for role_id, key in rows:
        keys_by_role.setdefault(role_id, []).append(key or '')
    app_role_ids = [
        rid for rid, keys in keys_by_role.items()
        if keys and all(k.startswith(APP_KEY_PREFIXES) for k in keys)
    ]
    if not app_role_ids:
        return
    ids = sa.bindparam('ids', expanding=True)
    bind.execute(text("UPDATE roles SET area = 'apps' WHERE id IN :ids").bindparams(ids), {'ids': app_role_ids})
    bind.execute(text("UPDATE user_roles SET area = 'apps' WHERE role_id IN :ids").bindparams(ids), {'ids': app_role_ids})


def upgrade() -> None:
    _ensure_area_column('roles')
    _ensure_area_column('user_roles')
    _mark_app_roles()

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
