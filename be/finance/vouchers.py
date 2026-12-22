"""
be/finance/vouchers.py
Voucher numbers (DOC-ID-1 slice 3, D-063): the paper-trail number of one approval decision.

Format YYNNNN (two-digit year, four-digit sequence, `260001`); one global sequence that restarts every January. The number
is stored as text on the approved record. It is taken in the same transaction as the approval, by one atomic UPDATE of the
year's counter row, so two approvals can never take the same number (a partial unique index on each table backs it up).
A number is never reused: a rejected decision takes none, a void record keeps its number.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session


def format_voucher(year: int, seq: int) -> str:
    return f"{year % 100:02d}{seq:04d}"


def display(number) -> str:
    """The number as people see it (D-075): the sequence alone, without year, leading zeros or `V` (`260063` -> `63`)."""
    text_ = str(number or "").strip().removeprefix("V")
    if text_.isdigit() and len(text_) > 2:
        return str(int(text_[2:]))
    return text_


def _bump(db: Session, year: int) -> Optional[int]:
    res = db.execute(text("UPDATE finance_voucher_counters SET last_seq = last_seq + 1 WHERE year = :y"), {"y": year})
    if res.rowcount == 0:
        return None
    return db.execute(text("SELECT last_seq FROM finance_voucher_counters WHERE year = :y"), {"y": year}).scalar()


def next_voucher_number(db: Session, when: Optional[datetime] = None) -> str:
    """Takes the next number of the approval year. The caller commits, with the approval; a rollback gives the number back."""
    year = (when or datetime.utcnow()).year
    seq = _bump(db, year)
    if seq is None:  # first approval of the year
        try:
            with db.begin_nested():
                db.execute(text("INSERT INTO finance_voucher_counters (year, last_seq) VALUES (:y, 0)"), {"y": year})
        except IntegrityError:
            pass  # another transaction created the row first
        seq = _bump(db, year)
    return format_voucher(year, int(seq))


def assign_voucher(db: Session, record, attr: str = "voucher_number", when: Optional[datetime] = None) -> Optional[str]:
    """Gives `record` a voucher number unless it already has one (a re-approval keeps the original paper number)."""
    current = getattr(record, attr, None)
    if current:
        return current
    number = next_voucher_number(db, when)
    setattr(record, attr, number)
    return number


def is_exempt_number(bill_number) -> bool:
    """Subscription charges paid from an Overseas account are outside the local book: no voucher (they carry a SUB- number)."""
    return str(bill_number or "").upper().startswith("SUB-")


def is_exempt_bill(bill) -> bool:
    return is_exempt_number(getattr(bill, "bill_number", None))
