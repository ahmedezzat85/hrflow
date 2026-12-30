"""MSG-3a: the messages HRFlow will send, as Support reads them, and the cleaning of names, phones and tax numbers.
HRFlow checks the same examples in be/tests/test_record_versions.py."""
import glob
import os
import tomllib

import pytest

from platform_kit import messages
from platform_kit.messages import ContractError, Envelope
from platform_kit.names import clean_name
from app.clients.models import ProductRef
from app.clients.search_text import clean_phone, clean_tax_number
from app.service.models import HolidayRef, StaffRef

CONTRACTS = ("product.changed", "staff.changed", "holidays.changed")


@pytest.mark.parametrize("kind", CONTRACTS)
def test_the_example_is_accepted_and_an_unknown_field_is_not(kind):
    example = messages.example(f"{kind}.v1")
    assert Envelope.from_dict(example).to_dict() == example and example["type"] == kind
    with pytest.raises(ContractError):
        Envelope.from_dict(example | {"payload": example["payload"] | {"extra": 1}})


def test_what_a_message_may_hold_fits_the_table():
    def limits(name, key=None):
        properties = messages._validator(name).schema["properties"]
        properties = properties[key]["items"]["properties"] if key else properties
        return {k: v.get("maxLength") for k, v in properties.items()}

    def size(column):
        return column.type.length

    p, s = ProductRef.__table__.c, StaffRef.__table__.c
    assert limits("product.changed.v1") == {"name": size(p.name), "code": size(p.code), "type": size(p.product_type),
                                            "active": None}
    assert limits("staff.changed.v1") == {"name": size(s.name), "email": size(s.email), "active": None,
                                          "may_work_tickets": None}
    assert limits("holidays.changed.v1", "holidays")["name"] == size(HolidayRef.__table__.c.name)


def test_the_installed_package_includes_contracts_and_examples():
    kit = os.path.dirname(messages.CONTRACTS_DIR)
    with open(os.path.join(os.path.dirname(kit), "pyproject.toml"), "rb") as fh:
        patterns = tomllib.load(fh)["tool"]["setuptools"]["package-data"]["platform_kit"]
    packed = {f for pattern in patterns for f in glob.glob(pattern, root_dir=kit)}
    there = {os.path.relpath(f, kit) for f in glob.glob(f"{messages.CONTRACTS_DIR}/**/*.json", recursive=True)}
    assert there == packed
    assert {f"contracts/examples/{kind}.v1.json" for kind in CONTRACTS} <= packed


@pytest.mark.parametrize("typed, same", [
    ("Al Noor  Clinic", " AL NOOR clinic"),
    ("أحمد", "احمد"), ("إحسان", "احسان"), ("آمال", "امال"), ("ٱلنور", "النور"),
    ("مستشفى", "مستشفي"), ("مستشفی", "مستشفي"),
    ("عيادة", "عياده"),
    ("مُسْتَشْفًى", "مستشفى"),
    ("النـــور", "النور"),
    ("النور\u200f", "النور"), ("ﺍﻟﻨﻮﺭ", "النور"), ("شكرا\ufe70", "شكرا"),
    ("Al Noor — Cairo", "al noor cairo"),
])
def test_spellings_that_are_the_same_name(typed, same):
    assert clean_name(typed) == clean_name(same) != ""
    assert clean_name(clean_name(typed)) == clean_name(typed)


def test_other_names_stay_different():
    for a, b in (("نور", "نار"), ("سلوى", "سلوان"), ("Al-Noor", "Al Noor"), ("Clinic 1", "Clinic 2"), ("مؤمن", "مومن")):
        assert clean_name(a) != clean_name(b)
    assert clean_name(None) == clean_name("  ") == clean_name("ـَ") == ""


@pytest.mark.parametrize("typed, clean", [
    ("+20 100 000 0001", "201000000001"), ("0020 100-000-0001", "201000000001"), ("(0100) 000 0001", "201000000001"),
    ("٠١٠٠٠٠٠٠٠٠١", "201000000001"), ("+20 (0)100 000 0001", "201000000001"), ("02 2000 0001", "20220000001"),
    ("+966 50 000 0001", "966500000001"), ("16000", "16000"), ("none", None), ("", None), (None, None),
])
def test_phone_numbers(typed, clean):
    assert clean_phone(typed) == clean


def test_tax_numbers():
    assert clean_tax_number("100-200 300") == clean_tax_number("١٠٠٢٠٠٣٠٠") == "100200300"
    assert clean_tax_number("gb 12") == "GB12" and clean_tax_number(" - ") is None
