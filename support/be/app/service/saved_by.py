"""Who saved a record last, for the "someone else changed this" answer (CLI-4). Every form that refuses the second of
two saves uses it. The person comes from the audit trail and the name from the copy of HRFlow's staff."""
import datetime as dt

from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.service.models import AuditLog
from app.service.people import names_of


class ChangedByOther(BaseModel):
    detail: str = "changed by someone else"
    saved_by: str | None = None  # None: not a person, or not in the staff copy
    minutes_ago: int | None = None


def changed_by_other(session: Session, model, record_id: str) -> JSONResponse:
    """The 409 answer for a save that came second. `model` is the record's class, `record_id` its key."""
    last = session.execute(
        select(AuditLog.at, AuditLog.actor_person_id)
        .where(AuditLog.entity == model.__table__.fullname, AuditLog.entity_id == record_id, AuditLog.action != "view")
        .order_by(AuditLog.id.desc()).limit(1)).first()
    answer = ChangedByOther()
    if last:
        name = names_of(session, [last.actor_person_id]).get(last.actor_person_id or "")
        age = dt.datetime.now(dt.timezone.utc) - last.at
        answer = ChangedByOther(saved_by=name, minutes_ago=max(0, int(age.total_seconds() // 60)))
    return JSONResponse(status_code=409, content=answer.model_dump())
