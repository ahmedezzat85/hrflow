"""Price calculations of the contracts module (CON-2), used by the form, by lines added during the year and by the
import. No tables: the caller passes the amounts.

Money is an exact ``Decimal`` with at most two decimals, never floating point. One contract has one currency; an amount
in another currency is never added to it or used to suggest its price. All prices are before tax.
"""
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from typing import Iterable, Sequence

CENT = Decimal("0.01")
MAX_AMOUNT = Decimal("999999999999.99")  # the largest amount the money columns hold

# A suggested price is rounded to the nearest step. Give a currency its own step here if it needs one.
SUGGESTION_STEP = Decimal("100")
SUGGESTION_STEP_BY_CURRENCY: dict[str, Decimal] = {}

YEAR_DAYS = 365
ABOUT_A_YEAR = 15  # days shorter or longer than a year that still count as a year: ends moved to one date, leap years


class PriceError(ValueError):
    """The amounts or dates cannot be used. The message is safe to show and names no client."""


@dataclass(frozen=True)
class PricedLine:
    """What a suggestion needs to know about a line that is already on the contract."""

    product_id: str
    site_id: str  # the canonical site: of a merged site, the one it was merged into
    currency: str
    amount: Decimal | None  # None: not priced
    added_later: bool = False


def amount(value: Decimal) -> Decimal:
    """``value`` with exactly two decimals. Refuses anything that would have to be rounded or is not a Decimal."""
    if not isinstance(value, Decimal):
        raise PriceError("An amount must be an exact decimal number.")
    if not value.is_finite() or value < 0 or value > MAX_AMOUNT:
        raise PriceError("An amount must be from 0 to 999,999,999,999.99.")
    exact = value.quantize(CENT)
    if exact != value:
        raise PriceError("An amount can have at most two decimals.")
    return exact.copy_abs()  # -0.00 is 0.00


def split_total(total: Decimal, lines: int) -> list[Decimal]:
    """One total shared equally over ``lines`` lines. The rounding difference goes to the last line."""
    total = amount(total)
    if lines < 1:
        raise PriceError("A total needs at least one line.")
    share = (total / lines).quantize(CENT, rounding=ROUND_DOWN)  # down, so the last line is never below zero
    return [share] * (lines - 1) + [total - share * (lines - 1)]


def check_split(total: Decimal, amounts: Sequence[Decimal]) -> list[Decimal]:
    """A split changed by staff: every line has an amount and together they are exactly the total."""
    total = amount(total)
    if not amounts:
        raise PriceError("A total needs at least one line.")
    exact = [amount(value) for value in amounts]
    shared = sum(exact, Decimal("0.00"))
    if shared != total:
        raise PriceError(f"The lines add up to {shared:,}, not to the total of {total:,}.")
    return exact


def days(start: date, end: date) -> int:
    """How many days a period has; the end date is included."""
    if end < start:
        raise PriceError("The end date is before the start date.")
    return (end - start).days + 1


def suggest_price(
    *,
    product_id: str,
    site_id: str,
    currency: str,
    lines: Iterable[PricedLine],
    contract_start: date,
    contract_end: date,
    line_start: date,
    line_end: date,
) -> Decimal | None:
    """The suggested price of a line added during the year, in ``currency``, for a product at ``site_id`` (the canonical
    site, as on ``lines``); staff can change it.

    The price of the same product at another site of the contract (the average, if at more than one), or else the average
    line, times the days of the new line, divided by the days of the contract, rounded to the nearest step. Only lines
    of the first sale count: the price of a line added later is already for part of a year. None when there is nothing
    to work from, or the result rounds to zero (no zero is invented) or is more than an amount can be.
    """
    contract_days = days(contract_start, contract_end)
    line_days = days(line_start, line_end)
    usable = [
        (line, amount(line.amount))
        for line in lines
        if line.currency == currency and line.amount is not None and not line.added_later
    ]
    elsewhere = [value for line, value in usable if line.product_id == product_id and line.site_id != site_id]
    base = elsewhere or [value for _, value in usable]
    if not base:
        return None
    # One division, at the end, so nothing is rounded on the way.
    return _suggested(sum(base, Decimal(0)) * line_days / (len(base) * contract_days), currency)


def _suggested(price: Decimal, currency: str) -> Decimal | None:
    """Rounded to the nearest step. None: that is nothing, or more than an amount can be."""
    step = SUGGESTION_STEP_BY_CURRENCY.get(currency, SUGGESTION_STEP)
    rounded = (price / step).quantize(Decimal(1), rounding=ROUND_HALF_UP) * step
    return amount(rounded) if 0 < rounded <= MAX_AMOUNT else None


def full_year_price(paid: Decimal, currency: str, start: date, end: date) -> tuple[Decimal | None, int | None]:
    """What to offer for a year of what cost `paid` from `start` to `end`: the price, and the days `paid` was for if that
    was not about a year. For about a year it is the same price. Else it is worked out from the days and rounded like
    every suggestion; None when that gives no usable amount, so that a person types it. Rounding never makes a year
    cheaper than the part of a year that was paid for."""
    period = days(start, end)
    if abs(period - YEAR_DAYS) <= ABOUT_A_YEAR:
        return amount(paid), None
    price = _suggested(amount(paid) * YEAR_DAYS / period, currency)
    return None if price is not None and period < YEAR_DAYS and price < paid else price, period
