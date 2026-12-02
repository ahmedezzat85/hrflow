"""
be/tests/test_clear_import_subscription_notes.py
The cleanup of importer-written subscription charge text keeps hand-typed notes and other variance reasons.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

from clear_import_subscription_notes import clear  # noqa: E402
from finance.models import SubscriptionChargeDB, SubscriptionDB, VendorDB  # noqa: E402
from db import get_db_context  # noqa: E402


@pytest.fixture
def db_session(app_client):
    with get_db_context() as session:
        yield session


def _seed(db):
    v = VendorDB(name="Mongo", category="SaaS")
    db.add(v)
    db.flush()
    s = SubscriptionDB(vendor_id=v.id, name="Mongo DB", amount=10.0, currency="USD", billing_cycle="monthly", next_renewal_date="2027-01-01")
    db.add(s)
    db.flush()
    rows = [
        ("2023-01-01", "Imported (batch 3, row MDB-1, file invoice-1.pdf).", "Historical import"),
        ("2023-02-01", "", "Historical import"),
        ("2023-03-01", "Paid by the CFO card", "Currency rounding"),
        ("2023-04-01", "Paid by the CFO card", "Historical import"),
    ]
    ids = []
    for d, note, reason in rows:
        c = SubscriptionChargeDB(subscription_id=s.id, billing_date=d, amount=10.0, currency="USD", status="settled", note=note, variance_reason=reason)
        db.add(c)
        db.flush()
        ids.append(c.id)
    db.commit()
    return ids


def test_dry_run_changes_nothing(db_session, tmp_path):
    ids = _seed(db_session)
    result = clear(db_session, apply=False)
    assert result == {"charges": 3, "notes_cleared": 1, "reasons_cleared": 3}
    db_session.expire_all()
    assert db_session.get(SubscriptionChargeDB, ids[0]).note.startswith("Imported (batch")


def test_apply_exports_then_clears_only_importer_text(db_session, tmp_path):
    ids = _seed(db_session)
    out = tmp_path / "notes.csv"
    clear(db_session, apply=True, export_path=str(out))
    db_session.expire_all()
    first, second, kept, mixed = (db_session.get(SubscriptionChargeDB, i) for i in ids)
    assert first.note == "" and first.variance_reason is None
    assert second.variance_reason is None
    assert kept.note == "Paid by the CFO card" and kept.variance_reason == "Currency rounding"
    assert mixed.note == "Paid by the CFO card" and mixed.variance_reason is None
    text = out.read_text(encoding="utf-8")
    assert "Imported (batch 3" in text and "Historical import" in text


def test_apply_requires_export_file(db_session):
    with pytest.raises(ValueError):
        clear(db_session, apply=True)
