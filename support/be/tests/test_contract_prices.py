"""CON-2: price calculations. Pure functions with made-up amounts; no database."""
import ast
from datetime import date
from decimal import Decimal as D
from pathlib import Path

import pytest

from app.contracts import prices
from app.contracts.prices import PricedLine, PriceError, check_split, split_total, suggest_price

YEAR = dict(contract_start=date(2026, 7, 1), contract_end=date(2027, 6, 30))  # 365 days
REST = dict(line_start=date(2026, 12, 28), line_end=date(2027, 6, 30))  # 185 days


def line(amount, product="pacs", currency="EGP", added_later=False, site="main"):
    return PricedLine(product, site, currency, None if amount is None else D(amount), added_later)


def suggest(lines, product="pacs", currency="EGP", site="new", **period):
    return suggest_price(product_id=product, site_id=site, currency=currency, lines=lines, **{**YEAR, **REST, **period})


@pytest.mark.parametrize(
    "total, lines, expected",
    [
        ("90000", 3, ["30000.00"] * 3),
        ("100", 3, ["33.33", "33.33", "33.34"]),
        ("100", 6, ["16.66"] * 5 + ["16.70"]),
        ("1234.56", 1, ["1234.56"]),
        ("0.05", 10, ["0.00"] * 9 + ["0.05"]),
        ("0", 2, ["0.00", "0.00"]),
    ],
)
def test_one_total_is_split_equally_and_the_last_line_takes_the_difference(total, lines, expected):
    split = split_total(D(total), lines)
    assert [str(value) for value in split] == expected
    assert sum(split) == D(total)


def test_the_largest_amount_is_split_without_losing_a_piaster():
    split = split_total(prices.MAX_AMOUNT, 2000)
    assert sum(split) == prices.MAX_AMOUNT


def test_a_total_needs_a_line():
    with pytest.raises(PriceError):
        split_total(D("10"), 0)
    with pytest.raises(PriceError):
        check_split(D("10"), [])


def test_a_changed_split_must_add_up_to_the_total():
    assert check_split(D("90000"), [D("50000"), D("39999.99"), D("0.01")]) == [D("50000"), D("39999.99"), D("0.01")]
    with pytest.raises(PriceError, match="89,999.99, not to the total of 90,000.00"):
        check_split(D("90000"), [D("50000"), D("39999.99")])
    with pytest.raises(PriceError):
        check_split(D("10"), [D("11"), D("-1")])


@pytest.mark.parametrize("value", [10.0, 10, "10", None, D("NaN"), D("Infinity"), D("-0.01"), D("1.005"), D("1e12")])
def test_only_exact_amounts_are_accepted(value):
    with pytest.raises(PriceError):
        split_total(value, 2)
    with pytest.raises(PriceError):
        check_split(D("10"), [value])


def test_the_module_uses_no_floating_point():
    tree = ast.parse(Path(prices.__file__).read_text())
    assert not [n for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, float)]
    assert "float" not in {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}


def test_the_accepted_screen_23600_for_185_days():
    lines = [line("46500"), line("46500", "dictation"), line("46500"), line("46500", "dictation")]
    assert suggest(lines) == D("23600.00")  # 46,500 x 185 / 365 = 23,568


def test_the_same_product_counts_before_the_average_line():
    lines = [line("40000"), line("60000"), line("10000", "worklist")]
    assert suggest(lines) == D("25300.00")  # the average of the two of this product, 50,000
    assert suggest(lines, product="dictation") == D("18600.00")  # not on the contract: all three lines


def test_a_product_added_again_is_priced_from_the_other_site_not_its_own_earlier_line():
    year = dict(contract_start=date(2026, 1, 1), contract_end=date(2026, 12, 31))
    again = dict(line_start=date(2026, 7, 1), line_end=date(2026, 12, 31))
    own = line("10000", site="a")  # ended early
    assert suggest([own, line("50000", site="b")], site="a", **year, **again) == D("25200.00")
    # With the product at no other site, the average of all lines, its own earlier one included.
    assert suggest([own, line("30000", "worklist", site="b")], site="a", **year, **again) == D("10100.00")


def test_a_suggestion_too_large_for_an_amount_is_left_to_a_person():
    full = dict(line_start=date(2026, 7, 1), line_end=date(2027, 6, 30))
    assert suggest([line(str(prices.MAX_AMOUNT))], **full) is None
    assert suggest([line("999999999900")], **full) == D("999999999900.00")


def test_a_line_added_earlier_in_the_year_does_not_lower_the_suggestion():
    lines = [line("46500"), line("9000", added_later=True)]
    assert suggest(lines) == D("23600.00")
    assert suggest([line("9000", added_later=True)]) is None


def test_a_leap_year_has_366_days():
    period = dict(contract_start=date(2028, 1, 1), contract_end=date(2028, 12, 31))
    assert suggest([line("36600")], line_start=date(2028, 2, 29), line_end=date(2028, 12, 31), **period) == D("30700.00")
    assert suggest([line("36600")], line_start=date(2028, 1, 1), line_end=date(2028, 12, 31), **period) == D("36600.00")


def test_a_contract_that_is_not_one_year():
    period = dict(contract_start=date(2027, 1, 1), contract_end=date(2028, 6, 30))  # 547 days
    added = dict(line_start=date(2028, 1, 1), line_end=date(2028, 6, 30))  # 182 days
    assert suggest([line("150000")], **period, **added) == D("49900.00")


def test_half_a_step_rounds_up():
    ten_days = dict(contract_start=date(2027, 1, 1), contract_end=date(2027, 1, 10))
    five = dict(line_start=date(2027, 1, 6), line_end=date(2027, 1, 10))
    assert suggest([line("500")], **ten_days, **five) == D("300.00")


def test_another_currency_is_never_used():
    lines = [line("46500"), line("900", currency="USD")]
    assert suggest(lines) == D("23600.00")
    assert suggest(lines, currency="USD") == D("500.00")
    assert suggest([line("46500")], currency="USD") is None


def test_a_currency_can_have_its_own_step(monkeypatch):
    monkeypatch.setitem(prices.SUGGESTION_STEP_BY_CURRENCY, "USD", D("10"))
    assert suggest([line("900", currency="USD")], currency="USD") == D("460.00")
    assert suggest([line("46500")]) == D("23600.00")


def test_nothing_to_work_from_gives_no_suggestion_not_a_zero():
    assert suggest([]) is None
    assert suggest([line(None)]) is None
    assert suggest([line("80")]) is None  # rounds to zero


def for_a_year(paid, end, start=date(2027, 1, 1), currency="EGP"):
    return prices.full_year_price(D(paid), currency, start, end)


def test_the_price_of_about_a_year_is_offered_as_it_was():
    for end in (date(2027, 12, 31), date(2027, 12, 16), date(2028, 1, 15)):  # 365, 350 and 380 days
        assert for_a_year("45550.50", end) == (D("45550.50"), None)
    assert for_a_year("1000", date(2027, 12, 15))[1] == 349
    assert for_a_year("1000", date(2028, 1, 16))[1] == 381


def test_the_price_of_another_period_is_worked_out_for_a_year():
    assert for_a_year("85", date(2027, 1, 31)) == (D("1000.00"), 31)
    assert for_a_year("20000", date(2028, 12, 31)) == (D("10000.00"), 731)  # two years, one of them a leap year


def test_no_year_is_suggested_from_too_little():
    assert for_a_year("0", date(2027, 1, 31)) == (None, 31)
    assert for_a_year("120", date(2027, 10, 27)) == (None, 300)  # 146 rounds to 100, less than was paid for 300 days
    assert for_a_year("999999999999", date(2027, 1, 31)) == (None, 31)


def test_an_end_before_the_start_is_refused():
    with pytest.raises(PriceError):
        suggest([line("46500")], line_start=date(2027, 7, 1))
