"""Invoice and payment as the screens show them (BIL-3b). Read from the copy of Finance's state (`invoice_ref`), which
only `billing.state` writes (billing_state.py). **What the screens say about money is decided here.**

- Two facts: the invoice (none, draft, sent, void) and the payment (unpaid, part paid, paid). Withheld tax counts as
  paid. A reversed payment is shown until the invoice is paid again.
- Only open requests count: a refused or withdrawn one has no invoice to speak of.
- Over several invoices of one contract the least advanced invoice is said, and "paid" only when all of them are.
  Lines that can still be asked for count as "none". Where nothing is known (never asked, nothing to ask), nothing is
  said.
- Sums are per currency and never converted, and each invoice number is counted once, as the newest copy of it says.
- "Who owes" is who was asked to be billed on the request (`billed_to_id`), with the duplicates merged into them: not
  who the contract names today.

A manager notes a reversed payment here, with a reason (`contracts.cover.release`). The caller commits.
"""
import datetime as dt
from collections.abc import Collection
from dataclasses import dataclass, replace
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from platform_kit import context

from app.clients import api as clients
from app.contracts import billing, billing_state, deals, events
from app.contracts.models import Agreement, BillingRequest, Event, InvoiceRef, PaymentAlert
from app.contracts.numbering import CAIRO
from app.service.people import names_of

INVOICES = ("none", "void", "draft", "sent")  # the least advanced first
ALREADY_NOTED = "already noted"
PAID_AGAIN = "paid again"
NOTHING = Decimal("0.00")


@dataclass(frozen=True)
class Money:
    invoice: str  # one of INVOICES
    payment: str  # unpaid, part_paid, paid
    reversed: bool


@dataclass(frozen=True)
class Payment:
    id: str
    date: dt.date
    amount: Decimal
    withheld: Decimal
    currency: str
    paid_by: str
    recorded_by: str
    reversed_on: dt.date | None
    reversed_by: str | None
    reversed: bool


@dataclass(frozen=True)
class Alert:
    id: str
    version: int
    amount: Decimal
    currency: str
    reversed_on: dt.date | None


@dataclass(frozen=True)
class Bill:
    """One open request of a contract, with what Finance says of it. No invoice: `number` to `open` are None."""

    request_id: str
    money: Money
    billed_to_name: str
    asked_on: dt.date
    number: str | None
    currency: str
    total: Decimal | None
    paid: Decimal | None
    withheld: Decimal | None
    open: Decimal | None  # None: nothing is waited for that is known
    previous_numbers: list[str]
    payments: list[Payment]
    alerts: list[Alert]  # reversed payments a manager has not noted
    link_number: str | None = None  # the invoice Finance was asked to link (BIL-3d)


@dataclass(frozen=True)
class Owed:
    """One invoice that Finance still waits for money on."""

    agreement_id: str
    number: str  # of the contract
    client_id: str
    client_name: str
    request_id: str
    invoice_number: str
    currency: str
    open: Decimal


@dataclass(frozen=True)
class Amount:
    currency: str
    amount: Decimal


def invoice_state(ref: InvoiceRef | None) -> str:
    if ref is None or ref.status is None:
        return "none"
    return ref.status if ref.status in ("draft", "void") else "sent"


def paid_in_full(ref: InvoiceRef) -> bool:
    """Both, as for starting cover: a status that disagrees with what is open is not "paid"."""
    return ref.status == "paid" and ref.open_amount == NOTHING


def payment_state(ref: InvoiceRef | None) -> str:
    if ref is None or ref.status in (None, "draft", "void"):
        return "unpaid"
    if paid_in_full(ref):
        return "paid"
    return "part_paid" if ref.paid > 0 or ref.withheld > 0 else "unpaid"


def open_amount(ref: InvoiceRef | None) -> Decimal | None:
    if ref is None or ref.status in (None, "void"):
        return None
    return ref.open_amount


def reversed_requests(db: Session, request_ids: Collection[str]) -> set[str]:
    """Those with a reversed payment that was not paid again, noted or not."""
    return set(db.scalars(select(PaymentAlert.request_id).where(PaymentAlert.request_id.in_(request_ids),
                                                               PaymentAlert.resolved_at.is_(None))))


def money_of(ref: InvoiceRef | None, reversed_payment: bool) -> Money:
    return Money(invoice_state(ref), payment_state(ref), reversed_payment)


def _combined(all_: list[Money]) -> Money:
    invoice = min((one.invoice for one in all_), key=INVOICES.index)
    if all(one.payment == "paid" for one in all_):
        payment = "paid"
    else:
        payment = "unpaid" if all(one.payment == "unpaid" for one in all_) else "part_paid"
    return Money(invoice, payment, any(one.reversed for one in all_))


def _open_requests(db: Session, *where) -> list[tuple[BillingRequest, InvoiceRef | None]]:
    return [(request, ref) for request, ref in db.execute(
        select(BillingRequest, InvoiceRef).outerjoin(InvoiceRef, InvoiceRef.request_id == BillingRequest.id)
        .where(BillingRequest.state == "open", *where).order_by(BillingRequest.asked_at, BillingRequest.id))]


def of_contracts(db: Session, agreement_ids: Collection[str]) -> dict[str, Money]:
    """What the list says of each contract. A contract of which nothing is known has no entry."""
    requests = _open_requests(db, BillingRequest.agreement_id.in_(agreement_ids))
    reversed_ = reversed_requests(db, [request.id for request, _ in requests])
    found: dict[str, list[Money]] = {}
    for request, ref in requests:
        found.setdefault(request.agreement_id, []).append(money_of(ref, request.id in reversed_))
    # Lines that wait to be linked count too: a contract is not "paid" while part of it has no invoice here (BIL-3d)
    waiting = billing.askable_contracts(db, agreement_ids) | billing.linkable_contracts(db, agreement_ids)
    for agreement_id in waiting:
        found.setdefault(agreement_id, []).append(Money("none", "unpaid", False))
    return {agreement_id: _combined(all_) for agreement_id, all_ in found.items()}


def of_contract(db: Session, agreement_id: str) -> tuple[Money | None, list[Bill]]:
    """The contract's page: the two facts for the whole contract, and each open request on its own."""
    requests = _open_requests(db, BillingRequest.agreement_id == agreement_id)
    ids = [request.id for request, _ in requests]
    reversed_ = reversed_requests(db, ids)
    alerts: dict[str, list[Alert]] = {}
    for alert in db.scalars(select(PaymentAlert).where(
            PaymentAlert.request_id.in_(ids), PaymentAlert.noted_at.is_(None), PaymentAlert.resolved_at.is_(None))
            .order_by(PaymentAlert.raised_at, PaymentAlert.id)):
        alerts.setdefault(alert.request_id, []).append(
            Alert(alert.id, alert.version, alert.amount, alert.currency, alert.reversed_on))
    names = clients.client_names(db, [request.billed_to_id for request, _ in requests])
    bills = []
    for request, ref in requests:
        payments = [Payment(
            p["id"], dt.date.fromisoformat(p["date"]), Decimal(p["amount"]), Decimal(p["withheld"]), p["currency"],
            p["paid_by"], p["recorded_by"],
            dt.date.fromisoformat(p["reversed_on"]) if p["reversed_on"] else None, p["reversed_by"], p["reversed"])
            for p in (ref.payments if ref else ())]
        bills.append(Bill(
            request.id, money_of(ref, request.id in reversed_), names[request.billed_to_id],
            request.asked_at.astimezone(CAIRO).date(), ref and ref.invoice_number,
            (ref and ref.currency) or request.currency, ref and ref.total, ref and ref.paid, ref and ref.withheld,
            open_amount(ref), list(ref.previous_numbers) if ref else [], payments, alerts.get(request.id, []),
            request.existing_invoice_number))
    money = of_contracts(db, [agreement_id]).get(agreement_id)
    return money, bills


def alerts_of_closed(db: Session, agreement_id: str) -> list[Alert]:
    """Reversed payments not noted, of requests that are closed now: a voided invoice that was unlinked (BIL-3d)."""
    return [Alert(alert.id, alert.version, alert.amount, alert.currency, alert.reversed_on) for alert in db.scalars(
        select(PaymentAlert).join(BillingRequest, BillingRequest.id == PaymentAlert.request_id)
        .where(BillingRequest.agreement_id == agreement_id, BillingRequest.state != "open",
               PaymentAlert.noted_at.is_(None), PaymentAlert.resolved_at.is_(None))
        .order_by(PaymentAlert.raised_at, PaymentAlert.id))]


def owed(db: Session, payer_id: str | None = None) -> list[Owed]:
    """Sent invoices that are not paid in full, one for each invoice number, the newest request first. `payer_id`: only
    those billed to this client or to a duplicate merged into it."""
    where = [InvoiceRef.invoice_number.is_not(None)]
    if payer_id is not None:  # before the numbers are counted once: another payer's copy must not hide this one's
        where.append(BillingRequest.billed_to_id.in_({payer_id, *clients.payer(db, payer_id).merged_ids}))
    requests = _open_requests(db, *where)
    newest: dict[str, tuple[BillingRequest, InvoiceRef]] = {}
    for request, ref in sorted(requests, key=lambda one: (one[1].received_at, one[0].asked_at, one[0].id)):
        newest[ref.invoice_number] = request, ref
    found = [(request, ref) for request, ref in newest.values()
             if ref.status in ("sent", "partially_paid", "paid") and ref.open_amount > 0]
    found.sort(key=lambda one: (one[0].asked_at, one[0].id), reverse=True)
    agreements = {a.id: a for a in db.scalars(select(Agreement).where(
        Agreement.id.in_({request.agreement_id for request, _ in found})))}
    names = clients.client_names(db, [a.client_id for a in agreements.values()])
    return [Owed(a.id, a.number, a.client_id, names[a.client_id], request.id, ref.invoice_number, ref.currency,
                 ref.open_amount)
            for request, ref in found for a in [agreements[request.agreement_id]]]


def payer_unpaid(db: Session, client_id: str) -> tuple[bool, list[Owed]]:
    """Whether Finance has told of any invoice billed to this client or a duplicate merged into it, and those of them
    that are still waited for."""
    if client_id not in clients.client_names(db, [client_id]):
        raise clients.UnknownClient
    payers = {client_id, *clients.payer(db, client_id).merged_ids}
    known = bool(_open_requests(db, InvoiceRef.invoice_number.is_not(None), BillingRequest.billed_to_id.in_(payers)))
    return known, owed(db, client_id)


def totals(found: list[Owed]) -> list[Amount]:
    sums: dict[str, Decimal] = {}
    for one in found:
        sums[one.currency] = sums.get(one.currency, NOTHING) + one.open
    return [Amount(currency, sums[currency]) for currency in sorted(sums)]


def billing_page(db: Session, today: dt.date, unpaid_only: bool = False) -> billing.Listed:
    """The Billing requests page, with the invoice and payment of each request. `unpaid_only`: the list behind the
    start page's unpaid sum, one row for each invoice it counts."""
    listed = billing.listed(db, [one.request_id for one in owed(db)] if unpaid_only else None)
    to_link = listed.to_link
    ids = [row.request_id for row in listed.rows if row.request_id and not row.refused]
    refs = {ref.request_id: ref for ref in db.scalars(select(InvoiceRef).where(InvoiceRef.request_id.in_(ids)))}
    reversed_ = reversed_requests(db, ids)
    started = covers_started(db, {row.agreement_id for row in listed.rows}, ids, today)
    rows = []
    for row in listed.rows:
        if row.request_id in ids:
            ref = refs.get(row.request_id)
            money = money_of(ref, row.request_id in reversed_)
            row = replace(row, invoice=money.invoice, invoice_number=ref and ref.invoice_number,
                          payment=money.payment, open=open_amount(ref), open_currency=ref and ref.currency,
                          reversed=money.reversed,
                          cover_started_on=started.get(row.request_id) if money.payment == "paid" else None)
        rows.append(row)
    return billing.Listed(listed.total, rows, to_link)


def any_invoice(db: Session) -> bool:
    """Whether Finance has told of any invoice: before that, there is no sum to show, not even nothing."""
    return db.scalar(select(InvoiceRef.request_id).where(InvoiceRef.invoice_number.is_not(None)).limit(1)) is not None


def covers_started(db: Session, agreement_ids: Collection[str], request_ids: Collection[str],
                   today: dt.date) -> dict[str, dt.date]:
    """Request id to the day its payment started cover, once that day has come."""
    found: dict[str, dt.date] = {}
    wanted = set(request_ids)
    for detail in db.scalars(select(Event.detail).where(Event.agreement_id.in_(agreement_ids),
                                                        Event.kind == "cover_started").order_by(Event.at, Event.id)):
        request_id = detail.get("request_id")
        days = [day for day in map(dt.date.fromisoformat, detail.get("started_on", ())) if day <= today]
        if request_id in wanted and days:
            found[request_id] = max(days)
    return found


@dataclass(frozen=True)
class OpenAlert:
    """A reversed payment a manager has not noted, with its contract."""

    alert: Alert
    agreement_id: str
    number: str
    client_id: str
    raised_on: dt.date


def open_alerts(db: Session) -> list[OpenAlert]:
    rows = db.execute(
        select(PaymentAlert, Agreement)
        .join(BillingRequest, BillingRequest.id == PaymentAlert.request_id)
        .join(Agreement, Agreement.id == BillingRequest.agreement_id)
        .where(PaymentAlert.noted_at.is_(None), PaymentAlert.resolved_at.is_(None))
        .order_by(PaymentAlert.raised_at, PaymentAlert.id)).all()
    return [OpenAlert(Alert(alert.id, alert.version, alert.amount, alert.currency, alert.reversed_on),
                      agreement.id, agreement.number, agreement.client_id, alert.raised_at.astimezone(CAIRO).date())
            for alert, agreement in rows]


class UnknownAlert(Exception):
    """No reversed payment has this id."""


def agreement_of_alert(db: Session, alert_id: str) -> str | None:
    return db.scalar(select(BillingRequest.agreement_id)
                     .join(PaymentAlert, PaymentAlert.request_id == BillingRequest.id)
                     .where(PaymentAlert.id == alert_id))


def note_reversal(db: Session, alert_id: str, version: int, reason: str) -> None:
    """A manager has seen a reversed payment and says why cover goes on. A second press changes nothing."""
    agreement_id = agreement_of_alert(db, alert_id)
    if agreement_id is None:
        raise UnknownAlert
    reason = reason.strip()
    if not reason:
        raise deals.Refused("reason is needed")
    # The client, then the contract, then the alert: the order in which `billing.state` locks them.
    agreement, _ = billing_state.lock_contract(db, agreement_id)
    alert = db.scalar(select(PaymentAlert).where(PaymentAlert.id == alert_id).with_for_update()
                      .execution_options(populate_existing=True))
    person_id = context.current_actor().person_id
    if alert.noted_at is not None:
        if (alert.noted_by, alert.noted_reason) == (person_id, reason):
            return
        raise deals.Refused(ALREADY_NOTED)
    if alert.resolved_at is not None:
        raise deals.Refused(PAID_AGAIN)
    if alert.version != version:
        raise StaleDataError("the alert was changed meanwhile")
    request = db.get(BillingRequest, alert.request_id)
    with events.decision(db, "payment_reversal_noted", reason, client_id=agreement.client_id,
                         agreement_id=agreement.id,
                         detail={"number": agreement.number, "request_id": request.id,
                                 "payment_id": alert.payment_id, "amount": alert.amount,
                                 "payment_currency": alert.currency,
                                 "noted_by_name": names_of(db, [person_id]).get(person_id)}):
        alert.noted_by, alert.noted_reason = person_id, reason
        alert.noted_at = dt.datetime.now(dt.timezone.utc)
