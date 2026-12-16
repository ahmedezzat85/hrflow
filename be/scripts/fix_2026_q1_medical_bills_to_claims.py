"""
be/scripts/fix_2026_q1_medical_bills_to_claims.py
One-off: four Jan-Mar 2026 medical insurance reimbursements were imported as paid Miscellaneous vendor bills. Medical claims
belong in HR claim payments (D-053). There is no app route that converts one into the other, so for each of the four:
  * create the Approved, paid insurance claim (and its request row, as the app does on submission)
  * keep the existing ledger row (same id, account, date, amount, direction, running balance) and relabel it from
    bill_payment to insurance_claim, payee = the employee, and link the claim to it
  * move the bill's paper voucher number to the claim
  * delete the vendor bill, its lines and its payment record
No ledger row is added or deleted and no money field changes.

The four bills, their ledger rows and vouchers are pinned below; anything that does not match aborts the whole run (so a
second run aborts too). The claim category is not on the bill, so it is given per bill and must already exist in
insurance_categories.

Run against production on 2026-12-16 (D-073). The run also checked each employee's name, removed here before commit.

Dry run by default: everything is done, checked and printed, then rolled back.

Usage (from be/):
    python scripts/fix_2026_q1_medical_bills_to_claims.py --category 571=NAME --category 584=NAME \
        --category 596=NAME --category 607=NAME            # dry run
    ... --apply                                            # commit
"""
import argparse
import os
import sys
from datetime import datetime

# Run from a file, or piped into `python -` from the app directory.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) if "__file__" in globals() else os.getcwd())

from sqlalchemy import func  # noqa: E402

from db import get_session_factory  # noqa: E402
import models_db  # noqa: E402 - register every model so relationships resolve
from finance.models import (  # noqa: E402
    BillDB,
    LedgerTransactionDB,
    PaymentDB,
)

ACTOR = "script:fix_2026_q1_medical_bills_to_claims"

# bill id: (bill number, date, amount, voucher, payment id, ledger row id, employee id)
ITEMS = {
    571: ("BILL-2026-0006", "2026-01-14", 2700.0, "260006", 669, 1504, 4),
    584: ("BILL-2026-0019", "2026-02-04", 2600.0, "260024", 686, 1538, 9),
    596: ("BILL-2026-0031", "2026-02-17", 825.0, "260036", 698, 1550, 4),
    607: ("BILL-2026-0042", "2026-03-30", 900.0, "260053", 714, 1579, 4),
}


def _same(a, b):
    return abs(float(a) - float(b)) < 0.005


def _ledger_snapshot(db):
    """Every ledger row's money fields and running balance: must be identical before and after."""
    t = LedgerTransactionDB
    return db.query(t.id, t.account_id, t.date, t.amount, t.direction, t.currency, t.running_balance).order_by(t.id).all()


def _require(condition, message):
    if not condition:
        raise SystemExit(f"ABORT: {message}")


def convert(db, categories):
    from finance.models import BillLineDB

    before = _ledger_snapshot(db)
    created = []
    for bill_id, (number, day, amount, voucher, payment_id, tx_id, emp_id) in ITEMS.items():
        bill = db.get(BillDB, bill_id)
        _require(bill is not None, f"bill {bill_id} not found")
        _require(
            bill.bill_number == number and bill.issue_date == day and _same(bill.total, amount)
            and bill.status == "paid" and bill.voucher_number == voucher and bill.currency == "EGP",
            f"bill {bill_id} is not the expected paid bill {number}",
        )
        lines = db.query(BillLineDB).filter(BillLineDB.bill_id == bill_id).all()
        _require(len(lines) == 1 and (lines[0].description or "").startswith("Medical insurance claim"), f"bill {bill_id} is not a medical claim line")

        payments = db.query(PaymentDB).filter(PaymentDB.related_bill_id == bill_id).all()
        _require(len(payments) == 1 and payments[0].id == payment_id, f"bill {bill_id} does not have exactly payment {payment_id}")
        payment = payments[0]
        _require(
            not payment.is_reversed and payment.ledger_transaction_id == tx_id and _same(payment.amount, amount)
            and payment.payment_date == day and not payment.voucher_number,
            f"payment {payment_id} does not match",
        )

        tx = db.get(LedgerTransactionDB, tx_id)
        _require(
            tx is not None and tx.source == "bill_payment" and tx.linked_bill_id == bill_id and tx.date == day
            and _same(tx.amount, amount) and tx.direction == "out" and tx.currency == "EGP",
            f"ledger row {tx_id} does not match",
        )
        _require(
            db.query(LedgerTransactionDB).filter(LedgerTransactionDB.linked_bill_id == bill_id).count() == 1,
            f"bill {bill_id} has other ledger rows",
        )

        employee = db.get(models_db.EmployeeDB, emp_id)
        _require(employee is not None, f"employee {emp_id} not found")

        Claim = models_db.InsuranceClaimDB
        _require(
            db.query(Claim).filter(Claim.employee_id == emp_id, Claim.date == day, Claim.amount == amount).count() == 0,
            f"a claim for employee {emp_id} on {day} of {amount} already exists",
        )
        _require(
            db.query(Claim).filter(Claim.payment_voucher_number == voucher).count() == 0,
            f"voucher {voucher} is already on a claim",
        )

        category = categories[bill_id]
        user = db.query(models_db.UserDB).filter(func.lower(models_db.UserDB.email) == (bill.created_by or "").lower()).first()
        _require(user is not None, f"no user for the creator of bill {bill_id}")

        claim = Claim(
            employee_id=emp_id,
            employee_name=employee.name,
            category=category,
            provider="",
            amount=amount,
            date=day,
            status="Approved",
            submitted_by=user.email,
            payment_status="paid",
            paid_at=datetime.strptime(day, "%Y-%m-%d"),
            paid_by_user_id=user.id,
            ledger_transaction_id=tx_id,
            payment_voucher_number=voucher,
        )
        db.add(claim)
        db.add(models_db.RequestDB(
            employee_id=emp_id,
            employee_name=employee.name,
            type="Medical Insurance",
            details=f"{category} claim - EGP {amount} (submitted by HR admin)",
            date=day,
            status="Approved",
            reviewed_by=user.email,
            reviewed_at=datetime.utcnow().strftime("%Y-%m-%d %H:%M"),
            submitted_by=user.email,
        ))
        db.flush()

        # The same labels a claim payment posted by the app carries (ClaimPaymentPosting.post_payment).
        tx.source = "insurance_claim"
        tx.linked_bill_id = None
        tx.payee_type = "employee"
        tx.payee_id = emp_id
        tx.payee_name = employee.name
        tx.counterparty = employee.name
        tx.reference = f"CLAIM-{claim.id}"
        tx.description = f"Insurance claim #{claim.id} ({category}) - {employee.name}"[:255]

        db.delete(payment)
        db.flush()
        for line in lines:
            db.delete(line)
        db.flush()
        db.expire(bill)
        db.delete(bill)
        db.flush()
        created.append((claim.id, bill_id, number, day, amount, voucher, tx_id, employee.name, category))

    _require(_ledger_snapshot(db) == before, "a ledger amount, date or running balance changed")
    return created


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    p = argparse.ArgumentParser()
    p.add_argument("--category", action="append", default=[], metavar="BILL_ID=NAME", help="claim category for each bill")
    p.add_argument("--apply", action="store_true", help="commit (default is a dry run that rolls back)")
    args = p.parse_args(argv)

    db = get_session_factory()()
    try:
        print(f"Database dialect: {db.get_bind().dialect.name}")
        known = {c.name for c in db.query(models_db.InsuranceCategoryDB).all()}
        categories = {}
        for pair in args.category:
            key, _, name = pair.partition("=")
            _require(key.isdigit() and int(key) in ITEMS, f"unknown bill id in --category {pair}")
            _require(name in known, f"insurance category '{name}' does not exist (existing: {sorted(known) or 'none'})")
            categories[int(key)] = name
        _require(set(categories) == set(ITEMS), f"give --category for every bill: {sorted(ITEMS)}")

        created = convert(db, categories)
        for claim_id, bill_id, number, day, amount, voucher, tx_id, name, category in created:
            print(f"{number} (bill {bill_id}) -> claim #{claim_id}: {day} {amount:.2f} {name} [{category}] "
                  f"voucher {voucher}, ledger row {tx_id}")

        if not args.apply:
            db.rollback()
            print("DRY RUN: rolled back. Re-run with --apply to commit.")
            return 0
        db.commit()
        print("COMMITTED.")
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()

    from repositories.sql.audit import SqlAuditRepository

    for claim_id, bill_id, number, day, amount, voucher, tx_id, name, category in created:
        try:
            SqlAuditRepository().log(
                "insurance_claim.converted_from_bill", ACTOR, "insurance_claim", claim_id,
                f"{number} (bill {bill_id}) removed; ledger #{tx_id} kept; voucher {voucher}",
            )
        except Exception as exc:
            print(f"Warning: the change is committed but the audit entry for claim {claim_id} failed: {type(exc).__name__}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
