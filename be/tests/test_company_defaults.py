"""
be/tests/test_company_defaults.py
Company entity and currency defaults are defined once (finance/company_defaults.py) and totals are never added
across currencies (audit 2026-11, finding M-9).
"""
import os
from datetime import datetime

from finance import company_defaults as cd

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def test_the_entity_names_appear_only_in_the_defaults_module():
    names = [e["value"] for e in cd.LEGAL_ENTITIES]
    offenders = []
    roots = [(os.path.join(REPO, "be"), ".py"), (os.path.join(REPO, "fe", "public", "js"), ".js")]
    for root, ext in roots:
        for d, dirs, files in os.walk(root):
            dirs[:] = [x for x in dirs if x not in ("tests", "migrations", "scripts", "__pycache__", ".venv", "node_modules")]
            for f in files:
                path = os.path.join(d, f)
                if not f.endswith(ext) or path.endswith(os.path.join("finance", "company_defaults.py")):
                    continue
                text = open(path, encoding="utf-8", errors="ignore").read()
                offenders += [f"{os.path.relpath(path, REPO)}: {n}" for n in names if n in text]
    assert not offenders, offenders


def test_the_browser_reads_the_same_defaults(app_client, admin_cookies, employee_cookies):
    res = app_client.get("/api/finance/company-defaults", cookies=admin_cookies)
    assert res.status_code == 200
    assert res.json() == cd.as_dict()
    assert app_client.get("/api/finance/company-defaults", cookies=employee_cookies).status_code == 403


def test_new_records_take_the_configured_defaults(app_client, admin_cookies):
    vendor = app_client.post("/api/finance/vendors", json={"default_tax_status": "taxable", "name": f"Defaults Vendor {datetime.utcnow().timestamp()}"},
                             cookies=admin_cookies).json()
    assert (vendor["default_currency"], vendor["country"], vendor["payment_terms_days"]) == (
        cd.DEFAULT_VENDOR_CURRENCY, cd.DEFAULT_COUNTRY, cd.DEFAULT_PAYMENT_TERMS_DAYS)
    customer = app_client.post("/api/finance/customers", json={"name": f"Defaults Clinic {datetime.utcnow().timestamp()}"},
                               cookies=admin_cookies).json()
    assert (customer["default_currency"], customer["country"]) == (cd.DEFAULT_CUSTOMER_CURRENCY, cd.DEFAULT_COUNTRY)

    from bill_test_helpers import create_draft
    bill = create_draft(app_client, admin_cookies, vendor["id"], "DEF-001", 10.0)
    assert bill["legal_entity"] == cd.DEFAULT_BILL_LEGAL_ENTITY


def _account(client, cookies, currency):
    return client.post(
        "/api/finance/accounts",
        json={"account_name": f"{currency} acct {datetime.utcnow().timestamp()}", "bank_name": "HSBC Egypt",
              "account_number": f"{currency}-{datetime.utcnow().timestamp()}", "currency": currency,
              "opening_balance": 0.0, "account_type": "bank"},
        cookies=cookies,
    ).json()["id"]


def test_customer_totals_stay_in_their_own_currencies(app_client, admin_cookies):
    cust = app_client.post("/api/finance/customers", json={"name": f"Two Currency Clinic {datetime.utcnow().timestamp()}"},
                           cookies=admin_cookies).json()
    for n, (cur, price) in enumerate((("USD", 1000.0), ("EGP", 50000.0))):
        res = app_client.post(
            "/api/finance/invoices",
            json={"customer_id": cust["id"], "invoice_number": f"INV-M9-{cust['id']}-{n}", "issue_date": "2026-09-01",
                  "due_date": "2026-09-30", "currency": cur, "expected_bank_account_id": _account(app_client, admin_cookies, cur),
                  "lines": [{"description": "Service", "quantity": 1, "unit_price": price}]},
            cookies=admin_cookies,
        )
        assert res.status_code == 201, res.text

    data = app_client.get(f"/api/finance/activity/customer/{cust['id']}", cookies=admin_cookies).json()
    attrs = {a["label"]: a["value"] for a in data["summary"]["attributes"]}
    # EGP invoices carry the 14% default VAT: 50,000 + 7,000
    assert attrs["Total Invoiced"] == "57,000.00 EGP + 1,000.00 USD"
    assert "58,000" not in attrs["Total Invoiced"]


def test_missing_country_and_terms_are_shown_as_unknown_not_invented(app_client, admin_cookies):
    cust = app_client.post("/api/finance/customers", json={"name": f"Bare Clinic {datetime.utcnow().timestamp()}"},
                           cookies=admin_cookies).json()
    from db import get_db_context
    from finance.models import CustomerDB
    with get_db_context() as db:
        row = db.get(CustomerDB, cust["id"])
        row.country = None
        row.payment_terms_days = None
        db.commit()
    data = app_client.get(f"/api/finance/activity/customer/{cust['id']}", cookies=admin_cookies).json()
    attrs = {a["label"]: a["value"] for a in data["summary"]["attributes"]}
    assert attrs["Country"] == "—" and attrs["Payment Terms"] == "—"
