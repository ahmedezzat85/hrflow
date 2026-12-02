"""
be/finance/bill_ids.py
The company's own bill ID (DOC-ID-1, D-062): BILL-<YYYY>-<nnnn>.

The year is the issue-date year and is frozen once the ID is assigned; only the trailing number may be chosen by the
user (default: the highest number of that year plus one). The vendor's own invoice number is a separate field
(`vendor_reference`). A subscription charge's bill keeps its own SUB-... number (subscription_naming.py).
"""
import re
from typing import Optional, Tuple

BILL_ID_PREFIX = "BILL"
_BILL_ID_RE = re.compile(r"^BILL-(\d{4})-(\d{1,6})$")
MIN_DIGITS = 4


def format_bill_id(year: int, seq: int) -> str:
    return f"{BILL_ID_PREFIX}-{int(year):04d}-{int(seq):0{MIN_DIGITS}d}"


def parse_bill_id(value: Optional[str]) -> Optional[Tuple[int, int]]:
    """(year, sequence) of a well-formed bill ID, else None."""
    m = _BILL_ID_RE.match((value or "").strip().upper())
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


def normalize_bill_id(value: str, year: int) -> str:
    """The user's bill ID with the trailing number padded to four digits. Raises ValueError with a message the
    API returns when it is not BILL-<year>-<number> for the expected year."""
    parsed = parse_bill_id(value)
    if parsed is None:
        raise ValueError(f"Bill ID must look like BILL-{int(year):04d}-0001")
    got_year, seq = parsed
    if got_year != int(year):
        raise ValueError(f"The year of a bill ID is fixed: it must start with BILL-{int(year):04d}-")
    if seq < 1:
        raise ValueError("The bill ID number must be 1 or higher")
    return format_bill_id(got_year, seq)


def issue_year(issue_date: Optional[str]) -> Optional[int]:
    m = re.match(r"^(\d{4})-\d{2}-\d{2}", (issue_date or "").strip())
    return int(m.group(1)) if m else None
