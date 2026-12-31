"""
be/tests/test_finance_invoice_files.py
Files attached to a sales invoice by hand: add, list, download and remove, on a draft or an issued invoice,
never on a voided one.
"""
from bill_test_helpers import make_user
from invoice_test_helpers import BASE, create_invoice, make_customer

PDF = b"%PDF-1.4\n% invoice\n%%EOF"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 16


def _upload(client, cookies, invoice_id, *files):
    return client.post(f"{BASE}/{invoice_id}/attachments", files=[("files", f) for f in files], cookies=cookies)


def _invoice(client, cookies, **kw):
    return create_invoice(client, cookies, make_customer(client, cookies), **kw)


def test_add_download_and_remove_on_an_issued_invoice(app_client, admin_cookies):
    inv = _invoice(app_client, admin_cookies, send=True)
    resp = _upload(app_client, admin_cookies, inv["id"], ("our.pdf", PDF, "application/pdf"), ("po.pdf", PDF + b"2", "text/html"))
    assert resp.status_code == 201, resp.text
    first, second = resp.json()
    assert [first["file_name"], second["file_name"]] == ["our.pdf", "po.pdf"]
    assert second["mime_type"] == "application/pdf"  # from the content, not from what the client said
    assert app_client.get(f"{BASE}/{inv['id']}", cookies=admin_cookies).json()["attachment_count"] == 2

    # two files of one invoice keep separate content
    url = f"{BASE}/{inv['id']}/attachments"
    assert app_client.get(f"{url}/{first['id']}/download", cookies=admin_cookies).content == PDF
    assert app_client.get(f"{url}/{second['id']}/download", cookies=admin_cookies).content == PDF + b"2"

    assert app_client.delete(f"{url}/{first['id']}", cookies=admin_cookies).status_code == 204
    assert [a["id"] for a in app_client.get(url, cookies=admin_cookies).json()] == [second["id"]]
    assert app_client.get(f"{url}/{second['id']}/download", cookies=admin_cookies).content == PDF + b"2"

    activity = app_client.get(f"/api/finance/activity/invoice/{inv['id']}", cookies=admin_cookies).json()
    assert [a["file_name"] for a in activity["attachments"]] == ["po.pdf"]
    texts = " | ".join(e["plain_text"] for e in activity["timeline"])
    assert "File attached" in texts and "File removed" in texts


def test_a_bad_file_stores_nothing(app_client, admin_cookies):
    inv = _invoice(app_client, admin_cookies)
    for bad in (("page.pdf", b"<html></html>", "application/pdf"), ("empty.pdf", b"", "application/pdf")):
        assert _upload(app_client, admin_cookies, inv["id"], ("ok.png", PNG, "image/png"), bad).status_code == 400
    too_big = ("big.pdf", PDF + b"0" * (15 * 1024 * 1024), "application/pdf")
    assert _upload(app_client, admin_cookies, inv["id"], too_big).status_code == 413
    assert app_client.get(f"{BASE}/{inv['id']}/attachments", cookies=admin_cookies).json() == []


def test_voided_invoice_keeps_its_files_but_refuses_changes(app_client, admin_cookies):
    inv = _invoice(app_client, admin_cookies, send=True)
    att = _upload(app_client, admin_cookies, inv["id"], ("a.pdf", PDF, "application/pdf")).json()[0]
    assert app_client.delete(f"{BASE}/{inv['id']}", cookies=admin_cookies).status_code == 200
    url = f"{BASE}/{inv['id']}/attachments"
    assert _upload(app_client, admin_cookies, inv["id"], ("b.pdf", PDF, "application/pdf")).status_code == 409
    assert app_client.delete(f"{url}/{att['id']}", cookies=admin_cookies).status_code == 409
    assert app_client.get(f"{url}/{att['id']}/download", cookies=admin_cookies).status_code == 200


def test_adding_and_removing_need_the_write_permission(app_client, admin_cookies):
    inv = _invoice(app_client, admin_cookies)
    att = _upload(app_client, admin_cookies, inv["id"], ("a.pdf", PDF, "application/pdf")).json()[0]
    other = make_user("files-reader@hrflow.test", ["finance.invoice.read"])
    assert _upload(app_client, other, inv["id"], ("b.pdf", PDF, "application/pdf")).status_code == 403
    assert app_client.delete(f"{BASE}/{inv['id']}/attachments/{att['id']}", cookies=other).status_code == 403
