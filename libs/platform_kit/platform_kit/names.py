"""One way to clean a name before searching or comparing it, for English and Arabic (MSG-3a). Standard library only.

The cleaned text is for comparing, never for showing. Two spellings that clean to the same text are the same name:
capital letters, extra spaces, vowel marks and the long dash (tatweel, or a typed em dash) make no difference, and
these letters count as the same:

- alef with and without its hamza or madda: أ إ آ ٱ ا
- ya with and without its dots: ى ی ي
- ta marbuta and ha: ة ه

Other letters, digits and signs stay as they are, so "Al-Noor" and "Al Noor" are close, not equal.
"""
import re
import unicodedata

_SAME_LETTER = {**dict.fromkeys("أإآٱ", "ا"), **dict.fromkeys("ىی", "ي"), "ة": "ه"}
_TATWEEL, _EM_DASH = "\u0640", "\u2014"
# Vowel marks, the small alef and the marks used in the Quran.
_MARKS = re.compile("[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06dc\u06df-\u06e4\u06e7\u06e8\u06ea-\u06ed]")
_LOOSE_MARKS = re.compile("[\ufe70-\ufe7f]")  # the same marks as single signs, which NFKC would split into a space and a mark
_TABLE = str.maketrans({**_SAME_LETTER, _TATWEEL: None, _EM_DASH: " "})


def clean_name(value: str | None) -> str:
    """The name for comparing; empty when there is nothing to compare."""
    # NFKC first: it turns joined and presentation forms, as pasted from some PDF files, into plain letters.
    text = unicodedata.normalize("NFKC", _LOOSE_MARKS.sub("", value or "")).casefold()
    text = _MARKS.sub("", text.translate(_TABLE))
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")  # invisible direction marks
    return " ".join(text.split())
