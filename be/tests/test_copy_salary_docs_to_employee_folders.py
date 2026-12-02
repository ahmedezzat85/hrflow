"""
be/tests/test_copy_salary_docs_to_employee_folders.py
The backfill copies already-generated salary PDFs to the employee folders without overwriting or touching the main files.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

from copy_salary_docs_to_employee_folders import copy_all  # noqa: E402
from db import get_db_context  # noqa: E402
from models_db import EmployeeDB, SalaryPaymentDocDB  # noqa: E402


@pytest.fixture
def db_session(app_client):
    with get_db_context() as session:
        yield session


def _doc(db, emp, n, ref, status="generated"):
    d = SalaryPaymentDocDB(
        employee_id=emp.id, employee_name="Sarah Connor", invoice_number=f"INV-{n}", payment_year=2026, payment_month=n,
        document_name="x", drive_file_id=ref, status=status,
    )
    db.add(d)
    return d


def test_backfill(db_session, tmp_path):
    emp = EmployeeDB(name="Sarah Connor", email="sarah.copy@test.local")
    db_session.add(emp)
    db_session.flush()
    base = tmp_path / "hr/salary-payment-docs/2026/2026-01"
    (base / "drafts").mkdir(parents=True)
    (base / "Invoice_A_260101.pdf").write_bytes(b"A")
    (base / "Invoice_B_260201.pdf").write_bytes(b"B")
    _doc(db_session, emp, 1, "hr/salary-payment-docs/2026/2026-01/drafts/Invoice_A_260101.docx")
    _doc(db_session, emp, 2, "hr/salary-payment-docs/2026/2026-01/drafts/Invoice_B_260201.docx")
    _doc(db_session, emp, 3, "hr/salary-payment-docs/2026/2026-03/drafts/Invoice_C_260301.docx")  # PDF missing
    _doc(db_session, emp, 4, "hr/salary-payment-docs/2026/2026-01/drafts/Invoice_A_260101.docx", status="failed")
    db_session.commit()
    folder = tmp_path / f"hr/employees/{emp.id}-sarah-connor/salary-payments/2026"
    # an existing copy is never overwritten
    folder.mkdir(parents=True)
    (folder / "Invoice_B_260201.pdf").write_bytes(b"keep")

    dry = copy_all(db_session, str(tmp_path), apply=False)
    assert dry == {"copied": 0, "would_copy": 1, "already_there": 1, "missing_pdf": 1, "no_file": 0}
    assert not (folder / "Invoice_A_260101.pdf").exists()

    done = copy_all(db_session, str(tmp_path), apply=True)
    assert done["copied"] == 1
    assert (folder / "Invoice_A_260101.pdf").read_bytes() == b"A"
    assert (folder / "Invoice_B_260201.pdf").read_bytes() == b"keep"
    assert (base / "Invoice_A_260101.pdf").read_bytes() == b"A"
