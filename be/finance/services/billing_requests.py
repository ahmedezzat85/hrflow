"""Billing requests from Contracts (BIL-1c, BIL-2a, BIL-5): `billing.requested` is stored and, when Finance knows the payer, becomes a
draft sales invoice. Every answer is `billing.state`, the whole current state of the request.

- A request is stored once, unique by source and request id. A repeat changes nothing and is answered again.
- The draft is made by the same invoice service as the screen, in the transaction of the request: both or neither.
- A draft counts nowhere that other drafts do not count.

Only `refuse` and `reissue` commit. Loaded only when the platform link is on."""
import logging
import re
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from finance import company_defaults as cd
from finance import invoice_status as inv_status
from finance.models import BillingRequestDB, PayerMatchDB, ProductDB, SalesInvoiceDB
from finance.repositories.invoices_repository import InvoicesRepository
from finance.schemas import SalesInvoiceCreate, SalesInvoiceLineCreate
from finance.services.invoices_service import VALID_REVENUE_CHANNELS, InvoicesService
from models_db import AuditLogDB, UserDB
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


class RequestNotReceived(Exception):
    """A message about a request that has not arrived yet: not applied, so the sender sends it again."""


def handle_cancelled(session: Session, envelope) -> None:
    """`billing.cancelled`: the contract of a request was cancelled. The request is flagged; nothing is voided."""
    reason, by = envelope.payload["reason"], envelope.payload["cancelled_by"]["name"]
    if any("\x00" in text or any("\ud800" <= c <= "\udfff" for c in text) for text in (reason, by)):
        raise UnusableRequest("character_not_storable")
    row = (session.query(BillingRequestDB)
           .filter(BillingRequestDB.source == envelope.producer, BillingRequestDB.request_id == envelope.record_id)
           .with_for_update().populate_existing().first())
    if row is None:
        raise RequestNotReceived()
    at = datetime.fromisoformat(envelope.occurred_at.replace("Z", "+00:00"))
    row.cancelled_at = at.astimezone(timezone.utc).replace(tzinfo=None) if at.tzinfo else at
    row.cancelled_by_name, row.cancel_reason = by, reason
    session.flush()


def refuse(db: Session, request_row_id: int, *, reason: str, actor: str) -> dict:
    """Finance refuses a request that has no issued invoice (BIL-2a): its draft is voided, the request is closed and
    Contracts is told who refused and why. Commits.

    Also a link that waits to be confirmed (BIL-3d), and a confirmed one whose invoice has since been voided: the
    request lets go of it, so that Contracts can ask to link another. The invoice is not touched.

    Locks in the order of everything else that touches these rows: payer, invoice, billing request."""
    row = db.get(BillingRequestDB, request_row_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Billing request not found")
    lock_payer(db, row.source, row.payer_id)  # the payer is not being matched while its request is closed
    invoice_id = (db.query(BillingRequestDB.invoice_id).filter(BillingRequestDB.id == request_row_id).scalar())
    invoice = InvoicesRepository(db).lock(invoice_id) if invoice_id is not None else None
    row = (db.query(BillingRequestDB).filter(BillingRequestDB.id == request_row_id)
           .with_for_update().populate_existing().one())

    def refused(code: str, message: str):
        return HTTPException(status_code=409, detail={"code": code, "message": message})

    if row.state == "refused":
        raise refused("already_refused", "This request has already been refused.")
    if row.state not in ("waiting_payer", "waiting_link", "drafted"):
        raise refused("not_refusable", "This request cannot be refused here.")
    if row.invoice_id != invoice_id:
        raise refused("request_changed", "This request changed. Open it again.")
    linked = row.kind == "existing_invoice" and invoice is not None  # BIL-3d: it was not made for this request
    unlinking = linked and invoice.status == inv_status.VOID
    if invoice is not None and not unlinking and (invoice.sent_at is not None
                                                  or invoice.status not in (inv_status.DRAFT, inv_status.VOID)):
        raise refused("invoice_issued", "An issued invoice cannot be refused. Void it instead.")

    now = datetime.utcnow()
    if invoice is not None and invoice.status == inv_status.DRAFT:
        invoice.status = inv_status.VOID
        invoice.void_reason, invoice.voided_by, invoice.voided_at = reason, actor, now
    row.state = "refused"
    row.closed_by_name, row.closed_at, row.closed_reason = _name(db, actor)[:255], now, reason
    db.add(AuditLogDB(
        timestamp=now.strftime("%Y-%m-%d %H:%M:%S"), actor_email=actor,
        action=("invoice.unlinked" if unlinking else
                "invoice.refused" if invoice is not None else "billing_request.refused"),
        target_type="invoice" if invoice is not None else "billing_request",
        target_id=str(invoice.id if invoice is not None else row.id),
        details=f"billing request #{row.id}; reason: {reason}",
    ))
    send_state(db, row, changed=True)
    result = {"request_id": row.id, "state": row.state, "invoice_id": invoice_id,
              "agreement_number": row.agreement_number}
    db.commit()
    return result


def reissue(db: Session, request_row_id: int, *, invoice_id: int, actor: str) -> dict:
    """A new draft in place of a request's voided invoice (BIL-5): the same customer and lines, linked to the same
    request. The voided invoice is kept, its number goes to the request's earlier ones and Contracts is told. Commits.

    `invoice_id` is the voided invoice the person saw: a second press, or a second accountant, finds it replaced.
    Locks as `refuse` does: payer, invoice, billing request."""
    row = db.get(BillingRequestDB, request_row_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Billing request not found")

    def refused(code: str, message: str):
        return HTTPException(status_code=409, detail={"code": code, "message": message})

    lock_payer(db, row.source, row.payer_id)
    current = db.query(BillingRequestDB.invoice_id).filter(BillingRequestDB.id == request_row_id).scalar()
    old = InvoicesRepository(db).lock(current) if current is not None else None
    row = (db.query(BillingRequestDB).filter(BillingRequestDB.id == request_row_id)
           .with_for_update().populate_existing().one())
    if row.state != "drafted" or row.kind == "existing_invoice":
        raise refused("not_reissuable", "This request has no invoice that can be made again.")
    if old is None or row.invoice_id != invoice_id or old.id != invoice_id:
        raise refused("already_reissued", "This invoice has already been replaced. Reload the list.")
    if old.status != inv_status.VOID:
        raise refused("not_void", "Only a voided invoice can be reissued.")
    if not old.customer.is_active:
        raise refused("customer_inactive", f"Customer '{old.customer.name}' is inactive. Activate it first.")

    old_number = old.invoice_number
    row.earlier_invoices = [*(row.earlier_invoices or []), old_number]
    new = make_draft(db, row, old.customer, actor=actor, replaces=old)
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    for action, target, details in (
        ("invoice.reissued", old.id, f"replaced by {new.invoice_number}; billing request #{row.id}"),
        ("invoice.reissue_of", new.id, f"replaces {old_number}; billing request #{row.id}"),
    ):
        db.add(AuditLogDB(timestamp=now, actor_email=actor, action=action, target_type="invoice",
                          target_id=str(target), details=details))
    send_state(db, row, changed=True)
    result = {"request_id": row.id, "invoice_id": new.id, "invoice_number": new.invoice_number,
              "previous_number": old_number, "agreement_number": row.agreement_number}
    db.commit()
    return result


def lock_payer(session: Session, source: str, payer_id: str) -> None:
    """Held until the transaction ends. A request that arrives while the payer is being matched (BIL-7 takes the same
    lock) then either sees the match or is seen as waiting."""
    from platform_kit.messages import lock_record_version

    lock_record_version(session, PlatformRecordVersion, source, "payer", payer_id)


def make_draft(session: Session, row: BillingRequestDB, customer, *, actor: str = ACTOR,
               replaces: SalesInvoiceDB | None = None) -> SalesInvoiceDB:
    """A draft invoice for a stored request. The caller sends the new state and commits. With `replaces` (BIL-5) the
    lines, tax rates, revenue channel and
    receiving account (if still active) are that invoice's, and the caller writes the activity entry."""
    request = row.request
    products = dict(
        session.query(ProductDB.public_id, ProductDB.id)
        .filter(ProductDB.public_id.in_([ln["product_id"] for ln in request["lines"]])).all()
    )
    issued = datetime.utcnow().date()
    terms = customer.payment_terms_days
    terms = cd.DEFAULT_PAYMENT_TERMS_DAYS if terms is None else min(max(terms, 0), MAX_TERMS_DAYS)
    due = issued + timedelta(days=terms)
    currency, kept = request["currency"], {}
    if replaces is None:
        lines = [
            SalesInvoiceLineCreate(description=ln["description"], quantity=1, unit_price=float(ln["amount"]),
                                   line_total=float(ln["amount"]), product_id=products.get(ln["product_id"]))
            for ln in request["lines"]
        ]
    else:
        currency = replaces.currency
        account, channel = replaces.expected_bank_account, replaces.revenue_channel
        kept = {"vat_rate": float(replaces.vat_rate or 0),
                "withholding_tax_rate": float(replaces.withholding_tax_rate or 0),
                # without them the invoice would be filed in the wrong book
                "revenue_channel": channel if channel in VALID_REVENUE_CHANNELS else None,
                "expected_bank_account_id": account.id if account is not None and account.is_active else None}
        lines = [
            SalesInvoiceLineCreate(description=ln.description, quantity=float(ln.quantity),
                                   unit_price=float(ln.unit_price), line_total=float(ln.line_total),
                                   product_id=ln.product_id)
            for ln in sorted(replaces.lines, key=lambda ln: ln.id)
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
                            due_date=due.isoformat(), currency=currency, lines=lines, **kept,
                        ),
                        actor=actor, commit=False,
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
    if replaces is None:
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
