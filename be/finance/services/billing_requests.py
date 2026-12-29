"""Billing requests from Contracts (BIL-1c): `billing.requested` is stored and, when Finance knows the payer, becomes a
draft sales invoice. Every answer is `billing.state`, the whole current state of the request.

- A request is stored once, unique by source and request id. A repeat changes nothing and is answered again.
- The draft is made by the same invoice service as the screen, in the transaction of the request: both or neither.
- A draft counts nowhere that other drafts do not count.

Nothing here commits. Loaded only when the platform link is on."""
from datetime import datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from finance import company_defaults as cd
from finance import invoice_status as inv_status
from finance.models import BillingRequestDB, PayerMatchDB, ProductDB, SalesInvoiceDB
from finance.repositories.invoices_repository import InvoicesRepository
from finance.schemas import SalesInvoiceCreate, SalesInvoiceLineCreate
from finance.services.invoices_service import InvoicesService
from models_db import UserDB
from platform_link import save_notes
from platform_link.models import PlatformRecordVersion

DRAFT_PREFIX = "DRAFT-"
ACTOR = "Contracts"  # who the draft was entered by
_AUDIT = "billing.draft"


def handle_requested(session: Session, envelope) -> None:
    """`billing.requested`: stores the request and, for a payer already matched, makes its draft."""
    if _find(session, envelope.producer, envelope.record_id) is not None:
        answer_again(session, envelope)
        return
    request = envelope.payload
    payer_id = request["payer"]["id"]
    linking = request["kind"] == "existing_invoice"  # BIL-3d links it: no draft
    match = None
    if not linking:
        lock_payer(session, envelope.producer, payer_id)
        match = (session.query(PayerMatchDB)
                 .filter(PayerMatchDB.source == envelope.producer, PayerMatchDB.payer_id == payer_id).first())
    row = BillingRequestDB(
        source=envelope.producer, request_id=envelope.record_id, kind=request["kind"],
        agreement_number=request["agreement_number"], payer_id=payer_id, request=request,
        state="waiting_link" if linking else "waiting_payer",
    )
    session.add(row)
    session.flush()
    if match is not None:
        make_draft(session, row, match.customer)
    send_state(session, row, changed=True)


def answer_again(session: Session, envelope) -> None:
    """A repeat of a request: nothing changes, and the current state is sent again under the same version."""
    row = _find(session, envelope.producer, envelope.record_id)
    if row is not None:
        send_state(session, row, changed=False)


def lock_payer(session: Session, source: str, payer_id: str) -> None:
    """Held until the transaction ends. A request that arrives while the payer is being matched (BIL-7 takes the same
    lock) then either sees the match or is seen as waiting."""
    from platform_kit.messages import lock_record_version

    lock_record_version(session, PlatformRecordVersion, source, "payer", payer_id)


def make_draft(session: Session, row: BillingRequestDB, customer) -> SalesInvoiceDB:
    """A draft invoice for a stored request. The caller sends the new state and commits."""
    request = row.request
    products = dict(
        session.query(ProductDB.public_id, ProductDB.id)
        .filter(ProductDB.public_id.in_([ln["product_id"] for ln in request["lines"]])).all()
    )
    issued = datetime.utcnow().date()
    terms = customer.payment_terms_days
    due = issued + timedelta(days=cd.DEFAULT_PAYMENT_TERMS_DAYS if terms is None else terms)
    lines = [
        SalesInvoiceLineCreate(description=ln["description"], quantity=1, unit_price=float(ln["amount"]),
                               line_total=float(ln["amount"]), product_id=products.get(ln["product_id"]))
        for ln in request["lines"]
    ]
    repo = InvoicesRepository(session)
    service = InvoicesService(repo)

    # DRAFT-<n>, n from the request's own id, past any number already taken (also one typed by hand)
    n, clashes = row.id, 0
    while True:
        number = f"{DRAFT_PREFIX}{n}"
        if repo.get_by_number(number) is None:
            try:
                with session.begin_nested():
                    created = service.create_invoice(
                        SalesInvoiceCreate(
                            customer_id=customer.id, invoice_number=number, issue_date=issued.isoformat(),
                            due_date=due.isoformat(), currency=request["currency"], lines=lines,
                        ),
                        actor=ACTOR, commit=False,
                    )
                break
            except IntegrityError:  # taken at this moment by someone else
                clashes += 1
                if clashes > 5:
                    raise
        n += 1
    row.invoice_id = created.id
    row.state = "drafted"
    session.flush()
    save_notes.note(session, _AUDIT, created.id, number)
    return session.get(SalesInvoiceDB, created.id)


def send_state(session: Session, row: BillingRequestDB, *, changed: bool) -> None:
    """Puts `billing.state` in the outbox. A change raises the version Contracts orders the states by."""
    from platform_link.link import send

    if changed:
        row.version = (row.version or 0) + 1
        session.flush()
    send(session, type="billing.state", schema_version=1, record_id=row.request_id, record_version=row.version,
         payload=state_payload(session, row))


def state_payload(session: Session, row: BillingRequestDB) -> dict:
    refusal = None
    if row.state == "refused":
        refusal = {"by": row.closed_by_name or "", "at": row.closed_at.isoformat() + "Z", "reason": row.closed_reason}
    invoice, payments = None, []
    if row.invoice_id is not None:
        found = session.get(SalesInvoiceDB, row.invoice_id)
        shown = InvoicesService(InvoicesRepository(session))._invoice_to_response(found)  # the screen's own figures
        invoice = {
            "number": found.invoice_number, "status": found.status, "issue_date": found.issue_date[:10],
            "due_date": found.due_date[:10], "currency": found.currency, "total": _money(shown.total),
            "paid": _money(shown.amount_paid), "withheld": _money(shown.withheld_total),
            "open": _money(0 if found.status == inv_status.VOID else shown.balance),
        }
        payments = [_payment(session, p) for p in sorted(found.payments, key=lambda p: p.id)
                    if p.direction == "incoming"]
    return {"state": row.state, "refusal": refusal, "invoice": invoice, "payments": payments,
            "previous_numbers": list(row.earlier_invoices or [])}


def _find(session: Session, source: str, request_id: str) -> BillingRequestDB | None:
    return (session.query(BillingRequestDB)
            .filter(BillingRequestDB.source == source, BillingRequestDB.request_id == request_id).first())


def _money(value) -> str:
    return f"{float(value or 0):.2f}"


def _name(session: Session, email: str | None) -> str:
    """A person's name for a message. Never their email address."""
    found = session.query(UserDB.name).filter(UserDB.email == email).first() if email else None
    return (found[0] or "") if found else ""


def _payment(session: Session, payment) -> dict:
    paid_by = payment.paid_by or payment.method
    return {
        "id": str(payment.id), "date": payment.payment_date[:10], "amount": _money(payment.amount),
        "withheld": _money(payment.withheld_amount), "currency": payment.currency,
        "paid_by": paid_by if paid_by in ("bank_transfer", "stripe_link") else "other",
        "recorded_by": _name(session, payment.created_by), "reversed": bool(payment.is_reversed),
        "reversed_on": payment.reversal_date[:10] if payment.is_reversed and payment.reversal_date else None,
        "reversed_by": _name(session, payment.reversed_by) if payment.is_reversed else None,
    }


def _audit_drafts(drafts: dict) -> None:
    """The activity entry of each draft, after its transaction is saved (best effort, as on the screen)."""
    from repositories.sql.audit import SqlAuditRepository

    for invoice_id, number in drafts.items():
        try:
            SqlAuditRepository().log("invoice.created", ACTOR, "invoice", invoice_id,
                                     f"invoice {number}; from a billing request")
        except Exception:
            pass


save_notes.register(_AUDIT, lambda _session, drafts: drafts, after_save=_audit_drafts)
