"""
be/finance/stripe_rows.py
Ledger posting shared by the Stripe import and the receipt reversal (REV-S3). The caller commits.
"""
from typing import Optional

from sqlalchemy.orm import Session

from finance.models import LedgerTransactionDB, PaymentTypeDB, StripeRowDB, TransactionCategoryDB
from finance.repositories.ledger_repository import LedgerRepository

FEE_REVERSAL_SOURCE = "fee_reversal"
ACCOUNT_NUMBER = "STRIPE"


def is_stripe_account(account) -> bool:
    """The account that holds Stripe's money, found by its account number or its name."""
    return ((account.account_number or "").strip().upper() == ACCOUNT_NUMBER
            or (account.account_name or "").strip().lower() == "stripe")


def post_fee(db: Session, account_id: int, date: str, amount: float, currency: str, reference: str, description: str,
             created_by: Optional[str]) -> LedgerTransactionDB:
    """A Stripe fee as a bank-fee money-out on the Stripe account."""
    category = db.query(TransactionCategoryDB).filter(TransactionCategoryDB.name == "Bank Fees").first()
    payment_type = db.query(PaymentTypeDB).filter(PaymentTypeDB.code == "BANK_FEES").first()
    return LedgerRepository(db).create_transaction(account_id, {
        "date": date, "amount": amount, "direction": "out", "currency": currency,
        "category_id": category.id if category else None,
        "payment_type_id": payment_type.id if payment_type else None,
        "reference": reference[:100], "description": description[:255],
    }, created_by=created_by, commit=False)


def post_fee_back(db: Session, fee_tx: LedgerTransactionDB, date: str, amount: float,
                  created_by: Optional[str]) -> LedgerTransactionDB:
    return LedgerRepository(db).create_transaction(fee_tx.account_id, {
        "date": date, "amount": amount, "direction": "in", "currency": fee_tx.currency,
        "category_id": fee_tx.category_id, "payment_type_id": fee_tx.payment_type_id,
        "reference": f"REV-{fee_tx.reference}"[:100], "description": f"Fee returned: {fee_tx.description}"[:255],
        "source": FEE_REVERSAL_SOURCE,
    }, created_by=created_by, commit=False)


def return_fee(db: Session, receipt_tx_id: int, date: str, created_by: Optional[str]) -> None:
    """Give back the fee of an imported receipt that is reversed by hand."""
    row = db.query(StripeRowDB).filter(StripeRowDB.ledger_transaction_id == receipt_tx_id,
                                       StripeRowDB.kind == "payment").first()
    if not row:
        return
    row.refunded_amount = row.amount
    left = round(float(row.fee or 0.0) - float(row.fee_returned or 0.0), 2)
    fee_tx = db.get(LedgerTransactionDB, row.fee_ledger_transaction_id) if row.fee_ledger_transaction_id else None
    if fee_tx is not None and left > 0:
        post_fee_back(db, fee_tx, date, left, created_by)
        row.fee_returned = row.fee
