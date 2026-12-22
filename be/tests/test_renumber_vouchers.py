"""scripts/renumber_vouchers.py and vouchers.display (D-075): a year's vouchers renumbered 1..N in accountant-sheet order."""
import csv
import os
import sys

import pytest

from db import get_db_context
from finance import vouchers
from finance.models import BillDB, VendorDB, VoucherCounterDB
from test_accountant_sheet_export import _account, _add, _bill

SCRIPTS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import renumber_vouchers as tool


def test_display_shows_the_sequence_alone():
    assert vouchers.display("260063") == "63"
    assert vouchers.display("V260063") == "63"
    assert vouchers.display("250001") == "1"
    assert vouchers.display("2612345") == "12345"
    assert vouchers.display(None) == "" and vouchers.display("") == ""
    assert vouchers.display("SUB-1") == "SUB-1"


@pytest.fixture
def year(app_client):
    """Bills approved out of date order, one void bill that is not on the sheet, and a 2025 number that must not move."""
    with get_db_context() as db:
        cash = _account(db, "Renumber Cash", "Cash Account", "EGP", kind="cash", opening=10000.0)
        _bill(db, cash, "Other", "RN-1", "2026-03-01", 100.0, "taxable", "260005", "Late date, early approval")
        _bill(db, cash, "Other", "RN-2", "2026-01-10", 200.0, "taxable", "260002", "First by date")
        _bill(db, cash, "Other", "RN-3", "2026-02-01", 300.0, "taxable", "260009", "Second by date")
        vendor = _add(db, VendorDB(name="Void Vendor"))
        _add(db, BillDB(vendor_id=vendor.id, bill_number="RN-V", issue_date="2026-02-02", status="void", currency="EGP",
                        total=50.0, voucher_number="260003"))
        _bill(db, cash, "Other", "RN-25", "2025-12-01", 10.0, "taxable", "250001", "Last year")
        counter = db.get(VoucherCounterDB, 2026)
        if counter is None:
            db.add(VoucherCounterDB(year=2026, last_seq=9))
        else:
            counter.last_seq = 9
        db.commit()


def _numbers():
    with get_db_context() as db:
        return {b.bill_number: b.voucher_number for b in db.query(BillDB).filter(BillDB.bill_number.like("RN-%"))}


def test_dry_run_changes_nothing_then_apply_numbers_in_sheet_order(year, tmp_path, capsys):
    before = _numbers()
    path = str(tmp_path / "map.csv")
    assert tool.main(["--year", "2026", "--map", path]) == 0
    assert _numbers() == before
    assert "Dry run" in capsys.readouterr().out
    os.remove(path)

    assert tool.main(["--year", "2026", "--map", path, "--apply", "--by", "owner@example.com"]) == 0
    after = _numbers()
    assert after["RN-2"] == "260001" and after["RN-3"] == "260002" and after["RN-1"] == "260003"
    assert after["RN-V"] == "260004"   # not on the sheet: after the sheet's numbers
    assert after["RN-25"] == "250001"  # another year is untouched
    with get_db_context() as db:
        assert db.get(VoucherCounterDB, 2026).last_seq == 4
    with open(path, encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert {"old_voucher": "260002", "new_voucher": "260001", "new_number": "1"} in rows

    # Already in order: nothing to do, and the next approval takes the next number
    assert tool.main(["--year", "2026"]) == 0
    assert "Already in order" in capsys.readouterr().out
    with get_db_context() as db:
        assert vouchers.next_voucher_number(db, __import__("datetime").datetime(2026, 12, 1)) == "260005"
        db.rollback()


def test_apply_needs_who_and_a_map_and_never_overwrites_a_map(year, tmp_path):
    with pytest.raises(SystemExit):
        tool.main(["--year", "2026", "--apply", "--map", str(tmp_path / "m.csv")])
    with pytest.raises(SystemExit):
        tool.main(["--year", "2026", "--apply", "--by", "owner@example.com"])
    existing = tmp_path / "m.csv"
    existing.write_text("x")
    assert tool.main(["--year", "2026", "--map", str(existing)]) == 1
    assert existing.read_text() == "x"
