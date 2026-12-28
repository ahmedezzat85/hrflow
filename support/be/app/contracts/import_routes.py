"""The browser API of the spreadsheet import (CON-9a): the blank template and the preview. Nothing is saved.

The file travels inside the JSON body, so that no file name or client name is ever part of an address. Its content is
never logged.
"""
import base64
import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.contracts.import_file import MAX_BYTES, ImportFileError, read_sheet
from app.contracts.import_preview import UnknownChoice, preview
from app.contracts.import_rows import check_rows
from app.contracts.import_template import SITUATIONS, build_template
from app.contracts.money import CURRENCIES
from app.service.sign_in import SignedIn, require_permission

WRITE = require_permission("contracts.agreement.write")
RELEASE = "contracts.cover.release"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

router = APIRouter(prefix="/api/contracts/import")


class PreviewRequest(BaseModel):
    file: str = Field(max_length=(MAX_BYTES + 2) // 3 * 4)  # the spreadsheet in base64
    choices: dict[str, str] = Field(default_factory=dict, max_length=6000)  # name key to a client id or "new"


class Problem(BaseModel):
    column: str | None
    message: str


class Row(BaseModel):
    number: int
    client: str | None
    site: str | None
    product: str | None
    situation: str | None
    reference: str | None
    start_date: dt.date | None
    end_date: dt.date | None
    currency: str | None
    amount: str | None  # exact, as text
    status: str
    problems: list[Problem]
    notes: list[str]


class Option(BaseModel):
    id: str
    name: str
    city: str | None


class Choice(BaseModel):
    key: str
    name: str
    rows: list[int]
    options: list[Option]
    chosen: str | None


class PreviewAnswer(BaseModel):
    rows: list[Row]
    choices: list[Choice]
    counts: dict[str, int]  # how many rows have each status


@router.get("/template", response_class=Response, responses={200: {"content": {XLSX: {}}}})
def template(_who: SignedIn = Depends(WRITE)):
    return Response(build_template(CURRENCIES), media_type=XLSX,
                    headers={"Content-Disposition": 'attachment; filename="contracts-import.xlsx"'})


@router.post("/preview", response_model=PreviewAnswer)
def check_file(body: PreviewRequest, request: Request, who: SignedIn = Depends(WRITE)):
    try:
        data = base64.b64decode(body.file, validate=True)
    except ValueError:  # binascii.Error, and text that is not ASCII
        raise HTTPException(status_code=422, detail="This is not an Excel file (.xlsx).")
    try:
        rows = check_rows(read_sheet(data), CURRENCIES, together=False)
    except ImportFileError as problem:
        raise HTTPException(status_code=422, detail=str(problem))
    with request.app.state.sessions() as db:  # never committed
        try:
            found = preview(db, rows, body.choices, can_release=RELEASE in who.permissions)
        except UnknownChoice:
            raise HTTPException(status_code=409, detail="choices out of date")
    titles = {s.key: s.title for s in SITUATIONS}
    answer = [Row(number=f.row.number, client=f.row.client, site=f.row.site, product=f.row.product,
                  situation=titles.get(f.row.situation), reference=f.row.reference, start_date=f.row.start_date,
                  end_date=f.row.end_date, currency=f.row.currency,
                  amount=None if f.row.amount is None else str(f.row.amount), status=f.status,
                  problems=[Problem(column=p.column, message=p.message) for p in f.row.problems], notes=f.notes)
              for f in found.rows]
    counts: dict[str, int] = {}
    for row in answer:
        counts[row.status] = counts.get(row.status, 0) + 1
    return PreviewAnswer(
        rows=answer, counts=counts,
        choices=[Choice(key=c.key, name=c.name, rows=c.rows, chosen=c.chosen,
                        options=[Option(id=o.id, name=o.name, city=o.city) for o in c.options])
                 for c in found.choices])
