"""
be/finance/services/subscription_commissions.py
Commission on subscription payments (REV-S5): money received as a revenue receipt, with no invoice.

Rules:
- The receipt's salesperson is the one given, else the one remembered for the subscriber, else the HRFlow customer's.
  It is kept on the receipt, so a later change applies to later payments only.
- The rate is per salesperson and product, applied to the full amount on the payment date, and copied to the row.
- Nothing is earned before the start date, and nothing at all while none is set.
- No product or no rate never blocks the money: the payment waits, and is earned once both exist.
- A refund takes commission back in proportion. Unpaid commission is replaced; paid commission gets a negative row
  dated on the refund, deducted with that period's settlement.
The caller owns the commit.
"""
from datetime import datetime
from typing import List, Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session

from finance.models import (
    CommissionPolicyDB, CommissionRateDB, CustomerDB, LedgerTransactionDB, SalesCommissionDB, SalespersonDB,
    SubscriptionSaleDB,
)

ACCRUED, VOID = "accrued", "void"
REVERSAL_SOURCE = "revenue_receipt_reversal"  # RevenueService's


def _money(value) -> float:
    return round(float(value or 0.0), 2)


def subscriber_key(name: Optional[str]) -> str:
    return " ".join((name or "").split()).lower()[:255]


def start_date(db: Session) -> Optional[str]:
    policy = db.query(CommissionPolicyDB).first()
    return policy.start_date if policy else None


def remembered_salesperson(db: Session, name: str) -> Optional[int]:
    key = subscriber_key(name)
    if not key:
        return None
    sale = db.query(SubscriptionSaleDB).filter(SubscriptionSaleDB.subscriber_key == key).order_by(SubscriptionSaleDB.id.desc()).first()
    return sale.salesperson_id if sale else None


def record_sale(db: Session, tx: LedgerTransactionDB, salesperson_id: Optional[int] = None,
                name: Optional[str] = None, customer_id: Optional[int] = None) -> Optional[SubscriptionSaleDB]:
    customer = db.get(CustomerDB, customer_id) if customer_id else None
    name = (name or (customer.name if customer else "") or "").strip()[:255]
    salesperson_id = (salesperson_id or remembered_salesperson(db, name)
                      or (customer.salesperson_id if customer else None))
    if not salesperson_id:
        return None
    person = db.get(SalespersonDB, salesperson_id)
    if person is None or not person.is_active:
        return None
    sale = SubscriptionSaleDB(transaction_id=tx.id, salesperson_id=person.id, subscriber_key=subscriber_key(name),
                              subscriber_name=name or None, customer_id=customer_id)
    db.add(sale)
    db.flush()
    accrue(db, sale)
    return sale


def refunded(db: Session, tx_id: int) -> float:
    rows = db.query(LedgerTransactionDB.amount).filter(
        LedgerTransactionDB.source == REVERSAL_SOURCE,
        or_(LedgerTransactionDB.reference == f"REV-{tx_id}", LedgerTransactionDB.reference.like(f"REV-{tx_id}-P%"))).all()
    return _money(sum(float(r[0] or 0.0) for r in rows))


def _earned_rows(db: Session, tx_id: int) -> List[SalesCommissionDB]:
    return db.query(SalesCommissionDB).filter(
        SalesCommissionDB.receipt_transaction_id == tx_id, SalesCommissionDB.status == ACCRUED,
        SalesCommissionDB.base_amount > 0).all()


def rate_for(db: Session, salesperson_id: int, product_id: Optional[int]) -> Optional[float]:
    if not product_id:
        return None
    row = db.query(CommissionRateDB).filter(CommissionRateDB.salesperson_id == salesperson_id,
                                            CommissionRateDB.product_id == product_id).first()
    return float(row.rate) if row else None


def _row(sale: SubscriptionSaleDB, tx: LedgerTransactionDB, base: float, rate: float, earned_date: str) -> SalesCommissionDB:
    return SalesCommissionDB(
        salesperson_id=sale.salesperson_id, customer_id=sale.customer_id, subscriber_name=sale.subscriber_name,
        receipt_transaction_id=tx.id, product_id=tx.product_id, currency=tx.currency, base_amount=base, rate=rate,
        amount=_money(base * rate / 100.0), earned_date=earned_date[:10], status=ACCRUED)


def accrue(db: Session, sale: SubscriptionSaleDB) -> Optional[SalesCommissionDB]:
    """The commission of one payment, when it is due one and has none yet."""
    tx = db.get(LedgerTransactionDB, sale.transaction_id)
    begin = start_date(db)
    if tx is None or not begin or tx.date < begin or _earned_rows(db, tx.id):
        return None
    rate = rate_for(db, sale.salesperson_id, tx.product_id)
    base = _money(float(tx.amount) - refunded(db, tx.id))
    if rate is None or rate <= 0 or base <= 0:
        return None
    row = _row(sale, tx, base, rate, tx.date)
    db.add(row)
    db.flush()
    return row


def accrue_waiting(db: Session, transaction_id: Optional[int] = None) -> int:
    """After a start date, rate or product is set: earn what was waiting for it."""
    begin = start_date(db)
    if not begin:
        return 0
    q = db.query(SubscriptionSaleDB)
    if transaction_id:
        q = q.filter(SubscriptionSaleDB.transaction_id == transaction_id)
    return sum(1 for sale in q.all() if accrue(db, sale))


def take_back(db: Session, tx_id: int, amount: float, date: str) -> None:
    """A refund or reversal of `amount` was just posted for this receipt."""
    sale = db.query(SubscriptionSaleDB).filter(SubscriptionSaleDB.transaction_id == tx_id).first()
    if sale is None:
        return
    db.flush()
    tx = db.get(LedgerTransactionDB, tx_id)
    left = _money(float(tx.amount) - refunded(db, tx_id))
    for row in _earned_rows(db, tx_id):
        if row.settlement_id is None:
            row.status, row.voided_at = VOID, datetime.utcnow()
            row.void_reason = "Refunded" if left <= 0 else "Partly refunded"
            if left > 0:
                db.add(_row(sale, tx, left, float(row.rate), row.earned_date))
        else:
            db.add(_row(sale, tx, -_money(amount), float(row.rate), date))


def waiting(db: Session) -> List[dict]:
    """Payments with a salesperson that have earned nothing yet, and why."""
    begin = start_date(db)
    people = {p.id: p.name for p in db.query(SalespersonDB).all()}
    out = []
    for sale in db.query(SubscriptionSaleDB).order_by(SubscriptionSaleDB.id.desc()).all():
        tx = db.get(LedgerTransactionDB, sale.transaction_id)
        if tx is None or (begin and tx.date < begin) or _earned_rows(db, tx.id):
            continue
        net = _money(float(tx.amount) - refunded(db, tx.id))
        if net <= 0:
            continue
        if not begin:
            reason = "no_start_date"
        elif not tx.product_id:
            reason = "no_product"
        elif not rate_for(db, sale.salesperson_id, tx.product_id):
            reason = "no_rate"
        else:
            continue
        out.append({"transaction_id": tx.id, "salesperson_id": sale.salesperson_id,
                    "salesperson_name": people.get(sale.salesperson_id, ""), "subscriber_name": sale.subscriber_name,
                    "product_id": tx.product_id, "date": tx.date, "currency": tx.currency, "amount": net, "reason": reason})
    return out
