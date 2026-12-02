"""Free-name check for cheque and statement scans, whose file names carry no attachment id."""
from typing import Callable

from sqlalchemy.orm import Session

from finance.models import FinanceAttachmentDB


def ref_taken_by_other(db: Session, att_id: int) -> Callable[[str], bool]:
    """Returns a predicate: True when another attachment row already stores that ref."""

    def _taken(ref: str) -> bool:
        return (
            db.query(FinanceAttachmentDB.id)
            .filter(FinanceAttachmentDB.storage_ref == ref, FinanceAttachmentDB.id != att_id)
            .first()
            is not None
        )

    return _taken
