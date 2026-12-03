"""Draws the accountant sheet (D-067) from SheetData: summary grid, monthly ledger blocks, closing block.

Columns A-P are the accountant's own; Q-T (وارد) and U-X (منصرف) split EGP money by bank. B and D are formulas that
net those columns, so money moved between accounts counts in neither. Everything is generated: no template file.
A second tab, Review, lists what still needs a person.
"""
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from finance.accountant_sheet import labels
from finance.accountant_sheet.rows import SheetData
from finance.services.excel_exporter import sanitize_cell_value

HEADER_ROW = 18
OPENING_ROW = 20

FONT = "Arabic Transparent"
BODY = Font(name=FONT, size=10)
BOLD = Font(name=FONT, size=10, bold=True)
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
RIGHT = Alignment(horizontal="right", vertical="center")
THIN = Side(style="thin", color="808080")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

MONEY = '#,##0.00;-#,##0.00;0.00'
BLANK_ZERO = '#,##0.00;-#,##0.00;;@'


def _fill(color: str) -> PatternFill:
    return PatternFill("solid", fgColor=color)


HEAD_FILL = _fill("D9D9D9")
TOTAL_FILL = _fill("FFF2CC")
PENDING_FILL = _fill("FFFF00")
IN_FILLS = [_fill(c) for c in ("C6E0B4", "E2EFDA", "C6E0B4", "E2EFDA")]
OUT_FILLS = [_fill(c) for c in ("F8CBAD", "FCE4D6", "F8CBAD", "FCE4D6")]
IN_COLS = [17, 18, 19, 20]
OUT_COLS = [21, 22, 23, 24]

WIDTHS = {1: 14, 2: 17, 3: 18, 4: 17, 5: 18, 6: 14, 7: 13, 8: 48, 9: 13, 10: 13, 11: 19, 12: 20, 13: 16, 14: 18,
          15: 21, 16: 20}


def _cell(ws, row, col, value=None, *, fmt=None, font=BODY, fill=None, align=None, border=BOX):
    cell = ws.cell(row, col)
    if value is not None:
        cell.value = value
    cell.font, cell.border = font, border
    if fmt:
        cell.number_format = fmt
    if fill:
        cell.fill = fill
    if align:
        cell.alignment = align
    return cell


def _headers(ws):
    titles = {1: "التاريخ", 2: "وارد", 3: "رصيد", 4: "منصرف", 5: "تبويب", 6: "بيــــــــان", 9: "رقم ايصال وارد",
              10: "رقم قيد منصرف", 11: "وارد دولار", 12: "رصيد دولار", 13: "منصرف دولار", 14: "متبقي دولار (كاش)",
              15: "الرصيد الختامي الشهري (دولار)", 16: "الحالة الضريبية"}
    for col in range(1, 17):
        for row in (HEADER_ROW, HEADER_ROW + 1):
            _cell(ws, row, col, titles.get(col) if row == HEADER_ROW else None, font=BOLD, fill=HEAD_FILL, align=CENTER)
        if col not in (6, 7, 8):
            ws.merge_cells(start_row=HEADER_ROW, start_column=col, end_row=HEADER_ROW + 1, end_column=col)
    ws.merge_cells(start_row=HEADER_ROW, start_column=6, end_row=HEADER_ROW + 1, end_column=8)
    for columns, title, fills in ((IN_COLS, "وارد", IN_FILLS), (OUT_COLS, "منصرف", OUT_FILLS)):
        for index, (col, slot) in enumerate(zip(columns, labels.SLOTS)):
            _cell(ws, HEADER_ROW, col, title if index == 0 else None, font=BOLD, fill=fills[0], align=CENTER)
            _cell(ws, HEADER_ROW + 1, col, labels.SLOT_HEADERS[slot], font=BOLD, fill=fills[index], align=CENTER)
        ws.merge_cells(start_row=HEADER_ROW, start_column=columns[0], end_row=HEADER_ROW, end_column=columns[-1])


def _ledger_row(ws, row, previous, line):
    """One dated line (or an empty one that keeps a month's formulas in place)."""
    _cell(ws, row, 1, None, fmt="yyyy/mm/dd")
    _cell(ws, row, 2, f"=MAX(0,SUM(Q{row}:T{row})-SUM(U{row}:X{row}))", fmt=BLANK_ZERO)
    _cell(ws, row, 3, f"=C{previous}+B{row}-D{row}", fmt=MONEY)
    _cell(ws, row, 4, f"=MAX(0,SUM(U{row}:X{row})-SUM(Q{row}:T{row}))", fmt=BLANK_ZERO)
    for col in (5, 6, 7, 8, 9, 10, 16):
        _cell(ws, row, col, align=RIGHT)
    for col in (11, 13, 14, 15):
        _cell(ws, row, col, fmt=BLANK_ZERO)
    _cell(ws, row, 12, f"=L{previous}+K{row}-M{row}", fmt=MONEY)
    for columns, fills in ((IN_COLS, IN_FILLS), (OUT_COLS, OUT_FILLS)):
        for col, fill in zip(columns, fills):
            _cell(ws, row, col, fmt=BLANK_ZERO, fill=fill)
    ws.merge_cells(start_row=row, start_column=6, end_row=row, end_column=8)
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
    for col, value in ((5, line.category), (6, line.description), (10, line.voucher), (16, line.tax)):
        if value:
            ws.cell(row, col).value = sanitize_cell_value(value)
    if line.pending:
        for col in (5, 6, 16):
            ws.cell(row, col).fill = PENDING_FILL


def _date(text):
    from datetime import datetime

    return datetime.strptime(text[:10], "%Y-%m-%d")


def _ledger(ws, data: SheetData):
    """Writes the monthly blocks. Returns (month blocks as (first, last, total) rows, row numbers by line)."""
    row = OPENING_ROW
    _cell(ws, row, 1, "=B14-C14", fmt=BLANK_ZERO)  # spend that has no category yet
    _cell(ws, row, 3, data.opening_egp, fmt=MONEY, font=BOLD)
    _cell(ws, row, 12, data.opening_usd_bank, fmt=MONEY, font=BOLD)
    previous, row = row, row + 1
    blocks, placed = [], []
    for month in range(1, 13):
        lines = [ln for ln in data.lines if int(ln.date[5:7]) == month]
        first = row
        for line in lines or [None]:
            _ledger_row(ws, row, previous, line)
            if line is not None:
                placed.append((row, line))
            previous, row = row, row + 1
        last, total = row - 1, row
        for col in range(1, 25):
            _cell(ws, total, col, font=BOLD, fill=TOTAL_FILL)
        for col in (2, 4, 11, 13, *IN_COLS, *OUT_COLS):
            letter = get_column_letter(col)
            _cell(ws, total, col, f"=SUM({letter}{first}:{letter}{last})", fmt=MONEY, font=BOLD, fill=TOTAL_FILL)
        _cell(ws, total, 3, f"=B{total}-D{total}", fmt=MONEY, font=BOLD, fill=TOTAL_FILL)
        _cell(ws, total, 5, labels.MONTHS[month - 1], font=BOLD, fill=TOTAL_FILL, align=RIGHT)
        _cell(ws, total, 12, f"=K{total}-M{total}", fmt=MONEY, font=BOLD, fill=TOTAL_FILL)
        _cell(ws, total, 14, data.usd_cash_month_end[month - 1], fmt=MONEY, font=BOLD, fill=TOTAL_FILL)
        _cell(ws, total, 15, f"=L{last}+N{total}", fmt=MONEY, font=BOLD, fill=TOTAL_FILL)
        carry = total + 1
        _cell(ws, carry, 3, f"=C{last}", fmt=MONEY, font=BOLD)
        _cell(ws, carry, 12, f"=L{last}", fmt=MONEY, font=BOLD)
        blocks.append((first, last, total))
        previous, row = carry, carry + 1
    return blocks, placed


def _summary(ws, blocks):
    headers = {1: "الشهور", 2: "المصروفات", 3: "تبويب", 27: "الشهور", 28: "الايرادات", 29: "تبويب",
               34: "الشهور", 35: "وارد", 36: "منصرف", 37: "رصيد"}
    category_cols = list(range(4, 4 + len(labels.CATEGORIES)))
    revenue_cols = [30, 31, 32]
    headers.update(zip(category_cols, labels.CATEGORIES))
    headers.update(zip(revenue_cols, labels.REVENUE_CATEGORIES))
    for col in (*range(1, 33), *range(34, 38)):
        _cell(ws, 1, col, headers.get(col), font=BOLD, fill=HEAD_FILL, align=CENTER)

    for month, (first, last, total) in enumerate(blocks):
        row = 2 + month
        _cell(ws, row, 1, labels.MONTHS[month], font=BOLD)
        _cell(ws, row, 2, f"=D{total}", fmt=MONEY)
        _cell(ws, row, 3, f"=SUM(D{row}:Z{row})", fmt=MONEY)
        for col in category_cols:
            letter = get_column_letter(col)
            _cell(ws, row, col, f"=SUMIF($E${first}:$E${last},{letter}$1,$D${first}:$D${last})", fmt=BLANK_ZERO)
        _cell(ws, row, 27, labels.MONTHS[month], font=BOLD)
        _cell(ws, row, 28, f"=B{total}", fmt=MONEY)
        _cell(ws, row, 29, f"=SUM(AD{row}:AF{row})", fmt=MONEY)
        for col in revenue_cols:
            letter = get_column_letter(col)
            _cell(ws, row, col, f"=SUMIF($E${first}:$E${last},{letter}$1,$B${first}:$B${last})", fmt=BLANK_ZERO)

    _cell(ws, 14, 1, "الاجمالى", font=BOLD, fill=TOTAL_FILL)
    _cell(ws, 14, 27, "الاجمالى", font=BOLD, fill=TOTAL_FILL)
    for col in (2, 3, *category_cols, 28, 29, *revenue_cols):
        letter = get_column_letter(col)
        _cell(ws, 14, col, f"=SUM({letter}2:{letter}13)", fmt=MONEY, font=BOLD, fill=TOTAL_FILL)
    for row, title in ((15, "مستبعد"), (16, "صافي")):
        _cell(ws, row, 1, title, font=BOLD)
        _cell(ws, row, 2, f"=SUM(D{row}:Z{row})", fmt=MONEY)
        for col in category_cols:
            letter = get_column_letter(col)
            _cell(ws, row, col, 0 if row == 15 else f"={letter}14-{letter}15", fmt=BLANK_ZERO)
    _cell(ws, 17, 1, "م 7 %", font=BOLD)
    _cell(ws, 17, 2, "=B16*7%", fmt=MONEY)

    # running وارد / منصرف table, one month behind, as on the accountant's sheet
    _cell(ws, 2, 34, "رصيد", font=BOLD)
    _cell(ws, 2, 35, 0, fmt=MONEY)
    _cell(ws, 2, 36, 0, fmt=MONEY)
    _cell(ws, 2, 37, "=AI2-AJ2", fmt=MONEY)
    for month in range(12):
        row = 3 + month
        _cell(ws, row, 34, labels.MONTHS[month], font=BOLD)
        _cell(ws, row, 35, f"=AB{row - 1}", fmt=MONEY)
        _cell(ws, row, 36, f"=B{row - 1}", fmt=MONEY)
        _cell(ws, row, 37, f"=AK{row - 1}+AI{row}-AJ{row}", fmt=MONEY)
    _cell(ws, 15, 34, "اجمالى", font=BOLD, fill=TOTAL_FILL)
    _cell(ws, 15, 35, "=SUM(AI2:AI14)", fmt=MONEY, font=BOLD, fill=TOTAL_FILL)
    _cell(ws, 15, 36, "=SUM(AJ2:AJ14)", fmt=MONEY, font=BOLD, fill=TOTAL_FILL)
    _cell(ws, 15, 37, "=AI15-AJ15", fmt=MONEY, font=BOLD, fill=TOTAL_FILL)


def _closing(ws, blocks):
    first = blocks[0][0]
    _, last, total = blocks[-1]
    head, row = total + 3, total + 4
    for col, title in ((3, "EGP"), (4, "USD"), (15, labels.NON_TAXABLE), (16, labels.TAXABLE)):
        _cell(ws, head, col, title, font=BOLD, fill=HEAD_FILL, align=CENTER)
    _cell(ws, row, 2, "الرصيد الختامي", font=BOLD, fill=TOTAL_FILL)
    _cell(ws, row, 3, f"=C{last}", fmt=MONEY, font=BOLD, fill=TOTAL_FILL)
    _cell(ws, row, 4, f"=O{total}", fmt=MONEY, font=BOLD, fill=TOTAL_FILL)
    for col, label in ((15, labels.NON_TAXABLE), (16, labels.TAXABLE)):
        _cell(ws, row, col, f'=SUMIF($P${first}:$P${last},"{label}",$D${first}:$D${last})', fmt=MONEY, font=BOLD)
        letter = get_column_letter(col)
        _cell(ws, row + 1, col, f"=IF($B$14=0,0,{letter}{row}/$B$14)", fmt="0.0%")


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
        f"Lines on the sheet: {len(placed)}. Lines that need a person (highlighted yellow): {len(pending)}.",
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
    wb = Workbook()
    ws = wb.active
    ws.title = labels.SHEET_TITLE
    ws.sheet_view.rightToLeft = True
    for col in range(1, 38):
        ws.column_dimensions[get_column_letter(col)].width = WIDTHS.get(col, 13)
    _headers(ws)
    blocks, placed = _ledger(ws, data)
    _summary(ws, blocks)
    _closing(ws, blocks)
    _validations(ws, blocks[0][0], blocks[-1][1])
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A3
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToHeight = 0
    _review(wb, data, placed)
    stream = BytesIO()
    wb.save(stream)
    return stream.getvalue()
