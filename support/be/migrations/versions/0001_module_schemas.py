"""One schema per module, and access for the runtime login.

The owner login (which runs migrations) owns every schema and table. The runtime login gets only row access,
so a bug or an attacker in the running service cannot change the schema. Later migrations narrow this further
where needed (for example, audit rows can only be added).

Revision ID: 0001
Revises:
"""
import os

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

SCHEMAS = ("clients", "contracts", "desk", "service")


def _app_role() -> str:
    role = os.getenv("SUPPORT_APP_ROLE", "support_app")
    if not role.replace("_", "").isalnum():
        raise ValueError("SUPPORT_APP_ROLE must be a plain identifier")
    return role


def upgrade() -> None:
    app = _app_role()
    # Nobody but the owner may create objects in public.
    op.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
    for schema in SCHEMAS:
        op.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
        op.execute(f"REVOKE ALL ON SCHEMA {schema} FROM PUBLIC")
        op.execute(f'GRANT USAGE ON SCHEMA {schema} TO "{app}"')
        op.execute(
            f'ALTER DEFAULT PRIVILEGES IN SCHEMA {schema} GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO "{app}"'
        )
        op.execute(f'ALTER DEFAULT PRIVILEGES IN SCHEMA {schema} GRANT USAGE, SELECT ON SEQUENCES TO "{app}"')
    # The readiness check compares the schema version with the code.
    op.execute(f'GRANT SELECT ON service.alembic_version TO "{app}"')


def downgrade() -> None:
    app = _app_role()
    op.execute(f'REVOKE ALL ON service.alembic_version FROM "{app}"')
    for schema in reversed(SCHEMAS):
        op.execute(f'ALTER DEFAULT PRIVILEGES IN SCHEMA {schema} REVOKE ALL ON TABLES FROM "{app}"')
        op.execute(f'ALTER DEFAULT PRIVILEGES IN SCHEMA {schema} REVOKE ALL ON SEQUENCES FROM "{app}"')
        if schema != "service":  # holds the version table until Alembic removes it
            op.execute(f"DROP SCHEMA IF EXISTS {schema}")
