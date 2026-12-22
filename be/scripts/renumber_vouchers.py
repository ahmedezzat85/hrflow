"""
be/scripts/renumber_vouchers.py
One-time renumbering of one year's voucher numbers so they run 1, 2, 3 ... down the accountant sheet (D-075).

Order: the accountant sheet's own order (date, then entry order), so the database and the exported sheet cannot disagree.
Records that hold a number but are not on the sheet (void, or outside the Local book) follow, in their old order.
The numbers stay stored as YYNNNN; only their sequence changes. The year's counter moves to the last number used.
Safe to repeat: a year already in order changes nothing.

Dry run by default: everything is done inside one transaction, the result is printed, then rolled back.
Take a backup before --apply.

Usage (from be/):
    python scripts/renumber_vouchers.py --year 2026 --map /work/voucher-map.csv           # dry run
    python scripts/renumber_vouchers.py --year 2026 --map /work/voucher-map.csv --apply --by you@company.com
"""
import argparse
import csv
import json
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import func  # noqa: E402

from db import get_db_context  # noqa: E402
from finance import vouchers  # noqa: E402
from finance.accountant_sheet.rows import RowBuilder  # noqa: E402
from finance.models import BillDB, PaymentDB, PayrollRunDB, VoucherCounterDB  # noqa: E402
from models_db import AuditLogDB, InsuranceClaimDB  # noqa: E402

TARGETS = (
    ("bills", BillDB, BillDB.voucher_number),
    ("statutory payments", PaymentDB, PaymentDB.voucher_number),
    ("payroll runs", PayrollRunDB, PayrollRunDB.voucher_number),
    ("insurance claim payments", InsuranceClaimDB, InsuranceClaimDB.payment_voucher_number),
)
TEMP = "~"  # marks a row already moved in the first pass; never a real number, so the unique indexes never collide


def sheet_numbers(db, year):
    """The stored numbers of the year, in the order the accountant sheet lists them (first appearance)."""
    data = RowBuilder(db, year).build()
    db.rollback()  # the builder may flush numbers for overseas transfers; this tool writes nothing of its own here
    seen = []
    for line in data.lines:
        if line.voucher and line.voucher.isdigit():
            stored = vouchers.format_voucher(year, int(line.voucher))
            if stored not in seen:
                seen.append(stored)
    return seen


def plan(db, year):
    """{old stored number: new stored number} for every number of the year."""
    prefix = f"{year % 100:02d}"
    held = set()
    for _name, _model, column in TARGETS:
        held.update(v for (v,) in db.query(column).filter(column.like(f"{prefix}%")).all() if v)
    on_sheet = sheet_numbers(db, year)
    missing = [v for v in on_sheet if v not in held]
    if missing:
        raise ValueError(f"The sheet shows numbers no record holds: {', '.join(missing)}. Nothing was changed.")
    order = on_sheet + sorted(held - set(on_sheet))
    return {old: vouchers.format_voucher(year, n) for n, old in enumerate(order, start=1)}, len(on_sheet)


def apply_plan(db, year, mapping, actor_email):
    """Two passes so a number is never held by two rows at once. Returns the rows moved per table."""
    moved = {}
    changing = {old: new for old, new in mapping.items() if old != new}
    for name, model, column in TARGETS:
        count = 0
        for old, new in changing.items():
            count += db.query(model).filter(column == old).update({column.key: TEMP + new}, synchronize_session=False)
        moved[name] = count
    for name, model, column in TARGETS:
        db.query(model).filter(column.like(TEMP + "%")).update({column.key: func.substr(column, 2)}, synchronize_session=False)
    last = len(mapping)
    counter = db.get(VoucherCounterDB, year)
    if counter is None:
        db.add(VoucherCounterDB(year=year, last_seq=last))
    else:
        counter.last_seq = last
    db.add(AuditLogDB(timestamp=datetime.utcnow().isoformat(), actor_email=actor_email, action="vouchers.renumbered",
                      target_type="finance_vouchers", target_id=str(year),
                      details=json.dumps({"changed": len(changing), "last": last}, ensure_ascii=False)))
    db.flush()
    return moved


def write_map(path, mapping):
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["old_voucher", "new_voucher", "new_number"])
        for old, new in mapping.items():
            writer.writerow([old, new, vouchers.display(new)])


def main(argv=None):
    parser = argparse.ArgumentParser(description="Renumber one year's vouchers 1..N in accountant-sheet order.")
    parser.add_argument("--year", type=int, required=True)
    parser.add_argument("--map", help="CSV file to write with the old and new numbers (never overwritten)")
    parser.add_argument("--apply", action="store_true", help="Write the changes (default is a dry run)")
    parser.add_argument("--by", help="Your email, recorded as who made the change (required with --apply)")
    args = parser.parse_args(argv)
    if args.apply and not (args.by or "").strip():
        parser.error("--by is required with --apply")
    if args.apply and not args.map:
        parser.error("--map is required with --apply: it is the only link between old and new numbers")
    if args.map and os.path.exists(args.map):
        print(f"{args.map} already exists; not overwritten.")
        return 1

    with get_db_context() as db:
        try:
            mapping, on_sheet = plan(db, args.year)
        except ValueError as exc:
            print(exc)
            return 1
        changing = sum(1 for old, new in mapping.items() if old != new)
        print(f"{len(mapping)} numbers in {args.year}: {on_sheet} on the sheet, {len(mapping) - on_sheet} not on it; {changing} would change.")
        if not changing:
            print("Already in order. Nothing to change.")
            return 0
        moved = apply_plan(db, args.year, mapping, (args.by or "dry run").strip())
        for name, count in moved.items():
            print(f"  {name}: {count} rows")
        if args.map:
            write_map(args.map, mapping)
            print(f"Map written to {args.map}")
        if not args.apply:
            db.rollback()
            print("Dry run: nothing was changed. Add --apply --by <your email> to write.")
            return 0
        db.commit()
        print("Renumbered.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
