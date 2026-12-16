"""
be/tests/test_insurance_consumption_year.py
A category's annual_limit is per calendar year: claims from other years never count against the current limit.
"""
from datetime import date

from db import get_db_context
from models_db import InsuranceCategoryDB, InsuranceClaimDB
from services.insurance_consumption import compute_consumption

EMPLOYEES = [{"id": 1, "name": "Alice"}]
CATEGORIES = [{"id": 1, "name": "Dental", "annual_limit": 10000}]


def _claim(amount, day):
    return {"employee_id": 1, "category": "Dental", "amount": amount, "status": "Approved", "date": day}


def _consumed(claims, today):
    return compute_consumption(EMPLOYEES, CATEGORIES, claims, today=today)[0]["total_consumed"]


def test_only_claims_of_the_current_year_are_consumed():
    claims = [_claim(10000, "2025-12-31"), _claim(1200, "2026-01-01"), _claim(300, "2026-12-31")]
    assert _consumed(claims, date(2025, 12, 31)) == 10000
    assert _consumed(claims, date(2026, 1, 1)) == 1500
    assert _consumed(claims, date(2027, 1, 1)) == 0


def test_claims_without_a_readable_date_are_not_consumed():
    claims = [_claim(100, ""), _claim(200, "not a date"), _claim(400, None), _claim(800, "2026/02/01")]
    assert _consumed(claims, date(2026, 6, 1)) == 800


def test_consumption_endpoint_drops_last_year(app_client, admin_cookies):
    year = date.today().year
    with get_db_context() as db:
        db.add(InsuranceCategoryDB(name="Year Test", annual_limit=1000))
        for amount, day in ((1000, f"{year - 1}-06-15"), (250, f"{year}-01-01")):
            db.add(InsuranceClaimDB(employee_id=2, employee_name="Employee 2", category="Year Test",
                                    provider="Clinic", amount=amount, date=day, status="Approved"))
        db.commit()

    rows = app_client.get("/api/insurance/consumption?employee_id=2", cookies=admin_cookies).json()
    cat = next(c for c in rows[0]["categories"] if c["category"] == "Year Test")
    assert (cat["consumed"], cat["remaining"], cat["status"]) == (250, 750, "ok")
