"""The accountant's vocabulary: columns, categories and the default Arabic wording (D-067).

These are built-in defaults. A line the rules cannot place stays visible and is marked pending.
"""

SHEET_TITLE = "المصروفات"

MONTHS = ["يناير", "فبراير", "مارس", "ابريل", "مايو", "يونيه",
          "يوليو", "اغسطس", "سبتمبر", "اكتوبر", "نوفمبر", "ديسمبر"]

# Summary grid columns D..Z, in the order the accountant uses
CATEGORIES = [
    "أجور ومرتبات", "ضرائب", "تأمينات اجتماعية", "إيجار", "مستلزمات كمبيوتر", "كهرباء", "انترنت", "رسوم", "بوفيه",
    "انتقالات", "م. دعاية وإعلان", "نثريات", "تأمين طبي", "تليفون ارضى", "أثاث", "مصاريف بنكية", "محاسب قانوني",
    "ضيافة", "عمالة مؤقتة", "إكراميات", "تجهيزات", "أصول", "أدوات كتابية",
]
REVENUE_CATEGORIES = ["عموله"]

SALARIES = "أجور ومرتبات"
TAXES = "ضرائب"
SOCIAL_INSURANCE = "تأمينات اجتماعية"
MEDICAL = "تأمين طبي"
BANK_FEES = "مصاريف بنكية"

TAXABLE = "ضريبي"
NON_TAXABLE = "غير ضريبي"
TAX_LABELS = {"taxable": TAXABLE, "non_taxable": NON_TAXABLE}
# Used only when a line has no label of its own (D-070): the accountant's sheet always files these categories this way
CATEGORY_TAX = {"تأمين طبي": NON_TAXABLE, "انتقالات": NON_TAXABLE, "انترنت": TAXABLE}
MISC_KEEPS_CATEGORY = ("انترنت",)                   # a Miscellaneous bill of this category keeps it instead of نثريات (D-072)
ASSET_TAX = TAXABLE                                  # machines and furniture, as the hand sheet files them (D-071)
ROBOT_BILL_CATEGORY = "robot"                        # the bill's own category: robot costs are non-taxable (D-071)
CUSTOMS_WORDS = r"customs|gomroky|جمرك|تخليص"             # customs: non-taxable (D-072)
TIPS_WORDS = r"ekram|\btips?\b|إكرام"                # tips in a bill's item text: non-taxable (D-071)

# HRFlow category name (lower case) -> accountant category. Anything else is pending.
CATEGORY_MAP = {
    "salaries": SALARIES,
    "taxes": TAXES,
    "social insurance": SOCIAL_INSURANCE,
    "medical insurance": MEDICAL,
    "kitchen supplies": "بوفيه",
    "electricity": "كهرباء",
    "internet": "انترنت",
    "landline": "تليفون ارضى",
    "bank fees": BANK_FEES,
    "transportation": "انتقالات",
    "rent": "إيجار",
    "office furniture": "أثاث",
    "stationary": "أدوات كتابية",
    "stationery": "أدوات كتابية",
    "computers": "مستلزمات كمبيوتر",
    "computer accesories": "مستلزمات كمبيوتر",
    "computer accessories": "مستلزمات كمبيوتر",
    "legal & accountant": "محاسب قانوني",
    "events": "ضيافة",
    "facilities & maintenance": "تجهيزات",
    "infrastructure": "أصول",
    "robot/r&d equipment": "أصول",
    "other": "نثريات",
    "operating expense": "نثريات",
    "robot": "نثريات",
    "saas": "نثريات",
}
# A bill from this vendor is petty cash (نثريات) whatever its category; its detail text is the description
MISC_VENDOR = "miscellaneous"
# ...except a machine or a piece of furniture, which is an asset (أصول)
ASSET_CATEGORY = "أصول"
ASSET_WORDS = (r"machine|server|printer|computer|laptop|desktop|\bpc\b|furniture|desk|chair|cabinet|shelf|shelves|sofa|"
               r"ماكينة|ماكينه|سيرفر|طابعة|كمبيوتر|لابتوب|أثاث|اثاث|مكتب|كرسي|دولاب|خزانة")

# Used when HRFlow's category has no match, so no bill is left without a category (it is listed on the Review tab)
FALLBACK_CATEGORY = "نثريات"

# Money in from the overseas book is shown as an invoice: YY + this code + a four-digit sequence (26010001)
OVERSEAS_INVOICE_CODE = "01"

# English wording the accountant already has a fixed Arabic for. Matched in lower case on the whole text, or on its
# start (the rest, such as an air waybill number, is kept). Anything else is translated (translation.py).
GLOSSARY = {
    "transportation": "مصاريف مواصلات",
    "ekramiat (tips)": "إكراميات",
    "gomroky (customs)": "مصاريف تخليص جمركي",
    "robot": "روبوت",
    "flash memory": "فلاش ميموري",
    "tools": "أدوات",
    "antennas": "هوائيات",
    "ethernet cables": "كابلات إيثرنت",
    "other": "مصروفات أخرى",
}

# Fixed wording. The bill's own text is not used for these (it can name a person).
FIXED_DESCRIPTIONS = {
    "بوفيه": "شراء مستلزمات للبوفيه",
    MEDICAL: "تأمين طبي",
}
# Fixed wording followed by the vendor name
VENDOR_DESCRIPTIONS = {
    "كهرباء": "فاتورة كهرباء",
    "انترنت": "فاتورة انترنت",
    "تليفون ارضى": "فاتورة تليفون ارضى",
}

OBLIGATION_DESCRIPTIONS = {
    "income_tax": "ضرائب كسب العمل",
    "social_insurance_employee": "تأمينات اجتماعية (حصة العاملين)",
    "social_insurance_employer": "تأمينات اجتماعية (حصة الشركة)",
    "health_insurance": "التأمين الصحي",
    "sales_tax": "ضريبة القيمة المضافة",
    "withholding_tax": "ضريبة الخصم والتحصيل",
    "other_statutory": "سداد ضريبي",
}
SOCIAL_OBLIGATIONS = ("social_insurance_employee", "social_insurance_employer")

# The four EGP columns of each وارد / منصرف group, in sheet order
SLOTS = ["arab", "cib", "nbk", "cash"]
SLOT_HEADERS = {"arab": "البنك العربي", "cib": "CIB", "nbk": "NBK", "cash": "الخزينة"}
BANK_NAMES = {"arab": "البنك العربي", "cib": "CIB", "nbk": "NBK", "cash": "الخزينة"}
FEE_BANK_NAMES = {"arab": "ARAB BANK", "cib": "CIB", "nbk": "NBK", "cash": "الخزينة"}


def month_label(period: str) -> str:
    """'2025-01' -> 'يناير 2025'; anything else is returned unchanged."""
    try:
        year, month = str(period).split("-")[:2]
        return f"{MONTHS[int(month) - 1]} {year}"
    except (ValueError, IndexError):
        return str(period or "")
