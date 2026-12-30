"""The browser API of a ticket's files (TKT-6). Attaching needs `desk.ticket.write`, opening `desk.ticket.read`,
deleting for good `desk.file.purge` and the read right. Each answers with the thread, or with the file.

The file travels as the body of the request and its name in a header, so that neither is ever part of an address.
Opening is a POST: it is recorded, and only this service's own pages may ask.
"""
import uuid
from typing import Literal
from urllib.parse import quote, unquote

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import Field, field_validator

from platform_kit.storage import LocalFolderStore

from app.desk import files as ticket_files
from app.desk.models_tickets import CLIENT_SIDE
from app.desk.thread_routes import Thread, _thread, _thread_answer
from app.desk.ticket_routes import READ, WRITE, _known
from app.service.api import Storable
from app.service.sign_in import SignedIn, require_permission

PURGE = require_permission("desk.file.purge")

router = APIRouter(prefix="/api/desk/tickets/{ticket_id}/files")


class PurgeFile(Storable):
    reason: str = Field(max_length=1000)

    @field_validator("reason")
    @classmethod
    def _written(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("a reason is needed")
        return value.strip()


def _files(request: Request):
    root = request.app.state.files_root
    if not root:
        raise HTTPException(status_code=503, detail="files cannot be stored here yet")
    return ticket_files.files_for(LocalFolderStore(root), request.app.state.file_scanner)


async def _body(request: Request) -> bytes:
    """The body, read no further than one file may be long."""
    too_large = HTTPException(status_code=413, detail="too large")
    said = request.headers.get("content-length", "")
    if said.isdigit() and int(said) > ticket_files.MOST_BYTES:
        raise too_large
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > ticket_files.MOST_BYTES:
            raise too_large
    return bytes(data)


@router.post("", response_model=Thread,
             openapi_extra={"requestBody": {"required": True, "content": {
                 "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}}}})
def attach_file(ticket_id: str, request: Request,
                id: uuid.UUID = Query(),  # of the thread entry, made by the browser
                channel: Literal["client", "team"] = Query(),
                direction: Literal["in", "out"] | None = Query(None),
                no_patient_details: bool = Query(False),
                x_file_name: str = Header("", max_length=2000),
                who: SignedIn = Depends(WRITE), _read: SignedIn = Depends(READ),
                data: bytes = Depends(_body)):
    """The same id again adds nothing."""
    _known(ticket_id)
    if not no_patient_details:
        raise HTTPException(status_code=422, detail="not checked")
    if (channel == CLIENT_SIDE) != (direction is not None):
        raise HTTPException(status_code=422, detail="only the client conversation has a direction")
    files = _files(request)
    with request.app.state.sessions() as db:
        def work():
            key = ticket_files.add(db, files, ticket_id, str(id), who.person_id, channel=channel, direction=direction,
                                   name=unquote(x_file_name), data=data)
            try:
                db.commit()
            except Exception:
                if key:
                    files.store.delete(key)
                raise
            return _thread(db, ticket_id, who)

        return _thread_answer(work)


@router.post("/{file_id}/open", response_class=Response,
             responses={200: {"content": {"application/octet-stream": {}}}})
def open_file(ticket_id: str, file_id: str, request: Request, _who: SignedIn = Depends(READ)):
    _known(ticket_id, file_id)
    files = _files(request)
    with request.app.state.sessions() as db:
        try:
            name, content_type, data = _thread_answer(lambda: ticket_files.open_file(db, files, ticket_id, file_id))
        except ticket_files.FileRefused as refused:
            detail = "waiting to be checked" if refused.status == 409 else refused.reason
            raise HTTPException(status_code=refused.status, detail=detail)
    return Response(data, media_type=content_type, headers={
        "Content-Disposition": f"attachment; filename=\"file\"; filename*=UTF-8''{quote(name, safe='')}",
        "Cache-Control": "no-store"})


@router.post("/{file_id}/purge", response_model=Thread)
def purge_file(ticket_id: str, file_id: str, purge: PurgeFile, request: Request,
               who: SignedIn = Depends(PURGE), _read: SignedIn = Depends(READ)):
    _known(ticket_id, file_id)
    files = _files(request)
    with request.app.state.sessions() as db:
        def work():
            ticket_files.purge(db, files, ticket_id, file_id, who.person_id, purge.reason)
            db.commit()
            return _thread(db, ticket_id, who)

        return _thread_answer(work)
