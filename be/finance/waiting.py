"""
be/finance/waiting.py
SIGN-6e: what waits for one person in Finance and Payroll, for the home page cards (routers/home.py).

Each count uses the same rule as the button that acts on the item, so a person only sees work they may do:
- bills_to_approve: bills pending approval, for finance.bill.approve; a person's own bill is left out unless they are
  a Super Admin (BillsService.approve_bill, segregation of duties).
- payment_details_to_verify: active vendor payment details not yet verified, for finance.vendor_payment.verify
  (routers/vendors.py verify).
- payroll_runs_to_approve: submitted payroll runs, for finance.payroll.approve. A run the person prepared is left out
  while maker-checker is on, unless they may approve their own run (routers/payroll.py and PayrollService.approve_run).
"""
import os

from sqlalchemy import func
from sqlalchemy.orm import Session

from finance import bill_status as bs
from finance.models import BillDB, PayrollRunDB, VendorPaymentInstructionDB


def bills_to_approve(db: Session, email: str, is_super_admin: bool) -> int:
    query = db.query(func.count(BillDB.id)).filter(BillDB.status == bs.PENDING_APPROVAL)
    if not is_super_admin:
        query = query.filter(func.lower(func.trim(func.coalesce(BillDB.created_by, ""))) != email.strip().lower())
    return int(query.scalar() or 0)


def payment_details_to_verify(db: Session) -> int:
    return int(
        db.query(func.count(VendorPaymentInstructionDB.id))
        .filter(VendorPaymentInstructionDB.verification_status == "unverified")
        .filter(VendorPaymentInstructionDB.is_active.is_(True))
        .scalar()
        or 0
    )


def payroll_runs_to_approve(db: Session, email: str, permissions, is_super_admin: bool) -> int:
    query = db.query(func.count(PayrollRunDB.id)).filter(PayrollRunDB.status == "submitted")
    enforce_mc = os.getenv("ENFORCE_MAKER_CHECKER", "true").lower() == "true"
    may_self_approve = is_super_admin or {"finance.payroll.prepare", "finance.payroll.approve"} <= set(permissions)
    if enforce_mc and not may_self_approve:
        maker = func.lower(func.trim(func.coalesce(func.nullif(PayrollRunDB.submitted_by, ""), PayrollRunDB.created_by, "")))
        query = query.filter(maker != email.strip().lower())
    return int(query.scalar() or 0)
