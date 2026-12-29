"""
Which funding leg (internal or external) pays a payroll line.

Salary lines say it themselves (external_usd or not). A bonus or commission line does not: its source is on the
adjustment it was created from, and the two have no stored link, so they are matched by employee and amount.
A variable line with no adjustment (an ad-hoc line) is internal.
"""
from typing import Any, Dict, Iterable

VARIABLE_LINE_TYPES = ("bonus", "commission_sales", "commission_support")


def match_adjustments(lines: Iterable[Any], adjustments: Iterable[Any]) -> Dict[int, Any]:
    """{line id: the adjustment that line pays}, for lines and adjustments of one or more runs."""
    free = sorted((l for l in lines if l.compensation_type in VARIABLE_LINE_TYPES), key=lambda l: l.id)
    matched: Dict[int, Any] = {}
    active = (a for a in adjustments if (a.status or "") != "REMOVED")
    for adj in sorted(active, key=lambda a: (a.created_at is None, a.created_at, a.id)):
        same = [l for l in free if l.payroll_run_id == adj.payroll_run_id and l.employee_id == adj.employee_id
                and round(float(l.net_pay or 0.0), 2) == round(float(adj.amount or 0.0), 2)]
        if not same:
            continue
        kind = "bonus" if adj.type == "BONUS" else "commission"
        line = next((l for l in same if l.compensation_type.startswith(kind)), same[0])
        matched[line.id] = adj
        free.remove(line)
    return matched


def is_external(line: Any, matched: Dict[int, Any]) -> bool:
    if line.compensation_type == "external_usd":
        return True
    adj = matched.get(line.id)
    return adj is not None and (adj.payment_source or "INT").upper() == "EXT"
