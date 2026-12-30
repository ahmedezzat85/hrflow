"""Linking an invoice Finance already has to a request of an imported contract (BIL-3d).

- Contracts sends `billing.requested` of kind `existing_invoice`; it waits (`waiting_link`) until the accountant
  confirms or refuses it (billing_requests.refuse).
- Confirming changes nothing on the invoice. The request points at it, and from then on every save of the invoice and
  its receipts reaches Contracts as for any other (platform_link/billing_changes).
- Only an issued invoice can be linked: not a draft, not a void one, and not one that was made for a Contracts
  request. Several linked requests may share one invoice.

Loaded only when the platform link is on."""
from datetime import datetime
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from finance import invoice_status as inv_status
from finance.contract_ref import cancellation
from finance.models import BillingRequestDB, PayerMatchDB, SalesInvoiceDB
from finance.repositories.invoices_repository import InvoicesRepository
from finance.services import billing_requests, payer_matching
from models_db import AuditLogDB

LINK = "existing_invoice"
# How sure a likeness must be for the invoice's customer to pass as the payer without a warning
_SURE = ("matched_before", "tax_number", "arabic_name", "name")
_PROBLEMS = {
    "unknown_number": "Finance has no invoice with this number.",
    "void": "This invoice is void.",
    "draft": "This invoice is still a draft. Issue it first.",
    "made_for_contracts": "This invoice was made for another request from Contracts.",
}


def waiting(db: Session) -> list[dict]:
    """The requests that wait for the accountant to confirm a link."""
    rows = (db.query(BillingRequestDB).filter(BillingRequestDB.state == "waiting_link")
            .order_by(BillingRequestDB.received_at, BillingRequestDB.id).all())
    return [_summary(row) for row in rows]


def compare(db: Session, request_row_id: int) -> dict:
    """What Contracts says beside what Finance has, for the confirmation window."""
    row = _request(db, request_row_id)
    if row.state != "waiting_link":
        raise _refused("not_waiting", "This request no longer waits to be linked.")
    invoice = find_invoice(db, row.request["existing_invoice_number"])
    problem = _problem(db, invoice)
    match = _match(db, row)
    warnings = _warnings(db, row, invoice, match)
    return _summary(row) | {
        "problem": None if problem is None else {"code": problem, "message": _PROBLEMS[problem]},
        "warnings": warnings,
        "matched_customer": None if match is None else match.customer.name,
        "invoice": None if invoice is None else {
            "id": invoice.id, "number": invoice.invoice_number, "customer_name": invoice.customer.name,
            "currency": invoice.currency, "total": f"{float(invoice.total or 0):.2f}", "status": invoice.status,
        },
        "also_linked": [] if invoice is None else [
            number for (number,) in db.query(BillingRequestDB.agreement_number)
            .filter(BillingRequestDB.invoice_id == invoice.id, BillingRequestDB.state == "drafted")
            .order_by(BillingRequestDB.id)
        ],
    }


def confirm(db: Session, request_row_id: int, *, invoice_id: int, actor: str, may_match: bool,
            accepted: list[str] = ()) -> dict:
    """Links the request to the invoice the person saw, and commits. A second press answers as the first did.

    `accepted`: the warnings the person confirmed; one they did not see refuses the link.
    The payer match is saved when there is none, the person may match payers (`finance.customer.write`) and the payer
    was not warned as different; the payer's waiting requests then get their drafts, as after matching.
    Locks as everything that touches these rows: payer, invoice, billing request."""
    row = _request(db, request_row_id)
    billing_requests.lock_payer(db, row.source, row.payer_id)
    invoice = InvoicesRepository(db).lock(invoice_id)
    row = (db.query(BillingRequestDB).filter(BillingRequestDB.id == request_row_id)
           .with_for_update().populate_existing().one())

    if row.kind != LINK:
        raise _refused("not_a_link", "This request does not ask to link an invoice.")
    if row.state == "drafted" and row.invoice_id == invoice_id:
        return _result(row, invoice)
    if row.state != "waiting_link":
        raise _refused("not_waiting", "This request no longer waits to be linked.")
    found = find_invoice(db, row.request["existing_invoice_number"])
    if found is None or invoice is None or found.id != invoice.id:
        raise _refused("request_changed", "This request changed. Open it again.")
    problem = _problem(db, invoice)
    if problem is not None:
        raise _refused(problem, _PROBLEMS[problem])

    match = _match(db, row)
    warnings = _warnings(db, row, invoice, match)
    if set(warnings) - set(accepted):
        raise _refused("warnings_not_accepted", "Check what differs and confirm it. Open the request again.")

    row.invoice_id, row.state = invoice.id, "drafted"  # "drafted": it has its invoice
    matched, drafted = False, []
    if may_match and match is None and "payer" not in warnings and invoice.customer.is_active:
        match = PayerMatchDB(source=row.source, payer_id=row.payer_id, customer_id=invoice.customer_id,
                             matched_by=actor)
        db.add(match)
        db.flush()
        drafted, _failed = payer_matching.draft_waiting(db, row.source, row.payer_id, invoice.customer)
        _audit(db, actor, "payer.matched", "payer_match", match.id,
               f"old customer -; new customer {invoice.customer_id}; drafts {', '.join(drafted) or '-'}")
        matched = True
    _audit(db, actor, "invoice.linked", "invoice", invoice.id, f"billing request #{row.id}")
    billing_requests.send_state(db, row, changed=True)
    result = _result(row, invoice) | {"payer_matched": matched, "drafted": drafted}
    db.commit()
    return result


def _warnings(db: Session, row: BillingRequestDB, invoice: SalesInvoiceDB | None,
              match: PayerMatchDB | None) -> list[str]:
    """What differs and needs a second look: "currency", "payer"."""
    if invoice is None:
        return []
    warnings = ["currency"] if invoice.currency != row.request["currency"] else []
    if match is not None:
        same = match.customer_id == invoice.customer_id
    else:
        same = any(c["id"] == invoice.customer_id and c["reason"] in _SURE
                   for c in payer_matching.likely_customers(db, row.source, row.request["payer"]))
    return warnings if same else warnings + ["payer"]


def find_invoice(db: Session, number: str) -> SalesInvoiceDB | None:
    """By the number as typed; else, if only one differs from it in capitals alone, that one."""
    number = (number or "").strip()
    found = InvoicesRepository(db).get_by_number(number)
    if found is not None:
        return found
    near = (db.query(SalesInvoiceDB).filter(func.lower(SalesInvoiceDB.invoice_number) == number.lower())
            .limit(2).all())
    return near[0] if len(near) == 1 else None


def _problem(db: Session, invoice: SalesInvoiceDB | None) -> str | None:
    if invoice is None:
        return "unknown_number"
    if invoice.status in (inv_status.VOID, inv_status.DRAFT):
        return invoice.status
    made = (db.query(BillingRequestDB.id)
            .filter(BillingRequestDB.invoice_id == invoice.id, BillingRequestDB.kind != LINK).first())
    return "made_for_contracts" if made is not None else None


def _summary(row: BillingRequestDB) -> dict:
    request = row.request
    amounts = [Decimal(line["amount"]) for line in request["lines"] if line.get("amount")]
    # A part of the lines without a price would make the sum mislead: no amount then
    amount = f"{sum(amounts):.2f}" if len(amounts) == len(request["lines"]) else None
    return {
        "request_id": row.id,
        "agreement_number": row.agreement_number,
        "client_name": request.get("client_name") or "",
        "payer_name": request["payer"]["name"],
        "invoice_number": request["existing_invoice_number"],
        "currency": request["currency"],
        "amount_before_tax": amount,
        "asked_by": (request.get("asked_by") or {}).get("name") or "",
        "asked_at": request.get("asked_at"),
        "cancelled": cancellation(row),
    }


def _result(row: BillingRequestDB, invoice: SalesInvoiceDB) -> dict:
    return {"request_id": row.id, "invoice_id": invoice.id, "invoice_number": invoice.invoice_number,
            "agreement_number": row.agreement_number}


def _request(db: Session, request_row_id: int) -> BillingRequestDB:
    row = db.get(BillingRequestDB, request_row_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Billing request not found")
    return row


def _match(db: Session, row: BillingRequestDB) -> PayerMatchDB | None:
    return (db.query(PayerMatchDB)
            .filter(PayerMatchDB.source == row.source, PayerMatchDB.payer_id == row.payer_id)
            .populate_existing().first())


def _refused(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=409, detail={"code": code, "message": message})


def _audit(db: Session, actor: str, action: str, target_type: str, target_id, details: str) -> None:
    db.add(AuditLogDB(timestamp=datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"), actor_email=actor, action=action,
                      target_type=target_type, target_id=str(target_id), details=details))
