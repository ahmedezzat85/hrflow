"""0095_user_public_id

Platform plan, SIGN-2b. Two new columns on users, nothing else changes:
- public_id: a random UUID, the id other services know a person by (HRFlow's numeric id never leaves it).
  Every existing user gets their own; new users get one from the application.
- access_version: starts at 0, raised later when a person's access changes.
Each column is added only if missing: a database built from the models already has it, and on one built by
migrations 0013 already added both without rules. Either way, every user ends with a public id and a version, and
the rules (not empty, public ids unique) are set.

Revision ID: 0095_user_public_id
Revises: 0094_platform_link_tables
Create Date: 2026-12-27
"""
import uuid
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0095_user_public_id'
down_revision: Union[str, None] = '0094_platform_link_tables'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INDEX = 'ix_users_public_id'


def _columns(bind) -> dict:
    return {c['name']: c for c in sa.inspect(bind).get_columns('users')}


def upgrade() -> None:
    bind = op.get_bind()
    cols = _columns(bind)
    if 'public_id' not in cols:
        with op.batch_alter_table('users') as batch_op:
            batch_op.add_column(sa.Column('public_id', sa.String(36), nullable=True))
    if 'access_version' not in cols:
        with op.batch_alter_table('users') as batch_op:
            batch_op.add_column(sa.Column('access_version', sa.Integer(), nullable=False, server_default='0'))
    users = sa.table('users', sa.column('id', sa.Integer), sa.column('public_id', sa.String),
                     sa.column('access_version', sa.Integer))
    for (user_id,) in bind.execute(sa.select(users.c.id).where(users.c.public_id.is_(None))).fetchall():
        bind.execute(users.update().where(users.c.id == user_id).values(public_id=str(uuid.uuid4())))
    bind.execute(users.update().where(users.c.access_version.is_(None)).values(access_version=0))
    cols = _columns(bind)
    unique = any(i['column_names'] == ['public_id'] and i['unique'] for i in sa.inspect(bind).get_indexes('users'))
    if cols['public_id']['nullable'] or cols['access_version']['nullable'] or not unique:
        # Migration 0013 may have added both columns without rules on a database built by migrations.
        with op.batch_alter_table('users') as batch_op:
            batch_op.alter_column('public_id', existing_type=sa.String(36), nullable=False)
            batch_op.alter_column('access_version', existing_type=sa.Integer(), nullable=False,
                                  server_default='0')
            if not unique:
                batch_op.create_index(INDEX, ['public_id'], unique=True)


def downgrade() -> None:
    names = {i['name'] for i in sa.inspect(op.get_bind()).get_indexes('users')}
    with op.batch_alter_table('users') as batch_op:
        if INDEX in names:
            batch_op.drop_index(INDEX)
        batch_op.drop_column('access_version')
        batch_op.drop_column('public_id')
