"""Cleaned text for finding clients (MSG-3a): what the models store beside the typed values. A search cleans what was typed
with the same functions. Names are cleaned by platform_kit.names."""
import unicodedata

EGYPT = "20"
SHORTEST_PHONE = 3  # digits; fewer are in nearly every number
SHORTEST_TAX_NUMBER = 5  # digits; an Egyptian one has 9. Fewer is a stand-in such as "N/A" or "0"


def _plain(value: str | None) -> str:
    return unicodedata.normalize("NFKC", value or "")


def _digits(value: str | None) -> str:
    return "".join(str(unicodedata.digit(c)) for c in _plain(value) if c.isdigit())


def clean_phone(value: str | None) -> str | None:
    """Digits only, with the country code: "+20 100 000 0001", "0020 1000000001" and "0100 000 0001" are all
    "201000000001". A number that starts with a single 0 is taken as Egyptian. A number with neither (a short hotline
    number) keeps its digits. None when there are no digits."""
    digits = _digits(value)
    if digits.startswith("00"):
        digits = digits[2:]
    elif digits.startswith("0"):
        digits = EGYPT + digits[1:]
    if digits.startswith(EGYPT + "0"):  # "+20 (0)100 ...": the 0 is only for calls inside the country
        digits = EGYPT + digits[3:]
    return digits or None


def typed_phone(value: str) -> tuple[str, ...]:
    """What to look for inside the cleaned phone numbers; empty when the typed text is not (part of) a phone number. The
    plain digits are kept beside the cleaned ones, because the first digits may be missing: "000 0001" is an end, and its
    0 is no country code."""
    if not all(c.isdigit() or c.isspace() or c in "+()./" or unicodedata.category(c) in ("Pd", "Cf") for c in _plain(value)):
        return ()
    if len(_digits(value)) < SHORTEST_PHONE:  # as typed: the country code that cleaning adds does not count
        return ()
    found = dict.fromkeys((clean_phone(value) or "", _digits(value)))
    return tuple(digits for digits in found if len(digits) >= SHORTEST_PHONE)


def clean_tax_number(value: str | None) -> str | None:
    """Letters and digits only, so "100-200-300" and "100200300" are the same. None when there are none."""
    kept = (str(unicodedata.digit(c)) if c.isdigit() else c for c in _plain(value).upper() if c.isalnum())
    return "".join(kept) or None


def _stand_in(digits: str) -> bool:
    return len(set(digits.lstrip("0"))) < 2  # "000000", "111111" and "00001" stand for "no number"


def phone_to_compare(value: str | None) -> str | None:
    """The cleaned number when it can tell clients apart, for finding the same number at another client. The country code
    and the first 0 do not count, however they are written: "01", "00201" and "+20 000 000" are no numbers."""
    cleaned = clean_phone(value) or ""
    own = cleaned.removeprefix(EGYPT).lstrip("0")
    return cleaned if len(own) >= SHORTEST_PHONE and not _stand_in(own) else None


def tax_number_to_compare(value: str | None) -> str | None:
    """The cleaned number when it can tell clients apart. Its leading zeros are part of it and count."""
    digits = _digits(value)
    return clean_tax_number(value) if len(digits) >= SHORTEST_TAX_NUMBER and not _stand_in(digits) else None
