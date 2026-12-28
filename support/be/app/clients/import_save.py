"""What the spreadsheet import adds to clients, sites and product lines (CON-9b). Nothing here rolls back: the import
saves everything in one transaction of its own, or nothing."""
import datetime as dt
import uuid

from sqlalchemy.orm import Session

from app.clients import product_lines, sites
from app.clients.adding import FIRST_SITE
from app.clients.models import DIRECT, NOT_SET, THROUGH_DISTRIBUTOR, Client, ClientProduct, ClientSite


def add_client(db: Session, name: str, *, distributor: bool) -> str:
    client = Client(id=str(uuid.uuid4()), name=name, added_as_distributor=distributor)
    db.add(client)
    db.flush()
    return client.id


def add_site(db: Session, client_id: str, name: str = FIRST_SITE) -> str:
    site_id = str(uuid.uuid4())
    sites.add_site(db, client_id, site_id, name=name, time_zone=ClientSite.time_zone.default.arg)
    return site_id


def add_product(db: Session, client_id: str, site_id: str, product_id: str, *, line_id: str | None,
                distributor_id: str | None, installed_on: dt.date | None) -> tuple[str, bool]:
    """The client's line for this product at this site, added if `line_id` is None. A saved line gets only what it does
    not say yet: how it was bought when the file names a distributor, and the installation date. Returns the line and
    whether anything was added or filled in."""
    if line_id is None:
        line_id = str(uuid.uuid4())
        # CON-13: pass sold=True once add_line has it, so no "to confirm" cloud cover is made for imported lines.
        product_lines.add_line(db, client_id, line_id, site_id=site_id, product_id=product_id,
                               bought=THROUGH_DISTRIBUTOR if distributor_id else DIRECT,
                               distributor_id=distributor_id or "", installed_on=installed_on)
        return line_id, True
    line = db.get(ClientProduct, line_id)
    changed = False
    if distributor_id and line.bought == NOT_SET:
        line.bought, line.distributor_id = THROUGH_DISTRIBUTOR, distributor_id
        changed = True
    if installed_on and line.installed_on is None:
        line.installed_on = installed_on
        changed = True
    db.flush()
    return line_id, changed
