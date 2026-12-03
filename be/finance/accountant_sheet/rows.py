"""Turns one year of Local-book ledger rows into accountant sheet lines (D-067). Read only.

One line per business event: a bill payment, a remittance, a transfer (both legs on one line), a cheque to cash, a
receipt, a fee. Salaries paid in USD become two lines: the exchange into cash EGP, then the EGP salary spend.
A corrected entry and its reversal are both left out; a refund (money really went back) keeps both. Money is shown where it moved: the four EGP columns and the USD bank
columns. USD cash movements appear only through the month-end USD cash figure.

Descriptions never carry an employee's name or a per-employee amount.
"""
import calendar
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from finance.accountant_sheet import labels
from finance.models import (
    AccountTransferDB,
    BillDB,
    FinanceBankAccountDB,
    FinanceBookDB,
    LedgerTransactionDB,
    PaymentDB,
    PayrollRunDB,
    SalesInvoiceDB,
    StatutoryObligationDB,
    TransactionCategoryDB,
    VendorDB,
)
from finance.year_openings import balance_as_of, balance_at_start_of, load_openings
from models_db import InsuranceClaimDB

REVERSAL_ORIGINALS = {
    "bill_payment_reversal": ("bill_payment",),
    "payment_reversal": ("invoice_payment", "bill_payment"),
    "revenue_receipt_reversal": ("revenue_receipt",),
    "insurance_claim_reversal": ("insurance_claim",),
    "cheque_reversal": ("cheque",),
}
LINK_FIELDS = ("linked_bill_id", "linked_invoice_id", "linked_cheque_id", "linked_transfer_id")


class SheetExportError(ValueError):
    """The year cannot be laid out on the sheet as HRFlow's data stands."""


@dataclass
class Line:
    date: str
    order: tuple
    egp_in: Dict[str, float] = field(default_factory=dict)
    egp_out: Dict[str, float] = field(default_factory=dict)
    usd_in: float = 0.0
    usd_out: float = 0.0
    category: str = ""
    description: str = ""
    voucher: str = ""
    tax: str = ""
    pending: List[str] = field(default_factory=list)

    def add(self, column: Optional[str], direction: str, amount: float) -> None:
        """Puts `amount` in an EGP slot or the USD bank columns. USD cash (column None) has no column."""
        if column is None:
            return
        if column == "usd":
            if direction == "in":
                self.usd_in = round(self.usd_in + amount, 2)
            else:
                self.usd_out = round(self.usd_out + amount, 2)
            return
        side = self.egp_in if direction == "in" else self.egp_out
        side[column] = round(side.get(column, 0.0) + amount, 2)

    @property
    def egp_spend(self) -> float:
        return round(sum(self.egp_out.values()) - sum(self.egp_in.values()), 2)

    @property
    def has_amount(self) -> bool:
        return bool(self.egp_in or self.egp_out or self.usd_in or self.usd_out)


@dataclass
class SheetData:
    year: int
    lines: List[Line]
    opening_egp: float
    opening_usd_bank: float
    usd_cash_month_end: List[float]
    notes: List[str]


def column_of(account) -> Optional[str]:
    """'arab' | 'cib' | 'nbk' | 'cash' | 'usd' (USD bank) | None (USD cash)."""
    currency = (account.currency or "").upper()
    is_cash = (account.account_type or "bank").lower() == "cash"
    if currency == "USD":
        return None if is_cash else "usd"
    if currency == "EGP":
        if is_cash:
            return "cash"
        words = re.findall(r"[a-z]+", f"{account.bank_name or ''} {account.account_name or ''}".lower())
        for slot in ("cib", "nbk", "arab"):
            if slot in words:
                return slot
    raise SheetExportError(f"Account '{account.account_name}' has no column on the accountant sheet.")


def _money(amount: float) -> str:
    return f"{amount:,.2f}".rstrip("0").rstrip(".")


class RowBuilder:
    def __init__(self, db: Session, year: int):
        self.db = db
        self.year = year
        self.accounts = {a.id: a for a in db.query(FinanceBankAccountDB).all()}
        overseas = {b.id for b in db.query(FinanceBookDB).filter(FinanceBookDB.code == "overseas")}
        self.local = {i: a for i, a in self.accounts.items() if a.book_id not in overseas}
        self.categories = {c.id: c.name for c in db.query(TransactionCategoryDB).all()}
        self.notes: List[str] = []
        self.refunds: Dict[int, LedgerTransactionDB] = {}  # reversal row id -> the receipt it refunds

    # ── entry point ──────────────────────────────────────────────────────────
    def build(self) -> SheetData:
        txs = (
            self.db.query(LedgerTransactionDB)
            .filter(LedgerTransactionDB.account_id.in_(list(self.local) or [0]),
                    LedgerTransactionDB.date >= f"{self.year}-01-01",
                    LedgerTransactionDB.date <= f"{self.year}-12-31")
            .order_by(LedgerTransactionDB.date, LedgerTransactionDB.id)
            .all()
        )
        txs = self._drop_reversed(txs)
        lines: List[Line] = []
        pairs: Dict[tuple, list] = {}
        for tx in txs:
            if tx.source == "transfer" and tx.linked_transfer_id:
                pairs.setdefault((tx.date, "t", tx.linked_transfer_id), []).append(tx)
            elif tx.source == "cheque" and tx.linked_cheque_id:
                pairs.setdefault((tx.date, "c", tx.linked_cheque_id), []).append(tx)
            else:
                lines.extend(self._single(tx))
        for key, legs in pairs.items():
            lines.extend(self._movement(key[1], legs))
        lines = sorted((ln for ln in lines if ln.has_amount or ln.pending), key=lambda ln: (ln.date, ln.order))
        return SheetData(self.year, lines, *self._balances(), notes=self.notes)

    def _balances(self):
        openings = load_openings(self.db, list(self.local))
        start = f"{self.year}-01-01"
        egp = usd_bank = 0.0
        usd_cash = [0.0] * 12
        for account in self.local.values():
            own = openings.get(account.id, {})
            opening = balance_at_start_of(self.db, account, start, own)
            month_ends = [
                balance_as_of(self.db, account, f"{self.year}-{m:02d}-{calendar.monthrange(self.year, m)[1]:02d}", own)
                for m in range(1, 13)
            ]
            if not opening and not any(month_ends):
                continue  # an unused account needs no column
            column = column_of(account)
            if column == "usd":
                usd_bank += opening
            elif column is None:
                usd_cash = [round(a + b, 2) for a, b in zip(usd_cash, month_ends)]
            else:
                egp += opening
        return round(egp, 2), round(usd_bank, 2), usd_cash

    # ── reversals ────────────────────────────────────────────────────────────
    def _drop_reversed(self, txs):
        dropped = set()
        for reversal in txs:
            originals = REVERSAL_ORIGINALS.get(reversal.source)
            if not originals:
                continue
            candidates = [
                t for t in txs
                if t.id not in dropped and t.source in originals and t.account_id == reversal.account_id
                and t.direction != reversal.direction and abs(float(t.amount) - float(reversal.amount)) < 0.005
                and t.date <= reversal.date
            ]
            if not candidates:
                continue
            linked = [t for t in candidates
                      if any(getattr(t, f) and getattr(t, f) == getattr(reversal, f) for f in LINK_FIELDS)]
            original = (linked or candidates)[-1]
            payment = self.db.query(PaymentDB).filter(PaymentDB.ledger_transaction_id == original.id).first()
            if payment is not None and payment.reversal_kind == "refund":
                self.refunds[reversal.id] = original
                continue
            dropped.update({original.id, reversal.id})
        if dropped:
            self.notes.append(f"{len(dropped) // 2} reversed entries are left out together with their reversal.")
        return [t for t in txs if t.id not in dropped]

    # ── transfers and cheques ────────────────────────────────────────────────
    def _movement(self, kind: str, legs) -> List[Line]:
        out = next((t for t in legs if t.direction == "out"), None)
        incoming = next((t for t in legs if t.direction == "in"), None)
        other_id = self._other_side(kind, legs[0], out, incoming)
        if kind == "c" and (out is None or incoming is None) and other_id is None:
            return [ln for t in legs for ln in self._single(t)]  # a cheque paid to someone else: it is a spend
        line = Line(date=legs[0].date, order=(min(t.id for t in legs), 0))
        for tx in legs:
            line.add(column_of(self.local[tx.account_id]), tx.direction, float(tx.amount))
        if line.usd_in and line.usd_out and not (line.egp_in or line.egp_out) and line.usd_in == line.usd_out:
            return []  # between two USD bank accounts: nothing changes on the sheet
        line.description = self._movement_text(kind, legs[0], out, incoming, other_id)
        return [line]

    def _other_side(self, kind, tx, out, incoming) -> Optional[int]:
        """The account on the side that has no Local-book leg (an overseas account), when there is one."""
        if out is not None and incoming is not None:
            return None
        if kind == "t":
            transfer = self.db.get(AccountTransferDB, tx.linked_transfer_id)
            if transfer is None:
                return None
            return transfer.from_account_id if out is None else transfer.to_account_id
        return tx.destination_cash_account_id if out is not None else None

    def _movement_text(self, kind, tx, out, incoming, other_id) -> str:
        source = self.accounts.get(out.account_id if out else other_id)
        target = self.accounts.get(incoming.account_id if incoming else other_id)
        if out is None or incoming is None:
            if other_id and other_id not in self.local:
                return "تحويل من الحساب الخارجي" if out is None else "تحويل إلى الحساب الخارجي"
        if out is not None and incoming is not None and out.currency != incoming.currency:
            usd, egp = (out, incoming) if out.currency == "USD" else (incoming, out)
            return f"(${float(usd.amount):.2f} @ {float(egp.amount) / float(usd.amount):.2f}) تحويل"
        if source is None or target is None:
            return "تحويل"
        amount = float((out or incoming).amount)
        currency = (source.currency or "").upper()
        from_cash = (source.account_type or "").lower() == "cash"
        to_cash = (target.account_type or "").lower() == "cash"
        if kind == "c":
            number = tx.cheque_number or ""
            if currency == "USD":
                return f"سحب شيك رقم {number} من حساب دولاري {self._bank_name(source)}"
            return f"شيك رقم {number} بقيمة {_money(amount)} جنيه مصري"
        if from_cash and not to_cash:
            dollars = " دولار" if currency == "USD" else ""
            return f"إيداع {_money(amount)}{dollars} في حساب {self._bank_name(target)}"
        return f"تحويل من {source.account_name} إلى {target.account_name}"

    @staticmethod
    def _bank_name(account) -> str:
        words = re.findall(r"[a-z]+", f"{account.bank_name or ''} {account.account_name or ''}".lower())
        for slot in ("cib", "nbk", "arab"):
            if slot in words:
                return labels.BANK_NAMES[slot]
        return account.bank_name or account.account_name

    # ── single ledger rows ───────────────────────────────────────────────────
    def _single(self, tx) -> List[Line]:
        if tx.source == "payroll":
            return self._salary(tx)
        column = column_of(self.local[tx.account_id])
        amount = float(tx.amount)
        line = Line(date=tx.date, order=(tx.id, 0))
        line.add(column, tx.direction, amount)
        spend = tx.direction == "out"
        category = labels.CATEGORY_MAP.get((self.categories.get(tx.category_id) or "").strip().lower(), "")

        if tx.id in self.refunds:
            self._refund(tx, line, column)
        elif tx.source == "statutory_remittance":
            self._remittance(tx, line)
        elif tx.source == "bill_payment" and tx.linked_bill_id:
            self._bill(tx, line)
        elif tx.source == "insurance_claim":
            claim = self.db.query(InsuranceClaimDB).filter(InsuranceClaimDB.ledger_transaction_id == tx.id).first()
            line.category, line.description = labels.MEDICAL, "تعويض تأمين طبي"
            line.voucher = self._voucher(claim.payment_voucher_number if claim else None)
            line.pending.append("no tax status")
        elif tx.source in ("invoice_payment", "revenue_receipt"):
            self._receipt(tx, line, column)
        elif tx.source == "fee" or tx.entry_type == "bank_fee":
            bank = labels.FEE_BANK_NAMES.get(column if column != "usd" else "", "") or \
                self._fee_bank(self.local[tx.account_id])
            dollars = " (دولار)" if tx.currency == "USD" else ""
            line.category, line.description = labels.BANK_FEES, f"{labels.BANK_FEES}{dollars} {bank}"
            line.tax = labels.TAXABLE
        else:
            line.category = category if spend else ""
            line.description = "مصروف خاص بموظف" if tx.payee_type == "employee" else (tx.description or "")
            if tx.source in REVERSAL_ORIGINALS:
                line.pending.append("reversal with no matching entry this year")
            elif spend:
                if not line.category:
                    line.pending.append("no accountant category")
                line.pending.append("no tax status")
            elif tx.source not in ("manual",):
                line.pending.append("check this money in")

        if spend and column is None:
            line.description = f"{line.description} (USD {_money(amount)} من الخزينة)".strip()
            line.pending.append("USD cash spend has no column")
        return [line]

    @staticmethod
    def _fee_bank(account) -> str:
        words = re.findall(r"[a-z]+", f"{account.bank_name or ''} {account.account_name or ''}".lower())
        for slot in ("cib", "nbk", "arab"):
            if slot in words:
                return labels.FEE_BANK_NAMES[slot]
        return account.bank_name or ""

    @staticmethod
    def _voucher(number: Optional[str]) -> str:
        return str(number or "").removeprefix("V")  # the sheet shows the number alone

    def _bill(self, tx, line: Line) -> None:
        bill = self.db.get(BillDB, tx.linked_bill_id)
        name = (self.categories.get(bill.category_id or tx.category_id) or "") if bill else ""
        line.category = labels.CATEGORY_MAP.get(name.strip().lower(), "")
        vendor = self.db.get(VendorDB, bill.vendor_id) if bill and bill.vendor_id else None
        vendor_name = vendor.name if vendor else ""
        detail = (bill.lines[0].description if bill and bill.lines else "") or ""
        if line.category in labels.FIXED_DESCRIPTIONS:
            line.description = labels.FIXED_DESCRIPTIONS[line.category]
        elif line.category in labels.VENDOR_DESCRIPTIONS:
            line.description = f"{labels.VENDOR_DESCRIPTIONS[line.category]} {vendor_name}".strip()
        else:
            line.description = ": ".join(p for p in (vendor_name, detail) if p) or tx.description
        line.voucher = self._voucher(bill.voucher_number if bill else None)
        line.tax = labels.TAX_LABELS.get(bill.tax_status if bill else None, "")
        if not line.category:
            line.pending.append("no accountant category")
        if not line.tax:
            line.pending.append("no tax status")

    def _remittance(self, tx, line: Line) -> None:
        obligation = (self.db.get(StatutoryObligationDB, tx.linked_statutory_obligation_id)
                      if tx.linked_statutory_obligation_id else None)
        payment = self.db.query(PaymentDB).filter(PaymentDB.ledger_transaction_id == tx.id).first()
        if obligation is None and payment is not None and payment.related_statutory_obligation_id:
            obligation = self.db.get(StatutoryObligationDB, payment.related_statutory_obligation_id)
        line.tax = labels.TAXABLE
        line.voucher = self._voucher(payment.voucher_number if payment else None)
        if obligation is None:
            line.description = tx.description
            line.pending.append("remittance with no obligation")
            return
        kind = obligation.obligation_type
        line.category = labels.SOCIAL_INSURANCE if kind in labels.SOCIAL_OBLIGATIONS else labels.TAXES
        text = labels.OBLIGATION_DESCRIPTIONS.get(kind, labels.OBLIGATION_DESCRIPTIONS["other_statutory"])
        line.description = f"{text} عن شهر {labels.month_label(obligation.period)}"

    def _refund(self, tx, line: Line, column: Optional[str]) -> None:
        original = self.refunds[tx.id]
        self._receipt(original, line, column)
        line.description = "رد قيمة " + line.description.split(" (")[0]
        if column not in (None, "usd"):
            line.pending.append("no accountant category")

    def _receipt(self, tx, line: Line, column: Optional[str]) -> None:
        payment = self.db.query(PaymentDB).filter(PaymentDB.ledger_transaction_id == tx.id).first()
        invoice_id = tx.linked_invoice_id or (payment.related_invoice_id if payment else None)
        invoice = self.db.get(SalesInvoiceDB, invoice_id) if invoice_id else None
        account = self.local[tx.account_id]
        kind = "الدولاري" if tx.currency == "USD" else "المصري"
        where = f"(تحويل للحساب {kind} {self._bank_name(account)})" if column != "cash" else "(الخزينة)"
        if invoice is not None:
            line.description = f"فاتورة رقم {invoice.invoice_number} {where}"
        else:
            line.description = f"إيراد {where}"
            line.pending.append("receipt with no invoice number")

    # ── salaries ─────────────────────────────────────────────────────────────
    def _salary(self, tx) -> List[Line]:
        run = self.db.query(PayrollRunDB).filter(PayrollRunDB.journal_transaction_id == tx.id,
                                                 PayrollRunDB.status != "cancelled").first()
        if run is None:
            match = re.match(r"PAYROLL-(\d{4}-\d{2})", tx.reference or "")
            if match:
                run = self.db.query(PayrollRunDB).filter(PayrollRunDB.period_label == match.group(1),
                                                         PayrollRunDB.status != "cancelled").first()
        account = self.local[tx.account_id]
        column = column_of(account)
        amount = float(tx.amount)
        period = run.period_label if run else tx.date[:7]
        spend = Line(date=tx.date, order=(tx.id, 1), category=labels.SALARIES, tax=labels.TAXABLE,
                     description=f"مرتبات شهر {labels.month_label(period)}",
                     voucher=self._voucher(run.voucher_number if run else None))
        if tx.currency == "EGP":
            spend.add(column, tx.direction, amount)
            return [spend]
        rate = float(run.fx_rate_value) if run and run.fx_rate_value else 0.0
        if tx.direction != "out" or rate <= 0:
            other = Line(date=tx.date, order=(tx.id, 0), description=spend.description,
                         pending=["salary row with no exchange rate"])
            other.add(column, tx.direction, amount)
            if column is None:
                other.description += f" (USD {_money(amount)})"
            return [other]
        egp = round(amount * rate, 2)
        exchange = Line(date=tx.date, order=(tx.id, 0), description=f"(${amount:.2f} @ {rate:.2f}) تحويل")
        exchange.add("cash", "in", egp)
        exchange.add(column, "out", amount)  # nothing for USD cash: the month-end figure carries it
        spend.add("cash", "out", egp)
        return [exchange, spend]


def build_sheet_data(db: Session, year: int) -> SheetData:
    return RowBuilder(db, year).build()
