"""HRFlow's products and our three settings of each (CLI-4).

- **From HRFlow, read-only:** name and code. They change only by messages.
- **Our settings** have their own table. No row means version 0: not supported, not included, invoiced as itself.
- **Archived products** are not listed and cannot be chosen under "invoice its support as". A choice that was archived
  later stays until someone changes it, and the page warns.
"""
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased
from sqlalchemy.orm.exc import StaleDataError

from app.clients.models import ProductRef, ProductSetting


class UnknownProduct(Exception):
    """There is no such active product."""


class NotAChoice(Exception):
    """The support of this product cannot be invoiced as that one: unknown, archived, or the product itself."""


class ChangedMeanwhile(Exception):
    """Someone else saved these settings after they were read."""


@dataclass(frozen=True)
class InvoiceAs:
    id: str
    name: str
    code: str
    archived: bool


@dataclass(frozen=True)
class Product:
    id: str
    name: str
    code: str
    is_supported: bool
    included_in_subscription: bool
    invoice_as: InvoiceAs | None  # None: as itself
    version: int


def list_products(db: Session) -> list[Product]:
    other = aliased(ProductRef)
    rows = db.execute(select(ProductRef, ProductSetting, other)
                      .outerjoin(ProductSetting, ProductSetting.product_id == ProductRef.id)
                      .outerjoin(other, other.id == ProductSetting.invoice_as_product_id)
                      .where(ProductRef.is_active).order_by(func.lower(ProductRef.name), ProductRef.id))
    return [Product(p.id, p.name, p.code, bool(s and s.is_supported), bool(s and s.included_in_subscription),
                    InvoiceAs(o.id, o.name, o.code, not o.is_active) if o else None, s.version if s else 0)
            for p, s, o in rows]


def save_settings(db: Session, product_id: str, version: int, *, is_supported: bool, included_in_subscription: bool,
                  invoice_as_product_id: str | None) -> None:
    """Saves the three settings, when nobody saved them after `version` was read."""
    # Locked until the commit, so that a message cannot archive them in between. Always in the same order.
    refs = {p.id: p for p in db.scalars(
        select(ProductRef).where(ProductRef.id.in_({product_id, invoice_as_product_id} - {None})).order_by(ProductRef.id)
        .with_for_update(read=True).execution_options(populate_existing=True))}
    if product_id not in refs or not refs[product_id].is_active:
        raise UnknownProduct
    row = db.get(ProductSetting, product_id)
    if version != (row.version if row else 0):
        raise ChangedMeanwhile
    if invoice_as_product_id is not None and (row is None or invoice_as_product_id != row.invoice_as_product_id):
        chosen = refs.get(invoice_as_product_id)
        if chosen is None or not chosen.is_active or chosen.id == product_id:
            raise NotAChoice
    if row is None:
        if not (is_supported or included_in_subscription or invoice_as_product_id):
            return  # the same as no row
        row = ProductSetting(product_id=product_id)
        db.add(row)
    row.is_supported, row.included_in_subscription = is_supported, included_in_subscription
    row.invoice_as_product_id = invoice_as_product_id
    try:
        db.flush()
    except (StaleDataError, IntegrityError):  # another save came between; two first saves meet at the primary key
        db.rollback()
        raise ChangedMeanwhile from None


@dataclass(frozen=True)
class SupportedProduct:
    id: str
    name: str
    code: str
    is_active: bool
    is_supported: bool
    included_in_subscription: bool


def supported_products(db: Session, *where) -> list[SupportedProduct]:
    """What other modules need of each product, by name."""
    rows = db.execute(select(ProductRef, ProductSetting)
                      .outerjoin(ProductSetting, ProductSetting.product_id == ProductRef.id)
                      .where(*where).order_by(func.lower(ProductRef.name), ProductRef.id))
    return [SupportedProduct(p.id, p.name, p.code, p.is_active, bool(s and s.is_supported),
                             bool(s and s.included_in_subscription)) for p, s in rows]


def supported_product(db: Session, product_id: str, lock: bool = False) -> SupportedProduct | None:
    """`lock`: until the caller commits, no message archives the product, its settings are not saved, and another
    caller with `lock` waits."""
    if lock:  # NO KEY UPDATE: rows that only name the product are not held up
        db.execute(select(ProductRef.id).where(ProductRef.id == product_id).with_for_update(key_share=True))
    found = supported_products(db, ProductRef.id == product_id)
    return found[0] if found else None
