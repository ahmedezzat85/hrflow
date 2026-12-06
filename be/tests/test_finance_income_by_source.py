"""
be/tests/test_finance_income_by_source.py
Income by source (D-070): all money into the Egyptian entity (Local book) in four sources, tied to the Local profit
and loss, with US-company transfers listed apart. Read-only.
"""
from test_finance_books import _account, _get, _transfer, _tx, TODAY
from test_finance_revenue import _receipt, _sources
from invoice_test_helpers import create_invoice, make_customer, receipt


def _income(client, cookies, **extra):
    params = {"date_from": TODAY, "date_to": TODAY, "currency": "ALL"}
    params.update(extra)
    return _get(client, cookies, "income-by-source", **params)


def _tie(data):
    for rec in data["reconciliation"]:
        assert rec["difference"] == 0.0, rec
        assert rec["counted"] + rec["needs_review"] == rec["total"] == rec["profit_and_loss_revenue"]


def test_four_sources_tie_to_the_local_profit_and_loss(app_client, admin_cookies, employee_cookies):
    local = _account(app_client, admin_cookies, "INC Local", "USD", book="local", opening=1000.0)
    local2 = _account(app_client, admin_cookies, "INC Local 2", "USD", book="local", opening=1000.0)
    over = _account(app_client, admin_cookies, "INC Over", "USD", book="overseas", opening=90000.0)
    src = _sources(app_client, admin_cookies)
    cust = make_customer(app_client, admin_cookies, "INC Customer")
    inv = create_invoice(app_client, admin_cookies, cust, amount=400.0, issue_date=TODAY, due_date=TODAY, send=True)
    assert receipt(app_client, admin_cookies, inv["id"], local["id"], 400.0, date=TODAY).status_code in (200, 201)
    assert _receipt(app_client, admin_cookies, local["id"], src["stripe_payout"]["id"], 250.0).status_code == 201
    _tx(app_client, admin_cookies, local["id"], "in", 75.0, "USD", "Deposit with no note")
    _transfer(app_client, admin_cookies, over["id"], local["id"], 3000.0)  # money from the US company
    _transfer(app_client, admin_cookies, local["id"], local2["id"], 500.0)  # between own accounts

    data = _income(app_client, admin_cookies)
    usd = data["totals_by_currency"]["USD"]
    assert (usd["customer_invoices"], usd["direct_other"], usd["us_company"], usd["needs_review"]) == (400.0, 250.0, 3000.0, 75.0)
    assert usd["total"] == 3725.0 and usd["counted"] == 3650.0
    assert usd["not_income"] == 500.0  # the own-account move is shown apart and never counted
    _tie(data)
    assert data["needs_review_count"] == 1
    assert {i["source"] for i in data["items"]} == {"customer_invoices", "direct_other", "us_company", "needs_review"}
    assert [t["from_amount"] for t in data["transfers"]] == [3000.0] and data["transfers"][0]["counted"] is True
    assert app_client.get("/api/finance/reports/income-by-source", params={"date_from": TODAY, "date_to": TODAY}, cookies=employee_cookies).status_code == 403


def test_us_money_in_egp_stays_apart_from_usd_and_reconciles_per_currency(app_client, admin_cookies):
    local_egp = _account(app_client, admin_cookies, "INC EGP", "EGP", book="local", opening=0.0)
    over = _account(app_client, admin_cookies, "INC Over FX", "USD", book="overseas", opening=90000.0)
    resp = app_client.post("/api/finance/transfers", json={
        "from_account_id": over["id"], "to_account_id": local_egp["id"], "date": TODAY, "from_amount": 1000.0, "from_currency": "USD",
        "to_amount": 49750.0, "to_currency": "EGP", "fx_rate": 49.75, "transfer_type": "same_bank_fx", "exchange_reference": "BANK-REF-1"},
        cookies=admin_cookies)
    assert resp.status_code == 201, resp.text

    data = _income(app_client, admin_cookies)
    assert data["totals_by_currency"]["EGP"]["us_company"] == 49750.0
    assert "USD" not in data["totals_by_currency"] or data["totals_by_currency"]["USD"]["us_company"] == 0.0
    row = data["transfers"][0]
    assert (row["from_amount"], row["from_currency"], row["to_amount"], row["to_currency"], row["fx_rate"]) == (1000.0, "USD", 49750.0, "EGP", 49.75)
    assert row["reference"] == "BANK-REF-1" and row["flags"] == []
    _tie(data)
    only_usd = _income(app_client, admin_cookies, currency="USD")
    assert "EGP" not in only_usd["totals_by_currency"]


def test_a_voided_transfer_and_a_reversed_receipt_drop_out_and_still_tie(app_client, admin_cookies):
    local = _account(app_client, admin_cookies, "INC Void", "USD", book="local", opening=0.0)
    over = _account(app_client, admin_cookies, "INC Void Over", "USD", book="overseas", opening=90000.0)
    src = _sources(app_client, admin_cookies)
    tr = _transfer(app_client, admin_cookies, over["id"], local["id"], 800.0)
    assert app_client.post(f"/api/finance/transfers/{tr['id']}/void", json={"reason": "Entered the wrong amount"}, cookies=admin_cookies).status_code == 200
    created = _receipt(app_client, admin_cookies, local["id"], src["direct_transfer"]["id"], 400.0)
    assert created.status_code == 201
    rev = app_client.post(f"/api/finance/revenue-receipts/{created.json()['id']}/reverse", json={"reason": "entered twice", "reversal_date": TODAY}, cookies=admin_cookies)
    assert rev.status_code in (200, 201), rev.text

    data = _income(app_client, admin_cookies)
    usd = data["totals_by_currency"].get("USD", {})
    assert usd.get("us_company", 0.0) == 0.0 and usd.get("direct_other", 0.0) == 0.0
    assert data["transfers"] == []
    _tie(data)


def test_transfer_flags_missing_reference_and_possible_duplicate(app_client, admin_cookies):
    local = _account(app_client, admin_cookies, "INC Flag", "USD", book="local", opening=0.0)
    over = _account(app_client, admin_cookies, "INC Flag Over", "USD", book="overseas", opening=90000.0)
    _transfer(app_client, admin_cookies, over["id"], local["id"], 1234.0)
    _transfer(app_client, admin_cookies, over["id"], local["id"], 1234.0)
    rows = _income(app_client, admin_cookies)["transfers"]
    assert len(rows) == 2
    for r in rows:
        assert set(r["flags"]) == {"no_reference", "possible_duplicate"}


def test_period_bounds_are_validated_and_overseas_money_is_never_counted(app_client, admin_cookies):
    over = _account(app_client, admin_cookies, "INC Only Over", "USD", book="overseas", opening=1000.0)
    src = _sources(app_client, admin_cookies)
    assert _receipt(app_client, admin_cookies, over["id"], src["stripe_payout"]["id"], 999.0).status_code == 201
    data = _income(app_client, admin_cookies, date_from="2000-01-01", date_to="2000-01-31")
    assert data["totals_by_currency"] == {} and data["items"] == []
    for bad in ({"date_from": "2026-13-01"}, {"date_from": "2026-09-30", "date_to": "2026-09-01"}):
        resp = app_client.get("/api/finance/reports/income-by-source", params={"date_from": TODAY, "date_to": TODAY, **bad}, cookies=admin_cookies)
        assert resp.status_code == 400
    assert app_client.get("/api/finance/reports/income-by-source", cookies=admin_cookies).status_code == 422
    all_in = _income(app_client, admin_cookies)
    assert all(i["account_name"] != over["account_name"] for i in all_in["items"])


def test_an_unsettled_transfer_is_counted_as_the_ledger_counts_it_and_flagged(app_client, admin_cookies):
    local = _account(app_client, admin_cookies, "INC Transit", "USD", book="local", opening=0.0)
    over = _account(app_client, admin_cookies, "INC Transit Over", "USD", book="overseas", opening=90000.0)
    resp = app_client.post("/api/finance/transfers", json={
        "from_account_id": over["id"], "to_account_id": local["id"], "date": TODAY, "from_amount": 700.0, "from_currency": "USD",
        "transfer_type": "internal", "confirmed_leg": "from_only", "exchange_reference": "WIRE-1"}, cookies=admin_cookies)
    assert resp.status_code == 201, resp.text
    data = _income(app_client, admin_cookies)
    # The ledger already holds the money-in row, so the Local P&L counts it: the report follows it and flags it
    assert data["totals_by_currency"]["USD"]["us_company"] == 700.0
    row = data["transfers"][0]
    assert row["counted"] is True and row["flags"] == ["not_settled"] and row["settlement_status"] == "in_transit" and row["reference"] == "WIRE-1"
    _tie(data)


def test_an_intercompany_invoice_receipt_counts_as_money_from_the_us_company(app_client, admin_cookies):
    local = _account(app_client, admin_cookies, "INC Interco", "USD", book="local", opening=0.0)
    cust = app_client.post("/api/finance/customers", json={"name": "INC Overseas Entity", "is_intercompany": True}, cookies=admin_cookies).json()["id"]
    inv = create_invoice(app_client, admin_cookies, cust, amount=900.0, issue_date=TODAY, due_date=TODAY, send=True)
    assert receipt(app_client, admin_cookies, inv["id"], local["id"], 900.0, date=TODAY).status_code in (200, 201)
    data = _income(app_client, admin_cookies)
    usd = data["totals_by_currency"]["USD"]
    assert usd["us_company"] == 900.0 and usd["customer_invoices"] == 0.0
    _tie(data)


# ---- Excel export (H4) ---------------------------------------------------------------------------------------
def _export(client, cookies, **extra):
    params = {"date_from": TODAY, "date_to": TODAY, "currency": "ALL"}
    params.update(extra)
    return client.get("/api/finance/reports/income-by-source/export", params=params, cookies=cookies)


def _workbook(resp):
    import io
    import openpyxl
    return openpyxl.load_workbook(io.BytesIO(resp.content))


def test_the_export_matches_the_screen_is_audited_and_formula_safe(app_client, admin_cookies, employee_cookies):
    local = _account(app_client, admin_cookies, "INC Export", "USD", book="local", opening=0.0)
    over = _account(app_client, admin_cookies, "INC Export Over", "USD", book="overseas", opening=90000.0)
    src = _sources(app_client, admin_cookies)
    assert _receipt(app_client, admin_cookies, local["id"], src["stripe_payout"]["id"], 250.0).status_code == 201
    _tx(app_client, admin_cookies, local["id"], "in", 75.0, "USD", '=HYPERLINK("http://evil","click")')
    _transfer(app_client, admin_cookies, over["id"], local["id"], 3000.0)
    screen = _income(app_client, admin_cookies)

    resp = _export(app_client, admin_cookies)
    assert resp.status_code == 200 and "spreadsheetml" in resp.headers["content-type"]
    assert resp.headers["cache-control"] == "no-store" and "egypt-income-" in resp.headers["content-disposition"]
    wb = _workbook(resp)
    assert wb.sheetnames == ["Summary", "Monthly", "Transactions", "US transfers"]

    # Summary equals the screen's totals, per currency
    summary = [r for r in wb["Summary"].iter_rows(values_only=True) if r and r[0] == "USD"][0]
    usd = screen["totals_by_currency"]["USD"]
    assert summary[1:10] == (usd["customer_invoices"], usd["direct_other"], usd["us_company"], usd["needs_review"], usd["total"], usd["counted"],
                             screen["reconciliation"][0]["profit_and_loss_revenue"], 0.0, usd["not_income"])
    # Every item is in the file, and the money in the Transactions sheet adds up to the screen
    rows = [r for r in wb["Transactions"].iter_rows(min_row=5, values_only=True) if r[0]]
    assert len(rows) == screen["item_count"] and round(sum(r[6] for r in rows), 2) == usd["total"]
    texts = [c for r in wb["Transactions"].iter_rows(values_only=True) for c in r if isinstance(c, str)]
    assert "'=HYPERLINK(\"http://evil\",\"click\")" in texts and not any(t.startswith("=") for t in texts)
    transfers = [r for r in wb["US transfers"].iter_rows(min_row=5, values_only=True) if r[0]]
    assert len(transfers) == 1 and transfers[0][4] == 3000.0
    assert any("No written services agreement" in str(c) for r in wb["Summary"].iter_rows(values_only=True) for c in r)

    audit = app_client.get("/api/finance/reports/export-audits", params={"report_key": "income_by_source"}, cookies=admin_cookies).json()
    assert audit[0]["row_count"] == screen["item_count"] + 1 and audit[0]["file_name"].endswith(".xlsx")
    import json
    assert json.loads(audit[0]["filters_json"])["date_from"] == TODAY
    assert _export(app_client, employee_cookies).status_code == 403
    assert app_client.get("/api/finance/reports/income-by-source/export", cookies=admin_cookies).status_code == 422
    assert _export(app_client, admin_cookies, date_from="2026-13-01").status_code == 400
