"""
be/finance/services/invoices_service.py
Business logic and validation for Sales Invoices and incoming Payments.
"""
import logging
import os
from typing import List, Optional
from fastapi import HTTPException, UploadFile, status

from config import Config
from finance import invoice_status as inv_status
from finance import revenue
from finance.contract_ref import cancellation, contract_ref
from finance.import_archive import detect_content_type
from finance.repositories.invoices_repository import InvoicesRepository
from finance.schemas import (
    SalesInvoiceCreate,
    SalesInvoiceUpdate,
    SalesInvoiceResponse,
    SalesInvoiceLineResponse,
    InvoiceAttachmentResponse,
    PaymentCreate,
    PaymentResponse,
    BulkProductInvoice,
    BulkProductRequest,
    BulkProductResponse,
    InvoiceProductsUpdate,
)
from finance.models import CustomerDB, SalesInvoiceDB, PaymentDB, FinanceBankAccountDB, BillingRequestDB
from finance.services.attachment_refs import ref_taken_by_other
from finance.services.vat_statutory_sync import sync_vat_obligation_safely
from models_db import UserDB


from datetime import datetime, date

import file_layout

VALID_INVOICE_STATUSES = inv_status.LIST_FILTERS  # list filters; only the five real statuses are ever stored
VALID_PAYMENT_METHODS = {"bank_transfer", "cash", "card", "other"}
VALID_DIRECTIONS = {"incoming", "outgoing"}
VALID_REVENUE_CHANNELS = {
    "local_egp",
    "overseas_usd",
    "cash",
    "intercompany_transfer_us",
    "other",
}
MAX_ATTACHMENT_BYTES = 15 * 1024 * 1024

logger = logging.getLogger(__name__)


class InvoicesService:
    def __init__(self, repo: InvoicesRepository, audit=None):
        self.repo = repo
        self.audit = audit

    def _audit(self, action: str, actor: Optional[str], invoice_id: int, details: str = "") -> None:
        """One activity entry per invoice action, written after the action is committed (best effort)."""
        if not self.audit:
            return
        try:
            self.audit.log(action, actor or "user", "invoice", invoice_id, details)
        except Exception:
            pass

    def _validate_routing_and_channel(self, expected_bank_account_id: Optional[int], revenue_channel: Optional[str]):
        if revenue_channel and revenue_channel not in VALID_REVENUE_CHANNELS:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid revenue_channel '{revenue_channel}'. Must be one of: {', '.join(sorted(VALID_REVENUE_CHANNELS))}",
            )
        if expected_bank_account_id is not None:
            bank_acc = self.repo.db.query(FinanceBankAccountDB).filter(FinanceBankAccountDB.id == expected_bank_account_id).first()
            if not bank_acc:
                raise HTTPException(
                    status_code=404,
                    detail=f"Expected bank account {expected_bank_account_id} not found",
                )
            if not bank_acc.is_active:
                raise HTTPException(
                    status_code=400,
                    detail=f"Expected bank account '{bank_acc.account_name}' is inactive",
                )

    # ------------------------------------------------------------------
    # Serialization helpers
    # ------------------------------------------------------------------
    def _invoice_to_response(self, invoice: SalesInvoiceDB) -> SalesInvoiceResponse:
        lines = [
            SalesInvoiceLineResponse(
                id=ln.id,
                invoice_id=ln.invoice_id,
                description=ln.description,
                quantity=ln.quantity,
                unit_price=ln.unit_price,
                line_total=ln.line_total,
                product_id=ln.product_id,
                product_name=ln.product.name if ln.product else None,
            )
            for ln in (invoice.lines or [])
        ]
        customer_name = invoice.customer.name if invoice.customer else None
        customer_email = invoice.customer.contact_email if invoice.customer else None
        expected_acc_name = (
            invoice.expected_bank_account.account_name
            if getattr(invoice, "expected_bank_account", None)
            else None
        )
        has_discrepancy = False
        if invoice.expected_bank_account_id:
            for p in (invoice.payments or []):
                if p.bank_account_id and p.bank_account_id != invoice.expected_bank_account_id:
                    has_discrepancy = True
                    break

        paid_sum = 0.0
        for p in (invoice.payments or []):
            if getattr(p, "is_reversed", False):
                continue
            if (p.amount or 0) > 0 and (p.direction == "incoming" or not p.direction):
                paid_sum += p.amount
        paid_sum = round(paid_sum, 2)
        withheld_total = round(sum(
            float(getattr(p, "withheld_amount", 0.0) or 0.0)
            for p in (invoice.payments or [])
            if not getattr(p, "is_reversed", False) and (p.direction == "incoming" or not p.direction)
        ), 2)
        total = round(invoice.total or 0.0, 2)
        balance = max(0.0, round(total - paid_sum - withheld_total, 2))
        wht_amount = inv_status.withholding_amount(invoice.subtotal, invoice.withholding_tax_rate)

        # Overdue is a flag (D-022): due date passed while the invoice is Sent or Partially paid
        is_overdue = inv_status.is_overdue(invoice.status, invoice.due_date)
        days_overdue = 0
        if is_overdue:
            days_overdue = (datetime.utcnow().date() - datetime.strptime(str(invoice.due_date)[:10], "%Y-%m-%d").date()).days

        if invoice.status == inv_status.VOID:
            payment_status = "unpaid"
            next_action = "Archived (Voided)"
        elif invoice.status == inv_status.DRAFT:
            payment_status = "unpaid"
            next_action = "Review & Send to Customer"
        elif balance <= 0:
            payment_status = "paid"
            next_action = "Completed (Paid in Full)"
        elif is_overdue:
            payment_status = "partially_paid" if paid_sum > 0 else "unpaid"
            next_action = f"Send Payment Reminder ({days_overdue}d overdue)"
        elif paid_sum > 0:
            payment_status = "partially_paid"
            next_action = "Collect Remaining Balance"
        else:
            payment_status = "unpaid"
            next_action = "Awaiting Due Date / Payment"

        return SalesInvoiceResponse(
            id=invoice.id,
            customer_id=invoice.customer_id,
            customer_name=customer_name,
            customer_email=customer_email,
            invoice_number=invoice.invoice_number,
            issue_date=invoice.issue_date,
            due_date=invoice.due_date,
            status=invoice.status,
            void_reason=invoice.void_reason,
            voided_by=invoice.voided_by,
            voided_at=invoice.voided_at,
            currency=invoice.currency,
            expected_bank_account_id=invoice.expected_bank_account_id,
            expected_bank_account_name=expected_acc_name,
            revenue_channel=invoice.revenue_channel,
            has_bank_discrepancy=has_discrepancy,
            subtotal=invoice.subtotal,
            vat_rate=invoice.vat_rate or 0.0,
            withholding_tax_rate=invoice.withholding_tax_rate or 0.0,
            tax_amount=invoice.tax_amount,
            total=invoice.total,
            amount_paid=paid_sum,
            withheld_total=withheld_total,
            withholding_amount=wht_amount,
            expected_to_receive=round(total - wht_amount, 2),
            balance=balance,
            is_overdue=is_overdue,
            days_overdue=days_overdue,
            payment_status=payment_status,
            next_action=next_action,
            notes=invoice.notes,
            payment_link=invoice.payment_link,
            created_at=invoice.created_at,
            attachment_count=len(invoice.attachments or []),
            has_scan=bool(invoice.attachments),
            lines=lines,
        )

    def _add_contracts(self, responses: List[SalesInvoiceResponse]) -> List[SalesInvoiceResponse]:
        """The "From Contracts" mark (BIL-2a). With the platform link off Finance shows nothing of Contracts."""
        if Config.PLATFORM_LINK_ENABLED and responses:
            rows = (self.repo.db.query(BillingRequestDB)
                    .filter(BillingRequestDB.invoice_id.in_([r.id for r in responses]))
                    .order_by(BillingRequestDB.id).all())
            # Several contracts may share a linked invoice (BIL-3d): one that still holds it speaks for it, and the
            # others are named beside it.
            refs = {}
            for row in sorted(rows, key=lambda row: row.state != "drafted"):
                if row.invoice_id not in refs:
                    refs[row.invoice_id] = contract_ref(row) | {"also": []}
                elif row.state == "drafted" and row.agreement_number not in (
                        refs[row.invoice_id]["agreement_number"], *refs[row.invoice_id]["also"]):
                    refs[row.invoice_id]["also"].append(row.agreement_number)
            # A cancelled contract is flagged whichever of them it is, and named (BIL-3d)
            for row in rows:
                ref = refs[row.invoice_id]
                if row.state == "drafted" and row.cancelled_at is not None and not ref["cancelled"]:
                    ref["cancelled"] = cancellation(row) | {"agreement_number": row.agreement_number}
            for ref in refs.values():
                if ref["also"] and ref["cancelled"]:
                    ref["cancelled"].setdefault("agreement_number", ref["agreement_number"])
            voiders = {r.voided_by for r in responses if r.id in refs and r.voided_by}
            names = dict(self.repo.db.query(UserDB.email, UserDB.name).filter(UserDB.email.in_(voiders)).all()) if voiders else {}
            for response in responses:
                response.contract = refs.get(response.id)
                if response.contract is not None:
                    response.contract["voided_by_name"] = names.get(response.voided_by) or ""
        return responses

    def _from_contracts(self, invoice_id: int) -> bool:
        """Whether a Contracts request made this invoice. A property of the data, so it holds with the link off too."""
        return (self.repo.db.query(BillingRequestDB.id)
                .filter(BillingRequestDB.invoice_id == invoice_id).first()) is not None

    def _made_for_contracts(self, invoice_ids: List[int]) -> set:
        """Invoices a Contracts request made: their products come from the request. A linked earlier invoice is not one."""
        if not invoice_ids:
            return set()
        rows = (self.repo.db.query(BillingRequestDB.invoice_id)
                .filter(BillingRequestDB.invoice_id.in_(invoice_ids), BillingRequestDB.kind != "existing_invoice").all())
        return {row[0] for row in rows}

    @staticmethod
    def _line_amounts_changed(invoice: SalesInvoiceDB, new_lines: List[dict]) -> bool:
        """_lines_changed also compares quantity and price only; a line total can be sent apart from them."""
        def total(row):
            given = row.get("line_total") or row.get("quantity", 1.0) * row.get("unit_price", 0.0)
            return round(float(given), 4)

        return sorted(map(total, new_lines)) != sorted(round(float(ln.line_total or 0), 4) for ln in invoice.lines or [])

    def _payment_to_response(self, payment: PaymentDB) -> PaymentResponse:
        bank_name = (
            payment.bank_account.account_name
            if payment.bank_account
            else None
        )
        account_discrepancy = False
        exp_id = None
        exp_name = None
        if payment.sales_invoice and payment.sales_invoice.expected_bank_account_id:
            exp_id = payment.sales_invoice.expected_bank_account_id
            if payment.sales_invoice.expected_bank_account:
                exp_name = payment.sales_invoice.expected_bank_account.account_name
            if payment.bank_account_id != exp_id:
                account_discrepancy = True

        return PaymentResponse(
            id=payment.id,
            direction=payment.direction,
            related_invoice_id=payment.related_invoice_id,
            related_bill_id=payment.related_bill_id,
            amount=payment.amount,
            withheld_amount=payment.withheld_amount or 0.0,
            currency=payment.currency,
            payment_date=payment.payment_date,
            bank_account_id=payment.bank_account_id,
            bank_account_name=bank_name,
            account_discrepancy=account_discrepancy,
            expected_bank_account_id=exp_id,
            expected_bank_account_name=exp_name,
            method=payment.method,
            reference=payment.reference or "",
            is_reversed=getattr(payment, "is_reversed", False),
            reversed_at=payment.reversed_at,
            reversed_by=payment.reversed_by,
            reversal_reason=payment.reversal_reason,
            reversal_date=payment.reversal_date,
            reversal_kind=payment.reversal_kind,
            paid_by=payment.paid_by,
            stripe_fee=payment.fee_ledger_transaction.amount if payment.fee_ledger_transaction else None,
            created_at=payment.created_at,
        )

    # ------------------------------------------------------------------
    # Invoice CRUD
    # ------------------------------------------------------------------
    def list_invoices(
        self,
        status: Optional[str] = None,
        customer_id: Optional[int] = None,
        search: Optional[str] = None,
        currency: Optional[str] = None,
        revenue_channel: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        due_date_from: Optional[str] = None,
        due_date_to: Optional[str] = None,
        payment_state: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> List[SalesInvoiceResponse]:
        if status and status.lower() not in VALID_INVOICE_STATUSES:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid status '{status}'. Must be one of: {', '.join(sorted(VALID_INVOICE_STATUSES))}",
            )
        invoices = self.repo.list_all(
            status=status,
            customer_id=customer_id,
            search=search,
            currency=currency,
            revenue_channel=revenue_channel,
            date_from=date_from,
            date_to=date_to,
            due_date_from=due_date_from,
            due_date_to=due_date_to,
            limit=limit,
            offset=offset,
        )
        responses = self._add_contracts([self._invoice_to_response(inv) for inv in invoices])

        if payment_state and payment_state != "all":
            ps = payment_state.lower().strip()
            responses = [r for r in responses if r.payment_status == ps]
        return responses

    def get_invoice(self, invoice_id: int) -> SalesInvoiceResponse:
        invoice = self.repo.get_by_id(invoice_id)
        if not invoice:
            raise HTTPException(status_code=404, detail=f"Invoice {invoice_id} not found")
        return self._add_contracts([self._invoice_to_response(invoice)])[0]

    def create_invoice(
        self, payload: SalesInvoiceCreate, import_batch_id: Optional[int] = None, actor: Optional[str] = None,
        commit: bool = True,
    ) -> SalesInvoiceResponse:
        """`commit=False` puts the invoice in the caller's transaction (billing requests, BIL-1c); the caller then also
        writes its activity entry, once the transaction is saved."""
        if payload.issue_date and payload.due_date and payload.due_date < payload.issue_date:
            raise HTTPException(
                status_code=400,
                detail="Due date cannot precede issue date.",
            )

        self._validate_routing_and_channel(payload.expected_bank_account_id, payload.revenue_channel)

        existing = self.repo.get_by_number(payload.invoice_number)
        if existing:
            raise HTTPException(
                status_code=400,
                detail=f"Invoice number '{payload.invoice_number}' is already in use",
            )

        data = payload.model_dump(exclude={"lines"}) if hasattr(payload, "model_dump") else payload.dict(exclude={"lines"})
        lines_data = [
            (ln.model_dump() if hasattr(ln, "model_dump") else ln.dict())
            for ln in payload.lines
        ]
        if import_batch_id is not None:
            data["import_batch_id"] = import_batch_id  # set by the bulk importer only (D-033)
        data["created_by"] = actor
        invoice = self.repo.create(data, lines_data, commit=commit)
        if commit:
            self._audit("invoice.created", actor, invoice.id, f"invoice {invoice.invoice_number}")
        return self._invoice_to_response(invoice)

    # ------------------------------------------------------------------
    # Files (D-033, I4): stored by the bulk importer or uploaded by hand
    # ------------------------------------------------------------------
    def list_attachments(self, invoice_id: int) -> List[InvoiceAttachmentResponse]:
        if not self.repo.get_by_id(invoice_id):
            raise HTTPException(status_code=404, detail=f"Invoice {invoice_id} not found")
        return [self._attachment_response(a) for a in self.repo.list_attachments(invoice_id)]

    @staticmethod
    def _attachment_response(a) -> InvoiceAttachmentResponse:
        return InvoiceAttachmentResponse(
            id=a.id, invoice_id=a.sales_invoice_id, file_name=a.file_name, file_size=a.file_size or 0,
            mime_type=a.mime_type or "application/octet-stream", uploaded_at=a.uploaded_at, uploaded_by=a.uploaded_by,
        )

    def _require_open_for_files(self, invoice_id: int) -> SalesInvoiceDB:
        """Files can change on a draft or an issued invoice (they are not money fields), not on a voided one."""
        invoice = self.repo.get_by_id(invoice_id)
        if not invoice:
            raise HTTPException(status_code=404, detail=f"Invoice {invoice_id} not found")
        if invoice.status == inv_status.VOID:
            raise HTTPException(
                status_code=409,
                detail={"code": "invoice_void", "message": "Cannot change the files of a voided invoice"},
            )
        return invoice

    def upload_attachments(
        self, invoice_id: int, files: List[UploadFile], actor: Optional[str] = None
    ) -> List[InvoiceAttachmentResponse]:
        invoice = self._require_open_for_files(invoice_id)
        if not files:
            raise HTTPException(status_code=400, detail="At least one file is required")
        # Every file is checked before any is stored, so a bad one does not leave a partial upload
        payloads = []
        for f in files:
            name = os.path.basename((f.filename or "").replace("\\", "/"))[-200:]
            if not name:
                raise HTTPException(status_code=400, detail="A file name is required")
            content = f.file.read(MAX_ATTACHMENT_BYTES + 1)
            if not content:
                raise HTTPException(status_code=400, detail=f"Uploaded file '{name}' cannot be empty.")
            if len(content) > MAX_ATTACHMENT_BYTES:
                raise HTTPException(status_code=413, detail=f"File '{name}' exceeds the 15 MB limit.")
            kind = detect_content_type(content[:16])
            if not kind:
                raise HTTPException(status_code=400, detail=f"File '{name}' is not a PDF or an image.")
            payloads.append((name, content, kind))

        customer_name = invoice.customer.name if invoice.customer else "customer"
        created = []
        for name, content, kind in payloads:
            att = self.repo.add_attachment(
                invoice_id=invoice_id, file_name=name, file_size=len(content),
                mime_type="application/pdf" if kind == "pdf" else f"image/{kind}",
                storage_ref="pending", uploaded_by=actor,
            )
            try:
                ref = file_layout.build_ref(
                    "sales_invoice", date=invoice.issue_date, invoice_id=invoice.id,
                    invoice_number=invoice.invoice_number, customer_name=customer_name,
                    ext="jpg" if kind == "jpeg" else kind,
                )
                ref = file_layout.dedupe_ref(ref, ref_taken_by_other(self.repo.db, att.id))
                file_layout.save_file(content, ref)
                att.storage_ref = ref
                self.repo.db.commit()
            except Exception:
                self.repo.db.rollback()
                self.repo.delete_attachment(att)  # no row without its file
                raise
            self._audit("invoice.file_added", actor, invoice_id, name)
            created.append(self._attachment_response(att))
        return created

    def delete_attachment(self, invoice_id: int, attachment_id: int, actor: Optional[str] = None) -> None:
        self._require_open_for_files(invoice_id)
        att = self.repo.get_attachment(invoice_id, attachment_id)
        if not att:
            raise HTTPException(status_code=404, detail=f"Attachment {attachment_id} not found for invoice {invoice_id}")
        name, ref = att.file_name, att.storage_ref
        shared = ref_taken_by_other(self.repo.db, att.id)(ref)
        self.repo.delete_attachment(att)
        if ref and not shared:
            try:
                file_layout.delete_file(ref)
            except (OSError, ValueError):
                logger.warning("Could not delete the file of invoice attachment %s", attachment_id)
        self._audit("invoice.file_removed", actor, invoice_id, name)

    def get_attachment_file(self, invoice_id: int, attachment_id: int):
        if not self.repo.get_by_id(invoice_id):
            raise HTTPException(status_code=404, detail=f"Invoice {invoice_id} not found")
        att = self.repo.get_attachment(invoice_id, attachment_id)
        if not att:
            raise HTTPException(status_code=404, detail=f"Attachment {attachment_id} not found for invoice {invoice_id}")
        try:
            file_path = file_layout.resolve_path(att.storage_ref, must_exist=True)
        except (FileNotFoundError, ValueError):
            raise HTTPException(status_code=404, detail="Attachment file not found on disk")
        return file_path, att.file_name, att.mime_type or "application/octet-stream"

    @staticmethod
    def _lines_changed(invoice: SalesInvoiceDB, new_lines: List[dict]) -> bool:
        def norm(rows):
            return sorted(
                (str(r["description"]).strip(), round(float(r.get("quantity", 1.0)), 4), round(float(r.get("unit_price", 0.0)), 4), r.get("product_id") or 0)
                for r in rows
            )
        current = [
            {"description": ln.description, "quantity": ln.quantity, "unit_price": ln.unit_price, "product_id": ln.product_id}
            for ln in (invoice.lines or [])
        ]
        return norm(current) != norm(new_lines)

    def update_invoice(self, invoice_id: int, payload: SalesInvoiceUpdate, actor: Optional[str] = None) -> SalesInvoiceResponse:
        self.repo.lock(invoice_id)
        invoice = self.repo.get_by_id(invoice_id)
        if not invoice:
            raise HTTPException(status_code=404, detail=f"Invoice {invoice_id} not found")

        if invoice.status == inv_status.VOID:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "invoice_void",
                    "message": "Cannot update a voided invoice",
                    "current_status": invoice.status,
                    "allowed_actions": inv_status.allowed_actions(invoice.status),
                },
            )

        effective_issue = payload.issue_date or invoice.issue_date
        effective_due = payload.due_date or invoice.due_date
        if effective_issue and effective_due and effective_due < effective_issue:
            raise HTTPException(
                status_code=400,
                detail="Due date cannot precede issue date.",
            )

        lines_data = None
        if payload.lines is not None:
            lines_data = [
                (ln.model_dump() if hasattr(ln, "model_dump") else ln.dict())
                for ln in payload.lines
            ]

        # Once issued, identity and money fields are locked: void and reissue to correct (D-022).
        # Resending an unchanged value is not an error; only a change is refused.
        if invoice.status != inv_status.DRAFT:
            changed = []
            if payload.customer_id is not None and payload.customer_id != invoice.customer_id:
                changed.append("customer_id")
            if payload.currency is not None and payload.currency.upper() != (invoice.currency or "").upper():
                changed.append("currency")
            if payload.invoice_number is not None and payload.invoice_number.strip() != invoice.invoice_number:
                changed.append("invoice_number")
            if payload.issue_date is not None and payload.issue_date != invoice.issue_date:
                changed.append("issue_date")
            if payload.vat_rate is not None and round(float(payload.vat_rate), 4) != round(float(invoice.vat_rate or 0.0), 4):
                changed.append("vat_rate")
            if payload.withholding_tax_rate is not None and round(float(payload.withholding_tax_rate), 4) != round(float(invoice.withholding_tax_rate or 0.0), 4):
                changed.append("withholding_tax_rate")
            if lines_data is not None and self._lines_changed(invoice, lines_data):
                changed.append("lines")
            if changed:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "invoice_locked",
                        "message": f"{', '.join(changed)} cannot be changed once an invoice is issued. Void and reissue to correct.",
                        "current_status": invoice.status,
                        "locked_fields": changed,
                    },
                )

        # BIL-2a: a draft from Contracts keeps what Contracts asked for. To change it, Finance refuses the request.
        keeps_request = invoice.status == inv_status.DRAFT and self._from_contracts(invoice_id)
        if keeps_request:
            changed = []
            if payload.customer_id is not None and payload.customer_id != invoice.customer_id:
                changed.append("customer_id")
            if payload.currency is not None and payload.currency.upper() != (invoice.currency or "").upper():
                changed.append("currency")
            if lines_data is not None and (self._lines_changed(invoice, lines_data)
                                           or self._line_amounts_changed(invoice, lines_data)):
                changed.append("lines")
            if changed:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "contract_locked",
                        "message": f"{', '.join(changed)} come from the contract and cannot be changed. Refuse the request to change them.",
                        "current_status": invoice.status,
                        "locked_fields": changed,
                    },
                )

        if payload.invoice_number and payload.invoice_number.strip() != invoice.invoice_number:
            existing = self.repo.get_by_number(payload.invoice_number.strip())
            if existing and existing.id != invoice_id:
                raise HTTPException(status_code=400, detail=f"Invoice number '{payload.invoice_number}' already in use")

        self._validate_routing_and_channel(payload.expected_bank_account_id, payload.revenue_channel)

        data = payload.model_dump(exclude_unset=True, exclude={"lines"}) if hasattr(payload, "model_dump") else payload.dict(exclude_unset=True, exclude={"lines"})
        if invoice.status != inv_status.DRAFT:
            # Locked fields were verified unchanged above; do not rewrite them (or the lines)
            for key in ("customer_id", "currency", "invoice_number", "issue_date", "vat_rate", "withholding_tax_rate"):
                data.pop(key, None)
            lines_data = None
        elif keeps_request:
            data.pop("customer_id", None)
            data.pop("currency", None)
            lines_data = None

        updated = self.repo.update(invoice_id, data, lines_data)
        edited = sorted(data.keys()) + (["lines"] if lines_data is not None else [])
        self._audit("invoice.updated", actor, invoice_id, "fields: " + ", ".join(edited) if edited else "no field changed")
        return self._add_contracts([self._invoice_to_response(updated)])[0]

    # ------------------------------------------------------------------
    # Product tags (REV-S1): a label for reports, so it may change after issue. Nothing else does (D-022).
    # ------------------------------------------------------------------
    def set_line_products(self, invoice_id: int, payload: InvoiceProductsUpdate, actor: Optional[str] = None) -> SalesInvoiceResponse:
        invoice = self.repo.get_by_id(invoice_id)
        if not invoice:
            raise HTTPException(status_code=404, detail=f"Invoice {invoice_id} not found")
        if invoice.status == inv_status.VOID:
            raise HTTPException(status_code=409, detail={"code": "invoice_void", "message": "Cannot update a voided invoice"})
        if self._made_for_contracts([invoice_id]):
            raise HTTPException(status_code=409, detail={
                "code": "invoice_from_contracts", "message": "The products of an invoice made from Contracts come from the contract"})
        lines = {ln.id: ln for ln in invoice.lines}
        changes = []
        for item in payload.lines:
            line = lines.get(item.line_id)
            if not line:
                raise HTTPException(status_code=404, detail=f"Line {item.line_id} is not on invoice {invoice_id}")
            if item.product_id == line.product_id:
                continue
            if item.product_id is not None:
                revenue.taggable_product(self.repo.db, item.product_id)
            changes.append((line, item.product_id))
        notes = []
        for line, product_id in changes:
            notes.append(f"line #{line.id}: product {line.product_id or 'none'} -> {product_id or 'none'}")
            line.product_id = product_id
        if changes:
            self.repo.db.commit()
            self.repo.db.refresh(invoice)
            self._audit("invoice.products_set", actor, invoice_id, "; ".join(notes))
        return self._invoice_to_response(invoice)

    def bulk_set_product(self, payload: BulkProductRequest, actor: Optional[str] = None) -> BulkProductResponse:
        """One product on the lines of a customer's invoices (void ones excluded). Previews unless `apply`."""
        db = self.repo.db
        revenue.taggable_product(db, payload.product_id)
        if not db.query(CustomerDB.id).filter(CustomerDB.id == payload.customer_id).first():
            raise HTTPException(status_code=404, detail=f"Customer {payload.customer_id} not found")
        invoices = (
            db.query(SalesInvoiceDB)
            .filter(SalesInvoiceDB.customer_id == payload.customer_id, SalesInvoiceDB.status != inv_status.VOID)
            .order_by(SalesInvoiceDB.issue_date, SalesInvoiceDB.id)
            .all()
        )
        from_contracts = self._made_for_contracts([i.id for i in invoices])
        found, changes = [], []
        for invoice in (i for i in invoices if i.id not in from_contracts):
            lines = [
                ln for ln in invoice.lines
                if ln.product_id != payload.product_id and (ln.product_id is None or not payload.only_untagged)
            ]
            if not lines:
                continue
            changes.append((invoice, lines))
            found.append(BulkProductInvoice(
                invoice_id=invoice.id, invoice_number=invoice.invoice_number, issue_date=invoice.issue_date,
                status=invoice.status, currency=invoice.currency, line_count=len(lines),
                amount=round(sum(float(ln.line_total or 0.0) for ln in lines), 2),
            ))
        if payload.apply and changes:
            notes = []
            for invoice, lines in changes:
                notes.append((invoice.id, "; ".join(
                    f"line #{ln.id}: product {ln.product_id or 'none'} -> {payload.product_id}" for ln in lines)))
                for line in lines:
                    line.product_id = payload.product_id
            db.commit()
            for invoice_id, details in notes:
                self._audit("invoice.products_set", actor, invoice_id, details)
        return BulkProductResponse(
            applied=payload.apply, invoice_count=len(found), line_count=sum(i.line_count for i in found), invoices=found,
        )

    def send_invoice(self, invoice_id: int, actor: Optional[str] = None) -> SalesInvoiceResponse:
        self.repo.lock(invoice_id)  # a refusal or a void of the same invoice waits, then sees what this saved
        invoice = self.repo.get_by_id(invoice_id)
        if not invoice:
            raise HTTPException(status_code=404, detail=f"Invoice {invoice_id} not found")
        try:
            target = inv_status.next_status("send", invoice.status)
        except inv_status.InvalidInvoiceTransition as e:
            raise HTTPException(status_code=409, detail=e.detail())
        # Sending is the only way out of Draft: receipts and statement matching take issued invoices only
        if inv_status.is_draft_number(invoice.invoice_number):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "draft_number",
                    "message": "Give the invoice its own number before you send it: a DRAFT- number cannot be issued.",
                    "current_status": invoice.status,
                },
            )

        updated = self.repo.set_status(invoice_id, target, {"sent_by": actor, "sent_at": datetime.utcnow()})
        self._audit("invoice.sent", actor, invoice_id, f"invoice {updated.invoice_number}")
        # D-060: an issued invoice's VAT is owed, so it joins the month's sales-tax obligation
        notice = sync_vat_obligation_safely(self.repo.db, updated)
        resp = self._invoice_to_response(updated)
        resp.vat_obligation_notice = notice
        return resp

    def void_invoice(self, invoice_id: int, reason: Optional[str] = None, actor: Optional[str] = None) -> SalesInvoiceResponse:
        self.repo.lock(invoice_id)  # a receipt of the same invoice waits, so its receipts are counted as they are now
        invoice = self.repo.get_by_id(invoice_id)
        if not invoice:
            raise HTTPException(status_code=404, detail=f"Invoice {invoice_id} not found")
        if invoice.status in (inv_status.PAID, inv_status.PARTIALLY_PAID) or self.repo.count_unreversed_receipts(invoice_id) > 0:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "has_unreversed_receipts",
                    "message": "Cannot void an invoice that has unreversed receipts. Reverse the receipts first.",
                    "current_status": invoice.status,
                    "allowed_actions": inv_status.allowed_actions(invoice.status),
                },
            )
        try:
            target = inv_status.next_status("void", invoice.status)
        except inv_status.InvalidInvoiceTransition as e:
            raise HTTPException(status_code=409, detail=e.detail())

        voided = self.repo.set_status(
            invoice_id,
            target,
            {
                "void_reason": reason.strip() if reason and reason.strip() else None,
                "voided_by": actor,
                "voided_at": datetime.utcnow(),
            },
        )
        self._audit("invoice.voided", actor, invoice_id, f"reason: {reason.strip()}" if reason and reason.strip() else "")
        notice = sync_vat_obligation_safely(self.repo.db, voided)  # D-060: a void takes its VAT back out
        resp = self._invoice_to_response(voided)
        resp.vat_obligation_notice = notice
        return resp

    # ------------------------------------------------------------------
    # Payment (incoming) on an invoice
    # ------------------------------------------------------------------
    def list_payments(self, invoice_id: int) -> List[PaymentResponse]:
        invoice = self.repo.get_by_id(invoice_id)
        if not invoice:
            raise HTTPException(status_code=404, detail=f"Invoice {invoice_id} not found")
        payments = self.repo.list_payments(invoice_id)
        return [self._payment_to_response(p) for p in payments]

    def record_payment(self, invoice_id: int, payload: PaymentCreate, actor: Optional[str] = None) -> PaymentResponse:
        invoice = self.repo.get_by_id(invoice_id)
        if not invoice:
            raise HTTPException(status_code=404, detail=f"Invoice {invoice_id} not found")

        if payload.direction != "incoming":
            raise HTTPException(status_code=400, detail="Invoice payments must be direction=incoming")

        if payload.method not in VALID_PAYMENT_METHODS:
            raise HTTPException(status_code=400, detail=f"Invalid payment method '{payload.method}'")

        data = payload.model_dump() if hasattr(payload, "model_dump") else payload.dict()
        data["related_invoice_id"] = invoice_id  # always tie to this invoice
        data["created_by"] = actor

        try:
            payment = self.repo.record_payment(data)
        except inv_status.InvalidInvoiceTransition as e:
            self.repo.db.rollback()
            raise HTTPException(status_code=409, detail=e.detail())
        except inv_status.ReceiptError as e:
            self.repo.db.rollback()
            raise HTTPException(status_code=400, detail=e.detail())
        except ValueError as e:
            self.repo.db.rollback()
            raise HTTPException(status_code=400, detail=str(e))

        details = f"payment #{payment.id}; amount: {payment.amount}; received: {payment.payment_date}"
        if payment.paid_by:
            details += f"; paid by: {payment.paid_by}"
        if payment.fee_ledger_transaction:
            details += f"; stripe fee: {payment.fee_ledger_transaction.amount}; fee ledger row #{payment.fee_ledger_transaction_id}"
        self._audit("invoice.payment_recorded", actor, invoice_id, details)
        return self._payment_to_response(payment)

    def reverse_payment(
        self, invoice_id: int, payment_id: int, reason: Optional[str] = None, actor: Optional[str] = None,
        reversal_date: Optional[str] = None, reversal_kind: Optional[str] = None,
    ) -> PaymentResponse:
        """Reverse a receipt as of `reversal_date` (default today) as a `refund` or a `correction` (default); INV-REFUND-1."""
        invoice = self.repo.get_by_id(invoice_id)
        if not invoice:
            raise HTTPException(status_code=404, detail=f"Invoice {invoice_id} not found")

        try:
            reversed_payment = self.repo.reverse_payment(
                invoice_id, payment_id, reason=reason, reversed_by=actor,
                reversal_date=reversal_date, reversal_kind=reversal_kind,
            )
        except LookupError as e:
            self.repo.db.rollback()
            raise HTTPException(status_code=404, detail=str(e))
        except inv_status.InvalidInvoiceTransition as e:
            self.repo.db.rollback()
            raise HTTPException(status_code=409, detail=e.detail())
        except inv_status.ReceiptError as e:
            self.repo.db.rollback()
            raise HTTPException(status_code=409 if e.code == "period_closed" else 400, detail=e.detail())
        except ValueError as e:
            self.repo.db.rollback()
            raise HTTPException(status_code=400, detail=str(e))

        self._audit_reversal(invoice_id, reversed_payment, actor, reason)
        return self._payment_to_response(reversed_payment)

    def _audit_reversal(self, invoice_id: int, payment, actor: Optional[str], reason: Optional[str]) -> None:
        """One activity entry per reversal, written after the reversal is committed (best effort, like the bill entries)."""
        if not self.audit:
            return
        details = (
            f"payment #{payment.id}; kind: {payment.reversal_kind}; reversal_date: {payment.reversal_date}; "
            f"ledger row #{getattr(self.repo, 'last_reversal_ledger_id', None)}"
        )
        fee_row = getattr(self.repo, "last_fee_reversal_ledger_id", None)
        if fee_row:
            details += f"; fee ledger row #{fee_row}"
        if reason and reason.strip():
            details += f"; reason: {reason.strip()}"
        try:
            self.audit.log("invoice.payment_reversed", actor or "user", "invoice", invoice_id, details)
        except Exception:
            pass

    def send_reminder(self, invoice_id: int) -> dict:
        invoice = self.repo.get_by_id(invoice_id)
        if not invoice:
            raise HTTPException(status_code=404, detail=f"Invoice {invoice_id} not found")
        if invoice.status not in inv_status.OPEN_STATUSES:
            raise HTTPException(status_code=400, detail=f"Cannot send reminder for an invoice in '{invoice.status}' status")

        customer = invoice.customer
        email = customer.contact_email if customer else None
        if not email or not email.strip():
            raise HTTPException(
                status_code=400,
                detail="Customer has no contact email address on file. Please add an email address to the customer record before sending reminders.",
            )

        resp = self._invoice_to_response(invoice)
        return {
            "success": True,
            "message": f"Payment reminder successfully dispatched to {email.strip()}",
            "recipient": email.strip(),
            "invoice_number": invoice.invoice_number,
            "balance": resp.balance,
            "days_overdue": resp.days_overdue,
        }
