"""
be/tests/test_finance_import_stripe.py
REV-S3: the Stripe file import. All names, ids and amounts are made up.
"""
import pytest

from import_test_helpers import manifest_csv
from invoice_test_helpers import make_customer

STRIPE_COLUMNS = ["type", "payment_date", "customer_name", "plan_name", "amount", "fee", "stripe_id", "salesperson",
                  "product", "invoice_number", "payout_account"]


def _db():
    from db import get_db_context

    return get_db_context()


def _account(name, number, currency="USD"):
    from finance.models import FinanceBankAccountDB

    with _db() as db:
        row = FinanceBankAccountDB(account_name=name, bank_name="Made-up Bank", account_number=number, currency=currency,
                                   account_type="bank", opening_balance=0.0, current_balance=0.0, is_active=True)
        db.add(row)
        db.commit()
        return row.id


@pytest.fixture()
def setup(app_client, admin_cookies):
    from finance.models import ProductDB, SalespersonDB

    with _db() as db:
        product = ProductDB(name="Made-up Cloud", code="CLOUD", product_type="support")
        person = SalespersonDB(name="Sam Sample")
        db.add_all([product, person])
        db.commit()
        ids = {"product": product.id, "person": person.id}
    ids["stripe"] = _account("Stripe", "STRIPE")
    ids["bank"] = _account("Made-up US", "US-1")
    return ids


def _row(**values):
    return {"payment_date": "2025-03-10", "customer_name": "Example Clinic", "amount": "100", **values}


def _post(client, cookies, rows, commit=False, **form):
    files = {"manifest": ("stripe.csv", manifest_csv("stripe", rows, columns=STRIPE_COLUMNS), "text/csv")}
    form = {"default_product": "CLOUD", "payout_account": "Made-up US", **form}
    url = "/api/finance/imports/stripe" + ("" if commit else "/dry-run")
    if commit:
        form["confirm_posting"] = "true"
    resp = client.post(url, files=files, data=form, cookies=cookies)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _balance(account_id):
    from finance.models import FinanceBankAccountDB

    with _db() as db:
        return round(db.get(FinanceBankAccountDB, account_id).current_balance, 2)


def _codes(report):
    return [[f["code"] for f in r["findings"]] for r in report["rows"]]


def test_payments_fees_and_a_payout_balance_the_stripe_account(app_client, admin_cookies, setup):
    from finance.models import LedgerTransactionDB, StripeRowDB

    # newest first, as Stripe lists them: the payout comes before the money it pays out
    rows = [
        _row(type="payout", amount="-145.50", stripe_id="po_1", customer_name="Stripe", payment_date="2025-03-20"),
        _row(stripe_id="ch_2", amount="50", fee="1.50", customer_name="Other Lab", plan_name="Monthly"),
        _row(stripe_id="ch_1", amount="100", fee="3", salesperson="sam sample", plan_name="Yearly"),
    ]
    dry = _post(app_client, admin_cookies, rows)
    assert dry["rows_error"] == 0 and dry["rows_posting"] == 3 and _balance(setup["stripe"]) == 0

    done = _post(app_client, admin_cookies, rows, commit=True)
    assert done["rows_created"] == 3, done["rows"]
    assert _balance(setup["stripe"]) == 0.0  # 150 charged - 4.50 fees - 145.50 paid out
    assert _balance(setup["bank"]) == 145.5
    with _db() as db:
        first = db.query(StripeRowDB).filter(StripeRowDB.stripe_id == "ch_1").one()
        tx = db.get(LedgerTransactionDB, first.ledger_transaction_id)
        assert tx.source == "revenue_receipt" and tx.product_id == setup["product"] and tx.payee_name == "Example Clinic"
        assert first.salesperson_id == setup["person"] and db.get(LedgerTransactionDB, first.fee_ledger_transaction_id).amount == 3

    # the same file again, and the next month: nothing twice, and the salesperson is remembered
    again = _post(app_client, admin_cookies, rows)
    assert again["rows_duplicate"] == 3
    _post(app_client, admin_cookies, [_row(stripe_id="ch_3", payment_date="2025-04-10")], commit=True)
    with _db() as db:
        assert db.query(StripeRowDB).filter(StripeRowDB.stripe_id == "ch_3").one().salesperson_id == setup["person"]


def test_refunds_in_part_and_in_full(app_client, admin_cookies, setup):
    _post(app_client, admin_cookies, [_row(stripe_id="ch_1", fee="3")], commit=True)
    part = _post(app_client, admin_cookies, [_row(type="refund", amount="-40", stripe_id="ch_1", payment_date="2025-03-15")], commit=True)
    assert part["rows_created"] == 1, part["rows"]
    assert _balance(setup["stripe"]) == 57.0  # Stripe keeps the fee

    receipts = app_client.get("/api/finance/revenue-receipts", cookies=admin_cookies).json()
    original = next(r for r in (receipts["items"] if isinstance(receipts, dict) else receipts) if r["direction"] == "in")
    full = app_client.post(f"/api/finance/revenue-receipts/{original['id']}/reverse", json={"reason": "x"}, cookies=admin_cookies)
    assert full.status_code == 400

    too_much = _post(app_client, admin_cookies, [_row(type="refund", amount="70", stripe_id="ch_1", payment_date="2025-03-16")])
    assert "refund_too_large" in _codes(too_much)[0]
    rest = _post(app_client, admin_cookies, [_row(type="refund", amount="60", fee="3", stripe_id="ch_1", payment_date="2025-03-16")], commit=True)
    assert rest["rows_created"] == 1, rest["rows"]
    assert _balance(setup["stripe"]) == 0.0


def test_reversing_an_imported_receipt_gives_the_fee_back(app_client, admin_cookies, setup):
    done = _post(app_client, admin_cookies, [_row(stripe_id="ch_1", fee="3")], commit=True)
    tx_id = done["rows"][0]["created_id"]
    resp = app_client.post(f"/api/finance/revenue-receipts/{tx_id}/reverse", json={"reason": "x"}, cookies=admin_cookies)
    assert resp.status_code == 201, resp.text
    assert _balance(setup["stripe"]) == 0.0


def test_a_payment_of_an_invoice_and_its_refund(app_client, admin_cookies, setup):
    customer = make_customer(app_client, admin_cookies, "Example Clinic")
    invoice = app_client.post("/api/finance/invoices", cookies=admin_cookies, json={
        "customer_id": customer, "invoice_number": "INV-S1", "issue_date": "2025-03-01", "due_date": "2025-03-31",
        "currency": "USD", "lines": [{"description": "Licence", "quantity": 1, "unit_price": 100}]}).json()
    app_client.post(f"/api/finance/invoices/{invoice['id']}/send", cookies=admin_cookies)
    done = _post(app_client, admin_cookies, [_row(stripe_id="ch_1", fee="3", invoice_number="INV-S1")], commit=True)
    assert done["rows_created"] == 1, done["rows"]
    url = f"/api/finance/invoices/{invoice['id']}"
    assert app_client.get(url, cookies=admin_cookies).json()["status"] == "paid"
    assert _balance(setup["stripe"]) == 97.0

    part = _post(app_client, admin_cookies, [_row(type="refund", amount="10", stripe_id="ch_1", payment_date="2025-03-15")])
    assert "part_refund_invoice" in _codes(part)[0]
    full = _post(app_client, admin_cookies, [_row(type="refund", amount="100", stripe_id="ch_1", payment_date="2025-03-15")], commit=True)
    assert full["rows_created"] == 1, full["rows"]
    assert app_client.get(url, cookies=admin_cookies).json()["status"] == "sent"
    assert _balance(setup["stripe"]) == -3.0  # Stripe kept the fee


def test_rows_that_cannot_be_recorded_say_why(app_client, admin_cookies, setup):
    rows = [
        _row(type="adjustment", stripe_id="x_1"),
        _row(type="refund", stripe_id="ch_none"),
        _row(stripe_id="ch_2", product="NOPE"),
        _row(stripe_id="ch_3", salesperson="Nobody"),
        _row(stripe_id="ch_4", payment_date="2025-03-10 14:05:00"),
        _row(stripe_id="ch_4"),
    ]
    report = _post(app_client, admin_cookies, rows)
    codes = _codes(report)
    assert "type_unknown" in codes[0] and "refund_payment_unknown" in codes[1] and "product_unknown" in codes[2]
    assert "salesperson_unknown" in codes[3] and "will_post_ledger" in codes[4] and "duplicate_in_manifest" in codes[5]
    assert "product_missing" in _codes(_post(app_client, admin_cookies, [_row(stripe_id="ch_9")], default_product=""))[0]


def test_a_payment_whose_ledger_row_is_gone_can_be_imported_again(app_client, admin_cookies, setup):
    from finance.models import StripeRowDB

    rows = [_row(stripe_id="ch_1")]
    _post(app_client, admin_cookies, rows, commit=True)
    with _db() as db:  # what deleting the ledger row leaves behind
        db.query(StripeRowDB).one().ledger_transaction_id = None
        db.commit()
    again = _post(app_client, admin_cookies, rows, commit=True, default_product="CLOUD")
    assert "duplicate_existing" not in _codes(again)[0]


def test_the_stripe_account_takes_the_balance_stripe_reports(app_client, admin_cookies, setup):
    _post(app_client, admin_cookies, [_row(stripe_id="ch_1", fee="3")], commit=True)
    url = f"/api/finance/accounts/{setup['stripe']}/checkpoints"
    made = app_client.post(url, json={"date": "2025-03-31", "balance": 100}, cookies=admin_cookies)
    assert made.status_code == 201, made.text
    assert made.json()["unrecorded_difference"] == 3.0
    accounts = app_client.get("/api/finance/accounts", cookies=admin_cookies).json()
    stripe = next(a for a in accounts if a["id"] == setup["stripe"])
    bank = next(a for a in accounts if a["id"] == setup["bank"])
    assert stripe["checkpoint_enabled"] and stripe["latest_checkpoint"]["unrecorded_difference"] == 3.0
    assert not bank["checkpoint_enabled"] and bank["latest_checkpoint"] is None


def test_revenue_with_no_product_is_listed_until_it_is_fixed(app_client, admin_cookies, setup):
    done = _post(app_client, admin_cookies, [_row(stripe_id="ch_1")], commit=True)
    tx_id = done["rows"][0]["created_id"]
    from finance.models import LedgerTransactionDB

    with _db() as db:
        db.get(LedgerTransactionDB, tx_id).product_id = None
        db.commit()

    def items():
        report = app_client.get("/api/finance/reports/revenue-breakdown", cookies=admin_cookies).json()
        return [(i["kind"], i["id"], i["amount"]) for i in report["untagged_items"]]

    assert items() == [("transaction", tx_id, 100.0)]
    app_client.post(f"/api/finance/revenue-receipts/{tx_id}/reverse", json={"reason": "x"}, cookies=admin_cookies)
    assert items() == []  # given back: nothing to tag
