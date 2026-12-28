"""Messages the clients module receives from HRFlow (MSG-3c). Loaded by app.registry.load_message_handlers."""
import datetime as dt

from app.clients.models import ProductRef
from app.service.inbox import register


def store_product(session, record_id: str, version: int, content: dict) -> None:
    """Saves HRFlow's content of one product, with its version. The caller has locked the record's version and decided
    that this content is to be kept. The product's settings are in their own table and are not touched."""
    row = session.get(ProductRef, record_id)
    if row is None:
        row = ProductRef(id=record_id)
        session.add(row)
    row.name, row.code, row.product_type = content["name"], content["code"], content["type"]
    row.is_active = content["active"]
    row.version, row.received_at = version, dt.datetime.now(dt.timezone.utc)


@register("product.changed", 1)
def apply_product_change(session, envelope) -> None:
    store_product(session, envelope.record_id, envelope.record_version, envelope.payload)
