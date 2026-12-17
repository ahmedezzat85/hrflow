"""
be/finance/services/payroll_workbook.py
The Arabic payroll workbook (D-072): one tab per payroll run, a settings tab with each month's exchange rate and
tax parameters, and a summary tab. Internal salaries only; external salaries are out of scope.

A cell carries a live Excel formula only when that formula reproduces the figure HRFlow stored for the line.
Where it would not (another method, a hand-corrected or older line), the stored figure is written as a number,
so the workbook never disagrees with the payroll run.
"""
import io
import json
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

import openpyxl
from fastapi import HTTPException, status
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy.orm import Session

from finance.models import PayrollAdjustmentDB, PayrollLineDB, PayrollRunDB, PayrollTaxSettingsDB
from finance.services.excel_exporter import sanitize_cell_value
from finance.services.payroll_calculation_helper import calculate_annual_income_tax, quantize_money
from models_db import EmployeeDB

VARIANTS = ("simple", "full")
MAX_RUNS = 120

SUMMARY_SHEET = "ملخص"
SETTINGS_SHEET = "الإعدادات"
MONTHS_AR = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
STATUS_AR = {
    "draft": "مسودة", "submitted": "بانتظار الاعتماد", "approved": "معتمد", "finalized": "معتمد نهائيا",
    "processing": "قيد السداد", "partially_paid": "مدفوع جزئيا",
}

NAVY, BLUE, PALE, ZEBRA, INPUT, TOTAL = "1F3864", "2F5597", "D9E2F3", "F4F6FB", "FFF9E6", "FFE699"
_THIN, _MED = Side(style="thin", color="BFC7D5"), Side(style="medium", color=NAVY)
BOX = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)
TOTAL_BOX = Border(left=_THIN, right=_THIN, top=_MED, bottom=_MED)
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
NUM, INT = '#,##0.00;-#,##0.00;"-"', '#,##0;-#,##0;"-"'
FONT = "Calibri"


# --------------------------------------------------------------------------- data

@dataclass
class Row:
    name: str
    fx: float
    gross: float
    insured: float
    si: float
    co: float
    tax: float
    commission: float  # internal bonuses and commissions in USD, paid on top of the salary
    salary_usd: float  # what the run pays for the salary itself, in USD
    configured_usd: float
    basis: str
    method: str
    flat_rate: float
    er: float
    cr: float
    version: Optional[int]
    taxed: bool = False  # True when the run taxed them with the salary (D-074): they are inside gross, tax and net already


@dataclass
class Month:
    title: str
    heading: str
    fx: float
    progressive: List[Row] = field(default_factory=list)
    flat: List[Row] = field(default_factory=list)
    exempt: float = 20000.0
    er: float = 0.11
    cr: float = 0.1875
    flat_rate: float = 0.10
    version: Optional[int] = None


def _f(value) -> float:
    return float(value or 0.0)


def _d(value) -> Decimal:
    return Decimal(str(round(_f(value), 8)))


def _same(a, b) -> bool:
    return abs(_f(a) - _f(b)) < 0.005


def _common(values, default):
    return Counter(values).most_common(1)[0][0] if values else default


def _load_runs(db: Session, run_ids: List[int]) -> List[PayrollRunDB]:
    ids = list(dict.fromkeys(run_ids))
    if not ids:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Choose at least one payroll run to export.")
    if len(ids) > MAX_RUNS:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Export at most {MAX_RUNS} payroll runs at a time.")
    runs = db.query(PayrollRunDB).filter(PayrollRunDB.id.in_(ids)).all()
    missing = sorted(set(ids) - {r.id for r in runs})
    if missing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Payroll run #{missing[0]} not found")
    cancelled = [r for r in runs if r.status == "cancelled"]
    if cancelled:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Payroll run #{cancelled[0].id} is cancelled and cannot be exported.")
    return sorted(runs, key=lambda r: (r.period_label, r.id))


def _title(period: str) -> str:
    year, month = period.split("-")[:2]
    return f"{MONTHS_AR[int(month) - 1]} {year}"


def _month(db: Session, run: PayrollRunDB, names: Dict[int, str], title: str) -> Month:
    lines = db.query(PayrollLineDB).filter(PayrollLineDB.payroll_run_id == run.id).order_by(PayrollLineDB.employee_id, PayrollLineDB.id).all()
    adjustments = db.query(PayrollAdjustmentDB).filter(PayrollAdjustmentDB.payroll_run_id == run.id, PayrollAdjustmentDB.status != "REMOVED").all()
    if any((a.currency or "USD").upper() != "USD" for a in adjustments):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Payroll run {run.period_label} has a bonus or commission that is not in USD, which this export does not support.")
    external_extra: Dict[int, float] = {}
    for a in adjustments:
        if (a.payment_source or "INT").upper() == "EXT":
            external_extra[a.employee_id] = external_extra.get(a.employee_id, 0.0) + _f(a.amount)

    fx = _f(run.fx_rate_value) or next((_f(l.fx_rate_snapshot) for l in lines if l.fx_rate_snapshot), 0.0)
    if fx <= 0:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Payroll run {run.period_label} has no exchange rate.")

    by_employee: Dict[int, List[PayrollLineDB]] = {}
    for line in lines:
        if (line.compensation_type or "internal_usd_cash") != "external_usd":
            by_employee.setdefault(line.employee_id, []).append(line)

    heading = f"مرتبات شهر {_title(run.period_label)}"
    if run.status != "paid":
        heading += f"  ({STATUS_AR.get(run.status, run.status)})"
    month = Month(title=title, heading=heading, fx=fx)

    for employee_id, employee_lines in by_employee.items():
        base = next((l for l in employee_lines if (l.compensation_type or "internal_usd_cash") == "internal_usd_cash"), None)
        additions = sum(_f(l.net_pay) for l in employee_lines if l is not base)
        commission = round(max(additions - external_extra.get(employee_id, 0.0), 0.0), 2)
        if base is None and commission <= 0:
            continue
        name = sanitize_cell_value(names.get(employee_id) or employee_lines[0].employee_name or f"#{employee_id}")
        if base is None:
            month.progressive.append(Row(name, fx, 0, 0, 0, 0, 0, commission, 0, 0, "NET", "progressive", 0, month.er, month.cr, None))
            continue
        salary = base.final_internal_payment_usd if base.final_internal_payment_usd is not None else base.net_pay
        row = Row(
            name=name,
            fx=_f(base.fx_rate_snapshot) or fx,
            gross=round(_f(base.base_gross_egp) + _f(base.variable_gross_egp), 2),
            insured=_f(base.insured_base_egp_snapshot),
            si=_f(base.employee_social_insurance_egp),
            co=_f(base.employer_social_insurance_egp),
            tax=_f(base.employee_tax_egp),
            commission=commission,
            taxed=_f(base.variable_gross_egp) > 0,
            salary_usd=_f(salary),
            configured_usd=_f(base.configured_internal_salary_usd_snapshot) or _f(base.net_pay),
            basis=(base.salary_basis_snapshot or "NET").upper(),
            method=base.tax_method_snapshot or "progressive",
            flat_rate=_f(base.tax_rate_snapshot),
            er=_f(base.employee_rate_snapshot),
            cr=_f(base.employer_rate_snapshot),
            version=base.tax_settings_version_id,
        )
        (month.flat if row.method == "flat" else month.progressive).append(row)

    everyone = month.progressive + month.flat
    insured = [r for r in everyone if r.si or r.co]
    month.er = _common([r.er for r in insured], month.er)
    month.cr = _common([r.cr for r in insured], month.cr)
    month.flat_rate = _common([r.flat_rate for r in month.flat if r.flat_rate], month.flat_rate)
    month.version = _common([r.version for r in month.progressive if r.version], None)
    return month


# --------------------------------------------------------------------------- styling

def _cell(ws, r, c, value=None, fmt=None, bg=None, bold=False, color="000000", size=11, align=None, border=BOX):
    x = ws.cell(r, c, value)
    x.font = Font(name=FONT, size=size, bold=bold, color=color)
    x.border = border
    x.alignment = align or Alignment(vertical="center", horizontal="right" if c == 2 else "center")
    if fmt:
        x.number_format = fmt
    if bg:
        x.fill = PatternFill("solid", fgColor=bg)
    return x


def _band(ws, r, last, text, bg=NAVY, size=16, height=28, color="FFFFFF", first=1):
    for c in range(first, last + 1):
        _cell(ws, r, c, bg=bg, border=Border())
    _cell(ws, r, first, text, bg=bg, bold=True, color=color, size=size, border=Border(), align=CENTER)
    ws.merge_cells(start_row=r, start_column=first, end_row=r, end_column=last)
    ws.row_dimensions[r].height = height


def _header(ws, r, names, first=1, height=42):
    for i, name in enumerate(names):
        _cell(ws, r, first + i, name, bg=BLUE, bold=True, color="FFFFFF", align=CENTER)
    ws.row_dimensions[r].height = height


def _data_row(ws, r, values, n, inputs=(), whole=()):
    for i, value in enumerate(values, 1):
        fmt = None if i == 2 else ("0" if i == 1 else (INT if i in whole else NUM))
        _cell(ws, r, i, value, fmt, bg=INPUT if i in inputs else (ZEBRA if n % 2 == 0 else None), bold=i == 2)
    ws.row_dimensions[r].height = 20


def _total_row(ws, r, width, first, last, columns, whole=()):
    for c in range(1, width + 1):
        _cell(ws, r, c, bg=TOTAL, bold=True, border=TOTAL_BOX)
    ws.cell(r, 2, "الإجمالى العام")
    for c in columns:
        x = ws.cell(r, c, f"=SUM({get_column_letter(c)}{first}:{get_column_letter(c)}{last})" if last >= first else 0)
        x.number_format = INT if c in whole else NUM
    ws.row_dimensions[r].height = 24


def _page(ws, repeat=None, paper=9):
    ws.sheet_view.rightToLeft = True
    ws.sheet_view.showGridLines = False
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = paper
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins.left = ws.page_margins.right = 0.3
    ws.page_margins.top = ws.page_margins.bottom = 0.4
    ws.print_options.horizontalCentered = True
    if repeat:
        ws.print_title_rows = repeat


def _widths(ws, widths):
    for c, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(c)].width = width


def _whole(values) -> bool:
    return all(_same(v, round(v)) for v in values)


# --------------------------------------------------------------------------- settings tab

def _settings(wb, months: List[Month], tables: Dict[int, Tuple[float, list]]):
    """One line per month (rate, exemption, rates) and one bracket table per distinct set of brackets."""
    ws = wb.create_sheet(SETTINGS_SHEET)
    _page(ws)
    _band(ws, 1, 7, "الإعدادات — سطر لكل شهر")
    _header(ws, 3, ["الشهر", "سعر الدولار", "الإعفاء الشخصى", "تأمينات العامل", "حصة الشركة", "الضريبة الثابتة", "جدول الشرائح"])

    distinct: List[list] = []
    table_of: Dict[int, int] = {}
    for version, (_, brackets) in tables.items():
        if brackets not in distinct:
            distinct.append(brackets)
        table_of[version] = distinct.index(brackets)

    refs = []
    for i, month in enumerate(months):
        r = 4 + i
        if month.version in tables:
            month.exempt = tables[month.version][0]
        label = f"شرائح {table_of[month.version] + 1}" if month.version in table_of else "—"
        values = [(month.title, None), (month.fx, "0.00##"), (month.exempt, INT), (month.er, "0.##%"), (month.cr, "0.00%"), (month.flat_rate, "0.##%"), (label, None)]
        for c, (value, fmt) in enumerate(values, 1):
            _cell(ws, r, c, value, fmt, bg=INPUT if 2 <= c <= 6 else None, bold=c == 1)
        refs.append({key: f"'{SETTINGS_SHEET}'!${letter}${r}" for key, letter in zip(("fx", "exempt", "er", "cr", "flat"), "BCDEF")})

    ranges = []
    r = 5 + len(months)
    for t, brackets in enumerate(distinct):
        _band(ws, r, 4, f"شرائح {t + 1} (سنوى)", bg=PALE, size=12, height=20, color=NAVY)
        _header(ws, r + 1, ["الحد الأعلى", "من", "النسبة", "مبلغ ثابت"], height=20)
        first = r + 2
        for k, b in enumerate(brackets):
            values = [(b.get("upper_bound") or 1e15, INT), (b.get("base") or 0, INT), (b.get("rate") or 0, "0.0%"), (b.get("fixed") or 0, INT)]
            for c, (value, fmt) in enumerate(values, 1):
                _cell(ws, first + k, c, value, fmt)
        ranges.append((first, first + len(brackets) - 1))
        r = first + len(brackets) + 1
    _widths(ws, [22, 14, 16, 16, 14, 16, 16])
    return refs, {version: ranges[t] for version, t in table_of.items()}


def _tax_formula(taxable: str, span: Tuple[int, int]) -> str:
    a, b = span

    def rng(letter):
        return f"'{SETTINGS_SHEET}'!${letter}${a}:${letter}${b}"

    i = f'COUNTIF({rng("A")},"<"&{taxable})+1'
    return f"IF({taxable}<=0,0,INDEX({rng('D')},{i})+({taxable}-INDEX({rng('B')},{i}))*INDEX({rng('C')},{i}))"


# --------------------------------------------------------------------------- per-line rules

class _Line:
    """What a row's cells reference: the month's settings cell when the line used that value, else the line's own."""

    def __init__(self, row: Row, month: Month, ref: dict, tables, spans):
        self.rate = ref["fx"] if _same(row.fx, month.fx) else repr(row.fx)
        self.er = ref["er"] if _same(row.er * 100, month.er * 100) else repr(row.er)
        self.cr = ref["cr"] if _same(row.cr * 100, month.cr * 100) else repr(row.cr)
        self.flat = ref["flat"] if _same(row.flat_rate * 100, month.flat_rate * 100) else repr(row.flat_rate)
        self.si_ok = _same(quantize_money(_d(row.insured) * _d(row.er)), row.si)
        self.co_ok = _same(quantize_money(_d(row.insured) * _d(row.cr)), row.co)
        self.tax_ok = False
        self.exempt = ref["exempt"]
        self.span = None
        if row.method != "flat" and row.version in tables:
            exempt, brackets = tables[row.version]
            taxable = (_d(row.gross) - _d(row.si)) * 12 - _d(exempt)
            self.tax_ok = _same(quantize_money(calculate_annual_income_tax(taxable, brackets) / 12), row.tax)
            self.exempt = ref["exempt"] if _same(exempt, month.exempt) else repr(exempt)
            self.span = spans[row.version]
        self.gross_ok = True
        if row.method == "flat":
            self.gross_ok = False
            if 0 < row.flat_rate < 1:
                salary = quantize_money(_d(row.configured_usd) * _d(row.fx))
                expected = salary if row.basis == "GROSS" else quantize_money((salary + _d(row.si)) / (1 - _d(row.flat_rate)))
                self.gross_ok = _same(expected, row.gross)
            self.tax_ok = _same(quantize_money(_d(row.gross) * _d(row.flat_rate)), row.tax)


def _untaxed_extra(row: Row) -> float:
    """Commission in EGP that is added to the net on top of gross: only for runs from before bonuses were taxed."""
    return 0.0 if row.taxed else row.commission * row.fx


def _net_egp(row: Row) -> float:
    return round(row.gross - row.si - row.tax + _untaxed_extra(row), 2)


# --------------------------------------------------------------------------- month tabs

def _top(ws, month: Month, ref, width):
    _band(ws, 1, width, "فويانس ميدكال تكنولوجي — Voyance Medical Technology", size=18, height=34)
    _band(ws, 2, width, month.heading, bg=BLUE, size=14, height=26)
    _cell(ws, 3, 2, "سعر الدولار", bg=PALE, bold=True, color=NAVY)
    _cell(ws, 3, 3, f"={ref['fx']}", "0.00##", bg=PALE, bold=True, color=NAVY)


def _flat_block(ws, r, month: Month, ref, tables, spans, width):
    percent = f"{month.flat_rate * 100:g}%"
    _band(ws, r, 11, f"ضريبة {percent}", bg=PALE, size=12, height=22, color=NAVY)
    r += 1
    if not month.flat:
        _band(ws, r, 11, f"لا يوجد موظفون على ضريبة {percent} فى هذا الشهر", bg=ZEBRA, size=11, height=20, color="595959")
        return r, None
    _header(ws, r, ["م", "الاسم", "الرقم القومي", "USD Salary", "مكافآت وعمولات USD", "الاساسى الشهرى", f"ضريبة {percent}", "الصافى", "الأجر التأمينى", "تأمينات العامل", "حصة الشركة"])
    r += 1
    first = r
    whole = (8,) if _whole([_net_egp(x) for x in month.flat]) else ()
    for n, row in enumerate(month.flat, 1):
        x = _Line(row, month, ref, tables, spans)
        salary = f"ROUND(D{r}*{x.rate},2)" if row.basis == "GROSS" else f"ROUND((D{r}*{x.rate}+J{r})/(1-{x.flat}),2)"
        _data_row(ws, r, [
            n, row.name, "—", row.configured_usd, row.commission,
            f"={salary}" if x.gross_ok else row.gross,
            f"=ROUND(F{r}*{x.flat},2)" if x.tax_ok else row.tax,
            f"=ROUND(F{r}-G{r}-J{r}" + ("" if row.taxed else f"+E{r}*{x.rate}") + ",2)",
            row.insured,
            f"=ROUND(I{r}*{x.er},2)" if x.si_ok else row.si,
            f"=ROUND(I{r}*{x.cr},2)" if x.co_ok else row.co,
        ], n, inputs=(4, 5, 9), whole=whole)
        r += 1
    _total_row(ws, r, 11, first, r - 1, range(4, 12), whole=whole)
    return r, r


def _simple_month(wb, month: Month, ref, tables, spans):
    ws = wb.create_sheet(month.title)
    _page(ws, "5:5")
    _top(ws, month, ref, 10)
    _band(ws, 4, 10, "كسب العمل", bg=PALE, size=12, height=22, color=NAVY)
    _header(ws, 5, ["م", "الاسم", "إجمالى الأجر", "الأجر التأمينى", "مكافآت وعمولات USD", "تأمينات العامل", "ضريبة كسب العمل", "حصة الشركة", "الصافى EGP", "NET USD"])
    r = 6
    whole = (9, 10) if _whole([_net_egp(x) for x in month.progressive]) else (10,)
    for n, row in enumerate(month.progressive, 1):
        x = _Line(row, month, ref, tables, spans)
        taxable = f"MAX(C{r}*12-{x.exempt}-F{r}*12,0)"
        _data_row(ws, r, [
            n, row.name, row.gross, row.insured, row.commission,
            f"=ROUND(D{r}*{x.er},2)" if x.si_ok else row.si,
            f"=ROUND(({_tax_formula(taxable, x.span)})/12,2)" if x.tax_ok else row.tax,
            f"=ROUND(D{r}*{x.cr},2)" if x.co_ok else row.co,
            f"=ROUND(C{r}-F{r}-G{r}" + ("" if row.taxed else f"+E{r}*{x.rate}") + ",2)",
            (f"=ROUND((C{r}-F{r}-G{r}-E{r}*{x.rate})/{x.rate},0)+E{r}" if row.taxed else f"=ROUND((C{r}-F{r}-G{r})/{x.rate},0)+E{r}"),
        ], n, inputs=(3, 4, 5), whole=whole)
        r += 1
    total = r
    _total_row(ws, total, 10, 6, total - 1, range(3, 11), whole=whole)
    _, flat_total = _flat_block(ws, total + 3, month, ref, tables, spans, 10)
    _widths(ws, [6, 38, 17, 17, 17, 17, 17, 17, 17, 15, 15])
    ws.freeze_panes = "C6"
    return {"sheet": ws.title, "total": total, "flat": flat_total}


def _full_month(wb, month: Month, ref, tables, spans):
    ws = wb.create_sheet(month.title)
    _page(ws, "4:5", paper=8)  # A3: 25 columns
    _top(ws, month, ref, 25)
    for a, b, text in [(1, 2, "الموظف"), (3, 9, "الأجر الشهرى"), (10, 12, "تأمينات العامل"), (13, 18, "ضريبة كسب العمل"), (19, 19, "الصندوق"), (20, 21, "حصة الشركة"), (22, 25, "الصافى")]:
        for c in range(a, b + 1):
            _cell(ws, 4, c, bg=NAVY)
        _cell(ws, 4, a, text, bg=NAVY, bold=True, color="FFFFFF", size=12, align=CENTER)
        if b > a:
            ws.merge_cells(start_row=4, start_column=a, end_row=4, end_column=b)
    ws.row_dimensions[4].height = 22
    employer = f"{month.cr * 100:g}%"
    employee = f"{month.er * 100:g}%"
    _header(ws, 5, ["م", "الاسم", "USD Salary", "Rate", "مكافآت وعمولات USD", "الاساسى الشهرى", "البدلات", "الاجر التاميني", "اجمالى الدخل", f"{employee} نصيب العامل", "اجمالى الاستقطاعات", "صافى الاجر الشهرى", "الراتب السنوى", "إعفاء شخصى", "التامينات السنوية", "الخاضع السنوى", "الضريبة السنوية", "الضريبة الشهرية", "صافى بعد الضريبة", f"{employer} حصة الشركة", "اجمالى حصة الشركة", "الصافي", "NET USD", "TARGET SALARY", "فرق (يجب = 0)"], height=46)
    r = 6
    whole = (23, 24, 25) + ((22,) if _whole([_net_egp(x) for x in month.progressive]) else ())
    for n, row in enumerate(month.progressive, 1):
        x = _Line(row, month, ref, tables, spans)
        _data_row(ws, r, [
            n, row.name, row.gross / row.fx, f"=C{r}*{x.rate}", row.commission, row.insured, f"=D{r}-F{r}", f"=F{r}", f"=F{r}+G{r}",
            f"=ROUND(H{r}*{x.er},2)" if x.si_ok else row.si, f"=J{r}", f"=I{r}-K{r}", f"=I{r}*12", f"={x.exempt}", f"=K{r}*12",
            f"=MAX(M{r}-N{r}-O{r},0)",
            f"={_tax_formula(f'P{r}', x.span)}" if x.tax_ok else row.tax * 12,
            f"=ROUND(Q{r}/12,2)" if x.tax_ok else row.tax,
            f"=L{r}-R{r}",
            f"=ROUND(H{r}*{x.cr},2)" if x.co_ok else row.co,
            f"=T{r}",
            f"=ROUND(S{r}" + ("" if row.taxed else f"+E{r}*{x.rate}") + ",2)",
            (f"=ROUND((S{r}-E{r}*{x.rate})/{x.rate},0)+E{r}" if row.taxed else f"=ROUND(S{r}/{x.rate},0)+E{r}"),
            row.salary_usd + row.commission,
            f"=ROUND(W{r}-X{r},2)",
        ], n, inputs=(3, 5, 6, 24), whole=whole)
        r += 1
    total = r
    _total_row(ws, total, 25, 6, total - 1, [c for c in range(3, 26) if c != 14], whole=whole)
    after, flat_total = _flat_block(ws, total + 3, month, ref, tables, spans, 25)
    rate = ref["fx"]
    untaxed = "+".join(f"E{6 + i}" for i, row in enumerate(month.progressive) if not row.taxed)  # commissions outside gross

    r = after + 3
    _band(ws, r, 3, "ملخص السداد", bg=BLUE, size=12, height=22, first=2)
    r += 1
    first = r
    insurance = f"=ROUND(K{total}+U{total}" + (f"+J{flat_total}+K{flat_total}" if flat_total else "") + ",0)"
    for label, formula in [("ضريبة كسب العمل", f"=ROUND(R{total},0)"), (f"ضريبة {month.flat_rate * 100:g}%", f"=ROUND(G{flat_total},0)" if flat_total else 0), ("التأمينات الاجتماعية", insurance)]:
        _cell(ws, r, 2, label)
        _cell(ws, r, 3, formula, INT)
        r += 1
    _cell(ws, r, 2, "إجمالى السداد", bg=TOTAL, bold=True, border=TOTAL_BOX)
    _cell(ws, r, 3, f"=SUM(C{first}:C{r - 1})", INT, bg=TOTAL, bold=True, border=TOTAL_BOX)
    pay = r
    r += 1
    _cell(ws, r, 2, "إجمالى السداد بالدولار")
    _cell(ws, r, 3, f"=C{pay}/{rate}", NUM)

    r += 3
    _band(ws, r, 4, "قيد المرتبات الشهرى", bg=BLUE, size=12, height=22, first=2)
    r += 1
    _header(ws, r, ["البيان", "مدين", "دائن"], first=2, height=20)
    r += 1
    _cell(ws, r, 2, "من ح / المصروفات العمومية والإدارية", bold=True)
    _cell(ws, r, 3, f"=C{r + 1}+C{r + 2}", NUM, bold=True)
    _cell(ws, r, 4)
    head = r
    r += 1
    for label, debit, credit in [
        ("ح / اجور و مرتبات", f"=I{total}" + (f"+({untaxed})*{rate}" if untaxed else ""), None),
        (f"ح / التأمينات الاجتماعية {employer}", f"=U{total}", None),
        (f"الى ح / التأمينات الاجتماعية {employee}+{employer}", None, f"=K{total}+U{total}"),
        ("الى ح / ضريبة كسب العمل", None, f"=R{total}"),
        ("الى ح / الصندوق", None, f"=V{total}"),
    ]:
        _cell(ws, r, 2, label)
        _cell(ws, r, 3, debit, NUM)
        _cell(ws, r, 4, credit, NUM)
        r += 1
    _cell(ws, r, 2, "الإجمالى", bg=TOTAL, bold=True, border=TOTAL_BOX)
    _cell(ws, r, 3, f"=C{head}", NUM, bg=TOTAL, bold=True, border=TOTAL_BOX)
    _cell(ws, r, 4, f"=SUM(D{head + 3}:D{r - 1})", NUM, bg=TOTAL, bold=True, border=TOTAL_BOX)
    r += 1
    _cell(ws, r, 2, "فرق التقريب")
    _cell(ws, r, 3, f"=ROUND(C{r - 1}-D{r - 1},2)", NUM)

    _widths(ws, [6, 40] + [15] * 23)
    ws.freeze_panes = "C6"
    return {"sheet": ws.title, "total": total, "flat": flat_total}


def _summary(ws, months: List[Month], placed, refs, full: bool):
    _band(ws, 1, 8, "ملخص الشهور")
    _header(ws, 3, ["الشهر", "إجمالى الأجور", "ضريبة كسب العمل", "الضريبة الثابتة", "التأمينات الاجتماعية", "الصافى EGP", "ضرائب + تأمينات", "NET USD"])
    for i, (month, x, ref) in enumerate(zip(months, placed, refs)):
        r, q, total, flat = 4 + i, f"'{x['sheet']}'!", x["total"], x["flat"]
        gross, tax, ee, co, net, usd = ("I", "R", "K", "U", "V", "W") if full else ("C", "G", "F", "H", "I", "J")

        def plus(letter):
            return f"+{q}{letter}{flat}" if flat else ""

        values = [
            month.title,
            f"={q}{gross}{total}{plus('F')}",
            f"={q}{tax}{total}",
            f"={q}G{flat}" if flat else 0,
            f"={q}{ee}{total}+{q}{co}{total}{plus('J')}{plus('K')}",
            f"={q}{net}{total}{plus('H')}",
            f"=C{r}+D{r}+E{r}",
            f"={q}{usd}{total}" + (f"+ROUND(({q}H{flat}-{q}E{flat}*{ref['fx']})/{ref['fx']},0)+{q}E{flat}" if flat else ""),
        ]
        for c, value in enumerate(values, 1):
            _cell(ws, r, c, value, None if c == 1 else (INT if c == 8 else NUM), bg=ZEBRA if i % 2 else None, bold=c == 1)
    last = 3 + len(months)
    for c in range(1, 9):
        letter = get_column_letter(c)
        _cell(ws, last + 1, c, "الإجمالى" if c == 1 else f"=SUM({letter}4:{letter}{last})", None if c == 1 else (INT if c == 8 else NUM), bg=TOTAL, bold=True, border=TOTAL_BOX)
    _widths(ws, [22, 18, 18, 15, 20, 17, 19, 13])


# --------------------------------------------------------------------------- entry point

def build_payroll_workbook(db: Session, run_ids: List[int], variant: str) -> Tuple[bytes, str, int]:
    """Returns (xlsx bytes, file name, number of employee rows). Raises HTTPException for a request it cannot serve."""
    if variant not in VARIANTS:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Choose the simple or the full version.")
    runs = _load_runs(db, run_ids)

    employee_ids = [i for (i,) in db.query(PayrollLineDB.employee_id).filter(PayrollLineDB.payroll_run_id.in_([r.id for r in runs])).distinct()]
    names = {e.id: (e.legal_name_ar or e.legal_name or e.name) for e in db.query(EmployeeDB).filter(EmployeeDB.id.in_(employee_ids))}

    titles: Counter = Counter()
    months = []
    for run in runs:
        title = _title(run.period_label)
        titles[title] += 1
        months.append(_month(db, run, names, title if titles[title] == 1 else f"{title} ({titles[title]})"))

    versions = {r.version for m in months for r in m.progressive if r.version}
    tables = {
        s.id: (_f(s.tax_limit_p_egp), json.loads(s.brackets_json))
        for s in db.query(PayrollTaxSettingsDB).filter(PayrollTaxSettingsDB.id.in_(versions)).order_by(PayrollTaxSettingsDB.id)
    }

    wb = openpyxl.Workbook()
    summary = wb.active
    summary.title = SUMMARY_SHEET
    _page(summary)
    refs, spans = _settings(wb, months, tables)
    write_month = _full_month if variant == "full" else _simple_month
    placed = [write_month(wb, month, ref, tables, spans) for month, ref in zip(months, refs)]
    wb.move_sheet(SETTINGS_SHEET, offset=len(months))
    _summary(summary, months, placed, refs, variant == "full")

    output = io.BytesIO()
    wb.save(output)
    first, last = runs[0].period_label, runs[-1].period_label
    period = first if first == last else f"{first}-to-{last}"
    rows = sum(len(m.progressive) + len(m.flat) for m in months)
    return output.getvalue(), f"payroll-{period}-{variant}.xlsx", rows
