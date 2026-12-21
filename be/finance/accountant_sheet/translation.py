"""Arabic wording for the English text on bills (D-068).

Order of lookup for each English text: the built-in glossary, then the stored translations, then (when
ANTHROPIC_API_KEY is set) a translation made once and stored. What stays English is listed on the Review tab.
Only the item text of vendor bills is sent out: no names, amounts or account details, no ledger notes, and none of
the Arabic already on the sheet.
"""
import json
import logging
import re
from typing import Callable, Dict, Iterable, Optional

import httpx
from sqlalchemy.orm import Session

from finance.accountant_sheet import labels
from finance.models import SheetTranslationDB

logger = logging.getLogger("hrflow")

API_URL = "https://api.anthropic.com/v1/messages"
MODEL = "claude-haiku-5-5"
BATCH = 40
LATIN = re.compile(r"[A-Za-z]{2,}")
ARABIC = re.compile(r"[\u0600-\u06FF]")

INSTRUCTIONS = (
    "You translate short English descriptions of company expenses into concise Arabic, as an Egyptian accountant "
    "would write them in a cash book (for example 'Server machine' becomes 'جهاز سيرفر'). Keep brand names, "
    "product models, invoice and tracking numbers and codes in Latin letters. Reply with one JSON object that maps "
    "each given English text, exactly as given, to its Arabic text, and nothing else."
)


def needs_translation(text: Optional[str]) -> bool:
    """English text with no Arabic in it; Arabic or mixed wording is already the accountant's."""
    return bool(text) and bool(LATIN.search(text)) and not ARABIC.search(text)


def _glossary(text: str) -> Optional[str]:
    low = text.strip().lower()
    if low in labels.GLOSSARY:
        return labels.GLOSSARY[low]
    for key, arabic in labels.GLOSSARY.items():
        if low.startswith(key + " "):
            return f"{arabic} {text.strip()[len(key):].strip()}"
    return None


def _claude(texts: Iterable[str], api_key: str, post: Callable = httpx.post) -> Dict[str, str]:
    """One request for a batch of texts. Returns what it could translate; any failure gives an empty result."""
    texts = list(texts)
    try:
        response = post(
            API_URL,
            headers={"x-api-key": api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": MODEL, "max_tokens": 4000, "system": INSTRUCTIONS,
                  "messages": [{"role": "user", "content": json.dumps(texts, ensure_ascii=False)}]},
            timeout=45,
        )
        response.raise_for_status()
        body = "".join(b.get("text", "") for b in response.json().get("content", []) if b.get("type") == "text")
        mapping = json.loads(body[body.index("{"): body.rindex("}") + 1])
    except Exception as exc:  # the export still works: the text stays English and is listed for review
        logger.warning("Accountant sheet translation failed for %d texts: %s", len(texts), type(exc).__name__)
        return {}
    return {k: v.strip() for k, v in mapping.items()
            if k in texts and isinstance(v, str) and v.strip() and len(v.strip()) <= 500 and ARABIC.search(v)}


class Translator:
    def __init__(self, db: Session, api_key: str = "", post: Callable = httpx.post):
        self.api_key = api_key or ""
        self.post = post
        self.stored = {t.source_text: t.arabic_text for t in db.query(SheetTranslationDB).all()}
        self.missing: set = set()
        self.failed: set = set()

    def __call__(self, text: Optional[str]) -> str:
        if not needs_translation(text):
            return text or ""
        clean = text.strip()
        found = _glossary(clean) or self.stored.get(clean)
        if found:
            return found
        self.missing.add(clean)
        return text

    def local(self, text: Optional[str]) -> str:
        """Glossary and stored translations only: never queued for the translation service. For free text typed on
        ledger rows, which can carry a person's name."""
        if not needs_translation(text):
            return text or ""
        clean = text.strip()
        return _glossary(clean) or self.stored.get(clean) or text

    def translate_missing(self, db: Session) -> bool:
        """Translates and stores what the glossary and the stored translations lack. True when something was added."""
        todo = sorted(t for t in self.missing if t not in self.failed)
        if not todo or not self.api_key:
            self.failed.update(todo)
            return False
        added = False
        for start in range(0, len(todo), BATCH):
            batch = todo[start:start + BATCH]
            done = _claude(batch, self.api_key, self.post)
            for source, arabic in done.items():
                db.add(SheetTranslationDB(source_text=source, arabic_text=arabic, origin="claude"))
                self.stored[source] = arabic
                added = True
            self.failed.update(t for t in batch if t not in done)
        if added:
            db.flush()
        self.missing -= set(self.stored)
        return added
