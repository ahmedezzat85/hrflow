"""
be/tests/test_finance_product_tagging.py
REV-S1: the product of an issued invoice line or of a money-in row can be set; nothing about the money changes.
"""
import uuid

from invoice_test_helpers import BASE as INV, make_account, make_customer
from test_finance_products import _product

MONEY_IN = "/api/finance/money-in/{}/product"
BULK = f"{INV}/bulk-product"


def _code():
    return f"TAG-{uuid.uuid4().hex[:8]}"


def _issued(client, cookies, customer_id, lines=1, product_id=None):
    body = {
        "customer_id": customer_id, "invoice_number": _code(), "issue_date": "2026-09-01", "due_date": "2026-09-30",
        "currency": "USD",
        "lines": [{"description": f"Line {i}", "quantity": 1, "unit_price": 100.0, "line_total": 100.0, "product_id": product_id}
                  for i in range(lines)],
    }
    inv = client.post(INV, json=body, cookies=cookies).json()
    assert client.post(f"{INV}/{inv['id']}/send", cookies=cookies).status_code == 200
    return client.get(f"{INV}/{inv['id']}", cookies=cookies).json()


def test_line_products_can_be_set_after_issue_and_nothing_else_changes(app_client, admin_cookies):
    pid = _product(app_client, admin_cookies, _code()).json()["id"]
    inv = _issued(app_client, admin_cookies, make_customer(app_client, admin_cookies), lines=2)
    first, second = inv["lines"]

    r = app_client.put(f"{INV}/{inv['id']}/products", json={"lines": [{"line_id": first["id"], "product_id": pid}]}, cookies=admin_cookies)
    assert r.status_code == 200, r.text
    after = r.json()
    by_id = {ln["id"]: ln for ln in after["lines"]}
    assert by_id[first["id"]]["product_id"] == pid and by_id[second["id"]]["product_id"] is None
    assert (after["total"], after["status"]) == (inv["total"], inv["status"])
    assert by_id[first["id"]]["line_total"] == first["line_total"]

    cleared = app_client.put(f"{INV}/{inv['id']}/products", json={"lines": [{"line_id": first["id"], "product_id": None}]}, cookies=admin_cookies)
    assert all(ln["product_id"] is None for ln in cleared.json()["lines"])


def test_line_product_refusals(app_client, admin_cookies, employee_cookies):
    pid = _product(app_client, admin_cookies, _code()).json()["id"]
    off = _product(app_client, admin_cookies, _code()).json()["id"]
    app_client.patch(f"/api/finance/products/{off}", json={"is_active": False}, cookies=admin_cookies)
    customer = make_customer(app_client, admin_cookies)
    inv = _issued(app_client, admin_cookies, customer)
    other = _issued(app_client, admin_cookies, customer)
    url = f"{INV}/{inv['id']}/products"
    line = inv["lines"][0]["id"]

    assert app_client.put(url, json={"lines": [{"line_id": line, "product_id": off}]}, cookies=admin_cookies).status_code == 400
    assert app_client.put(url, json={"lines": [{"line_id": line, "product_id": 999999}]}, cookies=admin_cookies).status_code == 404
    wrong = {"lines": [{"line_id": other["lines"][0]["id"], "product_id": pid}]}
    assert app_client.put(url, json=wrong, cookies=admin_cookies).status_code == 404
    assert app_client.put(url, json={"lines": [{"line_id": line, "product_id": pid}]}, cookies=employee_cookies).status_code == 403
    app_client.request("DELETE", f"{INV}/{other['id']}", json={"reason": "wrong"}, cookies=admin_cookies)
    voided = app_client.put(f"{INV}/{other['id']}/products", json={"lines": [{"line_id": other["lines"][0]["id"], "product_id": pid}]},
                            cookies=admin_cookies)
    assert voided.status_code == 409, voided.text


def test_bulk_by_customer_previews_then_applies(app_client, admin_cookies, employee_cookies):
    pid = _product(app_client, admin_cookies, _code()).json()["id"]
    kept = _product(app_client, admin_cookies, _code()).json()["id"]
    customer = make_customer(app_client, admin_cookies)
    untagged = _issued(app_client, admin_cookies, customer, lines=2)
    tagged = _issued(app_client, admin_cookies, customer, product_id=kept)
    elsewhere = _issued(app_client, admin_cookies, make_customer(app_client, admin_cookies))
    body = {"customer_id": customer, "product_id": pid}

    preview = app_client.post(BULK, json=body, cookies=admin_cookies).json()
    assert (preview["applied"], preview["invoice_count"], preview["line_count"]) == (False, 1, 2)
    assert preview["invoices"][0]["invoice_id"] == untagged["id"] and preview["invoices"][0]["amount"] == 200.0
    assert app_client.get(f"{INV}/{untagged['id']}", cookies=admin_cookies).json()["lines"][0]["product_id"] is None

    assert app_client.post(BULK, json={**body, "apply": True}, cookies=employee_cookies).status_code == 403
    done = app_client.post(BULK, json={**body, "apply": True}, cookies=admin_cookies).json()
    assert done["applied"] is True and done["line_count"] == 2
    get = lambda i: app_client.get(f"{INV}/{i['id']}", cookies=admin_cookies).json()["lines"]
    assert {ln["product_id"] for ln in get(untagged)} == {pid}
    assert get(tagged)[0]["product_id"] == kept and get(elsewhere)[0]["product_id"] is None

    replace = app_client.post(BULK, json={**body, "only_untagged": False, "apply": True}, cookies=admin_cookies).json()
    assert replace["line_count"] == 1 and get(tagged)[0]["product_id"] == pid


def _receipt(client, cookies, account):
    src = client.post("/api/finance/revenue-sources", json={"name": "Tag source", "code": _code()}, cookies=cookies).json()["id"]
    r = client.post("/api/finance/revenue-receipts", json={"account_id": account, "date": "2026-10-06", "amount": 300.0,
                                                          "currency": "USD", "revenue_source_id": src}, cookies=cookies)
    assert r.status_code == 201, r.text
    return r.json()


def test_money_in_row_product_follows_its_reversal(app_client, admin_cookies, employee_cookies):
    pid = _product(app_client, admin_cookies, _code()).json()["id"]
    account = make_account(app_client, admin_cookies, currency="USD")
    rec = _receipt(app_client, admin_cookies, account)
    rev = app_client.post(f"/api/finance/revenue-receipts/{rec['id']}/reverse", json={"reason": "twice"}, cookies=admin_cookies).json()

    assert app_client.put(MONEY_IN.format(rec["id"]), json={"product_id": pid}, cookies=employee_cookies).status_code == 403
    r = app_client.put(MONEY_IN.format(rec["id"]), json={"product_id": pid}, cookies=admin_cookies)
    assert r.status_code == 200, r.text
    assert r.json()["product_id"] == pid and r.json()["revenue_source_id"] == rec["revenue_source_id"]
    mirrored = app_client.get(f"/api/finance/revenue-receipts/{rev['id']}", cookies=admin_cookies).json()
    assert mirrored["product_id"] == pid
    assert app_client.put(MONEY_IN.format(rev["id"]), json={"product_id": pid}, cookies=admin_cookies).status_code == 409
    assert app_client.put(MONEY_IN.format(999999), json={"product_id": pid}, cookies=admin_cookies).status_code == 404


def test_money_that_pays_an_invoice_is_tagged_on_the_invoice(app_client, admin_cookies):
    pid = _product(app_client, admin_cookies, _code()).json()["id"]
    account = make_account(app_client, admin_cookies, currency="USD")
    inv = _issued(app_client, admin_cookies, make_customer(app_client, admin_cookies))
    paid = app_client.post(f"{INV}/{inv['id']}/payments", json={
        "direction": "incoming", "amount": 100.0, "currency": "USD", "payment_date": "2026-09-10",
        "bank_account_id": account}, cookies=admin_cookies)
    assert paid.status_code in (200, 201), paid.text
    rows = app_client.get(f"/api/finance/accounts/{account}/transactions", cookies=admin_cookies).json()
    rows = rows.get("items", rows) if isinstance(rows, dict) else rows
    tx = next(t for t in rows if t.get("linked_invoice_id") == inv["id"])
    assert app_client.put(MONEY_IN.format(tx["id"]), json={"product_id": pid}, cookies=admin_cookies).status_code == 409
