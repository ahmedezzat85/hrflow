"""Comparing names and numbers of customers and payers, in any script (BIL-7).

Spelling variants count as the same: case, accents, Arabic marks, the hamza forms of alef, alef maqsura and ya,
ta marbuta and ha, Arabic digits, spaces and punctuation. Keep in step with `fold` in fe/public/js/search-select.js
and the mock of the duplicate check in fe/api/finance/invoices-api.js."""
import re
import unicodedata
from difflib import SequenceMatcher

_LETTERS = {
    "\u0671": "\u0627",  # alef wasla -> alef
    "\u0649": "\u064a",  # alef maqsura -> ya
    "\u06cc": "\u064a",  # Persian ya -> ya
    "\u0629": "\u0647",  # ta marbuta -> ha
    "\u06a9": "\u0643",  # Persian kaf -> kaf
}
_COMPANY_WORDS = re.compile(r"\b(inc|llc|corp|corporation|ltd|limited|co|partners)\b")
_ARABIC = re.compile("[\u0600-\u06ff]")
_SIMILAR_LENGTH = 5  # shorter names are too common to suggest
_SIMILAR_RATIO = 0.85


def fold(text) -> str:
    """NFKD takes the hamza and madda off alef (and accents off letters) as marks, which are then dropped."""
    out = []
    for char in unicodedata.normalize("NFKD", str(text or "")).casefold():
        if unicodedata.category(char) == "Mn" or char == "\u0640":  # marks and the stretching line
            continue
        if char.isdecimal():
            char = str(unicodedata.decimal(char))
        out.append(_LETTERS.get(char, char))
    return "".join(out)


def _letters_and_digits(text: str) -> str:
    return "".join(c for c in text if c.isalnum())


def name_key(name) -> str:
    """The name as compared: folded, without English company words, letters and digits only."""
    return _letters_and_digits(_COMPANY_WORDS.sub("", fold(name)))


def name_keys(name) -> set[str]:
    """Every way a name may be found again: whole, its Latin part alone and its Arabic part alone, so a bilingual name
    is found by either of its halves. A Latin part of digits only is not a name."""
    folded = _COMPANY_WORDS.sub("", fold(name))
    latin = "".join(c for c in folded if c.isascii() and c.isalnum())
    arabic = "".join(c for c in folded if c.isalpha() and is_arabic(c))
    return {key for key in (name_key(name), latin if not latin.isdecimal() else "", arabic) if key}


def number_key(number) -> str:
    """A tax number as compared."""
    return _letters_and_digits(fold(number))


def is_arabic(text) -> bool:
    return bool(_ARABIC.search(str(text or "")))


def similar(first: str, second: str) -> bool:
    """Two name keys that are not the same but near: one holds the other, or they differ by a few letters."""
    if min(len(first), len(second)) < _SIMILAR_LENGTH:
        return False
    if first in second or second in first:
        return True
    matcher = SequenceMatcher(None, first, second)
    # the two cheap upper bounds first: most pairs stop here
    return (matcher.real_quick_ratio() >= _SIMILAR_RATIO and matcher.quick_ratio() >= _SIMILAR_RATIO
            and matcher.ratio() >= _SIMILAR_RATIO)
