"""
be/finance/subscription_naming.py
One naming rule for the vendor bill that a subscription charge produces when it is paid from an Overseas account
(Log charge, Already paid settlement, bulk import), so live and imported subscription bills read the same.

    SUB-<NAME>-<YYYY>-<MM>        e.g. SUB-GOOGLECLOUD-2026-01

<NAME> is the subscription name in capitals with spaces and punctuation removed. The subscription id is added
(SUB-GOOGLECLOUD-7-2026-01) only when another subscription already uses the same name that month, and a second
charge of the same subscription in the same month gets _2, _3 (DOC-ID-1, Part E). Bill numbers hold at most
50 characters, so a long name is cut (the year and month are never cut).
"""
from typing import Optional

from file_layout import upper_token

BILL_NUMBER_MAX = 50
MAX_TRIES = 50


def subscription_name_token(name: Optional[str]) -> str:
    return upper_token(name, "SUBSCRIPTION", max_length=30)


def subscription_bill_number(
    subscription_id: int, name: Optional[str], billing_date: Optional[str], with_id: bool = False, suffix: int = 1
) -> str:
    """The number for a billing date (YYYY-MM-DD). `with_id` adds the subscription id; `suffix` > 1 adds _<n>."""
    digits = "".join(ch for ch in str(billing_date or "") if ch.isdigit())
    stamp = f"-{digits[:4]}-{digits[4:6]}" if len(digits) >= 6 else ""
    ident = f"-{subscription_id}" if with_id else ""
    tail = f"{stamp}{'_' + str(suffix) if suffix > 1 else ''}"
    room = BILL_NUMBER_MAX - len("SUB-") - len(ident) - len(tail)
    token = subscription_name_token(name)[: max(room, 1)]
    return f"SUB-{token}{ident}{tail}"
