"""No client's report or message names another client (OPS-3).

Looks in typed text for the full name of a client, of one of its sites or of one of its contacts, whole words only,
capitals and extra spaces aside. A short form of a name is not found: the screens also ask people not to write any.
"""
import re
from collections.abc import Collection, Iterable

from sqlalchemy.orm import Session

from app.clients import api as clients

NAMES_A_CLIENT = "names a client"  # a fixed text the screens know
GENERIC = {"main site"}  # the name a client's first site gets: it tells nothing
SHORTEST = 3


def _plain(value: str) -> str:
    return " ".join(value.split()).casefold()


def _names(db: Session, client_id: str, known: dict[str, str]) -> dict[str, str]:
    """As written, by their plain form."""
    found = [known.get(client_id, "")]
    found += [site.name for site in clients.active_sites(db, client_id)]
    found += [person.name for person in clients.contacts_of(db, [client_id])]
    return {_plain(name): name for name in found if len(_plain(name)) >= SHORTEST and _plain(name) not in GENERIC}


def found(db: Session, client_ids: Collection[str], texts: Iterable[str | None], own: str | None = None) -> list[str]:
    """The names of these clients that the texts hold. `own` is the client who will read them: what it also calls its
    own sites and people is no other client's."""
    others = {i for i in client_ids if i and i != own}
    if not others:
        return []
    said = _plain("\n".join(t for t in texts if t))
    if not said:
        return []
    known = clients.client_names(db, others | ({own} if own else set()))
    wanted: dict[str, str] = {}
    for client_id in others:
        wanted |= _names(db, client_id, known)
    if own:
        for name in _names(db, own, known):
            wanted.pop(name, None)
    return sorted(written for name, written in wanted.items() if re.search(rf"(?<!\w){re.escape(name)}(?!\w)", said))
