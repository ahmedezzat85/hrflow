"""The currencies a contract can use. The only list: the database checks the three-letter form, so a new currency needs no
migration. Amounts are exact decimals and are never added across currencies."""
CURRENCIES = ("EGP", "USD")
DEFAULT_CURRENCY = CURRENCIES[0]
