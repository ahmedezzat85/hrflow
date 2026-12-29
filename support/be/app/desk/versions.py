"""Version numbers (M8, decision 2): numbers and dots only, up to four parts. They are compared part by part, so 2.10 is
after 2.9, and missing parts count as 0, so 8.1 and 8.1.0 are the same number."""
import re

PARTS = 4
_NUMBER = re.compile(r"[0-9]{1,6}(\.[0-9]{1,6}){0,3}")


def version_parts(number: str) -> list[int] | None:
    """The four parts to store and sort by. None: not a version number."""
    if not _NUMBER.fullmatch(number):
        return None
    parts = [int(part) for part in number.split(".")]
    return parts + [0] * (PARTS - len(parts))
