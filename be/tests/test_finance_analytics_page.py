"""
be/tests/test_finance_analytics_page.py
Analytics page (D-068): the revenue breakdown says which money counts, splits Egypt / US by the receiving account's
book and leaves company-to-company money out.
"""
from test_finance_books import _account, _get, _transfer, _tx, TODAY
from test_finance_revenue import _receipt, _sources
from invoice_test_helpers import make_customer


def _breakdown(client, cookies):
    return _get(client, cookies, "revenue-breakdown", currency="ALL", book="consolidated", date_from=TODAY, date_to=TODAY)


def _sum(rows, **match):
    return round(sum(r["amount"] for r in rows if all(r[k] == v for k, v in match.items())), 2)


def test_only_sales_money_counts_split_by_book(app_client, admin_cookies, employee_cookies):
    local = _account(app_client, admin_cookies, "APG Local", "USD", book="local", opening=5000.0)
    over = _account(app_client, admin_cookies, "APG Over", "USD", book="overseas", opening=5000.0)
    src = _sources(app_client, admin_cookies)
    cust = make_customer(app_client, admin_cookies, "APG Customer")

    assert _receipt(app_client, admin_cookies, over["id"], src["stripe_payout"]["id"], 700.0, customer_id=cust).status_code == 201
    assert _receipt(app_client, admin_cookies, local["id"], src["direct_transfer"]["id"], 300.0).status_code == 201
    _tx(app_client, admin_cookies, local["id"], "in", 55.0, "USD", "Plain deposit with no category")
    _transfer(app_client, admin_cookies, over["id"], local["id"], 1000.0)  # money from the US company

    rows = _breakdown(app_client, admin_cookies)["rows"]
    assert _sum(rows, counted=True, book_code="overseas") == 700.0
    assert _sum(rows, counted=True, book_code="local") == 300.0
    assert _sum(rows, counted=False) == 55.0  # still reported, never counted
    assert _sum(rows) == 1055.0  # the transfer is in neither figure
    assert next(r for r in rows if r["amount"] == 700.0)["customer_id"] == cust
    assert app_client.get("/api/finance/reports/revenue-breakdown", cookies=employee_cookies).status_code == 403


def test_a_reversed_receipt_nets_out_of_the_counted_figure(app_client, admin_cookies):
    local = _account(app_client, admin_cookies, "APG Reverse", "USD", book="local", opening=5000.0)
    src = _sources(app_client, admin_cookies)
    created = _receipt(app_client, admin_cookies, local["id"], src["direct_transfer"]["id"], 400.0)
    assert created.status_code == 201, created.text
    resp = app_client.post(f"/api/finance/revenue-receipts/{created.json()['id']}/reverse",
                           json={"reason": "entered twice", "reversal_date": TODAY}, cookies=admin_cookies)
    assert resp.status_code in (200, 201), resp.text

    rows = _breakdown(app_client, admin_cookies)["rows"]
    assert _sum(rows, counted=True) == 0.0
    assert _sum(rows, counted=False) == 0.0
