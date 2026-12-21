"""Tax status of a vendor bill (D-065): a label for the accountant. It never changes an amount.

Only EGP bills have one: a bill in any other currency is always empty.
On an EGP bill, empty means "not decided yet". A bill entered or submitted by a person needs one to leave Draft, except a bill of an
Overseas-paid subscription (SUB- number), which is outside the local book. Automatic paths (subscription charges,
bulk import) take the vendor's default and are never blocked by a missing one.
"""
TAXABLE = "taxable"
NON_TAXABLE = "non_taxable"
TAX_STATUSES = (TAXABLE, NON_TAXABLE)
MISSING = "missing"  # list filter only: no value yet
LABELS = {TAXABLE: "Taxable", NON_TAXABLE: "Non-taxable"}


MISC_VENDOR = "miscellaneous"  # a vendor of this name is petty cash: its bills differ, so it has no default


def default_for_vendor(name):
    """What a new vendor's bills are labelled unless someone says otherwise: taxable, except Miscellaneous (D-069)."""
    return None if str(name or "").strip().lower().startswith(MISC_VENDOR) else TAXABLE


CURRENCY = "EGP"  # the only currency the label applies to
NOT_APPLICABLE = "Only EGP bills have a tax status."


def applies(currency):
    return str(currency or "").strip().upper() == CURRENCY


def parse(value):
    """A value typed in a file ("Taxable", "non-taxable") as a stored code; None when empty or unknown."""
    code = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    return code if code in TAX_STATUSES else None
