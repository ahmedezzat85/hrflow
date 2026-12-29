"""Billing requests from Contracts (BIL-1c): `billing.requested` is stored and, when Finance knows the payer, becomes a
draft sales invoice. Every answer is `billing.state`, the whole current state of the request.

- A request is stored once, unique by source and request id. A repeat changes nothing and is answered again.
- The draft is made by the same invoice service as the screen, in the transaction of the request: both or neither.
- A draft counts nowhere that other drafts do not count.

Nothing here commits. Loaded only when the platform link is on."""
import logging
import re
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from finance import company_defaults as cd
from finance import invoice_status as inv_status
from finance.models import BillingRequestDB, PayerMatchDB, ProductDB, SalesInvoiceDB
from finance.repositories.invoices_repository import InvoicesRepository
from finance.schemas import SalesInvoiceCreate, SalesInvoiceLineCreate
from finance.services.invoices_service import InvoicesService
from models_db import UserDB
from platform_link import billing_changes, save_notes
from platform_link.models import PlatformRecordVersion

ACTOR = "Contracts"  # who the draft was entered by
_AUDIT = "billing.draft"

MAX_TOTAL = 999_999_999_999.99  # the largest amount billing.state can carry (the database holds more)
MAX_TERMS_DAYS = 365

log = logging.getLogger("hrflow.billing")


class UnusableRequest(Exception):
    """A request that follows its contract and can never become a draft: refused for good, nothing is stored.
    `rule` names what is wrong and holds nothing of the message."""

    def __init__(self, rule: str):
        self.rule = rule
        super().__init__(rule)


def check_usable(envelope) -> None:
    """Refused at receipt, also for an unmatched payer: a stored request must never fail when its payer is matched."""
    request = envelope.payload
    if len(envelope.record_id) > 36:
        raise UnusableRequest("record_id_too_long")
    for text in (envelope.record_id, *_texts(request)):
        if "\x00" in text or any("\ud800" <= c <= "\udfff" for c in text):
            raise UnusableRequest("character_not_storable")
    if request["kind"] != "existing_invoice":
        net = sum(float(line["amount"]) for line in request["lines"])
        total = inv_status.compute_totals(net, inv_status.default_vat_rate(request["currency"]))[2]
        if total > MAX_TOTAL:
            raise UnusableRequest("total_too_large")


def _texts(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _texts(item)
    elif isinstance(value, list):
        for item in value:
            yield from _texts(item)


def handle_requested(session: Session, envelope) -> None:
    """`billing.requested`: stores the request and, for a payer already matched, makes its draft."""
    if _find(session, envelope.producer, envelope.record_id) is not None:
        answer_again(session, envelope)
        return
    check_usable(envelope)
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
    if match is not None and match.customer.is_active:  # a customer deactivated since waits for the accountant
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
    terms = cd.DEFAULT_PAYMENT_TERMS_DAYS if terms is None else min(max(terms, 0), MAX_TERMS_DAYS)
    due = issued + timedelta(days=terms)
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
        number = f"{inv_status.DRAFT_NUMBER_PREFIX}{n}"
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
            except HTTPException as refused:  # the service's own check found the number: taken at this moment
                if refused.status_code != 400 or repo.get_by_number(number) is None:
                    raise
        n += 1
    row.invoice_id = created.id
    row.state = "drafted"
    session.flush()
    save_notes.note(session, _AUDIT, created.id, number)
    return session.get(SalesInvoiceDB, created.id)


def send_state(session: Session, row: BillingRequestDB, *, changed: bool) -> None:
    """Puts `billing.state` in the outbox. A change raises the version Contracts orders the states by. It runs inside
    other people's saves, so data that no message can carry is logged and left unsent, never raised."""
    from platform_link.link import send

    if changed:
        session.flush()
        # Read under the row's lock: two saves at once must never send two states under one version.
        held = (session.query(BillingRequestDB.version).filter(BillingRequestDB.id == row.id)
                .with_for_update().scalar())
        row.version = (held or 0) + 1
        session.flush()
    try:
        payload = state_payload(session, row)
        send(session, type="billing.state", schema_version=1, record_id=row.request_id, record_version=row.version,
             payload=payload)
        save_notes.note(session, billing_changes.SENT_KIND, row.id, payload)  # not sent again at the commit
    except (ValueError, TypeError) as error:  # a ContractError is a ValueError
        log.error("billing state of request #%s not sent: %s %s", row.id, type(error).__name__,
                  getattr(error, "field", ""))


def state_payload(session: Session, row: BillingRequestDB) -> dict:
    """The whole current state. Text and dates edited since into something the contract does not allow are replaced;
    money is never changed, so an amount the contract cannot carry leaves the message unsent (see send_state)."""
    refusal = None
    if row.state == "refused":
        at = row.closed_at or row.received_at
        refusal = {"by": (row.closed_by_name or "")[:255], "at": at.isoformat() + "Z",
                   "reason": (row.closed_reason or "")[:2000] or "-"}
    invoice, payments = None, []
    found = session.get(SalesInvoiceDB, row.invoice_id) if row.invoice_id is not None else None
    if found is not None:
        receipts = sorted((p for p in found.payments if p.direction == "incoming"), key=lambda p: p.id)
        counted = [p for p in receipts if not p.is_reversed]
        total = round(float(found.total or 0), 2)
        paid = round(sum(float(p.amount or 0) for p in counted), 2)
        withheld = round(sum(float(p.withheld_amount or 0) for p in counted), 2)
        currency = (found.currency or "").strip().upper()
        issued = _date(found.issue_date, found.created_at)
        invoice = {
            "number": (found.invoice_number or "").strip()[:50] or "(no number)", "status": found.status,
            "issue_date": issued, "due_date": _date(found.due_date, issued),
            "currency": currency if re.fullmatch("[A-Z]{3}", currency) else row.request["currency"],
            "total": _money(total), "paid": _money(paid), "withheld": _money(withheld),
            "open": _money(0 if found.status == inv_status.VOID else max(0.0, total - paid - withheld)),
        }
        payments = [_payment(session, p, invoice["currency"]) for p in receipts[-500:]]
    return {"state": row.state, "refusal": refusal, "invoice": invoice, "payments": payments,
            "previous_numbers": [str(n)[:50] for n in (row.earlier_invoices or []) if n][-200:]}


def _find(session: Session, source: str, request_id: str) -> BillingRequestDB | None:
    return (session.query(BillingRequestDB)
            .filter(BillingRequestDB.source == source, BillingRequestDB.request_id == request_id).first())


def _money(value) -> str:
    return f"{float(value or 0):.2f}"


def _date(value, instead) -> str:
    """`value` as YYYY-MM-DD, or `instead` (a date, a time or such a text) when it is not a date."""
    for candidate in (value, instead):
        try:
            return datetime.strptime(str(candidate or "").strip()[:10], "%Y-%m-%d").date().isoformat()
        except ValueError:
            continue
    return datetime.utcnow().date().isoformat()


def _name(session: Session, email: str | None) -> str:
    """A person's name for a message. Never their email address."""
    found = session.query(UserDB.name).filter(UserDB.email == email).first() if email else None
    return (found[0] or "") if found else ""


def _payment(session: Session, payment, invoice_currency: str) -> dict:
    paid_by = payment.paid_by or payment.method
    currency = (payment.currency or "").strip().upper()
    return {
        "id": str(payment.id), "date": _date(payment.payment_date, payment.created_at), "amount": _money(payment.amount),
        "withheld": _money(payment.withheld_amount),
        "currency": currency if re.fullmatch("[A-Z]{3}", currency) else invoice_currency,
        "paid_by": paid_by if paid_by in ("bank_transfer", "stripe_link") else "other",
        "recorded_by": _name(session, payment.created_by)[:255], "reversed": bool(payment.is_reversed),
        "reversed_on": (_date(payment.reversal_date, payment.reversed_at)
                        if payment.is_reversed and payment.reversal_date else None),
        "reversed_by": _name(session, payment.reversed_by)[:255] if payment.is_reversed else None,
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
