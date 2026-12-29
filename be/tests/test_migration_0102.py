"""BIL-1a: migration 0102 as production runs it, from the schema of 0101. On a brand-new database an earlier migration
makes these parts from the models, so this one goes down first and then up through the migration itself."""
from pathlib import Path

from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import create_engine, inspect, text

from config import Config

BE = Path(__file__).resolve().parents[1]
TABLES = {"finance_billing_requests", "finance_payer_matches", "finance_billing_differences", "finance_billing_checks"}


def _state(url):
    engine = create_engine(url)
    try:
        with engine.connect() as c:
            found = inspect(c)
            tables = set(found.get_table_names())
            payments = {column["name"] for column in found.get_columns("finance_payments")}
            keys = [k["constrained_columns"] for k in found.get_foreign_keys("finance_payments")]
            checks = {k["name"] for k in found.get_check_constraints("finance_payments")}
            indexes = dict(c.execute(text("SELECT name, sql FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL")).all())
            invoices = {column["name"] for column in found.get_columns("finance_sales_invoices")}
    finally:
        engine.dispose()
    return tables, payments, keys, checks, indexes, invoices


def test_down_to_0101_and_up_again(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'migrated.db'}"
    monkeypatch.setattr(Config, "DATABASE_URL", url)
    monkeypatch.setattr(Config, "DB_TYPE", "sqlite")
    alembic = AlembicConfig(str(BE / "alembic.ini"))
    alembic.set_main_option("script_location", str(BE / "migrations"))
    command.upgrade(alembic, "head")

    command.downgrade(alembic, "0101_record_versions")
    tables, payments, _keys, _checks, _indexes, invoices = _state(url)
    assert not TABLES & tables and "paid_by" not in payments and "payment_link" not in invoices

    command.upgrade(alembic, "head")
    tables, payments, keys, checks, indexes, invoices = _state(url)
    assert TABLES <= tables
    assert {"paid_by", "fee_ledger_transaction_id"} <= payments and "payment_link" in invoices
    assert ["fee_ledger_transaction_id"] in keys and ["ledger_transaction_id"] in keys
    assert {"ck_finance_payments_paid_by", "ck_finance_payments_direction"} <= checks
    # The rebuild of the payments table keeps its partial unique indexes partial
    assert "WHERE" in indexes["uq_finance_payments_voucher_number"].upper()
    assert "uq_finance_payments_ledger_transaction_id" in indexes
