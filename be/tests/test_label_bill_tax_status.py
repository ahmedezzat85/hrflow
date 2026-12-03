"""scripts/label_bill_tax_status.py: the one-time Taxable / Non-taxable labelling of one year's bills (D-065)."""
import csv
import os
import sys

import pytest

SCRIPTS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import label_bill_tax_status as tool
from db import get_db_context
from finance.models import BillDB, VendorDB
from models_db import AuditLogDB


@pytest.fixture
def bills(app_client):
    """Paid 2025 bills without a value, one already labelled, one of 2026 and one void."""
    with get_db_context() as db:
        vendor = VendorDB(name="Label Vendor", category="Operations")
        db.add(vendor)
        db.flush()
        for number, date, status, value in (
            ("BILL-2025-0001", "2025-01-05", "paid", None),
            ("BILL-2025-0002", "2025-02-05", "paid", None),
            ("BILL-2025-0003", "2025-03-05", "paid", None),
            ("BILL-2025-0004", "2025-04-05", "paid", "non_taxable"),
            ("BILL-2025-0005", "2025-05-05", "void", None),
            ("BILL-2026-0001", "2026-01-05", "paid", None),
            ("BILL-2025-0006", "2025-06-05", "paid", None),  # USD
        ):
            db.add(BillDB(bill_number=number, vendor_id=vendor.id, issue_date=date, due_date=date,
                          currency="USD" if number == "BILL-2025-0006" else "EGP", total=100.0, status=status, tax_status=value))


def _file(tmp_path, rows, delimiter=",", encoding="utf-8-sig"):
    path = tmp_path / "labels.csv"
    with open(path, "w", encoding=encoding, newline="") as handle:
        writer = csv.writer(handle, delimiter=delimiter)
        writer.writerow(["bill_number", "tax_status"])
        writer.writerows(rows)
    return str(path)


def _values():
    with get_db_context() as db:
        return {b.bill_number: b.tax_status for b in db.query(BillDB).all()}


def _apply(path, *extra):
    return tool.main(["apply", "--year", "2025", "--file", path, *extra])


def test_export_lists_only_that_years_egp_bills_and_never_overwrites(bills, tmp_path):
    path = str(tmp_path / "out.csv")
    assert tool.main(["export", "--year", "2025", "--file", path]) == 0
    with open(path, encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert [r["bill_number"] for r in rows] == [f"BILL-2025-000{n}" for n in (1, 2, 3, 4)]
    assert rows[0]["vendor"] == "Label Vendor" and rows[0]["amount"] == "100.00"
    assert [r["tax_status"] for r in rows] == ["", "", "", "Non-taxable"]
    assert tool.main(["export", "--year", "2025", "--file", path]) == 1


def test_dry_run_changes_nothing_then_apply_fills_only_empty_bills(bills, tmp_path, capsys):
    path = _file(tmp_path, [["BILL-2025-0001", "Taxable"], ["BILL-2025-0002", "غير  ضريبي"],
                            ["BILL-2025-0003", ""], ["BILL-2025-0004", "taxable"]])
    before = _values()
    assert _apply(path) == 0
    assert _values() == before

    assert _apply(path, "--apply", "--by", "owner@example.com") == 0
    assert "Changed 2 bills." in capsys.readouterr().out
    after = _values()
    assert after["BILL-2025-0001"] == "taxable" and after["BILL-2025-0002"] == "non_taxable"
    assert after["BILL-2025-0003"] is None
    assert after["BILL-2025-0004"] == "non_taxable"  # an existing value is never overwritten
    assert after["BILL-2026-0001"] is None

    with get_db_context() as db:
        entries = db.query(AuditLogDB).filter(AuditLogDB.action == "bill.tax_status_changed").all()
        assert len(entries) == 2 and all("owner@example.com" in (e.actor_email or "") for e in entries)
        bill = db.query(BillDB).filter(BillDB.bill_number == "BILL-2025-0001").one()
        assert bill.status == "paid" and float(bill.total) == 100.0

    assert _apply(path, "--apply", "--by", "owner@example.com") == 0  # safe to repeat
    assert "Changed 0 bills." in capsys.readouterr().out


@pytest.mark.parametrize("bad_row", [
    ["BILL-2025-9999", "Taxable"],
    ["BILL-2026-0001", "Taxable"],
    ["BILL-2025-0005", "Taxable"],
    ["BILL-2025-0002", "yes"],
    ["BILL-2025-0006", "Taxable"],  # not an EGP bill
    ["BILL-2025-0001", "Non-taxable"],  # the same bill twice
])
def test_one_wrong_row_stops_the_whole_file(bills, tmp_path, bad_row):
    path = _file(tmp_path, [["BILL-2025-0001", "Taxable"], bad_row])
    before = _values()
    assert _apply(path, "--apply", "--by", "owner@example.com") == 1
    assert _values() == before


def test_reads_what_excel_saves_with_arabic_text(bills, tmp_path):
    path = _file(tmp_path, [["BILL-2025-0001", "ضريبي"]], delimiter=";", encoding="cp1256")
    assert _apply(path, "--apply", "--by", "owner@example.com") == 0
    assert _values()["BILL-2025-0001"] == "taxable"


def test_apply_needs_who_and_the_two_columns(bills, tmp_path):
    with pytest.raises(SystemExit):
        _apply(_file(tmp_path, []), "--apply")
    wrong = tmp_path / "wrong.csv"
    wrong.write_text("number,value\n1,2\n", encoding="utf-8")
    assert _apply(str(wrong)) == 1
