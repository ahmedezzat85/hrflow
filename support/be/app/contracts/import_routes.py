"""The browser API of the spreadsheet import (CON-9a, 9b): the blank template, the preview, which saves nothing, and the
import.

The file travels inside the JSON body, so that no file name or client name is ever part of an address. Its content is
never logged.
"""
import base64
import datetime as dt
import hashlib
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from platform_kit.names import clean_name

from app.contracts.free_year import free_year_end
from app.contracts.import_file import MAX_BYTES, ImportFileError, read_sheet
from app.clients import api as clients
from app.contracts import import_save
from app.contracts.import_preview import BOUGHT_OTHERWISE, Preview, UnknownChoice, preview, seen_token
from app.contracts.import_rows import CAIRO, ImportRow, check_rows
from app.contracts.import_template import SITUATIONS, TITLES, build_template
from app.contracts.money import CURRENCIES
from app.service.sign_in import SignedIn, require_permission

WRITE = require_permission("contracts.agreement.write")
RELEASE = "contracts.cover.release"
EDIT_CLIENTS = "contracts.client.write"
READ_CLIENTS = "contracts.client.read"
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
    client: str | None  # where the row would be saved
    site: str | None
    file_client: str | None  # what the file says, when that differs
    file_site: str | None
    product: str | None
    situation: str | None
    situation_key: str | None  # the same, as a code the screen can test
    reference: str | None
    start_date: dt.date | None
    end_date: dt.date | None
    grace_end_date: dt.date | None
    currency: str | None
    amount: str | None  # exact, as text
    status: str
    problems: list[Problem]
    notes: list[str]


class Option(BaseModel):
    id: str
    name: str
    city: str | None
    # Only where another offered client has the same name and city:
    code: str | None = None
    added: dt.date | None = None
    sites: list[str] = Field(default_factory=list)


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
    seen: str  # sent back to import what was shown


class ImportRequest(PreviewRequest):
    id: str = Field(pattern=r"^[0-9a-f-]{36}$")  # made by the browser: a second press finds the first
    seen: str = Field(max_length=64)


class ImportAnswer(BaseModel):
    imported: int
    covered: int
    waiting_for_manager: int
    not_covered_yet: int
    not_covered_clients: list[str]
    already_here: int
    changed: int
    contracts_created: int
    without_contract: int


def _end(row: ImportRow) -> dt.date | None:
    """The end to show: what the file says; a free first year that gives none has its own."""
    omitted = row.end_date is None and not any(p.column == TITLES["end_date"] for p in row.problems)
    if row.situation == "free_first_year" and row.start_date and omitted:
        return free_year_end(row.start_date)
    return row.end_date


@router.get("/template", response_class=Response, responses={200: {"content": {XLSX: {}}}})
def template(_who: SignedIn = Depends(WRITE)):
    return Response(build_template(CURRENCIES), media_type=XLSX,
                    headers={"Content-Disposition": 'attachment; filename="contracts-import.xlsx"'})


def _options(found: Preview, may_read: bool) -> list[Choice]:
    """The clients to choose from. Without the right to see clients, each goes by the name in the file and, where
    there are several, the start of its ID; nothing else saved about it is sent."""
    answer = []
    for choice in found.choices:
        options = [Option(id=o.id, name=o.name if may_read else choice.name, city=o.city if may_read else None)
                   for o in choice.options]
        alike: dict[tuple, list[Option]] = defaultdict(list)
        for option in options:
            alike[clean_name(option.name), clean_name(option.city)].append(option)
        for group in (g for g in alike.values() if len(g) > 1):
            length = 8
            while len({o.id[:length] for o in group}) < len(group):
                length += 1
            for option in group:
                option.code = option.id[:length]
                if may_read and option.id in found.hints:
                    added, option.sites = found.hints[option.id]
                    option.added = added.astimezone(CAIRO).date()
        answer.append(Choice(key=choice.key, name=choice.name, rows=choice.rows, chosen=choice.chosen,
                             options=options))
    return answer


def _data(body: PreviewRequest) -> bytes:
    try:
        return base64.b64decode(body.file, validate=True)
    except ValueError:  # binascii.Error, and text that is not ASCII
        raise HTTPException(status_code=422, detail="This is not an Excel file (.xlsx).")


def _sheet(data: bytes) -> list:
    try:
        return read_sheet(data)
    except ImportFileError as problem:
        raise HTTPException(status_code=422, detail=str(problem))


@router.post("/preview", response_model=PreviewAnswer)
def check_file(body: PreviewRequest, request: Request, who: SignedIn = Depends(WRITE)):
    data = _data(body)
    rows = check_rows(_sheet(data), CURRENCIES, together=False)
    with request.app.state.sessions() as db:  # never committed
        try:
            found = preview(db, rows, body.choices, can_release=RELEASE in who.permissions)
        except UnknownChoice:
            raise HTTPException(status_code=409, detail="choices out of date")
    may_read = READ_CLIENTS in who.permissions  # else the rows keep the names of the file
    named = found.named if may_read else {f.row.number: (f.row.client, f.row.site) for f in found.rows}
    choices = _options(found, may_read)
    titles = {s.key: s.title for s in SITUATIONS}
    answer = [Row(number=f.row.number, client=(to := named[f.row.number])[0], site=to[1], product=f.row.product,
                  file_client=f.row.client if f.row.client != to[0] else None,
                  file_site=f.row.site if f.row.site != to[1] else None, grace_end_date=f.row.grace_end_date,
                  situation=titles.get(f.row.situation), situation_key=f.row.situation,
                  reference=f.row.reference, start_date=f.row.start_date,
                  end_date=_end(f.row), currency=f.row.currency,
                  amount=None if f.row.amount is None else str(f.row.amount), status=f.status,
                  problems=[Problem(column=p.column, message=p.message if may_read else p.plain or p.message)
                            for p in f.row.problems],
                  notes=f.notes if may_read else [n for n in f.notes if n != BOUGHT_OTHERWISE])
              for f in found.rows]
    counts: dict[str, int] = {}
    for row in answer:
        counts[row.status] = counts.get(row.status, 0) + 1
    return PreviewAnswer(
        rows=answer, counts=counts, seen=seen_token(found, hashlib.sha256(data).hexdigest(), body.choices),
        choices=choices)


@router.post("", response_model=ImportAnswer)
def import_file(body: ImportRequest, request: Request, who: SignedIn = Depends(WRITE)):
    data = _data(body)
    sheet = _sheet(data)
    with request.app.state.sessions() as db:
        try:
            result = import_save.run(db, body.id, hashlib.sha256(data).hexdigest(),
                            lambda: check_rows(sheet, CURRENCIES, together=False), body.choices, body.seen,
                            can_release=RELEASE in who.permissions,
                            can_edit_clients=EDIT_CLIENTS in who.permissions,
                            can_read_clients=READ_CLIENTS in who.permissions)
            db.commit()
        except (import_save.OutOfDate, UnknownChoice, clients.RecordChanged, clients.ProductRefused, StaleDataError,
                IntegrityError):
            raise HTTPException(status_code=409, detail="check again")
        except import_save.MayNotEditClients:
            raise HTTPException(status_code=403, detail="This file adds or fills in clients, sites or products, which "
                                                        "you may not do. Ask someone who can.")
        except import_save.HasErrors:
            raise HTTPException(status_code=422, detail="Some rows still have a problem.")
        return ImportAnswer(**result)
