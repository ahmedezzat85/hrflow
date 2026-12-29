"""Every check of the import spreadsheet that needs no saved data (CON-9a).

Each row comes back with what could be read and every problem found, so the preview can list them all. Checks against
saved clients, products and contracts, and the rules of cover itself, are not here.
"""
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Callable, Sequence
from zoneinfo import ZoneInfo

from platform_kit.names import clean_name

from app.contracts.free_year import free_year_end
from app.contracts.import_file import ErrorValue, Formula, SheetRow
from app.contracts.import_template import COLUMNS, SITUATIONS, TITLES
from app.contracts.prices import MAX_AMOUNT, amount

CONTRACT = ("hrflow_invoice", "paid_outside", "part_paid", "grace", "not_invoiced")  # lines of a yearly contract
RELEASABLE = ("hrflow_invoice", "part_paid", "not_invoiced")
NEEDS_REASON = ("grace", "cloud", "free")
GRACE_DAYS = 30
CAIRO = ZoneInfo("Africa/Cairo")  # the time zone of a site that is not saved yet
_LONGEST = {"contract_reference": 100, "reference": 100, "reason": 500}  # other texts: 255, as the names of clients
_NUMBER = re.compile(r"(\d{1,3}(,\d{3})+|\d+)(\.\d+)?")
_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d %b %Y", "%d %B %Y")  # day before month


@dataclass(frozen=True)
class Problem:
    column: str | None  # the column's title
    message: str
    plain: str | None = None  # said instead to who may not see clients, where `message` tells what is saved about one


@dataclass
class ImportRow:
    number: int
    client: str | None = None
    site: str | None = None
    product: str | None = None
    bought_through: str | None = None
    billed_to: str | None = None
    contract_reference: str | None = None
    situation: str | None = None  # a key of SITUATIONS
    start_date: date | None = None
    end_date: date | None = None
    currency: str | None = None
    amount: Decimal | None = None
    reference: str | None = None
    amount_paid: Decimal | None = None
    paid_date: date | None = None
    grace_end_date: date | None = None
    release_early: bool = False
    reason: str | None = None
    no_cover: bool = False  # not a mistake: the row can be imported, but it covers no day
    problems: list[Problem] = field(default_factory=list)

    @property
    def payer(self) -> str | None:
        return self.billed_to or self.bought_through or self.client

    def wrong(self, key: str | None, message: str, plain: str | None = None) -> None:
        self.problems.append(Problem(TITLES.get(key), message, plain))


def check_rows(sheet_rows: Sequence[SheetRow], currencies: Sequence[str], *, together: bool = True) -> list[ImportRow]:
    """``together=False`` leaves out the checks between rows, for a caller that runs ``check_together`` itself."""
    rows = [_read(sheet_row, currencies) for sheet_row in sheet_rows]
    if together:
        check_together(rows)
    return rows


@dataclass(frozen=True)
class Who:
    """Which client, site, product and payer a row means: the typed names, or saved records once they are known."""

    client: object
    site: object
    product: object
    payer: object
    today: date  # at the site


def cairo_today() -> date:
    return datetime.now(CAIRO).date()


def by_name(row: ImportRow) -> Who:
    return Who(*(clean_name(value) for value in (row.client, row.site, row.product, row.payer)), cairo_today())


def check_together(rows: Sequence[ImportRow], who: Callable[[ImportRow], Who] = by_name) -> None:
    """The checks between rows: the same row twice, one contract, and overlapping cover."""
    _check_same_row_twice(rows, who)
    _check_one_contract(rows, who)
    _check_overlaps(rows, who)


def _text(value: object) -> str:
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else repr(value)
    if isinstance(value, (str, int)) and not isinstance(value, bool):
        return " ".join(str(value).split())
    raise ValueError("Type this as text")


def _date(value: object) -> date:
    day = value.date() if isinstance(value, datetime) else value if isinstance(value, date) else None
    if isinstance(value, str):
        for form in _DATE_FORMATS:
            try:
                day = datetime.strptime(" ".join(value.split()), form).date()
                break
            except ValueError:
                pass
    if day is None or not 2000 <= day.year <= 2100:
        raise ValueError("Not a date. Type it as 2026-07-01 or 01/07/2026")
    return day


def _amount(value: object) -> Decimal:
    number = None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = Decimal(repr(value))  # the shortest writing of the cell's number; no sums are done in floating point
    elif isinstance(value, str) and _NUMBER.fullmatch(value.strip()):
        number = Decimal(value.strip().replace(",", ""))
    if number is None or not number.is_finite() or not 0 <= number <= MAX_AMOUNT:
        raise ValueError("Not an amount. Type digits only, for example 90000 or 90,000.50")
    return amount(number)  # the rule of CON-2: exact, at most two decimals


def _read(sheet_row: SheetRow, currencies: Sequence[str]) -> ImportRow:
    row = ImportRow(sheet_row.number)
    situations = {clean_name(s.title): s.key for s in SITUATIONS}
    unreadable = set()
    for column in COLUMNS:
        value = sheet_row.cells.get(column.key)
        if value is None:
            continue
        try:
            if isinstance(value, Formula):
                raise ValueError("Has a formula. Type the value instead")
            if isinstance(value, ErrorValue):
                raise ValueError("Has an Excel error. Type the value instead")
            if column.kind == "date":
                parsed = _date(value)
            elif column.kind == "amount":
                parsed = _amount(value)
            else:
                parsed = _text(value)
                if not clean_name(parsed):  # only marks that comparing drops, such as the Arabic tatweel
                    raise ValueError("Has nothing to read")
                if len(parsed) > _LONGEST.get(column.key, 255):
                    raise ValueError("Too long")
                if column.key == "situation":
                    parsed = situations.get(clean_name(parsed))
                    if parsed is None:
                        raise ValueError("Unknown situation. Choose one from the list")
                elif column.key == "currency":
                    parsed = parsed.upper()
                    if parsed not in currencies:
                        raise ValueError(f"The currency must be one of: {', '.join(currencies)}")
                elif column.key == "release_early":
                    if clean_name(parsed) not in ("yes", "no"):
                        raise ValueError("Type Yes, or leave it empty")
                    parsed = clean_name(parsed) == "yes"
        except ValueError as problem:
            unreadable.add(column.key)
            row.wrong(column.key, str(problem))
            continue
        setattr(row, column.key, parsed)
    _check_fields(row, unreadable)
    return row


def _check_fields(row: ImportRow, unreadable: set[str]) -> None:
    def need(*keys):
        for key in keys:
            if getattr(row, key) is None and key not in unreadable:
                row.wrong(key, f"{TITLES[key]} is missing")

    def not_used(*keys):
        for key in keys:
            if getattr(row, key) is not None and getattr(row, key) is not False:
                row.wrong(key, f"{TITLES[key]} is not used for this situation. Leave it empty")

    need("client", "site", "product", "situation")
    if row.start_date and row.end_date and row.end_date < row.start_date:
        row.wrong("end_date", "Ends before it starts")
    kind = row.situation
    if kind is None:
        return
    if kind in CONTRACT:
        need("contract_reference", "start_date", "end_date")
        if kind != "hrflow_invoice":
            need("amount", "currency")
        elif row.amount is not None:
            need("currency")
    else:
        not_used("billed_to", "currency", "amount")
        if kind != "free":
            need("start_date")
        if kind == "free_first_year" and row.start_date and row.end_date and row.end_date >= row.start_date:
            if row.end_date != (end := free_year_end(row.start_date)):
                row.wrong("end_date", f"A free first year ends on {end:%d/%m/%Y}. Leave it empty or type that day")

    if kind in ("hrflow_invoice", "paid_outside", "part_paid"):
        need("reference")
    else:
        not_used("reference")
    if kind == "paid_outside":
        need("paid_date")
        # Cover runs from the day of payment. Paid late is allowed: the row then gives no cover.
        row.no_cover = None not in (row.paid_date, row.end_date) and row.paid_date > row.end_date
        if row.amount is not None and row.amount_paid not in (None, row.amount):
            row.wrong("amount_paid", "Paid in full means the amount paid is the amount")
    else:
        not_used("paid_date")
    if kind == "part_paid":
        need("amount_paid")
        if None not in (row.amount, row.amount_paid) and row.amount_paid >= row.amount:
            row.wrong("amount_paid", "Not fully paid means the amount paid is less than the amount")
    elif kind != "paid_outside":
        not_used("amount_paid")
    if kind == "grace":
        need("grace_end_date")
        if row.end_date and row.grace_end_date:
            if not row.end_date < row.grace_end_date <= row.end_date + timedelta(days=GRACE_DAYS):
                row.wrong("grace_end_date", f"Grace ends 1 to {GRACE_DAYS} days after the end date")
    else:
        not_used("grace_end_date")
    if kind not in RELEASABLE:
        not_used("release_early")
    if kind in NEEDS_REASON or (kind in RELEASABLE and row.release_early):
        need("reason")
    elif "release_early" not in unreadable:
        not_used("reason")


def _check_same_row_twice(rows: Sequence[ImportRow], who) -> None:
    first: dict[tuple, int] = {}
    for row in rows:
        if not (row.client and row.site and row.product):
            continue
        it = who(row)
        key = (it.client, it.site, it.product, clean_name(row.contract_reference), row.start_date)
        if key in first:
            row.wrong(None, f"The same client, site, product, reference and start date as row {first[key]}")
        first.setdefault(key, row.number)


def _check_one_contract(rows: Sequence[ImportRow], who) -> None:
    """Rows of one client with one reference are one contract: one currency and one payer."""
    currencies: dict[tuple, ImportRow] = {}
    payers: dict[tuple, ImportRow] = {}
    for row in rows:
        if row.situation not in CONTRACT or not (row.client and row.contract_reference):
            continue
        contract = (who(row).client, clean_name(row.contract_reference))
        first = payers.setdefault(contract, row)
        if who(first).payer != who(row).payer:
            row.wrong("billed_to", f"One contract has one payer; row {first.number} names another")
        if row.currency:
            first = currencies.setdefault(contract, row)
            if first.currency != row.currency:
                row.wrong("currency", f"One contract has one currency; row {first.number} has {first.currency}")


def last_day(row: ImportRow, start: date) -> date:
    """The last day a row starting on ``start`` covers; ``date.max`` when it has no end."""
    if row.situation == "free_first_year":
        return free_year_end(start)
    return row.end_date or date.max


def period(row: ImportRow, today: date) -> tuple[date, date] | None:
    """The days a row covers, for the checks of overlap and history; None when it covers no day.

    Free cover with no start date starts today.
    """
    start = row.start_date or (today if row.situation == "free" else None)
    if row.situation is None or row.no_cover or start is None or last_day(row, start) < start:
        return None
    return start, last_day(row, start)


def _check_overlaps(rows: Sequence[ImportRow], who) -> None:
    """Two rows cannot cover the same product at a site on the same day, and a free first year comes before all."""
    places: dict[tuple, list[tuple[date, int, date, ImportRow]]] = defaultdict(list)
    for row in rows:
        if row.client and row.site and row.product:
            it = who(row)
            if days := period(row, it.today):
                places[(it.client, it.site, it.product)].append((days[0], row.number, days[1], row))
    for same in places.values():
        furthest: tuple[date, ImportRow] | None = None  # the latest last day so far, and its row
        for start, _, end, row in sorted(same, key=lambda entry: entry[:2]):
            if furthest and start <= furthest[0]:
                row.wrong("start_date", f"Cover overlaps row {furthest[1].number} for this product and site")
            elif furthest and row.situation == "free_first_year":
                row.wrong("situation", f"Row {furthest[1].number} covers this product earlier, so there is no free year")
            if furthest is None or end > furthest[0]:
                furthest = (end, row)
