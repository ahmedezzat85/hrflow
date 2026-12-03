"""
be/tests/test_voucher_numbers_2025_migration.py
D-066: migration 0087 numbers the 2025 records that had no voucher, in date order, and touches nothing else.
Synthetic rows in a minimal schema.
"""
import importlib.util
import os

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

BE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SCHEMA = (
    "CREATE TABLE finance_bills (id INTEGER PRIMARY KEY, bill_number TEXT, issue_date TEXT, status TEXT, voucher_number TEXT UNIQUE)",
    "CREATE TABLE finance_payments (id INTEGER PRIMARY KEY, related_bill_id INTEGER, related_statutory_obligation_id INTEGER, "
    "payment_date TEXT, is_reversed BOOLEAN, voucher_number TEXT UNIQUE)",
    "CREATE TABLE finance_payroll_runs (id INTEGER PRIMARY KEY, status TEXT, payment_date TEXT, period_end TEXT, voucher_number TEXT UNIQUE)",
    "CREATE TABLE finance_payroll_lines (id INTEGER PRIMARY KEY, payroll_run_id INTEGER, compensation_type TEXT)",
    "CREATE TABLE finance_voucher_counters (year INTEGER PRIMARY KEY, last_seq INTEGER NOT NULL DEFAULT 0)",
)

DATA = (
    # bills: id, number, issue date, status, voucher
    "INSERT INTO finance_bills VALUES (1, 'BILL-1', '2025-03-01', 'paid', NULL)",      # paid 2025-02-01: dated by payment
    "INSERT INTO finance_bills VALUES (2, 'BILL-2', '2025-01-10', 'approved', NULL)",  # unpaid: dated by issue date
    "INSERT INTO finance_bills VALUES (3, 'BILL-3', '2025-01-05', 'draft', NULL)",
    "INSERT INTO finance_bills VALUES (4, 'BILL-4', '2025-01-05', 'void', NULL)",
    "INSERT INTO finance_bills VALUES (5, 'SUB-X-2025-01', '2025-01-05', 'paid', NULL)",
    "INSERT INTO finance_bills VALUES (6, 'BILL-6', '2024-12-28', 'paid', NULL)",      # paid in 2025: a 2025 voucher
    "INSERT INTO finance_bills VALUES (7, 'BILL-7', '2025-12-30', 'paid', NULL)",      # paid in 2026: left alone
    "INSERT INTO finance_bills VALUES (8, 'BILL-8', '2026-02-01', 'paid', '260001')",
    # bill and remittance payments: id, bill, obligation, date, reversed, voucher
    "INSERT INTO finance_payments VALUES (1, 1, NULL, '2025-02-01', FALSE, NULL)",
    "INSERT INTO finance_payments VALUES (2, 6, NULL, '2025-01-02', FALSE, NULL)",
    "INSERT INTO finance_payments VALUES (3, 7, NULL, '2026-01-03', FALSE, NULL)",
    "INSERT INTO finance_payments VALUES (4, 1, NULL, '2025-01-01', TRUE, NULL)",      # reversed: not the paper date
    "INSERT INTO finance_payments VALUES (5, NULL, 10, '2025-01-10', FALSE, NULL)",
    "INSERT INTO finance_payments VALUES (6, NULL, 11, '2025-01-15', TRUE, NULL)",
    "INSERT INTO finance_payments VALUES (7, NULL, 12, '2026-01-15', FALSE, NULL)",
    # payroll runs: id, status, payment date, period end, voucher
    "INSERT INTO finance_payroll_runs VALUES (1, 'paid', '2025-01-10', '2025-01-31', NULL)",
    "INSERT INTO finance_payroll_runs VALUES (2, 'paid', '2025-02-02', '2025-01-31', NULL)",       # external only
    "INSERT INTO finance_payroll_runs VALUES (3, 'cancelled', '2025-03-02', '2025-02-28', NULL)",
    "INSERT INTO finance_payroll_runs VALUES (4, 'paid', '2024-12-30', '2024-12-31', NULL)",
    "INSERT INTO finance_payroll_lines VALUES (1, 1, 'internal_usd_cash')",
    "INSERT INTO finance_payroll_lines VALUES (2, 1, 'external_usd')",
    "INSERT INTO finance_payroll_lines VALUES (3, 2, 'external_usd')",
    "INSERT INTO finance_payroll_lines VALUES (4, 3, 'internal_usd_cash')",
    "INSERT INTO finance_payroll_lines VALUES (5, 4, 'internal_usd_cash')",
    "INSERT INTO finance_voucher_counters VALUES (2026, 1)",
)


def _load():
    path = os.path.join(BE_DIR, "migrations", "versions", "0087_voucher_numbers_2025.py")
    spec = importlib.util.spec_from_file_location("mig_0087", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _numbers(engine):
    with engine.connect() as conn:
        return {
            (table, row_id): number
            for table in ("finance_bills", "finance_payroll_runs", "finance_payments")
            for row_id, number in conn.execute(sa.text(f"SELECT id, voucher_number FROM {table} WHERE voucher_number IS NOT NULL"))
        }


def _counters(engine):
    with engine.connect() as conn:
        return dict(conn.execute(sa.text("SELECT year, last_seq FROM finance_voucher_counters")).fetchall())


def test_migration_0087_numbers_2025_in_date_order_and_back(tmp_path):
    mod = _load()
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'v.db'}")
    with engine.begin() as conn:
        for statement in SCHEMA + DATA:
            conn.execute(sa.text(statement))

    def run(fn):
        with engine.begin() as conn:
            with Operations.context(MigrationContext.configure(conn)):
                fn()

    run(mod.upgrade)
    expected = {
        ("finance_bills", 6): "250001",         # 01-02
        ("finance_bills", 2): "250002",         # 01-10: bill, then run, then remittance
        ("finance_payroll_runs", 1): "250003",  # 01-10
        ("finance_payments", 5): "250004",      # 01-10
        ("finance_bills", 1): "250005",         # 02-01
        ("finance_bills", 8): "260001",         # already numbered: unchanged
    }
    assert _numbers(engine) == expected
    assert _counters(engine) == {2025: 5, 2026: 1}

    run(mod.upgrade)  # nothing left to number
    assert _numbers(engine) == expected
    assert _counters(engine) == {2025: 5, 2026: 1}

    run(mod.downgrade)
    assert _numbers(engine) == {("finance_bills", 8): "260001"}
    assert _counters(engine) == {2026: 1}


def test_migration_0087_does_nothing_without_its_tables(tmp_path):
    mod = _load()
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'empty.db'}")
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            mod.upgrade()
            mod.downgrade()
