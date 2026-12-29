"""Invoice state for Contracts (BIL-3a): a save of an invoice or a receipt that belongs to a billing request sends
`billing.state`.

Nothing calls this module: it listens to every database session, because invoices and receipts are saved in many places
(issue, void, receipt, reversal, import, statement matching, settlements).

    after_flush      notes the invoices whose sent fields, or receipts, changed
    before_commit    for each that has a billing request: the whole current state, in the same transaction

- **It never fails the save.** Each request is read and sent inside its own savepoint; an error undoes only the message,
  is logged without values, and the daily check (BIL-6) finds the difference.
- **Two saves at once** wait for each other on the request's row, so each version holds what the one before it saved.
- **Already sent** in this transaction with the same content (billing_requests.send_state): not sent twice.
- **Not seen:** bulk statements and direct SQL. tests/test_billing_changes.py refuses new ones on these two tables.

With PLATFORM_LINK_ENABLED off nothing is noted or written.
"""
import logging

from sqlalchemy import event, inspect
from sqlalchemy.orm import Session, selectinload

from config import Config
from platform_link import save_notes

_KIND = "billing_invoice"
SENT_KIND = "billing_sent"  # request id -> the content already sent in this transaction
INVOICES, PAYMENTS = "finance_sales_invoices", "finance_payments"
INVOICE_FIELDS = ("invoice_number", "status", "issue_date", "due_date", "currency", "total")

log = logging.getLogger("hrflow.billing")


@event.listens_for(Session, "after_flush")
def _note_changes(session: Session, _flush_context) -> None:
    if not Config.PLATFORM_LINK_ENABLED:
        return
    for objects, changed in ((session.new, False), (session.dirty, True), (session.deleted, False)):
        for obj in objects:
            table = getattr(obj, "__tablename__", None)
            if table == INVOICES:
                # A new invoice belongs to no request yet: who links it sends the state itself.
                if objects is session.new:
                    continue
                attrs = inspect(obj).attrs
                if not changed or any(attrs[name].history.has_changes() for name in INVOICE_FIELDS):
                    save_notes.note(session, _KIND, obj.id)
            elif table == PAYMENTS:
                if changed and not session.is_modified(obj, include_collections=False):
                    continue
                moved_from = inspect(obj).attrs.related_invoice_id.history.deleted or ()
                for invoice_id in (obj.related_invoice_id, *moved_from):
                    if invoice_id is not None:
                        save_notes.note(session, _KIND, invoice_id)


def _write_messages(session: Session, notes: dict) -> None:
    try:
        from finance.models import BillingRequestDB

        with session.begin_nested():
            ids = [row_id for (row_id,) in session.query(BillingRequestDB.id)
                   .filter(BillingRequestDB.invoice_id.in_(list(notes))).order_by(BillingRequestDB.id)]
    except Exception as error:
        _log(None, error)
        return
    for row_id in ids:
        try:
            with session.begin_nested():
                _send(session, row_id)
        except Exception as error:  # a database error's text holds the values: only its type is logged
            _log(row_id, error)


def _send(session: Session, row_id: int) -> None:
    from finance.models import BillingRequestDB, SalesInvoiceDB
    from finance.services import billing_requests

    # Locked first, and everything read again: another save of this invoice may have finished while we waited.
    row = (session.query(BillingRequestDB).filter(BillingRequestDB.id == row_id)
           .with_for_update().populate_existing().one())
    invoice = (session.query(SalesInvoiceDB).options(selectinload(SalesInvoiceDB.payments))
               .filter(SalesInvoiceDB.id == row.invoice_id).populate_existing().first())
    if save_notes.noted(session, SENT_KIND).get(row.id) != billing_requests.state_payload(session, row):
        billing_requests.send_state(session, row, changed=True)
    del invoice  # held until here, so the state is built from what was just read


def _log(row_id, error: Exception) -> None:
    log.error("billing state of request #%s not sent: %s", row_id, type(error).__name__)


save_notes.register(_KIND, _write_messages)
