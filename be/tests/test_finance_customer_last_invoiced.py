"""
be/tests/test_finance_customer_last_invoiced.py
BIL-8: the customer list says when each customer was last invoiced, so the invoice form can put
recent ones first. Only issued invoices count: a draft or a voided invoice is not invoicing.
"""
from invoice_test_helpers import BASE, create_invoice, make_customer

CUSTOMERS = "/api/finance/customers"


def _last(client, cookies, customer_id):
    listed = client.get(CUSTOMERS, params={"is_active": True, "limit": 100}, cookies=cookies)
    assert listed.status_code == 200, listed.text
    from_list = {c["id"]: c["last_invoiced_on"] for c in listed.json()}[customer_id]
    one = client.get(f"{CUSTOMERS}/{customer_id}", cookies=cookies)
    assert one.status_code == 200, one.text
    assert one.json()["last_invoiced_on"] == from_list
    return from_list


def test_last_invoiced_on_is_the_latest_issue_date_of_issued_invoices(app_client, admin_cookies):
    cust = make_customer(app_client, admin_cookies)
    other = make_customer(app_client, admin_cookies)
    assert _last(app_client, admin_cookies, cust) is None

    create_invoice(app_client, admin_cookies, cust, send=True, issue_date="2026-03-10", due_date="2026-04-10")
    create_invoice(app_client, admin_cookies, cust, send=True, issue_date="2026-01-05", due_date="2026-02-05")
    create_invoice(app_client, admin_cookies, cust, issue_date="2026-06-01", due_date="2026-07-01")  # stays a draft

    assert _last(app_client, admin_cookies, cust) == "2026-03-10"
    assert _last(app_client, admin_cookies, other) is None


def test_a_voided_invoice_does_not_count(app_client, admin_cookies):
    cust = make_customer(app_client, admin_cookies)
    inv = create_invoice(app_client, admin_cookies, cust, send=True, issue_date="2026-05-20", due_date="2026-06-20")
    voided = app_client.delete(f"{BASE}/{inv['id']}", params={"reason": "Wrong customer"}, cookies=admin_cookies)
    assert voided.status_code == 200, voided.text

    assert _last(app_client, admin_cookies, cust) is None
