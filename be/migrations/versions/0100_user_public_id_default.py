"""PostgreSQL fills users.public_id when the code does not (DEP-1)

0095 made the column required, and only the code since then sets it. After a rollback to an earlier release nobody could
add a user. Production is PostgreSQL; SQLite has no such default and is never rolled back.

Revision ID: 0100_user_public_id_default
Revises: 0099_suggested_app_roles
"""
from typing import Sequence, Union

from alembic import op

revision: str = '0100_user_public_id_default'
down_revision: Union[str, None] = '0099_suggested_app_roles'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if op.get_bind().dialect.name == 'postgresql':
        op.execute("ALTER TABLE users ALTER COLUMN public_id SET DEFAULT gen_random_uuid()::text")


def downgrade() -> None:
    if op.get_bind().dialect.name == 'postgresql':
        op.execute("ALTER TABLE users ALTER COLUMN public_id DROP DEFAULT")
