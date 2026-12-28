"""Names of people for screens that say who did something. Other modules ask here, not in the staff table."""
from collections.abc import Collection

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.service.models import StaffRef


def is_active_staff(db: Session, person_id: str) -> bool:
    """Whether work can be given to this person."""
    return db.scalar(select(StaffRef.is_active).where(StaffRef.id == person_id)) is True


def active_staff(db: Session) -> list[tuple[str, str]]:
    """Id and name of everyone work can be given to, by name."""
    return [tuple(row) for row in db.execute(select(StaffRef.id, StaffRef.name).where(StaffRef.is_active.is_(True))
                                             .order_by(func.lower(StaffRef.name), StaffRef.id))]


def names_of(db: Session, person_ids: Collection[str | None]) -> dict[str, str]:
    """Names from our copy of HRFlow's staff. A person who is not in it is missing from the answer; the screen then
    shows only the date."""
    wanted = {p for p in person_ids if p}
    if not wanted:
        return {}
    return {person_id: name for person_id, name in
            db.execute(select(StaffRef.id, StaffRef.name).where(StaffRef.id.in_(wanted)))}
