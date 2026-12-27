"""0098_auth_session_last_action

Platform plan, SIGN-3b. One new, empty column, nothing else changes:
- auth_sessions.last_action_at: the latest real action a company service reported for the session at its renewals.
  Kept for HRFlow's idle limit (CLD-3); nothing reads it yet. It stays empty while PLATFORM_LINK_ENABLED is off.
The column is added only if missing: a database built from the models already has it.

Revision ID: 0098_auth_session_last_action
Revises: 0096_app_sign_in_codes
Create Date: 2026-12-27
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0098_auth_session_last_action'
down_revision: Union[str, None] = '0096_app_sign_in_codes'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    columns = {c['name'] for c in sa.inspect(op.get_bind()).get_columns('auth_sessions')}
    if 'last_action_at' not in columns:
        with op.batch_alter_table('auth_sessions') as batch_op:
            batch_op.add_column(sa.Column('last_action_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('auth_sessions') as batch_op:
        batch_op.drop_column('last_action_at')
