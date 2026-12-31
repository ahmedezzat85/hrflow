"""`billing.state` (BIL-3a): what Finance holds about one billing request. **What it changes here is decided here.**

- The copy (`invoice_ref`) is replaced whole. The inbox drops a repeat and an older version before this is called.
- Refused or withdrawn: the request is closed and its lines can be asked for again.
- Paid in full (status paid and nothing open): the request's waiting cover starts (`start_cover`), from the day of the
  last receipt, never a later day than today. Tried on every such message, so a newer one starts what could not start
  before. When nothing can start (ended, contract cancelled or lost), the history keeps why, once; the message is still
  applied.
- A reversed payment opens an alert. Cover does not stop. The alert is resolved when the invoice is paid again.

Money stays in the currency it came in. Nothing here adds or converts amounts. The caller commits.
"""
import datetime as dt
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.clients import api as clients
from app.contracts import changes, events, starting
from app.contracts.models import (Agreement, AgreementLine, BillingRequest, BillingRequestLine, Entitlement, Event,
                                  InvoiceRef, ManagerRequest, PaymentAlert)
from app.contracts.starting import start_cover
from app.service.inbox import CannotStore

CLOSED = ("refused", "withdrawn")
PAID_BY_REASON = "closed: the invoice was paid"


def apply(db: Session, envelope) -> None:
    said = envelope.payload
    agreement_id = db.scalar(select(BillingRequest.agreement_id).where(BillingRequest.id == envelope.record_id))
    if agreement_id is None:
        # Refused, not dropped: HRFlow parks it and keeps it, to be sent again (BIL-6).
        raise CannotStore("record_id: no such billing request")
    agreement, archived = lock_contract(db, agreement_id)
    request = db.scalar(select(BillingRequest).where(BillingRequest.id == envelope.record_id).with_for_update()
                        .execution_options(populate_existing=True))
    ref = db.get(InvoiceRef, request.id)
    before_state, before_status = (ref.state, ref.status) if ref else (None, None)
    before_numbers = list(ref.previous_numbers) if ref else []
    if ref is None:
        ref = InvoiceRef(request_id=request.id)
        db.add(ref)
    _copy(ref, said, envelope.record_version)
    db.flush()

    note = _noter(db, agreement, request, said)
    invoice = said["invoice"]
    status = invoice and invoice["status"]
    state = said["state"]

    if state in CLOSED and request.state == "open":
        _close(db, agreement, request, said, envelope.occurred_at)
        note(f"billing_{state}", **({"by": said["refusal"]["by"], "reason": said["refusal"]["reason"]}
                                     if state == "refused" else {}))
    if state == "drafted" and before_state != "drafted":
        note("billing_linked" if request.kind == "existing_invoice" else "billing_drafted")
    for number in said["previous_numbers"]:
        if number not in before_numbers:
            note("invoice_replaced", replaced_number=number)
    if status != before_status and state not in CLOSED:
        if status == "sent" and before_status in (None, "draft"):
            note("invoice_sent")
        elif status == "partially_paid" and before_status in (None, "draft", "sent"):
            note("invoice_part_paid")
        elif status == "paid":
            note("invoice_paid")
        elif status == "void":
            note("invoice_voided")

    _alerts(db, request, said, note)
    # A request Contracts already closed starts nothing, whatever Finance says of it: its lines are free again.
    if _paid_in_full(said) and state not in CLOSED and request.state not in CLOSED:
        _start(db, agreement, request, said, archived, note)


_listeners = []


def on_payment_changed(listener) -> None:
    """`listener(db, agreement_id, reversed)`: told when a payment of the agreement is reversed (true), and when what
    was reversed is paid in full again (false). The desk uses it for work that started on that money (M10-5)."""
    _listeners.append(listener)


def _paid_in_full(said: dict) -> bool:
    """Both, not the status alone: a status that disagrees with what is open starts nothing and resolves nothing."""
    invoice = said["invoice"]
    return bool(invoice) and invoice["status"] == "paid" and invoice["open"] == "0.00"


def lock_contract(db: Session, agreement_id: str) -> tuple[Agreement, bool]:
    """The client's lock and then the contract's, as every writer of cover does. An archived client can still be
    invoiced and paid; only its cover cannot start."""
    client_id = db.scalar(select(Agreement.client_id).where(Agreement.id == agreement_id))
    archived = False
    try:
        clients.lock_client(db, client_id)
    except clients.RecordChanged:  # raised after the row is locked
        archived = True
    agreement = db.scalar(select(Agreement).where(Agreement.id == agreement_id).with_for_update()
                          .execution_options(populate_existing=True))
    if agreement.client_id != client_id:  # moved to another client while we waited (CON-12): HRFlow sends again
        raise StaleDataError("the contract was changed meanwhile")
    return agreement, archived


def _money(value: str) -> Decimal:
    return Decimal(value)


def _day(value: str) -> dt.date:
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        raise CannotStore("date: not a day") from None


def _copy(ref: InvoiceRef, said: dict, version: int) -> None:
    invoice = said["invoice"]
    ref.state = said["state"]
    ref.invoice_number = invoice and invoice["number"]
    ref.status = invoice and invoice["status"]
    ref.issue_date = _day(invoice["issue_date"]) if invoice else None
    ref.due_date = _day(invoice["due_date"]) if invoice else None
    ref.currency = invoice and invoice["currency"]
    ref.total = _money(invoice["total"]) if invoice else None
    ref.paid = _money(invoice["paid"]) if invoice else None
    ref.withheld = _money(invoice["withheld"]) if invoice else None
    ref.open_amount = _money(invoice["open"]) if invoice else None
    ref.payments = said["payments"]
    ref.previous_numbers = said["previous_numbers"]
    ref.source_version = version
    ref.received_at = dt.datetime.now(dt.timezone.utc)


def _noter(db: Session, agreement: Agreement, request: BillingRequest, said: dict):
    """Writes history entries of this message. No person is signed in; the names are those HRFlow sent."""
    invoice = said["invoice"]

    def note(kind: str, **more) -> None:
        detail = {"number": agreement.number, "request_id": request.id}
        if invoice:
            detail |= {"invoice_number": invoice["number"], "currency": invoice["currency"], "total": invoice["total"]}
        events.from_message(db, kind, client_id=agreement.client_id, agreement_id=agreement.id, detail=detail | more)

    return note


def _close(db: Session, agreement: Agreement, request: BillingRequest, said: dict, occurred_at: str) -> None:
    """Finance refused or withdrew the request: it is closed for good, and its lines are free to be asked for again."""
    changes.touch_agreement(db, agreement.id, agreement.version)
    refusal = said["refusal"]
    request.state = said["state"]
    request.closed_at = dt.datetime.fromisoformat(refusal["at"] if refusal else occurred_at)
    request.closed_by_name = refusal and refusal["by"]
    request.closed_reason = refusal and refusal["reason"]
    for line in db.scalars(select(BillingRequestLine).where(BillingRequestLine.request_id == request.id)):
        line.live = False
    db.flush()


def _alerts(db: Session, request: BillingRequest, said: dict, note) -> None:
    known = {alert.payment_id: alert for alert in db.scalars(
        select(PaymentAlert).where(PaymentAlert.request_id == request.id).with_for_update()
        .execution_options(populate_existing=True))}
    reversed_now, restored = False, False
    for payment in said["payments"]:
        if payment["reversed"] and payment["id"] not in known:
            reversed_now = True
            known[payment["id"]] = alert = PaymentAlert(
                request_id=request.id, payment_id=payment["id"], amount=_money(payment["amount"]),
                currency=payment["currency"],
                reversed_on=_day(payment["reversed_on"]) if payment["reversed_on"] else None)
            db.add(alert)
            note("payment_reversed", payment_id=payment["id"], amount=payment["amount"],
                 payment_currency=payment["currency"], by=payment["reversed_by"])
    if _paid_in_full(said):
        now = dt.datetime.now(dt.timezone.utc)
        for alert in known.values():
            restored = restored or alert.resolved_at is None
            alert.resolved_at = alert.resolved_at or now
    db.flush()
    if reversed_now or restored:
        for listener in _listeners:
            listener(db, request.agreement_id, not (restored and _paid_in_full(said)))


def _start(db: Session, agreement: Agreement, request: BillingRequest, said: dict, archived: bool, note) -> None:
    """The invoice is paid in full: the cover this request asked for starts, from the day the last money came."""
    days = [_day(payment["date"]) for payment in said["payments"] if not payment["reversed"]]
    line_ids = set(db.scalars(select(BillingRequestLine.agreement_line_id)
                              .where(BillingRequestLine.request_id == request.id)))
    if not days or not line_ids:
        return
    covers = db.scalars(select(Entitlement).where(Entitlement.agreement_line_id.in_(line_ids))).all()
    open_contract = agreement.status in ("agreed", "active") and not archived
    if not open_contract:
        if any(cover.covered_from for cover in covers):  # it was released early: nothing was waiting for this money
            return
        why = "client_archived" if archived else {"cancelled": "cancelled", "lost": "lost"}.get(agreement.status,
                                                                                               "not_agreed")
        _not_started(db, agreement, request, note, why)
        return
    # Money dated ahead (Finance accepts it) does not push the start of cover into the future.
    day = min(max(days), starting.today_in("Africa/Cairo"))
    done = start_cover(db, agreement.id, start_kind="payment", day=day, line_ids=line_ids)
    if done.started:
        first_days = db.scalars(select(func.distinct(Entitlement.covered_from))
                                .where(Entitlement.id.in_(done.started))).all()
        note("cover_started", paid_on=day, covers=len(done.started), started_on=sorted(first_days))
        _close_release_request(db, agreement)
    if done.expired:
        _not_started(db, agreement, request, note, "ended", paid_on=day, covers=len(done.expired))
    if not done.started and not done.expired and covers and all(
            cover.status == "cancelled" and not cover.covered_from for cover in covers):
        _not_started(db, agreement, request, note, "cover_cancelled", paid_on=day)


def _not_started(db: Session, agreement: Agreement, request: BillingRequest, note, why: str, **more) -> None:
    """Says once for each request and reason why its paid cover did not start."""
    said = db.scalars(select(Event.detail).where(Event.agreement_id == agreement.id,
                                                 Event.kind == "cover_not_started"))
    if not any(one.get("request_id") == request.id and one.get("reason") == why for one in said):
        note("cover_not_started", reason=why, **more)


def _close_release_request(db: Session, agreement: Agreement) -> None:
    """An officer's "release early" that the payment has answered: with nothing left waiting, no manager is asked."""
    waiting = db.scalar(select(Entitlement.id).join(AgreementLine, AgreementLine.id == Entitlement.agreement_line_id)
                        .where(AgreementLine.agreement_id == agreement.id, AgreementLine.state == "live",
                               Entitlement.status == "waiting").limit(1))
    if waiting is not None:
        return
    for asked in db.scalars(select(ManagerRequest).where(
            ManagerRequest.agreement_id == agreement.id, ManagerRequest.kind == "release",
            ManagerRequest.status == "open").with_for_update().execution_options(populate_existing=True)):
        asked.status, asked.answered_at = "closed", dt.datetime.now(dt.timezone.utc)
        asked.answered_by, asked.answer_reason = asked.asked_by, PAID_BY_REASON
    db.flush()
