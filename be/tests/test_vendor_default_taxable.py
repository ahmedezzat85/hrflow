"""
be/tests/test_vendor_default_taxable.py
D-069: vendors other than Miscellaneous default to Taxable. Synthetic rows.
"""
import importlib.util
import os

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from db import get_db_context
from finance import tax_status
from finance.repositories.vendors_repository import VendorsRepository

BE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_default_for_vendor_names():
    assert tax_status.default_for_vendor("Carrefour") == tax_status.TAXABLE
    assert tax_status.default_for_vendor("") == tax_status.TAXABLE
    assert tax_status.default_for_vendor("Miscellaneous") is None
    assert tax_status.default_for_vendor("  miscellaneous cash ") is None


def test_new_vendor_takes_the_default_unless_one_is_given(app_client):
    with get_db_context() as db:
        repo = VendorsRepository(db)
        assert repo.create({"name": "Carrefour Test"}).default_tax_status == "taxable"
        assert repo.create({"name": "Miscellaneous"}).default_tax_status is None
        assert repo.create({"name": "Chosen Vendor", "default_tax_status": "non_taxable"}).default_tax_status == "non_taxable"


def test_migration_fills_only_empty_non_misc_vendors():
    path = os.path.join(BE_DIR, "migrations", "versions", "0093_vendor_default_taxable.py")
    spec = importlib.util.spec_from_file_location("mig_0093", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE finance_vendors (id INTEGER PRIMARY KEY, name TEXT, default_tax_status TEXT)")
        conn.exec_driver_sql("INSERT INTO finance_vendors VALUES (1,'Carrefour',NULL),(2,'Miscellaneous',NULL),"
                             "(3,'WE Data','non_taxable'),(4,'Miscellaneous cash',NULL),(5,'TAQA','taxable')")
        with Operations.context(MigrationContext.configure(conn)):
            mod.upgrade()
            mod.upgrade()  # twice changes nothing more
        rows = dict(conn.exec_driver_sql("SELECT id, default_tax_status FROM finance_vendors").fetchall())
    assert rows == {1: "taxable", 2: None, 3: "non_taxable", 4: None, 5: "taxable"}
