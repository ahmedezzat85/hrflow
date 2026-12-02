"""
be/scripts/clear_import_subscription_notes.py
One-off: the historical importer wrote long provenance text into subscription charges ("Imported (batch 3, row ...,
file ...)") and the variance reason "Historical import". Clear exactly those, nothing else: notes typed by hand and
other variance reasons are left alone.

Before anything is changed, every affected row (id, note, variance_reason) is written to a CSV so the change can be
undone. Dry run by default: it prints the counts and writes nothing.

Usage (from be/):
    python scripts/clear_import_subscription_notes.py                              # dry run
    python scripts/clear_import_subscription_notes.py --apply --export notes.csv   # export, then commit
"""
import argparse
import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_session_factory  # noqa: E402
import models_db  # noqa: E402,F401 - register every model so relationships resolve
from finance.models import SubscriptionChargeDB  # noqa: E402

NOTE_PREFIX = "Imported (batch"
VARIANCE_REASON = "Historical import"


def find_affected(db):
    """Charges whose note is importer text or whose variance reason is the importer's."""
    rows = []
    for c in db.query(SubscriptionChargeDB).all():
        note_hit = (c.note or "").lstrip().startswith(NOTE_PREFIX)
        reason_hit = (c.variance_reason or "").strip() == VARIANCE_REASON
        if note_hit or reason_hit:
            rows.append((c, note_hit, reason_hit))
    return rows


def clear(db, apply: bool, export_path: str | None = None) -> dict:
    affected = find_affected(db)
    if apply:
        if not export_path:
            raise ValueError("An export file is required with --apply")
        with open(export_path, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["charge_id", "note", "variance_reason"])
            for c, _, _ in affected:
                w.writerow([c.id, c.note or "", c.variance_reason or ""])
        for c, note_hit, reason_hit in affected:
            if note_hit:
                c.note = ""
            if reason_hit:
                c.variance_reason = None
        db.commit()
    return {
        "charges": len(affected),
        "notes_cleared": sum(1 for _, n, _ in affected if n),
        "reasons_cleared": sum(1 for _, _, r in affected if r),
    }


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--apply", action="store_true", help="export the old values, then commit (default is a dry run)")
    p.add_argument("--export", default=None, help="CSV file for the old values (required with --apply)")
    args = p.parse_args()
    if args.apply and not args.export:
        raise SystemExit("--apply needs --export <file.csv>")
    db = get_session_factory()()
    try:
        result = clear(db, args.apply, args.export)
    finally:
        db.close()
    print(f"{'APPLIED' if args.apply else 'DRY RUN'}: {result}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
