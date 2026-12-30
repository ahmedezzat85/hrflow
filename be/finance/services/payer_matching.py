"""Matching a payer of Contracts to a customer (BIL-7).

- A request whose payer Finance does not know waits, without an invoice.
- The accountant chooses a likely customer, another one, or creates one. The choice is remembered, and every waiting
  request of the payer becomes a draft (billing_requests.make_draft). A draft that cannot be made leaves its request
  waiting and does not stop the others.
- Several payers may be one customer. Changing a match touches no invoice already made.

Loaded only when the platform link is on."""
import logging
from datetime import datetime
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from finance import invoice_status as inv_status
from finance.contract_ref import cancellation
from finance.models import BillingRequestDB, CustomerDB, PayerMatchDB, SalesInvoiceDB
from finance.name_match import is_arabic, name_key, name_keys, number_key, similar
from finance.repositories.customers_repository import CustomersRepository
from finance.schemas import CustomerCreate
from finance.services import billing_requests
from finance.services.customers_service import CustomersService
from models_db import AuditLogDB

log = logging.getLogger("hrflow.billing")

# How a customer was found, strongest first
_REASONS = ("matched_before", "tax_number", "arabic_name", "name", "similar_name")


def waiting(db: Session) -> list[dict]:
    """The requests with no invoice because their payer is not matched (or its draft could not be made)."""
    rows = (db.query(BillingRequestDB).filter(BillingRequestDB.state == "waiting_payer")
            .order_by(BillingRequestDB.received_at, BillingRequestDB.id).all())
    matched = _matched_customers(db, rows)
    return [_summary(row) | {"matched_customer": matched.get((row.source, row.payer_id))} for row in rows]


def matches(db: Session) -> list[dict]:
    """Every remembered payer, with the latest request that names it."""
    found = []
    for match in db.query(PayerMatchDB).order_by(PayerMatchDB.matched_at.desc(), PayerMatchDB.id.desc()).all():
        row = (db.query(BillingRequestDB)
               .filter(BillingRequestDB.source == match.source, BillingRequestDB.payer_id == match.payer_id)
               .order_by(BillingRequestDB.id.desc()).first())
        payer = row.request["payer"] if row else {}
        found.append({
            "request_id": row.id if row else None,
            "payer_name": payer.get("name") or "",
            "tax_number": payer.get("tax_number") or None,
            "customer_id": match.customer_id,
            "customer_name": match.customer.name,
            "matched_by": match.matched_by,
            "matched_at": match.matched_at.isoformat() + "Z",
        })
    return found


def payer_of(db: Session, request_row_id: int) -> dict:
    """What the matching window shows: the request, the payer as sent, its match and the likely customers."""
    row = _request(db, request_row_id)
    payer = row.request["payer"]
    match = _match(db, row.source, row.payer_id)
    return _summary(row) | {
        "payer": {key: payer.get(key) or None
                  for key in ("name", "name_ar", "legal_name", "tax_number", "address", "city")},
        "match": None if match is None else {"customer_id": match.customer_id, "customer_name": match.customer.name},
        "candidates": likely_customers(db, row.source, payer, include=match.customer_id if match else None),
    }


def likely_customers(db: Session, source: str, payer: dict, include: int | None = None) -> list[dict]:
    """Customers that may be this payer: a moved duplicate's match, the tax number, then the names."""
    before = set()
    merged = payer.get("merged_ids") or []
    if merged:
        before = {customer_id for (customer_id,) in db.query(PayerMatchDB.customer_id)
                  .filter(PayerMatchDB.source == source, PayerMatchDB.payer_id.in_(merged)).all()}
    tax = number_key(payer.get("tax_number"))
    values = [value for value in (payer.get("name"), payer.get("name_ar"), payer.get("legal_name")) if value]
    keys = set().union(*map(name_keys, values))
    names = [(name_key(value), is_arabic(value)) for value in values]
    names = [(key, arabic) for key, arabic in names if key]

    found = []
    for customer in db.query(CustomerDB).all():
        theirs = [key for key in (name_key(customer.name), name_key(customer.legal_name)) if key]
        same = [arabic for key, arabic in names if key in theirs]  # whole names
        if customer.id in before:
            reason = "matched_before"
        elif tax and tax == number_key(customer.tax_id):
            reason = "tax_number"
        elif same:
            reason = "arabic_name" if any(same) else "name"
        elif (keys & (name_keys(customer.name) | name_keys(customer.legal_name))  # one half of a bilingual name
              or any(similar(key, other) for key, _ in names for other in theirs)):
            reason = "similar_name"
        elif customer.id == include:
            reason = None  # the present match, shown also when nothing is alike any more
        else:
            continue
        found.append((customer, reason))

    issued = _issued_counts(db, [customer.id for customer, _ in found])
    found.sort(key=lambda f: (_REASONS.index(f[1]) if f[1] else len(_REASONS), -issued.get(f[0].id, 0),
                              (f[0].name or "").lower(), f[0].id))
    return [{"id": c.id, "name": c.name, "legal_name": c.legal_name, "tax_id": c.tax_id,
             "is_active": bool(c.is_active), "invoice_count": issued.get(c.id, 0), "reason": reason}
            for c, reason in found]


def match_payer(db: Session, request_row_id: int, *, actor: str, customer_id: int | None,
                new_customer: CustomerCreate | None, expected_customer_id: int | None) -> dict:
    """Remembers the payer and makes the drafts of its waiting requests, then commits.

    `expected_customer_id` is the match the screen showed (None for no match): when someone else matched the payer in
    the meantime the choice is refused, so nothing is overwritten unseen and no second customer is created."""
    row = _request(db, request_row_id)
    source, payer_id = row.source, row.payer_id
    billing_requests.lock_payer(db, source, payer_id)  # a request arriving now sees the match, or is seen as waiting

    match = _match(db, source, payer_id)
    current = match.customer_id if match else None
    repeat = current is not None and current == customer_id  # pressed again: makes the drafts still missing
    if not repeat and current != expected_customer_id:
        raise HTTPException(status_code=409, detail={
            "code": "payer_already_matched",
            "message": (f"This payer is already matched to '{match.customer.name}'." if match
                        else "The match of this payer changed. Open it again."),
        })

    if new_customer is not None:
        if not new_customer.name.strip():
            raise HTTPException(status_code=400, detail="Enter the customer's name.")
        created = CustomersService(CustomersRepository(db)).create_customer(new_customer, commit=False)
        customer_id = created.id
    customer = db.get(CustomerDB, customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    if not customer.is_active:  # also a match made before the customer was deactivated
        raise HTTPException(status_code=400, detail=f"Customer '{customer.name}' is inactive. Activate it first.")

    old_customer_id = current
    if match is None:
        match = PayerMatchDB(source=source, payer_id=payer_id, customer_id=customer.id, matched_by=actor)
        db.add(match)
    elif match.customer_id != customer.id:
        match.customer_id, match.matched_by, match.matched_at = customer.id, actor, datetime.utcnow()
        match.customer = customer
    db.flush()

    drafted, failed = draft_waiting(db, source, payer_id, customer)
    if old_customer_id != customer.id or drafted:
        _record(db, match, actor, old_customer_id, customer.id, drafted)
    result = {"customer_id": customer.id, "customer_name": customer.name, "drafted": drafted, "failed": failed}
    db.commit()
    return result


def draft_waiting(db: Session, source: str, payer_id: str, customer) -> tuple[list[str], int]:
    """The drafts of the payer's waiting requests: (their numbers, how many failed). The caller holds the payer's lock
    and commits."""
    drafted, failed = [], 0
    waiting_rows = (db.query(BillingRequestDB)
                    .filter(BillingRequestDB.source == source, BillingRequestDB.payer_id == payer_id,
                            BillingRequestDB.state == "waiting_payer")
                    .order_by(BillingRequestDB.id).populate_existing().all())
    for waiting_row in waiting_rows:
        row_id = waiting_row.id
        try:
            with db.begin_nested():
                invoice = billing_requests.make_draft(db, waiting_row, customer)
                number = invoice.invoice_number
                billing_requests.send_state(db, waiting_row, changed=True)
            drafted.append(number)
        except Exception as error:  # one request must not stop the others; it stays in the waiting list
            failed += 1
            log.error("draft of billing request #%s not made: %s", row_id, type(error).__name__)
    return drafted, failed


def _record(db: Session, match: PayerMatchDB, actor: str, old: int | None, new: int, drafted: list[str]) -> None:
    """The activity entry, in the same transaction as the match. Ids and draft numbers only, no names."""
    changed = old is not None and old != new
    db.add(AuditLogDB(
        timestamp=datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"), actor_email=actor,
        action="payer.match_changed" if changed else "payer.matched", target_type="payer_match",
        target_id=str(match.id),
        details=f"old customer {old or '-'}; new customer {new}; drafts {', '.join(drafted) or '-'}",
    ))


def _request(db: Session, request_row_id: int) -> BillingRequestDB:
    row = db.get(BillingRequestDB, request_row_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Billing request not found")
    return row


def _match(db: Session, source: str, payer_id: str) -> PayerMatchDB | None:
    return (db.query(PayerMatchDB)
            .filter(PayerMatchDB.source == source, PayerMatchDB.payer_id == payer_id)
            .populate_existing().first())


def _matched_customers(db: Session, rows) -> dict:
    payers = {row.payer_id for row in rows}
    if not payers:
        return {}
    return {(m.source, m.payer_id): {"id": m.customer_id, "name": m.customer.name, "is_active": bool(m.customer.is_active)}
            for m in db.query(PayerMatchDB).filter(PayerMatchDB.payer_id.in_(payers)).all()}


def _issued_counts(db: Session, customer_ids: list[int]) -> dict:
    """customer id -> invoices issued to it; drafts and voids are not invoicing."""
    if not customer_ids:
        return {}
    return dict(db.query(SalesInvoiceDB.customer_id, func.count(SalesInvoiceDB.id))
                .filter(SalesInvoiceDB.customer_id.in_(customer_ids),
                        SalesInvoiceDB.status.notin_((inv_status.DRAFT, inv_status.VOID)))
                .group_by(SalesInvoiceDB.customer_id).all())


def _summary(row: BillingRequestDB) -> dict:
    """A request as listed. Money is an exact decimal text in the request's own currency."""
    request = row.request
    amount = sum((Decimal(line["amount"]) for line in request["lines"] if line.get("amount")), Decimal("0.00"))
    return {
        "request_id": row.id,
        "agreement_number": row.agreement_number,
        "client_name": request.get("client_name") or "",
        "payer_name": request["payer"]["name"],
        "tax_number": request["payer"].get("tax_number") or None,
        "asked_by": request["asked_by"].get("name") or "",
        "asked_at": request.get("asked_at"),
        "amount_before_tax": f"{amount:.2f}",
        "currency": request["currency"],
        "cancelled": cancellation(row),
    }
