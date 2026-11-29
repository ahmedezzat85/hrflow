"""
be/finance/company_defaults.py
The company's legal entities and the defaults new finance records start with, defined once (audit 2026-11, M-9).

These values used to be repeated as literals across models, schemas, repositories, services, the activity drawer and
the browser (the bill form, its HTML options). Everything now reads them from here; the browser gets them from
GET /api/finance/company-defaults. Changing a default is a one-line change in this file.
"""
from typing import Dict, List

# Legal entities a bill can belong to: stored value and the label the form shows
LEGAL_ENTITIES: List[Dict[str, str]] = [
    {"value": "Voyance Health Inc", "label": "Voyance Health Inc (US)"},
    {"value": "Voyance Egypt LLC", "label": "Voyance Egypt LLC (EG)"},
]
# A bill entered on the form belongs to the US entity unless the person picks another
DEFAULT_BILL_LEGAL_ENTITY = "Voyance Health Inc"
# Bills imported from the Egyptian books belong to the Egyptian entity
DEFAULT_IMPORT_LEGAL_ENTITY = "Voyance Egypt LLC"

# A new customer or vendor starts with these when the form leaves them empty
DEFAULT_COUNTRY = "Egypt"
DEFAULT_PAYMENT_TERMS_DAYS = 30
DEFAULT_CUSTOMER_CURRENCY = "USD"
DEFAULT_VENDOR_CURRENCY = "EGP"


def as_dict() -> dict:
    return {
        "legal_entities": LEGAL_ENTITIES,
        "default_bill_legal_entity": DEFAULT_BILL_LEGAL_ENTITY,
        "default_import_legal_entity": DEFAULT_IMPORT_LEGAL_ENTITY,
        "default_country": DEFAULT_COUNTRY,
        "default_payment_terms_days": DEFAULT_PAYMENT_TERMS_DAYS,
        "default_customer_currency": DEFAULT_CUSTOMER_CURRENCY,
        "default_vendor_currency": DEFAULT_VENDOR_CURRENCY,
    }
