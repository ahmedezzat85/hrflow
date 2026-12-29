"""
be/finance/services/bills_service.py
Business logic and validation for Vendor Bills and outgoing Payments.
"""
import logging
import os
import uuid
import hashlib
import mimetypes
from datetime import datetime, date
from dataclasses import dataclass, field
from typing import Callable, FrozenSet, List, Optional, Tuple
from fastapi import HTTPException, status, UploadFile
from sqlalchemy.exc import IntegrityError

from finance.repositories.bills_repository import BillsRepository
from finance.storage_paths import ensure_dir, resolve_uploads_dir
import file_layout
from finance.schemas import (
    BillCreate,
    BillUpdate,
    BillResponse,
    BillLineResponse,
    BillDuplicateCheckRequest,
    BillDuplicateCheckResponse,
    BillDuplicateCandidate,
    BillNextNumberResponse,
    BillQueueCountsResponse,
    BillMoney,
    BillSummaryBucket,
    BillSummaryResponse,
    BillUploadResponse,
    BillUploadResult,
    BillApprovalRequest,
    BillScheduleRequest,
    BillCategoryQualityReportItem,
    BillCategoryQualityReportResponse,
    BillDocumentExtractionResponse,
    BillPaymentCreate,
    PaymentResponse,
    PaymentReversalRequest,
)
from finance.models import BillDB, PaymentDB, VendorDB
from finance.services.bill_extractor import BillPdfExtractor
from finance import bill_ids
from finance import vouchers
from finance import bill_status as bs
from finance import tax_status as tax
from finance import books
from finance.bill_payment_rules import BillPaymentError
from finance.bill_status import VALID_BILL_STATUSES, InvalidBillTransition
from finance import company_defaults as cd

logger = logging.getLogger(__name__)

VALID_DIRECTIONS = {"incoming", "outgoing"}


@dataclass(frozen=True)
class BillActor:
    """Who is acting on a bill: identity plus the permissions that decide approval and payment rules."""

    email: str
    is_super_admin: bool = False
    permissions: FrozenSet[str] = field(default_factory=frozenset)

    def can(self, key: str) -> bool:
        return self.is_super_admin or key in self.permissions


SYSTEM_ACTOR = BillActor(email="system", is_super_admin=True)

# Documents captured from a file rather than typed by a person start unreviewed (D-019, D-033)
UNREVIEWED_CAPTURE_SOURCES = ("upload", "ocr", "import")

BILL_UPLOADS_DIR = resolve_uploads_dir("BILL_UPLOADS_DIR", "finance_bills")


class BillsService:
    def __init__(self, repo: BillsRepository, audit=None):
        self.repo = repo
        self.audit = audit
        ensure_dir(BILL_UPLOADS_DIR)

    # ------------------------------------------------------------------
    # Serialization helpers
    # ------------------------------------------------------------------
    def _bill_to_response(
        self, bill: BillDB, placement: Optional[dict] = None, subscription_name: Optional[str] = None,
        charge_proof: Optional[tuple] = None,
    ) -> BillResponse:
        """`placement` and `subscription_name` are given by the list and single-read paths (Bills page); actions leave them empty.
        `charge_proof` is (file name, ref) of the document stored with the bill's subscription charge, shown when the bill has no file."""
        if subscription_name is not None and charge_proof is None and not bill.attachment_url and not bill.attachment_name:
            charge_proof = self.repo.charge_proofs_by_bill(bill.id).get(bill.id)
        shown_attachment_name = bill.attachment_name or (charge_proof[0] if charge_proof and not bill.attachment_url else None)
        lines = [
            BillLineResponse(
                id=ln.id,
                bill_id=ln.bill_id,
                description=ln.description,
                quantity=ln.quantity,
                unit_price=ln.unit_price,
                line_total=ln.line_total,
            )
            for ln in (bill.lines or [])
        ]
        vendor_name = bill.vendor.name if bill.vendor else None
        cat_name = bill.transaction_category.name if getattr(bill, "transaction_category", None) else bill.category
        paid = round(bill.amount_paid or 0.0, 2)
        remaining = max(0.0, round((bill.total or 0.0) - paid, 2))
        return BillResponse(
            id=bill.id,
            vendor_id=bill.vendor_id,
            vendor_name=vendor_name,
            bill_number=bill.bill_number,
            vendor_reference=bill.vendor_reference,
            category_id=bill.category_id,
            category=cat_name,
            category_name=cat_name,
            issue_date=bill.issue_date,
            due_date=bill.due_date,
            status=bill.status,
            is_overdue=bs.is_overdue(bill.status, bill.due_date),
            allowed_actions=bs.allowed_actions(bill.status),
            void_reason=bill.void_reason,
            voided_by=bill.voided_by,
            voided_at=bill.voided_at,
            currency=bill.currency,
            tax_status=bill.tax_status,
            subtotal=bill.subtotal,
            tax_amount=bill.tax_amount,
            total=bill.total,
            withholding_amount=round(float(bill.withholding_amount or 0.0), 2),
            net_payable=round((bill.total or 0.0) - float(bill.withholding_amount or 0.0), 2),
            remaining_balance=remaining,
            notes=bill.notes,
            capture_source=bill.capture_source or "manual",
            import_batch_id=bill.import_batch_id,
            extraction_confidence=bill.extraction_confidence,
            missing_fields=bill.missing_fields,
            department=bill.department,
            legal_entity=bill.legal_entity or cd.DEFAULT_BILL_LEGAL_ENTITY,
            attachment_url=bill.attachment_url,
            attachment_name=shown_attachment_name,
            file_fingerprint=bill.file_fingerprint,
            is_reviewed=bill.is_reviewed,
            is_duplicate_override=bill.is_duplicate_override,
            duplicate_override_reason=bill.duplicate_override_reason,
            created_by=bill.created_by,
            requires_approval=bill.requires_approval or False,
            approval_status=bill.approval_status,
            approved_by=bill.approved_by,
            voucher_number=bill.voucher_number,
            approved_at=bill.approved_at,
            approval_comment=bill.approval_comment,
            scheduled_payment_date=bill.scheduled_payment_date,
            amount_paid=paid,
            vendor_to_confirm=bool(bill.vendor_to_confirm),
            suggested_vendor_name=bill.suggested_vendor_name,
            created_at=bill.created_at,
            lines=lines,
            book=placement["book"] if placement else None,
            book_source=placement["source"] if placement else None,
            paid_from_account_name=placement["account_name"] if placement else None,
            is_subscription=subscription_name is not None,
            subscription_name=subscription_name,
        )

    def _bill_responses(self, bills: List[BillDB]) -> List[BillResponse]:
        """Responses with book placement and subscription link, built from two lookups for the whole list."""
        placements = books.bill_placements(self.repo.db, bills)
        sub_names = self.repo.subscription_names_by_bill()
        proofs = self.repo.charge_proofs_by_bill()
        return [self._bill_to_response(b, placements.get(b.id), sub_names.get(b.id), proofs.get(b.id)) for b in bills]

    def _payment_to_response(self, payment: PaymentDB) -> PaymentResponse:
        bank_name = (
            payment.bank_account.account_name
            if payment.bank_account
            else None
        )
        return PaymentResponse(
            id=payment.id,
            direction=payment.direction,
            related_invoice_id=payment.related_invoice_id,
            related_bill_id=payment.related_bill_id,
            amount=payment.amount,
            withheld_amount=float(payment.withheld_amount or 0.0),
            currency=payment.currency,
            payment_date=payment.payment_date,
            bank_account_id=payment.bank_account_id,
            bank_account_name=bank_name,
            method=payment.method,
            reference=payment.reference or "",
            is_reversed=payment.is_reversed,
            reversed_at=payment.reversed_at,
            reversed_by=payment.reversed_by,
            reversal_reason=payment.reversal_reason,
            created_at=payment.created_at,
        )

    # ------------------------------------------------------------------
    # Bill CRUD & AP Inbox
    # ------------------------------------------------------------------
    def list_bills(
        self,
        status: Optional[str] = None,
        queue: Optional[str] = None,
        vendor_id: Optional[int] = None,
        search: Optional[str] = None,
        has_attachment: Optional[bool] = None,
        limit: int = 50,
        offset: int = 0,
        overdue: Optional[bool] = None,
        book: Optional[str] = None,
        kind: Optional[str] = None,
        tax_status: Optional[str] = None,
    ) -> List[BillResponse]:
        if status and status not in VALID_BILL_STATUSES:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid status '{status}'. Must be one of: {', '.join(bs.BILL_STATUSES)}",
            )
        if kind is not None and kind not in ("subscription", "one_off"):
            raise HTTPException(status_code=400, detail="Invalid kind. Must be one of: subscription, one_off")
        if tax_status is not None and tax_status not in (*tax.TAX_STATUSES, tax.MISSING):
            raise HTTPException(status_code=400, detail="Invalid tax_status. Must be one of: taxable, non_taxable, missing")
        view = books.validate_view(book)
        restricts = view in (books.LOCAL, books.OVERSEAS)
        bills = self.repo.list_all(
            status=status,
            queue=queue,
            vendor_id=vendor_id,
            search=search,
            has_attachment=has_attachment,
            # a book is decided from payments, not a column, so it is applied before paging
            limit=None if restricts else limit,
            offset=0 if restricts else offset,
            overdue=overdue,
            kind=kind,
            tax_status=tax_status,
        )
        if restricts:
            placements = books.bill_placements(self.repo.db, bills)
            bills = [b for b in bills if placements[b.id]["book"] == view][offset:offset + limit]
        return self._bill_responses(bills)

    def get_queue_counts(self, vendor_id: Optional[int] = None, book: Optional[str] = None) -> BillQueueCountsResponse:
        view = books.validate_view(book)
        only_ids = None
        if view in (books.LOCAL, books.OVERSEAS):
            all_bills = self.repo.all_bills()
            placements = books.bill_placements(self.repo.db, all_bills)
            only_ids = {b.id for b in all_bills if placements[b.id]["book"] == view}
        counts = self.repo.get_queue_counts(vendor_id=vendor_id, only_ids=only_ids)
        return BillQueueCountsResponse(**counts)

    def get_summary(self, book: Optional[str] = None) -> BillSummaryResponse:
        """Totals for the four cards. Money is grouped by currency and never converted or added across currencies."""
        view = books.validate_view(book)
        bills = self.repo.all_bills()
        placements = books.bill_placements(self.repo.db, bills)
        in_view = lambda bill_id: view not in (books.LOCAL, books.OVERSEAS) or placements[bill_id]["book"] == view  # noqa: E731
        scoped = [b for b in bills if in_view(b.id)]

        def bucket(items) -> BillSummaryBucket:
            totals: dict = {}
            for currency, amount in items:
                totals[currency] = round(totals.get(currency, 0.0) + amount, 2)
            return BillSummaryBucket(
                count=len(items),
                totals=[BillMoney(currency=c, amount=a) for c, a in sorted(totals.items())],
            )

        def remaining(b: BillDB) -> float:
            return max(0.0, round(float(b.total or 0.0) - float(b.amount_paid or 0.0), 2))

        open_bills = [b for b in scoped if b.status in bs.OPEN_STATUSES]
        late = [b for b in open_bills if bs.is_overdue(b.status, b.due_date)]
        month = datetime.utcnow().strftime("%Y-%m")
        paid = [p for p in self.repo.live_bill_payments_in_month(month) if in_view(p.related_bill_id)]
        return BillSummaryResponse(
            book=view or books.CONSOLIDATED,
            to_pay=bucket([(b.currency, remaining(b)) for b in open_bills]),
            overdue=bucket([(b.currency, remaining(b)) for b in late]),
            paid_this_month=bucket([(p.currency, float(p.amount or 0.0)) for p in paid]),
            awaiting_approval=sum(1 for b in scoped if b.status == bs.PENDING_APPROVAL),
        )

    def check_duplicates(self, req: BillDuplicateCheckRequest) -> BillDuplicateCheckResponse:
        raw_candidates = self.repo.find_duplicate_candidates(
            vendor_id=req.vendor_id,
            vendor_reference=req.vendor_reference,
            issue_date=req.issue_date,
            total=req.total,
            file_fingerprint=req.file_fingerprint,
            exclude_id=req.exclude_id,
        )
        candidates = [BillDuplicateCandidate(**c) for c in raw_candidates]
        return BillDuplicateCheckResponse(candidates=candidates)

    def get_bill(self, bill_id: int) -> BillResponse:
        bill = self.repo.get_by_id(bill_id)
        if not bill:
            raise HTTPException(status_code=404, detail=f"Bill {bill_id} not found")
        return self._bill_responses([bill])[0]

    def _audit(self, action: str, bill_id: int, actor: BillActor, from_status: Optional[str], to_status: Optional[str], reason: Optional[str] = None) -> None:
        """One activity entry per bill action: who, when (timestamp), from/to status, reason."""
        if not self.audit:
            return
        details = f"{from_status or '-'} -> {to_status or '-'}"
        if reason and reason.strip():
            details += f"; reason: {reason.strip()}"
        try:
            self.audit.log(f"bill.{action}", actor.email, "bill", bill_id, details)
        except Exception:
            pass

    def _transition(
        self,
        bill: BillDB,
        action: str,
        extra: Optional[dict] = None,
        actor: Optional[BillActor] = None,
        reason: Optional[str] = None,
    ) -> BillDB:
        """Apply a status action through BILL_TRANSITIONS. Unsupported actions return 409."""
        try:
            target = bs.next_status(action, bill.status)
        except InvalidBillTransition as e:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=e.detail())
        previous = bill.status
        updated = self.repo.set_status(bill.id, target, extra)
        self._audit(action, bill.id, actor or SYSTEM_ACTOR, previous, target, reason)
        return updated

    # Required to leave Draft, field by field (D-019)
    REQUIRED_TO_LEAVE_DRAFT = (
        ("vendor_id", "Vendor is required"),
        ("issue_date", "Issue date is required"),
        ("due_date", "Due date is required"),
    )

    def _validate_leaving_draft(
        self,
        *,
        vendor_id,
        vendor_reference,
        issue_date,
        due_date,
        category_id,
        category,
        total: float,
        file_fingerprint,
        is_duplicate_override,
        duplicate_override_reason,
        exclude_id: Optional[int] = None,
        tax_status: Optional[str] = None,
        require_tax_status: bool = False,
    ) -> None:
        """Full checks a bill must pass to leave Draft: required fields (422, one entry per field),
        category, inactive vendor and duplicate detection (the bill ID itself is assigned and checked separately)."""
        values = {"vendor_id": vendor_id, "issue_date": issue_date, "due_date": due_date}
        errors = []
        for field_name, message in self.REQUIRED_TO_LEAVE_DRAFT:
            v = values[field_name]
            if v is None or (isinstance(v, str) and not v.strip()):
                errors.append({"loc": ["body", field_name], "msg": message, "type": "missing_field"})
        if not category_id and not (category and category.strip()):
            errors.append({"loc": ["body", "category"], "msg": "Category is required", "type": "missing_field"})
        if require_tax_status and not tax_status:
            errors.append({"loc": ["body", "tax_status"], "msg": "Tax status is required (Taxable or Non-taxable)", "type": "missing_field"})
        if errors:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=errors)

        vendor = self.repo.db.query(VendorDB).filter(VendorDB.id == vendor_id).first()
        if not vendor:
            raise HTTPException(status_code=400, detail=f"Vendor with ID {vendor_id} not found")
        if not vendor.is_active:
            raise HTTPException(status_code=400, detail=f"Vendor '{vendor.name}' is inactive and cannot be assigned to new bills")

        duplicates = self.repo.find_duplicate_candidates(
            vendor_id=vendor_id,
            vendor_reference=vendor_reference,
            issue_date=issue_date,
            total=total,
            file_fingerprint=file_fingerprint,
            exclude_id=exclude_id,
        )
        if duplicates and not is_duplicate_override:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Potential duplicate bill detected ({duplicates[0]['matched_field']}: {duplicates[0]['matching_value']}). Authorized override required.",
            )

        if is_duplicate_override and not (duplicate_override_reason and duplicate_override_reason.strip()):
            raise HTTPException(
                status_code=400,
                detail="A valid reason is required when overriding a duplicate bill detection.",
            )

    # ------------------------------------------------------------------
    # Bill ID, BILL-<YYYY>-<nnnn> (D-062)
    # ------------------------------------------------------------------
    def suggest_next_number(self, year: Optional[int] = None) -> BillNextNumberResponse:
        """The default for a new bill: the highest number of the year plus one."""
        y = int(year) if year else datetime.utcnow().year
        return BillNextNumberResponse(
            year=y, bill_number=bill_ids.format_bill_id(y, self.repo.max_bill_seq(y) + 1), prefix=f"BILL-{y:04d}-"
        )

    def _next_bill_number(self, issue_date: Optional[str]) -> str:
        y = bill_ids.issue_year(issue_date) or datetime.utcnow().year
        return bill_ids.format_bill_id(y, self.repo.max_bill_seq(y) + 1)

    def _clean_requested_number(
        self, requested: str, issue_date: Optional[str], exclude_id: Optional[int] = None, frozen_year: Optional[int] = None
    ) -> str:
        """A bill ID chosen by the user: BILL-<year>-<n> for the frozen year (the issue year until one is assigned),
        padded to four digits and not used by another bill."""
        year = frozen_year or bill_ids.issue_year(issue_date)
        try:
            if year is None:  # a draft with no issue date yet: only the shape is checked
                parsed = bill_ids.parse_bill_id(requested)
                if parsed is None:
                    raise ValueError("Bill ID must look like BILL-2026-0001")
                number = bill_ids.format_bill_id(*parsed)
            else:
                number = bill_ids.normalize_bill_id(requested, year)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        existing = self.repo.get_by_number(number)
        if existing and existing.id != exclude_id:
            raise HTTPException(status_code=400, detail=f"Bill ID '{number}' is already in use")
        return number

    def _name_scan_by_bill_id(self, bill: BillDB) -> None:
        """Once a bill has its ID, its scan is stored as BILL-<YYYY>-<nnnn>.<ext> (moved from the draft name).
        A failure leaves the file where it is: the bill and its reference stay consistent."""
        old_ref = bill.attachment_url
        if not old_ref or not bill.bill_number:
            return
        ext = os.path.splitext(old_ref)[1].lstrip(".")
        new_ref = file_layout.build_ref(
            "bill", date=bill.issue_date or date.today(), bill_number=bill.bill_number, bill_id=bill.id, ext=ext
        )
        if new_ref == old_ref:
            return
        try:
            file_layout.save_file(file_layout.read_file(old_ref), new_ref)
            self.repo.update_attachment(
                bill_id=bill.id, attachment_name=bill.attachment_name or os.path.basename(new_ref), attachment_url=new_ref
            )
            file_layout.delete_file(old_ref)
        except Exception:
            logger.warning("Bill %s: could not rename its scan to the bill ID", bill.id, exc_info=True)

    def create_bill(
        self, payload: BillCreate, actor: BillActor, system_number: bool = False, require_tax_status: bool = True,
        before_save: Optional[Callable[[], None]] = None,
    ) -> BillResponse:
        """`require_tax_status` is False for the automatic paths (subscription charge, bulk import), which a vendor
        without a default must not block (D-065). `before_save` runs inside the transaction that saves the bill, again on
        every retry, so a caller's own lock is never lost to a retry's rollback."""
        calc_total = sum(
            ln.line_total if ln.line_total else (ln.quantity * ln.unit_price)
            for ln in payload.lines
        )
        if round(float(payload.withholding_amount or 0.0), 2) > round(float(calc_total), 2) + 0.001:
            raise HTTPException(status_code=400, detail="The withholding amount cannot exceed the bill total.")
        # An approver's (or super admin's) bill is Approved on save and marked auto-approved;
        # everyone else's starts as Draft and goes through submit -> approve.
        if payload.save_as_draft and payload.is_paid_now:
            raise HTTPException(status_code=400, detail="A draft cannot be recorded as already paid")
        auto_approved = actor.can("finance.bill.approve") and not payload.save_as_draft
        bill_number: Optional[str] = None  # the bill ID: chosen by the user, or assigned when the bill leaves Draft
        auto_number = False

        if auto_approved or payload.is_paid_now:
            # Leaving Draft (here: born Approved) runs the full checks
            self._validate_leaving_draft(
                vendor_id=payload.vendor_id,
                vendor_reference=payload.vendor_reference,
                issue_date=payload.issue_date,
                due_date=payload.due_date,
                category_id=payload.category_id,
                category=payload.category,
                total=calc_total,
                file_fingerprint=payload.file_fingerprint,
                is_duplicate_override=payload.is_duplicate_override,
                duplicate_override_reason=payload.duplicate_override_reason,
                tax_status=payload.tax_status or self.repo.vendor_tax_default(payload.vendor_id),
                require_tax_status=require_tax_status and tax.applies(payload.currency) and not vouchers.is_exempt_number(payload.bill_number),
            )
            if payload.bill_number and system_number:  # the subscription module names its own bills (SUB-...)
                if self.repo.get_by_number(payload.bill_number):
                    raise HTTPException(status_code=400, detail=f"Bill ID '{payload.bill_number}' is already in use")
                bill_number = payload.bill_number
            elif payload.bill_number:
                bill_number = self._clean_requested_number(payload.bill_number, payload.issue_date)
            else:
                auto_number = True
                bill_number = self._next_bill_number(payload.issue_date)
        else:
            if payload.bill_number:  # a draft may already hold the chosen ID
                bill_number = self._clean_requested_number(payload.bill_number, payload.issue_date)
            # A Draft needs a vendor or an attachment; everything else may be filled in later
            if payload.vendor_id is None and not payload.attachment_name:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=[{"loc": ["body", "vendor_id"], "msg": "A draft needs a vendor or an attachment", "type": "missing_field"}],
                )
            if payload.vendor_id is not None:
                vendor = self.repo.db.query(VendorDB).filter(VendorDB.id == payload.vendor_id).first()
                if not vendor:
                    raise HTTPException(status_code=400, detail=f"Vendor with ID {payload.vendor_id} not found")

        # FUX-408: Combined create-and-pay validation
        if payload.is_paid_now:
            if not payload.payment:
                raise HTTPException(
                    status_code=400,
                    detail="Payment details (bank account, payment date) are required when 'is_paid_now' is True.",
                )
            if not actor.can("finance.bill.pay"):
                raise HTTPException(status_code=403, detail="Permission denied: 'finance.bill.pay' required to record an already-paid bill")
            if not actor.can("finance.bill.approve"):
                raise HTTPException(status_code=403, detail="Permission denied: 'finance.bill.approve' required to record an already-paid bill")

        initial_status = bs.APPROVED if auto_approved else bs.DRAFT
        is_rev = payload.capture_source not in UNREVIEWED_CAPTURE_SOURCES

        data = payload.model_dump(exclude={"lines", "is_paid_now", "payment", "save_as_draft"}) if hasattr(payload, "model_dump") else payload.dict(exclude={"lines", "is_paid_now", "payment", "save_as_draft"})
        data["status"] = initial_status
        data["bill_number"] = bill_number
        data["is_reviewed"] = is_rev
        data["created_by"] = actor.email
        if auto_approved:
            data["approval_status"] = "auto"
            data["approved_by"] = actor.email
            data["approved_at"] = datetime.utcnow()

        lines_data = [
            (ln.model_dump() if hasattr(ln, "model_dump") else ln.dict())
            for ln in payload.lines
        ]
        # Create-and-pay commits bill, payment, balance change and ledger row in one transaction;
        # a refused payment leaves no bill behind.
        db = self.repo.db
        for attempt in range(4):
            if auto_approved and not vouchers.is_exempt_number(bill_number):
                data["voucher_number"] = vouchers.next_voucher_number(db)  # the approval's paper number (D-063)
            try:
                if before_save is not None:
                    before_save()
                bill = self.repo.create(data, lines_data, commit=not payload.is_paid_now)
                if payload.is_paid_now and payload.payment:
                    pay = payload.payment
                    self.repo.record_payment(
                        {
                            "bank_account_id": pay.bank_account_id,
                            "payment_type_id": pay.payment_type_id,
                            "amount": pay.amount if pay.amount is not None else round(float(bill.total) - float(bill.withholding_amount or 0.0), 4),
                            "payment_date": pay.payment_date,
                            "reference": pay.reference or "",
                            "details": pay.details,
                            "cheque_number": pay.cheque_number,
                            "related_bill_id": bill.id,
                            "created_by": actor.email,
                        },
                        commit=False,
                    )
                    db.commit()
                break
            except BillPaymentError as e:
                db.rollback()
                raise HTTPException(status_code=400, detail=e.detail())
            except HTTPException:
                db.rollback()
                raise
            except ValueError as e:
                db.rollback()
                raise HTTPException(status_code=400, detail=str(e))
            except IntegrityError:
                db.rollback()
                if auto_number and attempt < 3:  # another bill took the suggested number first: take the next one
                    data["bill_number"] = self._next_bill_number(payload.issue_date)
                    continue
                raise HTTPException(status_code=409, detail="That bill ID is already in use; please try again.")
            except Exception:
                db.rollback()
                raise

        bill = self.repo.get_by_id(bill.id)
        self._audit("created", bill.id, actor, None, bill.status)
        if payload.is_paid_now:
            self._audit("payment_recorded", bill.id, actor, bs.APPROVED, bill.status, f"{bill.amount_paid}")
        return self._bill_to_response(bill)

    def approve_bill(
        self, bill_id: int, req: BillApprovalRequest, actor: BillActor
    ) -> BillResponse:
        bill = self.repo.get_by_id(bill_id)
        if not bill:
            raise HTTPException(status_code=404, detail=f"Bill {bill_id} not found")

        user_email = actor.email
        decision = (req.decision or "").strip().lower()
        if decision not in ("approve", "reject"):
            raise HTTPException(
                status_code=400, detail=f"Invalid decision '{req.decision}'. Must be 'approve' or 'reject'."
            )
        try:
            bs.next_status(decision, bill.status)
        except InvalidBillTransition as e:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=e.detail())

        # Segregation of duties: a creator may not approve their own bill unless super admin
        if (
            bill.created_by
            and bill.created_by.strip().lower() == user_email.lower()
            and not actor.is_super_admin
        ):
            raise HTTPException(
                status_code=400,
                detail="Self-approval is prohibited by segregation of duties policy.",
            )

        # Approver authorization limit check
        if req.approver_limit is not None and bill.total > req.approver_limit:
            raise HTTPException(
                status_code=400,
                detail=f"Bill total (${bill.total:,.2f}) exceeds approver authorization limit (${req.approver_limit:,.2f}).",
            )

        if decision == "approve":
            updates = {
                "approval_status": "approved",
                "approved_by": user_email,
                "approved_at": datetime.utcnow(),
                "approval_comment": req.comment,
            }
            # The paper number of this decision (D-063); a bill sent back and approved again keeps its first one
            if not bill.voucher_number and not vouchers.is_exempt_bill(bill):
                updates["voucher_number"] = vouchers.next_voucher_number(self.repo.db)
        else:
            if not req.comment or not req.comment.strip():
                raise HTTPException(
                    status_code=400,
                    detail="A comment or reason is required when rejecting a bill.",
                )
            updates = {
                "approval_status": "rejected",
                "approved_by": user_email,
                "approved_at": datetime.utcnow(),
                "approval_comment": req.comment.strip(),
            }

        updated = self._transition(bill, decision, updates, actor=actor, reason=req.comment)
        return self._bill_to_response(updated)

    def submit_bill(self, bill_id: int, actor: BillActor) -> BillResponse:
        """Draft or Rejected -> Pending approval. Clears the previous decision."""
        bill = self.repo.get_by_id(bill_id)
        if not bill:
            raise HTTPException(status_code=404, detail=f"Bill {bill_id} not found")
        try:
            bs.next_status("submit", bill.status)
        except InvalidBillTransition as e:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=e.detail())
        self._validate_leaving_draft(
            vendor_id=bill.vendor_id,
            vendor_reference=bill.vendor_reference,
            issue_date=bill.issue_date,
            due_date=bill.due_date,
            category_id=bill.category_id,
            category=bill.category,
            total=bill.total or 0.0,
            file_fingerprint=bill.file_fingerprint,
            is_duplicate_override=bool(bill.is_duplicate_override),
            duplicate_override_reason=bill.duplicate_override_reason,
            exclude_id=bill.id,
            tax_status=bill.tax_status or self.repo.vendor_tax_default(bill.vendor_id),
            require_tax_status=tax.applies(bill.currency) and not vouchers.is_exempt_bill(bill),
        )
        # The bill ID: a number the user chose on the draft must carry the issue year; otherwise the next one is assigned
        extra = {"approval_status": "pending", "approved_by": None, "approved_at": None, "approval_comment": None}
        year = bill_ids.issue_year(bill.issue_date)
        if not bill.tax_status:  # the vendor's default may have been set after the draft was made
            extra["tax_status"] = self.repo.vendor_tax_default(bill.vendor_id)
        auto_number = not bill.bill_number
        if bill.bill_number:
            parsed = bill_ids.parse_bill_id(bill.bill_number)
            if parsed is not None and parsed[0] != year:
                raise HTTPException(
                    status_code=400,
                    detail=f"The bill ID {bill.bill_number} does not match the issue year {year}. Change the issue date or the bill ID.",
                )
        updated = None
        for attempt in range(4):
            if auto_number:
                extra["bill_number"] = self._next_bill_number(bill.issue_date)
            try:
                updated = self._transition(bill, "submit", extra, actor=actor)
                break
            except IntegrityError:
                self.repo.db.rollback()
                bill = self.repo.get_by_id(bill_id)
                if not (auto_number and attempt < 3):
                    raise HTTPException(status_code=409, detail="That bill ID is already in use; please try again.")
        self._name_scan_by_bill_id(updated)
        updated = self.repo.get_by_id(bill_id)
        return self._bill_to_response(updated)

    def withdraw_bill(self, bill_id: int, actor: BillActor) -> BillResponse:
        """Pending approval -> Draft, by the submitter (or a super admin)."""
        bill = self.repo.get_by_id(bill_id)
        if not bill:
            raise HTTPException(status_code=404, detail=f"Bill {bill_id} not found")
        if bill.status == bs.PENDING_APPROVAL and not actor.is_super_admin and (
            (bill.created_by or "").strip().lower() != actor.email.strip().lower()
        ):
            raise HTTPException(status_code=403, detail="Only the submitter can withdraw this bill")
        updated = self._transition(bill, "withdraw", {"approval_status": None}, actor=actor)
        return self._bill_to_response(updated)

    def schedule_bill(self, bill_id: int, req: BillScheduleRequest, actor: BillActor) -> BillResponse:
        bill = self.repo.get_by_id(bill_id)
        if not bill:
            raise HTTPException(status_code=404, detail=f"Bill {bill_id} not found")

        updates = {"scheduled_payment_date": req.scheduled_payment_date}
        if req.notes:
            existing = bill.notes or ""
            updates["notes"] = f"{existing}\n[Scheduled: {req.scheduled_payment_date} - {req.notes}]".strip()

        updated = self._transition(bill, "schedule", updates, actor=actor, reason=req.scheduled_payment_date)
        return self._bill_to_response(updated)

    def update_bill(self, bill_id: int, payload: BillUpdate, actor: BillActor) -> BillResponse:
        bill = self.repo.get_by_id(bill_id)
        if not bill:
            raise HTTPException(status_code=404, detail=f"Bill {bill_id} not found")

        if bill.status == "void":
            raise HTTPException(status_code=400, detail="Cannot update a voided bill")

        data = payload.model_dump(exclude_unset=True, exclude={"lines"}) if hasattr(payload, "model_dump") else payload.dict(exclude_unset=True, exclude={"lines"})
        if data.get("vendor_id") is not None and (bill.vendor_to_confirm or bill.suggested_vendor_name):
            vendor = self.repo.db.query(VendorDB).filter(VendorDB.id == data["vendor_id"]).first()
            if not vendor:
                raise HTTPException(status_code=400, detail=f"Vendor with ID {data['vendor_id']} not found")
            data["vendor_to_confirm"] = False
            data["suggested_vendor_name"] = None
        # Tax status can be decided or changed at any time (no re-approval), but not cleared once the bill left Draft
        previous_tax_status = bill.tax_status
        taxed = tax.applies(data.get("currency") or bill.currency)
        if data.get("tax_status") and not taxed:
            raise HTTPException(status_code=400, detail=tax.NOT_APPLICABLE)
        if "tax_status" in data and data["tax_status"] is None and previous_tax_status and bill.status != bs.DRAFT and taxed:
            raise HTTPException(status_code=400, detail="The tax status can be changed but not removed once the bill has left Draft.")
        # The bill ID: only the trailing number may change, never the year; an empty value never clears an assigned ID
        number_changed = False
        if "bill_number" in data:
            requested = (data.get("bill_number") or "").strip()
            if not requested or requested.upper() == (bill.bill_number or "").upper():
                data.pop("bill_number")
            else:
                parsed_current = bill_ids.parse_bill_id(bill.bill_number)
                if bill.bill_number and parsed_current is None:
                    raise HTTPException(status_code=400, detail="The number of a subscription bill cannot be changed.")
                data["bill_number"] = self._clean_requested_number(
                    requested,
                    data.get("issue_date", bill.issue_date),
                    exclude_id=bill_id,
                    frozen_year=parsed_current[0] if parsed_current else None,
                )
                number_changed = True
        lines_data = None
        if payload.lines is not None:
            lines_data = [
                (ln.model_dump() if hasattr(ln, "model_dump") else ln.dict())
                for ln in payload.lines
            ]

        # Withholding: at most the bill total, and fixed once a payment exists (reverse the payment to change it)
        if data.get("withholding_amount") is not None or lines_data is not None:
            new_total = (
                sum((ln.get("line_total") or ln.get("quantity", 1.0) * ln.get("unit_price", 0.0)) for ln in lines_data)
                if lines_data is not None else float(bill.total or 0.0)
            )
            new_withholding = float(data["withholding_amount"]) if data.get("withholding_amount") is not None else float(bill.withholding_amount or 0.0)
            if round(new_withholding, 2) > round(new_total, 2) + 0.001:
                raise HTTPException(status_code=400, detail="The withholding amount cannot exceed the bill total.")
            if (
                data.get("withholding_amount") is not None
                and round(new_withholding, 2) != round(float(bill.withholding_amount or 0.0), 2)
                and self.repo.count_unreversed_payments(bill_id) > 0
            ):
                raise HTTPException(status_code=409, detail="The withholding amount cannot change once the bill has a payment; reverse the payment first.")

        # A material change (vendor, currency or lines/amount) to an Approved or Scheduled bill by a user
        # who cannot approve sends it back to Pending approval and clears the schedule.
        material = False
        if data.get("vendor_id") is not None and data["vendor_id"] != bill.vendor_id:
            material = True
        if data.get("currency") is not None and data["currency"] != bill.currency:
            material = True
        if lines_data is not None:
            old_lines = sorted((ln.description.strip(), round(ln.quantity, 4), round(ln.unit_price, 4)) for ln in (bill.lines or []))
            new_lines = sorted(
                (ln["description"].strip(), round(ln.get("quantity", 1.0), 4), round(ln.get("unit_price", 0.0), 4))
                for ln in lines_data
            )
            if old_lines != new_lines:
                material = True
        send_back = material and bill.status in (bs.APPROVED, bs.SCHEDULED) and not actor.can("finance.bill.approve")

        previous = bill.status
        try:
            updated = self.repo.update(bill_id, data, lines_data)
        except IntegrityError:
            self.repo.db.rollback()
            raise HTTPException(status_code=409, detail="That bill ID is already in use.")
        if updated.tax_status != previous_tax_status:
            self._audit(
                "tax_status_changed", bill_id, actor, updated.status, updated.status,
                f"tax status {previous_tax_status or 'not set'} -> {updated.tax_status or 'not set'}",
            )
        if number_changed and updated.status != bs.DRAFT:
            self._name_scan_by_bill_id(updated)
            updated = self.repo.get_by_id(bill_id)
        if send_back:
            updated = self._transition(
                updated,
                "send_back",
                {
                    "scheduled_payment_date": None,
                    "approval_status": "pending",
                    "approved_by": None,
                    "approved_at": None,
                    "approval_comment": None,
                },
                actor=actor,
                reason="Material edit by a user without approval rights",
            )
        else:
            self._audit("updated", bill_id, actor, previous, updated.status)
        return self._bill_to_response(updated)

    def void_bill(
        self, bill_id: int, reason: Optional[str] = None, actor: BillActor = SYSTEM_ACTOR
    ) -> BillResponse:
        bill = self.repo.get_by_id(bill_id)
        if not bill:
            raise HTTPException(status_code=404, detail=f"Bill {bill_id} not found")
        try:
            bs.next_status("void", bill.status)
        except InvalidBillTransition as e:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=e.detail())
        if self.repo.count_unreversed_payments(bill_id) > 0 or (bill.amount_paid or 0.0) > 0.001:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "has_unreversed_payments",
                    "message": "Cannot void a bill that has unreversed payments. Reverse the payments first.",
                    "current_status": bill.status,
                    "allowed_actions": bs.allowed_actions(bill.status),
                },
            )
        voided_by = actor.email
        voided = self._transition(
            bill,
            "void",
            {
                "void_reason": reason.strip() if reason and reason.strip() else None,
                "voided_by": voided_by,
                "voided_at": datetime.utcnow(),
            },
            actor=actor,
            reason=reason,
        )
        return self._bill_to_response(voided)

    def discard_bill(self, bill_id: int, actor: BillActor) -> None:
        """Discard draft: permanently deletes a Draft, its lines and its attachment, with one activity line.
        Every other bill is kept; cancelling is Void."""
        bill = self.repo.get_by_id(bill_id)
        if not bill:
            raise HTTPException(status_code=404, detail=f"Bill {bill_id} not found")
        if bill.status != bs.DRAFT:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "delete_not_allowed",
                    "message": "Only a draft can be discarded. Use Void to cancel any other bill.",
                    "current_status": bill.status,
                    "allowed_actions": bs.allowed_actions(bill.status),
                },
            )
        file_path = bill.attachment_url
        label = bill.bill_number or bill.attachment_name or "draft"
        self.repo.delete_bill(bill_id)
        if file_path:
            file_layout.delete_file(file_path)
        self._audit("discarded", bill_id, actor, bs.DRAFT, None, label)

    UPLOAD_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".heic"}

    @staticmethod
    def write_file(stored_name: str, content: bytes, ref: Optional[str] = None) -> str:
        """Writes a bill document and returns its path/ref."""
        if ref:
            return file_layout.save_file(content, ref)
        os.makedirs(BILL_UPLOADS_DIR, exist_ok=True)
        file_path = os.path.join(BILL_UPLOADS_DIR, stored_name)
        with open(file_path, "wb") as fh:
            fh.write(content)
        return file_path

    async def upload_drafts(self, files: List[UploadFile], actor: BillActor) -> BillUploadResponse:
        """Multi-file upload: each PDF or photo becomes its own Draft with its own vendor match.
        A weak vendor match leaves the vendor empty and flags 'vendor to confirm'; a vendor read from the
        document that does not exist is suggested by name, never created."""
        vendors = [
            {"id": v.id, "name": v.name}
            for v in self.repo.db.query(VendorDB).filter(VendorDB.is_active == True).all()  # noqa: E712
            if v.name
        ]
        results: List[BillUploadResult] = []
        for file in files:
            filename = os.path.basename(file.filename or "") or "upload"
            ext = os.path.splitext(filename)[1].lower()
            content = await file.read()
            if ext not in self.UPLOAD_EXTENSIONS:
                results.append(BillUploadResult(filename=filename, error="Unsupported file type (use PDF or a photo)"))
                continue
            if not content:
                results.append(BillUploadResult(filename=filename, error="The file is empty"))
                continue

            fingerprint = hashlib.sha256(content).hexdigest()
            dup = self.repo.db.query(BillDB).filter(BillDB.file_fingerprint == fingerprint, BillDB.status != bs.VOID).first()
            if dup:
                results.append(BillUploadResult(filename=filename, error=f"Already uploaded as bill #{dup.id}", duplicate_of=dup.id))
                continue

            extraction = None
            if ext == ".pdf":
                try:
                    extraction = BillPdfExtractor.parse_document(content=content, filename=filename, known_vendors=vendors)
                except ValueError:
                    extraction = None
                if extraction is not None and not extraction.is_readable:
                    extraction = None

            data = {
                "status": bs.DRAFT,
                "capture_source": "upload",
                "is_reviewed": False,
                "created_by": actor.email,
                "attachment_name": filename,
                "attachment_url": "",
                "file_fingerprint": fingerprint,
                "currency": "EGP",
                "vendor_to_confirm": True,
            }
            lines_data: List[dict] = []
            if extraction is not None:
                missing = set(extraction.missing_fields or [])
                data["extraction_confidence"] = extraction.extraction_confidence
                data["missing_fields"] = ",".join(sorted(missing)) if missing else None
                if extraction.vendor_reference and "vendor_reference" not in missing:
                    data["vendor_reference"] = extraction.vendor_reference
                if extraction.issue_date and "issue_date" not in missing:
                    data["issue_date"] = extraction.issue_date
                if extraction.due_date and "due_date" not in missing:
                    data["due_date"] = extraction.due_date
                if extraction.currency:
                    data["currency"] = extraction.currency
                lines_data = [
                    {"description": ln.description, "quantity": ln.quantity, "unit_price": ln.unit_price, "line_total": ln.line_total}
                    for ln in (extraction.lines or [])
                ]
                if not lines_data and extraction.total:
                    lines_data = [{"description": "Invoice total", "quantity": 1.0, "unit_price": extraction.total, "line_total": extraction.total}]
                # Strong match only: the vendor id must exist, be active and carry the extracted name
                matched = next(
                    (v for v in vendors if v["id"] == extraction.vendor_id and extraction.vendor_name and v["name"].lower() == extraction.vendor_name.lower()),
                    None,
                )
                if matched:
                    data["vendor_id"] = matched["id"]
                    data["vendor_to_confirm"] = False
                elif extraction.vendor_name:
                    data["suggested_vendor_name"] = extraction.vendor_name[:255]
            try:
                bill = self.repo.create(data, lines_data)
                vendor_slug = matched["name"] if (extraction and matched) else (data.get("suggested_vendor_name") or "vendor")
                clean_ext = ext.lstrip(".")
                ref = file_layout.build_ref(
                    "bill",
                    date=bill.issue_date or date.today(),
                    bill_id=bill.id,
                    vendor_slug=vendor_slug,
                    ext=clean_ext,
                )
                file_layout.save_file(content, ref)
                bill.attachment_url = ref
                self.repo.db.commit()
            except Exception as e:  # keep one bad file from sinking the batch
                self.repo.db.rollback()
                results.append(BillUploadResult(filename=filename, error=f"Could not create the draft: {e}"))
                continue
            self._audit("created", bill.id, actor, None, bill.status, f"uploaded {filename}")
            results.append(BillUploadResult(filename=filename, bill=self._bill_to_response(bill)))
        return BillUploadResponse(results=results)

    # ------------------------------------------------------------------
    # Payment (outgoing) on a bill
    # ------------------------------------------------------------------
    def list_payments(self, bill_id: int) -> List[PaymentResponse]:
        bill = self.repo.get_by_id(bill_id)
        if not bill:
            raise HTTPException(status_code=404, detail=f"Bill {bill_id} not found")
        payments = self.repo.list_payments(bill_id)
        return [self._payment_to_response(p) for p in payments]

    def record_payment(self, bill_id: int, payload: BillPaymentCreate, actor: BillActor = SYSTEM_ACTOR) -> PaymentResponse:
        bill = self.repo.get_by_id(bill_id)
        if not bill:
            raise HTTPException(status_code=404, detail=f"Bill {bill_id} not found")

        if bill.status not in (bs.APPROVED, bs.SCHEDULED, bs.PARTIALLY_PAID):
            try:
                bs.next_status("pay", bill.status)
            except InvalidBillTransition as e:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=e.detail())

        data = payload.model_dump() if hasattr(payload, "model_dump") else payload.dict()
        data["related_bill_id"] = bill_id  # always tie to this bill
        data["created_by"] = actor.email

        try:
            payment = self.repo.record_payment(data)
        except BillPaymentError as e:
            self.repo.db.rollback()
            raise HTTPException(status_code=400, detail=e.detail())
        except ValueError as e:
            self.repo.db.rollback()
            raise HTTPException(status_code=400, detail=str(e))

        refreshed = self.repo.get_by_id(bill_id)
        self._audit("payment_recorded", bill_id, actor, bill.status, refreshed.status if refreshed else None, f"{payload.amount}")
        return self._payment_to_response(payment)

    def reverse_payment(
        self, bill_id: int, payment_id: int, req: PaymentReversalRequest, actor: BillActor
    ) -> PaymentResponse:
        user_email = actor.email
        try:
            payment = self.repo.reverse_payment(
                bill_id=bill_id,
                payment_id=payment_id,
                reason=req.reason,
                reversed_by=user_email,
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

        refreshed = self.repo.get_by_id(bill_id)
        self._audit("payment_reversed", bill_id, actor, None, refreshed.status if refreshed else None, req.reason)
        return self._payment_to_response(payment)

    # ------------------------------------------------------------------
    # Document Attachment Storage (FUX-407)
    # ------------------------------------------------------------------
    async def upload_attachment(self, bill_id: int, file: UploadFile) -> BillResponse:
        bill = self.repo.get_by_id(bill_id)
        if not bill:
            raise HTTPException(status_code=404, detail=f"Bill {bill_id} not found")

        if not file or not file.filename:
            raise HTTPException(status_code=400, detail="A valid file is required for attachment upload.")

        safe_filename = os.path.basename(file.filename)
        content = await file.read()
        if len(content) == 0:
            raise HTTPException(status_code=400, detail="Uploaded file cannot be empty.")

        fingerprint = hashlib.sha256(content).hexdigest()
        clean_ext = os.path.splitext(safe_filename)[1].lstrip(".")
        vendor_slug = (bill.vendor.name if bill.vendor else bill.suggested_vendor_name) or "vendor"
        ref = file_layout.build_ref(
            "bill",
            date=bill.issue_date or bill.created_at or date.today(),
            bill_id=bill.id,
            bill_number=bill.bill_number,
            vendor_slug=vendor_slug,
            ext=clean_ext,
        )
        file_layout.save_file(content, ref)

        # Store persistent local file ref in attachment_url
        updated = self.repo.update_attachment(
            bill_id=bill_id,
            attachment_name=safe_filename,
            attachment_url=ref,
            file_fingerprint=fingerprint,
        )
        return self._bill_to_response(updated)

    def get_attachment_file(self, bill_id: int) -> Tuple[str, str, str]:
        """Returns (file_path, filename, media_type) for streaming attachment."""
        bill = self.repo.get_by_id(bill_id)
        if not bill:
            raise HTTPException(status_code=404, detail=f"Bill {bill_id} not found")

        attachment_url, attachment_name = bill.attachment_url, bill.attachment_name
        if not attachment_url:
            # A subscription charge's document is stored with the charge (DOC-ID-1, Part E)
            proof = self.repo.charge_proofs_by_bill(bill.id).get(bill.id)
            if proof:
                attachment_name, attachment_url = proof
        if not attachment_url:
            raise HTTPException(status_code=404, detail=f"Bill {bill_id} has no attachment")

        try:
            file_path = file_layout.resolve_path(attachment_url, must_exist=True)
        except (FileNotFoundError, ValueError):
            raise HTTPException(status_code=404, detail="Attachment file not found on disk")

        filename = attachment_name or os.path.basename(file_path)
        mime_type, _ = mimetypes.guess_type(filename)
        mime_type = mime_type or "application/octet-stream"

        return file_path, filename, mime_type

    def delete_attachment(self, bill_id: int) -> BillResponse:
        bill = self.repo.get_by_id(bill_id)
        if not bill:
            raise HTTPException(status_code=404, detail=f"Bill {bill_id} not found")

        if not bill.attachment_url and not bill.attachment_name:
            raise HTTPException(status_code=400, detail="Bill has no attachment to delete")

        if bill.attachment_url:
            file_layout.delete_file(bill.attachment_url)

        updated = self.repo.delete_attachment(bill_id)
        return self._bill_to_response(updated)

    def get_category_quality_report(self) -> BillCategoryQualityReportResponse:
        report_data = self.repo.get_category_quality_report()
        items = [
            BillCategoryQualityReportItem(**item)
            for item in report_data["unmatched_bills"]
        ]
        return BillCategoryQualityReportResponse(
            total_bills=report_data["total_bills"],
            matched_count=report_data["matched_count"],
            unmatched_count=report_data["unmatched_count"],
            unmatched_bills=items,
        )

    # ------------------------------------------------------------------
    # Document Text & Structured Field Extraction (FUX-413)
    # ------------------------------------------------------------------
    async def extract_document(self, file: UploadFile) -> BillDocumentExtractionResponse:
        """
        Extract text, dates, amounts, bill number, vendor, and line items from a PDF.
        Returns extraction confidence and missing fields. If document is unreadable (scanned),
        returns is_readable=False without fabricating mock values.
        """
        if not file or not file.filename:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A valid document file is required for extraction.",
            )

        content = await file.read()
        if len(content) == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded file is empty.",
            )

        known_vendors = []
        try:
            if hasattr(self.repo, "db") and self.repo.db:
                vendors = self.repo.db.query(VendorDB).all()
                known_vendors = [{"id": v.id, "name": v.name} for v in vendors if v.name]
        except Exception:
            pass

        try:
            return BillPdfExtractor.parse_document(
                content=content,
                filename=file.filename,
                known_vendors=known_vendors,
            )
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(e),
            )


