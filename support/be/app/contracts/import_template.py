"""The columns and situations of the import spreadsheet (CON-9a), and the blank template to download.

One row per site and product. The reader (`import_file.py`) and the checks (`import_rows.py`) use the names here.
"""
from dataclasses import dataclass
from io import BytesIO
from typing import Sequence

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.worksheet.datavalidation import DataValidation

SHEET = "Contracts"
HELP_SHEET = "How to fill"
MAX_ROWS = 2000


@dataclass(frozen=True)
class Column:
    key: str
    title: str
    help: str
    kind: str = "text"  # text, date or amount


COLUMNS = (
    Column("client", "Client", "Required."),
    Column("site", "Site", "Required. For a client with one place, for example: Main site."),
    Column("product", "Product", "Required. The product's name as in HRFlow."),
    Column("bought_through", "Bought through", "The distributor. Empty when the client bought directly."),
    Column("billed_to", "Billed to", "Who pays. Empty: the distributor, or else the client."),
    Column("contract_reference", "Contract reference",
           "Required for yearly contracts. Rows of one client with the same reference become one contract."),
    Column("situation", "Situation", "Required. Choose from the list."),
    Column("start_date", "Start date", "A date. Typed as text, the day comes first: 01/07/2026 is 1 July.", "date"),
    Column("end_date", "End date", "The last day of cover.", "date"),
    Column("currency", "Currency", "Required when there is an amount."),
    Column("amount", "Amount", "Price of this row, before tax, at most two decimals.", "amount"),
    Column("reference", "Invoice or payment reference", "The HRFlow invoice number, or the outside reference."),
    Column("amount_paid", "Amount paid", "For an invoice that is not fully paid.", "amount"),
    Column("paid_date", "Paid date", "For a row paid outside HRFlow.", "date"),
    Column("grace_end_date", "Grace end date", "For an expired row in grace: at most 30 days after the end date.", "date"),
    Column("release_early", "Release early", "Yes to start cover before payment. Empty otherwise."),
    Column("reason", "Reason", "Required for release early, grace, cloud and free cover."),
)
TITLES = {column.key: column.title for column in COLUMNS}


@dataclass(frozen=True)
class Situation:
    key: str
    title: str
    needs: str


SITUATIONS = (
    Situation("hrflow_invoice", "Invoice is in HRFlow",
              "Start and end date, and the invoice number. Not covered until the invoice is matched or released."),
    Situation("paid_outside", "Paid outside HRFlow", "Start and end date, amount, reference and paid date."),
    Situation("part_paid", "Invoiced, not fully paid", "Start and end date, amount, reference and amount paid."),
    Situation("grace", "Expired, in grace", "Start and end date of the ended year, amount, grace end date and reason."),
    Situation("not_invoiced", "Not invoiced yet", "Start and end date, and amount."),
    Situation("cloud", "Cloud subscription", "Start date and reason. No price."),
    Situation("free_first_year", "Free first year", "Start date (the installation date). No price."),
    Situation("free", "Free, by our decision", "Reason. No price."),
)


def build_template(currencies: Sequence[str]) -> bytes:
    """A blank spreadsheet with the columns, lists to choose from, and a sheet that explains them."""
    book = Workbook()
    sheet = book.active
    sheet.title = SHEET
    sheet.append([column.title for column in COLUMNS])
    sheet.freeze_panes = "A2"
    for index, column in enumerate(COLUMNS):
        letter = sheet.cell(1, index + 1).column_letter
        sheet.cell(1, index + 1).font = Font(bold=True)
        sheet.column_dimensions[letter].width = 34 if column.key in ("client", "product", "reason") else 22
        # The format of the whole column, without making 2,000 styled cells.
        sheet.column_dimensions[letter].number_format = {"date": "yyyy-mm-dd", "amount": "#,##0.00"}.get(column.kind, "@")

    help_sheet = book.create_sheet(HELP_SHEET)
    help_sheet.append(["One row for each site and product. No patient information anywhere in this file."])
    help_sheet.append([f"At most {MAX_ROWS:,} rows. Type values; formulas are refused."])
    help_sheet.append([])
    help_sheet.append(["Column", "What to type"])
    for column in COLUMNS:
        help_sheet.append([column.title, column.help])
    help_sheet.append([])
    help_sheet.append(["Situation", "What the row needs"])
    first = help_sheet.max_row + 1
    for situation in SITUATIONS:
        help_sheet.append([situation.title, situation.needs])
    help_sheet.column_dimensions["A"].width = 32
    help_sheet.column_dimensions["B"].width = 100
    for row in help_sheet.iter_rows(min_row=5, min_col=2, max_col=2):
        row[0].alignment = Alignment(wrap_text=True, vertical="top")

    choices = {
        "situation": f"'{HELP_SHEET}'!$A${first}:$A${help_sheet.max_row}",
        "currency": f'"{",".join(currencies)}"',
        "release_early": '"Yes"',
    }
    for index, column in enumerate(COLUMNS):
        if column.key in choices:
            letter = sheet.cell(1, index + 1).column_letter
            rule = DataValidation(type="list", formula1=choices[column.key], allow_blank=True, showErrorMessage=True)
            rule.add(f"{letter}2:{letter}{MAX_ROWS + 1}")
            sheet.add_data_validation(rule)

    out = BytesIO()
    book.save(out)
    return out.getvalue()
