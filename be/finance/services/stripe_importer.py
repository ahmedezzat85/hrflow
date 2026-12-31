"""
be/finance/services/stripe_importer.py
Stripe file import (REV-S3, docs/finance-module/product-revenue-and-stripe-plan.md). One row of the file is one
payment, refund, fee or payout of the company's Stripe account, which is an ordinary account in HRFlow.

A payment is a revenue receipt (or the receipt of an HRFlow invoice) with its fee as a separate bank fee. A payout is
a transfer to the bank, never revenue. Customers are never created; an unknown name is kept as text.
"""
import logging
from datetime import date
from typing import Dict, List, Optional

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from finance import import_config as cfg
from finance import invoice_status as inv_status
from finance import revenue, stripe_rows
from finance.stripe_rows import ACCOUNT_NUMBER
from finance.import_manifest import parse_amount, parse_iso_date
from finance.import_report import LEVEL_DUPLICATE, LEVEL_ERROR, LEVEL_WARNING, Finding
from finance.models import (
    AccountTransferDB, CustomerDB, FinanceBankAccountDB, LedgerTransactionDB, ProductDB, SalespersonDB,
    StripeRowDB, TransactionCategoryDB,
)
from finance.repositories.invoices_repository import InvoicesRepository
from finance.repositories.ledger_repository import LedgerRepository
from finance.schemas import AccountTransferCreate, PaymentCreate
from finance.services.import_service import ImportActor, RowContext, finding, register_importer
from finance.services import subscription_commissions
from finance.services.invoices_service import InvoicesService
from finance.services.revenue_service import RECEIPT_SOURCE, REVERSAL_SOURCE
from finance.services.transfers_service import TransfersService
from repositories.sql.audit import SqlAuditRepository

logger = logging.getLogger(__name__)

PAYMENT, REFUND, FEE, PAYOUT = "payment", "refund", "fee", "payout"
TYPES = {"": PAYMENT, "payment": PAYMENT, "charge": PAYMENT, "refund": REFUND, "dispute": REFUND,
         "fee": FEE, "stripe_fee": FEE, "payout": PAYOUT}
ORDER = {PAYMENT: 0, FEE: 1, REFUND: 2, PAYOUT: 3}  # a file lists newest first; money must arrive before it leaves
SOURCE_CODE = "stripe_payout"  # the seeded source, renamed "Stripe" by the owner


def _money(value: float) -> float:
    return round(float(value or 0.0), 2)


class StripeImporter:
    def __init__(self, db: Session, actor: ImportActor):
        self.db = db
        self.actor = actor
        self._account: Optional[FinanceBankAccountDB] = None
        self._file_payments: Dict[str, dict] = {}  # stripe id -> {"amount", "line", "invoice"}
        self._file_salespeople: Dict[str, int] = {}  # customer name (lower) -> salesperson id named in this file
        self._seen: Dict[str, int] = {}  # dedupe key -> line
        self._seen_plain: Dict[tuple, int] = {}  # rows without a Stripe id
        self._refunding: Dict[str, float] = {}
        self._invoice_due: Dict[int, float] = {}

    # ------------------------------------------------------------------
    # Reading the file
    def prepare(self, contexts: List[RowContext]) -> None:
        people = {(p.name or "").strip().lower(): p.id for p in self.db.query(SalespersonDB).all() if p.is_active}
        for ctx in contexts:
            row = ctx.row
            sid = row.get("stripe_id")
            if TYPES.get((row.get("type") or "").lower()) != PAYMENT:
                continue
            if sid:
                try:
                    amount = abs(parse_amount(row.get("amount")))
                except ValueError:
                    continue
                self._file_payments.setdefault(sid, {"amount": _money(amount), "line": row.line,
                                                     "invoice": bool(row.get("invoice_number"))})
            person = people.get((row.get("salesperson") or "").strip().lower())
            if person:
                self._file_salespeople.setdefault((row.get("customer_name") or "").strip().lower(), person)

    def order(self, ctx: RowContext) -> int:
        return ORDER.get(TYPES.get((ctx.row.get("type") or "").lower()), 9)

    def _stripe_account(self) -> Optional[FinanceBankAccountDB]:
        if self._account is None:
            accounts = self.db.query(FinanceBankAccountDB).filter(FinanceBankAccountDB.is_active == True).all()  # noqa: E712
            hits = [a for a in accounts if (a.account_number or "").strip().upper() == ACCOUNT_NUMBER]
            hits = hits or [a for a in accounts if stripe_rows.is_stripe_account(a)]
            if len(hits) == 1 and (hits[0].currency or "").upper() == "USD":
                self._account = hits[0]
        return self._account

    def _existing(self, key: str) -> Optional[StripeRowDB]:
        row = self.db.query(StripeRowDB).filter(StripeRowDB.dedupe_key == key).first()
        # Its ledger row was deleted: the money is no longer recorded, so the file may record it again
        if row and row.kind in (PAYMENT, FEE) and (
                row.ledger_transaction_id is None or self.db.get(LedgerTransactionDB, row.ledger_transaction_id) is None):
            return None
        return row

    def _original(self, stripe_id: str) -> Optional[StripeRowDB]:
        return self.db.query(StripeRowDB).filter(StripeRowDB.stripe_id == stripe_id, StripeRowDB.kind == PAYMENT).first()

    def _product(self, ref: str) -> Optional[ProductDB]:
        hits = [p for p in self.db.query(ProductDB).all()
                if ref.lower() in ((p.code or "").strip().lower(), (p.name or "").strip().lower())]
        return hits[0] if len(hits) == 1 and hits[0].is_active else None

    def _customer(self, name: str) -> Optional[CustomerDB]:
        hits = [c for c in self.db.query(CustomerDB).all()
                if c.is_active and (c.name or "").strip().lower() == name.lower()]
        return hits[0] if len(hits) == 1 else None

    def _remembered_salesperson(self, name: str) -> Optional[int]:
        key = name.lower()
        if key in self._file_salespeople:
            return self._file_salespeople[key]
        sold = subscription_commissions.remembered_salesperson(self.db, name)  # includes typed receipts
        if sold:
            return sold
        rows = (self.db.query(StripeRowDB.customer_name, StripeRowDB.salesperson_id)
                .filter(StripeRowDB.salesperson_id.isnot(None)).order_by(StripeRowDB.id.desc()).all())
        return next((person for customer, person in rows if (customer or "").strip().lower() == key), None)

    def _resolve(self, ctx: RowContext):
        row = ctx.row
        findings: List[Finding] = []

        def err(code, msg):
            findings.append(finding(LEVEL_ERROR, code, msg))

        kind = TYPES.get((row.get("type") or "").strip().lower())
        if kind is None:
            err("type_unknown", f"Not imported: a '{row.get('type')}' row is not a payment, refund, fee or payout")
            return None, findings
        account = self._stripe_account()
        if account is None:
            err("stripe_account_missing", f"Add one USD account with account number {ACCOUNT_NUMBER} (Finance > Accounts) before importing")

        text = (row.get("payment_date") or "").strip()
        if len(text) > 10 and text[10] in " T":
            text = text[:10]  # exports carry a time
        day = None
        try:
            day = parse_iso_date(text)
        except ValueError as e:
            err("payment_date_invalid", f"payment_date: {e}")
        if day and day > date.today().isoformat():
            err("payment_date_future", "payment_date cannot be in the future")

        def amount_of(field, required):
            if not row.get(field):
                if required:
                    err(f"{field}_missing", f"{field} is required")
                return 0.0
            try:
                value = parse_amount(row.get(field))
            except ValueError as e:
                err(f"{field}_invalid", f"{field}: {e}")
                return 0.0
            return _money(abs(value))  # exports show money leaving as negative

        amount = amount_of("amount", True)
        fee = amount_of("fee", False)
        if row.get("amount") and not amount and not any(f.code == "amount_invalid" for f in findings):
            err("amount_not_positive", "amount must be more than 0")
        sid = (row.get("stripe_id") or "").strip()
        if len(sid) > 90:
            err("stripe_id_too_long", "stripe_id is longer than 90 characters")
        name = (row.get("customer_name") or "").strip()[:255]
        data = {"kind": kind, "account": account, "date": day, "amount": amount, "fee": fee, "sid": sid, "name": name,
                "plan": (row.get("plan_name") or "").strip()[:255]}
        if account is not None and day:
            try:
                LedgerRepository(self.db).assert_period_open(account.id, day)
            except ValueError:
                err("period_closed", f"The reconciliation period {day[:7]} of the Stripe account is closed")

        if kind == PAYMENT:
            self._resolve_payment(ctx, data, err)
        elif kind == REFUND:
            self._resolve_refund(data, err)
        elif kind == PAYOUT:
            self._resolve_payout(ctx, data, err)
        if any(f.level == LEVEL_ERROR for f in findings):
            return None, findings
        data["key"] = self._key(data)
        return data, findings

    @staticmethod
    def _key(data: dict) -> Optional[str]:
        if not data["sid"]:
            return None
        if data["kind"] == REFUND:  # one payment can be given back in parts
            return f"refund:{data['sid']}:{data['date']}:{data['amount']:.2f}"
        return f"{data['kind']}:{data['sid']}"

    def _resolve_payment(self, ctx: RowContext, data: dict, err) -> None:
        row = ctx.row
        if not data["name"]:
            err("customer_missing", "customer_name is required")
        if data["fee"] and data["fee"] >= data["amount"]:
            err("fee_too_large", "The fee must be less than the amount")

        data["salesperson_id"] = None
        person = (row.get("salesperson") or "").strip()
        if person:
            hits = [p for p in self.db.query(SalespersonDB).all() if p.is_active and (p.name or "").strip().lower() == person.lower()]
            if len(hits) != 1:
                err("salesperson_unknown", f"'{person}' is not the exact name of one active salesperson")
            else:
                data["salesperson_id"] = hits[0].id
        elif data["name"]:
            data["salesperson_id"] = self._remembered_salesperson(data["name"])

        data["invoice"] = None
        data["product_id"] = None
        number = (row.get("invoice_number") or "").strip()
        if number:
            invoice = InvoicesRepository(self.db).get_by_number(number)
            if invoice is None:
                err("invoice_unknown", f"Invoice {number} does not exist")
                return
            if (invoice.currency or "").upper() != "USD":
                err("invoice_currency", f"Invoice {number} is in {invoice.currency}; Stripe money is USD")
            try:
                inv_status.next_status("receive", invoice.status)
            except inv_status.InvalidInvoiceTransition:
                err("invoice_not_open", f"Invoice {number} is {invoice.status}: it takes no payment")
            if not self.actor.can("finance.invoice.write"):
                err("payment_permission", "A payment of an invoice also needs finance.invoice.write")
            data["invoice"] = invoice
            return
        ref = (row.get("product") or "").strip() or ctx.options.get("default_product", "")
        product = self._product(ref) if ref else None
        if not ref:
            err("product_missing", "Choose the product of the file, or fill product on the row")
        elif product is None:
            err("product_unknown", f"'{ref}' is not the code or name of one active product")
        else:
            data["product_id"] = product.id

    def _resolve_refund(self, data: dict, err) -> None:
        sid = data["sid"]
        if not sid:
            err("refund_needs_id", "A refund needs the stripe_id of the payment it gives back")
            return
        original = self._original(sid)
        pending = self._file_payments.get(sid)
        data["original"] = original
        if original is None:
            if pending is None:
                err("refund_payment_unknown", f"Not imported: no payment with stripe_id {sid} is recorded or in this file")
            elif pending["invoice"] and data["amount"] != pending["amount"]:
                err("part_refund_invoice", "Not imported: record a part refund of an invoice payment by hand")
            elif data["amount"] > pending["amount"]:
                err("refund_too_large", "The refund is more than the payment")
            return
        left = _money(original.amount - original.refunded_amount)
        if data["amount"] > left:
            err("refund_too_large", f"Only {left:,.2f} of this payment is left to give back")
        if data["date"] and data["date"] < original.payment_date:
            err("refund_before_payment", "The refund is dated before its payment")
        if original.payment_id:
            if data["amount"] != _money(original.amount):
                err("part_refund_invoice", "Not imported: record a part refund of an invoice payment by hand")
            if not self.actor.can("finance.invoice.write"):
                err("payment_permission", "A refund of an invoice payment also needs finance.invoice.write")
        elif original.ledger_transaction_id is None or self.db.get(LedgerTransactionDB, original.ledger_transaction_id) is None:
            err("refund_payment_unknown", "Not imported: the payment's ledger row no longer exists")

    def _resolve_payout(self, ctx: RowContext, data: dict, err) -> None:
        ref = (ctx.row.get("payout_account") or "").strip() or ctx.options.get("payout_account", "")
        if not ref:
            err("payout_account_missing", "Choose the account the payouts arrive in, or fill payout_account on the row")
            return
        accounts = self.db.query(FinanceBankAccountDB).filter(FinanceBankAccountDB.is_active == True).all()  # noqa: E712
        hits = [a for a in accounts if (a.account_name or "").strip().lower() == ref.lower() or (ref.isdigit() and a.id == int(ref))]
        stripe = data["account"]
        if len(hits) != 1 or (hits[0].currency or "").upper() != "USD" or (stripe is not None and hits[0].id == stripe.id):
            err("payout_account_invalid", f"'{ref}' is not one active USD account other than Stripe")
            return
        data["to_account"] = hits[0]

    # ------------------------------------------------------------------
    def check_row(self, ctx: RowContext) -> List[Finding]:
        data, findings = self._resolve(ctx)
        if data is None:
            return findings

        def stop(level, code, msg):
            findings.append(finding(level, code, msg))
            return findings

        key, kind, account = data["key"], data["kind"], data["account"]
        if key:
            if self._existing(key):
                return stop(LEVEL_DUPLICATE, "duplicate_existing", f"Already imported ({data['sid']})")
            if key in self._seen:
                return stop(LEVEL_DUPLICATE, "duplicate_in_manifest", f"Same Stripe id as line {self._seen[key]}")
            self._seen[key] = ctx.row.line

        if kind == PAYMENT:
            if self._looks_recorded(data):
                if not key:
                    return stop(LEVEL_DUPLICATE, "possible_duplicate", "Stripe already has this amount from this customer on this day. Fill stripe_id if it is another payment")
                findings.append(finding(LEVEL_WARNING, "possible_duplicate", "Stripe already has this amount from this customer on this day: check it is another payment"))
            if not key:
                plain = (data["date"], data["name"].lower(), data["amount"])
                if plain in self._seen_plain:
                    findings.append(finding(LEVEL_WARNING, "possible_duplicate", f"Same day, customer and amount as line {self._seen_plain[plain]}, and no stripe_id"))
                self._seen_plain.setdefault(plain, ctx.row.line)
            invoice = data["invoice"]
            if invoice is not None:
                due = self._invoice_due.get(invoice.id)
                if due is None:
                    due = _money(invoice.total - inv_status.settled_amount(InvoicesRepository(self.db).list_payments(invoice.id)))
                if data["amount"] > due:
                    return stop(LEVEL_ERROR, "invoice_overpaid", f"Invoice {invoice.invoice_number} has {due:,.2f} left to pay")
                self._invoice_due[invoice.id] = _money(due - data["amount"])
                text = f"Will record {data['amount']:,.2f} on invoice {invoice.invoice_number}"
            else:
                if self._customer(data["name"]) is None:
                    findings.append(finding(LEVEL_WARNING, "customer_as_text", f"'{data['name']}' is not an HRFlow customer: kept as text"))
                text = f"Will record revenue of {data['amount']:,.2f}"
            if data["fee"]:
                text += f" and a fee of {data['fee']:,.2f}"
        elif kind == REFUND:
            original = data["original"]
            total = original.amount if original else self._file_payments[data["sid"]]["amount"]
            done = _money((original.refunded_amount if original else 0.0) + self._refunding.get(data["sid"], 0.0))
            if _money(done + data["amount"]) > _money(total):
                return stop(LEVEL_ERROR, "refund_too_large", "The refunds in this file are more than the payment")
            self._refunding[data["sid"]] = _money(self._refunding.get(data["sid"], 0.0) + data["amount"])
            text = f"Will give back {data['amount']:,.2f}"
            text += f" and return {data['fee']:,.2f} of the fee" if data["fee"] else "; Stripe keeps the fee (fee is blank)"
        elif kind == FEE:
            if not key and self._twin(account.id, data, "out"):
                return stop(LEVEL_DUPLICATE, "possible_duplicate", "Stripe already has this amount going out on this day. Fill stripe_id if it is another fee")
            text = f"Will record a Stripe fee of {data['amount']:,.2f}"
        else:
            if not key and self.db.query(AccountTransferDB.id).filter(
                    AccountTransferDB.from_account_id == account.id, AccountTransferDB.date == data["date"],
                    AccountTransferDB.from_amount == data["amount"], AccountTransferDB.voided_at.is_(None)).first():
                return stop(LEVEL_DUPLICATE, "possible_duplicate", "A transfer of this amount left Stripe on this day. Fill stripe_id if it is another payout")
            text = f"Will transfer {data['amount']:,.2f} to '{data['to_account'].account_name}'"
        findings.append(finding(LEVEL_WARNING, cfg.POSTING_CODE, f"{text} ({data['date']})"))
        return findings

    def _twin(self, account_id: int, data: dict, direction: str) -> List[LedgerTransactionDB]:
        rows = self.db.query(LedgerTransactionDB).filter(
            LedgerTransactionDB.account_id == account_id, LedgerTransactionDB.date == data["date"],
            LedgerTransactionDB.direction == direction).all()
        return [t for t in rows if _money(t.amount) == data["amount"]]

    def _looks_recorded(self, data: dict) -> bool:
        name = data["name"].lower()
        return any((t.payee_name or "").strip().lower() == name for t in self._twin(data["account"].id, data, "in"))

    # ------------------------------------------------------------------
    def create_row(self, ctx: RowContext) -> int:
        data, findings = self._resolve(ctx)
        if data is None:
            raise HTTPException(status_code=409, detail="; ".join(f.message for f in findings) or "Row is not importable")
        kind = data["kind"]
        if data["key"]:
            stale = self.db.query(StripeRowDB).filter(StripeRowDB.dedupe_key == data["key"]).first()
            if stale is not None:
                if self._existing(data["key"]):
                    raise HTTPException(status_code=409, detail="Already imported")
                stale.dedupe_key, stale.stripe_id = None, None
                self.db.flush()
        try:
            if kind == PAYMENT:
                created = self._pay_invoice(ctx, data) if data["invoice"] is not None else self._receipt(ctx, data)
            elif kind == REFUND:
                created = self._refund(ctx, data)
            elif kind == FEE:
                fee = stripe_rows.post_fee(self.db, data["account"].id, data["date"], data["amount"], "USD",
                                           f"FEE-{data['sid']}", "Stripe fee", ctx.actor.email)
                self._remember(ctx, data, ledger_transaction_id=fee.id)
                created = fee.id
            else:
                created = self._payout(ctx, data)
        except ValueError as e:
            self.db.rollback()
            raise HTTPException(status_code=409, detail=str(e))
        try:
            SqlAuditRepository().log(
                "transfer.created" if kind == PAYOUT else "stripe.imported", ctx.actor.email,
                "transfer" if kind == PAYOUT else "ledger_transaction", created,
                f"Stripe {kind}; imported from batch {ctx.batch_id} row {data['sid'] or f'line {ctx.row.line}'}")
        except Exception:
            logger.exception("Activity entry for a Stripe row of batch %s failed", ctx.batch_id)
        return created

    def _remember(self, ctx: RowContext, data: dict, **refs) -> None:
        """The record of the row, committed with whatever the caller left open."""
        refs.setdefault("salesperson_id", data.get("salesperson_id"))
        refs.setdefault("product_id", data.get("product_id"))
        refs.setdefault("fee", data["fee"])
        self.db.add(StripeRowDB(
            dedupe_key=data["key"], kind=data["kind"], stripe_id=data["sid"] or None, payment_date=data["date"],
            customer_name=data["name"] or None, plan_name=data["plan"] or None, amount=data["amount"],
            import_batch_id=ctx.batch_id, created_by=ctx.actor.email, **refs))
        self.db.commit()

    def _receipt(self, ctx: RowContext, data: dict) -> int:
        """Revenue with no invoice: the money, its fee and the record of the row are one transaction."""
        account, name = data["account"], data["name"]
        customer = self._customer(name)
        source = revenue.ensure_sources(self.db)[SOURCE_CODE]
        category = self.db.query(TransactionCategoryDB).filter(TransactionCategoryDB.name == "Revenue").first()
        label = f"{name}: {data['plan']}" if data["plan"] else name
        tx = LedgerRepository(self.db).create_transaction(account.id, {
            "date": data["date"], "amount": data["amount"], "direction": "in", "currency": account.currency,
            "entry_type": "money_in", "category_id": category.id if category else None,
            "reference": data["sid"], "description": f"Stripe: {label}"[:255], "source": RECEIPT_SOURCE,
            "payee_type": "customer" if customer else "none", "payee_id": customer.id if customer else None,
            "payee_name": name,
        }, created_by=ctx.actor.email, commit=False)
        tx.revenue_source_id = source.id
        tx.product_id = data["product_id"]
        tx.customer_id = customer.id if customer else None
        fee_id = None
        if data["fee"]:
            fee_id = stripe_rows.post_fee(self.db, account.id, data["date"], data["fee"], account.currency,
                                          f"FEE-{data['sid'] or tx.id}", f"Stripe fee: {name}"[:255], ctx.actor.email).id
        subscription_commissions.record_sale(self.db, tx, data["salesperson_id"], name=name,
                                             customer_id=customer.id if customer else None)
        self._remember(ctx, data, ledger_transaction_id=tx.id, fee_ledger_transaction_id=fee_id)
        return tx.id

    def _pay_invoice(self, ctx: RowContext, data: dict) -> int:
        service = InvoicesService(InvoicesRepository(self.db))
        payment = service.record_payment(data["invoice"].id, PaymentCreate(
            direction="incoming", amount=data["amount"], currency="USD", payment_date=data["date"],
            bank_account_id=data["account"].id, method="card", reference=data["sid"],
            paid_by="stripe_link", stripe_fee=data["fee"] or None,
        ), actor=ctx.actor.email)
        from finance.models import PaymentDB

        row = self.db.get(PaymentDB, payment.id)
        self._remember(ctx, data, payment_id=row.id, ledger_transaction_id=row.ledger_transaction_id,
                       fee_ledger_transaction_id=row.fee_ledger_transaction_id)
        return row.ledger_transaction_id

    def _refund(self, ctx: RowContext, data: dict) -> int:
        original = self._original(data["sid"])
        if original is None:
            raise HTTPException(status_code=409, detail="The payment of this refund was not recorded")
        amount, returned = data["amount"], data["fee"]
        left_fee = _money(original.fee - original.fee_returned)
        if returned > left_fee:
            raise HTTPException(status_code=409, detail=f"Only {left_fee:,.2f} of the fee is left to return")

        if original.payment_id:
            from finance.models import PaymentDB

            payment = self.db.get(PaymentDB, original.payment_id)
            service = InvoicesService(InvoicesRepository(self.db))
            service.reverse_payment(payment.related_invoice_id, payment.id, reason="Stripe refund",
                                    actor=ctx.actor.email, reversal_date=data["date"], reversal_kind="refund")
            original = self._original(data["sid"])
            original.refunded_amount = amount
            # The invoice reversal returned the whole fee; what Stripe kept goes out again
            kept = _money(original.fee - returned)
            if kept > 0:
                stripe_rows.post_fee(self.db, data["account"].id, data["date"], kept, "USD",
                                     f"FEE-KEPT-{data['sid']}", "Stripe fee kept on a refund", ctx.actor.email)
            original.fee_returned = original.fee
            self._remember(ctx, data, payment_id=payment.id, fee=returned)
            return original.ledger_transaction_id

        receipt = self.db.get(LedgerTransactionDB, original.ledger_transaction_id)
        reference = f"REV-{receipt.id}"
        earlier = self.db.query(LedgerTransactionDB.id).filter(
            LedgerTransactionDB.source == REVERSAL_SOURCE,
            or_(LedgerTransactionDB.reference == reference, LedgerTransactionDB.reference.like(f"{reference}-P%"))).all()
        if self.db.query(LedgerTransactionDB.id).filter(
                LedgerTransactionDB.source == REVERSAL_SOURCE, LedgerTransactionDB.reference == reference).first():
            raise HTTPException(status_code=409, detail="This receipt has already been reversed")
        if earlier or amount != _money(original.amount):
            reference = f"{reference}-P{len(earlier) + 1}"
        back = LedgerRepository(self.db).create_transaction(receipt.account_id, {
            "date": data["date"], "amount": amount, "direction": "out", "currency": receipt.currency,
            "entry_type": "money_out", "category_id": receipt.category_id, "reference": reference,
            "description": f"Refund of revenue receipt #{receipt.id}", "source": REVERSAL_SOURCE,
        }, created_by=ctx.actor.email, commit=False)
        for field in ("revenue_source_id", "product_id", "customer_id", "period_start", "period_end"):
            setattr(back, field, getattr(receipt, field))
        if returned:
            fee_tx = self.db.get(LedgerTransactionDB, original.fee_ledger_transaction_id)
            if fee_tx is None:
                raise HTTPException(status_code=409, detail="The fee of this payment no longer exists")
            stripe_rows.post_fee_back(self.db, fee_tx, data["date"], returned, ctx.actor.email)
        subscription_commissions.take_back(self.db, receipt.id, amount, data["date"])
        original.refunded_amount = _money(original.refunded_amount + amount)
        original.fee_returned = _money(original.fee_returned + returned)
        self._remember(ctx, data, ledger_transaction_id=back.id, product_id=original.product_id, fee=returned)
        return back.id

    def _payout(self, ctx: RowContext, data: dict) -> int:
        service = TransfersService(self.db)
        transfer = service.create_transfer(AccountTransferCreate(
            from_account_id=data["account"].id, to_account_id=data["to_account"].id, date=data["date"],
            from_amount=data["amount"], transfer_type="internal", exchange_reference=data["sid"] or None,
            note=f"Stripe payout [import batch {ctx.batch_id}]",
        ), created_by=ctx.actor.email)
        self._remember(ctx, data)
        return transfer.id


register_importer("stripe", lambda db, actor: StripeImporter(db, actor))
