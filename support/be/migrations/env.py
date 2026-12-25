"""Alembic environment. The version table lives in the `service` schema, never in `public`."""
import os

from alembic import context
from sqlalchemy import create_engine, pool, text

from app.db import Base
from app.registry import load_all_models

load_all_models()

config = context.config
target_metadata = Base.metadata


def run_migrations_online() -> None:
    url = config.attributes.get("database_url") or os.getenv("SUPPORT_MIGRATION_DATABASE_URL", "")
    if not url:
        raise RuntimeError("SUPPORT_MIGRATION_DATABASE_URL is not set")
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        # The version table needs its schema before the first migration runs.
        connection.execute(text("CREATE SCHEMA IF NOT EXISTS service"))
        connection.commit()
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            version_table_schema="service",
            include_schemas=True,
            transaction_per_migration=True,
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    raise RuntimeError("Offline (SQL script) migrations are not supported")
run_migrations_online()
