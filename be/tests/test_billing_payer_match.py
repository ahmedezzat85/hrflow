"""BIL-7: matching a payer of Contracts to a customer, and Arabic names in the duplicate check. Made-up data only."""
import threading
import uuid

import pytest

pytest.importorskip("platform_kit")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from test_billing_requests import (  # noqa: E402
    _invoices_of, _matched, _message, _receive, _states, _stored, make,  # noqa: F401
)
from test_sign_in_access_race import pg  # noqa: E402,F401
from test_sign_in_codes import link_on, support  # noqa: E402,F401

from finance.name_match import name_key, name_keys, similar  # noqa: E402

API = "/api/finance/billing"
ARABIC = "مركز النور للأشعة"
ARABIC_VARIANT = "مَركز النـور للاشعه"  # other hamza, ha for ta marbuta, marks and a stretched letter


@pytest.fixture()
def api(make):  # noqa: F811
    """The billing routes as main.py mounts them with the link on."""
    from finance.routers import billing

    app = FastAPI()
    app.include_router(billing.router)
    return TestClient(app)


def _customer(make, name=None, **fields):  # noqa: F811
    from finance.models import CustomerDB

    with make() as db:
        customer = CustomerDB(name=name or f"Example {uuid.uuid4().hex[:10]}", **fields)
        db.add(customer)
        db.commit()
        return customer.id


def _waiting_request(make, payer_id=None, **payer):  # noqa: F811
    """A request of an unmatched payer: returns (message, the stored request's id)."""
    message = _message(payer_id)
    suffix = uuid.uuid4().hex[:8]
    message["payload"]["payer"] |= {
        "name": f"Payer {suffix}", "name_ar": None, "legal_name": None, "tax_number": None,
    } | payer
    assert _receive(make, message) == "applied"
    row, invoice = _stored(make, message)
    assert row.state == "waiting_payer" and invoice is None
    return message, row.id


def _match(api, cookies, request_id, **body):
    return api.post(f"{API}/requests/{request_id}/match", cookies=cookies, json=body)


def _payer_view(api, cookies, request_id):
    response = api.get(f"{API}/requests/{request_id}/payer", cookies=cookies)
    assert response.status_code == 200, response.text
    return response.json()


def _matches_of(make, payer_id):  # noqa: F811
    from finance.models import PayerMatchDB

    with make() as db:
        return [(m.customer_id, m.matched_by) for m in db.query(PayerMatchDB).filter(PayerMatchDB.payer_id == payer_id)]


# ---- names -----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("first,second", [
    (ARABIC, ARABIC), (ARABIC, ARABIC_VARIANT), ("إيمان", "ايمان"), ("آلاء", "الاء"), ("مستشفى", "مستشفي"),
    ("Apex, Health Ltd.", "apex  health"), ("Cafe Ltd", "Café"), ("مركز ٢٤", "مركز 24"),
])
def test_spellings_of_one_name_are_the_same(first, second):
    assert name_key(first) == name_key(second) != ""


def test_different_and_near_names():
    assert name_key("مركز النور") != name_key("مركز الأمل")
    assert similar(name_key("مركز النور"), name_key(ARABIC))
    assert similar(name_key("Atlas Health Trade"), name_key("Atlas Helth Trade"))
    assert not similar(name_key("مركز"), name_key(ARABIC))  # too short to suggest
    assert not similar(name_key("Atlas Health"), name_key("Delta Medical"))


def test_the_duplicate_check_compares_arabic_names(make, api, admin_cookies):  # noqa: F811
    from finance.repositories.customers_repository import CustomersRepository

    name = f"{ARABIC} {uuid.uuid4().hex[:6]}"
    customer = _customer(make, name)
    other = _customer(make, f"Imaging {uuid.uuid4().hex[:6]}", legal_name="مستشفى الأمل")
    with make() as db:
        check = CustomersRepository(db).find_duplicate_candidates
        found = check(name=name.replace("أ", "ا").replace("ة", "ه"))
        assert [(c["id"], c["matched_field"]) for c in found] == [(customer, "name")]
        assert [c["id"] for c in check(legal_name="مستشفي الامل")] == [other]
        assert check(name="مركز لا يشبه أي اسم") == []


@pytest.mark.parametrize("first,second", [
    ("Acme Trading {tag}", "Acme Trading {tag} (شركة أكمي)"),
    ("شركة أكمي {tag}", "Acme {tag} - شركة أكمي"),
])
def test_a_bilingual_name_is_found_by_either_half(make, api, admin_cookies, first, second):  # noqa: F811
    from finance.repositories.customers_repository import CustomersRepository

    tag = uuid.uuid4().hex[:6]
    customer = _customer(make, second.format(tag=tag))
    with make() as db:
        check = CustomersRepository(db).find_duplicate_candidates
        assert [c["id"] for c in check(name=first.format(tag=tag))] == [customer]
    _m, request_id = _waiting_request(make, name=first.format(tag=tag))
    # listed for the accountant as a guess: one half is not the whole name
    found = _payer_view(api, admin_cookies, request_id)["candidates"]
    assert [(c["id"], c["reason"]) for c in found] == [(customer, "similar_name")]


def test_digits_alone_are_not_a_name():
    assert not name_keys("مركز النور 24") & name_keys("مستشفى الأمل 24")


def _activity(payer_id, make):  # noqa: F811
    from finance.models import PayerMatchDB
    from models_db import AuditLogDB

    with make() as db:
        match = db.query(PayerMatchDB).filter(PayerMatchDB.payer_id == payer_id).one()
        rows = db.query(AuditLogDB).filter(AuditLogDB.target_type == "payer_match",
                                           AuditLogDB.target_id == str(match.id)).order_by(AuditLogDB.id).all()
        return [(r.action, r.actor_email, r.details) for r in rows]


def test_matching_and_changing_a_match_are_recorded(make, api, admin_cookies):  # noqa: F811
    message, request_id = _waiting_request(make)
    payer = message["payload"]["payer"]["id"]
    wrong, right = _customer(make), _customer(make)
    _match(api, admin_cookies, request_id, customer_id=wrong)
    number = _stored(make, message)[1].invoice_number
    _match(api, admin_cookies, request_id, customer_id=right, expected_customer_id=wrong)
    _match(api, admin_cookies, request_id, customer_id=right, expected_customer_id=right)  # nothing new to record
    assert _activity(payer, make) == [
        ("payer.matched", "admin@hrflow.test", f"old customer -; new customer {wrong}; drafts {number}"),
        ("payer.match_changed", "admin@hrflow.test", f"old customer {wrong}; new customer {right}; drafts -"),
    ]


def test_a_customer_deactivated_since_gets_no_draft(make, api, admin_cookies):  # noqa: F811
    from finance.models import CustomerDB

    payer, customer = _matched(make)
    with make() as db:
        db.get(CustomerDB, customer).is_active = False
        db.commit()
    message = _message(payer)
    assert _receive(make, message) == "applied"
    row, invoice = _stored(make, message)
    assert row.state == "waiting_payer" and invoice is None
    listed = [r for r in api.get(f"{API}/waiting", cookies=admin_cookies).json() if r["request_id"] == row.id]
    assert listed[0]["matched_customer"]["is_active"] is False
    refused = _match(api, admin_cookies, row.id, customer_id=customer, expected_customer_id=customer)
    assert refused.status_code == 400 and "inactive" in refused.json()["detail"]
    assert _invoices_of(make, customer) == 0
    other = _customer(make)
    assert _match(api, admin_cookies, row.id, customer_id=other, expected_customer_id=customer).status_code == 200
    assert _stored(make, message)[1].customer_id == other


# ---- the waiting list and the window ---------------------------------------------------------------------------------

def test_a_waiting_request_is_listed_until_its_payer_is_matched(make, api, admin_cookies):  # noqa: F811
    message, request_id = _waiting_request(make, name_ar=ARABIC, tax_number="300-112-455")
    listed = [r for r in api.get(f"{API}/waiting", cookies=admin_cookies).json() if r["request_id"] == request_id]
    assert listed == [{
        "request_id": request_id, "agreement_number": "C-2027-001", "client_name": "Example Hospital",
        "payer_name": message["payload"]["payer"]["name"], "tax_number": "300-112-455",
        "asked_by": "Example Officer", "asked_at": "2027-02-01T09:30:00Z", "amount_before_tax": "1000.00",
        "currency": "USD", "cancelled": None, "matched_customer": None,
    }]
    customer = _customer(make)
    assert _match(api, admin_cookies, request_id, customer_id=customer).status_code == 200
    assert request_id not in [r["request_id"] for r in api.get(f"{API}/waiting", cookies=admin_cookies).json()]


def test_likely_customers_tax_number_first_then_names(make, api, admin_cookies):  # noqa: F811
    tax = f"300-{uuid.uuid4().hex[:6]}"
    word = uuid.uuid4().hex[:6]
    name = f"مركز الشفاء {word} للأشعة"
    by_tax = [_customer(make, tax_id=tax), _customer(make, tax_id=tax.replace("-", " "))]
    by_name = _customer(make, f"مركز الشفاء {word} للاشعه")
    near = _customer(make, legal_name=f"مركز الشفاء {word}")
    _customer(make, f"Unrelated {uuid.uuid4().hex[:8]}")
    _message_, request_id = _waiting_request(make, name=name, tax_number=tax)

    view = _payer_view(api, admin_cookies, request_id)
    found = [(c["id"], c["reason"]) for c in view["candidates"]]
    assert sorted(found[:2]) == sorted((i, "tax_number") for i in by_tax)  # two with one tax number: both
    assert found[2:] == [(by_name, "arabic_name"), (near, "similar_name")]
    assert view["match"] is None and view["payer"]["name"] == name


def test_the_match_of_a_moved_duplicate_is_suggested_not_applied(make, api, admin_cookies):  # noqa: F811
    old_payer, customer = _matched(make)
    message = _message()
    message["payload"]["payer"] |= {"name": f"Kept {uuid.uuid4().hex[:8]}", "name_ar": None, "legal_name": None,
                                    "tax_number": None, "merged_ids": [old_payer]}
    _receive(make, message)
    row, invoice = _stored(make, message)
    assert row.state == "waiting_payer" and invoice is None
    view = _payer_view(api, admin_cookies, row.id)
    assert [(c["id"], c["reason"]) for c in view["candidates"]] == [(customer, "matched_before")]


# ---- matching --------------------------------------------------------------------------------------------------------

def test_matching_drafts_every_waiting_request_and_is_remembered(make, api, admin_cookies):  # noqa: F811
    payer = str(uuid.uuid4())
    first, first_id = _waiting_request(make, payer)
    second, _second_id = _waiting_request(make, payer)
    other, _other_id = _waiting_request(make)
    customer = _customer(make, payment_terms_days=10, withholding_tax_rate=3)

    result = _match(api, admin_cookies, first_id, customer_id=customer)
    assert result.status_code == 200, result.text
    assert result.json()["failed"] == 0 and len(result.json()["drafted"]) == 2
    for message in (first, second):
        row, invoice = _stored(make, message)
        assert row.state == "drafted" and invoice.status == "draft" and invoice.customer_id == customer
        assert _states(make, message)[-1][1]["state"] == "drafted"
        assert [v for v, _ in _states(make, message)] == [1, 2]
    assert _stored(make, other)[0].state == "waiting_payer"
    assert _matches_of(make, payer) == [(customer, "admin@hrflow.test")]

    later = _message(payer)
    _receive(make, later)
    assert _stored(make, later)[0].state == "drafted"


def test_several_payers_may_be_one_customer(make, api, admin_cookies):  # noqa: F811
    customer = _customer(make)
    for _ in range(2):
        _m, request_id = _waiting_request(make)
        assert _match(api, admin_cookies, request_id, customer_id=customer).status_code == 200
    assert _invoices_of(make, customer) == 2


def test_a_new_customer_is_created_from_the_details_and_matched(make, api, admin_cookies):  # noqa: F811
    from finance.models import CustomerDB

    message, request_id = _waiting_request(make)
    name = f"مركز جديد {uuid.uuid4().hex[:8]}"
    body = {"name": name, "tax_id": "300-000-001", "billing_address": "1 Example Street", "default_currency": "USD"}
    result = _match(api, admin_cookies, request_id, new_customer=body)
    assert result.status_code == 200, result.text
    with make() as db:
        customer = db.get(CustomerDB, result.json()["customer_id"])
        assert (customer.name, customer.tax_id, customer.billing_address) == (name, "300-000-001", "1 Example Street")
    assert _stored(make, message)[1].customer_id == result.json()["customer_id"]


def test_a_taken_name_creates_nothing_and_leaves_the_request_waiting(make, api, admin_cookies):  # noqa: F811
    name = f"Example Taken {uuid.uuid4().hex[:8]}"
    _customer(make, name)
    message, request_id = _waiting_request(make)
    refused = _match(api, admin_cookies, request_id, new_customer={"name": name})
    assert refused.status_code == 400
    assert _stored(make, message)[0].state == "waiting_payer"
    assert _matches_of(make, message["payload"]["payer"]["id"]) == []


def test_the_choice_must_be_one_active_customer(make, api, admin_cookies):  # noqa: F811
    _m, request_id = _waiting_request(make)
    inactive = _customer(make, is_active=False)
    assert _match(api, admin_cookies, request_id).status_code == 422
    assert _match(api, admin_cookies, request_id, customer_id=1, new_customer={"name": "X"}).status_code == 422
    assert _match(api, admin_cookies, request_id, new_customer={"name": "  "}).status_code == 400
    assert _match(api, admin_cookies, request_id, customer_id=999999).status_code == 404
    assert _match(api, admin_cookies, request_id, customer_id=inactive).status_code == 400
    assert _match(api, admin_cookies, 999999, customer_id=inactive).status_code == 404


def test_changing_a_match_leaves_invoices_already_made(make, api, admin_cookies):  # noqa: F811
    payer = str(uuid.uuid4())
    message, request_id = _waiting_request(make, payer)
    wrong, right = _customer(make), _customer(make)
    assert _match(api, admin_cookies, request_id, customer_id=wrong).status_code == 200

    # a screen that did not see the match is refused
    refused = _match(api, admin_cookies, request_id, customer_id=right)
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "payer_already_matched"
    assert _match(api, admin_cookies, request_id, customer_id=right, expected_customer_id=wrong).status_code == 200

    assert _stored(make, message)[1].customer_id == wrong
    later = _message(payer)
    _receive(make, later)
    assert _stored(make, later)[1].customer_id == right
    mine = [m for m in api.get(f"{API}/matches", cookies=admin_cookies).json() if m["customer_id"] == right]
    assert len(mine) == 1 and mine[0]["matched_by"] == "admin@hrflow.test"


def test_one_request_that_cannot_be_drafted_does_not_stop_the_others(make, api, admin_cookies, monkeypatch, caplog):  # noqa: F811,E501
    from finance.services import billing_requests

    payer = str(uuid.uuid4())
    bad, bad_id = _waiting_request(make, payer)
    good, _good_id = _waiting_request(make, payer)
    customer = _customer(make)
    real = billing_requests.make_draft

    def breaks_on_one(db, row, chosen):
        invoice = real(db, row, chosen)  # breaks after the invoice is written: it must go with its request
        if row.id == bad_id:
            raise RuntimeError("made-up failure")
        return invoice

    monkeypatch.setattr(billing_requests, "make_draft", breaks_on_one)
    result = _match(api, admin_cookies, bad_id, customer_id=customer)
    assert result.status_code == 200 and result.json()["failed"] == 1 and len(result.json()["drafted"]) == 1
    assert _stored(make, bad)[0].state == "waiting_payer" and _stored(make, bad)[1] is None
    assert _stored(make, good)[0].state == "drafted"
    assert _invoices_of(make, customer) == 1
    assert [v for v, _ in _states(make, bad)] == [1]
    listed = [r for r in api.get(f"{API}/waiting", cookies=admin_cookies).json() if r["request_id"] == bad_id]
    assert listed[0]["matched_customer"]["id"] == customer

    # pressing again makes the missing draft, and only that one
    monkeypatch.setattr(billing_requests, "make_draft", real)
    again = _match(api, admin_cookies, bad_id, customer_id=customer, expected_customer_id=customer)
    assert again.status_code == 200 and len(again.json()["drafted"]) == 1
    assert _invoices_of(make, customer) == 2


# ---- permissions and the link ----------------------------------------------------------------------------------------

def _person_with(*permissions):
    from test_sign_in_codes import _person

    _user_id, cookie, _sid = _person(permissions=permissions, name="Example Reader")
    return cookie if isinstance(cookie, dict) else {"hrflow_session": cookie}


def test_without_customer_write_the_window_is_read_only_and_the_api_refuses(make, api):  # noqa: F811
    message, request_id = _waiting_request(make)
    customer = _customer(make)
    reader = _person_with("finance.invoice.read", "finance.invoice.write", "finance.customer.read")
    assert api.get(f"{API}/waiting", cookies=reader).status_code == 200
    assert api.get(f"{API}/matches", cookies=reader).status_code == 200
    _payer_view(api, reader, request_id)
    for body in ({"customer_id": customer}, {"new_customer": {"name": "Example Refused"}}):
        assert _match(api, reader, request_id, **body).status_code == 403
    assert _stored(make, message)[0].state == "waiting_payer"
    assert _matches_of(make, message["payload"]["payer"]["id"]) == []


@pytest.mark.parametrize("permission", ["finance.invoice.read", "finance.customer.read"])
def test_reading_needs_both_invoices_and_customers(make, api, permission):  # noqa: F811
    person = _person_with(permission)
    assert api.get(f"{API}/waiting", cookies=person).status_code == 403
    assert api.get(f"{API}/waiting").status_code == 401


def test_with_the_link_off_the_routes_do_not_exist():
    import os
    import subprocess
    import sys

    env = os.environ | {"PLATFORM_LINK_ENABLED": "false"}
    probe = ("import sys, main; "
             "assert not [r for r in main.app.routes if getattr(r, 'path', '').startswith('/api/finance/billing')]; "
             "assert 'finance.routers.billing' not in sys.modules")
    done = subprocess.run([sys.executable, "-c", probe], cwd=os.path.dirname(os.path.dirname(__file__)), env=env,
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]


# ---- two accountants at once (PostgreSQL) ----------------------------------------------------------------------------

@pytest.mark.parametrize("new", [False, True])
def test_two_accountants_match_at_once(pg, new):  # noqa: F811
    from fastapi import HTTPException

    from finance.models import CustomerDB, PayerMatchDB, SalesInvoiceDB
    from finance.schemas import CustomerCreate
    from finance.services import payer_matching

    message, request_id = _waiting_request(pg)
    choices = [None, None] if new else [_customer(pg), _customer(pg)]
    start = threading.Barrier(2)
    results = []

    def run(n):
        with pg() as db:
            start.wait(timeout=30)
            try:
                payer_matching.match_payer(
                    db, request_id, actor=f"accountant{n}@example.test", customer_id=choices[n],
                    new_customer=CustomerCreate(name=f"Example New {n}") if new else None, expected_customer_id=None)
                results.append("matched")
            except HTTPException as refused:
                results.append(refused.status_code)

    threads = [threading.Thread(target=run, args=(n,)) for n in (0, 1)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert sorted(results, key=str) == [409, "matched"]
    with pg() as db:
        assert db.query(PayerMatchDB).count() == 1 and db.query(SalesInvoiceDB).count() == 1
        assert db.query(CustomerDB).count() == (1 if new else 2)
