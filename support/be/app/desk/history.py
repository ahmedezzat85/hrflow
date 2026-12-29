"""How a system's history reads (SYS-3). Nothing here reads or writes the database.

- A **correction** replaces one record: that one is kept, shown struck through and counts for nothing. The correction
  takes its date, and its place among the records of that day, also when a correction is corrected.
- **Order** is the day it happened at the site, then when it was recorded.
"""
from app.desk.models import VersionRecord

CORRECTION = "correction"


def originals(records: list[VersionRecord]) -> dict[str, VersionRecord]:
    """For each record, the first one of its chain of corrections (itself when it corrects nothing)."""
    by_id = {r.id: r for r in records}

    def first(record: VersionRecord) -> VersionRecord:
        while record.corrects_id is not None:
            record = by_id[record.corrects_id]
        return record

    return {r.id: first(r) for r in records}


def ordered(records: list[VersionRecord]) -> list[VersionRecord]:
    """Every record, oldest first; a correction right after what it replaces."""
    roots = originals(records)
    return sorted(records, key=lambda r: (r.happened_on, roots[r.id].recorded_at, r.recorded_at))


def effective(records: list[VersionRecord]) -> list[VersionRecord]:
    """The records that count, oldest first."""
    replaced = {r.corrects_id for r in records}
    return [r for r in ordered(records) if r.id not in replaced]


def version_of(records: list[VersionRecord]) -> str | None:
    """The release the system is on: that of the newest record that counts and says one."""
    return next((r.release_id for r in reversed(effective(records)) if r.release_id is not None), None)
