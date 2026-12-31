"""
be/finance/services/invoices_importer.py
Sales invoices importer for the bulk / historical import (D-033, slice I4).

Rows become DRAFT sales invoices with the scan attached (finance_attachments.sales_invoice_id); customers are never
created. An invoice cannot be stored without a customer, number and dates (NOT NULL columns), so those are required:
an unknown customer is an error, not an empty field.

A row with paid_date and paid_into_account (REV-S2) is also issued and paid in full, through the same services as a
typed invoice. When the money is already in that account, `ledger_match` links it instead of posting it twice.
"""
import os
from datetime import date, timedelta
from typing import Dict, List, Optional

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from finance import cash_basis, revenue
from finance import import_config as cfg
from finance import invoice_status as inv_status
from finance.import_archive import detect_content_type
from finance.import_manifest import parse_amount, parse_iso_date
from finance.import_report import LEVEL_DUPLICATE, LEVEL_ERROR, LEVEL_WARNING, Finding
from finance.models import (
    BankStatementImportDB, CustomerDB, FinanceBankAccountDB, LedgerTransactionDB, PaymentDB,
    ProductDB, SalespersonDB, TransactionCategoryDB,
)
from finance.repositories.invoices_repository import InvoicesRepository
from finance.schemas import PaymentCreate, SalesInvoiceCreate, SalesInvoiceLineCreate
from finance.services.import_service import ImportActor, RowContext, finding, register_importer
from finance.services.invoices_service import VALID_REVENUE_CHANNELS, InvoicesService
from finance.services.revenue_service import RECEIPT_SOURCE, REVERSAL_SOURCE
from finance.services.settlement_service import SettlementService
from finance.services.subscriptions_service import FINANCE_UPLOADS_DIR
import file_layout

REQUIRED_FIELDS = ("customer_name", "invoice_number", "issue_date", "due_date")
PAYMENT_FIELDS = ("paid_date", "paid_into_account", "payment_reference", "withheld_amount", "ledger_match")
LINK_DAYS = 7  # how far the recorded money may be from paid_date and still be the same payment
NEW_MONEY = "new"  # ledger_match value: the money found in the account is another payment
_MIME = {"pdf": "application/pdf", "png": "image/png", "jpeg": "image/jpeg", "webp": "image/webp", "heic": "image/heic"}


def _display_name(name: str) -> str:
    base = os.path.basename((name or "").replace("\\", "/"))
    return "".join(ch for ch in base if ch >= " ").strip()[:255] or "invoice-scan"


class InvoicesImporter:
    def __init__(self, db: Session, actor: ImportActor):
        from repositories.sql.audit import SqlAuditRepository

        self.db = db
        self.actor = actor
        self.audit = SqlAuditRepository()
        self.repo = InvoicesRepository(db)
        self.service = InvoicesService(self.repo)
        self._customers: Optional[List[CustomerDB]] = None
        self._seen: Dict[str, int] = {}
        self._seen_refs: Dict[str, int] = {}
        self._linked: Dict[int, int] = {}  # ledger row -> manifest line that links it

    def _customer_rows(self) -> List[CustomerDB]:
        if self._customers is None:
            self._customers = self.db.query(CustomerDB).all()
        return self._customers

    def _resolve(self, ctx: RowContext):
        row = ctx.row
        findings: List[Finding] = []

        def err(code, msg):
            findings.append(finding(LEVEL_ERROR, code, msg))

        def warn(code, msg):
            findings.append(finding(LEVEL_WARNING, code, msg))

        blank = [f for f in REQUIRED_FIELDS if not row.get(f)]
        if blank:
            err("required_missing", f"{', '.join(blank)} is required for a sales invoice")

        customer = None
        name = row.get("customer_name")
        if name:
            matches = [c for c in self._customer_rows() if (c.name or "").strip().lower() == name.lower()]
            active = [c for c in matches if c.is_active]
            if len(active) == 1:
                customer = active[0]
            elif len(active) > 1:
                err("customer_ambiguous", f"More than one active customer is named '{name}'")
            elif matches:
                err("customer_inactive", f"Customer '{name}' is inactive")
            else:
                err("customer_unknown", f"Customer '{name}' does not exist; customers are never created by an import")

        dates = {}
        for field in ("issue_date", "due_date"):
            if row.get(field):
                try:
                    dates[field] = parse_iso_date(row.get(field))
                except ValueError as e:
                    err(f"{field}_invalid", f"{field}: {e}")
        if dates.get("issue_date") and dates.get("due_date") and dates["due_date"] < dates["issue_date"]:
            err("due_before_issue", "due_date cannot precede issue_date")

        currency = (row.get("currency") or "").upper()
        if not currency:
            if customer is not None and customer.default_currency:
                currency = customer.default_currency.upper()
                warn("currency_defaulted", f"currency is blank; the customer's default {currency} was used")
            else:
                err("currency_missing", "currency is required (the customer has no default currency)")
        elif currency not in cfg.KNOWN_CURRENCIES:
            err("currency_unknown", f"currency '{row.get('currency')}' is not one of {', '.join(cfg.KNOWN_CURRENCIES)}")

        number = row.get("invoice_number")
        if number and len(number) > 50:
            err("invoice_number_too_long", "invoice_number is longer than 50 characters")

        amount = None
        if not row.get("amount"):
            warn("amount_missing", "amount is blank: the Draft has no lines. Add them in the Draft")
        else:
            try:
                amount = parse_amount(row.get("amount"))
                if amount <= 0:
                    err("amount_not_positive", "amount must be greater than 0")
            except ValueError as e:
                err("amount_invalid", f"amount: {e}")

        vat_rate = None
        if row.get("vat_rate"):
            try:
                vat_rate = parse_amount(row.get("vat_rate"))
                if not 0 <= vat_rate <= 100:
                    err("vat_rate_invalid", "vat_rate must be between 0 and 100")
            except ValueError as e:
                err("vat_rate_invalid", f"vat_rate: {e}")

        # Routing (D-052): where the money is expected and through which channel. This decides the book an invoice
        # is reported in (the book of its expected receiving account); blank keeps today's behaviour.
        expected_account_id = None
        account_ref = row.get("expected_account")
        if account_ref:
            accounts = self.db.query(FinanceBankAccountDB).all()
            hits = [a for a in accounts if (a.account_name or "").strip().lower() == account_ref.lower()]
            if not hits and account_ref.isdigit():
                hits = [a for a in accounts if a.id == int(account_ref)]
            if not hits:
                err("expected_account_unknown", f"Account '{account_ref}' does not exist (use its exact name or id)")
            elif len(hits) > 1:
                err("expected_account_ambiguous", f"More than one account is named '{account_ref}'; use its id")
            elif not hits[0].is_active:
                err("expected_account_inactive", f"Account '{hits[0].account_name}' is inactive")
            else:
                expected_account_id = hits[0].id
                if currency and (hits[0].currency or "").upper() != currency:
                    warn("expected_account_currency", f"The expected account is in {hits[0].currency} but the invoice is in {currency}")
        channel = (row.get("revenue_channel") or "").strip().lower() or None
        if channel and channel not in VALID_REVENUE_CHANNELS:
            err("revenue_channel_invalid", f"revenue_channel '{row.get('revenue_channel')}' must be one of: {', '.join(sorted(VALID_REVENUE_CHANNELS))}")

        product = None
        product_ref = row.get("product")
        if product_ref:
            hits = [p for p in self.db.query(ProductDB).all()
                    if product_ref.lower() in ((p.code or "").strip().lower(), (p.name or "").strip().lower())]
            if not hits:
                err("product_unknown", f"Product '{product_ref}' does not exist (use its code or exact name)")
            elif len(hits) > 1:
                err("product_ambiguous", f"More than one product matches '{product_ref}'; use its code")
            elif not hits[0].is_active:
                err("product_inactive", f"Product '{hits[0].name}' is inactive")
            else:
                product = hits[0]
            if not row.get("amount"):
                err("product_needs_amount", "A product sits on an invoice line: fill amount")

        pay = self._resolve_payment(row, customer, currency, amount, vat_rate, dates, err, warn)

        if ctx.entry is None:
            warn("no_scan", "No source file: the Draft has no scan attached")

        if any(f.level == LEVEL_ERROR for f in findings):
            return None, findings
        return {"customer": customer, "invoice_number": number, "issue_date": dates["issue_date"], "due_date": dates["due_date"],
                "currency": currency, "amount": amount, "vat_rate": vat_rate, "description": row.get("description"),
                "expected_bank_account_id": expected_account_id or (pay["account"].id if pay else None),
                "revenue_channel": channel, "product_id": product.id if product else None, "pay": pay}, findings

    def _resolve_payment(self, row, customer, currency, amount, vat_rate, dates, err, warn):
        """None when the row stays a Draft; otherwise what is needed to issue the invoice and settle it in full."""
        if not any(row.get(f) for f in PAYMENT_FIELDS):
            return None
        if not row.get("paid_date") or not row.get("paid_into_account"):
            err("payment_incomplete", "paid_date and paid_into_account must both be filled, or every payment column left blank for a Draft")
            return None
        if not row.get("amount"):
            err("amount_required_to_pay", "amount is required to record a payment")
        paid_date = None
        try:
            paid_date = parse_iso_date(row.get("paid_date"))
        except ValueError as e:
            err("paid_date_invalid", f"paid_date: {e}")
        if paid_date and paid_date > date.today().isoformat():
            err("paid_date_future", "paid_date cannot be in the future")

        ref = row.get("paid_into_account")
        accounts = self.db.query(FinanceBankAccountDB).all()
        hits = [a for a in accounts if (a.account_name or "").strip().lower() == ref.lower()]
        if not hits and ref.isdigit():
            hits = [a for a in accounts if a.id == int(ref)]
        if len(hits) != 1:
            err("paid_into_unknown", f"Account '{ref}' was not found, or more than one has that name (use its exact name or id)")
            return None
        account = hits[0]
        if not account.is_active:
            err("paid_into_inactive", f"Account '{account.account_name}' is inactive")
        if currency and (account.currency or "").upper() != currency:
            err("currency_mismatch", f"The invoice is in {currency} but '{account.account_name}' is in {account.currency}: money is received into an account in the invoice's currency")
        if paid_date and self.db.query(BankStatementImportDB.id).filter(
                BankStatementImportDB.account_id == account.id, BankStatementImportDB.status == "closed",
                BankStatementImportDB.period_month == paid_date[:7]).first():
            err("period_closed", f"The reconciliation period {paid_date[:7]} is closed for account '{account.account_name}'")

        reference = (row.get("payment_reference") or "").strip()
        if len(reference) > 100:
            err("payment_reference_too_long", "payment_reference is longer than 100 characters")
        if reference and self.db.query(PaymentDB.id).filter(
                PaymentDB.reference == reference, PaymentDB.is_reversed == False).first():  # noqa: E712
            err("payment_reference_used", f"Payment reference '{reference}' is already on another payment")

        withheld = 0.0
        if row.get("withheld_amount"):
            try:
                withheld = round(parse_amount(row.get("withheld_amount")), 2)
                if withheld < 0:
                    err("withheld_invalid", "withheld_amount cannot be negative")
            except ValueError as e:
                err("withheld_invalid", f"withheld_amount: {e}")

        match = (row.get("ledger_match") or "").strip().lstrip("#").lower()
        if match and match != NEW_MONEY and not match.isdigit():
            err("ledger_match_invalid", f"ledger_match must be a ledger row number or '{NEW_MONEY}'")
        if amount is None or amount <= 0 or customer is None or not currency:
            return None

        rate = vat_rate if vat_rate is not None else inv_status.default_vat_rate(currency)
        subtotal, _tax, total = inv_status.compute_totals(amount, rate)
        expected = inv_status.withholding_amount(subtotal, customer.withholding_tax_rate)
        total = round(total, 2)
        if withheld > expected + 0.01:
            err("withheld_exceeds_expected", f"Withheld tax {withheld:,.2f} is more than this customer's withholding on the invoice ({expected:,.2f})")
        elif expected > 0 and not row.get("withheld_amount"):
            warn("withholding_blank", f"This customer withholds {expected:,.2f}. withheld_amount is blank, so {total:,.2f} is recorded as received")
        received = round(total - withheld, 2)
        if received <= 0:
            err("nothing_received", "The amount received must be above 0")
        return {"account": account, "date": paid_date, "reference": reference, "withheld": withheld,
                "received": received, "match": match}

    # ------------------------------------------------------------------
    # Money already in the account
    def _linkable(self, account_id: int, amount: float, paid_date: str) -> List[LedgerTransactionDB]:
        """Money received as revenue into the account, about that day and of that amount, that pays nothing yet."""
        day = date.fromisoformat(paid_date)
        rows = (
            self.db.query(LedgerTransactionDB)
            .filter(
                LedgerTransactionDB.account_id == account_id,
                LedgerTransactionDB.direction == "in",
                LedgerTransactionDB.date >= (day - timedelta(days=LINK_DAYS)).isoformat(),
                LedgerTransactionDB.date <= (day + timedelta(days=LINK_DAYS)).isoformat(),
                LedgerTransactionDB.linked_invoice_id.is_(None),
                LedgerTransactionDB.linked_bill_id.is_(None),
                LedgerTransactionDB.linked_transfer_id.is_(None),
                LedgerTransactionDB.linked_cheque_id.is_(None),
                LedgerTransactionDB.linked_statutory_obligation_id.is_(None),
            )
            .order_by(LedgerTransactionDB.date, LedgerTransactionDB.id)
            .all()
        )
        out = []
        for tx in rows:
            if round(float(tx.amount or 0.0), 2) != amount or tx.source in cash_basis.REVERSAL_SOURCES:
                continue
            kind = None
            if tx.category_id:
                found = self.db.query(TransactionCategoryDB.kind).filter(TransactionCategoryDB.id == tx.category_id).first()
                kind = found[0] if found else None
            side = cash_basis.classify(tx, kind, has_category=tx.category_id is not None)
            if not side or side[0] != cash_basis.REVENUE:
                continue
            if tx.source == RECEIPT_SOURCE and self.db.query(LedgerTransactionDB.id).filter(
                    LedgerTransactionDB.source == REVERSAL_SOURCE,
                    or_(LedgerTransactionDB.reference == f"REV-{tx.id}", LedgerTransactionDB.reference.like(f"REV-{tx.id}-P%"))).first():
                continue  # this receipt was reversed
            if self.db.query(PaymentDB.id).filter(PaymentDB.ledger_transaction_id == tx.id).first():
                continue
            out.append(tx)
        return out

    def _check_payment(self, ctx: RowContext, pay: dict) -> List[Finding]:
        account, received = pay["account"], pay["received"]
        money = f"{received:,.2f} {account.currency}"
        matches = self._linkable(account.id, received, pay["date"])
        matches = [tx for tx in matches if tx.id not in self._linked]
        out: List[Finding] = []
        if pay["match"].isdigit():
            tx_id = int(pay["match"])
            if tx_id in self._linked:
                return [finding(LEVEL_ERROR, "ledger_match_used", f"Line {self._linked[tx_id]} already links ledger #{tx_id}")]
            if tx_id not in [tx.id for tx in matches]:
                return [finding(LEVEL_ERROR, "ledger_match_not_found",
                                f"Ledger #{tx_id} is not {money} received into '{account.account_name}' within {LINK_DAYS} days of {pay['date']} that pays nothing yet")]
            self._linked[tx_id] = ctx.row.line
            out.append(finding(LEVEL_WARNING, cfg.POSTING_CODE,
                               f"Will issue the invoice and link ledger #{tx_id} as its payment ({money}). The balance does not change"))
        else:
            if matches and pay["match"] != NEW_MONEY:
                listed = ", ".join(f"#{tx.id} on {tx.date}" for tx in matches)
                return [finding(LEVEL_DUPLICATE, "money_already_recorded",
                                f"'{account.account_name}' already received {money} ({listed}). To link it put the number in ledger_match; put '{NEW_MONEY}' if this is another payment")]
            out.append(finding(LEVEL_WARNING, cfg.POSTING_CODE,
                               f"Will issue the invoice and record {money} into '{account.account_name}' on {pay['date']}: posts one inflow to the ledger"))
        return out

    def _commission_note(self, customer) -> List[Finding]:
        """A payment in full accrues the salesperson's commission, also for an old invoice."""
        if not customer.salesperson_id or not (customer.commission_rate or 0) > 0:
            return []
        person = self.db.get(SalespersonDB, customer.salesperson_id)
        return [finding(LEVEL_WARNING, "commission_will_accrue",
                        f"Commission at {customer.commission_rate:g}% accrues for {person.name if person else 'the salesperson'}. Leave the row out, or undo it afterwards, if it was already paid")]

    # ------------------------------------------------------------------
    def check_row(self, ctx: RowContext) -> List[Finding]:
        data, findings = self._resolve(ctx)
        if data is None:
            return findings
        number = data["invoice_number"]
        existing = self.repo.get_by_number(number)
        if existing:
            if existing.customer_id == data["customer"].id:
                findings.append(
                    finding(LEVEL_DUPLICATE, "duplicate_existing", f"Invoice {number} already exists for this customer as invoice #{existing.id}")
                )
            else:
                findings.append(
                    finding(LEVEL_ERROR, "invoice_number_in_use", f"Invoice number '{number}' is already used by invoice #{existing.id} (another customer)")
                )
            return findings
        key = number.strip().lower()
        if key in self._seen:
            findings.append(finding(LEVEL_DUPLICATE, "duplicate_in_manifest", f"Same invoice number as line {self._seen[key]}"))
            return findings
        self._seen[key] = ctx.row.line
        pay = data["pay"]
        if pay:
            if inv_status.is_draft_number(number):
                findings.append(finding(LEVEL_ERROR, "draft_number", "A DRAFT- number cannot be issued"))
                return findings
            reference = pay["reference"].lower()
            if reference and reference in self._seen_refs:
                findings.append(finding(LEVEL_DUPLICATE, "duplicate_in_manifest", f"Same payment_reference as line {self._seen_refs[reference]}"))
                return findings
            if reference:
                self._seen_refs[reference] = ctx.row.line
            findings.extend(self._check_payment(ctx, pay))
            findings.extend(self._commission_note(data["customer"]))
        return findings

    def create_row(self, ctx: RowContext) -> int:
        data, _findings = self._resolve(ctx)
        if data is None:
            raise ValueError("Row is not importable")

        provenance = f"Imported (batch {ctx.batch_id}, row {ctx.row.get('row_ref')}"
        if ctx.row.get("source_file"):
            provenance += f", file {ctx.row.get('source_file')}"
        provenance += ")."
        if ctx.confidence is not None:
            provenance += f" Confidence {ctx.confidence:g}."
        if ctx.row.get("review_flags"):
            provenance += f" Review flags: {ctx.row.get('review_flags')}."
        notes = provenance + (f"\n{ctx.row.get('notes')}" if ctx.row.get("notes") else "")

        lines = []
        if data["amount"] is not None:
            lines = [SalesInvoiceLineCreate(
                description=(data["description"] or "Invoice total")[:255], quantity=1.0,
                unit_price=data["amount"], line_total=data["amount"], product_id=data["product_id"],
            )]
        payload = SalesInvoiceCreate(
            customer_id=data["customer"].id,
            invoice_number=data["invoice_number"],
            issue_date=data["issue_date"],
            due_date=data["due_date"],
            currency=data["currency"],
            vat_rate=data["vat_rate"],
            expected_bank_account_id=data["expected_bank_account_id"],
            revenue_channel=data["revenue_channel"],
            notes=notes,
            lines=lines,
        )

        try:
            invoice = self.service.create_invoice(payload, import_batch_id=ctx.batch_id)
            if ctx.entry is not None:
                ext = os.path.splitext(ctx.entry.base_name)[1].lower()
                clean_ext = ext.lstrip(".")
                mime = _MIME.get(detect_content_type(ctx.entry.data[:16]) or "", "application/octet-stream")
                att = self.repo.add_attachment(
                    invoice_id=invoice.id,
                    file_name=_display_name(ctx.entry.base_name),
                    file_size=len(ctx.entry.data),
                    mime_type=mime,
                    storage_ref="pending",
                    uploaded_by=ctx.actor.email,
                )
                cust_name = getattr(invoice, "customer_name", None) or data.get("customer_name") or "customer"
                ref = file_layout.build_ref(
                    "sales_invoice",
                    date=invoice.issue_date,
                    invoice_id=invoice.id,
                    invoice_number=invoice.invoice_number,
                    customer_name=cust_name,
                    ext=clean_ext,
                )
                file_layout.save_file(ctx.entry.data, ref)
                att.storage_ref = ref
                self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        try:
            self.audit.log(
                "invoice.created", ctx.actor.email, "invoice", invoice.id,
                f"draft; imported from batch {ctx.batch_id} row {ctx.row.get('row_ref')}",
            )
        except Exception:
            pass
        if data["pay"]:
            try:
                self._issue_and_pay(ctx, invoice.id, data["pay"])
            except Exception as e:
                self.db.rollback()
                detail = getattr(e, "detail", None)
                reason = detail.get("message") if isinstance(detail, dict) else detail
                raise HTTPException(status_code=409, detail=(
                    f"Invoice {data['invoice_number']} was created, but its payment was not recorded"
                    f"{f': {reason}' if reason else ''}. Record the payment on the invoice"))
        return invoice.id

    def _issue_and_pay(self, ctx: RowContext, invoice_id: int, pay: dict) -> None:
        actor = ctx.actor.email
        self.service.send_invoice(invoice_id, actor=actor)
        account = pay["account"]
        if not pay["match"].isdigit():
            account_type = (account.account_type or "bank").lower()
            self.service.record_payment(invoice_id, PaymentCreate(
                direction="incoming", amount=pay["received"], currency=account.currency, payment_date=pay["date"],
                bank_account_id=account.id, reference=pay["reference"], withheld_amount=pay["withheld"],
                method="cash" if account_type == "cash" else "bank_transfer",
            ), actor=actor)
            return

        # The money is already in the ledger: the receipt takes that row (and its date), so no balance moves
        tx = self.db.get(LedgerTransactionDB, int(pay["match"]))
        if tx is None or tx.linked_invoice_id:
            raise HTTPException(status_code=409, detail=f"Ledger #{pay['match']} is no longer free")
        invoice, payment = SettlementService(self.db).settle_invoice(
            invoice_id=invoice_id, amount=pay["received"], payment_date=tx.date, bank_account_id=account.id,
            reference=pay["reference"] or tx.reference or "", withheld_amount=pay["withheld"],
        )
        payment.created_by = actor
        payment.ledger_transaction_id = tx.id
        customer = self.db.get(CustomerDB, invoice.customer_id)
        category = self.db.query(TransactionCategoryDB).filter(TransactionCategoryDB.name == "Revenue").first()
        tx.linked_invoice_id = invoice.id
        tx.source = "invoice_payment"
        tx.category_id = category.id if category else tx.category_id
        tx.customer_id = customer.id
        tx.payee_type, tx.payee_id, tx.payee_name = "customer", customer.id, customer.name
        tx.revenue_source_id = revenue.invoice_source_id(self.db)
        tx.product_id = None  # the invoice's lines carry the product now
        self.db.commit()
        try:
            self.audit.log("invoice.payment_recorded", actor, "invoice", invoice.id,
                           f"payment #{payment.id}; amount: {payment.amount}; linked existing ledger row #{tx.id}")
        except Exception:
            pass


register_importer("invoices", lambda db, actor: InvoicesImporter(db, actor))
