"""Safe reading of an uploaded import spreadsheet (CON-9a): values only, with limits. Nothing is saved or logged.

The file is not trusted. Its size, its unpacked size and its rows are limited before and while it is read, XML is read
with `defusedxml` (openpyxl uses it when installed), external links are not followed and formulas are never worked out.
"""
import zipfile
from dataclasses import dataclass
from io import BytesIO

from openpyxl import load_workbook

from platform_kit.names import clean_name

from app.contracts.import_template import COLUMNS, MAX_ROWS, SHEET

MAX_BYTES = 5 * 1024 * 1024
MAX_UNPACKED_BYTES = 30 * 1024 * 1024  # a full template of 2,000 rows unpacks to about 2 MB
MAX_PARTS = 200
MAX_SHEET_ROWS = 10_000  # empty formatted rows count here, not against MAX_ROWS
MAX_SHEET_COLUMNS = 60


class ImportFileError(ValueError):
    """The file as a whole cannot be used. The message is safe to show and holds nothing from the file."""


@dataclass(frozen=True)
class Formula:
    """A cell that holds a formula. Its text is dropped: it is never shown or worked out."""


@dataclass(frozen=True)
class ErrorValue:
    """A cell that holds an Excel error, such as #N/A. It is not text."""


@dataclass(frozen=True)
class SheetRow:
    number: int  # the row's number in the spreadsheet
    cells: dict[str, object]  # column key to value: str, int, float, bool, date, datetime, Formula, ErrorValue; empty cells are left out


def read_sheet(data: bytes) -> list[SheetRow]:
    """The filled rows under the headings of the `Contracts` sheet (or of the first sheet)."""
    if len(data) > MAX_BYTES:
        raise ImportFileError("The file is larger than 5 MB.")
    _check_packed(data)
    try:
        book = load_workbook(BytesIO(data), read_only=True, data_only=False, keep_links=False)
        try:
            return _rows(book[SHEET] if SHEET in book.sheetnames else book.worksheets[0])
        finally:
            book.close()
    except ImportFileError:
        raise
    except Exception:  # a damaged file fails in many ways; their messages can quote its content
        raise ImportFileError("The file cannot be read. Save it again as an Excel file (.xlsx).") from None


def _check_packed(data: bytes) -> None:
    try:
        with zipfile.ZipFile(BytesIO(data)) as packed:
            parts = packed.infolist()
    except Exception:
        raise ImportFileError("This is not an Excel file (.xlsx).") from None
    # zipfile never gives more bytes than a part declares, so the declared sizes bound what is unpacked.
    if len(parts) > MAX_PARTS or sum(part.file_size for part in parts) > MAX_UNPACKED_BYTES:
        raise ImportFileError("The file unpacks to more than is allowed.")
    if any(part.flag_bits & 0x1 for part in parts):
        raise ImportFileError("The file is protected with a password.")


def _rows(sheet) -> list[SheetRow]:
    sheet.reset_dimensions()  # do not believe the size the file says it has
    keys: list[str | None] = []
    found: list[SheetRow] = []
    for number, cells in enumerate(sheet.iter_rows(max_col=MAX_SHEET_COLUMNS), start=1):
        if number > MAX_SHEET_ROWS:
            raise ImportFileError("The sheet has rows far below the data. Delete the empty rows and save it again.")
        markers = {"f": Formula, "e": ErrorValue}
        values = [markers[cell.data_type]() if cell.data_type in markers else cell.value for cell in cells]
        values = [None if isinstance(v, str) and not v.strip() else v for v in values]
        if number == 1:
            keys = _headings(values)
            continue
        if all(value is None for value in values):
            continue
        if len(found) == MAX_ROWS:
            raise ImportFileError(f"The file has more than {MAX_ROWS:,} rows.")
        if any(value is not None and (i >= len(keys) or keys[i] is None) for i, value in enumerate(values)):
            raise ImportFileError(f"Row {number} has a value in a column with no heading.")
        found.append(SheetRow(number, {key: value for key, value in zip(keys, values) if key and value is not None}))
    if not keys:
        raise ImportFileError("The sheet is empty. Start from the template.")
    if not found:
        raise ImportFileError("There are no rows under the headings.")
    return found


def _headings(values: list[object]) -> list[str | None]:
    by_title = {clean_name(column.title): column.key for column in COLUMNS}
    keys: list[str | None] = []
    for value in values:
        key = None
        if value is not None:
            key = by_title.get(clean_name(value)) if isinstance(value, str) else None
            if key is None or key in keys:
                raise ImportFileError("The first row has a heading that is unknown or repeated. Start from the template.")
        keys.append(key)
    missing = [column.title for column in COLUMNS if column.key not in keys]
    if missing:
        raise ImportFileError(f"Columns are missing: {', '.join(missing)}.")
    return keys
