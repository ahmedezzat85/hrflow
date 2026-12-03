"""One-time labelling of one year's vendor bills as Taxable / Non-taxable from a filled spreadsheet (D-065).

    python label_bill_tax_status.py export --year 2025 --file bills-2025.csv
    python label_bill_tax_status.py apply  --year 2025 --file bills-2025.csv                     (dry run)
    python label_bill_tax_status.py apply  --year 2025 --file bills-2025.csv --apply --by you@company.com

`apply` reads the `bill_number` and `tax_status` columns (Taxable, Non-taxable, ضريبي, غير ضريبي; empty = leave it).
Only EGP bills have a tax status. It only fills bills that have no value yet, only bills dated in the given year, and writes through the bill service,
so each change is recorded as `bill.tax_status_changed`. A file with any wrong row changes nothing. Safe to repeat.
"""
import argparse
import collections
import csv
import io
import os
import sys

BE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "be")
if BE_DIR not in sys.path:
    sys.path.insert(0, BE_DIR)

from db import get_db_context
from finance import tax_status as tax
from finance.models import BillDB
from finance.repositories.bills_repository import BillsRepository
from finance.schemas import BillUpdate
from finance.services.bills_service import BillActor, BillsService
from repositories.sql.audit import SqlAuditRepository

COLUMNS = ["bill_number", "vendor", "bill_date", "currency", "amount", "category", "status", "tax_status"]
ARABIC = {"ضريبي": tax.TAXABLE, "غير ضريبي": tax.NON_TAXABLE}

SET = "will set"
SAME = "already has this value"
BLANK = "left empty"
KEPT = "has another value, kept"
# Any of these means the file is wrong: nothing is written
NOT_FOUND = "ERROR: no bill with this number"
WRONG_YEAR = "ERROR: bill is not dated in the chosen year"
VOID = "ERROR: bill is void"
NOT_EGP = "ERROR: only EGP bills have a tax status"
BAD_VALUE = "ERROR: unknown tax status"
REPEATED = "ERROR: bill number appears more than once"

Row = collections.namedtuple("Row", "line bill_number value outcome bill_id")


def _in_year(bill, year):
    return str(bill.issue_date or "").startswith(f"{year}-")


def export_rows(db, year):
    bills = db.query(BillDB).filter(BillDB.status != "void").order_by(BillDB.issue_date, BillDB.bill_number).all()
    return [
        {
            "bill_number": b.bill_number or "",
            "vendor": b.vendor.name if b.vendor else "",
            "bill_date": str(b.issue_date),
            "currency": b.currency,
            "amount": f"{float(b.total or 0):.2f}",
            "category": (b.category.name if b.category else b.imported_category) or "",
            "status": b.status,
            "tax_status": tax.LABELS.get(b.tax_status, ""),
        }
        for b in bills
        if _in_year(b, year) and tax.applies(b.currency)
    ]


def read_file(path):
    """(line number, bill number, typed tax status) per row. Accepts what Excel saves: UTF-8 or Arabic ANSI, `,` or `;`."""
    with open(path, "rb") as handle:
        raw = handle.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1256")
    header = text.split("\n", 1)[0]
    delimiter = max(",;\t", key=header.count)
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=delimiter)
    reader.fieldnames = [(name or "").strip().lower() for name in (reader.fieldnames or [])]
    missing = {"bill_number", "tax_status"} - set(reader.fieldnames)
    if missing:
        raise ValueError(f"The file has no column: {', '.join(sorted(missing))}")
    rows = []
    for line, record in enumerate(reader, start=2):
        number = (record.get("bill_number") or "").strip()
        typed = (record.get("tax_status") or "").strip()
        if number or typed:
            rows.append((line, number, typed))
    return rows


def plan(db, rows, year):
    """What each file row would do. Reads only."""
    by_number = {b.bill_number.upper(): b for b in db.query(BillDB).filter(BillDB.bill_number.isnot(None)).all()}
    seen = collections.Counter(number.upper() for _, number, _ in rows)
    planned = []
    for line, number, typed in rows:
        bill = by_number.get(number.upper())
        value = tax.parse(typed) or ARABIC.get(" ".join(typed.split()))
        if seen[number.upper()] > 1:
            outcome = REPEATED
        elif bill is None:
            outcome = NOT_FOUND
        elif not _in_year(bill, year):
            outcome = WRONG_YEAR
        elif typed and not value:
            outcome = BAD_VALUE
        elif not typed:
            outcome = BLANK
        elif bill.status == "void":
            outcome = VOID
        elif not tax.applies(bill.currency):
            outcome = NOT_EGP
        elif not bill.tax_status:
            outcome = SET
        else:
            outcome = SAME if bill.tax_status == value else KEPT
        planned.append(Row(line, number, value, outcome, bill.id if bill else None))
    return planned


def apply_plan(db, planned, actor_email):
    """Writes the SET rows. Returns how many; refuses a plan that contains an error."""
    if any(row.outcome.startswith("ERROR") for row in planned):
        raise ValueError("The file has errors; nothing was changed.")
    service = BillsService(BillsRepository(db), audit=SqlAuditRepository())
    actor = BillActor(email=actor_email, permissions=frozenset({"finance.bill.write"}))
    todo = [row for row in planned if row.outcome == SET]
    for row in todo:
        service.update_bill(row.bill_id, BillUpdate(tax_status=row.value), actor)
    return len(todo)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Label one year's bills as Taxable / Non-taxable from a spreadsheet.")
    parser.add_argument("command", choices=["export", "apply"])
    parser.add_argument("--year", type=int, required=True)
    parser.add_argument("--file", required=True, help="CSV file to write (export) or read (apply)")
    parser.add_argument("--apply", action="store_true", help="Write the changes (default is a dry run)")
    parser.add_argument("--by", help="Your email, recorded as who made the changes (required with --apply)")
    args = parser.parse_args(argv)
    if args.apply and not (args.by or "").strip():
        parser.error("--by is required with --apply")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    with get_db_context() as db:
        if args.command == "export":
            if os.path.exists(args.file):
                print(f"{args.file} already exists; not overwritten.")
                return 1
            rows = export_rows(db, args.year)
            with open(args.file, "w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=COLUMNS)
                writer.writeheader()
                writer.writerows(rows)
            print(f"Wrote {len(rows)} bills of {args.year} to {args.file}")
            return 0

        try:
            planned = plan(db, read_file(args.file), args.year)
        except (OSError, ValueError) as exc:
            print(exc)
            return 1
        for outcome, count in collections.Counter(row.outcome for row in planned).items():
            print(f"{count:5d}  {outcome}")
        for row in planned:
            if row.outcome.startswith("ERROR") or row.outcome == KEPT:
                print(f"  line {row.line}: {row.bill_number or '(no number)'}: {row.outcome}")
        if any(row.outcome.startswith("ERROR") for row in planned):
            print("Nothing was changed. Correct the file and run again.")
            return 1
        if not args.apply:
            print("Dry run: nothing was changed. Add --apply --by <your email> to write.")
            return 0
        print(f"Changed {apply_plan(db, planned, args.by.strip())} bills.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
