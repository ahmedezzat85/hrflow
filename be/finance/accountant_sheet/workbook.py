"""Draws the accountant sheet (D-067) from SheetData: summary grid, monthly ledger blocks, closing block.

The look comes from template.xlsx: the cell styles, widths and heights of the accountant's own sheet, with no value
in it. Its `proto` tab holds one prototype row of each kind, which this module copies. Columns A-P are the
accountant's own; Q-T (وارد) and U-X (منصرف) split EGP money by bank. B and D are formulas that net those columns,
so money moved between accounts counts in neither. A second tab, Review, lists what still needs a person.
"""
from copy import copy
from datetime import datetime
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.filters import FilterColumn

from finance.accountant_sheet import labels
from finance.accountant_sheet.rows import SheetData
from finance.services.excel_exporter import sanitize_cell_value

TEMPLATE = Path(__file__).with_name("template.xlsx")

HEADER_ROW = 18
OPENING_ROW = 20

# prototype rows of the template's `proto` tab (rows 1-19 are the summary and the two header rows)
P_OPENING, P_LINE, P_USD_LINE, P_RECEIPT_LINE, P_TOTAL, P_CARRY, P_CLOSING = 20, 21, 22, 23, 24, 25, 26
CLOSING_ROWS = 7

CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
THIN = Side(style="thin", color="808080")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
BLANK_ZERO = '#,##0.00;-#,##0.00;;@'
MONEY = '#,##0.00;-#,##0.00;0.00'
NO_ZERO = '0.00;-0.00;;@'


def _fill(color: str) -> PatternFill:
    return PatternFill("solid", fgColor=color)


PENDING_FILL = _fill("F4B183")
IN_FILLS = [_fill(c) for c in ("C6E0B4", "E2EFDA", "C6E0B4", "E2EFDA")]
OUT_FILLS = [_fill(c) for c in ("F8CBAD", "FCE4D6", "F8CBAD", "FCE4D6")]
IN_COLS = [17, 18, 19, 20]
OUT_COLS = [21, 22, 23, 24]
BANK_WIDTH = 14


def _style_row(ws, proto, source: int, row: int, cols: int = 16):
    """Gives `row` the look of the template's prototype row `source`."""
    for col in range(1, cols + 1):
        ws.cell(row, col)._style = copy(proto.cell(source, col)._style)
    height = proto.row_dimensions[source].height
    if height:
        ws.row_dimensions[row].height = height


def _bank_cell(ws, row, col, value=None, *, fill, fmt=BLANK_ZERO, bold=False):
    """A cell of the added bank columns: the ledger's own font, with the group's colour."""
    cell = ws.cell(row, col)
    cell._style = copy(ws.cell(row, 4)._style)
    font = copy(cell.font)
    cell.font = Font(name=font.name, size=11 if not bold else 12, bold=True)
    cell.fill, cell.border, cell.number_format, cell.alignment = fill, BOX, fmt, CENTER
    if value is not None:
        cell.value = value


def _headers(ws, proto):
    titles = {1: "التاريخ", 2: "وارد", 3: "رصيد", 4: "منصرف", 5: "تبويب", 6: "بيــــــــان", 9: "رقم ايصال وارد",
              10: "رقم قيد منصرف", 11: "وارد دولار", 12: "رصيد دولار", 13: "منصرف دولار", 14: "متبقي دولار (كاش)",
              15: "الرصيد الختامي الشهري (دولار)", 16: "الحالة الضريبية"}
    for row in (HEADER_ROW, HEADER_ROW + 1):
        _style_row(ws, proto, row, row)
    for col, title in titles.items():
        ws.cell(HEADER_ROW, col).value = title
    for col in range(1, 17):
        if col not in (6, 7, 8):
            ws.merge_cells(start_row=HEADER_ROW, start_column=col, end_row=HEADER_ROW + 1, end_column=col)
    ws.merge_cells(start_row=HEADER_ROW, start_column=6, end_row=HEADER_ROW + 1, end_column=8)
    for columns, title, fills in ((IN_COLS, "وارد", IN_FILLS), (OUT_COLS, "منصرف", OUT_FILLS)):
        for index, (col, slot) in enumerate(zip(columns, labels.SLOTS)):
            _bank_cell(ws, HEADER_ROW, col, title if index == 0 else None, fill=fills[0], bold=True)
            _bank_cell(ws, HEADER_ROW + 1, col, labels.SLOT_HEADERS[slot], fill=fills[index], bold=True)
        ws.merge_cells(start_row=HEADER_ROW, start_column=columns[0], end_row=HEADER_ROW, end_column=columns[-1])


def _line_style(line) -> int:
    if line is None:
        return P_LINE
    if line.description.startswith("فاتورة رقم"):
        return P_RECEIPT_LINE
    if (line.usd_in or line.usd_out) and not (line.egp_in or line.egp_out):
        return P_USD_LINE
    return P_LINE


def _ledger_row(ws, proto, row, previous, line):
    """One dated line (or an empty one that keeps a month's formulas in place)."""
    _style_row(ws, proto, _line_style(line), row)
    ws.cell(row, 2).value = f"=MAX(0,SUM(Q{row}:T{row})-SUM(U{row}:X{row}))"
    ws.cell(row, 3).value = f"=C{previous}+B{row}-D{row}"
    ws.cell(row, 4).value = f"=MAX(0,SUM(U{row}:X{row})-SUM(Q{row}:T{row}))"
    ws.cell(row, 12).value = f"=L{previous}+K{row}-M{row}"
    for columns, fills in ((IN_COLS, IN_FILLS), (OUT_COLS, OUT_FILLS)):
        for col, fill in zip(columns, fills):
            _bank_cell(ws, row, col, fill=fill)
    ws.merge_cells(start_row=row, start_column=6, end_row=row, end_column=8)
    for col in (2, 4):
        ws.cell(row, col).number_format = NO_ZERO  # an empty side stays empty, as when typed by hand
    description = ws.cell(row, 6)
    alignment = copy(description.alignment)
    # right to left, so Arabic with English bank names reads in order; exchange lines "(amount @ rate) تحويل"
    # are left to right on the accountant's sheet
    alignment.readingOrder = 1 if line is not None and line.description.startswith("(") else 2
    description.alignment = alignment
    if line is None:
        return
    ws.cell(row, 1).value = _date(line.date)
    for amounts, columns in ((line.egp_in, IN_COLS), (line.egp_out, OUT_COLS)):
        for slot, amount in amounts.items():
            ws.cell(row, columns[labels.SLOTS.index(slot)]).value = amount
    if line.usd_in:
        ws.cell(row, 11).value = line.usd_in
    if line.usd_out:
        ws.cell(row, 13).value = line.usd_out
    if line.voucher:
        ws.cell(row, 10).value = int(line.voucher) if line.voucher.isdigit() else sanitize_cell_value(line.voucher)
    for col, value in ((5, line.category), (6, line.description), (16, line.tax)):
        if value:
            ws.cell(row, col).value = sanitize_cell_value(value)
    if line.pending:
        ws.cell(row, 5).fill = PENDING_FILL


def _date(text):
    return datetime.strptime(text[:10], "%Y-%m-%d")


def _ledger(ws, proto, data: SheetData):
    """Writes the monthly blocks. Returns (month blocks as (first, last, total) rows, row numbers by line)."""
    row = OPENING_ROW
    _style_row(ws, proto, P_OPENING, row)
    ws.cell(row, 1).value = "=B14-C14"  # spend that has no category yet
    ws.cell(row, 3).value = data.opening_egp
    ws.cell(row, 12).value = data.opening_usd_bank
    previous, row = row, row + 1
    blocks, placed = [], []
    for month in range(1, 13):
        lines = [ln for ln in data.lines if int(ln.date[5:7]) == month]
        first = row
        for line in lines or [None]:
            _ledger_row(ws, proto, row, previous, line)
            if line is not None:
                placed.append((row, line))
            previous, row = row, row + 1
        last, total = row - 1, row
        _style_row(ws, proto, P_TOTAL, total)
        ws.merge_cells(start_row=total, start_column=6, end_row=total, end_column=8)
        for col in (2, 4, 11, 13):
            letter = get_column_letter(col)
            ws.cell(total, col).value = f"=SUM({letter}{first}:{letter}{last})"
        for columns, fills in ((IN_COLS, IN_FILLS), (OUT_COLS, OUT_FILLS)):
            for col, fill in zip(columns, fills):
                letter = get_column_letter(col)
                _bank_cell(ws, total, col, f"=SUM({letter}{first}:{letter}{last})", fill=fill, fmt=MONEY, bold=True)
        ws.cell(total, 3).value = f"=B{total}-D{total}"
        ws.cell(total, 5).value = labels.MONTHS[month - 1]
        ws.cell(total, 12).value = f"=K{total}-M{total}"
        ws.cell(total, 14).value = data.usd_cash_month_end[month - 1]
        ws.cell(total, 15).value = f"=L{last}+N{total}"
        blocks.append((first, last, total))
        if month == 12:
            break  # the closing block follows December; there is no next month to carry into
        carry = total + 1
        _style_row(ws, proto, P_CARRY, carry)
        ws.cell(carry, 3).value = f"=C{last}"
        ws.cell(carry, 12).value = f"=L{last}"
        previous, row = carry, carry + 1
    return blocks, placed


def _summary(ws, proto, blocks):
    for row in range(1, 18):
        _style_row(ws, proto, row, row, cols=37)
    for row in range(2, 14):
        ws.row_dimensions[row].hidden = True  # the month rows are kept folded, as the accountant keeps them
    headers = {1: "الشهور", 2: "المصروفات", 3: "تبويب", 27: "الشهور", 28: "الايرادات", 29: "تبويب",
               34: "الشهور", 35: "وارد", 36: "منصرف", 37: "رصيد"}
    category_cols = list(range(4, 4 + len(labels.CATEGORIES)))
    revenue_cols = [30, 31, 32]
    headers.update(zip(category_cols, labels.CATEGORIES))
    headers.update(zip(revenue_cols, labels.REVENUE_CATEGORIES))
    for col, title in headers.items():
        ws.cell(1, col).value = title

    for month, (first, last, total) in enumerate(blocks):
        row = 2 + month
        ws.cell(row, 1).value = labels.MONTHS[month]
        ws.cell(row, 2).value = f"=D{total}"
        ws.cell(row, 3).value = f"=SUM(D{row}:Z{row})"
        for col in category_cols:
            letter = get_column_letter(col)
            ws.cell(row, col).value = f"=SUMIF($E${first}:$E${last},{letter}$1,$D${first}:$D${last})"
        ws.cell(row, 27).value = labels.MONTHS[month]
        ws.cell(row, 28).value = f"=B{total}"
        ws.cell(row, 29).value = f"=SUM(AD{row}:AF{row})"
        for col in revenue_cols:
            letter = get_column_letter(col)
            ws.cell(row, col).value = f"=SUMIF($E${first}:$E${last},{letter}$1,$B${first}:$B${last})"

    ws.cell(14, 1).value = ws.cell(14, 27).value = "الاجمالى"
    for col in (2, 3, *category_cols, 28, 29, *revenue_cols):
        letter = get_column_letter(col)
        ws.cell(14, col).value = f"=SUM({letter}2:{letter}13)"
    for row, title in ((15, "مستبعد"), (16, "صافي")):
        ws.cell(row, 1).value = title
        ws.cell(row, 2).value = f"=SUM(D{row}:Z{row})"
        for col in category_cols:
            letter = get_column_letter(col)
            ws.cell(row, col).value = 0 if row == 15 else f"={letter}14-{letter}15"
    ws.cell(17, 1).value = "م 7 %"
    ws.cell(17, 2).value = "=B16*7%"

    # running وارد / منصرف table, one month behind, as on the accountant's sheet
    ws.cell(2, 34).value = "رصيد"
    ws.cell(2, 35).value = ws.cell(2, 36).value = 0
    ws.cell(2, 37).value = "=AI2-AJ2"
    for month in range(12):
        row = 3 + month
        ws.cell(row, 34).value = labels.MONTHS[month]
        ws.cell(row, 35).value = f"=AB{row - 1}"
        ws.cell(row, 36).value = f"=B{row - 1}"
        ws.cell(row, 37).value = f"=AK{row - 1}+AI{row}-AJ{row}"
    ws.cell(15, 34).value = "اجمالى"
    ws.cell(15, 35).value = "=SUM(AI2:AI14)"
    ws.cell(15, 36).value = "=SUM(AJ2:AJ14)"
    ws.cell(15, 37).value = "=AI15-AJ15"


def _closing(ws, proto, blocks):
    first = blocks[0][0]
    _, last, total = blocks[-1]
    for offset in range(CLOSING_ROWS):
        _style_row(ws, proto, P_CLOSING + offset, total + 1 + offset)
    head, row = total + 3, total + 4
    for col, title in ((3, "EGP"), (4, "USD"), (15, labels.NON_TAXABLE), (16, labels.TAXABLE)):
        ws.cell(head, col).value = title
    ws.cell(row, 2).value = "الرصيد الختامي"
    ws.cell(row, 3).value = f"=C{last}"
    ws.cell(row, 4).value = f"=O{total}"
    for col, label in ((15, labels.NON_TAXABLE), (16, labels.TAXABLE)):
        ws.cell(row, col).value = f'=SUMIF($P${first}:$P${last},"{label}",$D${first}:$D${last})'
        letter = get_column_letter(col)
        ws.cell(row + 1, col).value = f"=IF($B$14=0,0,{letter}{row}/$B$14)"


def _validations(ws, first, last):
    categories = DataValidation(type="list", formula1=f"$D$1:${get_column_letter(3 + len(labels.CATEGORIES))}$1",
                                allow_blank=True)
    tax = DataValidation(type="list", formula1=f'"{labels.TAXABLE},{labels.NON_TAXABLE}"', allow_blank=True)
    categories.add(f"E{first}:E{last}")
    tax.add(f"P{first}:P{last}")
    ws.add_data_validation(categories)
    ws.add_data_validation(tax)


def _review(wb, data: SheetData, placed):
    ws = wb.create_sheet("Review")
    pending = [(row, line) for row, line in placed if line.pending]
    notes = [
        f"Year {data.year}. Draft: check it before sharing.",
        f"Opening balances come from HRFlow: EGP {data.opening_egp:,.2f}; USD banks {data.opening_usd_bank:,.2f}.",
        f"Lines on the sheet: {len(placed)}. Lines that need a person (orange category cell): {len(pending)}.",
        *data.notes,
    ]
    for text in notes:
        ws.append([text])
    ws.append([])
    ws.append(["Sheet row", "Date", "What is missing", "Description"])
    for cell in ws[ws.max_row]:
        cell.font = Font(bold=True)
    for row, line in pending:
        ws.append([row, line.date, ", ".join(line.pending), sanitize_cell_value(line.description)])
    for letter, width in (("A", 11), ("B", 12), ("C", 45), ("D", 60)):
        ws.column_dimensions[letter].width = width


def build_workbook(data: SheetData) -> bytes:
    wb = load_workbook(TEMPLATE)
    proto = wb["proto"]
    ws = wb.create_sheet(labels.SHEET_TITLE)
    ws.sheet_view.rightToLeft = True
    ws.sheet_view.zoomScale = proto.sheet_view.zoomScale
    for col in range(1, 38):
        letter = get_column_letter(col)
        width = proto.column_dimensions[letter].width if letter in proto.column_dimensions else None
        ws.column_dimensions[letter].width = BANK_WIDTH if col in (*IN_COLS, *OUT_COLS) else (width or 13)
    _headers(ws, proto)
    blocks, placed = _ledger(ws, proto, data)
    _summary(ws, proto, blocks)
    _closing(ws, proto, blocks)
    first, last = blocks[0][0], blocks[-1][1]
    _validations(ws, first, last)
    for formatting in proto.conditional_formatting:  # the green / red tax status colours
        for rule in formatting.rules:
            ws.conditional_formatting.add(f"P{first}:P{last}", copy(rule))
    ws.auto_filter.ref = f"A{HEADER_ROW + 1}:K{blocks[-1][2]}"
    ws.auto_filter.filterColumn = [FilterColumn(colId=col, showButton=False) for col in (5, 6)]  # inside F:H
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A3
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToHeight = 0
    wb.remove(proto)
    _review(wb, data, placed)
    wb.active = 0
    stream = BytesIO()
    wb.save(stream)
    return stream.getvalue()
