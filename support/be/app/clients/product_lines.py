"""The products a client uses (CLI-6): one line for each product and site, with how it was bought.

- **Choices:** an active product marked "we support this". A line keeps its product when that is archived or no longer
  supported later; it only cannot be chosen again.
- **Bought through:** a distributor, direct from us, or "not set", which is not the same as direct. A distributor is a
  client record like any other; a client cannot buy through itself, and an archived one stays only on its old lines.
- **One line per product and site** among those not archived; the same product is allowed at another site.
- **The installation date** starts nothing by itself. Staff start the free first year from it (CON-11).
"""
import datetime as dt
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import guard
from app.clients.models import (DIRECT, NOT_SET, THROUGH_DISTRIBUTOR, Client, ClientProduct, ClientSite, ProductRef,
                                ProductSetting)
from app.clients.records import Refused, added_before, lock, read

BOUGHT = (NOT_SET, DIRECT, THROUGH_DISTRIBUTOR)


def _fields(site_id: str, product_id: str, bought: str, distributor_id: str, installed_on: dt.date | None) -> dict:
    """As stored. A distributor counts only when the line was bought through one."""
    return {"site_id": site_id, "product_id": product_id, "bought": bought,
            "distributor_id": (distributor_id or None) if bought == THROUGH_DISTRIBUTOR else None,
            "installed_on": installed_on}


def _check(db: Session, client_id: str, line: ClientProduct | None, fields: dict) -> None:
    """Only what changes is checked, so that an old line can be saved again after its product was archived."""
    def changed(name: str) -> bool:
        return line is None or fields[name] != getattr(line, name)

    if fields["bought"] not in BOUGHT:
        raise Refused("unknown way of buying")
    if changed("site_id"):
        site = db.get(ClientSite, fields["site_id"])
        if site is None or site.client_id != client_id or site.archived_at is not None:
            raise Refused("unknown site")
    if changed("site_id") or changed("product_id"):  # to another site is adding it there
        # Locked until the commit, so that a message cannot archive it in between.
        product = db.get(ProductRef, fields["product_id"], with_for_update={"read": True}, populate_existing=True)
        setting = db.get(ProductSetting, fields["product_id"])
        if product is None or not product.is_active or setting is None or not setting.is_supported:
            raise Refused("product cannot be chosen")
    if fields["bought"] == THROUGH_DISTRIBUTOR:
        if fields["distributor_id"] is None:
            raise Refused("distributor is needed")
        if fields["distributor_id"] == client_id:
            raise Refused("own distributor")
        if changed("distributor_id"):
            # Waits for that client being archived or moved (CON-12) and then sees it archived. Not a stronger lock:
            # two clients can be each other's distributor, and adding both lines at once would deadlock.
            distributor = db.get(Client, fields["distributor_id"], with_for_update={"read": True, "key_share": True},
                                 populate_existing=True)
            if distributor is None or distributor.archived_at is not None:
                raise Refused("distributor cannot be chosen")
    if changed("site_id") or changed("product_id"):
        same = select(ClientProduct.id).where(
            ClientProduct.site_id == fields["site_id"], ClientProduct.product_id == fields["product_id"],
            ClientProduct.archived_at.is_(None))
        if line is not None:
            same = same.where(ClientProduct.id != line.id)
        if db.scalar(same.limit(1)):
            raise Refused("product is at this site")


def add_line(db: Session, client_id: str, line_id: str, *, sold: bool = False, **typed) -> None:
    """`sold`: added by a contract that pays for its support, so no cover of its own is asked for (CON-13)."""
    lock(db, client_id)
    fields = _fields(**typed)
    if added_before(db, ClientProduct, client_id, line_id, fields):
        return
    _check(db, client_id, None, fields)
    db.add(ClientProduct(id=line_id, client_id=client_id, **fields))
    db.flush()
    if not sold:
        guard.tell("line_added", db, guard.lines_where(db, ClientProduct.id == line_id)[0])


def line_for(db: Session, client_id: str, site_id: str, product_id: str, *, bought: str = NOT_SET,
             distributor_id: str | None = None, may_add: bool = True, sold: bool = True) -> str | None:
    """The id of the client's line for this product at this site, adding the line if there is none yet. For a deal that
    names a product the client does not have (CON-1b). `bought` and `distributor_id` count only for a line added here.
    `sold` off: no contract pays for it, as for a ticket (TKT-1), so its cover is asked for as for any new product.
    None: there is no line and `may_add` is off, so nothing was added. The caller has locked the client."""
    found = db.scalar(select(ClientProduct.id).where(
        ClientProduct.client_id == client_id, ClientProduct.site_id == site_id,
        ClientProduct.product_id == product_id, ClientProduct.archived_at.is_(None)))
    if found or not may_add:
        return found
    line_id = str(uuid.uuid4())
    add_line(db, client_id, line_id, site_id=site_id, product_id=product_id, bought=bought,
             distributor_id=distributor_id or "", installed_on=None, sold=sold)
    return line_id


def line_now(db: Session, client_id: str, site_id: str, product_id: str) -> tuple[str, int] | None:
    """The id and version of the client's line for this product at this site. The caller has locked the client."""
    row = db.execute(select(ClientProduct.id, ClientProduct.version).where(
        ClientProduct.client_id == client_id, ClientProduct.site_id == site_id,
        ClientProduct.product_id == product_id, ClientProduct.archived_at.is_(None))).first()
    return None if row is None else (row.id, row.version)


def save_line(db: Session, client_id: str, line_id: str, version: int, **typed) -> None:
    lock(db, client_id)
    line = read(db, ClientProduct, client_id, line_id, version)
    fields = _fields(**typed)
    _check(db, client_id, line, fields)
    new_product = fields["product_id"] != line.product_id
    if (fields["site_id"], fields["product_id"]) != (line.site_id, line.product_id):
        guard.check("line_change", db, guard.lines_where(db, ClientProduct.id == line.id)[0])
    for field, value in fields.items():
        setattr(line, field, value)
    db.flush()
    if new_product:
        guard.tell("line_added", db, guard.lines_where(db, ClientProduct.id == line.id)[0])


def set_bought(db: Session, client_id: str, line_id: str, bought: str, distributor_id: str) -> None:
    """How a line that says "not set" was bought, asked when a ticket is finished (TKT-4). The caller has locked the
    client."""
    line = db.get(ClientProduct, line_id, populate_existing=True)
    if line.bought != NOT_SET or bought == NOT_SET:
        return
    fields = _fields(line.site_id, line.product_id, bought, distributor_id, line.installed_on)
    _check(db, client_id, line, fields)
    line.bought, line.distributor_id = fields["bought"], fields["distributor_id"]
    db.flush()


def seen_line(db: Session, client_id: str, line_id: str, version: int) -> None:
    """Raises RecordChanged unless the line is still as the person saw it. The caller has locked the client."""
    read(db, ClientProduct, client_id, line_id, version)


def set_installed_on(db: Session, line_id: str, installed_on: dt.date) -> None:
    """Saves the installation date of a line that has none (CON-11). The caller has locked the client."""
    line = db.get(ClientProduct, line_id, populate_existing=True)
    if line.installed_on is None:
        line.installed_on = installed_on
        db.flush()


def archive_line(db: Session, client_id: str, line_id: str, version: int) -> None:
    lock(db, client_id)
    line = read(db, ClientProduct, client_id, line_id, version)
    guard.check("lines_archive", db, guard.lines_where(db, ClientProduct.id == line.id))
    line.archived_at = dt.datetime.now(dt.timezone.utc)
    db.flush()
