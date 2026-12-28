"""Applies the database migrations of the app image it runs in. Started by the "migrate" service of docker-compose.yml.

It is mounted into the container, not part of the image, so it also works with images built before it existed.
All migrations run in one transaction (be/migrations/env.py): when one fails, the database is exactly as it was.

  --allow-newer   Going back to an older version: a database that is already newer than the image is left as it is.
                  Without it that is an error, because a new release must know every migration of the database.
"""
import os
import sys

APP_DIR = os.environ.get("HRFLOW_APP_DIR", "/app")
NEWER_REFUSED = 3


def main(argv: list[str]) -> int:
    # Do not wait forever behind a forgotten open transaction while the app is stopped.
    os.environ.setdefault("PGOPTIONS", "-c lock_timeout=60s")
    os.chdir(APP_DIR)
    sys.path.insert(0, APP_DIR)
    from alembic import command
    from alembic.config import Config as AlembicConfig
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory
    from alembic.util.exc import CommandError
    from sqlalchemy import create_engine, pool
    from config import Config

    cfg = AlembicConfig("alembic.ini")
    script = ScriptDirectory.from_config(cfg)
    engine = create_engine(Config.DATABASE_URL, poolclass=pool.NullPool)
    with engine.connect() as conn:
        current = MigrationContext.configure(conn).get_current_heads()
    unknown = []
    for revision in current:
        try:
            script.get_revision(revision)
        except CommandError:
            unknown.append(revision)
    print(f"[migrate] database: {', '.join(current) or 'empty'}; this version: {script.get_current_head()}", flush=True)
    if unknown:
        if "--allow-newer" in argv:
            print("[migrate] The database is newer than this version. It is left as it is.", flush=True)
            return 0
        print("[migrate] REFUSED: the database has migrations that this version does not know.", file=sys.stderr, flush=True)
        return NEWER_REFUSED
    command.upgrade(cfg, "head")
    print("[migrate] Done.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
