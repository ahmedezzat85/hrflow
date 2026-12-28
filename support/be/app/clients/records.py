"""What changing a site, a contact and a product line share (CLI-2, CLI-6). Every such change locks the client's row first, so two of them
at one client run one after the other. That keeps the rules that look at several rows: a name used once, one main contact, at
least one site, one line per product and site."""
from sqlalchemy.orm import Session

from app.clients.changing import UnknownClient
from app.clients.models import Client, ClientContact, ClientProduct, ClientSite


class RecordChanged(Exception):
    """Someone else saved or archived `record` after it was read, or the client was archived."""

    def __init__(self, record: Client | ClientSite | ClientContact | ClientProduct):
        super().__init__("changed by someone else")
        self.model, self.record_id = type(record), record.id


class Refused(Exception):
    """The change breaks a rule. `why` is a fixed text without anything typed; the screens know it."""

    def __init__(self, why: str):
        super().__init__(why)
        self.why = why


def lock(db: Session, client_id: str) -> Client:
    """The client, for a change of its sites, contacts or product lines. An archived one is restored first.
    The lock leaves the row free for a foreign key: a product line of one client names another one as distributor."""
    client = db.get(Client, client_id, with_for_update={"key_share": True})
    if client is None:
        raise UnknownClient
    if client.archived_at is not None:
        raise RecordChanged(client)
    return client


def read[R: (ClientSite, ClientContact, ClientProduct)](db: Session, model: type[R], client_id: str, record_id: str, version: int) -> R:
    """The site, contact or product line as the person saw it."""
    record = db.get(model, record_id)
    if record is None or record.client_id != client_id:
        raise UnknownClient
    if record.version != version or record.archived_at is not None:
        raise RecordChanged(record)
    return record


def added_before(db: Session, model: type[ClientSite] | type[ClientContact] | type[ClientProduct], client_id: str,
                 record_id: str, fields: dict) -> bool:
    """The browser makes the id, so a second press of "Add", or a retry after a lost answer, finds what is already saved.
    With another text it is no repeat: nothing typed may be dropped silently."""
    record = db.get(model, record_id)
    if record is None:
        return False
    if record.client_id != client_id:
        raise UnknownClient
    if record.archived_at is not None or any(getattr(record, name) != value for name, value in fields.items()):
        raise RecordChanged(record)
    return True
