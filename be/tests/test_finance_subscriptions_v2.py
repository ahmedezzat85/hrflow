"""
be/tests/test_finance_subscriptions_v2.py
X5 (D-031): expected charges generated idempotently, settle (link a payment or an Already paid bill), skip,
renewal advance, proof tracking that never blocks, and in-app attention items. No email, no scheduler.
"""
import importlib.util
import os
from datetime import date, datetime, timedelta

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from test_finance_books import _account, _tx

BE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = "/api/finance/subscriptions"
_n = {"v": 0}


def _months_ago(n: int) -> date:
    t = datetime.utcnow().date()
    idx = t.year * 12 + (t.month - 1) - n
    return date(idx // 12, idx % 12 + 1, 1)


def _vendor(client, cookies):
    _n["v"] += 1
    r = client.post("/api/finance/vendors", json={"name": f"V2 Vendor {_n['v']}", "category": "SaaS"}, cookies=cookies)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _sub(client, cookies, account_id=None, proof_expected=True, months_back=2, amount=100.0, **extra):
    payload = {
        "vendor_id": _vendor(client, cookies), "name": f"Tool {_n['v']}", "amount": amount, "currency": "USD", "billing_cycle": "monthly",
        "next_renewal_date": _months_ago(months_back).strftime("%Y-%m-%d"), "payment_account_id": account_id,
        "proof_expected": proof_expected, "proof_source": "email_inbox", "billing_email": "billing@vendor.test",
    }
    payload.update(extra)
    r = client.post(S, json=payload, cookies=cookies)
    assert r.status_code == 201, r.text
    return r.json()


def _charges(client, cookies, **params):
    q = "&".join(f"{k}={v}" for k, v in params.items())
    r = client.get(f"{S}/charges" + (f"?{q}" if q else ""), cookies=cookies)
    assert r.status_code == 200, r.text
    return r.json()


def test_generation_is_idempotent_and_runs_on_list(app_client, admin_cookies):
    sub = _sub(app_client, admin_cookies)
    assert sub["billing_email"] == "billing@vendor.test" and sub["proof_source"] == "email_inbox" and sub["proof_expected"] is True

    # opening the list already generated the three due cycles
    listed = app_client.get(S, cookies=admin_cookies).json()
    mine = next(s for s in listed if s["id"] == sub["id"])
    assert mine["expected_charges_count"] == 3 and mine["charges_count"] == 0

    first = app_client.post(f"{S}/generate-charges", cookies=admin_cookies).json()
    second = app_client.post(f"{S}/generate-charges", cookies=admin_cookies).json()
    assert first["created"] == 0 and second["created"] == 0  # nothing left to create

    ch = _charges(app_client, admin_cookies, subscription_id=sub["id"])
    dates = sorted(c["billing_date"] for c in ch)
    assert dates == [_months_ago(2).strftime("%Y-%m-%d"), _months_ago(1).strftime("%Y-%m-%d"), _months_ago(0).strftime("%Y-%m-%d")]
    assert all(c["status"] == "expected" and c["amount"] == 100.0 and c["proof_status"] == "pending" for c in ch)

    # a future renewal creates nothing; a zero-amount or inactive subscription creates nothing
    future = _sub(app_client, admin_cookies, months_back=-1)
    inactive = _sub(app_client, admin_cookies, is_active=False)
    app_client.post(f"{S}/generate-charges", cookies=admin_cookies)
    assert _charges(app_client, admin_cookies, subscription_id=future["id"]) == []
    assert _charges(app_client, admin_cookies, subscription_id=inactive["id"]) == []


def test_permissions(app_client, admin_cookies, employee_cookies):
    sub = _sub(app_client, admin_cookies)
    app_client.get(S, cookies=admin_cookies)
    cid = _charges(app_client, admin_cookies, subscription_id=sub["id"])[0]["id"]
    assert app_client.get(f"{S}/charges", cookies=employee_cookies).status_code == 403
    assert app_client.post(f"{S}/generate-charges", cookies=employee_cookies).status_code == 403
    assert app_client.post(f"{S}/charges/{cid}/skip", json={"reason": "x"}, cookies=employee_cookies).status_code == 403
    assert app_client.post(f"{S}/charges/{cid}/settle", json={"mode": "link_ledger", "ledger_transaction_id": 1}, cookies=employee_cookies).status_code == 403
    assert app_client.patch(f"{S}/charges/{cid}/proof", json={"proof_status": "pending"}, cookies=employee_cookies).status_code == 403


def test_settle_by_linking_a_payment_advances_the_renewal(app_client, admin_cookies):
    acc = _account(app_client, admin_cookies, "Sub Local", "USD", opening=5000.0)
    sub = _sub(app_client, admin_cookies, account_id=acc["id"])
    app_client.get(S, cookies=admin_cookies)
    oldest = sorted(_charges(app_client, admin_cookies, subscription_id=sub["id"]), key=lambda c: c["billing_date"])[0]

    pay = _tx(app_client, admin_cookies, acc["id"], "out", 95.0, "USD", "Tool payment")
    # the proof is still pending: it must not block settling
    resp = app_client.post(f"{S}/charges/{oldest['id']}/settle", json={"mode": "link_ledger", "ledger_transaction_id": pay["id"], "variance_reason": "Discount"}, cookies=admin_cookies)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "settled" and body["amount"] == 95.0 and body["variance_amount"] == -5.0 and body["variance_reason"] == "Discount"
    assert body["linked_transaction_id"] == pay["id"] and body["proof_status"] == "pending"

    # exactly one charge per payment, only outflows in the same currency
    other = sorted(_charges(app_client, admin_cookies, subscription_id=sub["id"], status="expected"), key=lambda c: c["billing_date"])[0]
    assert app_client.post(f"{S}/charges/{other['id']}/settle", json={"mode": "link_ledger", "ledger_transaction_id": pay["id"]}, cookies=admin_cookies).status_code == 400
    money_in = _tx(app_client, admin_cookies, acc["id"], "in", 50.0, "USD", "Refund")
    assert app_client.post(f"{S}/charges/{other['id']}/settle", json={"mode": "link_ledger", "ledger_transaction_id": money_in["id"]}, cookies=admin_cookies).status_code == 400
    assert app_client.post(f"{S}/charges/{other['id']}/settle", json={"mode": "link_ledger", "ledger_transaction_id": 999999}, cookies=admin_cookies).status_code == 404
    assert app_client.post(f"{S}/charges/{other['id']}/settle", json={"mode": "bogus"}, cookies=admin_cookies).status_code == 400
    # a settled charge cannot be settled or skipped again
    assert app_client.post(f"{S}/charges/{oldest['id']}/skip", json={"reason": "again"}, cookies=admin_cookies).status_code == 400

    # renewal moved one cycle past the settled charge, and re-generating does not duplicate anything
    cur = app_client.get(f"{S}/{sub['id']}", cookies=admin_cookies).json()
    assert cur["next_renewal_date"] == _months_ago(1).strftime("%Y-%m-%d")
    assert app_client.post(f"{S}/generate-charges", cookies=admin_cookies).json()["created"] == 0
    assert len(_charges(app_client, admin_cookies, subscription_id=sub["id"])) == 3


def test_settle_by_creating_an_already_paid_bill(app_client, admin_cookies):
    acc = _account(app_client, admin_cookies, "Sub Bill Acc", "USD", opening=1000.0)
    sub = _sub(app_client, admin_cookies, account_id=acc["id"], months_back=1)
    app_client.get(S, cookies=admin_cookies)
    ch = sorted(_charges(app_client, admin_cookies, subscription_id=sub["id"]), key=lambda c: c["billing_date"])[0]

    resp = app_client.post(f"{S}/charges/{ch['id']}/settle", json={"mode": "already_paid_bill", "amount": 110.0}, cookies=admin_cookies)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "settled" and body["amount"] == 110.0 and body["variance_amount"] == 10.0
    assert body["linked_bill_id"] and body["linked_transaction_id"]
    bill = app_client.get(f"/api/finance/bills/{body['linked_bill_id']}", cookies=admin_cookies).json()
    # a Local-book subscription follows the normal bill rules: the company bill ID, not a SUB- number
    assert bill["status"] == "paid" and bill["bill_number"].startswith("BILL-") and bill["total"] == 110.0
    assert app_client.get(f"/api/finance/accounts/{acc['id']}", cookies=admin_cookies).json()["current_balance"] == 890.0

    # D-020 / balance rules come from the bills service: an account that cannot cover the payment refuses
    poor = _account(app_client, admin_cookies, "Sub Poor Acc", "USD", opening=1.0)
    sub2 = _sub(app_client, admin_cookies, account_id=poor["id"], months_back=1)
    app_client.get(S, cookies=admin_cookies)
    ch2 = _charges(app_client, admin_cookies, subscription_id=sub2["id"])[0]
    refused = app_client.post(f"{S}/charges/{ch2['id']}/settle", json={"mode": "already_paid_bill"}, cookies=admin_cookies)
    assert refused.status_code == 400 and refused.json()["detail"]["code"] == "insufficient_balance"
    assert _charges(app_client, admin_cookies, subscription_id=sub2["id"], status="expected")  # still open, no bill left behind
    # no paying account at all
    sub3 = _sub(app_client, admin_cookies, months_back=1)
    app_client.get(S, cookies=admin_cookies)
    ch3 = _charges(app_client, admin_cookies, subscription_id=sub3["id"])[0]
    assert app_client.post(f"{S}/charges/{ch3['id']}/settle", json={"mode": "already_paid_bill"}, cookies=admin_cookies).status_code == 400


def test_skip_needs_a_reason_and_advances_the_renewal(app_client, admin_cookies):
    sub = _sub(app_client, admin_cookies, months_back=1)
    app_client.get(S, cookies=admin_cookies)
    ch = sorted(_charges(app_client, admin_cookies, subscription_id=sub["id"]), key=lambda c: c["billing_date"])[0]
    assert app_client.post(f"{S}/charges/{ch['id']}/skip", json={"reason": ""}, cookies=admin_cookies).status_code == 422
    done = app_client.post(f"{S}/charges/{ch['id']}/skip", json={"reason": "Seat removed this month"}, cookies=admin_cookies)
    assert done.status_code == 200 and done.json()["status"] == "skipped" and done.json()["skipped_reason"] == "Seat removed this month"
    assert app_client.get(f"{S}/{sub['id']}", cookies=admin_cookies).json()["next_renewal_date"] == _months_ago(0).strftime("%Y-%m-%d")
    assert app_client.post(f"{S}/charges/{ch['id']}/settle", json={"mode": "link_ledger", "ledger_transaction_id": 1}, cookies=admin_cookies).status_code == 400


def test_proof_tracking_never_blocks(app_client, admin_cookies):
    sub = _sub(app_client, admin_cookies, months_back=1)
    quiet = _sub(app_client, admin_cookies, proof_expected=False, months_back=1)
    app_client.get(S, cookies=admin_cookies)

    missing = _charges(app_client, admin_cookies, proofs_missing="true")
    ids = {c["subscription_id"] for c in missing}
    assert sub["id"] in ids and quiet["id"] not in ids  # only subscriptions that expect a proof are flagged

    mine = sorted([c for c in missing if c["subscription_id"] == sub["id"]], key=lambda c: c["billing_date"])
    a, b = mine[0], mine[1]
    assert app_client.patch(f"{S}/charges/{a['id']}/proof", json={"proof_status": "unavailable"}, cookies=admin_cookies).status_code == 400  # reason needed
    assert app_client.patch(f"{S}/charges/{a['id']}/proof", json={"proof_status": "attached"}, cookies=admin_cookies).status_code == 400  # no file yet
    assert app_client.patch(f"{S}/charges/{a['id']}/proof", json={"proof_status": "nonsense"}, cookies=admin_cookies).status_code == 400
    ok = app_client.patch(f"{S}/charges/{a['id']}/proof", json={"proof_status": "unavailable", "proof_note": "Vendor portal is down"}, cookies=admin_cookies)
    assert ok.status_code == 200 and ok.json()["proof_status"] == "unavailable" and ok.json()["proof_note"] == "Vendor portal is down"

    up = app_client.post(f"{S}/charges/{b['id']}/proof-file", files={"file": ("receipt.pdf", b"%PDF-1.4 r", "application/pdf")}, cookies=admin_cookies)
    assert up.status_code == 200 and up.json()["proof_status"] == "attached" and len(up.json()["attachments"]) == 1
    dl = app_client.get(f"/api/finance/attachments/{up.json()['attachments'][0]['id']}/download", cookies=admin_cookies)
    assert dl.status_code == 200 and dl.content == b"%PDF-1.4 r"

    still = {c["id"] for c in _charges(app_client, admin_cookies, proofs_missing="true") if c["subscription_id"] == sub["id"]}
    assert a["id"] not in still and b["id"] not in still


def test_attention_items_are_in_app(app_client, admin_cookies):
    sub = _sub(app_client, admin_cookies, months_back=2)
    app_client.get(S, cookies=admin_cookies)
    items = app_client.get("/api/finance/reports/attention-queue?limit=200", cookies=admin_cookies).json()["items"]
    mine = [i for i in items if i.get("target_id") == sub["id"]]
    types = {i["type"] for i in mine}
    assert "subscription_unsettled" in types and "subscription_proof_missing" in types
    unsettled = [i for i in mine if i["type"] == "subscription_unsettled"]
    assert len(unsettled) >= 2 and all(i["target_route"] == "a-finance-subscriptions" for i in unsettled)


def test_book_filter_follows_the_paying_account(app_client, admin_cookies):
    over = _account(app_client, admin_cookies, "Sub Overseas", "USD", book="overseas", opening=500.0)
    sub = _sub(app_client, admin_cookies, account_id=over["id"], months_back=1)
    app_client.get(S, cookies=admin_cookies)
    ids = lambda **p: {c["subscription_id"] for c in _charges(app_client, admin_cookies, **p)}
    assert sub["id"] in ids(book="overseas") and sub["id"] not in ids(book="local") and sub["id"] in ids(book="consolidated")
    assert _charges(app_client, admin_cookies, subscription_id=sub["id"])[0]["book_code"] == "overseas"
    assert app_client.get(f"{S}/charges?book=bogus", cookies=admin_cookies).status_code == 400


def test_manual_charge_settles_the_expected_one_for_that_date(app_client, admin_cookies):
    sub = _sub(app_client, admin_cookies, months_back=1)
    app_client.get(S, cookies=admin_cookies)
    first = sorted(_charges(app_client, admin_cookies, subscription_id=sub["id"]), key=lambda c: c["billing_date"])[0]
    logged = app_client.post(f"{S}/{sub['id']}/charges", data={"amount": "120", "billing_date": first["billing_date"], "currency": "USD"}, cookies=admin_cookies)
    assert logged.status_code == 201, logged.text
    assert logged.json()["id"] == first["id"] and logged.json()["status"] == "settled" and logged.json()["variance_amount"] == 20.0
    dates = [c["billing_date"] for c in _charges(app_client, admin_cookies, subscription_id=sub["id"])]
    assert len(dates) == len(set(dates))  # no duplicate for that date


def _migration():
    path = os.path.join(BE_DIR, "migrations", "versions", "0040_subscriptions_v2.py")
    spec = importlib.util.spec_from_file_location("mig_0040", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_migration_marks_history_settled_and_never_flags_it(tmp_path):
    mod = _migration()
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'm.db'}")
    with engine.begin() as conn:
        conn.execute(sa.text("CREATE TABLE finance_subscriptions (id INTEGER PRIMARY KEY, name VARCHAR(255))"))
        conn.execute(sa.text(
            "CREATE TABLE finance_subscription_charges (id INTEGER PRIMARY KEY, subscription_id INTEGER, billing_date VARCHAR(20), amount FLOAT, created_at DATETIME)"
        ))
        conn.execute(sa.text("CREATE TABLE finance_attachments (id INTEGER PRIMARY KEY, subscription_charge_id INTEGER)"))
        conn.execute(sa.text("INSERT INTO finance_subscriptions VALUES (1, 'Old tool')"))
        conn.execute(sa.text("INSERT INTO finance_subscription_charges VALUES (1, 1, '2026-08-01', 10, '2026-08-02 00:00:00'), (2, 1, '2026-09-01', 10, '2026-09-02 00:00:00')"))
        conn.execute(sa.text("INSERT INTO finance_attachments VALUES (1, 2)"))

    for _ in range(2):  # idempotent
        with engine.begin() as conn:
            with Operations.context(MigrationContext.configure(conn)):
                mod.upgrade()
    with engine.begin() as conn:
        rows = {r[0]: r[1:] for r in conn.execute(sa.text("SELECT id, status, proof_status FROM finance_subscription_charges")).fetchall()}
        assert rows[1] == ("settled", "unavailable") and rows[2] == ("settled", "attached")
        assert conn.execute(sa.text("SELECT proof_expected FROM finance_subscriptions")).scalar() in (0, False)
        # the unique guard applies to expected charges only
        conn.execute(sa.text("INSERT INTO finance_subscription_charges (subscription_id, billing_date, amount, status) VALUES (1, '2026-10-01', 10, 'expected')"))
    with engine.begin() as conn:
        try:
            conn.execute(sa.text("INSERT INTO finance_subscription_charges (subscription_id, billing_date, amount, status) VALUES (1, '2026-10-01', 10, 'expected')"))
            raised = False
        except sa.exc.IntegrityError:
            raised = True
        assert raised

    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            mod.downgrade()
    cols = {c["name"] for c in sa.inspect(engine).get_columns("finance_subscription_charges")}
    assert "status" not in cols and "proof_status" not in cols


def test_overseas_subscription_bill_and_documents(app_client, admin_cookies, monkeypatch, tmp_path):
    """DOC-ID-1 Part E: SUB- bill number, one stored file named SUB-<NAME>-<MM>-<MON>-<YYYY>, shown on the bill."""
    monkeypatch.setenv("HRFLOW_FILES_ROOT", str(tmp_path))  # never write into the shared default root
    from db import get_db_context
    from finance.models import BillDB, FinanceAttachmentDB

    acc = _account(app_client, admin_cookies, "Overseas Sub Acc", "USD", book="overseas", opening=1000.0)
    sub = _sub(app_client, admin_cookies, account_id=acc["id"], months_back=1, name="Google Cloud")
    app_client.get(S, cookies=admin_cookies)
    ch = sorted(_charges(app_client, admin_cookies, subscription_id=sub["id"]), key=lambda c: c["billing_date"])[0]
    year, month = ch["billing_date"][:4], ch["billing_date"][5:7]

    body = app_client.post(f"{S}/charges/{ch['id']}/settle", json={"mode": "already_paid_bill", "amount": 100.0}, cookies=admin_cookies).json()
    bill = app_client.get(f"/api/finance/bills/{body['linked_bill_id']}", cookies=admin_cookies).json()
    assert bill["bill_number"] == f"SUB-GOOGLECLOUD-{year}-{month}"
    assert not bill["attachment_name"]  # no document yet

    up = app_client.post(f"{S}/charges/{ch['id']}/proof-file", files={"file": ("receipt.pdf", b"%PDF-1.4 first", "application/pdf")}, cookies=admin_cookies)
    assert up.status_code == 200, up.text
    up2 = app_client.post(f"{S}/charges/{ch['id']}/proof-file", files={"file": ("invoice.pdf", b"%PDF-1.4 second", "application/pdf")}, cookies=admin_cookies)
    assert up2.status_code == 200, up2.text
    with get_db_context() as db:
        refs = sorted(a.storage_ref for a in db.query(FinanceAttachmentDB).filter(FinanceAttachmentDB.subscription_charge_id == ch["id"]).all())
        assert db.query(BillDB).filter(BillDB.id == bill["id"]).one().attachment_url in (None, "")
    mon = {"01": "JAN", "02": "FEB", "03": "MAR", "04": "APR", "05": "MAY", "06": "JUN", "07": "JUL", "08": "AUG",
           "09": "SEP", "10": "OCT", "11": "NOV", "12": "DEC"}[month]
    stem = f"SUB-GOOGLECLOUD-{month}-{mon}-{year}"
    assert refs == [f"finance/{year}/subscriptions/{sub['id']}-google-cloud/{stem}.pdf",
                    f"finance/{year}/subscriptions/{sub['id']}-google-cloud/{stem}_2.pdf"]

    shown = app_client.get(f"/api/finance/bills/{bill['id']}", cookies=admin_cookies).json()
    assert shown["attachment_name"] == "receipt.pdf"
    served = app_client.get(f"/api/finance/bills/{bill['id']}/attachment", cookies=admin_cookies)
    assert served.status_code == 200 and served.content == b"%PDF-1.4 first"

    # renaming the subscription does not start a second folder
    app_client.put(f"{S}/{sub['id']}", json={"name": "GCP Renamed"}, cookies=admin_cookies)
    ch3 = sorted(_charges(app_client, admin_cookies, subscription_id=sub["id"]), key=lambda c: c["billing_date"])
    other = next((c for c in ch3 if c["id"] != ch["id"]), None)
    if other is not None:
        app_client.post(f"{S}/charges/{other['id']}/proof-file", files={"file": ("again.pdf", b"%PDF-1.4 third", "application/pdf")}, cookies=admin_cookies)
        with get_db_context() as db:
            r3 = [a.storage_ref for a in db.query(FinanceAttachmentDB).filter(FinanceAttachmentDB.subscription_charge_id == other["id"]).all()]
        assert r3 and all(f"/subscriptions/{sub['id']}-google-cloud/" in r for r in r3)


def test_same_name_subscription_bill_numbers_get_the_id_on_a_clash(app_client, admin_cookies):
    acc = _account(app_client, admin_cookies, "Overseas Clash Acc", "USD", book="overseas", opening=5000.0)
    first = _sub(app_client, admin_cookies, account_id=acc["id"], months_back=1, name="Same Name Tool")
    second = _sub(app_client, admin_cookies, account_id=acc["id"], months_back=1, name="Same Name Tool")
    app_client.get(S, cookies=admin_cookies)
    numbers = []
    for s in (first, second):
        ch = sorted(_charges(app_client, admin_cookies, subscription_id=s["id"]), key=lambda c: c["billing_date"])[0]
        body = app_client.post(f"{S}/charges/{ch['id']}/settle", json={"mode": "already_paid_bill", "amount": 100.0}, cookies=admin_cookies).json()
        numbers.append(app_client.get(f"/api/finance/bills/{body['linked_bill_id']}", cookies=admin_cookies).json()["bill_number"])
    assert numbers[0].startswith("SUB-SAMENAMETOOL-") and f"-{second['id']}-" in numbers[1] and numbers[0] != numbers[1]


# ── Payment by bank account only: dates, payments already recorded, Log charge, month ends ──────────────────
def _open(client, cookies, sub):
    client.get(S, cookies=cookies)
    return sorted(_charges(client, cookies, subscription_id=sub["id"], status="expected"), key=lambda c: c["billing_date"])


def _settle(client, cookies, charge, **payload):
    return client.post(f"{S}/charges/{charge['id']}/settle", json={"mode": "already_paid_bill", **payload}, cookies=cookies)


def _balance(client, cookies, acc):
    return client.get(f"/api/finance/accounts/{acc['id']}", cookies=cookies).json()["current_balance"]


def _ledger(client, cookies, acc):
    return {t["id"]: t for t in client.get(f"/api/finance/accounts/{acc['id']}/transactions", cookies=cookies).json()}


def test_settle_records_the_payment_on_the_payment_date(app_client, admin_cookies):
    acc = _account(app_client, admin_cookies, "Sub Date Acc", "USD", opening=1000.0)
    sub = _sub(app_client, admin_cookies, account_id=acc["id"], months_back=1)
    ch = _open(app_client, admin_cookies, sub)[0]
    paid_on = (date.fromisoformat(ch["billing_date"]) + timedelta(days=12)).isoformat()
    for bad in ("12/05/2026", (datetime.utcnow().date() + timedelta(days=5)).isoformat()):
        assert _settle(app_client, admin_cookies, ch, payment_date=bad).status_code == 400
    body = _settle(app_client, admin_cookies, ch, payment_date=paid_on).json()
    assert body["status"] == "settled" and body["billing_date"] == ch["billing_date"]
    assert _ledger(app_client, admin_cookies, acc)[body["linked_transaction_id"]]["date"] == paid_on


def test_settle_warns_about_a_payment_already_recorded(app_client, admin_cookies):
    acc = _account(app_client, admin_cookies, "Sub Dup Acc", "USD", opening=1000.0)
    sub = _sub(app_client, admin_cookies, account_id=acc["id"], months_back=2, name="Atlas Hosting")
    first, second = _open(app_client, admin_cookies, sub)[:2]
    today = datetime.utcnow().date().isoformat()
    _tx(app_client, admin_cookies, acc["id"], "out", 100.0, "USD", "Office chairs")  # same amount, another vendor
    recorded = _tx(app_client, admin_cookies, acc["id"], "out", 100.0, "USD", "ATLAS HOSTING monthly")
    when = _ledger(app_client, admin_cookies, acc)[recorded["id"]]["date"]

    warned = _settle(app_client, admin_cookies, first, payment_date=when)
    assert warned.status_code == 409, warned.text
    detail = warned.json()["detail"]
    assert detail["code"] == "possible_duplicate_payment" and detail["transaction"]["id"] == recorded["id"]
    assert _balance(app_client, admin_cookies, acc) == 800.0  # nothing was recorded

    # "Use that payment" links it: no second outflow
    used = app_client.post(f"{S}/charges/{first['id']}/settle", json={"mode": "link_ledger", "ledger_transaction_id": recorded["id"]}, cookies=admin_cookies)
    assert used.status_code == 200 and _balance(app_client, admin_cookies, acc) == 800.0
    # a payment that already settles another charge is a different payment; the next question is about the other row
    asked = _settle(app_client, admin_cookies, second, payment_date=when)
    assert asked.status_code == 409 and asked.json()["detail"]["transaction"]["description"] == "Office chairs"
    again = _settle(app_client, admin_cookies, second, payment_date=when, confirm_duplicate=True)
    assert again.status_code == 200, again.text
    assert _balance(app_client, admin_cookies, acc) == 700.0 and today >= when

    # "Record a second payment"
    other = _sub(app_client, admin_cookies, account_id=acc["id"], months_back=0, name="Beacon Mail")
    _tx(app_client, admin_cookies, acc["id"], "out", 100.0, "USD", "Beacon Mail")
    ch = _open(app_client, admin_cookies, other)[0]
    assert _settle(app_client, admin_cookies, ch, payment_date=when).status_code == 409
    assert _settle(app_client, admin_cookies, ch, payment_date=when, confirm_duplicate=True).status_code == 200


def test_settle_can_use_a_payment_made_through_the_vendors_own_bill(app_client, admin_cookies):
    acc = _account(app_client, admin_cookies, "Sub Own Bill Acc", "USD", opening=1000.0)
    sub = _sub(app_client, admin_cookies, account_id=acc["id"], months_back=1, name="Cedar CRM")
    ch, nxt = _open(app_client, admin_cookies, sub)[:2]
    # the bill and its payment were recorded for the vendor before Settle was used
    twin = _sub(app_client, admin_cookies, account_id=acc["id"], months_back=1, name="Cedar twin", vendor_id=sub["vendor_id"])
    logged = app_client.post(f"{S}/{twin['id']}/charges", data={"amount": "100", "billing_date": ch["billing_date"], "currency": "USD", "create_bill": "true", "bank_account_id": acc["id"]}, cookies=admin_cookies).json()
    # it settles the twin's charge, so it is neither offered nor accepted for this one
    refused = app_client.post(f"{S}/charges/{ch['id']}/settle", json={"mode": "link_ledger", "ledger_transaction_id": logged["linked_transaction_id"]}, cookies=admin_cookies)
    assert refused.status_code == 400
    from db import get_db_context
    from finance.models import SubscriptionChargeDB
    with get_db_context() as db:  # leave only the vendor's paid bill behind
        db.query(SubscriptionChargeDB).filter(SubscriptionChargeDB.id == logged["id"]).delete()
        db.commit()
    warned = _settle(app_client, admin_cookies, ch, payment_date=ch["billing_date"])
    assert warned.status_code == 409 and warned.json()["detail"]["transaction"]["id"] == logged["linked_transaction_id"]
    used = app_client.post(f"{S}/charges/{ch['id']}/settle", json={"mode": "link_ledger", "ledger_transaction_id": logged["linked_transaction_id"]}, cookies=admin_cookies)
    assert used.status_code == 200 and used.json()["linked_bill_id"] == logged["linked_bill_id"]
    assert _balance(app_client, admin_cookies, acc) == 900.0 and nxt["status"] == "expected"


def test_a_transfer_cannot_settle_a_charge(app_client, admin_cookies):
    acc = _account(app_client, admin_cookies, "Sub Trf A", "USD", opening=1000.0)
    other = _account(app_client, admin_cookies, "Sub Trf B", "USD", opening=0.0)
    sub = _sub(app_client, admin_cookies, account_id=acc["id"], months_back=0)
    ch = _open(app_client, admin_cookies, sub)[0]
    r = app_client.post("/api/finance/transfers", json={"from_account_id": acc["id"], "to_account_id": other["id"], "from_amount": 100, "to_amount": 100, "date": ch["billing_date"]}, cookies=admin_cookies)
    assert r.status_code == 201, r.text
    leg = next(t for t in _ledger(app_client, admin_cookies, acc).values() if t["source"] == "transfer")
    linked = app_client.post(f"{S}/charges/{ch['id']}/settle", json={"mode": "link_ledger", "ledger_transaction_id": leg["id"]}, cookies=admin_cookies)
    assert linked.status_code == 400 and "transfer" in linked.json()["detail"]


def _log(client, cookies, sub, **data):
    return client.post(f"{S}/{sub['id']}/charges", data={"amount": "100", "currency": "USD", **data}, cookies=cookies)


def test_log_charge_with_an_account_leaves_the_bill_paid(app_client, admin_cookies):
    acc = _account(app_client, admin_cookies, "Sub Log Acc", "USD", opening=1000.0)
    sub = _sub(app_client, admin_cookies, months_back=-1, auto_generate_bill=True)
    on = _months_ago(0).isoformat()

    paid = _log(app_client, admin_cookies, sub, billing_date=on, create_bill="true", bank_account_id=acc["id"])
    assert paid.status_code == 201, paid.text
    bill = app_client.get(f"/api/finance/bills/{paid.json()['linked_bill_id']}", cookies=admin_cookies).json()
    assert bill["status"] == "paid" and bill["amount_paid"] == 100.0
    assert _ledger(app_client, admin_cookies, acc)[paid.json()["linked_transaction_id"]]["linked_bill_id"] == bill["id"]
    assert _balance(app_client, admin_cookies, acc) == 900.0  # one outflow, not two

    # the switch is respected even when the subscription would create bills by itself
    no_bill = _log(app_client, admin_cookies, sub, billing_date=on, create_bill="false", bank_account_id=acc["id"], confirm_duplicate="true").json()
    assert no_bill["linked_bill_id"] is None and no_bill["linked_transaction_id"]
    # no account: the bill waits to be paid
    waiting = _log(app_client, admin_cookies, sub, billing_date=on, create_bill="true").json()
    assert app_client.get(f"/api/finance/bills/{waiting['linked_bill_id']}", cookies=admin_cookies).json()["status"] == "approved"
    # an account in another currency is refused before anything is recorded
    egp = _account(app_client, admin_cookies, "Sub Log EGP", "EGP", opening=1000.0)
    wrong = _log(app_client, admin_cookies, sub, billing_date=on, create_bill="false", bank_account_id=egp["id"])
    assert wrong.status_code == 400 and wrong.json()["detail"]["code"] == "currency_mismatch"
    assert _balance(app_client, admin_cookies, egp) == 1000.0


def test_log_charge_on_another_day_settles_the_named_expected_charge(app_client, admin_cookies):
    sub = _sub(app_client, admin_cookies, months_back=1)
    stranger = _sub(app_client, admin_cookies, months_back=1)
    first, second = _open(app_client, admin_cookies, sub)
    other = _open(app_client, admin_cookies, stranger)[0]
    later = (date.fromisoformat(first["billing_date"]) + timedelta(days=4)).isoformat()
    assert _log(app_client, admin_cookies, sub, billing_date=later, expected_charge_id=other["id"]).status_code == 400

    done = _log(app_client, admin_cookies, sub, billing_date=later, expected_charge_id=first["id"]).json()
    assert done["id"] == first["id"] and done["status"] == "settled" and done["billing_date"] == first["billing_date"]
    assert [c["id"] for c in _open(app_client, admin_cookies, sub)] == [second["id"]]
    assert app_client.get(f"{S}/{sub['id']}", cookies=admin_cookies).json()["next_renewal_date"] == second["billing_date"]
    assert _log(app_client, admin_cookies, sub, billing_date=later, expected_charge_id=first["id"]).status_code == 400  # no longer open

    # not named: an extra charge, and the expected one stays open
    _log(app_client, admin_cookies, sub, billing_date=later)
    assert [c["id"] for c in _open(app_client, admin_cookies, sub)] == [second["id"]]


def test_month_end_billing_day_does_not_drift(app_client, admin_cookies):
    acc = _account(app_client, admin_cookies, "Sub Month End", "USD", opening=9000.0)
    sub = _sub(app_client, admin_cookies, account_id=acc["id"], next_renewal_date="2026-08-31")
    before = [c["billing_date"] for c in _open(app_client, admin_cookies, sub)]
    assert before[:3] == ["2026-08-31", "2026-09-30", "2026-10-31"]
    for _ in range(2):  # settle 31 August, then 30 September
        assert _settle(app_client, admin_cookies, _open(app_client, admin_cookies, sub)[0]).status_code == 200
    assert app_client.get(f"{S}/{sub['id']}", cookies=admin_cookies).json()["next_renewal_date"] == "2026-10-31"
    assert [c["billing_date"] for c in _open(app_client, admin_cookies, sub)] == before[2:]  # no 30 October beside 31 October

    # a subscription really billed on the 30th stays on the 30th
    thirty = _sub(app_client, admin_cookies, account_id=acc["id"], next_renewal_date="2026-09-30")
    assert _settle(app_client, admin_cookies, _open(app_client, admin_cookies, thirty)[0]).status_code == 200
    assert app_client.get(f"{S}/{thirty['id']}", cookies=admin_cookies).json()["next_renewal_date"] == "2026-10-30"


# ── Faults found in review ───────────────────────────────────────────────────────────────────────────────────
def test_log_charge_asks_about_a_payment_already_recorded(app_client, admin_cookies):
    acc = _account(app_client, admin_cookies, "Rev Log Acc", "USD", opening=1000.0)
    sub = _sub(app_client, admin_cookies, months_back=0, name="Slack Business+")
    first = _open(app_client, admin_cookies, sub)[0]
    # a bank text that carries neither the vendor's nor the subscription's full name
    tx = _tx(app_client, admin_cookies, acc["id"], "out", 100.0, "USD", "SLACK T0ABC123 DUBLIN IRL")
    when = _ledger(app_client, admin_cookies, acc)[tx["id"]]["date"]
    for create_bill in ("true", "false"):
        r = _log(app_client, admin_cookies, sub, billing_date=when, create_bill=create_bill, bank_account_id=acc["id"], expected_charge_id=first["id"])
        assert r.status_code == 409 and r.json()["detail"]["transaction"]["id"] == tx["id"], r.text
    assert _balance(app_client, admin_cookies, acc) == 900.0
    assert _open(app_client, admin_cookies, sub)[0]["id"] == first["id"]  # a refused charge is not taken

    used = _log(app_client, admin_cookies, sub, billing_date=when, create_bill="true", bank_account_id=acc["id"], expected_charge_id=first["id"], ledger_transaction_id=tx["id"])
    assert used.status_code == 201, used.text
    assert used.json()["id"] == first["id"] and used.json()["linked_transaction_id"] == tx["id"] and used.json()["linked_bill_id"] is None
    assert _balance(app_client, admin_cookies, acc) == 900.0
    future = (datetime.utcnow().date() + timedelta(days=30)).isoformat()
    assert _log(app_client, admin_cookies, sub, billing_date=future, bank_account_id=acc["id"]).status_code == 400


def test_a_reversed_payment_is_neither_offered_nor_accepted(app_client, admin_cookies):
    from db import get_db_context
    from finance.models import SubscriptionChargeDB

    acc = _account(app_client, admin_cookies, "Rev Bill Acc", "USD", opening=1000.0)
    sub = _sub(app_client, admin_cookies, account_id=acc["id"], months_back=0, name="Delta Tool")
    ch = _open(app_client, admin_cookies, sub)[0]
    twin = _sub(app_client, admin_cookies, months_back=-1, name="Delta twin", vendor_id=sub["vendor_id"])
    logged = _log(app_client, admin_cookies, twin, billing_date=ch["billing_date"], create_bill="true", bank_account_id=acc["id"]).json()
    with get_db_context() as db:
        db.query(SubscriptionChargeDB).filter(SubscriptionChargeDB.id == logged["id"]).delete()
        db.commit()
    bill_id, old_tx = logged["linked_bill_id"], logged["linked_transaction_id"]
    pay_id = app_client.get(f"/api/finance/bills/{bill_id}/payments", cookies=admin_cookies).json()[0]["id"]
    rev = app_client.post(f"/api/finance/bills/{bill_id}/payments/{pay_id}/reverse", json={"reason": "Wrong account"}, cookies=admin_cookies)
    assert rev.status_code == 200, rev.text
    link = {"mode": "link_ledger", "ledger_transaction_id": old_tx}
    refused = app_client.post(f"{S}/charges/{ch['id']}/settle", json=link, cookies=admin_cookies)
    assert refused.status_code == 400 and "reversed" in refused.json()["detail"]
    # the bill is open again: the user is told to pay it, even when confirming a second payment
    for confirm in (False, True):
        r = _settle(app_client, admin_cookies, ch, payment_date=ch["billing_date"], confirm_duplicate=confirm)
        assert r.status_code == 409 and r.json()["detail"]["code"] == "unpaid_bill_exists", r.text
    assert _balance(app_client, admin_cookies, acc) == 1000.0
    # paid again: the live payment is offered, not the reversed one
    with get_db_context() as db:
        from finance.models import PaymentTypeDB
        ptype = db.query(PaymentTypeDB).filter(PaymentTypeDB.code == "OUTBOUND_TRANS").first().id
    again = app_client.post(f"/api/finance/bills/{bill_id}/payments", json={"bank_account_id": acc["id"], "payment_type_id": ptype, "amount": 100.0, "payment_date": ch["billing_date"]}, cookies=admin_cookies)
    assert again.status_code in (200, 201), again.text
    offered = _settle(app_client, admin_cookies, ch, payment_date=ch["billing_date"]).json()["detail"]["transaction"]["id"]
    assert offered != old_tx
    # and a second payment can be recorded beside it when confirmed
    done = _settle(app_client, admin_cookies, ch, payment_date=ch["billing_date"], confirm_duplicate=True)
    assert done.status_code == 200 and done.json()["linked_bill_id"] != bill_id, done.text
    assert _balance(app_client, admin_cookies, acc) == 800.0


def test_a_reversed_cheque_is_not_a_payment(app_client, admin_cookies):
    from db import get_db_context
    from finance.models import LedgerTransactionDB

    acc = _account(app_client, admin_cookies, "Rev Chq Acc", "USD", opening=1000.0)
    sub = _sub(app_client, admin_cookies, account_id=acc["id"], months_back=0, name="Echo Tool")
    ch = _open(app_client, admin_cookies, sub)[0]
    tx = _tx(app_client, admin_cookies, acc["id"], "out", 100.0, "USD", "Echo Tool cheque")
    when = _ledger(app_client, admin_cookies, acc)[tx["id"]]["date"]
    assert _settle(app_client, admin_cookies, ch, payment_date=when).status_code == 409
    with get_db_context() as db:  # what voiding a cheque adds (cheques_repository._reverse_cheque_ledger_entries)
        db.add(LedgerTransactionDB(account_id=acc["id"], date=when, amount=100, direction="in", currency="USD", reference=f"REV-TX-{tx['id']}", description="Reversal", source="cheque_reversal"))
        db.commit()
    assert app_client.post(f"{S}/charges/{ch['id']}/settle", json={"mode": "link_ledger", "ledger_transaction_id": tx["id"]}, cookies=admin_cookies).status_code == 400
    assert _settle(app_client, admin_cookies, ch, payment_date=when).status_code == 200


def test_an_extra_charge_on_the_expected_date_leaves_the_expected_one_open(app_client, admin_cookies):
    sub = _sub(app_client, admin_cookies, months_back=0)
    ch = _open(app_client, admin_cookies, sub)[0]
    extra = app_client.post(f"{S}/{sub['id']}/charges", data={"amount": "15", "currency": "USD", "billing_date": ch["billing_date"], "settle_expected": "false"}, cookies=admin_cookies).json()
    assert extra["id"] != ch["id"] and extra["amount"] == 15.0
    still = _open(app_client, admin_cookies, sub)
    assert [(c["id"], c["amount"]) for c in still] == [(ch["id"], 100.0)]


def test_log_charge_cannot_settle_an_expected_charge_in_another_currency(app_client, admin_cookies):
    sub = _sub(app_client, admin_cookies, months_back=0)
    ch = _open(app_client, admin_cookies, sub)[0]
    egp = {"amount": "5000", "currency": "EGP", "billing_date": ch["billing_date"]}
    named = app_client.post(f"{S}/{sub['id']}/charges", data={**egp, "expected_charge_id": ch["id"]}, cookies=admin_cookies)
    assert named.status_code == 400 and named.json()["detail"]["code"] == "currency_mismatch"
    same_day = app_client.post(f"{S}/{sub['id']}/charges", data=egp, cookies=admin_cookies).json()
    assert same_day["id"] != ch["id"]
    assert [c["id"] for c in _open(app_client, admin_cookies, sub)] == [ch["id"]]


def test_two_subscriptions_of_one_vendor_settle_on_the_same_day(app_client, admin_cookies):
    acc = _account(app_client, admin_cookies, "Rev Twin Acc", "USD", opening=1000.0)
    one = _sub(app_client, admin_cookies, account_id=acc["id"], months_back=0, name="Foxtrot A")
    two = _sub(app_client, admin_cookies, account_id=acc["id"], months_back=0, name="Foxtrot B", vendor_id=one["vendor_id"])
    for s in (one, two):
        r = _settle(app_client, admin_cookies, _open(app_client, admin_cookies, s)[0])
        assert r.status_code == 200, r.text
    assert _balance(app_client, admin_cookies, acc) == 800.0


def test_an_edited_billing_day_holds(app_client, admin_cookies):
    from db import get_db_context
    from finance.repositories.subscriptions_repository import SubscriptionsRepository
    from finance.services.subscriptions_service import SubscriptionsService

    acc = _account(app_client, admin_cookies, "Rev Day Acc", "USD", opening=9000.0)
    sub = _sub(app_client, admin_cookies, account_id=acc["id"], next_renewal_date="2026-08-31")

    def anchor(day, *history):
        with get_db_context() as db:
            svc = SubscriptionsService(SubscriptionsRepository(db))
            svc.repo.recent_cycle_dates = lambda *_a, **_k: list(history)
            return svc._anchor_day(svc.repo.get_by_id(sub["id"]), date.fromisoformat(day))

    assert anchor("2026-11-30", "2026-11-30", "2026-10-30", "2026-08-31") == 30  # edited from the 31st to the 30th
    assert anchor("2026-09-30", "2026-09-30", "2026-08-31") == 31
    assert anchor("2027-02-28", "2027-02-28", "2027-01-31") == 31
    assert anchor("2027-02-28", "2027-02-28", "2027-01-30", "2026-12-30") == 30
    assert anchor("2026-11-30", "2026-11-30", "2026-10-28") == 30  # edited forward from the 28th
    assert anchor("2027-02-28", "2027-02-28", "2026-11-30", "2026-08-31") == 31  # quarterly


def test_a_claimed_charge_cannot_be_paid_by_a_second_request(app_client, admin_cookies):
    """Two requests read the charge as open; the one that comes second must not record a payment."""
    from fastapi import HTTPException
    from db import get_db_context
    from finance.models import SubscriptionChargeDB
    from finance.repositories.subscriptions_repository import SubscriptionsRepository
    from finance.schemas import SubscriptionChargeSettle
    from finance.services.subscriptions_service import SubscriptionsService

    acc = _account(app_client, admin_cookies, "Rev Race Acc", "USD", opening=1000.0)
    sub = _sub(app_client, admin_cookies, account_id=acc["id"], months_back=0)
    ch = _open(app_client, admin_cookies, sub)[0]
    with get_db_context() as db:
        svc = SubscriptionsService(SubscriptionsRepository(db))
        stale = svc.repo.get_charge_by_id(ch["id"])
        assert stale.status == "expected"
        db.commit()
        assert _settle(app_client, admin_cookies, ch).status_code == 200  # the other request wins
        svc._require_open_charge = lambda _id: stale
        try:
            svc.settle_charge(ch["id"], SubscriptionChargeSettle(mode="already_paid_bill", confirm_duplicate=True))
            raise AssertionError("the second request must be refused")
        except HTTPException as e:
            assert e.status_code == 409
        assert db.query(SubscriptionChargeDB).filter(SubscriptionChargeDB.id == ch["id"]).one().status == "settled"
    assert _balance(app_client, admin_cookies, acc) == 900.0


def test_logging_the_same_charge_twice_asks_first(app_client, admin_cookies):
    acc = _account(app_client, admin_cookies, "Twice Acc", "USD", opening=1000.0)
    today = datetime.utcnow().date().isoformat()
    for create_bill, start in (("true", 1000.0), ("false", 800.0)):
        sub = _sub(app_client, admin_cookies, months_back=-1)
        same = {"billing_date": today, "create_bill": create_bill, "bank_account_id": acc["id"]}
        assert _log(app_client, admin_cookies, sub, **same).status_code == 201
        again = _log(app_client, admin_cookies, sub, **same)
        assert again.status_code == 409 and again.json()["detail"]["code"] == "charge_already_logged", again.text
        assert _balance(app_client, admin_cookies, acc) == start - 100.0
        assert _log(app_client, admin_cookies, sub, confirm_duplicate="true", **same).status_code == 201
        assert _balance(app_client, admin_cookies, acc) == start - 200.0
        if create_bill == "true":
            assert _log(app_client, admin_cookies, sub, **same).status_code == 409


def test_settle_asks_when_the_same_charge_was_logged_as_an_extra(app_client, admin_cookies):
    acc = _account(app_client, admin_cookies, "Extra Acc", "USD", opening=1000.0)
    sub = _sub(app_client, admin_cookies, account_id=acc["id"], months_back=0)
    ch = _open(app_client, admin_cookies, sub)[0]
    logged = _log(app_client, admin_cookies, sub, billing_date=ch["billing_date"], create_bill="true", bank_account_id=acc["id"], settle_expected="false")
    assert logged.status_code == 201 and logged.json()["id"] != ch["id"], logged.text
    r = _settle(app_client, admin_cookies, ch)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "charge_already_logged", r.text
    assert _balance(app_client, admin_cookies, acc) == 900.0
    assert _settle(app_client, admin_cookies, ch, confirm_duplicate=True).status_code == 200


def test_two_late_cycles_paid_on_one_day_are_not_questioned(app_client, admin_cookies):
    acc = _account(app_client, admin_cookies, "Late Acc", "USD", opening=1000.0)
    sub = _sub(app_client, admin_cookies, account_id=acc["id"], months_back=1)
    today = datetime.utcnow().date().isoformat()
    for ch in _open(app_client, admin_cookies, sub):
        r = _settle(app_client, admin_cookies, ch, payment_date=today)
        assert r.status_code == 200, r.text
    assert _balance(app_client, admin_cookies, acc) == 800.0


def test_a_bill_paid_in_parts_settles_the_charge_in_full(app_client, admin_cookies):
    from db import get_db_context
    from finance.models import PaymentTypeDB

    acc = _account(app_client, admin_cookies, "Parts Acc", "USD", opening=1000.0)
    sub = _sub(app_client, admin_cookies, account_id=acc["id"], months_back=0)
    ch = _open(app_client, admin_cookies, sub)[0]
    bill = app_client.post("/api/finance/bills", json={
        "vendor_id": sub["vendor_id"], "category": "SaaS / Software", "issue_date": ch["billing_date"], "due_date": ch["billing_date"], "currency": "USD",
        "lines": [{"description": "Plan", "quantity": 1, "unit_price": 100, "line_total": 100}]}, cookies=admin_cookies)
    assert bill.status_code == 201, bill.text
    with get_db_context() as db:
        ptype = db.query(PaymentTypeDB).filter(PaymentTypeDB.code == "OUTBOUND_TRANS").first().id
    for part in (30.0, 70.0):
        paid = app_client.post(f"/api/finance/bills/{bill.json()['id']}/payments", json={"bank_account_id": acc["id"], "payment_type_id": ptype, "amount": part, "payment_date": ch["billing_date"]}, cookies=admin_cookies)
        assert paid.status_code in (200, 201), paid.text
    offered = _settle(app_client, admin_cookies, ch)
    assert offered.status_code == 409, offered.text
    tx = offered.json()["detail"]["transaction"]
    assert tx["amount"] == 100.0
    done = app_client.post(f"{S}/charges/{ch['id']}/settle", json={"mode": "link_ledger", "ledger_transaction_id": tx["id"]}, cookies=admin_cookies).json()
    assert done["amount"] == 100.0 and done["variance_amount"] == 0.0 and done["linked_bill_id"] == bill.json()["id"]
    assert _balance(app_client, admin_cookies, acc) == 900.0


def test_a_cash_withdrawal_is_not_a_payment_and_a_bill_without_its_ledger_row_is_asked_about(app_client, admin_cookies):
    from db import get_db_context
    from finance.models import LedgerTransactionDB, SubscriptionChargeDB

    acc = _account(app_client, admin_cookies, "Cash Acc", "USD", opening=1000.0)
    drawer = _account(app_client, admin_cookies, "Cash Drawer", "USD", opening=0.0)
    sub = _sub(app_client, admin_cookies, account_id=acc["id"], months_back=0)
    ch = _open(app_client, admin_cookies, sub)[0]
    tx = _tx(app_client, admin_cookies, acc["id"], "out", 100.0, "USD", "Cheque #81 to Self")
    with get_db_context() as db:
        db.query(LedgerTransactionDB).filter(LedgerTransactionDB.id == tx["id"]).update({"destination_cash_account_id": drawer["id"]})
        db.commit()
    link = {"mode": "link_ledger", "ledger_transaction_id": tx["id"]}
    assert app_client.post(f"{S}/charges/{ch['id']}/settle", json=link, cookies=admin_cookies).status_code == 400

    twin = _sub(app_client, admin_cookies, months_back=-1, vendor_id=sub["vendor_id"])
    logged = _log(app_client, admin_cookies, twin, billing_date=ch["billing_date"], create_bill="true", bank_account_id=acc["id"]).json()
    with get_db_context() as db:
        db.query(SubscriptionChargeDB).filter(SubscriptionChargeDB.id == logged["id"]).delete()
        db.query(LedgerTransactionDB).filter(LedgerTransactionDB.id == logged["linked_transaction_id"]).delete()
        db.commit()
    r = _settle(app_client, admin_cookies, ch)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "paid_bill_exists", r.text
    assert _settle(app_client, admin_cookies, ch, confirm_duplicate=True).status_code == 200


def _early(client, cookies, sub_id, account_id, renewal, **extra):
    payload = {"mode": "already_paid_bill", "bank_account_id": account_id, "amount": 100.0, "billing_date": renewal,
               "payment_date": datetime.utcnow().date().isoformat()}
    payload.update(extra)
    return client.post(f"{S}/{sub_id}/settle-next", json=payload, cookies=cookies)


def test_paying_the_next_renewal_early_is_one_charge_and_moves_the_renewal(app_client, admin_cookies, employee_cookies):
    account = _account(app_client, admin_cookies, "Card", "USD", opening=1000.0)["id"]
    sub = _sub(app_client, admin_cookies, account_id=account, months_back=-1)
    renewal = sub["next_renewal_date"]

    assert _early(app_client, employee_cookies, sub["id"], account, renewal).status_code == 403
    # a refused payment leaves no charge behind
    refused = _early(app_client, admin_cookies, sub["id"], 999999, renewal)
    assert refused.status_code in (400, 404), refused.text
    assert _charges(app_client, admin_cookies, subscription_id=sub["id"]) == []

    r = _early(app_client, admin_cookies, sub["id"], account, renewal)
    assert r.status_code == 200, r.text
    charge = r.json()
    assert charge["status"] == "settled" and charge["billing_date"] == renewal
    assert charge["linked_bill_id"] and charge["linked_transaction_id"]
    after = app_client.get(f"{S}/{sub['id']}", cookies=admin_cookies).json()
    assert after["next_renewal_date"] > renewal

    # the same answer sent again pays nothing twice
    again = _early(app_client, admin_cookies, sub["id"], account, renewal)
    assert again.status_code == 409 and again.json()["detail"]["code"] == "renewal_moved"
    assert len(_charges(app_client, admin_cookies, subscription_id=sub["id"])) == 1

    off = _sub(app_client, admin_cookies, account_id=account, months_back=-1, is_active=False)
    assert _early(app_client, admin_cookies, off["id"], account, off["next_renewal_date"]).status_code == 400


def test_removing_a_charge_file(app_client, admin_cookies, employee_cookies):
    sub = _sub(app_client, admin_cookies)
    app_client.get(S, cookies=admin_cookies)
    first, second = [c["id"] for c in _charges(app_client, admin_cookies, subscription_id=sub["id"])][:2]

    def upload(cid, name):
        r = app_client.post(f"{S}/charges/{cid}/proof-file", files={"file": (name, b"%PDF-1.4 x", "application/pdf")}, cookies=admin_cookies)
        assert r.status_code == 200, r.text
        return r.json()

    upload(first, "wrong.pdf")
    wrong, right = [a["id"] for a in upload(first, "right.pdf")["attachments"]]
    url = f"{S}/charges/{first}/attachments/{wrong}"

    assert app_client.delete(url, cookies=employee_cookies).status_code == 403
    assert app_client.delete(f"{S}/charges/{second}/attachments/{wrong}", cookies=admin_cookies).status_code == 404

    left = app_client.delete(url, cookies=admin_cookies)
    assert left.status_code == 200, left.text
    assert [a["id"] for a in left.json()["attachments"]] == [right] and left.json()["proof_status"] == "attached"
    assert app_client.get(f"/api/finance/attachments/{wrong}/download", cookies=admin_cookies).status_code == 404
    assert app_client.get(f"/api/finance/attachments/{right}/download", cookies=admin_cookies).status_code == 200

    assert _audited_removals(wrong) == 1

    gone = app_client.delete(f"{S}/charges/{first}/attachments/{right}", cookies=admin_cookies).json()
    assert gone["attachments"] == [] and gone["proof_status"] == "pending"


def _audited_removals(attachment_id):
    from db import get_db_context
    from models_db import AuditLogDB
    with get_db_context() as db:
        return db.query(AuditLogDB).filter(
            AuditLogDB.action == "finance.attachments.deleted", AuditLogDB.target_id == str(attachment_id)
        ).count()


def test_a_failure_after_the_bill_leaves_the_early_charge_claimed(app_client, admin_cookies, monkeypatch):
    from finance.services.bills_service import BillsService
    account = _account(app_client, admin_cookies, "Card", "USD", opening=1000.0)["id"]
    sub = _sub(app_client, admin_cookies, account_id=account, months_back=-1)

    def boom(*args, **kwargs):
        raise RuntimeError("stopped after the bill was saved")

    monkeypatch.setattr(BillsService, "_audit", boom)
    try:
        assert _early(app_client, admin_cookies, sub["id"], account, sub["next_renewal_date"]).status_code == 500
    except RuntimeError:
        pass  # the test client may raise the server's error instead
    monkeypatch.undo()

    charge = _charges(app_client, admin_cookies, subscription_id=sub["id"])[0]
    assert charge["status"] == "settled"
    assert app_client.post(f"{S}/charges/{charge['id']}/skip", json={"reason": "x"}, cookies=admin_cookies).status_code == 400
    assert _early(app_client, admin_cookies, sub["id"], account, sub["next_renewal_date"]).status_code == 409
    after = app_client.get(f"{S}/{sub['id']}", cookies=admin_cookies).json()
    assert after["next_renewal_date"] > sub["next_renewal_date"]


def test_a_renewal_date_that_already_has_a_charge_says_so(app_client, admin_cookies):
    account = _account(app_client, admin_cookies, "Card", "USD", opening=1000.0)["id"]
    sub = _sub(app_client, admin_cookies, account_id=account, months_back=-1)
    renewal = sub["next_renewal_date"]
    logged = app_client.post(f"{S}/{sub['id']}/charges", data={"amount": "7", "billing_date": renewal, "currency": "USD", "settle_expected": "false", "create_bill": "false"}, cookies=admin_cookies)
    assert logged.status_code == 201, logged.text
    r = _early(app_client, admin_cookies, sub["id"], account, renewal)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "renewal_recorded"
