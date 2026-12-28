"""The browser API of "Supported products" (CLI-4)."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.clients import products
from app.clients.models import ProductSetting
from app.service.api import ChangedByOther, changed_by_other
from app.service.sign_in import SignedIn, require_permission

READ = require_permission("contracts.client.read")
WRITE = require_permission("contracts.client.write")

router = APIRouter(prefix="/api/products")
ID = r"^[0-9A-Za-z-]{1,36}$"


class InvoiceAs(BaseModel):
    id: str
    name: str
    code: str
    archived: bool


class Product(BaseModel):
    id: str
    name: str
    code: str
    is_supported: bool
    included_in_subscription: bool
    invoice_as: InvoiceAs | None  # null: as itself
    version: int


class ProductList(BaseModel):
    products: list[Product]


class ProductSettings(BaseModel):
    is_supported: bool
    included_in_subscription: bool
    invoice_as_product_id: str | None = Field(None, pattern=ID)
    version: int = Field(ge=0, lt=2**31)  # as read; 0 when nobody saved settings yet


@router.get("", response_model=ProductList)
def list_products(request: Request, who: SignedIn = Depends(READ)):
    """HRFlow's active products by name, each with our settings."""
    with request.app.state.sessions() as db:
        return {"products": products.list_products(db)}


@router.put("/{product_id}/settings", status_code=204, response_model=None,
            responses={409: {"model": ChangedByOther}})
def save_product_settings(product_id: str, new: ProductSettings, request: Request,
                          who: SignedIn = Depends(WRITE)):
    """409 when someone else saved them first: nothing is changed, and the page reads the list again."""
    with request.app.state.sessions() as db:
        try:
            if "\0" in product_id:
                raise products.UnknownProduct
            products.save_settings(db, product_id, **new.model_dump())
            db.commit()
        except products.UnknownProduct:
            raise HTTPException(status_code=404, detail="not found")
        except products.NotAChoice:
            raise HTTPException(status_code=422, detail="not a choice for invoice_as_product_id")
        except products.ChangedMeanwhile:
            return changed_by_other(db, ProductSetting, product_id)
