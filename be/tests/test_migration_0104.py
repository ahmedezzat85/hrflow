"""REV-S5: migration 0104 as production runs it. On a brand-new database an earlier migration makes the table from the
model, so this one goes down first and then up through the migration itself."""
from pathlib import Path

from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import create_engine, inspect

from config import Config

BE = Path(__file__).resolve().parents[1]
TABLE = "finance_subscription_sales"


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


def test_down_to_0103_and_up_again(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'migrated.db'}"
    monkeypatch.setattr(Config, "DATABASE_URL", url)
    monkeypatch.setattr(Config, "DB_TYPE", "sqlite")
    alembic = AlembicConfig(str(BE / "alembic.ini"))
    alembic.set_main_option("script_location", str(BE / "migrations"))
    command.upgrade(alembic, "head")

    command.downgrade(alembic, "0103_stripe_rows")
    assert _table(url) is None

    command.upgrade(alembic, "head")
    columns, indexes = _table(url)
    assert {"transaction_id", "salesperson_id", "subscriber_key"} <= columns
    assert indexes["ix_finance_subscription_sales_transaction_id"] is True


def test_the_rebuilt_commission_table_keeps_its_checks(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'checks.db'}"
    monkeypatch.setattr(Config, "DATABASE_URL", url)
    monkeypatch.setattr(Config, "DB_TYPE", "sqlite")
    alembic = AlembicConfig(str(BE / "alembic.ini"))
    alembic.set_main_option("script_location", str(BE / "migrations"))
    command.upgrade(alembic, "head")
    command.downgrade(alembic, "0103_stripe_rows")
    command.upgrade(alembic, "head")

    engine = create_engine(url)
    try:
        found = inspect(engine)
        checks = {c["name"] for c in found.get_check_constraints("finance_sales_commissions")}
        columns = {c["name"]: c["nullable"] for c in found.get_columns("finance_sales_commissions")}
    finally:
        engine.dispose()
    assert {"ck_finance_sales_commissions_status", "ck_dt_finance_sales_commissions_earned_date"} <= checks
    assert columns["invoice_id"] and columns["customer_id"] and "receipt_transaction_id" in columns
