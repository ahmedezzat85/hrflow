"""BIL-6: the daily check of billing differences between Finance and Contracts. Made-up data only.

Support is stood in for by a client that answers with its records (shape: the example `billing.check.v1`)."""
import copy
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest

pytest.importorskip("platform_kit")

from platform_kit import messages as kit  # noqa: E402
from invoice_test_helpers import make_account, receipt  # noqa: E402
from test_billing_draft_review import BILLING, _draft, api  # noqa: E402,F401
from test_billing_payer_match import _person_with as person  # noqa: E402
from test_billing_reissue import _issue  # noqa: E402
from test_billing_requests import _message, _states, _stored, make  # noqa: E402,F401
from test_sign_in_access_race import pg  # noqa: E402,F401
from test_sign_in_codes import link_on, support  # noqa: E402,F401


class Contracts:
    """What Support answers. `records` is changed by the tests."""

    def __init__(self):
        self.records, self.posted, self.down, self.during = [], [], False, None
        self.page = 500
        self.sent = ["billing.requested"]

    def handle(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("made-up")
        assert request.headers["authorization"] == "Bearer made-up"
        if request.method == "POST":
            self.posted.append(request.url.path)
            return httpx.Response(200, json={"sent": self.sent})
        after = request.url.params.get("after")
        rows = sorted((r for r in self.records if after is None or r["id"] > after), key=lambda r: r["id"])
        if self.during:
            self.during()
        more = len(rows) > self.page
        rows = rows[:self.page]
        return httpx.Response(200, json={"records": rows, "next": rows[-1]["id"] if more else None})


class _Signer:
    def headers(self, audience):
        assert audience == "support"
        return {"Authorization": "Bearer made-up"}


@pytest.fixture()
def contracts(monkeypatch):
    from platform_link import billing_check

    fake = Contracts()
    monkeypatch.setattr(billing_check, "make_client", lambda: (
        httpx.Client(base_url="http://support.test", transport=httpx.MockTransport(fake.handle)), _Signer()))
    return fake


def _record(request_id=None, held=None, **changes):
    """Support's record of a request. `held`: the state Finance sent, which Support then holds a copy of."""
    record = copy.deepcopy(kit.example("billing.check.v1")["records"][0])
    record |= {"id": request_id or str(uuid.uuid4()), "cover_waiting": False, "held_version": 0, "copy": None}
    if held is not None:
        version, state = held
        invoice = state["invoice"]
        keys = ("number", "status", "currency", "total", "paid", "withheld", "open")
        record |= {"held_version": version,
                   "copy": {"state": state["state"]} | {k: invoice and invoice[k] for k in keys}}
    return record | changes


def _held(make, message):  # noqa: F811
    return max(_states(make, message), key=lambda one: one[0])


def _agreeing(make, message, **changes):  # noqa: F811
    return _record(message["record_id"], _held(make, message), **changes)


def _delivered(make):  # noqa: F811
    from platform_link.models import PlatformOutbox

    with make() as db:
        db.query(PlatformOutbox).filter(PlatformOutbox.state == "pending").update(
            {"state": "delivered", "delivered_at": datetime.now(timezone.utc) - timedelta(hours=1)})
        db.commit()


def _check(make):  # noqa: F811
    from platform_link import billing_check

    return billing_check.run_check(make)


def _list(make):  # noqa: F811
    from platform_link import billing_check

    with make() as db:
        return billing_check.listed(db)


def _found(make):  # noqa: F811
    return {d["agreement_number"]: (d["kind"], d["what"]) for d in _list(make)["differences"]}


def _numbered(make, message, number):  # noqa: F811
    """Gives a request its own contract number, so differences can be told apart."""
    from finance.models import BillingRequestDB

    with make() as db:
        row = db.query(BillingRequestDB).filter(BillingRequestDB.request_id == message["record_id"]).one()
        row.agreement_number = number
        db.commit()


def test_one_check_finds_each_kind_and_each_clears_when_the_two_agree(make, api, app_client, admin_cookies,
                                                                    contracts):  # noqa: F811
    from platform_link.models import PlatformOutbox

    # state_differs: Contracts still holds the draft of an invoice that was issued
    differs, _row, invoice = _draft(make)
    old = _held(make, differs)
    _issue(api, admin_cookies, invoice.id)
    # cover_not_started: paid, Contracts has the copy, cover still waits
    uncovered, _row, paid_invoice = _draft(make)
    _issue(api, admin_cookies, paid_invoice.id)
    _pay(app_client, admin_cookies, paid_invoice)
    # message_parked: a state that is stopped and newer than what Contracts holds
    stopped, _row, stopped_invoice = _draft(make)
    stopped_old = _held(make, stopped)
    _issue(api, admin_cookies, stopped_invoice.id)
    # unknown_to_contracts
    unknown, _row, _invoice = _draft(make)
    for message, number in ((differs, "C-DIFF"), (uncovered, "C-COVER"), (stopped, "C-STOP"), (unknown, "C-UNKNOWN")):
        _numbered(make, message, number)
    _delivered(make)
    with make() as db:
        parked = db.query(PlatformOutbox).filter(PlatformOutbox.record_id == stopped["record_id"]).all()
        newest = max(parked, key=lambda r: r.record_version)
        newest.state, newest.delivered_at = "parked", None
        db.commit()
    missing = _record(agreement_number="C-MISSING")
    contracts.records = [
        missing,
        _record(differs["record_id"], old, agreement_number="C-DIFF"),
        _agreeing(make, uncovered, agreement_number="C-COVER", cover_waiting=True),
        _record(stopped["record_id"], stopped_old, agreement_number="C-STOP"),
    ]
    contracts.page = 2  # read over two pages

    assert _check(make) is True
    assert _found(make) == {
        "C-MISSING": ("missing_in_finance", None), "C-DIFF": ("state_differs", "invoice_differs"),
        "C-COVER": ("cover_not_started", None), "C-STOP": ("message_parked", None),
        "C-UNKNOWN": ("unknown_to_contracts", None),
    }
    listed = _list(make)
    assert listed["last_check"]["ok"] and listed["last_good_check"]
    rows = {d["agreement_number"]: d for d in listed["differences"]}
    assert rows["C-DIFF"]["contracts"]["status"] == "draft" and rows["C-DIFF"]["finance"]["status"] == "sent"
    assert rows["C-MISSING"]["finance"]["status"] is None and rows["C-MISSING"]["contracts"]["total"] == "1000.00"
    assert not rows["C-UNKNOWN"]["can_send"] and rows["C-MISSING"]["can_send"]

    # Send again: what each lacks is repeated
    held_before = {"C-DIFF": differs, "C-COVER": uncovered, "C-STOP": stopped}
    for name, message in held_before.items():
        version = _held(make, message)[0]
        sent = api.post(f"{BILLING}/differences/{rows[name]['id']}/send-again", cookies=admin_cookies)
        assert sent.status_code == 200, sent.text
        assert _held(make, message)[0] == version + 1
    assert api.post(f"{BILLING}/differences/{rows['C-MISSING']['id']}/send-again",
                    cookies=admin_cookies).status_code == 200
    assert contracts.posted == [f"/internal/v1/billing/requests/{missing['id']}/resend"]
    nothing = api.post(f"{BILLING}/differences/{rows['C-UNKNOWN']['id']}/send-again", cookies=admin_cookies)
    assert (nothing.status_code, nothing.json()["detail"]["code"]) == (409, "nothing_to_send")

    # Nothing is resolved by sending: only a check that finds the two agree
    assert len(_list(make)["differences"]) == 5
    _delivered(make)
    contracts.records = [_agreeing(make, m, agreement_number=n) for n, m in held_before.items()]
    contracts.records.append(_agreeing(make, unknown, agreement_number="C-UNKNOWN"))
    assert _check(make) is True
    assert _found(make) == {}
    gone = api.post(f"{BILLING}/differences/{rows['C-DIFF']['id']}/send-again", cookies=admin_cookies)
    assert gone.json()["detail"]["code"] == "already_resolved"


def _pay(api, cookies, invoice):  # noqa: F811
    """A receipt in full, as the screen records it."""
    account = make_account(api, cookies, currency=invoice.currency)
    paid = receipt(api, cookies, invoice.id, account, invoice.total, currency=invoice.currency)
    assert paid.status_code == 201, paid.text


def test_a_request_that_stays_different_keeps_the_day_it_was_first_seen(make, contracts):  # noqa: F811
    from finance.models import BillingDifferenceDB

    contracts.records = [_record(agreement_number="C-MISSING")]
    assert _check(make)
    with make() as db:
        one = db.query(BillingDifferenceDB).one()
        one.first_seen_at = first = datetime.utcnow() - timedelta(days=3)
        db.commit()
    contracts.records = [contracts.records[0] | {"messages": {"requested": "parked", "cancelled": None}}]
    assert _check(make)
    with make() as db:
        one = db.query(BillingDifferenceDB).one()
        assert (one.kind, one.first_seen_at, one.resolved_at) == ("message_parked", first, None)


def test_when_contracts_cannot_be_reached_nothing_is_resolved(make, api, admin_cookies, contracts):  # noqa: F811
    contracts.records = [_record(agreement_number="C-MISSING")]
    assert _check(make)
    good = _list(make)["last_good_check"]
    contracts.down, contracts.records = True, []
    answer = api.post(f"{BILLING}/differences/check", cookies=admin_cookies)
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["last_check"]["ok"] is False and body["last_check"]["error"] == "Contracts could not be reached."
    assert body["last_good_check"] == good and len(body["differences"]) == 1
    row = body["differences"][0]["id"]
    refused = api.post(f"{BILLING}/differences/{row}/send-again", cookies=admin_cookies)
    assert (refused.status_code, refused.json()["detail"]["code"]) == (503, "contracts_unreachable")


@pytest.mark.parametrize("body", [{"records": [{"id": "x"}], "next": None}, {"next": None}, []])
def test_an_answer_that_cannot_be_read_changes_nothing(make, monkeypatch, body):  # noqa: F811
    from platform_link import billing_check

    monkeypatch.setattr(billing_check, "make_client", lambda: (httpx.Client(
        base_url="http://support.test",
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=body))), _Signer()))
    assert _check(make) is False
    assert _list(make)["last_good_check"] is None


def test_what_is_on_its_way_or_changes_during_a_check_is_not_a_difference(make, api, admin_cookies, contracts):  # noqa: F811
    message, _row, invoice = _draft(make)
    _delivered(make)
    contracts.records = [_agreeing(make, message)]
    contracts.during = lambda: _issue(api, admin_cookies, invoice.id)  # the state is queued while Support is read
    assert _check(make)
    assert _found(make) == {}
    contracts.during = None
    assert _check(make)  # still to be delivered
    assert _found(make) == {}
    _delivered(make)
    contracts.records = [_agreeing(make, message)]
    late = _message()
    contracts.during = lambda: _arrives(make, late)  # a request that Support's pages did not hold yet
    assert _check(make)
    assert _found(make) == {}


def _arrives(make, message):  # noqa: F811
    from test_billing_requests import _receive

    _receive(make, message)


def test_a_cancellation_that_did_not_arrive(make, api, admin_cookies, contracts):  # noqa: F811
    message, _row, _invoice = _draft(make)
    _delivered(make)
    contracts.records = [_agreeing(make, message, cancel_asked=True)]
    assert _check(make)
    one = _list(make)["differences"][0]
    assert (one["kind"], one["what"], one["contracts"]["status"]) == ("state_differs", "cancel_not_received",
                                                                      "cancelled")
    assert api.post(f"{BILLING}/differences/{one['id']}/send-again", cookies=admin_cookies).status_code == 200
    assert contracts.posted == [f"/internal/v1/billing/requests/{message['record_id']}/resend"]


def test_closed_on_one_side_only(make, contracts):  # noqa: F811
    """Architecture test 12, the parts Finance sees: a restored side differs until both say the same."""
    message, row, _invoice = _draft(make)
    _delivered(make)
    contracts.records = [_agreeing(make, message, state="refused")]
    contracts.records.append(_record(state="refused", agreement_number="C-OLD"))  # closed and not held: agreed
    assert _check(make)
    one = _list(make)["differences"][0]
    assert (one["kind"], one["what"], one["can_send"]) == ("state_differs", "closed_in_contracts", False)
    assert len(_list(make)["differences"]) == 1


def test_closed_in_contracts_is_not_sent_even_with_a_stopped_state(make, api, admin_cookies, contracts):  # noqa: F811
    from platform_link.models import PlatformOutbox

    message, _row, _invoice = _draft(make)
    contracts.records = [_agreeing(make, message, state="refused", held_version=0)]
    with make() as db:
        db.query(PlatformOutbox).filter(PlatformOutbox.record_id == message["record_id"]).update({"state": "parked"})
        db.commit()
    assert _check(make)
    one = _list(make)["differences"][0]
    assert not one["can_send"]
    sent = api.post(f"{BILLING}/differences/{one['id']}/send-again", cookies=admin_cookies)
    assert (sent.status_code, sent.json()["detail"]["code"]) == (409, "nothing_to_send")


def test_a_failure_of_any_kind_is_recorded(make, monkeypatch, contracts):  # noqa: F811
    from finance.models import BillingDifferenceDB
    from platform_link import billing_check

    contracts.records = [_record(agreement_number="C-MISSING")]
    real = billing_check.apply

    def broken(db, records, started):
        real(db, records, started)
        raise RuntimeError("made-up detail")

    monkeypatch.setattr(billing_check, "apply", broken)
    assert _check(make) is False
    listed = _list(make)
    assert listed["last_check"]["ok"] is False and "made-up" not in listed["last_check"]["error"]
    with make() as db:
        assert db.query(BillingDifferenceDB).count() == 0  # rolled back
        assert not billing_check.due(db)  # tried again in an hour, not at once

    def no_key():
        raise FileNotFoundError("made-up")

    monkeypatch.setattr(billing_check, "make_client", no_key)
    assert _check(make) is False


def test_a_save_while_finance_is_compared_is_not_a_difference(make, monkeypatch, contracts):  # noqa: F811
    from finance.models import SalesInvoiceDB
    from platform_link import billing_check

    message, _row, invoice = _draft(make)
    _delivered(make)
    contracts.records = [_agreeing(make, message)]
    real = billing_check._outbox

    def saved_after(db, started):
        found = real(db, started)
        db.get(SalesInvoiceDB, invoice.id).invoice_number = "INV-EXAMPLE-LATE"
        db.flush()
        return found

    monkeypatch.setattr(billing_check, "_outbox", saved_after)
    assert _check(make)
    assert _found(make) == {}


def test_nothing_sent_is_said_and_not_audited(make, api, admin_cookies, contracts):  # noqa: F811
    from models_db import AuditLogDB

    contracts.records = [_record(agreement_number="C-MISSING")]
    assert _check(make)
    one = _list(make)["differences"][0]["id"]
    contracts.sent = []
    answer = api.post(f"{BILLING}/differences/{one}/send-again", cookies=admin_cookies)
    assert answer.status_code == 409 and answer.json()["detail"]["message"] == "Nothing to send; check again."
    with make() as db:
        assert db.query(AuditLogDB).filter(AuditLogDB.action == "billing_check.sent_again").count() == 0


def test_a_state_sent_again_is_above_the_version_contracts_holds(make, api, admin_cookies, contracts):  # noqa: F811
    message, _row, _invoice = _draft(make)
    _delivered(make)
    contracts.records = [_agreeing(make, message, held_version=40)]
    contracts.records[0]["copy"]["number"] = "INV-EXAMPLE-LATER"  # Finance was restored from an older backup
    assert _check(make)
    one = _list(make)["differences"][0]
    assert api.post(f"{BILLING}/differences/{one['id']}/send-again", cookies=admin_cookies).status_code == 200
    assert _held(make, message)[0] == 41


def test_each_permission(make, api, contracts):  # noqa: F811
    contracts.records = [_record(agreement_number="C-MISSING")]
    assert _check(make)
    one = _list(make)["differences"][0]["id"]
    reader = person("finance.invoice.read")
    assert api.get(f"{BILLING}/differences", cookies=reader).status_code == 200
    for cookies, code in ((reader, 403), ({}, 401)):
        assert api.post(f"{BILLING}/differences/check", cookies=cookies).status_code == code
        assert api.post(f"{BILLING}/differences/{one}/send-again", cookies=cookies).status_code == code
    assert api.get(f"{BILLING}/differences", cookies=person("finance.customer.write")).status_code == 403
    assert contracts.posted == []


def test_the_worker_checks_once_a_day(make, contracts, monkeypatch):  # noqa: F811
    from finance.models import BillingCheckDB
    from platform_link import billing_check, worker

    def runs():
        with make() as db:
            return db.query(BillingCheckDB).count()

    billing_check.run_if_due(make)
    billing_check.run_if_due(make)
    assert runs() == 1
    with make() as db:
        db.query(BillingCheckDB).update({"started_at": datetime.utcnow() - timedelta(hours=25)})
        db.commit()
    contracts.down = True
    billing_check.run_if_due(make)
    billing_check.run_if_due(make)  # a failed one is tried again an hour later, not at once
    assert runs() == 2
    with make() as db:
        assert billing_check.due(db, datetime.utcnow() + timedelta(hours=2))
    assert worker.main(["--check-billing"], session_factory=make) == 1
    contracts.down = False
    assert worker.main(["--check-billing"], session_factory=make) == 0


# ---- at once (PostgreSQL) ----------------------------------------------------------------------------------------------

def test_two_checks_at_once_keep_one_line_per_request(pg, contracts):  # noqa: F811
    import threading

    contracts.records = [_record(agreement_number=f"C-{n}") for n in range(20)]
    results, start = [], threading.Barrier(2)

    def run():
        start.wait(timeout=30)
        results.append(_check(pg))

    threads = [threading.Thread(target=run) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert results == [True, True]
    assert len(_list(pg)["differences"]) == 20
