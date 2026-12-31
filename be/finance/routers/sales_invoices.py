"""
be/finance/routers/sales_invoices.py
Production router for Sales Invoices (Accounts Receivable).
Full CRUD + payment recording, gated with RBAC permissions:
 - finance.invoice.read  (list, get, list payments)
 - finance.invoice.write (create, update, void, record payment)
"""
from typing import List, Optional
from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from fastapi.responses import FileResponse

from core.permissions import require_permission
from finance.schemas import (
    SalesInvoiceCreate,
    SalesInvoiceUpdate,
    SalesInvoiceResponse,
    PaymentCreate,
    PaymentResponse,
    InvoiceAttachmentResponse,
    BulkProductRequest,
    BulkProductResponse,
    InvoiceProductsUpdate,
)
from finance.services.invoices_service import InvoicesService
from finance.deps import get_invoices_service, get_idempotency_key, get_idempotency_service
from finance.services.idempotency import IdempotencyService

router = APIRouter(prefix="/api/finance/invoices", tags=["Finance - Sales Invoices"])


def _actor_email(current_user: dict) -> str:
    return current_user.get("email") or current_user.get("sub") or "user"


@router.get("", response_model=List[SalesInvoiceResponse])
def list_sales_invoices(
    status: Optional[str] = Query(None, description="Filter: draft|sent|partially_paid|paid|void, or the list filters open|awaiting_payment|overdue|all"),
    customer_id: Optional[int] = Query(None, description="Filter by customer ID"),
    search: Optional[str] = Query(None, description="Search by invoice number or customer name"),
    currency: Optional[str] = Query(None, description="Filter by currency: USD, EGP, all"),
    revenue_channel: Optional[str] = Query(None, description="Filter by revenue channel"),
    date_from: Optional[str] = Query(None, description="Issue date from (YYYY-MM-DD)"),
    date_to: Optional[str] = Query(None, description="Issue date to (YYYY-MM-DD)"),
    due_date_from: Optional[str] = Query(None, description="Due date from (YYYY-MM-DD)"),
    due_date_to: Optional[str] = Query(None, description="Due date to (YYYY-MM-DD)"),
    payment_state: Optional[str] = Query(None, description="Filter by payment state: unpaid|partially_paid|paid|all"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: dict = Depends(require_permission("finance.invoice.read")),
    service: InvoicesService = Depends(get_invoices_service),
):
    """List sales invoices with status, work queue, and date filters."""
    return service.list_invoices(
        status=status,
        customer_id=customer_id,
        search=search,
        currency=currency,
        revenue_channel=revenue_channel,
        date_from=date_from,
        date_to=date_to,
        due_date_from=due_date_from,
        due_date_to=due_date_to,
        payment_state=payment_state,
        limit=limit,
        offset=offset,
    )


@router.get("/{invoice_id}", response_model=SalesInvoiceResponse)
def get_sales_invoice(
    invoice_id: int,
    current_user: dict = Depends(require_permission("finance.invoice.read")),
    service: InvoicesService = Depends(get_invoices_service),
):
    """Fetch a single invoice by ID (includes all line items)."""
    return service.get_invoice(invoice_id)


@router.post("", response_model=SalesInvoiceResponse, status_code=status.HTTP_201_CREATED)
def create_sales_invoice(
    payload: SalesInvoiceCreate,
    current_user: dict = Depends(require_permission("finance.invoice.write")),
    service: InvoicesService = Depends(get_invoices_service),
    idempotency_key: Optional[str] = Depends(get_idempotency_key),
    idempotency: IdempotencyService = Depends(get_idempotency_service),
):
    """Create a new sales invoice with optional line items."""
    user_email = current_user.get("email") or current_user.get("sub") or "user"
    return idempotency.execute_idempotent(
        idempotency_key=idempotency_key,
        user_email=user_email,
        endpoint_path="/api/finance/invoices:create",
        operation_fn=lambda: service.create_invoice(payload, actor=user_email),
    )


@router.put("/{invoice_id}", response_model=SalesInvoiceResponse)
def update_sales_invoice(
    invoice_id: int,
    payload: SalesInvoiceUpdate,
    current_user: dict = Depends(require_permission("finance.invoice.write")),
    service: InvoicesService = Depends(get_invoices_service),
):
    """Update an invoice's fields and/or replace its line items."""
    return service.update_invoice(invoice_id, payload, actor=_actor_email(current_user))


@router.post("/bulk-product", response_model=BulkProductResponse)
def bulk_set_invoice_product(
    payload: BulkProductRequest,
    current_user: dict = Depends(require_permission("finance.invoice.write")),
    service: InvoicesService = Depends(get_invoices_service),
):
    """Preview (default) or apply one product on a customer's invoice lines."""
    return service.bulk_set_product(payload, actor=_actor_email(current_user))


@router.put("/{invoice_id}/products", response_model=SalesInvoiceResponse)
def set_invoice_line_products(
    invoice_id: int,
    payload: InvoiceProductsUpdate,
    current_user: dict = Depends(require_permission("finance.invoice.write")),
    service: InvoicesService = Depends(get_invoices_service),
):
    """Set the product of invoice lines, also after the invoice is issued."""
    return service.set_line_products(invoice_id, payload, actor=_actor_email(current_user))


@router.post("/{invoice_id}/send", response_model=SalesInvoiceResponse)
def send_sales_invoice(
    invoice_id: int,
    current_user: dict = Depends(require_permission("finance.invoice.write")),
    service: InvoicesService = Depends(get_invoices_service),
):
    """Transition an invoice to sent/issued status."""
    return service.send_invoice(invoice_id, actor=_actor_email(current_user))


@router.delete("/{invoice_id}", response_model=SalesInvoiceResponse)
def void_sales_invoice(
    invoice_id: int,
    reason: Optional[str] = Query(None, description="Reason for voiding the invoice"),
    current_user: dict = Depends(require_permission("finance.invoice.write")),
    service: InvoicesService = Depends(get_invoices_service),
):
    """Void an invoice (final). Refused while it has unreversed receipts."""
    return service.void_invoice(invoice_id, reason=reason, actor=_actor_email(current_user))


# ── Payments ──────────────────────────────────────────────────────────────────

@router.get("/{invoice_id}/payments", response_model=List[PaymentResponse])
def list_invoice_payments(
    invoice_id: int,
    current_user: dict = Depends(require_permission("finance.invoice.read")),
    service: InvoicesService = Depends(get_invoices_service),
):
    """List all incoming payments recorded against this invoice."""
    return service.list_payments(invoice_id)


@router.post(
    "/{invoice_id}/payments",
    response_model=PaymentResponse,
    status_code=status.HTTP_201_CREATED,
)
def record_invoice_payment(
    invoice_id: int,
    payload: PaymentCreate,
    current_user: dict = Depends(require_permission("finance.invoice.write")),
    service: InvoicesService = Depends(get_invoices_service),
    idempotency_key: Optional[str] = Depends(get_idempotency_key),
    idempotency: IdempotencyService = Depends(get_idempotency_service),
):
    """
    Record an incoming payment against a sales invoice.
    Automatically adjusts the bank account balance and marks the invoice
    as Partially paid or Paid from the receipts; the account must be in the invoice currency.
    """
    user_email = current_user.get("email") or current_user.get("sub") or "user"
    return idempotency.execute_idempotent(
        idempotency_key=idempotency_key,
        user_email=user_email,
        endpoint_path=f"/api/finance/invoices:{invoice_id}:payments",
        operation_fn=lambda: service.record_payment(invoice_id, payload, actor=user_email),
    )


@router.post("/{invoice_id}/payments/{payment_id}/reverse", response_model=PaymentResponse)
def reverse_invoice_payment(
    invoice_id: int,
    payment_id: int,
    reason: Optional[str] = Query(None, description="Reason for reversal"),
    reversal_date: Optional[str] = Query(None, description="YYYY-MM-DD the money went back; default today. Not before the receipt, not in the future, not in a closed reconciliation month"),
    kind: Optional[str] = Query(None, description="refund (money returned to the customer) or correction (entered wrongly, the default)"),
    current_user: dict = Depends(require_permission("finance.invoice.write")),
    service: InvoicesService = Depends(get_invoices_service),
    idempotency_key: Optional[str] = Depends(get_idempotency_key),
    idempotency: IdempotencyService = Depends(get_idempotency_service),
):
    """Reverse a previously recorded payment against an invoice, as of `reversal_date` (INV-REFUND-1)."""
    return idempotency.execute_idempotent(
        idempotency_key=idempotency_key,
        user_email=current_user.get("email") or "user",
        endpoint_path=f"/api/finance/invoices/{invoice_id}/payments/{payment_id}/reverse",
        operation_fn=lambda: service.reverse_payment(
        invoice_id, payment_id, reason=reason, actor=_actor_email(current_user),
        reversal_date=reversal_date, reversal_kind=kind,
    ),
    )


@router.post("/{invoice_id}/remind")
def send_invoice_reminder(
    invoice_id: int,
    current_user: dict = Depends(require_permission("finance.invoice.write")),
    service: InvoicesService = Depends(get_invoices_service),
):
    """Send payment reminder to customer for an overdue/awaiting payment invoice."""
    return service.send_reminder(invoice_id)


# --- Invoice files (D-033, I4). Read = finance.invoice.read; add and remove = finance.invoice.write. ---

@router.get("/{invoice_id}/attachments", response_model=List[InvoiceAttachmentResponse])
def list_invoice_attachments(
    invoice_id: int,
    current_user: dict = Depends(require_permission("finance.invoice.read")),
    service: InvoicesService = Depends(get_invoices_service),
):
    return service.list_attachments(invoice_id)


@router.get("/{invoice_id}/attachments/{attachment_id}/download")
def download_invoice_attachment(
    invoice_id: int,
    attachment_id: int,
    current_user: dict = Depends(require_permission("finance.invoice.read")),
    service: InvoicesService = Depends(get_invoices_service),
):
    path, filename, media_type = service.get_attachment_file(invoice_id, attachment_id)
    return FileResponse(path=path, filename=filename, media_type=media_type)


@router.post("/{invoice_id}/attachments", response_model=List[InvoiceAttachmentResponse], status_code=status.HTTP_201_CREATED)
def upload_invoice_attachments(
    invoice_id: int,
    files: List[UploadFile] = File(...),
    current_user: dict = Depends(require_permission("finance.invoice.write")),
    service: InvoicesService = Depends(get_invoices_service),
):
    return service.upload_attachments(invoice_id, files, actor=_actor_email(current_user))


@router.delete("/{invoice_id}/attachments/{attachment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_invoice_attachment(
    invoice_id: int,
    attachment_id: int,
    current_user: dict = Depends(require_permission("finance.invoice.write")),
    service: InvoicesService = Depends(get_invoices_service),
):
    service.delete_attachment(invoice_id, attachment_id, actor=_actor_email(current_user))
