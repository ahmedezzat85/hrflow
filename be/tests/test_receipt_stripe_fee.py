"""
be/tests/test_receipt_stripe_fee.py
BIL-3c: a receipt says whether it was paid by bank transfer or Stripe link. The Stripe fee is a separate bank-fee
money-out on the same account, posted and reversed with the receipt, while the invoice is settled by the full amount.
"""
from db import get_db_context
from finance.accountant_sheet import labels
from finance.accountant_sheet.rows import build_sheet_data
from finance.models import (
    BankStatementImportDB, FinanceBankAccountDB, LedgerTransactionDB, PaymentDB, TransactionCategoryDB,
)
from invoice_test_helpers import BASE, account_balance, create_invoice, get_invoice, make_account, make_customer, receipt

DATE = "2025-03-10"


def _setup(client, cookies, amount=1000.0, account_type="bank", balance=500.0):
    acc = make_account(client, cookies, balance=balance, account_type=account_type)
    inv = create_invoice(client, cookies, make_customer(client, cookies), amount=amount,
                         issue_date="2025-03-01", due_date="2025-03-31", send=True)
    return acc, inv


def _stripe(client, cookies, inv, acc, amount=1000.0, fee=29.3, date=DATE, **extra):
    return receipt(client, cookies, inv["id"], acc, amount, date=date, paid_by="stripe_link", stripe_fee=fee, **extra)


def _ledger(account_id):
    with get_db_context() as db:
        rows = (db.query(LedgerTransactionDB, TransactionCategoryDB.name)
                .outerjoin(TransactionCategoryDB, LedgerTransactionDB.category_id == TransactionCategoryDB.id)
                .filter(LedgerTransactionDB.account_id == account_id).order_by(LedgerTransactionDB.id).all())
        return [dict(id=r.id, date=r.date, amount=r.amount, direction=r.direction, source=r.source,
                     entry_type=r.entry_type, category=name, invoice=r.linked_invoice_id,
                     customer=r.customer_id, running=r.running_balance) for r, name in rows]


def _payments(invoice_id):
    with get_db_context() as db:
        return db.query(PaymentDB).filter(PaymentDB.related_invoice_id == invoice_id).count()


def _close_month(account_id, month):
    with get_db_context() as db:
        db.add(BankStatementImportDB(account_id=account_id, period_month=month, status="closed", file_type="csv",
                                     uploaded_file_ref="x"))


def _reverse(client, cookies, invoice_id, payment_id, **params):
    params.setdefault("reason", "entered wrongly")
    return client.post(f"{BASE}/{invoice_id}/payments/{payment_id}/reverse", params=params, cookies=cookies)


def test_stripe_receipt_settles_in_full_and_the_account_holds_what_arrived(app_client, admin_cookies):
    acc, inv = _setup(app_client, admin_cookies)
    resp = _stripe(app_client, admin_cookies, inv, acc)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert (body["paid_by"], body["stripe_fee"], body["amount"]) == ("stripe_link", 29.3, 1000.0)

    after = get_invoice(app_client, admin_cookies, inv["id"])
    assert (after["status"], after["balance"], after["amount_paid"]) == ("paid", 0.0, 1000.0)
    assert account_balance(app_client, admin_cookies, acc) == 1470.7

    money_in, fee = _ledger(acc)
    assert (money_in["direction"], money_in["amount"], money_in["invoice"]) == ("in", 1000.0, inv["id"])
    assert (fee["direction"], fee["amount"], fee["date"]) == ("out", 29.3, DATE)
    assert (fee["source"], fee["entry_type"], fee["category"]) == ("fee", "bank_fee", "Bank Fees")
    assert fee["invoice"] is None and fee["customer"] is None
    assert fee["running"] == 1470.7

    listed = app_client.get(f"{BASE}/{inv['id']}/payments", cookies=admin_cookies).json()
    assert [(p["paid_by"], p["stripe_fee"]) for p in listed] == [("stripe_link", 29.3)]
    # the fee row belongs to the receipt: it cannot be removed on its own
    assert app_client.delete(f"/api/finance/transactions/{fee['id']}", cookies=admin_cookies).status_code >= 400
    assert len(_ledger(acc)) == 2


def test_reversing_the_receipt_reverses_the_fee(app_client, admin_cookies):
    acc, inv = _setup(app_client, admin_cookies)
    pid = _stripe(app_client, admin_cookies, inv, acc).json()["id"]
    resp = _reverse(app_client, admin_cookies, inv["id"], pid, reversal_date="2025-03-12")
    assert resp.status_code == 200, resp.text

    assert account_balance(app_client, admin_cookies, acc) == 500.0
    assert get_invoice(app_client, admin_cookies, inv["id"])["balance"] == 1000.0
    rows = _ledger(acc)
    assert [(r["source"], r["direction"], r["amount"]) for r in rows] == [
        ("invoice_payment", "in", 1000.0), ("fee", "out", 29.3),
        ("payment_reversal", "out", 1000.0), ("fee_reversal", "in", 29.3)]
    assert rows[3]["date"] == "2025-03-12" and rows[3]["category"] == "Bank Fees"

    again = _reverse(app_client, admin_cookies, inv["id"], pid)
    assert again.status_code == 400
    assert len(_ledger(acc)) == 4


def test_no_fee_row_without_a_fee(app_client, admin_cookies):
    acc, inv = _setup(app_client, admin_cookies)
    first = receipt(app_client, admin_cookies, inv["id"], acc, 400.0, date=DATE, paid_by="bank_transfer", stripe_fee=0)
    assert first.status_code == 201, first.text
    assert (first.json()["paid_by"], first.json()["stripe_fee"]) == ("bank_transfer", None)
    second = receipt(app_client, admin_cookies, inv["id"], acc, 100.0, date=DATE, paid_by="stripe_link")
    assert second.status_code == 201, second.text
    plain = receipt(app_client, admin_cookies, inv["id"], acc, 100.0, date=DATE)   # an older client: nothing recorded
    assert plain.status_code == 201 and plain.json()["paid_by"] is None
    assert [r["source"] for r in _ledger(acc)] == ["invoice_payment"] * 3
    assert account_balance(app_client, admin_cookies, acc) == 1100.0


def test_refusals_write_nothing(app_client, admin_cookies):
    acc, inv = _setup(app_client, admin_cookies)
    cash_acc = make_account(app_client, admin_cookies, balance=0.0, account_type="cash")
    cases = [
        (dict(paid_by="bank_transfer", stripe_fee=10), acc, "fee_needs_stripe_link"),
        (dict(stripe_fee=10), acc, "fee_needs_stripe_link"),
        (dict(paid_by="stripe_link", stripe_fee=1000.01), acc, "fee_too_large"),
        (dict(paid_by="stripe_link", stripe_fee=1000), acc, "fee_too_large"),
        (dict(paid_by="paypal"), acc, "paid_by_invalid"),
        (dict(paid_by="stripe_link", stripe_fee=5, method="cash"), cash_acc, "paid_by_not_allowed"),
    ]
    for extra, account, code in cases:
        resp = receipt(app_client, admin_cookies, inv["id"], account, 1000.0, date=DATE, **extra)
        assert resp.status_code == 400 and resp.json()["detail"]["code"] == code, (extra, resp.text)
    negative = receipt(app_client, admin_cookies, inv["id"], acc, 1000.0, date=DATE, paid_by="stripe_link", stripe_fee=-1)
    assert negative.status_code == 422
    assert _payments(inv["id"]) == 0 and _ledger(acc) == [] and _ledger(cash_acc) == []
    assert account_balance(app_client, admin_cookies, acc) == 500.0


def test_closed_month_refuses_the_receipt_and_its_fee(app_client, admin_cookies):
    acc, inv = _setup(app_client, admin_cookies)
    _close_month(acc, DATE[:7])
    resp = _stripe(app_client, admin_cookies, inv, acc)
    assert resp.status_code == 400 and "closed" in resp.text
    assert _payments(inv["id"]) == 0 and _ledger(acc) == []
    assert get_invoice(app_client, admin_cookies, inv["id"])["status"] == "sent"
    assert account_balance(app_client, admin_cookies, acc) == 500.0


def test_closed_month_refuses_the_reversal_of_both(app_client, admin_cookies):
    acc, inv = _setup(app_client, admin_cookies)
    pid = _stripe(app_client, admin_cookies, inv, acc).json()["id"]
    _close_month(acc, "2025-04")
    resp = _reverse(app_client, admin_cookies, inv["id"], pid, reversal_date="2025-04-02")
    assert resp.status_code == 409 and resp.json()["detail"]["code"] == "period_closed"
    assert len(_ledger(acc)) == 2
    assert account_balance(app_client, admin_cookies, acc) == 1470.7


def test_a_repeated_request_posts_one_fee(app_client, admin_cookies):
    acc, inv = _setup(app_client, admin_cookies)
    payload = {"direction": "incoming", "amount": 1000.0, "currency": "USD", "payment_date": DATE,
               "bank_account_id": acc, "method": "bank_transfer", "paid_by": "stripe_link", "stripe_fee": 29.3}
    for _ in range(2):
        resp = app_client.post(f"{BASE}/{inv['id']}/payments", json=payload, cookies=admin_cookies,
                               headers={"Idempotency-Key": "bil3c-once"})
        assert resp.status_code in (200, 201), resp.text
    assert len(_ledger(acc)) == 2 and account_balance(app_client, admin_cookies, acc) == 1470.7


def _profit_and_loss(client, cookies):
    resp = client.get("/api/finance/reports/profit-and-loss",
                      params={"basis": "cash", "currency": "USD", "date_from": "2025-03-01", "date_to": "2025-03-31"},
                      cookies=cookies)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_reports_show_the_fee_once_as_a_bank_fee(app_client, admin_cookies):
    acc, inv = _setup(app_client, admin_cookies)
    pid = _stripe(app_client, admin_cookies, inv, acc).json()["id"]

    report = _profit_and_loss(app_client, admin_cookies)
    assert (report["total_revenue"], report["total_expenses"]) == (1000.0, 29.3)
    assert [(i["category_name"], i["amount"]) for i in report["expense_items"]] == [("Bank Fees", 29.3)]

    spend = app_client.get("/api/finance/reports/category-summary",
                           params={"date_from": "2025-03-01", "date_to": "2025-03-31", "currency": "USD"},
                           cookies=admin_cookies).json()
    assert [(c["category_name"], c["total_amount"], c["transaction_count"]) for c in spend["categories"]] == [
        ("Bank Fees", 29.3, 1)]

    assert _reverse(app_client, admin_cookies, inv["id"], pid, reversal_date="2025-03-12").status_code == 200
    report = _profit_and_loss(app_client, admin_cookies)
    assert (report["total_revenue"], report["total_expenses"], report["net_income"]) == (0.0, 0.0, 0.0)


def _sheet_lines(account_id):
    with get_db_context() as db:
        year = build_sheet_data(db, 2025)
        assert db.query(FinanceBankAccountDB).filter(FinanceBankAccountDB.id == account_id).count() == 1
    return year.lines


def _fee_lines(lines):
    return [ln for ln in lines if labels.BANK_FEES in ln.description]


def test_accountant_sheet_shows_the_fee_once_as_a_bank_fee(app_client, admin_cookies):
    acc, inv = _setup(app_client, admin_cookies)
    assert _stripe(app_client, admin_cookies, inv, acc).status_code == 201
    lines = _sheet_lines(acc)
    fees = _fee_lines(lines)
    assert len(fees) == 1 and len(lines) == 2
    assert (fees[0].category, fees[0].tax, fees[0].usd_out) == (labels.BANK_FEES, labels.TAXABLE, 29.3)
    assert [ln.usd_in for ln in lines if ln.usd_in] == [1000.0]


def test_accountant_sheet_drops_a_corrected_fee_and_keeps_an_equal_one(app_client, admin_cookies):
    acc, inv = _setup(app_client, admin_cookies, amount=2000.0)
    wrong = _stripe(app_client, admin_cookies, inv, acc).json()["id"]
    assert _stripe(app_client, admin_cookies, inv, acc, date="2025-03-11").status_code == 201   # an equal receipt
    assert _reverse(app_client, admin_cookies, inv["id"], wrong, reversal_date="2025-03-12").status_code == 200
    lines = _sheet_lines(acc)
    assert [(ln.date, ln.usd_out) for ln in _fee_lines(lines)] == [("2025-03-11", 29.3)]
    assert [(ln.date, ln.usd_in) for ln in lines if ln.usd_in] == [("2025-03-11", 1000.0)]


def test_accountant_sheet_keeps_both_sides_of_a_refund(app_client, admin_cookies):
    acc, inv = _setup(app_client, admin_cookies)
    pid = _stripe(app_client, admin_cookies, inv, acc).json()["id"]
    assert _reverse(app_client, admin_cookies, inv["id"], pid, reversal_date="2025-03-12", kind="refund").status_code == 200
    fees = _fee_lines(_sheet_lines(acc))
    assert [(ln.date, ln.usd_in, ln.usd_out) for ln in fees] == [(DATE, 0.0, 29.3), ("2025-03-12", 29.3, 0.0)]
    assert fees[1].category == "" and fees[1].description.startswith("رد ")


def test_accountant_sheet_pairs_each_reversal_with_its_own_equal_receipt(app_client, admin_cookies):
    acc, inv = _setup(app_client, admin_cookies, amount=2000.0)
    first = _stripe(app_client, admin_cookies, inv, acc).json()["id"]
    second = _stripe(app_client, admin_cookies, inv, acc, date="2025-04-11").json()["id"]
    # the older one is refunded, then the newer one corrected: matching by figures dropped the refund's receipt
    assert _reverse(app_client, admin_cookies, inv["id"], first, reversal_date="2025-05-12", kind="refund").status_code == 200
    assert _reverse(app_client, admin_cookies, inv["id"], second, reversal_date="2025-05-13").status_code == 200
    lines = _sheet_lines(acc)
    assert [(ln.date, ln.usd_in, ln.usd_out) for ln in lines] == [
        (DATE, 1000.0, 0.0), (DATE, 0.0, 29.3), ("2025-05-12", 0.0, 1000.0), ("2025-05-12", 29.3, 0.0)]


def test_accountant_sheet_still_matches_a_reversal_that_names_no_receipt(app_client, admin_cookies):
    acc, inv = _setup(app_client, admin_cookies)
    pid = receipt(app_client, admin_cookies, inv["id"], acc, 1000.0, date=DATE).json()["id"]
    assert _reverse(app_client, admin_cookies, inv["id"], pid, reversal_date="2025-03-12").status_code == 200
    with get_db_context() as db:
        db.query(LedgerTransactionDB).filter(LedgerTransactionDB.source == "payment_reversal").update(
            {"description": "made-up old reversal"})
    assert _sheet_lines(acc) == []
