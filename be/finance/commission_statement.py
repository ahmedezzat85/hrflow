"""
be/finance/commission_statement.py
The Excel statement of one salesperson's commissions for one period (Analytics, D-068). Every text cell goes through
the formula-injection defence; currencies are totalled separately and never converted (D-026).
"""
from typing import Any

import openpyxl

from finance.services.excel_exporter import (
    CELL_FONT, HEADER_ALIGN, HEADER_FILL, HEADER_FONT, NUM_FORMAT_CURRENCY, THIN_BORDER, TOTAL_BORDER, TOTAL_FONT,
    _auto_fit_columns, _save_workbook_to_bytes, sanitize_cell_value, write_standard_metadata_header,
)

HEADERS = ["Invoice", "Customer", "Fully paid on", "Currency", "Net before VAT", "Rate %", "Commission", "Status"]
_MONEY_COLUMNS = {5, 7}


def build_statement_xlsx(period: Any, requested_by: str, generated_at: str) -> bytes:
    """`period` is a CommissionStatementPeriod."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Commission statement"
    row = write_standard_metadata_header(
        ws, f"Commission statement: {period.salesperson_name}",
        {"period": f"{period.label} ({period.period_start} to {period.period_end})", "generated_at": generated_at, "requesting_user": requested_by},
    )

    def write(values, font=CELL_FONT, money=_MONEY_COLUMNS, border=None):
        nonlocal row
        for col, value in enumerate(values, start=1):
            cell = ws.cell(row=row, column=col, value=sanitize_cell_value(value))
            cell.font = font
            if col in money and isinstance(value, (int, float)):
                cell.number_format = NUM_FORMAT_CURRENCY
            if border:
                cell.border = border
        row += 1

    for col, header in enumerate(HEADERS, start=1):
        cell = ws.cell(row=row, column=col, value=header)
        cell.fill, cell.font, cell.alignment, cell.border = HEADER_FILL, HEADER_FONT, HEADER_ALIGN, THIN_BORDER
    row += 1
    for line in period.lines:
        write([line.invoice_number, line.customer_name, line.earned_date, line.currency, float(line.base_amount),
               float(line.rate), float(line.amount), "Paid" if line.settlement_id else "Not paid"])
    row += 1
    for total in period.totals:
        write(["Total", "", "", total.currency, float(total.base_amount), "", float(total.amount)], font=TOTAL_FONT, border=TOTAL_BORDER)
    for settlement in period.settlements:
        write([f"Paid on {settlement.settled_date}" + (f", reference {settlement.reference}" if settlement.reference else "")], money=set())
    _auto_fit_columns(ws)
    return _save_workbook_to_bytes(wb)
