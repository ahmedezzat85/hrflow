"""
be/finance/repositories/subscriptions_repository.py
SQLAlchemy-backed repository for Subscriptions, Charges, and Finance Attachments.
"""
from typing import List, Optional
from datetime import datetime
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import desc

from finance.models import (
    SubscriptionDB,
    SubscriptionChargeDB,
    FinanceAttachmentDB,
    VendorDB,
    FinanceBankAccountDB,
    LedgerTransactionDB,
    TransactionCategoryDB,
    PaymentTypeDB,
)
from finance.repositories.ledger_repository import LedgerRepository
from finance.schemas import (
    SubscriptionCreate,
    SubscriptionUpdate,
    SubscriptionChargeCreate,
)


class SubscriptionsRepository:
    def __init__(self, db: Session):
        self.db = db
        self.ledger_repo = LedgerRepository(db)

    def get_by_id(self, subscription_id: int) -> Optional[SubscriptionDB]:
        return (
            self.db.query(SubscriptionDB)
            .options(
                joinedload(SubscriptionDB.vendor),
                joinedload(SubscriptionDB.charges).joinedload(SubscriptionChargeDB.attachments),
            )
            .filter(SubscriptionDB.id == subscription_id)
            .first()
        )

    def list_subscriptions(
        self,
        is_active: Optional[bool] = None,
        vendor_id: Optional[int] = None,
    ) -> List[SubscriptionDB]:
        query = (
            self.db.query(SubscriptionDB)
            .options(
                joinedload(SubscriptionDB.vendor),
                joinedload(SubscriptionDB.charges),
            )
        )
        if is_active is not None:
            query = query.filter(SubscriptionDB.is_active == is_active)
        if vendor_id is not None:
            query = query.filter(SubscriptionDB.vendor_id == vendor_id)

        return query.order_by(SubscriptionDB.next_renewal_date.asc(), SubscriptionDB.name.asc()).all()

    def create_subscription(self, data: SubscriptionCreate) -> SubscriptionDB:
        # Calculate monthly equivalent amount
        amount = float(data.amount)
        cycle = (data.billing_cycle or "monthly").lower()
        if cycle == "yearly":
            monthly_equiv = round(amount / 12.0, 2)
        elif cycle == "quarterly":
            monthly_equiv = round(amount / 3.0, 2)
        else:
            monthly_equiv = round(amount, 2)

        sub = SubscriptionDB(
            vendor_id=data.vendor_id,
            name=data.name.strip(),
            amount=data.amount,
            currency=data.currency.upper(),
            billing_cycle=data.billing_cycle,
            next_renewal_date=data.next_renewal_date,
            contract_start_date=data.contract_start_date,
            contract_end_date=data.contract_end_date,
            notice_period_days=data.notice_period_days if data.notice_period_days is not None else 30,
            owner=data.owner.strip() if data.owner else None,
            department=data.department.strip() if data.department else None,
            payment_method=data.payment_method or "card",
            payment_account_id=data.payment_account_id,
            seats_count=data.seats_count,
            monthly_equivalent_amount=monthly_equiv,
            auto_generate_bill=data.auto_generate_bill,
            is_active=data.is_active,
            billing_email=(data.billing_email or "").strip() or None,
            proof_source=data.proof_source or "none",
            proof_expected=bool(data.proof_expected),
            created_at=datetime.utcnow(),
        )
        self.db.add(sub)
        self.db.commit()
        self.db.refresh(sub)
        return self.get_by_id(sub.id)

    def update_subscription(
        self, subscription_id: int, data: SubscriptionUpdate
    ) -> Optional[SubscriptionDB]:
        sub = self.db.query(SubscriptionDB).filter(SubscriptionDB.id == subscription_id).first()
        if not sub:
            return None

        update_dict = data.dict(exclude_unset=True)
        for key, val in update_dict.items():
            if key == "name" and val:
                val = val.strip()
            elif key == "currency" and val:
                val = val.upper()
            elif key == "owner" and val:
                val = val.strip()
            elif key == "department" and val:
                val = val.strip()
            setattr(sub, key, val)

        # Recalculate monthly equivalent if amount or billing_cycle updated
        amount = float(sub.amount or 0.0)
        cycle = (sub.billing_cycle or "monthly").lower()
        if cycle == "yearly":
            sub.monthly_equivalent_amount = round(amount / 12.0, 2)
        elif cycle == "quarterly":
            sub.monthly_equivalent_amount = round(amount / 3.0, 2)
        else:
            sub.monthly_equivalent_amount = round(amount, 2)

        self.db.commit()
        return self.get_by_id(subscription_id)

    def get_charge_by_id(self, charge_id: int) -> Optional[SubscriptionChargeDB]:
        return (
            self.db.query(SubscriptionChargeDB)
            .options(
                joinedload(SubscriptionChargeDB.subscription).joinedload(SubscriptionDB.vendor),
                joinedload(SubscriptionChargeDB.attachments),
                joinedload(SubscriptionChargeDB.linked_transaction),
                joinedload(SubscriptionChargeDB.linked_bill),
            )
            .filter(SubscriptionChargeDB.id == charge_id)
            .first()
        )

    def list_charges(
        self, subscription_id: Optional[int] = None
    ) -> List[SubscriptionChargeDB]:
        query = (
            self.db.query(SubscriptionChargeDB)
            .options(
                joinedload(SubscriptionChargeDB.subscription).joinedload(SubscriptionDB.vendor),
                joinedload(SubscriptionChargeDB.attachments),
                joinedload(SubscriptionChargeDB.linked_transaction),
                joinedload(SubscriptionChargeDB.linked_bill),
            )
        )
        if subscription_id is not None:
            query = query.filter(SubscriptionChargeDB.subscription_id == subscription_id)

        return query.order_by(desc(SubscriptionChargeDB.billing_date), desc(SubscriptionChargeDB.id)).all()

    def create_charge(
        self,
        data: SubscriptionChargeCreate,
        created_by: Optional[str] = None,
        paid_bill_id: Optional[int] = None,
        paid_tx_id: Optional[int] = None,
        expected: Optional[SubscriptionChargeDB] = None,
        match_expected: bool = True,
    ) -> SubscriptionChargeDB:
        """`paid_bill_id` / `paid_tx_id`: the bill and its payment, when the caller already recorded them; nothing more is
        created then. `expected`: the expected charge this one settles (it keeps its own billing date, so the cycle is not
        generated again); without it the one of the same date is used, unless `match_expected` is False."""
        from finance.models import BillDB, BillLineDB

        sub = self.db.query(SubscriptionDB).filter(SubscriptionDB.id == data.subscription_id).first()
        if not sub:
            raise ValueError(f"Subscription with ID {data.subscription_id} not found")

        # Calculate variance against subscription base rate
        base_rate = float(sub.amount or 0.0)
        charged_amount = float(data.amount)
        variance_amount = round(charged_amount - base_rate, 2)

        linked_bill_id = paid_bill_id
        # An explicit yes or no wins; the subscription's own setting applies only when nothing was said
        wants_bill = data.create_bill if data.create_bill is not None else bool(sub.auto_generate_bill)
        if wants_bill and paid_bill_id is None and paid_tx_id is None:
            # Overseas-paid: a SUB- number (outside the local book); otherwise the next company bill ID
            from finance import bill_ids
            from finance.repositories.bills_repository import BillsRepository
            from finance.services import subscription_docs
            if subscription_docs.is_overseas_account(self.db, data.bank_account_id or sub.payment_account_id):
                bill_num = subscription_docs.free_subscription_bill_number(self.db, sub.id, sub.name, data.billing_date)
            else:
                year = bill_ids.issue_year(data.billing_date) or datetime.utcnow().year
                bill_num = bill_ids.format_bill_id(year, BillsRepository(self.db).max_bill_seq(year) + 1)
            bill = BillDB(
                vendor_id=sub.vendor_id,
                bill_number=bill_num,
                imported_category="SaaS / Software",
                issue_date=data.billing_date,
                due_date=data.billing_date,
                status="approved",
                approval_status="auto",
                approved_by="system",
                approved_at=datetime.utcnow(),
                currency=data.currency.upper(),
                tax_status=BillsRepository(self.db).vendor_tax_default(sub.vendor_id),
                subtotal=charged_amount,
                tax_amount=0.0,
                total=charged_amount,
                department=sub.department or "Operations",
                capture_source="recurring_match",
                extraction_confidence=1.0,
                is_reviewed=True,
                notes=f"Recurring charge for subscription: {sub.name}",
                created_at=datetime.utcnow(),
                created_by=created_by or "system",
            )
            if not bill_num.upper().startswith("SUB-"):  # a Local-paid subscription bill follows the normal bill rules (D-063)
                from finance import vouchers
                bill.voucher_number = vouchers.next_voucher_number(self.db)
            self.db.add(bill)
            self.db.flush()
            line = BillLineDB(
                bill_id=bill.id,
                description=f"Subscription: {sub.name}",
                quantity=1,
                unit_price=charged_amount,
                line_total=charged_amount,
            )
            self.db.add(line)
            linked_bill_id = bill.id

        linked_tx_id = paid_tx_id
        if data.bank_account_id and paid_tx_id is None:
            bank = self.db.query(FinanceBankAccountDB).filter(FinanceBankAccountDB.id == data.bank_account_id).first()
            if not bank:
                raise ValueError(f"Bank account with ID {data.bank_account_id} not found")

            # Lookup or fallback category & payment type
            cat = (
                self.db.query(TransactionCategoryDB)
                .filter(TransactionCategoryDB.name.ilike("%subscription%"))
                .first()
            )
            if not cat:
                cat = (
                    self.db.query(TransactionCategoryDB)
                    .filter(TransactionCategoryDB.kind == "cost")
                    .first()
                )

            ptype = (
                self.db.query(PaymentTypeDB)
                .filter(PaymentTypeDB.code.in_(["DEBIT_CARD", "OTHER", "CASH"]))
                .first()
            )

            tx = LedgerTransactionDB(
                account_id=bank.id,
                date=data.billing_date,
                amount=data.amount,
                currency=data.currency,
                direction="out",
                category_id=cat.id if cat else None,
                payment_type_id=ptype.id if ptype else None,
                reference=data.note or f"Sub: {sub.name}",
                description=f"Subscription charge: {sub.name}",
                fx_rate=None,
                source="subscription_charge",
                running_balance=0.0,
                created_at=datetime.utcnow(),
                created_by=created_by,
            )
            self.db.add(tx)
            self.db.flush()
            linked_tx_id = tx.id
            self.db.commit()
            self.ledger_repo.recalculate_account_running_balances(bank.id)

        if expected is None and match_expected:
            expected = self.find_expected(data.subscription_id, data.billing_date)
        if expected is not None:
            charge = expected
            charge.amount = data.amount
            charge.currency = data.currency.upper()
            charge.linked_transaction_id = linked_tx_id
            charge.linked_bill_id = linked_bill_id
            charge.variance_amount = variance_amount
            charge.variance_reason = data.variance_reason if variance_amount != 0.0 else None
            charge.note = data.note or ""
            charge.created_by = created_by
            charge.status = "settled"
            charge.settled_at = datetime.utcnow()
        else:
            charge = SubscriptionChargeDB(
                subscription_id=data.subscription_id,
                billing_date=data.billing_date,
                amount=data.amount,
                currency=data.currency.upper(),
                linked_transaction_id=linked_tx_id,
                linked_bill_id=linked_bill_id,
                variance_amount=variance_amount,
                variance_reason=data.variance_reason if variance_amount != 0.0 else None,
                note=data.note or "",
                created_at=datetime.utcnow(),
                created_by=created_by,
                status="settled",
                settled_at=datetime.utcnow(),
                proof_status="pending" if sub.proof_expected else "unavailable",
            )
            self.db.add(charge)
        self.db.commit()
        self.db.refresh(charge)
        return self.get_charge_by_id(charge.id)

    def add_attachment(
        self,
        subscription_charge_id: int,
        file_name: str,
        file_size: int,
        mime_type: str,
        storage_ref: str,
        uploaded_by: Optional[str] = None,
    ) -> FinanceAttachmentDB:
        att = FinanceAttachmentDB(
            subscription_charge_id=subscription_charge_id,
            statement_import_id=None,
            ledger_transaction_id=None,
            file_name=file_name,
            file_size=file_size,
            mime_type=mime_type,
            storage_ref=storage_ref,
            uploaded_at=datetime.utcnow(),
            uploaded_by=uploaded_by,
        )
        self.db.add(att)
        self.db.commit()
        self.db.refresh(att)
        return att

    def get_attachment_by_id(self, attachment_id: int) -> Optional[FinanceAttachmentDB]:
        return (
            self.db.query(FinanceAttachmentDB)
            .filter(FinanceAttachmentDB.id == attachment_id)
            .first()
        )

    # ------------------------------------------------------------------
    # Subscriptions v2 (X5, D-031)
    # ------------------------------------------------------------------
    def charge_exists(self, subscription_id: int, billing_date: str) -> bool:
        return (
            self.db.query(SubscriptionChargeDB.id)
            .filter(SubscriptionChargeDB.subscription_id == subscription_id, SubscriptionChargeDB.billing_date == billing_date)
            .first()
            is not None
        )

    def add_expected_charge(self, sub: SubscriptionDB, billing_date: str) -> bool:
        """Insert one expected charge; returns False when another request created it first (unique index)."""
        from sqlalchemy.exc import IntegrityError
        charge = SubscriptionChargeDB(
            subscription_id=sub.id,
            billing_date=billing_date,
            amount=float(sub.amount),
            expected_amount=float(sub.amount),
            currency=(sub.currency or "USD").upper(),
            variance_amount=0.0,
            note="",
            status="expected",
            proof_status="pending" if sub.proof_expected else "unavailable",
            proof_note=None if sub.proof_expected else "No proof expected for this subscription",
            created_at=datetime.utcnow(),
            created_by="system",
        )
        self.db.add(charge)
        try:
            self.db.commit()
            return True
        except IntegrityError:
            self.db.rollback()
            return False

    def find_expected(self, subscription_id: int, billing_date: str) -> Optional[SubscriptionChargeDB]:
        return (
            self.db.query(SubscriptionChargeDB)
            .filter(
                SubscriptionChargeDB.subscription_id == subscription_id,
                SubscriptionChargeDB.billing_date == billing_date,
                SubscriptionChargeDB.status == "expected",
            )
            .first()
        )

    def recent_cycle_dates(self, subscription_id: int, up_to: str, limit: int = 4) -> List[str]:
        """Billing dates of the last generated charges (they carry an expected amount; a charge logged by hand does not)."""
        rows = (
            self.db.query(SubscriptionChargeDB.billing_date)
            .filter(
                SubscriptionChargeDB.subscription_id == subscription_id,
                SubscriptionChargeDB.expected_amount.isnot(None),
                SubscriptionChargeDB.billing_date <= up_to,
            )
            .order_by(desc(SubscriptionChargeDB.billing_date))
            .limit(limit)
            .all()
        )
        return [r[0] for r in rows]

    def list_charges_filtered(
        self,
        subscription_id: Optional[int] = None,
        status: Optional[str] = None,
        proof_status: Optional[str] = None,
        proofs_missing: bool = False,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
    ) -> List[SubscriptionChargeDB]:
        q = (
            self.db.query(SubscriptionChargeDB)
            .join(SubscriptionDB, SubscriptionChargeDB.subscription_id == SubscriptionDB.id)
            .options(
                joinedload(SubscriptionChargeDB.subscription).joinedload(SubscriptionDB.vendor),
                joinedload(SubscriptionChargeDB.attachments),
            )
        )
        if subscription_id is not None:
            q = q.filter(SubscriptionChargeDB.subscription_id == subscription_id)
        if status:
            q = q.filter(SubscriptionChargeDB.status == status)
        if proof_status:
            q = q.filter(SubscriptionChargeDB.proof_status == proof_status)
        if proofs_missing:
            q = q.filter(
                SubscriptionChargeDB.proof_status == "pending",
                SubscriptionChargeDB.status.in_(["expected", "settled"]),
                SubscriptionDB.proof_expected == True,  # noqa: E712
            )
        if date_from:
            q = q.filter(SubscriptionChargeDB.billing_date >= date_from)
        if date_to:
            q = q.filter(SubscriptionChargeDB.billing_date <= date_to)
        return q.order_by(desc(SubscriptionChargeDB.billing_date), desc(SubscriptionChargeDB.id)).all()

