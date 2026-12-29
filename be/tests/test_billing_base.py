"""BIL-1a: the HRFlow base of billing through Finance. The tables' uniqueness rules, the new columns and the three
billing messages. Made-up data only."""
import copy

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import models_db  # noqa: F401 - the tables the finance ones point to
from db import Base
from finance.models import (BillingDifferenceDB, BillingRequestDB, CustomerDB, PayerMatchDB, PaymentDB, SalesInvoiceDB)


def _request(**kw):
    return BillingRequestDB(**{"source": "support", "request_id": "r-1", "kind": "contract",
                               "agreement_number": "C-2027-001", "payer_id": "p-1", "request": {}, "state": "drafted"}
                            | kw)


def _refused(db, row):
    with pytest.raises(IntegrityError):
        with db.begin_nested():
            db.add(row)
            db.flush()


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def test_a_request_is_stored_once_per_source(db):
    db.add(_request())
    db.add(_request(source="other"))
    db.flush()
    _refused(db, _request())
    _refused(db, _request(request_id="r-2", state="lost"))


def test_a_payer_is_one_customer_and_payers_may_share_one(db):
    customer = CustomerDB(name="Example Hospital")
    db.add(customer)
    db.flush()
    for payer in ("p-1", "p-2"):
        db.add(PayerMatchDB(source="support", payer_id=payer, customer_id=customer.id, matched_by="Example Accountant"))
    db.flush()
    _refused(db, PayerMatchDB(source="support", payer_id="p-1", customer_id=customer.id, matched_by="Someone"))


def test_one_open_difference_of_a_kind_per_request(db):
    def row(**kw):
        return BillingDifferenceDB(**{"source": "support", "request_id": "r-1", "kind": "state_differs"} | kw)

    first = row()
    db.add(first)
    db.flush()
    _refused(db, row())
    first.resolved_at = first.first_seen_at
    db.add(row())
    db.flush()


def test_the_new_columns_may_be_empty():
    for column in (SalesInvoiceDB.payment_link, PaymentDB.paid_by, PaymentDB.fee_ledger_transaction_id):
        assert column.property.columns[0].nullable


@pytest.mark.parametrize("kind", ["billing.requested", "billing.cancelled", "billing.state"])
def test_each_example_passes_and_an_unknown_field_is_refused(kind):
    messages = pytest.importorskip("platform_kit.messages")  # not in the production-only install
    data = copy.deepcopy(messages.example(f"{kind}.v1"))
    messages.Envelope.from_dict(data)
    data["payload"]["salary"] = "1.00"
    with pytest.raises(messages.ContractError):
        messages.Envelope.from_dict(data)
