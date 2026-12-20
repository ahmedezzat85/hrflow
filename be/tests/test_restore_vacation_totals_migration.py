"""
be/tests/test_restore_vacation_totals_migration.py
Migration 0091 resets only the yearly vacation totals that the old edit form overwrote. Synthetic rows.
"""
import importlib.util
import os

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

BE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load():
    path = os.path.join(BE_DIR, "migrations", "versions", "0091_restore_vacation_totals.py")
    spec = importlib.util.spec_from_file_location("mig_0091", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_resets_only_damaged_totals_with_the_logged_save():
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE employees (id INTEGER PRIMARY KEY, vac_total INTEGER)")
        conn.exec_driver_sql("CREATE TABLE audit_log (id INTEGER PRIMARY KEY, timestamp TEXT, action TEXT, target_type TEXT, target_id TEXT)")
        # 3: damaged and logged. 4: already corrected by hand. 5: damaged number but no logged save. 8: not listed.
        conn.exec_driver_sql("INSERT INTO employees VALUES (3, 15), (4, 25), (5, 6), (8, 11)")
        for emp_id in (3, 4, 8):
            conn.exec_driver_sql(
                "INSERT INTO audit_log (timestamp, action, target_type, target_id) "
                f"VALUES ('2026-12-13 17:00:00', 'employee.update', 'employee', '{emp_id}')")
        mod = _load()
        with Operations.context(MigrationContext.configure(conn)):
            mod.upgrade()
            mod.upgrade()  # running twice changes nothing more
        rows = dict(conn.exec_driver_sql("SELECT id, vac_total FROM employees").fetchall())
    assert rows == {3: 21, 4: 25, 5: 6, 8: 11}
