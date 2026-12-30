"""What Finance's daily check reads (BIL-6), and "send again" for the messages of one request.

- **Read:** every billing request with what Support holds of it: the copy of Finance's state, whether cover paid for is
  still waiting, and whether a message about it is on its way or stopped. Nothing is changed.
- **Send again:** the messages of one open request, `billing.requested` and, when the contract was cancelled,
  `billing.cancelled`. A stopped one goes back in the queue. A delivered one is sent again as it was, under its own
  version: HRFlow drops a repeat, so it is safe. Delivered messages are deleted after 90 days; then the request is
  rebuilt from what is stored, as version 1.

The caller commits.
"""
import datetime as dt
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from platform_kit.delivery import resend
from platform_kit.messages import PARKED, PENDING, Envelope, enqueue

from app.clients import api as clients
from app.contracts import billing
from app.contracts.cover import today_in
from app.contracts.models import (Agreement, AgreementLine, BillingRequest, BillingRequestLine, Entitlement,
                                  InvoiceRef)
from app.service import messages
from app.service.models import Outbox, RecordVersion
from app.service.people import names_of

PAGE = 500
REQUESTED, CANCELLED = "billing.requested", "billing.cancelled"


def read_page(db: Session, after: str | None) -> dict:
    query = (select(BillingRequest, Agreement).join(Agreement, Agreement.id == BillingRequest.agreement_id)
             .order_by(BillingRequest.id).limit(PAGE + 1))
    if after is not None:
        query = query.where(BillingRequest.id > after)
    found = db.execute(query).all()
    rows = found[:PAGE]
    ids = [request.id for request, _ in rows]
    names = clients.client_names(db, [agreement.client_id for _, agreement in rows])
    refs = {ref.request_id: ref for ref in db.scalars(select(InvoiceRef).where(InvoiceRef.request_id.in_(ids)))}
    totals: dict = {}
    for request_id, amount in db.execute(select(BillingRequestLine.request_id, BillingRequestLine.amount)
                                         .where(BillingRequestLine.request_id.in_(ids))):
        if amount is not None:
            totals[request_id] = totals.get(request_id, 0) + amount
    held = dict(db.execute(select(RecordVersion.record_id, RecordVersion.version).where(
        RecordVersion.producer == "hrflow", RecordVersion.kind == "billing", RecordVersion.record_id.in_(ids))).all())
    waiting = _cover_waiting(db, ids, refs)
    stopped = _messages(db, ids)
    records = [{
        "id": request.id, "agreement_number": agreement.number, "client_name": names.get(agreement.client_id, ""),
        "state": request.state, "cancel_asked": request.cancel_asked_at is not None, "currency": request.currency,
        "total": f"{totals[request.id]:.2f}" if request.id in totals else None,
        "held_version": held.get(request.id, 0), "copy": _copy(refs.get(request.id)),
        "cover_waiting": request.id in waiting,
        "messages": {"requested": stopped.get((request.id, REQUESTED)),
                     "cancelled": stopped.get((request.id, CANCELLED))},
    } for request, agreement in rows]
    return {"records": records, "next": rows[-1][0].id if len(found) > PAGE else None}


def _copy(ref: InvoiceRef | None) -> dict | None:
    if ref is None:
        return None
    money = lambda value: None if value is None else f"{value:.2f}"  # noqa: E731
    return {"state": ref.state, "number": ref.invoice_number, "status": ref.status, "currency": ref.currency,
            "total": money(ref.total), "paid": money(ref.paid), "withheld": money(ref.withheld),
            "open": money(ref.open_amount)}


def _cover_waiting(db: Session, ids: list[str], refs: dict) -> set[str]:
    """Requests with cover that money could still start: waiting, on a contract that can be covered, and not ended on
    the day the money came. Cover that can no longer start (ended, cancelled, lost, archived client) is not one."""
    found = db.execute(
        select(BillingRequestLine.request_id, Entitlement.start_date, Entitlement.end_date, Agreement.client_id)
        .join(AgreementLine, AgreementLine.id == BillingRequestLine.agreement_line_id)
        .join(Agreement, Agreement.id == AgreementLine.agreement_id)
        .join(Entitlement, Entitlement.agreement_line_id == AgreementLine.id)
        .where(BillingRequestLine.request_id.in_(ids), BillingRequestLine.live, AgreementLine.state == "live",
               Agreement.status.in_(billing.BILLABLE), Entitlement.status == "waiting")).all()
    archived = clients.archived_ids(db, list({client_id for *_, client_id in found}))
    today, waiting = today_in("Africa/Cairo"), set()
    for request_id, start, end, client_id in found:
        ref = refs.get(request_id)
        days = [p["date"] for p in (ref.payments if ref else []) if not p["reversed"]]
        paid_on = min(dt.date.fromisoformat(max(days)), today) if days else today
        if client_id not in archived and (end is None or max(start or paid_on, paid_on) <= end):
            waiting.add(request_id)
    return waiting


def _messages(db: Session, ids: list[str]) -> dict:
    """(request id, type) to "pending" (on its way) or "parked" (stopped, and nothing later of its type got through)."""
    rows = db.execute(select(Outbox.record_id, Outbox.type, Outbox.state, Outbox.created_at)
                      .where(Outbox.record_id.in_(ids), Outbox.type.in_((REQUESTED, CANCELLED)))
                      .order_by(Outbox.created_at)).all()
    latest, pending = {}, set()
    for record_id, kind, state, _ in rows:
        latest[(record_id, kind)] = state
        if state == PENDING:
            pending.add((record_id, kind))
    return {key: "pending" if key in pending else "parked"
            for key, state in latest.items() if key in pending or state == PARKED}


def send_again(db: Session, request_id: str) -> list[str]:
    """The types put on their way. Empty: unknown, or closed (Finance has answered it), or already on its way."""
    request = db.scalar(select(BillingRequest).where(BillingRequest.id == request_id).with_for_update()
                        .execution_options(populate_existing=True))
    if request is None or request.state != "open":
        return []
    sent = []
    for kind in (REQUESTED, CANCELLED):
        if kind == CANCELLED and request.cancel_asked_at is None:
            continue
        rows = db.scalars(select(Outbox).where(Outbox.record_id == request.id, Outbox.type == kind)
                          .order_by(Outbox.created_at.desc()).with_for_update()).all()
        if any(row.state == PENDING for row in rows):
            continue
        if rows and rows[0].state == PARKED:
            resend(db, Outbox, rows[0].id)
        elif rows:
            _enqueue(db, request, kind, rows[0].payload, rows[0].record_version, rows[0].occurred_at)
        elif kind == REQUESTED:
            _enqueue(db, request, kind, _rebuilt(db, request), 1, _moment(request.asked_at))
        else:
            name = names_of(db, [request.cancel_asked_by]).get(request.cancel_asked_by, "")[:255]
            _enqueue(db, request, kind, {"reason": request.cancel_reason,
                                         "cancelled_by": {"id": request.cancel_asked_by, "name": name}},
                     request.version, _moment(request.cancel_asked_at))
        sent.append(kind)
    db.flush()
    return sent


def _moment(at: dt.datetime) -> str:
    return at.astimezone(dt.timezone.utc).isoformat().replace("+00:00", "Z")


def _enqueue(db: Session, request: BillingRequest, kind: str, payload: dict, version: int, occurred_at: str) -> None:
    """A new message id, so HRFlow does not drop it as one it has seen; its version decides what it changes."""
    enqueue(db, Outbox, Envelope(id=str(uuid.uuid4()), type=kind, schema_version=1, producer=messages.PRODUCER,
                                 record_id=request.id, record_version=version, payload=payload,
                                 occurred_at=occurred_at), "hrflow")


def _rebuilt(db: Session, request: BillingRequest) -> dict:
    """`billing.requested` from what is stored; who pays and the names are as they are now."""
    agreement = db.get(Agreement, request.agreement_id)
    found = db.execute(select(BillingRequestLine, AgreementLine.client_product_id)
                       .join(AgreementLine, AgreementLine.id == BillingRequestLine.agreement_line_id)
                       .where(BillingRequestLine.request_id == request.id)).all()
    places = clients.places(db, {product for _, product in found})
    sites = clients.site_names(db, {line.site_id for line, _ in found})
    rows = sorted(((billing.Askable(line.agreement_line_id, line.site_id, sites[line.site_id], line.product_id,
                                    places[product].product_name, line.period_start, line.period_end, line.amount,
                                    False, None), line.description) for line, product in found),
                  key=lambda one: (one[0].site_name, one[0].product_name, one[0].line_id))
    name = names_of(db, [request.asked_by]).get(request.asked_by, "")[:255]
    client_name = clients.client_names(db, [agreement.client_id])[agreement.client_id]
    return billing._payload(request, agreement, client_name, clients.payer(db, request.billed_to_id), rows,
                            {"id": request.asked_by, "name": name})
