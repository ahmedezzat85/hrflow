"""Two people changing one contract (CON-1a): a change of its lines, cover or requests counts as a change of the
contract, so a screen that showed it before is told."""
import datetime as dt

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.contracts.models import Agreement


def touch_agreement(db: Session, agreement_id: str, seen_version: int) -> Agreement:
    """Call first, after the client's lock and before any change: locks the contract, refuses (StaleDataError) if it is
    no longer at the version the person saw, and moves it to the next version."""
    agreement = db.scalar(select(Agreement).where(Agreement.id == agreement_id).with_for_update()
                          .execution_options(populate_existing=True))
    if agreement is None or agreement.version != seen_version:
        raise StaleDataError("the contract was changed meanwhile")
    agreement.updated_at = dt.datetime.now(dt.timezone.utc)
    db.flush()
    return agreement
