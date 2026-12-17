"""
be/tests/test_statutory_payment_proof.py
Proof of payment (bank advice or portal receipt) of a statutory remittance: upload, replace, view, validation, permissions.
"""
import io

from db import get_db_context
from finance.models import FinanceAttachmentDB, FinanceBankAccountDB

BASE = "/api/finance/statutory-obligations"


def _bank_id() -> int:
    with get_db_context() as db:
        acc = FinanceBankAccountDB(
            account_name="Proof Test Bank", account_number="PROOF-1", currency="EGP", opening_balance=100000.0,
            current_balance=100000.0, account_type="bank", is_active=True,
        )
        db.add(acc)
        db.commit()
        return acc.id


def _paid_payment(client, cookies):
    obl = client.post(BASE, json={"obligation_type": "income_tax", "period": "2026-10", "amount_accrued": 500.0, "currency": "EGP"}, cookies=cookies).json()
    res = client.post(f"{BASE}/{obl['id']}/settle", json={"amount": 500.0, "payment_date": "2026-11-12", "bank_account_id": _bank_id()}, cookies=cookies)
    assert res.status_code == 200
    return obl["id"], res.json()["payments"][-1]["payment_id"]


def _file(name="receipt.pdf", data=b"%PDF-1.4 proof"):
    return {"file": (name, io.BytesIO(data), "application/pdf")}


def test_remittance_has_no_proof_until_attached(app_client, admin_cookies):
    obl_id, pay_id = _paid_payment(app_client, admin_cookies)
    obl = app_client.get(f"{BASE}/{obl_id}", cookies=admin_cookies).json()
    assert obl["payments"][0]["payment_id"] == pay_id and obl["payments"][0]["proof"] is None
    assert app_client.get(f"{BASE}/payments/{pay_id}/proof", cookies=admin_cookies).status_code == 404


def test_upload_view_and_replace_proof(app_client, admin_cookies):
    obl_id, pay_id = _paid_payment(app_client, admin_cookies)
    up = app_client.post(f"{BASE}/payments/{pay_id}/proof", files=_file(), cookies=admin_cookies)
    assert up.status_code == 200
    assert up.json()["payments"][0]["proof"]["file_name"] == "receipt.pdf"
    got = app_client.get(f"{BASE}/payments/{pay_id}/proof", cookies=admin_cookies)
    assert got.status_code == 200 and got.content == b"%PDF-1.4 proof"

    again = app_client.post(f"{BASE}/payments/{pay_id}/proof", files=_file("advice.pdf", b"%PDF-1.4 new"), cookies=admin_cookies)
    assert again.status_code == 200 and again.json()["payments"][0]["proof"]["file_name"] == "advice.pdf"
    assert app_client.get(f"{BASE}/payments/{pay_id}/proof", cookies=admin_cookies).content == b"%PDF-1.4 new"
    with get_db_context() as db:
        assert db.query(FinanceAttachmentDB).filter(FinanceAttachmentDB.payment_id == pay_id).count() == 1


def test_rejects_wrong_type_and_empty_file(app_client, admin_cookies):
    _, pay_id = _paid_payment(app_client, admin_cookies)
    bad = app_client.post(f"{BASE}/payments/{pay_id}/proof", files=_file("macro.exe", b"MZ"), cookies=admin_cookies)
    assert bad.status_code == 400
    empty = app_client.post(f"{BASE}/payments/{pay_id}/proof", files=_file("a.pdf", b""), cookies=admin_cookies)
    assert empty.status_code == 400


def test_unknown_payment_is_404(app_client, admin_cookies):
    assert app_client.post(f"{BASE}/payments/999999/proof", files=_file(), cookies=admin_cookies).status_code == 404


def test_employee_cannot_upload_or_read_proof(app_client, admin_cookies, employee_cookies):
    _, pay_id = _paid_payment(app_client, admin_cookies)
    app_client.post(f"{BASE}/payments/{pay_id}/proof", files=_file(), cookies=admin_cookies)
    assert app_client.post(f"{BASE}/payments/{pay_id}/proof", files=_file(), cookies=employee_cookies).status_code in (401, 403)
    assert app_client.get(f"{BASE}/payments/{pay_id}/proof", cookies=employee_cookies).status_code in (401, 403)
