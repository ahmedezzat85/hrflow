"""
be/scripts/copy_salary_docs_to_employee_folders.py
One-off: copy the salary payment PDFs generated before the employee copy existed into
hr/employees/<id>-<name>/salary-payments/<yyyy>/. New documents get the copy when they are generated.

For every generated salary payment document, the PDF in hr/salary-payment-docs/ is copied to its employee folder.
Nothing is overwritten (an existing copy is left alone) and the main files are not touched. A document whose PDF is
missing is reported, never guessed.

Dry run by default. Usage (from be/):
    python scripts/copy_salary_docs_to_employee_folders.py           # dry run
    python scripts/copy_salary_docs_to_employee_folders.py --apply   # copy
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import file_layout  # noqa: E402
from db import get_session_factory  # noqa: E402
import models_db  # noqa: E402,F401 - register every model so relationships resolve
from models_db import SalaryPaymentDocDB  # noqa: E402


def copy_all(db, root: str, apply: bool) -> dict:
    counts = {"copied": 0, "would_copy": 0, "already_there": 0, "missing_pdf": 0, "no_file": 0}
    docs = db.query(SalaryPaymentDocDB).filter(SalaryPaymentDocDB.status == "generated").all()
    for d in docs:
        if not d.drive_file_id:
            counts["no_file"] += 1
            continue
        pdf_ref = file_layout.pdf_ref_for_salary_doc_ref(d.drive_file_id)
        try:
            src = file_layout.resolve_path(pdf_ref, root=root, must_exist=True)
        except (FileNotFoundError, ValueError):
            counts["missing_pdf"] += 1
            print(f"missing PDF: doc {d.id} ({pdf_ref})")
            continue
        copy_ref = file_layout.build_ref(
            "employee_salary_payment", year=d.payment_year, month=d.payment_month, filename=os.path.basename(pdf_ref),
            employee_id=d.employee_id, employee_name=d.employee_name or "employee", ext="pdf",
        )
        if file_layout.exists_file(copy_ref, root=root):
            counts["already_there"] += 1
        elif apply:
            with open(src, "rb") as fh:
                file_layout.save_file(fh.read(), copy_ref, root=root)
            counts["copied"] += 1
        else:
            counts["would_copy"] += 1
    return counts


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--apply", action="store_true", help="copy the files (default is a dry run)")
    args = p.parse_args()
    db = get_session_factory()()
    try:
        counts = copy_all(db, file_layout.get_files_root(), args.apply)
    finally:
        db.close()
    print(f"{'APPLIED' if args.apply else 'DRY RUN'}: {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
