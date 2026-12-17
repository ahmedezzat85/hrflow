"""
be/finance/services/statutory_service.py
Service layer for Statutory Obligations (FUX-410).
Enforces controlled types, estimate-then-confirm workflows, FUX-408 status integrity guards,
and coordinates with SettlementService for atomic remittance and ledger entries.
"""
import os
from typing import List, Dict, Any, Optional, Tuple
from fastapi import HTTPException, status, UploadFile
from sqlalchemy.orm import Session

from sqlalchemy import func

import file_layout
from finance.models import FinanceAttachmentDB, PaymentDB, StatutoryObligationDB
from finance.repositories.statutory_repository import StatutoryObligationsRepository
from finance.services.payroll_statutory_sync import backfill_finalized_runs
from finance.services.vat_statutory_sync import VAT_SOURCE_TYPE, find_vat_obligation, month_vat_total, quarter_end_date
from finance.services.settlement_service import SettlementService, StatutoryPaymentError

MAX_PROOF_FILE_BYTES = 15 * 1024 * 1024
PROOF_EXTENSIONS = {"pdf", "png", "jpg", "jpeg", "webp", "heic"}

VALID_OBLIGATION_TYPES = {
    "sales_tax",
    "withholding_tax",
    "income_tax",
    "social_insurance_employee",
    "social_insurance_employer",
    "health_insurance",
    "other_statutory",
}


class StatutoryObligationsService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = StatutoryObligationsRepository(db)
        self.settlement_svc = SettlementService(db)

    def _to_response(self, obl: StatutoryObligationDB) -> Dict[str, Any]:
        remaining = 0.0 if obl.status == "remitted" else max(0.0, round(obl.amount_accrued - (obl.amount_remitted or 0.0), 2))
        difference = round((obl.amount_remitted or 0.0) - obl.amount_accrued, 2) if obl.status == "remitted" else 0.0
        # The date of the latest payment that is still in force (a reversed payment does not count); None until something is paid
        paid_date = (
            self.db.query(func.max(PaymentDB.payment_date))
            .filter(PaymentDB.related_statutory_obligation_id == obl.id, PaymentDB.is_reversed == False)  # noqa: E712
            .scalar()
        )
        voucher_numbers = [
            v for (v,) in self.db.query(PaymentDB.voucher_number)
            .filter(PaymentDB.related_statutory_obligation_id == obl.id, PaymentDB.is_reversed == False,  # noqa: E712
                    PaymentDB.voucher_number.isnot(None))
            .order_by(PaymentDB.id).all()
        ]
        # Each remittance still in force with its proof of payment (null until one is attached)
        pay_rows = (
            self.db.query(PaymentDB, FinanceAttachmentDB)
            .outerjoin(FinanceAttachmentDB, FinanceAttachmentDB.payment_id == PaymentDB.id)
            .filter(PaymentDB.related_statutory_obligation_id == obl.id, PaymentDB.is_reversed == False)  # noqa: E712
            .order_by(PaymentDB.id).all()
        )
        payments = [
            {
                "payment_id": pay.id,
                "payment_date": pay.payment_date,
                "amount": pay.amount,
                "voucher_number": pay.voucher_number,
                "proof": None if att is None else {
                    "id": att.id, "file_name": att.file_name, "file_size": att.file_size or 0,
                    "mime_type": att.mime_type, "uploaded_at": att.uploaded_at, "uploaded_by": att.uploaded_by,
                },
            }
            for pay, att in pay_rows
        ]
        return {
            "id": obl.id,
            "payments": payments,
            "voucher_numbers": voucher_numbers,  # one paper number per remittance still in force (D-063)
            "obligation_type": obl.obligation_type,
            "period": obl.period,
            "amount_estimated": obl.amount_estimated,
            "amount_accrued": obl.amount_accrued,
            "amount_remitted": obl.amount_remitted or 0.0,
            "remaining_balance": remaining,
            "payment_difference": difference,
            "variance_amount": obl.variance_amount or 0.0,
            "variance_note": obl.variance_note,
            "currency": obl.currency,
            "status": obl.status,
            "due_date": obl.due_date,
            "paid_date": paid_date,
            "source_type": obl.source_type,
            "source_id": obl.source_id,
            "notes": obl.notes or "",
            "created_at": obl.created_at,
            "updated_at": obl.updated_at,
        }

    def list_obligations(
        self,
        obligation_type: Optional[str] = None,
        status_filter: Optional[str] = None,
        period: Optional[str] = None,
        source_type: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        # Runs finalized before obligations were opened at finalize get theirs the first time the list is read
        backfill_finalized_runs(self.db)
        obligations = self.repo.list_obligations(
            obligation_type=obligation_type,
            status=status_filter,
            period=period,
            source_type=source_type,
            limit=limit,
            offset=offset,
        )
        return [self._to_response(o) for o in obligations]

    def get_obligation(self, obligation_id: int) -> Dict[str, Any]:
        obl = self.repo.get_by_id(obligation_id)
        if not obl:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Statutory obligation #{obligation_id} not found",
            )
        return self._to_response(obl)

    def create_obligation(self, data: dict) -> Dict[str, Any]:
        """
        Record a statutory obligation manually or from direct calculation.
        Creates obligation directly in 'accrued' status (bypassing estimate).
        """
        obl_type = data.get("obligation_type")
        if obl_type not in VALID_OBLIGATION_TYPES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid obligation_type '{obl_type}'. Must be one of: {sorted(list(VALID_OBLIGATION_TYPES))}",
            )

        amount_accrued = float(data.get("amount_accrued", 0.0))
        if amount_accrued <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Accrued amount must be greater than 0",
            )

        create_payload = {
            "obligation_type": obl_type,
            "period": data.get("period"),
            "amount_estimated": None,
            "amount_accrued": amount_accrued,
            "amount_remitted": 0.0,
            "variance_amount": 0.0,
            "variance_note": None,
            "currency": data.get("currency") or "EGP",
            "status": "accrued",
            "due_date": data.get("due_date"),
            "source_type": data.get("source_type", "manual"),
            "source_id": data.get("source_id"),
            "notes": data.get("notes", ""),
        }
        obl = self.repo.create_obligation(create_payload)
        return self._to_response(obl)

    def generate_vat_estimate(self, period: str) -> Dict[str, Any]:
        """
        D-023: user-triggered "Generate VAT estimate" for one month. Creates or updates the single
        sales_tax obligation (estimated, EGP) for the period from the VAT on EGP invoices issued
        that month (sent, partially paid or paid; drafts and void excluded). There is no scheduler.
        An obligation the user has already confirmed against the portal is never overwritten.
        """
        estimate, count = month_vat_total(self.db, period, "EGP")
        note = f"VAT from {count} EGP invoice(s) issued in {period}"
        existing = find_vat_obligation(self.db, period, "EGP")
        if existing:
            if existing.status != "estimated":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "code": "obligation_confirmed",
                        "message": f"The {period} sales tax obligation is already {existing.status}; its estimate can no longer be regenerated.",
                    },
                )
            existing.amount_estimated = estimate
            existing.amount_accrued = estimate
            existing.notes = note
            self.db.commit()
            self.db.refresh(existing)
            return self._to_response(existing)

        obl = self.repo.create_obligation({
            "obligation_type": "sales_tax",
            "period": period,
            "amount_estimated": estimate,
            "amount_accrued": estimate,
            "status": "estimated",
            "currency": "EGP",
            "source_type": VAT_SOURCE_TYPE,
            "due_date": quarter_end_date(f"{period}-01"),
            "notes": note,
        })
        return self._to_response(obl)

    def confirm_or_adjust(self, obligation_id: int, data: dict) -> Dict[str, Any]:
        """
        Explicit confirm/adjust action moving an obligation from 'estimated' to 'accrued'.
        """
        amount_accrued = data.get("amount_accrued")
        if amount_accrued is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="amount_accrued is required for confirmation/adjustment",
            )

        try:
            obl = self.repo.confirm_or_adjust(
                obligation_id=obligation_id,
                amount_accrued=float(amount_accrued),
                variance_note=data.get("variance_note"),
            )
            return self._to_response(obl)
        except ValueError as e:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    def _resolve_paying_account(self, obligation_id: int, requested_id: Optional[int]) -> int:
        # Every obligation, payroll-sourced or not, is paid from the account the user chooses: statutory dues are
        # in EGP and are usually paid from a different account than the payroll salary funding accounts.
        if not requested_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"code": "bank_account_required", "message": "Choose the paying account for this obligation."},
            )
        return int(requested_id)

    def settle_obligation(self, obligation_id: int, data: dict, user_email: Optional[str] = None) -> Dict[str, Any]:
        """
        Remit a statutory obligation via SettlementService.
        The caller always names the paying account (payroll-sourced ones included: they are EGP and do not follow the
        payroll salary funding accounts).
        """
        bank_account_id = self._resolve_paying_account(obligation_id, data.get("bank_account_id"))
        try:
            obl, payment, ledger_tx = self.settlement_svc.settle_statutory_obligation(
                obligation_id=obligation_id,
                amount=float(data["amount"]),
                payment_date=data["payment_date"],
                bank_account_id=bank_account_id,
                payment_type_id=data.get("payment_type_id"),
                reference=data.get("reference", ""),
                method=data.get("method"),
                created_by=user_email,
                final_payment=bool(data.get("final_payment")),
            )
            resp = self._to_response(obl)
            resp["payment_id"] = payment.id
            resp["transaction_id"] = ledger_tx.id
            return resp
        except StatutoryPaymentError as e:
            self.db.rollback()
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=e.detail())
        except ValueError as e:
            self.db.rollback()
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    def update_obligation(self, obligation_id: int, data: dict) -> Dict[str, Any]:
        """
        Update metadata fields with status integrity guard (FUX-408).
        Directly setting status to accrued, partially_remitted, or remitted is strictly forbidden.
        """
        if "status" in data and data["status"] is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Direct status manipulation is forbidden. Status transitions occur only via confirm/adjust or settlement actions.",
            )

        if "amount_accrued" in data and data["amount_accrued"] is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Accrued amount cannot be modified directly via update. Use the confirm/adjust endpoint.",
            )

        obl = self.repo.update_metadata(
            obligation_id=obligation_id,
            due_date=data.get("due_date"),
            notes=data.get("notes"),
        )
        return self._to_response(obl)

    # ── Proof of payment ──────────────────────────────────────────────────────────

    def _live_payment(self, payment_id: int) -> PaymentDB:
        pay = self.db.query(PaymentDB).filter(PaymentDB.id == payment_id).first()
        if not pay or pay.related_statutory_obligation_id is None:
            raise HTTPException(status_code=404, detail="Statutory remittance not found")
        return pay

    async def upload_payment_proof(self, payment_id: int, file: UploadFile, uploaded_by: Optional[str] = None) -> Dict[str, Any]:
        """Attach (or replace) the proof of payment of one remittance. Reversed remittances take none."""
        pay = self._live_payment(payment_id)
        if pay.is_reversed:
            raise HTTPException(status_code=400, detail="This remittance was reversed; proof cannot be attached to it.")
        if not file or not file.filename:
            raise HTTPException(status_code=400, detail="A valid file is required.")
        name = os.path.basename(file.filename)
        ext = os.path.splitext(name)[1].lstrip(".").lower()
        if ext not in PROOF_EXTENSIONS:
            raise HTTPException(status_code=400, detail="Attach a PDF or an image (PNG, JPG, WEBP, HEIC).")
        content = await file.read()
        if not content:
            raise HTTPException(status_code=400, detail="Uploaded file cannot be empty.")
        if len(content) > MAX_PROOF_FILE_BYTES:
            raise HTTPException(status_code=413, detail="File exceeds the 15 MB limit.")
        obl = self.repo.get_by_id(pay.related_statutory_obligation_id)
        ref = file_layout.build_ref(
            "statutory_proof", date=pay.payment_date, payment_id=pay.id, obligation_type=obl.obligation_type,
            obligation_period=obl.period, ext=ext,
        )
        file_layout.save_file(content, ref)
        att = self.db.query(FinanceAttachmentDB).filter(FinanceAttachmentDB.payment_id == pay.id).first()
        old_ref = None
        if att:
            old_ref = att.storage_ref if att.storage_ref != ref else None
            att.file_name, att.file_size, att.storage_ref = name, len(content), ref
            att.mime_type = file.content_type or "application/octet-stream"
            att.uploaded_by = uploaded_by
        else:
            self.db.add(FinanceAttachmentDB(
                payment_id=pay.id, file_name=name, file_size=len(content), storage_ref=ref,
                mime_type=file.content_type or "application/octet-stream", uploaded_by=uploaded_by,
            ))
        self.db.commit()
        if old_ref:
            try:
                file_layout.delete_file(old_ref)
            except Exception:  # an orphaned old file must not fail the upload
                pass
        return self._to_response(obl)

    def get_payment_proof_file(self, payment_id: int) -> Tuple[str, str, str]:
        self._live_payment(payment_id)
        att = self.db.query(FinanceAttachmentDB).filter(FinanceAttachmentDB.payment_id == payment_id).first()
        if not att:
            raise HTTPException(status_code=404, detail="No proof of payment attached")
        try:
            path = file_layout.resolve_path(att.storage_ref, must_exist=True)
        except (FileNotFoundError, ValueError):
            raise HTTPException(status_code=404, detail="No proof of payment attached")
        return path, att.file_name, att.mime_type or "application/octet-stream"
