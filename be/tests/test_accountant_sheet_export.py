"""
be/tests/test_accountant_sheet_export.py
D-067: the yearly Arabic accountant sheet generated from the Local-book ledger. Synthetic data only.
"""
from io import BytesIO
from zipfile import ZipFile

from openpyxl import load_workbook

from bill_test_helpers import make_user
from db import get_db_context
from finance.accountant_sheet import labels
from finance.accountant_sheet.rows import build_sheet_data
from finance.accountant_sheet.workbook import TEMPLATE, build_workbook
from finance.models import (
    AccountTransferDB,
    BillDB,
    BillLineDB,
    CustomerDB,
    FinanceBankAccountDB,
    FinanceBookDB,
    FinanceChequeDB,
    FinanceExportAuditDB,
    LedgerTransactionDB,
    PaymentDB,
    PayrollRunDB,
    SalesInvoiceDB,
    StatutoryObligationDB,
    TransactionCategoryDB,
    VendorDB,
)

YEAR = 2025
URL = "/api/finance/reports/accountant-sheet"


def _add(db, obj):
    db.add(obj)
    db.flush()
    return obj


def _book(db, code):
    return db.query(FinanceBookDB).filter(FinanceBookDB.code == code).first() or _add(
        db, FinanceBookDB(code=code, name=code.title(), is_default=code == "local"))


def _category(db, name):
    return db.query(TransactionCategoryDB).filter(TransactionCategoryDB.name == name).first() or _add(
        db, TransactionCategoryDB(name=name))


def _account(db, name, bank, currency, kind="bank", opening=0.0, book="local"):
    return _add(db, FinanceBankAccountDB(account_name=name, bank_name=bank, account_number=name, currency=currency,
                                         account_type=kind, opening_balance=opening, book_id=_book(db, book).id))


def _tx(db, account, date, direction, amount, source, **extra):
    return _add(db, LedgerTransactionDB(account_id=account.id, date=date, direction=direction, amount=amount,
                                        currency=account.currency, source=source, **extra))


def _bill(db, account, category, number, date, amount, tax, voucher, line_text, vendor_name=None):
    vendor = _add(db, VendorDB(name=vendor_name or f"Vendor {number}"))
    bill = _add(db, BillDB(vendor_id=vendor.id, bill_number=number, category_id=_category(db, category).id,
                           issue_date=date, status="paid", currency="EGP", total=amount, tax_status=tax,
                           voucher_number=voucher))
    _add(db, BillLineDB(bill_id=bill.id, description=line_text, quantity=1, unit_price=amount, line_total=amount))
    _tx(db, account, date, "out", amount, "bill_payment", linked_bill_id=bill.id)


def _transfer(db, source, target, date, out_amount, in_amount, **extra):
    transfer = _add(db, AccountTransferDB(from_account_id=source.id, to_account_id=target.id, date=date,
                                          from_amount=out_amount, from_currency=source.currency, to_amount=in_amount,
                                          to_currency=target.currency, **extra))
    for account, direction, amount in ((source, "out", out_amount), (target, "in", in_amount)):
        if account.book_id == _book(db, "local").id:
            _tx(db, account, date, direction, amount, "transfer", linked_transfer_id=transfer.id)


def _seed():
    with get_db_context() as db:
        arab = _account(db, "Main EGP", "Arab Bank", "EGP", opening=1000.0)
        nbk = _account(db, "NBK EGP", "NBK Egypt", "EGP")
        cash = _account(db, "Cash EGP", "Cash", "EGP", kind="cash")
        arab_usd = _account(db, "Main USD", "Arab Bank", "USD", opening=5000.0)
        cash_usd = _account(db, "Cash USD", "Cash", "USD", kind="cash", opening=2000.0)
        overseas = _account(db, "Overseas USD", "Chase", "USD", opening=9999.0, book="overseas")

        _bill(db, cash, "Kitchen Supplies", "B-1", "2025-01-05", 100.0, "taxable", "250001", "tea")
        _bill(db, arab, "Medical Insurance", "B-2", "2025-01-06", 40.0, "non_taxable", "250002", "claim: Some Person")
        _bill(db, cash, "Other", "B-3", "2025-01-07", 10.0, None, "250003", "=HYPERLINK(1)")

        obligation = _add(db, StatutoryObligationDB(obligation_type="social_insurance_employee", period="2024-12",
                                                    amount_accrued=70.0))
        row = _tx(db, cash, "2025-01-08", "out", 70.0, "statutory_remittance",
                  linked_statutory_obligation_id=obligation.id)
        _add(db, PaymentDB(direction="outgoing", related_statutory_obligation_id=obligation.id, amount=70.0,
                           currency="EGP", payment_date="2025-01-08", bank_account_id=cash.id,
                           ledger_transaction_id=row.id, voucher_number="250004"))

        _transfer(db, arab_usd, arab, "2025-01-09", 100.0, 5000.0)      # exchange
        _transfer(db, cash, nbk, "2025-01-10", 30.0, 30.0)              # cash deposit
        _transfer(db, overseas, arab_usd, "2025-01-11", 900.0, 900.0)   # money from the overseas book

        cheque = _add(db, FinanceChequeDB(cheque_number="127270", account_id=arab_usd.id, issue_date="2025-01-12",
                                          amount=200.0, currency="USD", payee="bearer", fiscal_year=YEAR,
                                          destination_cash_account_id=cash_usd.id))
        _tx(db, arab_usd, "2025-01-12", "out", 200.0, "cheque", linked_cheque_id=cheque.id,
            destination_cash_account_id=cash_usd.id, cheque_number="127270")
        _tx(db, cash_usd, "2025-01-12", "in", 200.0, "cheque", linked_cheque_id=cheque.id, cheque_number="127270")

        pay_row = _tx(db, cash_usd, "2025-02-02", "out", 300.0, "payroll", reference="PAYROLL-2025-01-INT",
                      description="Payroll for Some Person")
        _add(db, PayrollRunDB(period_label="2025-01", period_start="2025-01-01", period_end="2025-01-31",
                              status="paid", fx_rate_value=50.0, voucher_number="250005",
                              journal_transaction_id=pay_row.id))
        _tx(db, overseas, "2025-02-02", "out", 55.0, "payroll")         # external salaries: not Local

        customer = _add(db, CustomerDB(name="Client"))
        invoice = _add(db, SalesInvoiceDB(customer_id=customer.id, invoice_number="INV-7", issue_date="2025-03-01",
                                          due_date="2025-03-31"))
        _tx(db, arab, "2025-03-02", "in", 800.0, "invoice_payment", linked_invoice_id=invoice.id)
        _tx(db, arab, "2025-03-03", "in", 111.0, "invoice_payment", linked_invoice_id=invoice.id)
        _tx(db, arab, "2025-03-04", "out", 111.0, "payment_reversal", linked_invoice_id=invoice.id)

        sold = _tx(db, arab_usd, "2025-04-01", "in", 60.0, "invoice_payment", linked_invoice_id=invoice.id)
        _add(db, PaymentDB(direction="incoming", related_invoice_id=invoice.id, amount=60.0, currency="USD",
                           payment_date="2025-04-01", bank_account_id=arab_usd.id, ledger_transaction_id=sold.id,
                           is_reversed=True, reversal_kind="refund"))
        _tx(db, arab_usd, "2025-04-02", "out", 60.0, "payment_reversal", linked_invoice_id=invoice.id)

        _tx(db, nbk, "2025-03-05", "out", 5.0, "manual", entry_type="bank_fee",
            category_id=_category(db, "Bank Fees").id)

        # D-068: petty cash vendor, unmapped category, English wording, overseas money in
        _bill(db, cash, "Computers", "B-4", "2025-05-02", 9.0, "taxable", "250008", "Tools", vendor_name="Miscellaneous")
        _bill(db, cash, "Other", "B-6", "2025-05-04", 7.0, "taxable", "250010", "Server machine", vendor_name="Miscellaneous")
        _bill(db, cash, "Other", "B-7", "2025-05-04", 6.0, "taxable", "250011", "Ethernet cables", vendor_name="Miscellaneous")
        _bill(db, cash, "Brand New Category", "B-5", "2025-05-03", 8.0, "taxable", "250009", "AC chilled water supply",
              vendor_name="Alfuttaim")
        _transfer(db, overseas, arab_usd, "2025-05-10", 500.0, 500.0, exchange_reference="ABC-77")   # typed number
        _transfer(db, overseas, arab_usd, "2025-05-11", 600.0, 600.0)
        db.commit()


def test_rows_follow_the_money(app_client):
    _seed()
    with get_db_context() as db:
        data = build_sheet_data(db, YEAR)

    assert data.opening_egp == 1000.0
    assert data.opening_usd_bank == 5000.0           # the overseas account is not in the sheet
    assert data.usd_cash_month_end[0] == 2200.0      # opening + the cheque cashed in January
    assert data.usd_cash_month_end[1] == 1900.0      # less February salaries

    by_voucher = {ln.voucher: ln for ln in data.lines if ln.voucher and not ln.usd_out}
    kitchen = by_voucher["250001"]
    assert (kitchen.category, kitchen.tax, kitchen.egp_out) == ("بوفيه", labels.TAXABLE, {"cash": 100.0})
    assert not kitchen.pending

    medical = by_voucher["250002"]
    assert (medical.category, medical.tax, medical.egp_out) == (labels.MEDICAL, labels.NON_TAXABLE, {"arab": 40.0})

    unknown = by_voucher["250003"]           # category "Other" is petty cash by rule
    assert unknown.category == labels.FALLBACK_CATEGORY
    assert unknown.pending == ["description not translated", "no tax status"]   # English text, no key set

    remittance = by_voucher["250004"]
    assert (remittance.category, remittance.tax) == (labels.SOCIAL_INSURANCE, labels.TAXABLE)
    assert "ديسمبر 2024" in remittance.description

    on = lambda date: [ln for ln in data.lines if ln.date == date]
    (exchange,) = on("2025-01-09")
    assert (exchange.usd_out, exchange.egp_in, exchange.description) == (100.0, {"arab": 5000.0}, "($100.00 @ 50.00) تحويل")
    (deposit,) = on("2025-01-10")
    assert (deposit.egp_out, deposit.egp_in, deposit.egp_spend) == ({"cash": 30.0}, {"nbk": 30.0}, 0.0)
    (from_overseas,) = on("2025-01-11")
    assert (from_overseas.usd_in, from_overseas.description) == (
        900.0, "فاتورة رقم 25010001 (تحويل للحساب الدولاري البنك العربي)")
    (cashed,) = on("2025-01-12")
    assert cashed.usd_out == 200.0 and not cashed.egp_in and "127270" in cashed.description

    conversion, salaries = on("2025-02-02")
    assert conversion.egp_in == {"cash": 15000.0} and not conversion.usd_out
    assert (salaries.egp_out, salaries.category, salaries.tax, salaries.voucher) == (
        {"cash": 15000.0}, labels.SALARIES, labels.TAXABLE, "250005")

    (receipt,) = on("2025-03-02")
    assert receipt.egp_in == {"arab": 800.0} and "INV-7" in receipt.description
    assert not on("2025-03-03") and not on("2025-03-04")     # reversed receipt: both left out
    (fee,) = on("2025-03-05")
    assert (fee.category, fee.tax, fee.pending) == (labels.BANK_FEES, labels.TAXABLE, [])

    (kept,), (refund,) = on("2025-04-01"), on("2025-04-02")    # a real refund: both stay
    assert (kept.usd_in, refund.usd_out, refund.description) == (60.0, 60.0, "رد قيمة فاتورة رقم INV-7")

    assert not any("Some Person" in ln.description for ln in data.lines)


def test_workbook_layout_and_formulas(app_client):
    _seed()
    with get_db_context() as db:
        wb = load_workbook(BytesIO(build_workbook(build_sheet_data(db, YEAR))))
    ws = wb[labels.SHEET_TITLE]
    assert ws.sheet_view.rightToLeft
    # the look comes from the template: folded month rows, the accountant's header colour, both tax colour rules
    assert ws.row_dimensions[2].hidden and ws.row_dimensions[13].hidden
    assert ws["A18"].fill.fgColor.indexed == 13  # yellow
    assert ws["F21"].alignment.readingOrder == 2 and ws.auto_filter.ref.startswith("A19:K")
    assert sum(len(f.rules) for f in ws.conditional_formatting) == 2
    assert wb.sheetnames == [labels.SHEET_TITLE, "Review"]
    assert (ws["Q18"].value, ws["U18"].value, ws["T19"].value) == ("وارد", "منصرف", "الخزينة")
    assert (ws["C20"].value, ws["L20"].value) == (1000, 5000)
    assert ws["B21"].value == "=MAX(0,SUM(Q21:T21)-SUM(U21:X21))"
    assert ws["D21"].value == "=MAX(0,SUM(U21:X21)-SUM(Q21:T21))"
    assert ws["X21"].value == 100 and ws["J21"].value == 250001 and ws["P21"].value == labels.TAXABLE

    totals = [r for r in range(21, ws.max_row + 1) if ws.cell(r, 5).value in labels.MONTHS]
    assert [ws.cell(r, 5).value for r in totals] == labels.MONTHS
    assert ws["B2"].value == f"=D{totals[0]}"
    assert ws["D2"].value == f"=SUMIF($E$21:$E${totals[0] - 1},D$1,$D$21:$D${totals[0] - 1})"
    assert ws.cell(totals[0], 14).value == 2200

    texts = [c.value for row in ws.iter_rows() for c in row if isinstance(c.value, str)]
    assert not [t for t in texts if t.startswith("=HYPERLINK")]     # no formula injection from bill text
    review = [c.value for row in wb["Review"].iter_rows() for c in row if c.value]
    assert "description not translated, no tax status" in review


def test_template_holds_no_value():
    """The template is committed to the repository: it may carry styles only."""
    template = load_workbook(TEMPLATE)
    assert template.sheetnames == ["proto"] and not template.defined_names
    assert not [c.coordinate for row in template["proto"].iter_rows() for c in row if c.value is not None]
    with ZipFile(TEMPLATE) as archive:
        assert not [n for n in archive.namelist() if "sharedStrings" in n or "external" in n or "comment" in n]


def test_unknown_egp_account_is_refused(app_client, admin_cookies):
    with get_db_context() as db:
        _account(db, "Savings", "Other Bank", "EGP", opening=5.0)
        db.commit()
    resp = app_client.get(URL, params={"year": YEAR}, cookies=admin_cookies)
    assert resp.status_code == 422 and "Savings" in resp.text


def test_download_needs_report_and_payroll_read_and_is_audited(app_client, admin_cookies):
    _seed()
    for email, perms in (("reports@hrflow.test", ["finance.report.read"]),
                         ("payroll@hrflow.test", ["finance.payroll.read"])):
        resp = app_client.get(URL, params={"year": YEAR}, cookies=make_user(email, perms))
        assert resp.status_code == 403, email

    resp = app_client.get(URL, params={"year": YEAR}, cookies=admin_cookies)
    assert resp.status_code == 200, resp.text
    assert f'filename="accountant-sheet-{YEAR}.xlsx"' in resp.headers["content-disposition"]
    assert labels.SHEET_TITLE in load_workbook(BytesIO(resp.content)).sheetnames
    with get_db_context() as db:
        audit = db.query(FinanceExportAuditDB).filter(FinanceExportAuditDB.report_key == "accountant_sheet").one()
        assert audit.user_email == "admin@hrflow.test" and audit.row_count > 0


def _claude_replies(mapping, calls):
    class Reply:
        def raise_for_status(self):
            pass

        def json(self):
            import json
            return {"content": [{"type": "text", "text": json.dumps(mapping, ensure_ascii=False)}]}

    def post(url, headers=None, json=None, timeout=None):
        calls.append(json)
        return Reply()
    return post


def test_petty_cash_categories_and_translation(app_client):
    from finance.accountant_sheet.translation import Translator
    _seed()
    calls = []
    with get_db_context() as db:
        translator = Translator(db, "test-key", _claude_replies({"AC chilled water supply": "مياه تبريد التكييف", "=HYPERLINK(1)": "رابط", "Server machine": "جهاز سيرفر",
                                                                   "Ethernet cables": "كابلات إيثرنت"}, calls))
        data = build_sheet_data(db, YEAR, translator)
        db.commit()
    by_voucher = {ln.voucher: ln for ln in data.lines if ln.voucher}
    misc = by_voucher["250008"]                       # Miscellaneous vendor: petty cash, glossary wording, no vendor
    assert (misc.category, misc.description, misc.pending) == (labels.FALLBACK_CATEGORY, "أدوات", [])
    machine, cables = by_voucher["250010"], by_voucher["250011"]      # only machines and furniture are assets
    assert (machine.category, cables.category) == (labels.ASSET_CATEGORY, labels.FALLBACK_CATEGORY)
    unmapped = by_voucher["250009"]                   # unmapped category: still has one, and is listed
    assert unmapped.category == labels.FALLBACK_CATEGORY
    assert unmapped.description == "مياه تبريد التكييف - Alfuttaim"
    assert unmapped.pending == ["category 'Brand New Category' has no match, used نثريات"]
    assert len(calls) == 1 and "chilled" in calls[0]["messages"][0]["content"]
    assert "Alfuttaim" not in calls[0]["messages"][0]["content"] and calls[0]["model"].startswith("claude-")

    with get_db_context() as db:                      # stored: the next export asks nothing
        again = []
        data = build_sheet_data(db, YEAR, Translator(db, "test-key", _claude_replies({}, again)))
    assert again == [] and {ln.voucher: ln for ln in data.lines}["250009"].description.startswith("مياه")


def test_untranslated_wording_is_listed_not_lost(app_client):
    _seed()
    with get_db_context() as db:
        data = build_sheet_data(db, YEAR)             # no key: glossary only
    unmapped = {ln.voucher: ln for ln in data.lines if ln.voucher}["250009"]
    assert unmapped.description == "AC chilled water supply - Alfuttaim"
    assert "description not translated" in unmapped.pending
    assert any("could not be translated" in n and "no translation key" in n for n in data.notes)


def test_overseas_money_in_is_a_numbered_invoice_that_keeps_its_number(app_client):
    _seed()
    with get_db_context() as db:
        first = {ln.date: ln.description for ln in build_sheet_data(db, YEAR).lines}
        db.commit()
    assert first["2025-01-11"].startswith("فاتورة رقم 25010001 ")
    assert first["2025-05-10"].startswith("فاتورة رقم ABC-77 ")        # a typed reference is shown as it is
    assert first["2025-05-11"].startswith("فاتورة رقم 25010002 ")
    with get_db_context() as db:   # a transfer back-dated after the first export takes the next number
        arab_usd = db.query(FinanceBankAccountDB).filter(FinanceBankAccountDB.account_name == "Main USD").one()
        overseas = db.query(FinanceBankAccountDB).filter(FinanceBankAccountDB.account_name == "Overseas USD").one()
        _transfer(db, overseas, arab_usd, "2025-01-02", 50.0, 50.0)
        later = {ln.date: ln.description for ln in build_sheet_data(db, YEAR).lines}
    assert later["2025-01-11"].startswith("فاتورة رقم 25010001 ") and later["2025-01-02"].startswith("فاتورة رقم 25010003 ")


def test_pending_lines_are_not_coloured(app_client):
    _seed()
    with get_db_context() as db:
        data = build_sheet_data(db, YEAR)
    assert any(ln.pending for ln in data.lines)
    ws = load_workbook(BytesIO(build_workbook(data)))[labels.SHEET_TITLE]
    fills = {ws.cell(r, 5).fill.fgColor.rgb for r in range(21, ws.max_row + 1)}
    assert "00F4B183" not in fills and "FFF4B183" not in fills


def test_ledger_notes_are_never_sent_for_translation(app_client):
    from finance.accountant_sheet.translation import Translator
    _seed()
    with get_db_context() as db:
        cash = db.query(FinanceBankAccountDB).filter(FinanceBankAccountDB.account_name == "Cash EGP").one()
        _tx(db, cash, "2025-05-20", "out", 7.0, "manual", description="Medical insurance claim: Some Person",
            category_id=_category(db, "Medical Insurance").id)
        _tx(db, cash, "2025-05-21", "out", 6.0, "manual", description="Taxi for Another Person")
        db.commit()
        calls = []
        data = build_sheet_data(db, YEAR, Translator(db, "test-key", _claude_replies({}, calls)))
    sent = " ".join(c["messages"][0]["content"] for c in calls)
    assert "Person" not in sent
    assert not [ln for ln in data.lines if "Some Person" in ln.description]
    taxi = next(ln for ln in data.lines if ln.date == "2025-05-21")
    assert taxi.description == "Taxi for Another Person" and "description not translated" in taxi.pending


def test_unlabelled_internet_transport_and_medical_take_their_category_label(app_client):
    """D-070: a bill with no label of its own is filed by category; a label someone set still wins."""
    with get_db_context() as db:
        cash = _account(db, "Cash EGP", "Cash", "EGP", kind="cash", opening=1000.0)
        _bill(db, cash, "Internet", "B-I", "2025-06-02", 11.0, None, "250021", "Line", vendor_name="Vodafone")
        _bill(db, cash, "Transportation", "B-T", "2025-06-03", 12.0, None, "250022", "Taxi", vendor_name="Miscellaneous")
        _bill(db, cash, "Medical Insurance", "B-M", "2025-06-04", 13.0, None, "250023", "Cover")
        _bill(db, cash, "Internet", "B-K", "2025-06-05", 14.0, "non_taxable", "250024", "Line", vendor_name="Vodafone")
        _bill(db, cash, "Internet", "B-X", "2025-06-06", 15.0, None, "250025", "Router fee", vendor_name="Miscellaneous")
        data = build_sheet_data(db, YEAR)
    by_voucher = {ln.voucher: ln for ln in data.lines if ln.voucher}
    assert by_voucher["250021"].tax == labels.TAXABLE and "no tax status" not in by_voucher["250021"].pending
    assert by_voucher["250022"].tax == labels.NON_TAXABLE
    assert by_voucher["250023"].tax == labels.NON_TAXABLE
    assert by_voucher["250024"].tax == labels.NON_TAXABLE      # the bill's own label wins
    misc_internet = by_voucher["250025"]
    assert (misc_internet.category, misc_internet.tax) == ("انترنت", labels.TAXABLE)   # Miscellaneous internet stays انترنت


def test_unlabelled_robot_tips_and_assets_take_the_hand_sheet_label(app_client):
    """D-071: with no label on the bill, robot costs and tips are non-taxable and assets taxable; a label wins."""
    with get_db_context() as db:
        cash = _account(db, "Cash EGP", "Cash", "EGP", kind="cash", opening=1000.0)
        _bill(db, cash, "Robot", "B-R", "2025-06-02", 11.0, None, "250031", "Parts", vendor_name="Miscellaneous")
        _bill(db, cash, "Other", "B-E", "2025-06-03", 12.0, None, "250032", "Ekramiat (tips)", vendor_name="Miscellaneous")
        _bill(db, cash, "Other", "B-A", "2025-06-04", 13.0, None, "250033", "Server machine", vendor_name="Miscellaneous")
        _bill(db, cash, "Robot", "B-C", "2025-06-05", 14.0, None, "250034", "Gomroky (customs)", vendor_name="Miscellaneous")
        _bill(db, cash, "Robot", "B-L", "2025-06-06", 15.0, "taxable", "250035", "Parts", vendor_name="Miscellaneous")
        data = build_sheet_data(db, YEAR)
    by_voucher = {ln.voucher: ln for ln in data.lines if ln.voucher}
    assert by_voucher["250031"].tax == labels.NON_TAXABLE
    assert by_voucher["250032"].tax == labels.NON_TAXABLE
    assert by_voucher["250033"].tax == labels.TAXABLE and by_voucher["250033"].category == labels.ASSET_CATEGORY
    assert by_voucher["250034"].tax == labels.NON_TAXABLE                                        # customs
    assert by_voucher["250035"].tax == labels.TAXABLE                                            # the bill's own label wins
