"""
be/tests/test_finance_analytics_commissions.py
Analytics Commissions tab (D-068): periods per salesperson with their status, open invoices not yet earned, the Excel
statement, refusing to mark a running period as paid, and the Sales performance figures.
"""
import io
from datetime import date

import openpyxl

from finance.services import commissions_service
from invoice_test_helpers import create_invoice, make_account, receipt
from test_finance_sales_commissions import SETTLE, SP, _customer, _salesperson

P = "/api/finance/commissions/periods"
PENDING = "/api/finance/commissions/pending-invoices"
PERFORMANCE = "/api/finance/commissions/performance"
STATEMENT = "/api/finance/commissions/statement.xlsx"


def _pay(client, cookies, customer_id, account, amount, when, ref, currency="USD"):
    inv = create_invoice(client, cookies, customer_id, amount=amount, currency=currency, send=True)
    resp = receipt(client, cookies, inv["id"], account, inv["total"], currency=currency, reference=ref, date=when)
    assert resp.status_code == 201, resp.text
    return inv


def _periods(client, cookies, year):
    resp = client.get(P, params={"year": year}, cookies=cookies)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _mine(data, salesperson_id):
    return [p for p in data["periods"] if p["salesperson_id"] == salesperson_id]


def test_periods_status_earlier_years_and_running_period_refusal(app_client, admin_cookies, monkeypatch):
    monkeypatch.setattr(commissions_service, "today", lambda: date(2026, 8, 20))
    acc = make_account(app_client, admin_cookies, balance=0.0)
    quarterly = _salesperson(app_client, admin_cookies, "APC Quarterly")
    monthly = _salesperson(app_client, admin_cookies, "APC Monthly")
    assert app_client.patch(f"{SP}/{monthly['id']}", json={"settlement_frequency": "monthly"}, cookies=admin_cookies).status_code == 200
    q_cust = _customer(app_client, admin_cookies, "APC Q Co", quarterly["id"], 10)
    m_cust = _customer(app_client, admin_cookies, "APC M Co", monthly["id"], 5)
    _pay(app_client, admin_cookies, q_cust["id"], acc, 1000.0, "2025-12-15", "APC-1")  # last year, still unpaid
    _pay(app_client, admin_cookies, q_cust["id"], acc, 2000.0, "2026-08-01", "APC-2")  # running quarter
    _pay(app_client, admin_cookies, m_cust["id"], acc, 4000.0, "2026-07-31", "APC-3")  # ended month

    data = _periods(app_client, admin_cookies, 2026)
    assert [(p["label"], p["status"]) for p in _mine(data, quarterly["id"])] == [("Q3 2026", "in_progress"), ("Q4 2025", "to_pay")]
    assert [(p["label"], p["status"], p["due"][0]["amount"]) for p in _mine(data, monthly["id"])] == [("Jul 2026", "to_pay", 200.0)]
    assert 2025 in data["years"] and data["to_pay"][0]["amount"] >= 300.0 and data["in_progress"][0]["amount"] >= 200.0

    # a running period cannot be marked as paid, an ended one can
    body = {"salesperson_id": quarterly["id"], "settled_date": "2026-08-20", "reference": "W-1"}
    refused = app_client.post(SETTLE, json={**body, "period_start": "2026-07-01", "period_end": "2026-09-30"}, cookies=admin_cookies)
    assert refused.status_code == 400 and "has not ended" in refused.json()["detail"]
    before = sum(t["amount"] for t in data["paid_in_year"])
    done = app_client.post(SETTLE, json={**body, "period_start": "2025-10-01", "period_end": "2025-12-31"}, cookies=admin_cookies)
    assert done.status_code == 201, done.text

    after = _periods(app_client, admin_cookies, 2026)
    assert [p["label"] for p in _mine(after, quarterly["id"])] == ["Q3 2026"]  # the paid earlier year drops out
    assert sum(t["amount"] for t in after["paid_in_year"]) == before + 100.0  # counted in the year it was paid
    old = _mine(_periods(app_client, admin_cookies, 2025), quarterly["id"])[0]
    assert old["status"] == "paid" and old["due"] == [] and old["settlements"][0]["reference"] == "W-1"

    # the settlement stays visible after the salesperson's frequency changes
    assert app_client.patch(f"{SP}/{quarterly['id']}", json={"settlement_frequency": "monthly"}, cookies=admin_cookies).status_code == 200
    moved = _mine(_periods(app_client, admin_cookies, 2025), quarterly["id"])[0]
    assert moved["label"] == "Dec 2025" and moved["settlements"][0]["id"] == done.json()["id"]


def test_pending_invoices_statement_export_audit_and_permissions(app_client, admin_cookies, employee_cookies):
    acc = make_account(app_client, admin_cookies, balance=0.0)
    sp = _salesperson(app_client, admin_cookies, "=cmd APC Export")  # formula injection attempt in a name
    cust = _customer(app_client, admin_cookies, "+APC Export Co", sp["id"], 4)
    _pay(app_client, admin_cookies, cust["id"], acc, 5000.0, "2025-02-10", "APC-X1")
    open_inv = create_invoice(app_client, admin_cookies, cust["id"], amount=900.0, send=True)

    pending = app_client.get(PENDING, params={"salesperson_id": sp["id"]}, cookies=admin_cookies).json()
    assert [(p["invoice_number"], p["base_amount"], p["expected_amount"]) for p in pending] == [(open_inv["invoice_number"], 900.0, 36.0)]

    params = {"salesperson_id": sp["id"], "period_start": "2025-01-01", "period_end": "2025-03-31"}
    resp = app_client.get(STATEMENT, params=params, cookies=admin_cookies)
    assert resp.status_code == 200 and "spreadsheetml" in resp.headers["content-type"]
    cells = [c.value for row in openpyxl.load_workbook(io.BytesIO(resp.content)).active.iter_rows() for c in row]
    assert not any(isinstance(c, str) and c[:1] in ("=", "+", "@") for c in cells)
    assert 200.0 in cells and "Not paid" in cells
    audits = app_client.get("/api/finance/reports/export-audits?report_key=commission_statement", cookies=admin_cookies).json()
    assert audits and audits[0]["row_count"] == 1
    assert app_client.get(STATEMENT, params={**params, "period_start": "2024-01-01", "period_end": "2024-03-31"}, cookies=admin_cookies).status_code == 404

    for path, query in ((P, {}), (PENDING, {}), (PERFORMANCE, {}), (STATEMENT, params)):
        assert app_client.get(path, params=query, cookies=employee_cookies).status_code == 403


def _product(client, cookies, name, code):
    resp = client.post("/api/finance/products", json={"name": name, "code": code, "product_type": "saas_subscription", "default_currency": "USD"}, cookies=cookies)
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_performance_ties_to_the_commission_rows_and_splits_products(app_client, admin_cookies):
    acc = make_account(app_client, admin_cookies, balance=0.0)
    sp = _salesperson(app_client, admin_cookies, "APC Performer")
    idle = _salesperson(app_client, admin_cookies, "APC Idle")
    cust = _customer(app_client, admin_cookies, "APC Perf Co", sp["id"], 7)
    cloud = _product(app_client, admin_cookies, "APC Cloud", "APCCL")
    support = _product(app_client, admin_cookies, "APC Support", "APCSU")
    # three lines whose shares do not divide evenly into cents
    lines = [
        {"description": "a", "quantity": 1, "unit_price": 100.0, "line_total": 100.0, "product_id": cloud},
        {"description": "b", "quantity": 1, "unit_price": 100.0, "line_total": 100.0, "product_id": support},
        {"description": "c", "quantity": 1, "unit_price": 100.0, "line_total": 100.0},
    ]
    inv = create_invoice(app_client, admin_cookies, cust["id"], amount=300.0, send=True, lines=lines)
    assert receipt(app_client, admin_cookies, inv["id"], acc, inv["total"], reference="APC-P1", date="2025-05-20").status_code == 201
    _pay(app_client, admin_cookies, cust["id"], acc, 1000.0, "2025-06-02", "APC-P2")

    data = app_client.get(PERFORMANCE, cookies=admin_cookies).json()
    mine = [r for r in data["rows"] if r["salesperson_id"] == sp["id"]]
    commissions = app_client.get("/api/finance/commissions", params={"salesperson_id": sp["id"]}, cookies=admin_cookies).json()
    for month in ("2025-05", "2025-06"):
        for key in ("base_amount", "amount"):
            shown = round(sum(r[key] for r in mine if r["month"] == month), 2)
            earned = round(sum(c[key] for c in commissions if c["earned_date"].startswith(month)), 2)
            assert shown == earned, (month, key)
    may = {r["product_name"]: r["base_amount"] for r in mine if r["month"] == "2025-05"}
    assert set(may) == {"APC Cloud", "APC Support", "Untagged revenue"} and round(sum(may.values()), 2) == 300.0
    assert {sp["id"], idle["id"]} <= {p["id"] for p in data["salespeople"]}  # active ones show even with nothing earned
