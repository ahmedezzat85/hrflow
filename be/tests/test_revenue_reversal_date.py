"""
be/tests/test_revenue_reversal_date.py
A revenue receipt reversal carries its own date (with the invoice-refund rules) and can happen only once, even when
two requests race (follow-ups to audit 2026-11, M-12).
"""
import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy.exc import IntegrityError

from finance.models import LedgerTransactionDB


def _receipt(client, cookies, date="2026-10-06"):
    acc = client.post("/api/finance/accounts", json={
        "account_name": f"RevDate {uuid.uuid4().hex[:6]}", "bank_name": "HSBC Egypt",
        "account_number": f"RD-{uuid.uuid4().hex[:10]}", "currency": "USD", "opening_balance": 1000.0,
        "account_type": "bank"}, cookies=cookies).json()["id"]
    src = client.post("/api/finance/revenue-sources", json={"name": "Consulting", "code": f"C-{uuid.uuid4().hex[:6]}"},
                      cookies=cookies).json()["id"]
    rec = client.post("/api/finance/revenue-receipts", json={"account_id": acc, "date": date, "amount": 300.0,
                                                              "currency": "USD", "revenue_source_id": src}, cookies=cookies)
    assert rec.status_code == 201, rec.text
    return rec.json()


def _reverse(client, cookies, rid, **body):
    return client.post(f"/api/finance/revenue-receipts/{rid}/reverse", json={"reason": "Charged twice", **body}, cookies=cookies)


def _row(rid):
    from db import get_db_context
    with get_db_context() as db:
        return db.get(LedgerTransactionDB, rid).date


def test_the_reversal_carries_the_chosen_date(app_client, admin_cookies):
    rec = _receipt(app_client, admin_cookies)
    res = _reverse(app_client, admin_cookies, rec["id"], reversal_date="2026-10-20")
    assert res.status_code == 201, res.text
    assert _row(res.json()["id"]) == "2026-10-20"


def test_without_a_date_the_reversal_is_dated_today(app_client, admin_cookies):
    rec = _receipt(app_client, admin_cookies)
    res = _reverse(app_client, admin_cookies, rec["id"])
    assert _row(res.json()["id"]) == datetime.utcnow().strftime("%Y-%m-%d")


@pytest.mark.parametrize("bad, message", [
    ("2026-10-01", "before the receipt date"),
    ((datetime.utcnow() + timedelta(days=2)).strftime("%Y-%m-%d"), "cannot be in the future"),
    ("20/10/2026", "YYYY-MM-DD"),
    ("2026-02-30", "YYYY-MM-DD"),
])
def test_an_impossible_date_is_refused_and_nothing_is_posted(app_client, admin_cookies, bad, message):
    rec = _receipt(app_client, admin_cookies)
    res = _reverse(app_client, admin_cookies, rec["id"], reversal_date=bad)
    assert res.status_code == 400 and message in res.json()["detail"]
    ok = _reverse(app_client, admin_cookies, rec["id"])  # the receipt is still reversible
    assert ok.status_code == 201


def test_the_database_refuses_a_second_reversal_row(app_client, admin_cookies):
    rec = _receipt(app_client, admin_cookies)
    first = _reverse(app_client, admin_cookies, rec["id"])
    assert first.status_code == 201
    from db import get_db_context
    with get_db_context() as db:
        orig = db.get(LedgerTransactionDB, first.json()["id"])
        db.add(LedgerTransactionDB(account_id=orig.account_id, date=orig.date, amount=orig.amount, direction="out",
                                   currency=orig.currency, reference=orig.reference, source=orig.source,
                                   description="a racing second reversal"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_a_racing_second_reversal_gets_a_clear_refusal(app_client, admin_cookies, monkeypatch):
    """Two requests both pass the "already reversed?" check; the second insert hits the unique index and the
    caller gets the same answer as a normal repeat."""
    rec = _receipt(app_client, admin_cookies)
    assert _reverse(app_client, admin_cookies, rec["id"]).status_code == 201

    from sqlalchemy.orm import Query
    real_first = Query.first

    def first_blind_to_reversals(self):
        result = real_first(self)
        if isinstance(result, LedgerTransactionDB) and result.source == "revenue_receipt_reversal":
            return None  # as if the other request had not committed yet
        return result

    monkeypatch.setattr(Query, "first", first_blind_to_reversals)
    again = _reverse(app_client, admin_cookies, rec["id"])
    assert again.status_code == 400 and "already been reversed" in again.json()["detail"]
