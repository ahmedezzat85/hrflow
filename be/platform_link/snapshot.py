"""Everything HRFlow holds of one kind, in pages, for the Support service (MSG-3d): GET /internal/v1/snapshot/{kind}.

Support asks for it to fill an empty copy or to repair a damaged one. A record is sent as the message that its last
change would have sent: the same fields (record_changes.SENT) and the same contract. Nothing is written.

- **Pages** follow the public id, and `next` is the last id of a page that is not the last one. A record added behind
  that place while Support reads reaches it as a normal message, as does every change.
- **Version and content** of a record are read together, so an old content never carries a new version.
- **A record that breaks its contract** is named by its id in `not_sent`, and the others are still sent.
"""
import logging
import re

from sqlalchemy import select

from platform_kit.messages import ContractError, Envelope

from platform_link.record_changes import HOLIDAYS, MESSAGE, SCHEMA_VERSION, SENT, _holiday_list, may_work_tickets

log = logging.getLogger("hrflow.platform_link")

PAGE = 200
TABLES = {"products": "finance_products", "staff": "users", "holidays": HOLIDAYS}
_ID = re.compile(r"[A-Za-z0-9-]{1,36}")


class BadRequest(ValueError):
    """Not a kind that is sent, or not a place to go on from."""


def read_page(session, kind: str, after: str | None, producer: str) -> dict:
    table = TABLES.get(kind)
    if table is None or (after is not None and (table == HOLIDAYS or not _ID.fullmatch(after))):
        raise BadRequest(kind)
    if table == HOLIDAYS:
        rows, more = [_holidays(session)], False
    else:
        rows = _records(session, table, after)
        rows, more = rows[:PAGE], len(rows) > PAGE
        if table == "users":  # read after the version, so never older than it
            rows = [(i, v, payload | {"may_work_tickets": may_work_tickets(session, i)}) for i, v, payload in rows]
    records, not_sent = [], []
    for record_id, version, payload in rows:
        try:
            envelope = Envelope(type=MESSAGE[table], schema_version=SCHEMA_VERSION, producer=producer,
                                record_id=record_id, record_version=version, payload=payload).validate()
        except ContractError as bad:  # contract, field and rule only: never the refused value
            log.warning("snapshot: %s %s not sent: contract %s, field %s, rule %s", kind, record_id, bad.contract,
                        bad.field, bad.rule, extra={"event": "snapshot_record_not_sent"})
            not_sent.append(record_id)
        else:
            records.append(envelope.to_dict())
    return {"records": records, "not_sent": not_sent, "next": rows[-1][0] if more else None}


def _records(session, table: str, after: str | None) -> list[tuple[str, int, dict]]:
    """One more than a page, to know whether another page follows."""
    from finance.models import ProductDB
    from models_db import UserDB

    model = {"finance_products": ProductDB, "users": UserDB}[table]
    fields = SENT[table]
    query = select(model.public_id, model.record_version, *(getattr(model, column) for column, _ in fields.values()))
    if after is not None:
        query = query.where(model.public_id > after)
    rows = session.execute(query.order_by(model.public_id).limit(PAGE + 1)).all()
    return [(row[0], row[1], {field: as_sent(value) for (field, (_, as_sent)), value in zip(fields.items(), row[2:])})
            for row in rows]


def _holidays(session) -> tuple[str, int, dict]:
    from models_db import HolidayListVersionDB

    # A change of the list holds this row until it is saved, so the list and its version belong together.
    session.execute(select(HolidayListVersionDB.version).with_for_update(read=True)).scalar_one()
    return HOLIDAYS, *_holiday_list(session)
