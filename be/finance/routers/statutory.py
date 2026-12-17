"""
be/finance/routers/statutory.py
Production router for Statutory Obligations (FUX-410).
Supports:
  - List obligations with filters (type, status, period)
  - Get single obligation detail
  - Manual obligation creation (starts in 'accrued' status)
  - Confirm / adjust accrued amount for estimated obligations
  - Settle obligation via SettlementService (atomic ledger transaction & bank balance deduction)
  - Update metadata (notes, due_date) with FUX-408 status integrity guard
"""
from typing import List, Optional
from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from fastapi.responses import FileResponse

from core.permissions import require_permission
from finance.schemas import (
    StatutoryObligationCreate,
    StatutoryObligationConfirmAdjust,
    StatutoryObligationSettle,
    StatutoryObligationUpdate,
    StatutoryObligationResponse,
    VatEstimateRequest,
)
from finance.services.statutory_service import StatutoryObligationsService
from finance.deps import get_statutory_service

from finance.deps import get_idempotency_key, get_idempotency_service
from finance.services.idempotency import IdempotencyService

router = APIRouter(prefix="/api/finance/statutory-obligations", tags=["Finance - Statutory Obligations"])


@router.get("", response_model=List[StatutoryObligationResponse])
def list_statutory_obligations(
    obligation_type: Optional[str] = Query(None, description="Filter by obligation type"),
    status: Optional[str] = Query(None, description="Filter by status (estimated, accrued, partially_remitted, remitted)"),
    period: Optional[str] = Query(None, description="Filter by period (e.g. 2026-09)"),
    source_type: Optional[str] = Query(None, description="Filter by source type (payroll_run, manual, etc.)"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: dict = Depends(require_permission("finance.statutory.read")),
    service: StatutoryObligationsService = Depends(get_statutory_service),
):
    """Lists statutory obligations with optional filtering and pagination."""
    return service.list_obligations(
        obligation_type=obligation_type,
        status_filter=status,
        period=period,
        source_type=source_type,
        limit=limit,
        offset=offset,
    )


@router.post("/payments/{payment_id}/proof", response_model=StatutoryObligationResponse)
async def upload_statutory_payment_proof(
    payment_id: int,
    file: UploadFile = File(...),
    current_user: dict = Depends(require_permission("finance.statutory.write")),
    service: StatutoryObligationsService = Depends(get_statutory_service),
):
    """Attach (or replace) the proof of payment (bank advice or portal receipt) of one remittance."""
    return await service.upload_payment_proof(payment_id, file, uploaded_by=current_user.get("email") or current_user.get("sub"))


@router.get("/payments/{payment_id}/proof")
def get_statutory_payment_proof(
    payment_id: int,
    current_user: dict = Depends(require_permission("finance.statutory.read")),
    service: StatutoryObligationsService = Depends(get_statutory_service),
):
    """Stream the stored proof of payment after the permission check."""
    path, filename, media_type = service.get_payment_proof_file(payment_id)
    return FileResponse(path=path, filename=filename, media_type=media_type, content_disposition_type="inline")


@router.get("/{obligation_id}", response_model=StatutoryObligationResponse)
def get_statutory_obligation(
    obligation_id: int,
    current_user: dict = Depends(require_permission("finance.statutory.read")),
    service: StatutoryObligationsService = Depends(get_statutory_service),
):
    """Retrieve details of a single statutory obligation."""
    return service.get_obligation(obligation_id)


@router.post("", response_model=StatutoryObligationResponse, status_code=status.HTTP_201_CREATED)
def create_statutory_obligation(
    payload: StatutoryObligationCreate,
    current_user: dict = Depends(require_permission("finance.statutory.write")),
    service: StatutoryObligationsService = Depends(get_statutory_service),
):
    """
    Record a statutory obligation manually.
    Obligation is created directly in 'accrued' status (bypassing the estimate step).
    """
    return service.create_obligation(payload.dict())


@router.post("/vat-estimate", response_model=StatutoryObligationResponse)
def generate_vat_estimate(
    payload: VatEstimateRequest,
    current_user: dict = Depends(require_permission("finance.statutory.write")),
    service: StatutoryObligationsService = Depends(get_statutory_service),
):
    """
    Generate (or refresh) the estimated sales-tax obligation for a month from the VAT on EGP
    invoices issued in it. Run on demand; the portal-confirmed amount is entered later via confirm.
    """
    return service.generate_vat_estimate(payload.period)


@router.post("/{obligation_id}/confirm", response_model=StatutoryObligationResponse)
def confirm_or_adjust_statutory_obligation(
    obligation_id: int,
    payload: StatutoryObligationConfirmAdjust,
    current_user: dict = Depends(require_permission("finance.statutory.write")),
    service: StatutoryObligationsService = Depends(get_statutory_service),
):
    """
    Explicitly confirm or adjust an estimated statutory obligation.
    Moves status from 'estimated' to 'accrued', records variance amount and explanation note.
    """
    return service.confirm_or_adjust(obligation_id, payload.dict())


@router.post("/{obligation_id}/settle", response_model=StatutoryObligationResponse)
def settle_statutory_obligation(
    obligation_id: int,
    payload: StatutoryObligationSettle,
    current_user: dict = Depends(require_permission("finance.statutory.write")),
    service: StatutoryObligationsService = Depends(get_statutory_service),
    idempotency_key: Optional[str] = Depends(get_idempotency_key),
    idempotency: IdempotencyService = Depends(get_idempotency_service),
):
    """
    Record a remittance payment against an accrued or partially remitted statutory obligation.
    Atomically updates obligation status, creates linked ledger transaction, and updates bank account balance.
    """
    return idempotency.execute_idempotent(
        idempotency_key=idempotency_key,
        user_email=current_user.get("email") or "user",
        endpoint_path=f"/api/finance/statutory-obligations/{obligation_id}/settle",
        operation_fn=lambda: service.settle_obligation(obligation_id, payload.dict(), user_email=current_user.get("email") or current_user.get("sub")),
    )


@router.patch("/{obligation_id}", response_model=StatutoryObligationResponse)
def update_statutory_obligation(
    obligation_id: int,
    payload: StatutoryObligationUpdate,
    current_user: dict = Depends(require_permission("finance.statutory.write")),
    service: StatutoryObligationsService = Depends(get_statutory_service),
):
    """
    Update non-financial metadata (due_date, notes).
    Protected by status integrity guard: direct status manipulation is rejected with 400 Bad Request.
    """
    return service.update_obligation(obligation_id, payload.dict())
