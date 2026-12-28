"""How long the free first year lasts (decision 2 of the M5 plan): one year from the installation date."""
from datetime import date, timedelta


def free_year_end(start: date) -> date:
    """The last day: the day before the same date a year later. Installed on 29 February, it ends on 28 February."""
    if start.year == date.max.year:  # a mistyped installation date must not break the cover answer
        return date.max
    try:
        anniversary = start.replace(year=start.year + 1)
    except ValueError:  # 29 February
        anniversary = date(start.year + 1, 3, 1)
    return anniversary - timedelta(days=1)
