"""REV-S3: migration 0103 as production runs it. On a brand-new database an earlier migration makes the table from the
model, so this one goes down first and then up through the migration itself."""
from pathlib import Path

from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import create_engine, inspect

from config import Config

BE = Path(__file__).resolve().parents[1]
TABLE = "finance_stripe_rows"


def _table(url):
    engine = create_engine(url)
    try:
        found = inspect(engine)
        if TABLE not in found.get_table_names():
            return None
        return ({c["name"] for c in found.get_columns(TABLE)},
                {i["name"]: bool(i["unique"]) for i in found.get_indexes(TABLE)})
    finally:
        engine.dispose()


def test_down_to_0102_and_up_again(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'migrated.db'}"
    monkeypatch.setattr(Config, "DATABASE_URL", url)
    monkeypatch.setattr(Config, "DB_TYPE", "sqlite")
    alembic = AlembicConfig(str(BE / "alembic.ini"))
    alembic.set_main_option("script_location", str(BE / "migrations"))
    command.upgrade(alembic, "head")

    command.downgrade(alembic, "0102_billing_base")
    assert _table(url) is None

    command.upgrade(alembic, "head")
    columns, indexes = _table(url)
    assert {"dedupe_key", "ledger_transaction_id", "fee_ledger_transaction_id", "payment_id"} <= columns
    assert indexes["ix_finance_stripe_rows_dedupe_key"] is True
