"""
be/tests/test_derived_status_drift.py
Stored invoice and bill statuses are checked against their payments (audit 2026-11, finding M-6), and the normal
money workflows leave nothing for the integrity audit to report.
"""
from datetime import datetime

from sqlalchemy import text

from scripts.audit_db_integrity import run_audit
from test_audit_db_integrity import conn  # noqa: F401  (fixture: an empty schema without the later constraints)


def _sections(c):
    return {s["key"]: s for s in run_audit(c)}


def _invoice(c, iid, status, total):
    c.execute(text("INSERT INTO finance_sales_invoices (id, customer_id, invoice_number, issue_date, due_date, status, "
                   "currency, subtotal, total, tax_amount) VALUES (:i, 1, :n, '2026-09-01', '2026-09-30', :s, 'USD', :t, :t, 0)"),
              {"i": iid, "n": f"INV-{iid}", "s": status, "t": total})


def _bill(c, bid, status, total):
    c.execute(text("INSERT INTO finance_bills (id, vendor_id, bill_number, status, currency, total, capture_source, "
                   "is_reviewed, is_duplicate_override, requires_approval, vendor_to_confirm) "
                   "VALUES (:i, 1, :n, :s, 'USD', :t, 'manual', 1, 0, 0, 0)"), {"i": bid, "n": f"B-{bid}", "s": status, "t": total})


def _payment(c, invoice_id=None, bill_id=None, amount=0.0, reversed_=False, direction="incoming"):
    c.execute(text("INSERT INTO finance_payments (direction, related_invoice_id, related_bill_id, amount, currency, "
                   "payment_date, bank_account_id, is_reversed) VALUES (:d, :i, :b, :a, 'USD', '2026-09-10', 1, :r)"),
              {"d": direction, "i": invoice_id, "b": bill_id, "a": amount, "r": reversed_})


def test_an_invoice_marked_paid_without_receipts_is_reported(conn):
    _invoice(conn, 1, "paid", 500.0)                     # no receipt at all
    _invoice(conn, 2, "paid", 500.0); _payment(conn, invoice_id=2, amount=500.0)          # consistent
    _invoice(conn, 3, "partially_paid", 500.0); _payment(conn, invoice_id=3, amount=500.0)  # fully paid but says partial
    _invoice(conn, 4, "paid", 500.0); _payment(conn, invoice_id=4, amount=500.0, reversed_=True)  # receipt reversed
    conn.commit()
    found = _sections(conn)["derived:invoice_status"]
    assert sorted(i["invoice_id"] for i in found["sample"]) == [1, 3, 4]
    assert found["count"] == 3


def test_a_bill_marked_paid_without_payments_is_reported_unless_a_cheque_paid_it(conn):
    conn.execute(text("INSERT INTO finance_vendors (id, name, onboarding_status, is_active) VALUES (1, 'V', 'active', 1)"))
    _bill(conn, 1, "paid", 300.0)                          # no payment
    _bill(conn, 2, "paid", 300.0); _payment(conn, bill_id=2, amount=300.0, direction="outgoing")
    _bill(conn, 3, "approved", 300.0); _payment(conn, bill_id=3, amount=100.0, direction="outgoing")  # should be partially_paid
    _bill(conn, 4, "paid", 300.0)                          # paid by a posted cheque (no payment record, B1 rule)
    conn.execute(text("INSERT INTO finance_cheques (cheque_number, account_id, issue_date, amount, currency, payee, "
                      "purpose_type, status, posting_policy, fiscal_year, linked_bill_id, notes) "
                      "VALUES ('C-1', 1, '2026-09-01', 300, 'USD', 'V', 'vendor_payment', 'cleared', 'on_issue', 2026, 4, '')"))
    conn.commit()
    found = _sections(conn)["derived:bill_status"]
    assert sorted(b["bill_id"] for b in found["sample"]) == [1, 3]


def test_normal_money_workflows_leave_no_drift(app_client, admin_cookies):
    """Receipts, a partial and a reversed receipt, bill payments and a reversal, through the API: the audit finds
    no status or balance that disagrees with the ledger."""
    acc = app_client.post("/api/finance/accounts", json={
        "account_name": f"Drift {datetime.utcnow().timestamp()}", "bank_name": "HSBC Egypt",
        "account_number": f"DRIFT-{datetime.utcnow().timestamp()}", "currency": "USD", "opening_balance": 5000.0,
        "account_type": "bank"}, cookies=admin_cookies).json()["id"]
    cust = app_client.post("/api/finance/customers", json={"name": f"Drift Clinic {datetime.utcnow().timestamp()}"},
                           cookies=admin_cookies).json()["id"]
    receipts = []
    for n in range(2):
        inv = app_client.post("/api/finance/invoices", json={
            "customer_id": cust, "invoice_number": f"INV-DRIFT-{cust}-{n}", "issue_date": "2026-09-01",
            "due_date": "2026-09-30", "currency": "USD", "expected_bank_account_id": acc,
            "lines": [{"description": "Service", "quantity": 1, "unit_price": 1000.0}]}, cookies=admin_cookies).json()
        assert app_client.post(f"/api/finance/invoices/{inv['id']}/send", cookies=admin_cookies).status_code == 200
        pay = app_client.post(f"/api/finance/invoices/{inv['id']}/payments", json={
            "direction": "incoming", "amount": 400.0 if n == 0 else 1000.0, "currency": "USD", "payment_date": "2026-09-10",
            "bank_account_id": acc, "method": "bank_transfer", "reference": f"W-{n}"}, cookies=admin_cookies)
        assert pay.status_code == 201, pay.text
        receipts.append((inv["id"], pay.json()["id"]))
    rev = app_client.post(f"/api/finance/invoices/{receipts[1][0]}/payments/{receipts[1][1]}/reverse",
                          params={"reason": "Bounced", "reversal_date": "2026-09-12", "kind": "correction"},
                          cookies=admin_cookies)
    assert rev.status_code in (200, 201), rev.text

    from bill_test_helpers import create_approved, make_vendor, pay
    vid = make_vendor(app_client, admin_cookies, f"Drift Vendor {datetime.utcnow().timestamp()}")
    bill = create_approved(app_client, admin_cookies, vid, f"B-DRIFT-{cust}", 600.0)
    pay(app_client, admin_cookies, bill["id"], acc, 200.0)

    from db import get_engine
    with get_engine().connect() as c:
        found = {s["key"]: s for s in run_audit(c)}
    for key in ("derived:invoice_status", "derived:bill_status", "cache:balances"):
        assert found[key]["count"] == 0, (key, found[key]["sample"])
