"""
be/finance/services/subscription_docs.py
Documents and numbers of subscription charges (DOC-ID-1, Part E).

- A subscription charge paid from an Overseas account is outside the local book: its bill carries a SUB-... number
  (finance.subscription_naming) instead of the company's BILL-YYYY-nnnn. A subscription paid from a Local account
  follows the normal bill rules.
- A charge's document (proof, invoice) is stored once, in the subscription's folder; the bill shows that file.
"""
from typing import Optional

from sqlalchemy.orm import Session

import file_layout
from finance import books
from finance.models import BillDB, FinanceAttachmentDB, SubscriptionChargeDB
from finance.services.attachment_refs import ref_taken_by_other
from finance.subscription_naming import MAX_TRIES, subscription_bill_number


def is_overseas_account(db: Session, account_id: Optional[int]) -> bool:
    if not account_id:
        return False
    return books.resolve(db, None).book_of(account_id) == books.OVERSEAS


def free_subscription_bill_number(db: Session, subscription_id: int, name: str, billing_date: str) -> str:
    """The SUB- number for a charge that no bill uses yet: the plain number, the subscription id added when another
    subscription (or any other bill) holds the plain name, and _2, _3 for a further charge in the same month."""

    def holder(number: str):
        bill = db.query(BillDB.id).filter(BillDB.bill_number == number).first()
        if bill is None:
            return False, None
        charge = (
            db.query(SubscriptionChargeDB.subscription_id)
            .filter(SubscriptionChargeDB.linked_bill_id == bill[0])
            .first()
        )
        return True, (charge[0] if charge else None)

    for n in range(1, MAX_TRIES + 1):
        plain = subscription_bill_number(subscription_id, name, billing_date, suffix=n)
        taken, owner = holder(plain)
        if not taken:
            return plain
        if owner != subscription_id:
            with_id = subscription_bill_number(subscription_id, name, billing_date, with_id=True, suffix=n)
            if not holder(with_id)[0]:
                return with_id
    raise ValueError(f"No free subscription bill number for subscription {subscription_id} on {billing_date}")


def folder_slug(db: Session, subscription) -> str:
    """The folder name part of a subscription, frozen: taken from the subscription's earliest stored document, so a
    rename of the subscription does not start a second folder. A subscription with no files uses its current name."""
    prefix = f"{subscription.id}-"
    rows = (
        db.query(FinanceAttachmentDB.storage_ref)
        .join(SubscriptionChargeDB, SubscriptionChargeDB.id == FinanceAttachmentDB.subscription_charge_id)
        .filter(SubscriptionChargeDB.subscription_id == subscription.id)
        .order_by(FinanceAttachmentDB.id.asc())
        .limit(50)
        .all()
    )
    for (ref,) in rows:
        parts = str(ref or "").replace("\\", "/").split("/")
        if "subscriptions" in parts:
            i = parts.index("subscriptions")
            if i + 2 < len(parts) and parts[i + 1].startswith(prefix):
                return parts[i + 1][len(prefix):]
    return file_layout.slugify(subscription.name, max_length=25)


def proof_ref(db: Session, subscription, billing_date: str, att_id: int, ext: str) -> str:
    """Where a charge's document goes: finance/<yyyy>/subscriptions/<id>-<slug>/SUB-<NAME>-<MM>-<MON>-<YYYY>.<ext>.
    A name already used by another document (a second file for the same charge) gets _2, _3."""
    ref = file_layout.build_ref(
        "subscription_proof",
        date=billing_date,
        subscription_id=subscription.id,
        slug=folder_slug(db, subscription),
        name=subscription.name,
        att_id=att_id,
        ext=ext,
    )
    return file_layout.dedupe_ref(ref, ref_taken_by_other(db, att_id))
