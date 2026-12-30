"""
be/finance/services/subscriptions_service.py
Business logic for Subscriptions, Variable/Recurring Charges, and Private Finance Attachments.
"""
import os
import uuid
import calendar
from datetime import datetime, date, timedelta
from typing import List, Optional
from fastapi import HTTPException, status, UploadFile

from finance.repositories.subscriptions_repository import SubscriptionsRepository
from finance.storage_paths import ensure_dir, resolve_uploads_dir
from finance.schemas import (
    SubscriptionCreate,
    SubscriptionUpdate,
    SubscriptionResponse,
    SubscriptionChargeCreate,
    SubscriptionChargeResponse,
    SubscriptionChargeSettle,
    SubscriptionNextSettle,
    SubscriptionChargeSkip,
    SubscriptionChargeProof,
    GenerateChargesResult,
    FinanceAttachmentResponse,
)
from finance import books
from finance.models import SubscriptionDB, SubscriptionChargeDB, FinanceAttachmentDB

CYCLE_MONTHS = {"monthly": 1, "quarterly": 3, "yearly": 12}
PROOF_SOURCES = {"email_inbox", "vendor_portal", "bank_only", "none"}
PROOF_STATUSES = {"attached", "pending", "unavailable"}
MAX_GENERATED_PER_SUBSCRIPTION = 24
# Ledger sources that are never a payment to a vendor
NOT_A_VENDOR_PAYMENT = ("transfer", "payroll", "fee", "statutory_remittance")


# A payment this close to the payment date, for the same amount and vendor, is probably the same payment
DUPLICATE_WINDOW_DAYS = 7


def add_cycle(day: date, cycle: Optional[str], steps: int = 1, anchor_day: Optional[int] = None) -> date:
    """Move a billing date forward by whole cycles, keeping the day of month where the month allows.
    `anchor_day` is the real billing day when `day` was shortened by a short month (31 on 30 September)."""
    months = CYCLE_MONTHS.get((cycle or "monthly").lower(), 1) * steps
    idx = day.year * 12 + (day.month - 1) + months
    year, month = divmod(idx, 12)
    month += 1
    return date(year, month, min(anchor_day or day.day, calendar.monthrange(year, month)[1]))


FINANCE_UPLOADS_DIR = resolve_uploads_dir("FINANCE_UPLOADS_DIR", "finance_attachments")
import file_layout
from finance.services import subscription_docs


class SubscriptionsService:
    def __init__(self, repo: SubscriptionsRepository):
        self.repo = repo
        ensure_dir(FINANCE_UPLOADS_DIR)

    def _attachment_to_response(self, att: FinanceAttachmentDB) -> FinanceAttachmentResponse:
        return FinanceAttachmentResponse(
            id=att.id,
            subscription_charge_id=att.subscription_charge_id,
            statement_import_id=att.statement_import_id,
            ledger_transaction_id=att.ledger_transaction_id,
            file_name=att.file_name,
            file_size=att.file_size or 0,
            mime_type=att.mime_type or "application/octet-stream",
            storage_ref=att.storage_ref,
            uploaded_at=att.uploaded_at,
            uploaded_by=att.uploaded_by,
        )

    def _book_code(self, sub: Optional[SubscriptionDB]) -> Optional[str]:
        if sub is None:
            return None
        scope = books.resolve(self.repo.db, None)
        return scope.book_of(sub.payment_account_id)

    def _charge_to_response(self, charge: SubscriptionChargeDB) -> SubscriptionChargeResponse:
        sub_name = charge.subscription.name if charge.subscription else None
        owner_sub = charge.subscription
        vendor_name = charge.subscription.vendor.name if charge.subscription and charge.subscription.vendor else None
        attachments = [self._attachment_to_response(a) for a in (charge.attachments or [])]

        return SubscriptionChargeResponse(
            id=charge.id,
            subscription_id=charge.subscription_id,
            subscription_name=sub_name,
            vendor_name=vendor_name,
            billing_date=charge.billing_date,
            amount=charge.amount,
            currency=charge.currency,
            create_bill=bool(charge.linked_bill_id),
            linked_transaction_id=charge.linked_transaction_id,
            linked_bill_id=charge.linked_bill_id,
            variance_amount=charge.variance_amount or 0.0,
            variance_reason=charge.variance_reason,
            note=charge.note or "",
            created_at=charge.created_at,
            created_by=charge.created_by,
            attachments=attachments,
            status=charge.status or "settled",
            expected_amount=charge.expected_amount,
            proof_status=charge.proof_status or "pending",
            proof_note=charge.proof_note,
            proof_expected=bool(owner_sub.proof_expected) if owner_sub else False,
            proof_source=owner_sub.proof_source if owner_sub else None,
            settled_at=charge.settled_at,
            skipped_reason=charge.skipped_reason,
            payment_account_id=owner_sub.payment_account_id if owner_sub else None,
            payment_account_name=owner_sub.payment_account.account_name if owner_sub and owner_sub.payment_account else None,
            book_code=self._book_code(owner_sub),
        )

    def _sub_to_response(self, sub: SubscriptionDB) -> SubscriptionResponse:
        from datetime import datetime, timedelta
        vendor_name = sub.vendor.name if sub.vendor else None
        charges = sub.charges or []
        last_charge = None
        settled = [c for c in charges if (c.status or "settled") == "settled"]
        if settled:
            sorted_charges = sorted(settled, key=lambda c: c.billing_date, reverse=True)
            last_charge = sorted_charges[0]

        # Calculate notice deadline date
        notice_deadline_str = None
        is_renewal_imminent = False
        try:
            renewal_dt = datetime.strptime(sub.next_renewal_date, "%Y-%m-%d").date()
            notice_days = sub.notice_period_days if sub.notice_period_days is not None else 30
            notice_dt = renewal_dt - timedelta(days=notice_days)
            notice_deadline_str = notice_dt.strftime("%Y-%m-%d")
            today = datetime.utcnow().date()
            if today >= notice_dt and today <= renewal_dt:
                is_renewal_imminent = True
        except Exception:
            pass

        return SubscriptionResponse(
            id=sub.id,
            vendor_id=sub.vendor_id,
            vendor_name=vendor_name,
            name=sub.name,
            amount=sub.amount,
            currency=sub.currency,
            billing_cycle=sub.billing_cycle,
            next_renewal_date=sub.next_renewal_date,
            contract_start_date=sub.contract_start_date,
            contract_end_date=sub.contract_end_date,
            notice_period_days=sub.notice_period_days,
            owner=sub.owner,
            department=sub.department,
            payment_method=sub.payment_method,
            payment_account_id=sub.payment_account_id,
            seats_count=sub.seats_count,
            monthly_equivalent_amount=sub.monthly_equivalent_amount or round(sub.amount / 12.0 if sub.billing_cycle == 'yearly' else sub.amount, 2),
            notice_deadline_date=notice_deadline_str,
            is_renewal_imminent=is_renewal_imminent,
            auto_generate_bill=sub.auto_generate_bill,
            is_active=sub.is_active,
            created_at=sub.created_at,
            charges_count=len(settled),
            last_charge_date=last_charge.billing_date if last_charge else None,
            last_charge_amount=last_charge.amount if last_charge else None,
            billing_email=sub.billing_email,
            proof_source=sub.proof_source or "none",
            proof_expected=bool(sub.proof_expected),
            payment_account_name=sub.payment_account.account_name if sub.payment_account else None,
            book_code=self._book_code(sub),
            expected_charges_count=len([c for c in charges if c.status == "expected"]),
            proofs_missing_count=len([
                c for c in charges
                if sub.proof_expected and c.proof_status == "pending" and (c.status or "settled") in ("expected", "settled")
            ]),
        )

    def list_subscriptions(
        self,
        is_active: Optional[bool] = None,
        vendor_id: Optional[int] = None,
    ) -> List[SubscriptionResponse]:
        # Expected charges are generated whenever the list is opened (D-031); it is idempotent and never blocks the list
        try:
            self.generate_due_charges()
        except Exception:
            self.repo.db.rollback()
        subs = self.repo.list_subscriptions(is_active=is_active, vendor_id=vendor_id)
        return [self._sub_to_response(s) for s in subs]

    def get_subscription(self, subscription_id: int) -> SubscriptionResponse:
        sub = self.repo.get_by_id(subscription_id)
        if not sub:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Subscription with ID {subscription_id} not found",
            )
        return self._sub_to_response(sub)

    def create_subscription(self, data: SubscriptionCreate) -> SubscriptionResponse:
        # Validate billing_cycle
        if data.billing_cycle not in {"monthly", "quarterly", "yearly"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="billing_cycle must be one of: monthly, quarterly, yearly",
            )
        if data.proof_source not in PROOF_SOURCES:
            raise HTTPException(status_code=400, detail=f"proof_source must be one of: {', '.join(sorted(PROOF_SOURCES))}")
        sub = self.repo.create_subscription(data)
        return self._sub_to_response(sub)

    def update_subscription(
        self, subscription_id: int, data: SubscriptionUpdate
    ) -> SubscriptionResponse:
        if data.billing_cycle and data.billing_cycle not in {"monthly", "quarterly", "yearly"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="billing_cycle must be one of: monthly, quarterly, yearly",
            )
        if data.proof_source is not None and data.proof_source not in PROOF_SOURCES:
            raise HTTPException(status_code=400, detail=f"proof_source must be one of: {', '.join(sorted(PROOF_SOURCES))}")
        sub = self.repo.update_subscription(subscription_id, data)
        if not sub:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Subscription with ID {subscription_id} not found",
            )
        return self._sub_to_response(sub)

    def list_charges(self, subscription_id: Optional[int] = None) -> List[SubscriptionChargeResponse]:
        charges = self.repo.list_charges(subscription_id=subscription_id)
        return [self._charge_to_response(c) for c in charges]

    def get_charge(self, charge_id: int) -> SubscriptionChargeResponse:
        charge = self.repo.get_charge_by_id(charge_id)
        if not charge:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Subscription charge with ID {charge_id} not found",
            )
        return self._charge_to_response(charge)

    async def log_charge(
        self,
        data: SubscriptionChargeCreate,
        file: Optional[UploadFile] = None,
        created_by: Optional[str] = None,
        actor=None,
    ) -> SubscriptionChargeResponse:
        sub = self.repo.get_by_id(data.subscription_id)
        if not sub:
            raise HTTPException(status_code=404, detail=f"Subscription with ID {data.subscription_id} not found")
        data.currency = data.currency.upper()
        expected = None
        if data.expected_charge_id is not None:
            expected = self._require_open_charge(data.expected_charge_id)
            if expected.subscription_id != sub.id:
                raise HTTPException(status_code=400, detail="That expected charge belongs to another subscription")
            if (expected.currency or "").upper() != data.currency:
                raise HTTPException(status_code=400, detail={"code": "currency_mismatch", "message": f"The expected charge is in {expected.currency} but this one is in {data.currency}."})
        elif data.settle_expected is not False:
            expected = self.repo.find_expected(sub.id, data.billing_date)
            if expected is not None and (expected.currency or "").upper() != data.currency:
                expected = None
        try:
            paid_bill_id, paid_tx_id = self._record_logged_payment(sub, data, expected, actor)
            charge = self.repo.create_charge(
                data, created_by=created_by, paid_bill_id=paid_bill_id, paid_tx_id=paid_tx_id, expected=expected, match_expected=False
            )
        except ValueError as e:
            self.repo.db.rollback()
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
        except Exception:
            self.repo.db.rollback()
            raise
        if charge.expected_amount is not None:  # it settled an expected charge, so the renewal moves on as Settle does
            self._advance_renewal(charge)
            self.repo.db.commit()

        if file and file.filename:
            # The same folder and naming as a proof uploaded on the charge (DOC-ID-1, Part E)
            safe_filename = os.path.basename(file.filename)
            content = await file.read()
            att = self.repo.add_attachment(
                subscription_charge_id=charge.id,
                file_name=safe_filename,
                file_size=len(content),
                mime_type=file.content_type or "application/octet-stream",
                storage_ref="pending",
                uploaded_by=created_by,
            )
            ref = subscription_docs.proof_ref(
                self.repo.db, charge.subscription, charge.billing_date, att.id, os.path.splitext(safe_filename)[1].lstrip(".")
            )
            file_layout.save_file(content, ref)
            att.storage_ref = ref
            charge.proof_status = "attached"
            charge.proof_note = None
            self.repo.db.commit()

        # Refresh charge response
        return self.get_charge(charge.id)

    def _record_logged_payment(self, sub: SubscriptionDB, data: SubscriptionChargeCreate, expected: Optional[SubscriptionChargeDB], actor):
        """The money side of Log charge. Returns (bill id, ledger row id) already recorded, or (None, None) when the
        repository still has to record what was asked for."""
        from finance.models import FinanceBankAccountDB
        db = self.repo.db
        if data.ledger_transaction_id is not None:  # paid by a payment that is already in the ledger
            tx = self._lock_payment(data.ledger_transaction_id)
            bill_id = self._check_linkable_payment(tx, data.ledger_transaction_id, sub, data.currency)
            data.amount = self._payment_total(tx, bill_id)
            data.bank_account_id = None
            self._claim(expected)
            return bill_id, tx.id
        if not data.bank_account_id:
            self._claim(expected)
            return None, None
        data.billing_date = self._clean_payment_date(data.billing_date)
        account = db.query(FinanceBankAccountDB).filter(FinanceBankAccountDB.id == data.bank_account_id).first()
        if not account:
            raise HTTPException(status_code=400, detail=f"Bank account with ID {data.bank_account_id} not found")
        if (account.currency or "").upper() != data.currency:
            raise HTTPException(status_code=400, detail={"code": "currency_mismatch", "message": f"The account is in {account.currency} but the charge is in {data.currency}."})
        amount = float(data.amount)
        if not data.confirm_duplicate:
            self._refuse_logged_charge(sub, data.billing_date, data.currency, amount, by_payment_date=True)
            self._refuse_recorded_payment(sub, account.id, data.currency, amount, data.billing_date)
        wants_bill = data.create_bill if data.create_bill is not None else bool(sub.auto_generate_bill)
        override = self._check_same_bill(sub, data.billing_date, data.currency, amount, data.confirm_duplicate) if wants_bill else None
        if not wants_bill:
            self._claim(expected)
            return None, None
        # The money has left the account, so the bill is recorded as paid by that same payment
        return self._create_already_paid_bill(
            sub, data.billing_date, data.currency, amount, account.id, data.billing_date, None, actor, override,
            before_save=lambda: self._claim(expected),
        )

    def get_attachment(self, attachment_id: int) -> FinanceAttachmentDB:
        """A subscription charge's file only. The table also holds cheque, bill, invoice and statement documents, which
        have their own routes and permissions; here they answer like an id that does not exist."""
        att = self.repo.get_attachment_by_id(attachment_id)
        if not att or att.subscription_charge_id is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Attachment with ID {attachment_id} not found",
            )
        return att

    # ------------------------------------------------------------------
    # Subscriptions v2 (X5, D-031): expected charges, settle, skip, proof
    # ------------------------------------------------------------------
    def generate_due_charges(self, as_of: Optional[str] = None) -> GenerateChargesResult:
        """Create an expected charge for every active subscription cycle that is due and has none yet.
        Idempotent: a date that already has a charge (any status) is skipped, and a unique index guards races."""
        today = datetime.strptime(as_of, "%Y-%m-%d").date() if as_of else datetime.utcnow().date()
        created = 0
        subs = self.repo.list_subscriptions(is_active=True)
        for sub in subs:
            if float(sub.amount or 0.0) <= 0.0:
                continue
            try:
                due = datetime.strptime(sub.next_renewal_date, "%Y-%m-%d").date()
            except (TypeError, ValueError):
                continue
            end = None
            if sub.contract_end_date:
                try:
                    end = datetime.strptime(sub.contract_end_date, "%Y-%m-%d").date()
                except ValueError:
                    end = None
            anchor = self._anchor_day(sub, due)
            step = 0
            while due <= today and step < MAX_GENERATED_PER_SUBSCRIPTION:
                if end is None or due <= end:
                    billing_date = due.strftime("%Y-%m-%d")
                    if not self.repo.charge_exists(sub.id, billing_date):
                        if self.repo.add_expected_charge(sub, billing_date):
                            created += 1
                step += 1
                due = add_cycle(date.fromisoformat(sub.next_renewal_date), sub.billing_cycle, step, anchor)
        return GenerateChargesResult(created=created, subscriptions_checked=len(subs))

    def list_charges_v2(self, subscription_id=None, status_filter=None, proof_status=None, proofs_missing=False, date_from=None, date_to=None, book=None) -> List[SubscriptionChargeResponse]:
        if status_filter and status_filter not in {"expected", "settled", "skipped"}:
            raise HTTPException(status_code=400, detail="status must be one of: expected, settled, skipped")
        if proof_status and proof_status not in PROOF_STATUSES:
            raise HTTPException(status_code=400, detail="proof_status must be one of: attached, pending, unavailable")
        scope = books.resolve(self.repo.db, books.validate_view(book))
        charges = self.repo.list_charges_filtered(subscription_id, status_filter, proof_status, proofs_missing, date_from, date_to)
        if scope.restricts:
            charges = [
                c for c in charges
                if (scope.owns_account(c.subscription.payment_account_id) if c.subscription.payment_account_id else scope.owns_unattributed())
            ]
        return [self._charge_to_response(c) for c in charges]

    def _require_open_charge(self, charge_id: int) -> SubscriptionChargeDB:
        charge = self.repo.get_charge_by_id(charge_id)
        if not charge:
            raise HTTPException(status_code=404, detail=f"Subscription charge with ID {charge_id} not found")
        if charge.status != "expected":
            raise HTTPException(status_code=400, detail=f"Only an expected charge can be settled or skipped; this one is {charge.status}.")
        return charge

    def _anchor_day(self, sub: SubscriptionDB, day: date) -> int:
        """The subscription's real billing day. A date on the last day of a short month may stand for a later day (31 billed
        on 30 September), so the recent cycles are asked, newest first; without this the day drifts and a month is expected
        twice. The first one that is not a month end shows the day plainly and ends the search, so an edited day holds."""
        anchor = day.day
        if day.day != calendar.monthrange(day.year, day.month)[1]:
            return anchor
        for value in self.repo.recent_cycle_dates(sub.id, day.strftime("%Y-%m-%d")):
            past = date.fromisoformat(value)
            anchor = max(anchor, past.day)
            if past.day != calendar.monthrange(past.year, past.month)[1]:
                break
        return anchor

    def _claim(self, charge: Optional[SubscriptionChargeDB]) -> None:
        """Take an expected charge for this request, in the same transaction that records its payment. A second request waits
        for the first one here and then finds the charge gone, so two at once never pay twice."""
        if charge is None:
            return
        db = self.repo.db
        taken = (
            db.query(SubscriptionChargeDB)
            .filter(SubscriptionChargeDB.id == charge.id, SubscriptionChargeDB.status == "expected")
            .update({"status": "settled", "settled_at": datetime.utcnow()}, synchronize_session=False)
        )
        if not taken:
            db.rollback()
            raise HTTPException(status_code=409, detail="This charge was settled by another request. Refresh the page.")
        db.expire(charge)

    def _advance_renewal(self, charge: SubscriptionChargeDB) -> None:
        sub = charge.subscription
        try:
            day = date.fromisoformat(charge.billing_date)
            nxt = add_cycle(day, sub.billing_cycle, 1, self._anchor_day(sub, day)).strftime("%Y-%m-%d")
        except ValueError:
            return
        if nxt > (sub.next_renewal_date or ""):
            sub.next_renewal_date = nxt

    def settle_charge(self, charge_id: int, payload: SubscriptionChargeSettle, actor=None, check_recorded: bool = True) -> SubscriptionChargeResponse:
        """`check_recorded` is False for the bulk import: its rows are facts the user prepared, and it has no one to ask."""
        try:
            return self._settle_charge(charge_id, payload, actor, check_recorded)
        except Exception:
            self.repo.db.rollback()  # never leave a claimed charge behind a refused payment
            raise

    def settle_next(self, subscription_id: int, payload: SubscriptionNextSettle, actor=None) -> SubscriptionChargeResponse:
        """Pay the next renewal before it is due: its charge is created and settled in one transaction, so a refused
        or unanswered payment leaves no charge behind. `billing_date` names the renewal the user saw."""
        db = self.repo.db
        try:
            sub = self.repo.get_by_id(subscription_id)
            if not sub:
                raise HTTPException(status_code=404, detail=f"Subscription with ID {subscription_id} not found")
            if not sub.is_active:
                raise HTTPException(status_code=400, detail="This subscription is inactive; it has no next renewal to pay")
            self._require_next_renewal(sub, payload.billing_date)
            planned = SubscriptionChargeDB(
                subscription_id=sub.id, billing_date=payload.billing_date, amount=float(sub.amount),
                expected_amount=float(sub.amount), currency=(sub.currency or "USD").upper(),
            )
            paid = float(payload.amount) if payload.amount is not None else float(sub.amount)
            return self._settle(planned, sub, payload, actor, True, lambda: self._open_charge_now(subscription_id, payload.billing_date, paid))
        except Exception:
            db.rollback()
            raise

    def _require_next_renewal(self, sub: SubscriptionDB, billing_date: str) -> None:
        """`billing_date` must still be the next renewal and must have no charge yet."""
        if billing_date != sub.next_renewal_date:
            raise HTTPException(status_code=409, detail={
                "code": "renewal_moved", "message": "That renewal is no longer the next one. Refresh the page.",
            })
        if self.repo.charge_exists(sub.id, billing_date):
            raise HTTPException(status_code=409, detail={
                "code": "renewal_recorded",
                "message": "A charge for that renewal date is already recorded. Choose Another charge, or change the next renewal date.",
            })

    def _open_charge_now(self, subscription_id: int, billing_date: str, amount: float) -> SubscriptionChargeDB:
        """Claim the next renewal inside the transaction that records its payment: the charge is added as settled and the
        renewal moves on, so what commits with the bill can be neither skipped nor paid again. The subscription row is
        locked first, so a second request waits here and then finds the renewal gone."""
        db = self.repo.db
        sub = db.query(SubscriptionDB).filter(SubscriptionDB.id == subscription_id).with_for_update().populate_existing().one()
        self._require_next_renewal(sub, billing_date)
        charge = SubscriptionChargeDB(
            subscription_id=sub.id, billing_date=billing_date, amount=amount, expected_amount=float(sub.amount),
            currency=(sub.currency or "USD").upper(), variance_amount=round(amount - float(sub.amount), 2), note="",
            status="settled", settled_at=datetime.utcnow(),
            proof_status="pending" if sub.proof_expected else "unavailable",
            proof_note=None if sub.proof_expected else "No proof expected for this subscription",
            created_at=datetime.utcnow(), created_by="system",
        )
        db.add(charge)
        db.flush()
        self._advance_renewal(charge)
        return charge

    def _settle_charge(self, charge_id: int, payload: SubscriptionChargeSettle, actor, check_recorded: bool) -> SubscriptionChargeResponse:
        charge = self._require_open_charge(charge_id)

        def take():
            self._claim(charge)
            return charge

        return self._settle(charge, charge.subscription, payload, actor, check_recorded, take)

    def _settle(self, planned, sub, payload: SubscriptionChargeSettle, actor, check_recorded: bool, take) -> SubscriptionChargeResponse:
        """`planned` holds the figures of the charge being settled; `take()` claims it, inside the transaction that
        records its payment, and returns the row."""
        from finance.models import FinanceBankAccountDB
        db = self.repo.db
        taken = []

        def claim():
            taken.append(take())

        charge = planned
        expected = float(charge.expected_amount if charge.expected_amount is not None else charge.amount)

        if payload.mode == "link_ledger":
            if not payload.ledger_transaction_id:
                raise HTTPException(status_code=400, detail="ledger_transaction_id is required to link an existing payment")
            tx = self._lock_payment(payload.ledger_transaction_id)
            bill_id = self._check_linkable_payment(tx, payload.ledger_transaction_id, sub, charge.currency)
            actual = self._payment_total(tx, bill_id)
            claim()
            charge = taken[-1]
            charge.linked_transaction_id = tx.id
            if bill_id is not None:
                charge.linked_bill_id = bill_id
        elif payload.mode == "already_paid_bill":
            actual = float(payload.amount if payload.amount is not None else expected)
            account_id = payload.bank_account_id or sub.payment_account_id
            if not account_id:
                raise HTTPException(status_code=400, detail="bank_account_id is required: the subscription has no paying account")
            account = db.query(FinanceBankAccountDB).filter(FinanceBankAccountDB.id == account_id).first()
            if not account:
                raise HTTPException(status_code=404, detail=f"Account {account_id} not found")
            pay_date = self._clean_payment_date(payload.payment_date or charge.billing_date)
            override = None
            if check_recorded:
                if not payload.confirm_duplicate:
                    self._refuse_logged_charge(sub, charge.billing_date, charge.currency, actual)
                    self._refuse_recorded_payment(sub, account_id, charge.currency, actual, pay_date)
                override = self._check_same_bill(sub, charge.billing_date, charge.currency, actual, payload.confirm_duplicate)
            billing_date, currency = charge.billing_date, charge.currency
            bill_id, tx_id = self._create_already_paid_bill(
                sub, billing_date, currency, actual, account_id, pay_date, payload.payment_type_id, actor, override, before_save=claim
            )
            charge = taken[-1]
            charge.linked_bill_id, charge.linked_transaction_id = bill_id, tx_id
        else:
            raise HTTPException(status_code=400, detail="mode must be link_ledger or already_paid_bill")

        charge.amount = actual
        charge.variance_amount = round(actual - expected, 2)
        charge.variance_reason = (payload.variance_reason or None) if charge.variance_amount != 0.0 else None
        charge.status = "settled"
        charge.settled_at = datetime.utcnow()
        self._advance_renewal(charge)
        db.commit()
        return self.get_charge(charge.id)

    @staticmethod
    def _clean_payment_date(value: str) -> str:
        try:
            day = datetime.strptime(value, "%Y-%m-%d").date()
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="payment_date must be a date in the form YYYY-MM-DD")
        if day > datetime.utcnow().date() + timedelta(days=1):  # one day of slack: the user's day can be ahead of UTC
            raise HTTPException(status_code=400, detail="The payment date cannot be in the future")
        return day.strftime("%Y-%m-%d")

    # ---- Payments that are already in the ledger
    @staticmethod
    def _never_vendor_payment(tx) -> bool:
        source = tx.source or ""
        return bool(
            tx.direction != "out" or tx.linked_transfer_id or tx.linked_statutory_obligation_id or tx.linked_invoice_id
            or source in NOT_A_VENDOR_PAYMENT or source.endswith("reversal") or source.startswith(("insurance", "revenue"))
            or tx.payee_type == "employee" or tx.destination_cash_account_id or tx.entry_type == "bank_fee"
        )

    def _is_reversed(self, tx) -> bool:
        """The payment was undone later. Its own row stays in the ledger, so the reversal has to be looked up."""
        from finance.models import LedgerTransactionDB, PaymentDB
        db = self.repo.db
        if db.query(LedgerTransactionDB.id).filter(LedgerTransactionDB.reference == f"REV-TX-{tx.id}").first():
            return True
        payment = db.query(PaymentDB).filter(PaymentDB.ledger_transaction_id == tx.id).first()
        if payment is not None:
            return bool(payment.is_reversed)
        if tx.linked_bill_id:  # recorded before payments pointed at their ledger row
            payments = db.query(PaymentDB).filter(PaymentDB.related_bill_id == tx.linked_bill_id, PaymentDB.is_reversed == False).all()  # noqa: E712
            return not any(abs(float(p.amount) - float(tx.amount)) <= 0.01 for p in payments)
        return False

    def _lock_payment(self, tx_id: int):
        """The ledger row, held until this request commits, so two charges cannot take the same payment at once."""
        from finance.models import LedgerTransactionDB
        return self.repo.db.query(LedgerTransactionDB).filter(LedgerTransactionDB.id == tx_id).with_for_update().first()

    def _payment_total(self, tx, bill_id: Optional[int]) -> float:
        """What the charge cost: the payment, or every live payment of its bill when the bill was paid in parts."""
        from finance.models import PaymentDB
        if bill_id is None:
            return float(tx.amount)
        payments = self.repo.db.query(PaymentDB).filter(PaymentDB.related_bill_id == bill_id, PaymentDB.is_reversed == False).all()  # noqa: E712
        same_currency = all((p.currency or "").upper() == (tx.currency or "").upper() for p in payments)
        return round(sum(float(p.amount) for p in payments), 2) if len(payments) > 1 and same_currency else float(tx.amount)

    def _refuse_logged_charge(self, sub: SubscriptionDB, on: str, currency: str, amount: float, by_payment_date: bool = False) -> None:
        """This subscription already has a paid charge of this date and amount. Its payment is taken, so the duplicate search
        does not see it, and only the user can say that this is a second one. Log charge has one date for everything, so it
        also compares the date the earlier charge was paid; Settle does not, as two late cycles may be paid on one day."""
        from finance.models import BillDB, LedgerTransactionDB
        db = self.repo.db
        for c in db.query(SubscriptionChargeDB).filter(SubscriptionChargeDB.subscription_id == sub.id, SubscriptionChargeDB.status == "settled").all():
            if (c.currency or "").upper() != (currency or "").upper() or abs(float(c.amount) - amount) > 0.01:
                continue
            if not (c.linked_transaction_id or c.linked_bill_id):
                continue
            dates = {c.billing_date}
            if c.linked_bill_id:
                dates.update(d for (d,) in db.query(BillDB.issue_date).filter(BillDB.id == c.linked_bill_id))
            if by_payment_date and c.linked_transaction_id:
                dates.update(d for (d,) in db.query(LedgerTransactionDB.date).filter(LedgerTransactionDB.id == c.linked_transaction_id))
            if on in {(d or "")[:10] for d in dates}:
                raise HTTPException(status_code=409, detail={
                    "code": "charge_already_logged",
                    "message": f"This subscription already has a charge of {amount:,.2f} {currency} for {on}. Record another payment only if it was charged twice.",
                })

    def _check_linkable_payment(self, tx, tx_id: int, sub: SubscriptionDB, currency: str) -> Optional[int]:
        """Refuse a ledger row that cannot be this subscription's payment. Returns the vendor bill it paid, if any."""
        from finance.models import BillDB
        db = self.repo.db
        if not tx:
            raise HTTPException(status_code=404, detail=f"Ledger transaction {tx_id} not found")
        if tx.direction != "out":
            raise HTTPException(status_code=400, detail="Only a payment (money out) can settle a subscription charge")
        if self._never_vendor_payment(tx):
            raise HTTPException(status_code=400, detail="This is a transfer, payroll, tax, fee or customer entry, not a payment to a vendor; it cannot settle a subscription charge")
        if (tx.currency or "").upper() != (currency or "").upper():
            raise HTTPException(status_code=400, detail={"code": "currency_mismatch", "message": f"The payment is in {tx.currency} but the charge is in {currency}."})
        if self._is_reversed(tx):
            raise HTTPException(status_code=400, detail="This payment was reversed; it cannot settle a subscription charge")
        if db.query(SubscriptionChargeDB.id).filter(SubscriptionChargeDB.linked_transaction_id == tx.id).first():
            raise HTTPException(status_code=400, detail="This payment is already linked to another subscription charge")
        if not tx.linked_bill_id:
            return None
        # Paid through a bill of the same vendor: the charge takes both, exactly as when Settle creates the bill itself
        bill = db.query(BillDB).filter(BillDB.id == tx.linked_bill_id).first()
        bill_taken = db.query(SubscriptionChargeDB.id).filter(SubscriptionChargeDB.linked_bill_id == tx.linked_bill_id).first()
        if bill is None or bill.vendor_id != sub.vendor_id or bill_taken:
            raise HTTPException(status_code=400, detail="This payment already settles a vendor bill; it cannot settle a subscription charge as well")
        return bill.id

    def _possible_duplicate(self, tx, bill_id: Optional[int] = None) -> HTTPException:
        return HTTPException(status_code=409, detail={
            "code": "possible_duplicate_payment",
            "message": "A payment of the same amount is already recorded around this date.",
            "transaction": {"id": tx.id, "date": tx.date, "amount": self._payment_total(tx, bill_id), "currency": tx.currency,
                            "description": tx.description or tx.reference or tx.payee_name or ""},
        })

    def _refuse_recorded_payment(self, sub, account_id: int, currency: str, amount: float, pay_date: str) -> None:
        same = self._find_recorded_payment(sub, account_id, currency, amount, pay_date)
        if same is not None:
            raise self._possible_duplicate(same, same.linked_bill_id)

    def _find_recorded_payment(self, sub: SubscriptionDB, account_id: int, currency: str, amount: float, pay_date: str):
        """A payment already in the account that may be this one: the same amount, a close date, and nothing that says it
        belongs elsewhere. Bank texts rarely carry the vendor's full name, so a row that names nobody counts too; a row that
        does name this vendor comes first. The user decides."""
        from finance.models import LedgerTransactionDB
        day = date.fromisoformat(pay_date)
        window = timedelta(days=DUPLICATE_WINDOW_DAYS)
        rows = (
            self.repo.db.query(LedgerTransactionDB)
            .filter(
                LedgerTransactionDB.account_id == account_id,
                LedgerTransactionDB.direction == "out",
                LedgerTransactionDB.date >= (day - window).strftime("%Y-%m-%d"),
                LedgerTransactionDB.date <= (day + window).strftime("%Y-%m-%d"),
            )
            .all()
        )
        names = [n.strip().lower() for n in (sub.name, sub.vendor.name if sub.vendor else None) if n and len(n.strip()) >= 3]
        found = []
        for tx in rows:
            if abs(float(tx.amount) - amount) > 0.01 or (tx.payee_type == "vendor" and tx.payee_id and tx.payee_id != sub.vendor_id):
                continue
            try:
                bill_id = self._check_linkable_payment(tx, tx.id, sub, currency)
            except HTTPException:
                continue
            text = " ".join(str(v or "") for v in (tx.description, tx.reference, tx.payee_name, tx.counterparty)).lower()
            named = bill_id is not None or tx.payee_id == sub.vendor_id or any(n in text for n in names)
            found.append((not named, abs((date.fromisoformat(tx.date[:10]) - day).days), tx.id, tx))
        return min(found, key=lambda f: f[:3])[3] if found else None

    def _check_same_bill(self, sub, issue_date: str, currency: str, amount: float, confirmed: bool) -> Optional[str]:
        """The bills service refuses a second bill with the same vendor, date and amount. Returns the reason to override that,
        or None when there is no such bill. A bill that belongs to another charge is known to be a different one
        (_refuse_logged_charge has already asked about this subscription's own charges)."""
        from finance import bill_status as bs
        from finance.models import BillDB, LedgerTransactionDB
        db = self.repo.db
        bills = [
            b for b in db.query(BillDB).filter(BillDB.vendor_id == sub.vendor_id, BillDB.issue_date == issue_date, BillDB.status != "void").all()
            if abs(float(b.total or 0.0) - amount) < 0.01  # the bills service compares no currency either
        ]
        for bill in bills:
            if db.query(SubscriptionChargeDB.id).filter(SubscriptionChargeDB.linked_bill_id == bill.id).first():
                continue
            if (bill.currency or "").upper() != (currency or "").upper():
                continue
            if bill.status != bs.PAID:
                raise HTTPException(status_code=409, detail={
                    "code": "unpaid_bill_exists",
                    "message": f"Bill {bill.bill_number or f'#{bill.id}'} has the same vendor, date and amount and is not paid yet. Pay that bill in Bills, then come back and use its payment here.",
                })
            if not confirmed:
                for tx in db.query(LedgerTransactionDB).filter(LedgerTransactionDB.linked_bill_id == bill.id, LedgerTransactionDB.direction == "out").all():
                    if (tx.currency or "").upper() == (currency or "").upper() and not self._is_reversed(tx):
                        raise self._possible_duplicate(tx, bill.id)
                raise HTTPException(status_code=409, detail={
                    "code": "paid_bill_exists",
                    "message": f"Bill {bill.bill_number or f'#{bill.id}'} has the same vendor, date and amount and is already paid. Record another payment only if it was charged twice.",
                })
        return f"Separate subscription charge: {sub.name}" if bills else None

    def _create_already_paid_bill(self, sub, billing_date: str, currency: str, actual: float, account_id: int, pay_date: str, payment_type_id: Optional[int], actor,
                                  duplicate_override: Optional[str] = None, before_save=None):
        """The 'Already paid' bill goes through the bills service, so the draft, duplicate, currency, balance and
        payment-type rules (D-017, D-018, D-020) all apply exactly as they do for any bill.
        `before_save` takes the charge this payment settles, in the same transaction as the payment.
        Returns (bill id, id of its ledger row)."""
        from finance.repositories.bills_repository import BillsRepository
        from finance.services.bills_service import BillsService, SYSTEM_ACTOR
        from finance.schemas import BillCreate, BillLineCreate, BillPaymentInline
        from finance.bill_payment_rules import BillPaymentError
        from finance import bill_payment_rules as rules
        from finance.models import FinanceBankAccountDB, LedgerTransactionDB, PaymentTypeDB
        if payment_type_id is None:
            account = self.repo.db.query(FinanceBankAccountDB).filter(FinanceBankAccountDB.id == account_id).first()
            code = rules.DEFAULT_PAYMENT_TYPE_CODE_BY_ACCOUNT_TYPE.get((account.account_type or "bank").lower()) if account else None
            pt = self.repo.db.query(PaymentTypeDB).filter(PaymentTypeDB.code == code).first() if code else None
            if pt is None:
                raise HTTPException(status_code=400, detail={"code": "payment_type_not_allowed", "message": "Choose a payment type for this account."})
            payment_type_id = pt.id
        bill_service = BillsService(BillsRepository(self.repo.db))
        from finance.services import subscription_docs
        # Paid from an Overseas account: outside the local book, so a SUB- number; otherwise the normal bill ID
        overseas = subscription_docs.is_overseas_account(self.repo.db, account_id)
        number = subscription_docs.free_subscription_bill_number(self.repo.db, sub.id, sub.name, billing_date) if overseas else None
        create = BillCreate(
            vendor_id=sub.vendor_id,
            bill_number=number,
            category="SaaS / Software",
            issue_date=billing_date,
            due_date=billing_date,
            currency=currency,
            department=sub.department or "Operations",
            notes=f"Subscription charge: {sub.name}",
            lines=[BillLineCreate(description=f"Subscription: {sub.name}", quantity=1, unit_price=actual, line_total=actual)],
            is_duplicate_override=bool(duplicate_override),
            duplicate_override_reason=duplicate_override,
            is_paid_now=True,
            payment=BillPaymentInline(bank_account_id=account_id, payment_type_id=payment_type_id, payment_date=pay_date, amount=actual),
        )
        try:
            bill = bill_service.create_bill(create, actor or SYSTEM_ACTOR, system_number=overseas, require_tax_status=False, before_save=before_save)
        except BillPaymentError as e:
            self.repo.db.rollback()
            raise HTTPException(status_code=400, detail=e.detail())
        ledger = (
            self.repo.db.query(LedgerTransactionDB.id)
            .filter(LedgerTransactionDB.linked_bill_id == bill.id)
            .order_by(LedgerTransactionDB.id.desc())
            .first()
        )
        return bill.id, (ledger[0] if ledger else None)

    def skip_charge(self, charge_id: int, payload: SubscriptionChargeSkip) -> SubscriptionChargeResponse:
        charge = self._require_open_charge(charge_id)
        self._claim(charge)  # a charge that is being paid right now cannot be skipped
        charge.status = "skipped"
        charge.settled_at = None
        charge.skipped_reason = payload.reason.strip()
        self._advance_renewal(charge)
        self.repo.db.commit()
        return self.get_charge(charge.id)

    def set_proof(self, charge_id: int, payload: SubscriptionChargeProof) -> SubscriptionChargeResponse:
        """Proof never blocks a charge: any status can be set at any time. 'Unavailable' needs a reason."""
        if payload.proof_status not in PROOF_STATUSES:
            raise HTTPException(status_code=400, detail="proof_status must be one of: attached, pending, unavailable")
        charge = self.repo.get_charge_by_id(charge_id)
        if not charge:
            raise HTTPException(status_code=404, detail=f"Subscription charge with ID {charge_id} not found")
        if payload.proof_status == "unavailable" and not (payload.proof_note or "").strip():
            raise HTTPException(status_code=400, detail="A reason is required when the proof is unavailable")
        if payload.proof_status == "attached" and not charge.attachments:
            raise HTTPException(status_code=400, detail="Upload the proof file to mark it attached")
        charge.proof_status = payload.proof_status
        charge.proof_note = (payload.proof_note or "").strip() or None
        self.repo.db.commit()
        return self.get_charge(charge.id)

    async def add_proof_file(self, charge_id: int, file: UploadFile, uploaded_by: Optional[str] = None) -> SubscriptionChargeResponse:
        charge = self.repo.get_charge_by_id(charge_id)
        if not charge:
            raise HTTPException(status_code=404, detail=f"Subscription charge with ID {charge_id} not found")
        if not file or not file.filename:
            raise HTTPException(status_code=400, detail="A valid file is required.")
        content = await file.read()
        if not content:
            raise HTTPException(status_code=400, detail="Uploaded file cannot be empty.")
        if len(content) > 15 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="File exceeds the 15 MB limit.")
        safe = os.path.basename(file.filename)
        clean_ext = os.path.splitext(safe)[1].lstrip(".")
        att = self.repo.add_attachment(
            subscription_charge_id=charge.id, file_name=safe, file_size=len(content),
            mime_type=file.content_type or "application/octet-stream", storage_ref="pending", uploaded_by=uploaded_by,
        )
        ref = subscription_docs.proof_ref(self.repo.db, charge.subscription, charge.billing_date, att.id, clean_ext)
        file_layout.save_file(content, ref)
        att.storage_ref = ref
        charge.proof_status = "attached"
        charge.proof_note = None
        self.repo.db.commit()
        return self.get_charge(charge.id)

    def delete_proof_file(self, charge_id: int, attachment_id: int) -> SubscriptionChargeResponse:
        """Remove a wrong document from a charge. The audit trail keeps what was removed."""
        db = self.repo.db
        charge = self.repo.get_charge_by_id(charge_id)
        if not charge:
            raise HTTPException(status_code=404, detail=f"Subscription charge with ID {charge_id} not found")
        att = next((a for a in charge.attachments if a.id == attachment_id), None)
        if att is None:
            raise HTTPException(status_code=404, detail=f"Attachment {attachment_id} is not on this charge")
        ref = att.storage_ref
        shared = subscription_docs.ref_taken_by_other(db, att.id)(ref)
        db.delete(att)  # an explicit delete, which the audit trail records (an orphaned row would not be)
        db.flush()
        db.expire(charge, ["attachments"])
        if not charge.attachments and charge.proof_status == "attached":
            expected = bool(charge.subscription.proof_expected)
            charge.proof_status = "pending" if expected else "unavailable"
            charge.proof_note = None if expected else "No proof expected for this subscription"
        db.commit()
        if ref and ref != "pending" and not shared:
            file_layout.delete_file(ref)  # after the commit: a failure leaves a stray file, never a row without one
        return self.get_charge(charge.id)
