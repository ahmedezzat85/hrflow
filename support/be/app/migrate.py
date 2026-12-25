"""Migration step, run on its own before a release starts (python -m app.migrate). The service never runs it at start.

It connects with the owner login (SUPPORT_MIGRATION_DATABASE_URL); the running service uses a login that cannot
change the schema.
"""
import os
import sys

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def alembic_config(url: str | None = None) -> Config:
    cfg = Config(os.path.join(HERE, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(HERE, "migrations"))
    if url:
        cfg.attributes["database_url"] = url
    return cfg


def head_revision() -> str:
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def upgrade(url: str, revision: str = "head") -> None:
    command.upgrade(alembic_config(url), revision)


def main() -> int:
    url = os.getenv("SUPPORT_MIGRATION_DATABASE_URL", "")
    if not url:
        print("SUPPORT_MIGRATION_DATABASE_URL is not set", file=sys.stderr)
        return 2
    upgrade(url)
    print(f"Support database at {head_revision()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
