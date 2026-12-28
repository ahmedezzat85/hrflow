"""Existing clients that look like a new one (CLI-3a). A hint for the person adding a client; it never blocks.

**Order:** the same phone or tax number, then the same name, then a close spelling, then a name that holds the other one
("Al Noor Clinic" and "Al Noor Clinic, Tanta"). The closest first within each group, then by name.

**Names are compared in two steps,** because letters alone cannot tell the clients apart. On PostgreSQL 16, pg_trgm gives
"al noor clinic" and "al nour clinic" (a likely double) 0.67, but "al amal radiology center" and "al noor radiology
center" (two clients) 0.71.

1. The database picks candidates with the trigram index: names that are roughly alike as a whole (`%`), and names that
   hold a part of a typed word (`_parts`). This step only saves work, so it lets many through.
2. The candidates are compared here, word by word and without the common words. `CLOSE_WORD` decides: one other letter in
   a word of four still counts (noor, nour: 0.75), one in three or two in four do not (noor, noha: 0.5). A name of only
   common words ("Medical Center") is similar only to another writing of all of it.

The typed text is personal data: never log it, and never put it in an error or an address.
"""
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher

from sqlalchemy import Text, cast, column, func, or_, select, union, union_all
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Session

from platform_kit.names import clean_name

from app.clients.models import Client, ClientContact
from app.clients.search import BETWEEN_WORDS, NAMES, same_phone
from app.clients.search_text import phone_to_compare, tax_number_to_compare

MOST_SIMILAR = 5
NAMES_AT_ONCE = 500
CANDIDATE_NAME = 0.4  # pg_trgm, the whole names: "المثال" and "المثل" have 0.44
CLOSE_WORD = 0.75
MOST_WORDS = 6  # looked up one by one; the longest of all typed names
SHORTEST_WORD = 3  # letters that a name must have to count as held by another
EQUAL, CLOSE, HOLDS = range(3)

# Words that say what kind of place it is, not which one. Cleaned, and the Arabic ones without "ال".
COMMON = frozenset(map(clean_name, """
    the al el of and for hospital hospitals clinic clinics polyclinic polyclinics center centers centre centres medical
    medicine health healthcare care specialized specialised specialist specialty general private international modern new
    radiology imaging scan diagnostic diagnostics dental dentistry eye surgery lab labs laboratory laboratories pharmacy
    house group company co corp inc llc ltd sae
    مستشفى مستشفيات عيادة عيادات مركز مراكز مجمع مستوصف طب طبي طبية صحي صحية رعاية تخصصي تخصصية عام عامة خاص خاصة دولي
    دولية حديث حديثة جديد جديدة أشعة تصوير تشخيص تشخيصي أسنان عيون جراحة معمل معامل مختبر مختبرات تحاليل صيدلية بيت دار
    مجموعة شركة
""".split()))
_THE = re.compile(r"^(?:وال|ال|لل)(?=\w{2})")
_DIGIT = re.compile(r"\d")
_NO_LETTER = re.compile(r"[^\w]+")


@dataclass(frozen=True)
class SimilarClient:
    id: str
    name: str
    city: str | None
    archived: bool


def _words(name: str) -> list[str]:
    return list(dict.fromkeys(w for w in (_NO_LETTER.sub("", w) for w in BETWEEN_WORDS.split(name)) if w))


def _bare(word: str) -> str:
    """Without "ال", and with every digit as 0 to 9."""
    return _DIGIT.sub(lambda m: str(unicodedata.digit(m[0], m[0])), _THE.sub("", word))


@dataclass(frozen=True)
class Telling:
    """The words of a cleaned name that say which client it is; all its words when every one is a common word."""

    words: tuple[str, ...]
    only_common: bool


def telling(name: str) -> Telling:
    words = tuple(_bare(w) for w in _words(name))
    which = tuple(w for w in words if w not in COMMON)
    return Telling(which or words, not which)


def _how_close(a: str, b: str) -> float:
    if a == b:
        return 1.0
    if _DIGIT.search(a + b):
        return 0.0  # "Unit 14" and "Unit 15" are two places
    # The most letters they can share; it spares nearly all of the slow comparisons.
    letters_a, letters_b = set(a), set(b)
    if 2 * min(len(a) - len(letters_a - letters_b), len(b) - len(letters_b - letters_a)) < CLOSE_WORD * (len(a) + len(b)):
        return 0.0
    ratio = SequenceMatcher(None, *sorted((a, b)), autojunk=False).ratio()
    return ratio if ratio >= CLOSE_WORD else 0.0


def compare(typed: Telling, saved: Telling) -> tuple[int, float] | None:
    """(group, closeness) of two names; None when they are not similar."""
    if typed.only_common != saved.only_common:
        return None
    fewer, more = sorted((typed.words, saved.words), key=len)
    left, total = list(more), 0.0
    for word in fewer:
        close, best = max((_how_close(word, other), other) for other in left)
        if not close:
            break
        left.remove(best)
        total += close
    else:
        if fewer and not left:
            return CLOSE, total / len(fewer)
        if len("".join(fewer)) >= SHORTEST_WORD and not typed.only_common:  # "Hospital" is not a hint for "Eye Hospital"
            return HOLDS, total / len(more)
    if len(fewer) != len(more):  # "Sunrise" and "Sun Rise"
        close = _how_close("".join(fewer), "".join(more))
        # Common words must be the same when joined ("Health Care"): "Hospital" is most of "Eye Hospital".
        return (CLOSE, close) if close == 1 or close and not typed.only_common else None
    return None


def _parts(word: str) -> list[str]:
    """Patterns, of which at least one is in every word that has one change (a letter replaced, added, left out, or two
    neighbours swapped), and in every longer word with one letter in four replaced: with one part more than there are
    changes, one part is untouched. A word with several changes of other kinds may be missed. The first part starts a
    word (maybe after "ال") and the last one ends it, which makes even two letters enough for the index."""
    start, end = "(^|[^[:alnum:]]|ال|لل)", "([^[:alnum:]]|$)"
    size = len(word)
    if size == 1 or _DIGIT.search(word):
        return [f"{start}{word}"]
    if size == 2:  # only one letter more can be close
        return [f"{start}{word[0]}.?{word[1]}", f"{word}{end}"]
    if size == 3:  # only added letters can be close
        return [f"{start}{word[:2]}", f"{word[1:]}{end}"]
    count = size // 4 + 1
    cuts = [size * n // count for n in range(count + 1)]
    first, *middle, last = [word[a:b] for a, b in zip(cuts, cuts[1:])]
    patterns = [f"{start}{first}", *middle, f"{last}{end}"]
    if not middle:  # two letters changing places at the cut touch both parts
        cut = cuts[1]
        patterns.append(word[:cut - 1] + word[cut] + word[cut - 1] + word[cut + 1:])
    return patterns


def _word_patterns(names: list[str]) -> list[str]:
    words = {w for name in names for w in telling(name).words if len(w) > 1 and w not in COMMON}
    words = sorted(words, key=lambda w: (-len(w), w))[:MOST_WORDS]
    return list(dict.fromkeys(p for w in words for p in _parts(w)))  # letters and digits only, see _NO_LETTER


def candidates(names: list[str]):
    """The condition for step 1. All of it can use the trigram index; the limit of `%` is set by `_configure`."""
    patterns = _word_patterns(names)
    parts = []
    for column in NAMES:
        for name in names:
            parts += [column == name, column.op("%", is_comparison=True)(name)]
        parts += [column.regexp_match(pattern) for pattern in patterns]
    return or_(*parts)


def _same_number(phone: str | None, tax_number: str | None) -> list:
    parts = []
    if phone:
        parts.append(select(Client.id).where(same_phone(Client.phone_clean, phone)))
        parts.append(select(ClientContact.client_id).where(same_phone(ClientContact.phone_clean, phone),
                                                           ClientContact.archived_at.is_(None)))
    if tax_number:
        parts.append(select(Client.id).where(Client.tax_number_clean == tax_number))
    return parts


def find_similar(db: Session, name: str = "", name_ar: str = "", legal_name: str = "", tax_number: str = "",
                 phone: str = "") -> list[SimilarClient]:
    # Every typed name is compared with every saved one: an Arabic name is often typed in the first field.
    names = list(dict.fromkeys(filter(None, (clean_name(n.replace("\0", " ")) for n in (name, name_ar, legal_name)))))
    numbers = _same_number(phone_to_compare(phone), tax_number_to_compare(tax_number))
    same_number = set(db.scalars(union_all(*numbers))) if numbers else set()
    wanted = [Client.id.in_(same_number)] if same_number else []
    if names:
        _configure(db)
        wanted.append(candidates(names))
    if not wanted:
        return []
    rows = db.execute(select(Client.id, Client.name, Client.city, Client.archived_at, *NAMES).where(or_(*wanted)))
    return _ranked(rows, names, same_number)


def find_similar_names(db: Session, names: list[str]) -> dict[str, list[SimilarClient]]:
    """``find_similar`` by name alone for many names, with a few questions to the database in all."""
    cleaned = {name: clean_name(name.replace("\0", " ")) for name in names}
    wanted = [n for n in dict.fromkeys(cleaned.values()) if n]
    rows: dict[str, list] = defaultdict(list)
    if wanted:
        _configure(db)
    for at in range(0, len(wanted), NAMES_AT_ONCE):
        for row in db.execute(_candidates_of_each(wanted[at:at + NAMES_AT_ONCE])):
            rows[row.typed].append(row)
    ranked = {n: _ranked(rows[n], [n], set()) for n in wanted}
    return {name: ranked.get(clean, []) for name, clean in cleaned.items()}


def _candidates_of_each(names: list[str]):
    """Step 1 for many names in one statement: the conditions of ``candidates``, each joined by itself so that every
    one of them can use the trigram index."""

    def asked(*columns: list[str]):
        return func.unnest(*(cast(values, ARRAY(Text)) for values in columns)).table_valued(
            *(column(name, Text) for name in ("name", "pattern")[:len(columns)])).render_derived(name="asked")

    whole = asked(names)
    pairs = [(n, p) for n in names for p in _word_patterns([n])]
    part = asked([n for n, _ in pairs], [p for _, p in pairs])
    found = union(*(
        select(source.c.name.label("typed"), Client.id).select_from(source).join(Client, condition)
        for c in NAMES for source, condition in (
            (whole, c == whole.c.name), (whole, c.op("%", is_comparison=True)(whole.c.name)),
            (part, c.regexp_match(part.c.pattern))))).subquery()
    return select(found.c.typed, Client.id, Client.name, Client.city, Client.archived_at, *NAMES).join(
        Client, Client.id == found.c.id)


def _configure(db: Session) -> None:
    # For this transaction only (the third argument), so nothing stays behind on a connection used again later.
    # PostgreSQL does not know how slow these comparisons are and would read the whole table; the index is 3 to 30
    # times faster with 5,000 clients.
    db.execute(select(func.set_config("pg_trgm.similarity_threshold", str(CANDIDATE_NAME), True),
                      func.set_config("enable_seqscan", "off", True)))


def _ranked(rows, names: list[str], same_number: set[str]) -> list[SimilarClient]:
    """Step 2: the candidates that really are similar, the closest first."""
    typed = [(n, telling(n)) for n in names]
    found = []
    for row in rows:
        best = None
        for saved in {row.name_clean, row.name_ar_clean, row.legal_name_clean} - {None}:
            saved_words = telling(saved)
            for text, words in typed:
                match = (EQUAL, 1.0) if text == saved else compare(words, saved_words)
                if match:
                    # The whole names decide between "Nile Clinic" and "Nile Hospital" when "Nile Clinics" is typed.
                    whole = SequenceMatcher(None, saved, text, autojunk=False).ratio()
                    key = (match[0], -match[1], -whole)
                    best = min(best, key) if best else key
        if best or row.id in same_number:
            order = (row.id not in same_number, best or (HOLDS + 1, 0.0, 0.0), row.name_clean, row.id)
            found.append((order, SimilarClient(row.id, row.name, row.city, row.archived_at is not None)))
    return [client for _, client in sorted(found, key=lambda f: f[0])[:MOST_SIMILAR]]
