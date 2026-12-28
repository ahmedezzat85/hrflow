"""Existing clients that look like a new one (CLI-3a). A hint for the person adding a client; it never blocks.

**Order:** the same phone or tax number, then the same name, then a close spelling, then a name that holds the other one
("Al Noor Clinic" and "Al Noor Clinic, Tanta"). The closest first within each group, then by name.

**Names are compared in two steps,** because letters alone cannot tell the clients apart. On PostgreSQL 16, pg_trgm gives
"al noor clinic" and "al nour clinic" (a likely double) 0.67, but "al amal radiology center" and "al noor radiology
center" (two clients) 0.71.

1. The database picks candidates with the trigram index. Its two limits are low on purpose: they only save work.
2. The candidates are compared here, word by word and without the common words. `CLOSE_WORD` decides: one other letter in
   a word of four still counts (noor, nour: 0.75), one in three or two in four do not (noor, noha: 0.5).

The typed text is personal data: never log it, and never put it in an error or an address.
"""
import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher

from sqlalchemy import func, literal, or_, select, union_all
from sqlalchemy.orm import Session

from platform_kit.names import clean_name

from app.clients.models import Client, ClientContact
from app.clients.search import BETWEEN_WORDS, NAMES, same_phone
from app.clients.search_text import phone_to_compare, tax_number_to_compare

MOST_SIMILAR = 5
CANDIDATE_NAME = 0.4  # pg_trgm, the whole names: "المثال" and "المثل" have 0.44
CANDIDATE_WORD = 0.35  # pg_trgm, one typed word inside a name: "noor" in "al nour clinic" has 0.40, and "ال" alone 0.33
CLOSE_WORD = 0.75
MOST_WORDS = 8  # looked up one by one; the longest of all typed names
SHORTEST_WORD = 3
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


def telling_words(name: str) -> tuple[str, ...]:
    """The words of a cleaned name that say which client it is; all of them when every word is a common one."""
    words = [_bare(w) for w in _words(name)]
    return tuple(w for w in words if w not in COMMON) or tuple(words)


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


def compare(typed: tuple[str, ...], saved: tuple[str, ...]) -> tuple[int, float] | None:
    """(group, closeness) of two names, given their telling words; None when they are not similar."""
    fewer, more = sorted((typed, saved), key=len)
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
        if len("".join(fewer)) >= SHORTEST_WORD:
            return HOLDS, total / len(more)
    if len(fewer) != len(more):  # "Sunrise" and "Sun Rise"
        close = _how_close("".join(fewer), "".join(more))
        return (CLOSE, close) if close else None
    return None


def candidates(names: list[str]):
    """The condition for step 1. Both operators can use the trigram index, and their limits are set by `find_similar`."""
    words = {w for name in names for w in _words(name) if len(w) >= SHORTEST_WORD and _bare(w) not in COMMON}
    words = sorted(words, key=lambda w: (-len(w), w))[:MOST_WORDS]
    words = dict.fromkeys(form for w in words for form in (w, _bare(w)))  # "النور" is also looked up as "نور"
    parts = []
    for column in NAMES:
        for name in names:
            parts += [column == name, column.op("%", is_comparison=True)(name)]
        parts += [literal(word).op("<%", is_comparison=True)(column) for word in words]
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
        # For this transaction only (the third argument), so nothing stays behind on a connection used again later.
        # PostgreSQL does not know how slow these comparisons are and would read the whole table; the index is 3 to 30
        # times faster with 5,000 clients.
        db.execute(select(func.set_config("pg_trgm.similarity_threshold", str(CANDIDATE_NAME), True),
                          func.set_config("pg_trgm.word_similarity_threshold", str(CANDIDATE_WORD), True),
                          func.set_config("enable_seqscan", "off", True)))
        wanted.append(candidates(names))
    if not wanted:
        return []
    typed = [(n, telling_words(n)) for n in names]
    found = []
    for row in db.execute(select(Client.id, Client.name, Client.city, Client.archived_at, *NAMES).where(or_(*wanted))):
        best = None
        for saved in {row.name_clean, row.name_ar_clean, row.legal_name_clean} - {None}:
            saved_words = telling_words(saved)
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
