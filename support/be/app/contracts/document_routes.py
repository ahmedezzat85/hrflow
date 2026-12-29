"""The browser API for a contract's signed file (CON-10). Seeing and opening it needs `contracts.agreement.read`;
adding a version needs `contracts.agreement.write` and the read right, as it answers with the list.

The file travels as the body of the request and its name in a header, so that neither is ever part of an address.
Opening is a POST: it is recorded, and only this service's own pages may ask.
"""
import datetime as dt
from typing import Literal
from urllib.parse import quote, unquote

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel

from app.contracts import documents
from app.service.sign_in import SignedIn, require_permission

READ = require_permission("contracts.agreement.read")
WRITE = require_permission("contracts.agreement.write")

router = APIRouter(prefix="/api/agreements")


class Document(BaseModel):
    id: str
    name: str
    size: int
    added_at: dt.datetime
    added_by: str | None
    state: Literal["waiting", "ready", "refused"]


class Documents(BaseModel):
    files: list[Document]  # newest first; the first is the signed file


def _files(request: Request):
    root = request.app.state.files_root
    if not root:
        raise HTTPException(status_code=503, detail="files cannot be stored here yet")
    return documents.files_for(documents.store_at(root), request.app.state.file_scanner)


async def _body(request: Request) -> bytes:
    """The body, read no further than one file may be long."""
    too_large = HTTPException(status_code=413, detail="too large")
    said = request.headers.get("content-length", "")
    if said.isdigit() and int(said) > documents.MOST_BYTES:
        raise too_large
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > documents.MOST_BYTES:
            raise too_large
    return bytes(data)


@router.get("/{agreement_id}/files", response_model=Documents)
def signed_files(agreement_id: str, request: Request, _who: SignedIn = Depends(READ)):
    with request.app.state.sessions() as db:
        try:
            return {"files": documents.listed(db, agreement_id)}
        except documents.UnknownFile:
            raise HTTPException(status_code=404, detail="not found")


@router.post("/{agreement_id}/files", response_model=Documents,
             openapi_extra={"requestBody": {"required": True, "content": {
                 "application/pdf": {"schema": {"type": "string", "format": "binary"}}}}})
def add_signed_file(agreement_id: str, request: Request,
                    no_patient_information: bool = Query(False),
                    x_file_name: str = Header("", max_length=2000),
                    who: SignedIn = Depends(WRITE), _read: SignedIn = Depends(READ),
                    data: bytes = Depends(_body)):
    if not no_patient_information:
        raise HTTPException(status_code=422, detail="not checked")
    files = _files(request)
    with request.app.state.sessions() as db:
        try:
            documents.add(db, files, agreement_id, unquote(x_file_name), data)
            db.commit()
            return {"files": documents.listed(db, agreement_id)}
        except documents.UnknownFile:
            raise HTTPException(status_code=404, detail="not found")
        except documents.Refused as refused:
            raise HTTPException(status_code=422, detail=refused.why)


@router.post("/{agreement_id}/files/{file_id}/open", response_class=Response,
             responses={200: {"content": {"application/pdf": {}}}})
def open_signed_file(agreement_id: str, file_id: str, request: Request, _who: SignedIn = Depends(READ)):
    files = _files(request)
    with request.app.state.sessions() as db:
        try:
            name, data = documents.open_file(db, files, agreement_id, file_id)
        except documents.UnknownFile:
            raise HTTPException(status_code=404, detail="not found")
        except documents.FileRefused as refused:
            detail = "waiting to be checked" if refused.status == 409 else refused.reason
            raise HTTPException(status_code=refused.status, detail=detail)
    return Response(data, media_type="application/pdf", headers={
        "Content-Disposition": f"attachment; filename=\"contract.pdf\"; filename*=UTF-8''{quote(name, safe='')}",
        "Cache-Control": "no-store"})
