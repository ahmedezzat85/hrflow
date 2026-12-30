"""MSG-3d: HRFlow answers with all its products, staff or holidays, in pages, to the Support service only. Made-up data."""
import logging
import threading
import uuid

import pytest

pytest.importorskip("platform_kit")

from platform_kit.messages import Envelope  # noqa: E402
from test_record_changes import _edit, _holiday, _product, _saved, _user  # noqa: E402
from test_sign_in_access_race import pg  # noqa: E402,F401
from test_sign_in_codes import link_on, reports, support  # noqa: E402,F401

URL = "/internal/v1/snapshot"


@pytest.fixture()
def make(link_on):  # noqa: F811
    from db import get_session_factory

    return get_session_factory()


@pytest.fixture()
def small_pages(monkeypatch):
    from platform_link import snapshot

    monkeypatch.setattr(snapshot, "PAGE", 2)


def _page(client, kind, after=None, signer=support):
    return client.get(f"{URL}/{kind}", params={"after": after} if after else None, headers=signer.headers("hrflow"))


def _all(client, kind, between=lambda number: None):
    """({record id: message}, ids not sent, page sizes). Every record must follow its contract and come once."""
    found, not_sent, sizes, after = {}, [], [], None
    while True:
        answer = _page(client, kind, after)
        assert answer.status_code == 200 and answer.headers["cache-control"] == "no-store", answer.text
        page = answer.json()
        assert set(page) == {"records", "not_sent", "next"}
        for record in page["records"]:
            assert record["record_id"] not in found
            found[record["record_id"]] = Envelope.from_dict(record)
        not_sent += page["not_sent"]
        sizes.append(len(page["records"]) + len(page["not_sent"]))
        after = page["next"]
        if after is None:
            return found, not_sent, sizes
        between(len(sizes))


def test_products_come_in_pages_with_only_the_fields_of_their_message(link_on, make, small_pages):  # noqa: F811
    from finance.models import ProductDB

    saved = [_saved(make, _product(name=f"Example {n}", code=f"SN-{uuid.uuid4().hex[:6]}")) for n in range(5)]
    _edit(make, ProductDB, saved[0][0], name="Example Renamed")
    _edit(make, ProductDB, saved[1][0], is_active=False)
    found, not_sent, sizes = _all(link_on, "products")
    assert not_sent == [] and len(sizes) > 2 and set(sizes[:-1]) == {2} and sizes[-1] in (1, 2)
    assert list(found) == sorted(found)
    with make() as db:
        for _id, public_id in saved:
            row = db.query(ProductDB).filter(ProductDB.public_id == public_id).one()
            sent = found[public_id]
            assert (sent.type, sent.producer, sent.record_version) == ("product.changed", "hrflow", row.record_version)
            assert sent.payload == {"name": row.name, "code": row.code, "type": "license", "active": row.is_active}
    assert found[saved[0][1]].record_version == 2 and found[saved[1][1]].payload["active"] is False


def test_staff_hold_name_email_active_the_ticket_answer_and_nothing_else(link_on, make):  # noqa: F811
    from datetime import datetime

    here = _saved(make, _user())[1]
    no_name = _saved(make, _user(name=None))[1]
    left = _saved(make, _user(archived_at=datetime(2031, 1, 1)))[1]
    found, _not_sent, _sizes = _all(link_on, "staff")
    assert {found[i].type for i in (here, no_name, left)} == {"staff.changed"}
    assert all(set(sent.payload) == {"name", "email", "active", "may_work_tickets"} for sent in found.values())
    assert (found[here].payload["name"], found[no_name].payload["name"]) == ("Mona Example", "")
    assert [found[i].payload["active"] for i in (here, no_name, left)] == [True, True, False]


def test_holidays_are_one_record_with_the_whole_list(link_on, make):  # noqa: F811
    from models_db import HolidayListVersionDB

    name = f"Example Day {uuid.uuid4().hex[:6]}"
    _saved(make, _holiday(name))
    found, _not_sent, sizes = _all(link_on, "holidays")
    with make() as db:
        assert found["holidays"].record_version == db.query(HolidayListVersionDB).one().version
    assert sizes == [1] and list(found) == ["holidays"]
    assert {"name": name, "first_day": "2031-03-03", "last_day": "2031-03-03"} in found["holidays"].payload["holidays"]


def test_a_record_that_breaks_its_contract_is_named_and_does_not_stop_the_others(link_on, make):  # noqa: F811
    good, bad = _saved(make, _product())[1], _saved(make, _product(name="Too long " * 40))[1]
    lines = []
    handler = logging.Handler()  # HRFlow's loggers do not pass records up to the root logger
    handler.emit = lambda record: lines.append(record.getMessage())
    logger = logging.getLogger("hrflow.platform_link")
    logger.addHandler(handler)
    was_disabled, logger.disabled = logger.disabled, False  # the migration test's alembic log set-up turns it off
    try:
        found, not_sent, _sizes = _all(link_on, "products")
    finally:
        logger.removeHandler(handler)
        logger.disabled = was_disabled
    text = "\n".join(lines)
    assert good in found and bad in not_sent and bad not in found
    assert bad in text and "Too long" not in text


def test_a_record_added_between_pages_never_disturbs_the_rest(link_on, make, small_pages):  # noqa: F811
    before = {_saved(make, _product())[1] for _ in range(4)}
    found, _not_sent, _sizes = _all(link_on, "products",
                                    lambda number: _saved(make, _product()) if number < 4 else None)
    assert before <= set(found)


def test_only_support_may_ask(link_on):  # noqa: F811
    assert link_on.get(f"{URL}/staff").status_code == 401
    assert _page(link_on, "staff", signer=reports).status_code == 403
    assert link_on.get(f"{URL}/staff", headers=support.headers("support")).status_code == 401  # for another service
    assert link_on.post(f"{URL}/staff", headers=support.headers("hrflow")).status_code == 405


@pytest.mark.parametrize("kind, after", [("employees", None), ("users", None), ("access", None), ("staff", "x" * 37),
                                         ("staff", "a' or 1=1"), ("holidays", "holidays")])
def test_other_kinds_and_places_are_refused(link_on, kind, after):  # noqa: F811
    answer = _page(link_on, kind, after)
    assert (answer.status_code, answer.json()) == (404, {"detail": "no such snapshot"})


def test_without_the_link_it_does_not_exist(app_client):
    assert app_client.get(f"{URL}/staff", headers=support.headers("hrflow")).status_code == 404
    assert not any("/internal" in getattr(route, "path", "") for route in app_client.app.routes)


def test_the_holiday_list_waits_for_a_change_that_is_being_saved(pg):  # noqa: F811
    """On PostgreSQL: the answer holds the new list with the new version, never the old list with the new version."""
    from platform_link import snapshot

    answers = []

    with pg() as db:
        before = snapshot.read_page(db, "holidays", None, "hrflow")["records"][0]["record_version"]

    def ask():
        with pg() as db:
            answers.append(snapshot.read_page(db, "holidays", None, "hrflow")["records"][0])

    with pg() as db:
        db.add(_holiday("Example Day"))
        db.flush()
        reader = threading.Thread(target=ask)
        reader.start()
        reader.join(1)
        assert reader.is_alive() and answers == []
        db.commit()
    reader.join(20)
    assert answers[0]["record_version"] == before + 1
    assert [h["name"] for h in answers[0]["payload"]["holidays"]] == ["Example Day"]


def test_pages_follow_each_other_on_postgresql(pg, small_pages):  # noqa: F811
    from platform_link import snapshot

    with pg() as db:
        rows = [_product() for _ in range(5)]
        db.add_all(rows)
        db.commit()
        wanted = {row.public_id for row in rows}
        found, after = [], None
        while True:
            page = snapshot.read_page(db, "products", after, "hrflow")
            found += [r["record_id"] for r in page["records"]]
            after = page["next"]
            if after is None:
                break
    assert len(found) == 5 and set(found) == wanted
