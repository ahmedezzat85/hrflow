"""
be/services/requests_waiting.py
SIGN-6e: what waits for one person in HR, for the home page cards (routers/home.py).

requests_to_approve: employee requests still pending, leave included, for hr.request.write, the key that approves
them (routers/requests.py action). A request with no status shows as Pending (repositories/sql/requests.py),
so it counts too. A medical claim has its own request row, so it counts once.
"""
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from models_db import RequestDB


def requests_to_approve(db: Session) -> int:
    return int(db.query(func.count(RequestDB.id)).filter(or_(RequestDB.status == "Pending", RequestDB.status.is_(None))).scalar() or 0)
