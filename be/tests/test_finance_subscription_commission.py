"""
be/tests/test_finance_subscription_commission.py
REV-S5: commission on subscription payments. All names and amounts are made up.
"""
from test_finance_import_stripe import _db, _post, _row, setup  # noqa: F401 - setup is a fixture

API = "/api/finance"


def _setup_call(client, cookies, path, body):
    resp = client.put(f"{API}/commissions/subscriptions/{path}", json=body, cookies=cookies)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _lines(client, cookies, status="accrued"):
    resp = client.get(f"{API}/commissions?status={status}", cookies=cookies)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _rate(client, cookies, ids, rate=10):
    return _setup_call(client, cookies, "rates", {"salesperson_id": ids["person"], "product_id": ids["product"], "rate": rate})


def test_payments_wait_for_a_start_date_and_a_rate_then_earn_once(app_client, admin_cookies, setup):
    rows = [_row(stripe_id="ch_1", salesperson="Sam Sample"), _row(stripe_id="ch_0", payment_date="2025-01-10")]
    _post(app_client, admin_cookies, rows, commit=True)
    assert _lines(app_client, admin_cookies) == []
    state = app_client.get(f"{API}/commissions/subscriptions", cookies=admin_cookies).json()
    assert [w["reason"] for w in state["waiting"]] == ["no_start_date", "no_start_date"]

    state = _setup_call(app_client, admin_cookies, "start-date", {"start_date": "2025-03-01"})
    assert [w["reason"] for w in state["waiting"]] == ["no_rate"]  # the January payment is before the start
    assert _rate(app_client, admin_cookies, setup)["waiting"] == []
    _rate(app_client, admin_cookies, setup, 20)  # a later rate does not rewrite what was earned
    line, = _lines(app_client, admin_cookies)
    assert (line["base_amount"], line["rate"], line["amount"], line["earned_date"]) == (100.0, 10.0, 10.0, "2025-03-10")
    assert line["customer_name"] == "Example Clinic" and line["invoice_id"] is None

    # the next renewal, with no salesperson on the row, earns at the new rate
    _post(app_client, admin_cookies, [_row(stripe_id="ch_2", payment_date="2025-04-10")], commit=True)
    assert sorted(line["amount"] for line in _lines(app_client, admin_cookies)) == [10.0, 20.0]
    perf = app_client.get(f"{API}/commissions/performance", cookies=admin_cookies).json()
    assert {r["product_id"] for r in perf["rows"]} == {setup["product"]}


def test_a_refund_takes_back_in_proportion_and_deducts_what_was_paid(app_client, admin_cookies, setup):
    _setup_call(app_client, admin_cookies, "start-date", {"start_date": "2025-01-01"})
    _rate(app_client, admin_cookies, setup)
    _post(app_client, admin_cookies, [_row(stripe_id="ch_1", salesperson="Sam Sample")], commit=True)
    refund = lambda amount, day: _post(app_client, admin_cookies,
                                       [_row(type="refund", stripe_id="ch_1", amount=str(amount), payment_date=day)], commit=True)
    refund(40, "2025-03-20")
    line, = _lines(app_client, admin_cookies)
    assert (line["base_amount"], line["amount"], line["earned_date"]) == (60.0, 6.0, "2025-03-10")

    paid = app_client.post(f"{API}/commissions/settlements", cookies=admin_cookies, json={
        "salesperson_id": setup["person"], "period_start": "2025-01-01", "period_end": "2025-03-31", "settled_date": "2025-04-05"})
    assert paid.status_code == 201, paid.text
    refund(60, "2025-04-02")
    assert sorted((line["amount"], line["settlement_id"] is None) for line in _lines(app_client, admin_cookies)) == [(-6.0, True), (6.0, False)]


def test_a_typed_receipt_earns_and_its_reversal_cancels(app_client, admin_cookies, setup):
    _setup_call(app_client, admin_cookies, "start-date", {"start_date": "2025-01-01"})
    _rate(app_client, admin_cookies, setup)
    sources = app_client.get(f"{API}/revenue-sources", cookies=admin_cookies).json()
    source = next(s for s in sources if s["code"] != "invoice")
    made = app_client.post(f"{API}/revenue-receipts", cookies=admin_cookies, json={
        "account_id": setup["bank"], "date": "2025-05-01", "amount": 200, "currency": "USD",
        "revenue_source_id": source["id"], "salesperson_id": setup["person"]})
    assert made.status_code == 201, made.text
    tx_id = made.json()["id"]
    assert _lines(app_client, admin_cookies) == []  # no product yet
    tagged = app_client.put(f"{API}/money-in/{tx_id}/product", json={"product_id": setup["product"]}, cookies=admin_cookies)
    assert tagged.status_code == 200, tagged.text
    assert [line["amount"] for line in _lines(app_client, admin_cookies)] == [20.0]
    back = app_client.post(f"{API}/revenue-receipts/{tx_id}/reverse", json={"reason": "x"}, cookies=admin_cookies)
    assert back.status_code == 201, back.text
    assert _lines(app_client, admin_cookies) == []


def test_only_the_commission_writer_sets_rates(app_client, employee_cookies, setup):
    body = {"salesperson_id": setup["person"], "product_id": setup["product"], "rate": 5}
    assert app_client.put(f"{API}/commissions/subscriptions/rates", json=body, cookies=employee_cookies).status_code == 403


def test_rates_are_saved_with_the_salesperson(app_client, admin_cookies, setup):
    url = f"{API}/salespeople/{setup['person']}"
    saved = app_client.patch(url, json={"rates": [{"product_id": setup["product"], "rate": 12.5}]}, cookies=admin_cookies)
    assert saved.status_code == 200, saved.text
    state = app_client.get(f"{API}/commissions/subscriptions", cookies=admin_cookies).json()
    assert [(r["salesperson_id"], r["product_id"], r["rate"]) for r in state["rates"]] == [(setup["person"], setup["product"], 12.5)]

    # saving without rates leaves them; an unknown product saves nothing
    assert app_client.patch(url, json={"notes": "x"}, cookies=admin_cookies).status_code == 200
    bad = app_client.patch(url, json={"notes": "changed", "rates": [{"product_id": 999999, "rate": 1}]}, cookies=admin_cookies)
    assert bad.status_code == 404
    assert len(app_client.get(f"{API}/commissions/subscriptions", cookies=admin_cookies).json()["rates"]) == 1
    assert [p["notes"] for p in app_client.get(f"{API}/salespeople", cookies=admin_cookies).json() if p["id"] == setup["person"]] == ["x"]

    # switched off: the rate is removed
    app_client.patch(url, json={"rates": [{"product_id": setup["product"], "rate": None}]}, cookies=admin_cookies)
    assert app_client.get(f"{API}/commissions/subscriptions", cookies=admin_cookies).json()["rates"] == []
