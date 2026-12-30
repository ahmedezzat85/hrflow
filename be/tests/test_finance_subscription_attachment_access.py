"""
be/tests/test_finance_subscription_attachment_access.py
GET /api/finance/attachments/{id}/download needs only finance.subscription.read, so it must serve subscription
charge files and nothing else: the same table holds cheque, bill, invoice and statement documents.
"""
from bill_test_helpers import create_draft, make_account, make_user, make_vendor
from db import get_db_context
from finance.models import FinanceAttachmentDB
from test_finance_cheque_attachments import _file, _issue
from test_finance_subscriptions_v2 import S, _charges, _sub

DOWNLOAD = "/api/finance/attachments/{}/download"


def _subscription_proof(client, cookies):
    sub = _sub(client, cookies)
    client.get(S, cookies=cookies)
    charge = _charges(client, cookies, subscription_id=sub["id"])[0]
    up = client.post(
        f"{S}/charges/{charge['id']}/proof-file",
        files={"file": ("receipt.pdf", b"%PDF-1.4 proof", "application/pdf")},
        cookies=cookies,
    )
    assert up.status_code == 200, up.text
    return up.json()["attachments"][0]["id"]


def _cheque_scan(client, cookies):
    account = make_account(client, cookies, name="Access Acct", number="ACCESS0001")
    cheque = _issue(client, cookies, account, "A-001")
    up = client.post(f"/api/finance/cheques/{cheque['id']}/attachments", files=[_file()], cookies=cookies)
    assert up.status_code == 201, up.text
    return up.json()[0]["id"]


def _bill_scan(client, cookies):
    bill = create_draft(client, cookies, make_vendor(client, cookies, "Access Vendor"), "ACCESS-BILL-1")
    up = client.post(
        f"/api/finance/bills/{bill['id']}/attachment",
        files={"file": ("bill.pdf", b"%PDF-1.4 bill", "application/pdf")},
        cookies=cookies,
    )
    assert up.status_code == 200, up.text
    with get_db_context() as db:
        return db.query(FinanceAttachmentDB.id).filter(FinanceAttachmentDB.bill_id == bill["id"]).scalar()


def test_subscription_read_reaches_subscription_files_only(app_client, admin_cookies, employee_cookies):
    proof = _subscription_proof(app_client, admin_cookies)
    others = [_cheque_scan(app_client, admin_cookies), _bill_scan(app_client, admin_cookies)]
    reader = make_user("sub-reader@hrflow.test", ["finance.subscription.read"])

    allowed = app_client.get(DOWNLOAD.format(proof), cookies=reader)
    assert allowed.status_code == 200 and allowed.content == b"%PDF-1.4 proof"
    assert app_client.get(DOWNLOAD.format(proof), cookies=employee_cookies).status_code == 403

    for att_id in others:
        # same answer as an id that does not exist, so ids cannot be probed
        assert app_client.get(DOWNLOAD.format(att_id), cookies=reader).status_code == 404
        assert app_client.get(DOWNLOAD.format(att_id), cookies=admin_cookies).status_code == 404
