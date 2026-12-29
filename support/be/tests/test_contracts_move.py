"""CON-12: a manager moves a duplicate client to the right one. Made-up clients, people and products only."""
import datetime as dt
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.clients import api as clients
from app.clients.models import Client, ClientContact, ClientProduct, ClientSite, ProductSetting
from app.contracts import cover, line_guard, moving
from app.contracts.models import Agreement, AgreementLine, Entitlement, Event
from tests.test_clients_page import staff  # noqa: F401
from tests.test_clients_products import _add, _lines, _new_client, client, products, seller  # noqa: F401
from tests.test_clients_search import READER, _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_deals import _count, _id, _new, _ok, _second_site, _why
from tests.test_contracts_tables import _agreement, _booked, _cover

TODAY = dt.datetime.now(ZoneInfo("Africa/Cairo")).date()
DAY = dt.timedelta(days=1)
PERMISSIONS = ["contracts.agreement.read", "contracts.agreement.write", "contracts.client.read",
               "contracts.client.write"]
MANAGER = dict(READER, public_id="5f0c1d2e-0000-4000-8000-00000000c121",
               permissions=PERMISSIONS + ["contracts.cover.release"])
OFFICER = dict(READER, public_id="5f0c1d2e-0000-4000-8000-00000000c122", permissions=PERMISSIONS)
WHY = "Entered twice by mistake"


@pytest.fixture()
def manager(db, app, hrflow, staff):  # noqa: F811
    return _signed_in(app, hrflow, MANAGER)


@pytest.fixture()
def duplicate(db) -> Client:  # noqa: F811
    return _new_client(db, "Example Hosp. (made-up)")


def _line(manager, db, client, product, site=None, **changed) -> ClientProduct:  # noqa: F811
    line_id = _id()
    _ok(_add(manager, client, product, line_id, site_id=site or client.main_site, **changed))
    db.rollback()
    return db.get(ClientProduct, line_id)


def _contact(db, client, name, site=None, main=False) -> str:  # noqa: F811
    contact = ClientContact(id=_id(), client_id=client.id, site_id=site, name=name, is_main=main)
    db.add(contact)
    db.commit()
    return contact.id


def _covered(db, line, **kw) -> str:  # noqa: F811
    start = TODAY - 10 * DAY
    row = _cover(db, line, **{"start": start, "end": TODAY + 100 * DAY, "status": "active", "covered_from": start} | kw)
    db.commit()
    return row.id


def _body(duplicate, right, joins=()) -> dict:
    return {"duplicate_id": duplicate.id, "right_id": right.id,
            "joins": [{"site_id": a, "same_as": b} for a, b in joins]}


def _preview(browser, duplicate, right, joins=()):
    return browser.post("/api/contracts/move-client/preview", json=_body(duplicate, right, joins))


def _move(browser, duplicate, right, joins=(), seen=None, reason=WHY, preview_id=None):
    if seen is None:
        shown = _ok(_preview(browser, duplicate, right, joins))
        seen, preview_id = shown["seen"], shown["preview_id"]
    preview_id = preview_id or moving.preview_id_of(duplicate.id, right.id, dict(joins),
                                                    [clients.Seen(**s) for s in seen])
    return browser.post("/api/contracts/move-client", json=_body(duplicate, right, joins) |
                        {"seen": seen, "preview_id": preview_id, "reason": reason})


def _state(db):  # noqa: F811
    """Every record a move may touch."""
    db.rollback()
    return {model.__name__: sorted((r.id, r.version) for r in db.execute(select(model.id, model.version)))
            for model in (Client, ClientSite, ClientContact, ClientProduct, Agreement, Entitlement)} | {
            "events": db.scalars(select(Event.id).order_by(Event.id)).all()}


def test_every_record_moves_and_nothing_is_lost(db, manager, client, duplicate, seller, products):  # noqa: F811
    both, only, sold = products("Both"), products("Only there"), products("Sold")
    annex = _second_site(db, duplicate, "Annex")
    mine = _contact(db, client, "Right main", main=True)
    theirs = _contact(db, duplicate, "Other main", site=duplicate.main_site, main=True)
    kept = _line(manager, db, client, both)
    joined = _line(manager, db, duplicate, both, installed_on="2026-03-01", bought="direct")
    carried = _line(manager, db, duplicate, only)
    moved = _line(manager, db, duplicate, both, site=annex)
    third = _line(manager, db, seller, sold, bought="distributor", distributor_id=duplicate.id)
    old_cover = _covered(db, joined, kind="annual")
    agreement_id = db.scalar(select(AgreementLine.agreement_id).join(
        Entitlement, Entitlement.agreement_line_id == AgreementLine.id).where(Entitlement.id == old_cover))
    agreement = db.get(Agreement, agreement_id)
    agreement.billed_to_id = duplicate.id
    db.commit()
    ids = [kept.id, joined.id, carried.id, moved.id, third.id]
    before = _state(db)
    joins = [(duplicate.main_site, client.main_site)]

    found = _ok(_preview(manager, duplicate, client, joins))
    assert (found["contracts"], found["bought_through"], found["billed_to"]) == ([agreement.number], 1, 1)
    assert found["overlaps"] == [] and not found["done"] and _state(db) == before
    assert _ok(_move(manager, duplicate, client, joins, found["seen"])) == {"client_id": client.id}

    after = _state(db)
    db.expire_all()
    for name in ("Client", "ClientSite", "ClientContact", "Agreement", "Entitlement"):
        assert [row[0] for row in after[name]] == [row[0] for row in before[name]], name
    assert len(after["ClientProduct"]) == len(before["ClientProduct"]) + 1  # the product the site lacked
    gone, site = db.get(Client, duplicate.id), db.get(ClientSite, duplicate.main_site)
    assert gone.archived_at and gone.moved_to_id == client.id
    assert (site.client_id, site.merged_into_id, site.merged_from) == (client.id, client.main_site, TODAY)
    assert (db.get(ClientSite, annex).client_id, db.get(ClientSite, annex).archived_at) == (client.id, None)
    assert (db.get(ClientContact, theirs).client_id, db.get(ClientContact, theirs).site_id,
            db.get(ClientContact, theirs).is_main) == (client.id, client.main_site, False)
    assert db.get(ClientContact, mine).is_main
    kept, joined, carried, moved, third = (db.get(ClientProduct, i) for i in ids)
    assert (kept.bought, str(kept.installed_on), kept.archived_at) == ("direct", "2026-03-01", None)
    assert joined.archived_at and carried.archived_at and moved.archived_at is None
    assert {r.client_id for r in (kept, joined, carried, moved)} == {client.id}
    new = db.scalars(select(ClientProduct).where(ClientProduct.site_id == client.main_site,
                                                 ClientProduct.product_id == only)).one()
    assert new.archived_at is None
    assert (third.client_id, third.distributor_id) == (seller.id, client.id)
    assert db.get(Client, client.id).added_as_distributor
    contract = db.get(Agreement, agreement_id)
    assert (contract.client_id, contract.billed_to_id) == (client.id, client.id)
    row = db.get(Entitlement, old_cover)  # stays on its own line, and counts at the right site from today
    assert (row.client_product_id, row.guard_site_id, row.guard_from) == (joined.id, client.main_site, TODAY)
    answer = cover.check_cover_many(db, [kept.id])[kept.id]
    assert (answer.result, answer.kind) == ("covered", "annual")
    [event] = db.scalars(select(Event).where(Event.kind == "client_moved")).all()
    assert (event.client_id, event.detail["from_id"], event.manager_reason) == (client.id, duplicate.id, WHY)

    assert _ok(_move(manager, duplicate, client, joins, found["seen"])) == {"client_id": client.id}  # pressed twice
    assert _state(db) == after
    assert _ok(_preview(manager, duplicate, client, joins))["done"]

    assert manager.get(f"/api/clients/{duplicate.id}").json()["moved_to"]["id"] == client.id
    hits = manager.post("/api/clients/search", json={"text": "Example Hosp. (made-up)"}).json()
    assert client.id in str(hits) and duplicate.id not in str(hits)
    [hit] = [row for row in hits["clients"] if row["id"] == client.id]
    assert hit["moved_from"] == "Example Hosp. (made-up)"  # "... was moved here"
    recent = manager.post("/api/clients/search", json={"text": ""}).json()
    assert all(row["moved_from"] is None for row in recent["clients"])
    page = manager.get(f"/api/clients/{duplicate.id}").json()
    restored = manager.post(f"/api/clients/{duplicate.id}/restore", json={"version": page["version"]})
    assert _why(restored) == "client was moved"


def test_a_distributor_line_of_the_right_client_becomes_direct(db, manager, client, duplicate, products):  # noqa: F811
    line = _line(manager, db, client, products(), bought="distributor", distributor_id=duplicate.id)
    _ok(_move(manager, duplicate, client, [(duplicate.main_site, client.main_site)]))
    db.expire_all()
    line = db.get(ClientProduct, line.id)
    assert (line.bought, line.distributor_id) == ("direct", None)


def test_overlapping_cover_stops_the_move_and_ended_cover_does_not(db, manager, client, duplicate,  # noqa: F811
                                                                   products):
    product = products()
    mine = _line(manager, db, client, product)
    theirs = _line(manager, db, duplicate, product)
    _covered(db, mine)
    other = _covered(db, theirs, kind="free", end=None)
    joins = [(duplicate.main_site, client.main_site)]
    before = _state(db)
    [overlap] = _ok(_preview(manager, duplicate, client, joins))["overlaps"]
    assert [c["line_id"] for c in overlap["covers"]] == [mine.id, theirs.id]
    refused = _move(manager, duplicate, client, joins)
    assert _why(refused) == "cover overlaps" and refused.json()["overlaps"] == [overlap]
    assert _state(db) == before
    assert _ok(_preview(manager, duplicate, client))["overlaps"] == []  # kept as two sites: still "name is taken"
    assert _why(_move(manager, duplicate, client)) == "site name is taken"

    row = db.get(Entitlement, other)
    row.end_date = TODAY - DAY
    db.commit()
    _ok(_move(manager, duplicate, client, joins))
    db.expire_all()
    assert db.get(Entitlement, other).guard_site_id == duplicate.main_site  # its past stays where it was


@pytest.mark.parametrize("change", ["contact", "cover", "agreement", "new line"])
def test_anything_changed_after_the_preview_moves_nothing(db, manager, client, duplicate, products,  # noqa: F811
                                                          change):
    line = _line(manager, db, duplicate, products())
    contact = _contact(db, duplicate, "Made-up person")
    cover_id = _covered(db, line)
    agreement = _agreement(db, line)
    db.commit()
    seen = _ok(_preview(manager, duplicate, client))
    _second_site(db, duplicate, "Keep apart")  # so that the names differ
    main = db.get(ClientSite, duplicate.main_site)
    main.name = "Their main"
    db.commit()
    seen = _ok(_preview(manager, duplicate, client))["seen"]
    if change == "new line":
        _line(manager, db, duplicate, products("Later"))
    else:
        model, record = {"contact": (ClientContact, contact), "cover": (Entitlement, cover_id),
                         "agreement": (Agreement, agreement.id)}[change]
        row = db.get(model, record, populate_existing=True)
        row.version += 1
        db.commit()
    before = _state(db)
    assert _move(manager, duplicate, client, seen=seen).status_code == 409
    assert _state(db) == before


def test_midnight_at_a_site_while_moving_saves_nothing(db, manager, client, duplicate, monkeypatch):  # noqa: F811
    joins = [(duplicate.main_site, client.main_site)]
    seen = _ok(_preview(manager, duplicate, client, joins))["seen"]
    before = _state(db)
    days = [TODAY]  # read once when the move starts, then midnight
    monkeypatch.setattr(moving, "today_in", lambda zone: days.pop() if days else TODAY + DAY)
    response = _move(manager, duplicate, client, joins, seen)
    assert response.status_code == 409 and response.json() == {"detail": "the day changed"}
    assert _state(db) == before


def test_who_may_move_and_what_is_refused(db, app, hrflow, manager, client, duplicate):  # noqa: F811
    officer = _signed_in(app, hrflow, OFFICER)  # reads contracts, may not release
    blind = _signed_in(app, hrflow, MANAGER | {"public_id": "5f0c1d2e-0000-4000-8000-00000000c123", "permissions": [
        "contracts.client.read", "contracts.client.write", "contracts.cover.release"]})
    for browser in (officer, blind):
        assert _preview(browser, duplicate, client).status_code == 403
        assert _move(browser, duplicate, client, seen=[]).status_code == 403
    assert _why(_preview(manager, client, client)) == "same client"
    assert _why(_preview(manager, duplicate, client, [(client.main_site, client.main_site)])) == "unknown site"
    assert _why(_move(manager, duplicate, client, seen=[], reason="  ")) == "reason is needed"
    gone = duplicate.id
    duplicate.id = _id()
    assert _preview(manager, duplicate, client).status_code == 404
    duplicate.id = gone
    row = db.get(Client, client.id)
    row.archived_at = dt.datetime.now(dt.timezone.utc)
    db.commit()
    assert _why(_preview(manager, duplicate, client)) == "client is archived"


def test_moved_twice_the_first_leads_to_the_last(db, manager, client, duplicate, products):  # noqa: F811
    product = products()
    last = _new_client(db, "Example Hospital Group")
    line = _line(manager, db, duplicate, product)
    row = _covered(db, line, end=TODAY)
    _ok(_move(manager, duplicate, client, [(duplicate.main_site, client.main_site)]))
    _ok(_move(manager, client, last, [(client.main_site, last.main_site)]))
    db.expire_all()
    assert {db.get(Client, i).moved_to_id for i in (duplicate.id, client.id)} == {last.id}
    moved = db.get(Entitlement, row)
    assert (moved.client_product_id, moved.guard_site_id) == (line.id, last.main_site)
    answer = cover.check_cover_many(db, [_lines(manager, last)[0]["id"]])
    assert [a.result for a in answer.values()] == ["covered"]


def test_cover_that_ends_today_on_both_sides_waits_a_day(db, manager, client, duplicate, products,  # noqa: F811
                                                         monkeypatch):
    product = products()
    _covered(db, _line(manager, db, client, product), end=TODAY)
    _covered(db, _line(manager, db, duplicate, product))
    joins = [(duplicate.main_site, client.main_site)]
    assert _why(_move(manager, duplicate, client, joins)) == "cover overlaps"
    monkeypatch.setattr(moving, "today_in", lambda zone: TODAY + DAY)
    _ok(_move(manager, duplicate, client, joins))


def test_after_a_join_the_clock_of_the_right_site_decides(db, manager, client, duplicate, products,  # noqa: F811
                                                          monkeypatch):
    far = "Pacific/Kiritimati"
    site = db.get(ClientSite, duplicate.main_site)
    site.time_zone = far
    db.commit()
    line = _line(manager, db, duplicate, products())
    agreement = _agreement(db, line, status="active", billed_to_id=duplicate.id, total=0,
                           start_date=TODAY - 10 * DAY, end_date=TODAY)
    _covered(db, line, kind="annual", end=TODAY, agreement_line_id=_booked(db, line, agreement).id)
    _ok(_move(manager, duplicate, client, [(duplicate.main_site, client.main_site)]))
    monkeypatch.setattr(line_guard, "_today", lambda zone: TODAY + DAY if zone == far else TODAY)
    page = manager.get(f"/api/clients/{client.id}").json()
    refused = manager.post(f"/api/clients/{client.id}/archive", json={"version": page["version"]})
    assert refused.status_code == 422, refused.text
    assert db.get(Client, client.id, populate_existing=True).archived_at is None


def test_two_covers_that_both_come_with_the_duplicate_are_compared(db, manager, client, duplicate,  # noqa: F811
                                                                    products, monkeypatch):
    product = products()
    last = _new_client(db, "Example Hospital Group")
    ending = _covered(db, _line(manager, db, duplicate, product), end=TODAY)  # ends on D
    longer = _covered(db, _line(manager, db, client, product))  # goes on
    monkeypatch.setattr(moving, "today_in", lambda zone: TODAY + DAY)
    _ok(_move(manager, duplicate, client, [(duplicate.main_site, client.main_site)]))
    monkeypatch.setattr(moving, "today_in", lambda zone: TODAY)  # the next site's clock is a day behind
    joins = [(client.main_site, last.main_site)]
    before = _state(db)
    [overlap] = _ok(_preview(manager, client, last, joins))["overlaps"]
    db.expire_all()
    lines = {db.get(Entitlement, i).client_product_id for i in (ending, longer)}
    assert {c["line_id"] for c in overlap["covers"]} == lines
    refused = _move(manager, client, last, joins)
    assert _why(refused) == "cover overlaps" and refused.json()["overlaps"] == [overlap]
    assert _state(db) == before


def test_the_preview_is_one_picture(db, app, manager, client, duplicate, products, monkeypatch):  # noqa: F811
    line = _line(manager, db, duplicate, products())
    real = moving._named

    def and_meanwhile(session, client_id):
        monkeypatch.setattr(moving, "_named", real)
        found = real(session, client_id)
        _agreement(db, line)  # someone else commits a contract and a contact while the preview reads
        _contact(db, duplicate, "Made-up newcomer")
        return found

    monkeypatch.setattr(moving, "_named", and_meanwhile)
    shown = _ok(_preview(manager, duplicate, client, [(duplicate.main_site, client.main_site)]))
    assert shown["contracts"] == [] and shown["duplicate"]["contacts"] == 0
    assert not [s for s in shown["seen"] if s["kind"] in ("agreement", "contact")]
    response = _move(manager, duplicate, client, [(duplicate.main_site, client.main_site)], shown["seen"],
                     preview_id=shown["preview_id"])
    assert response.status_code == 409


def test_the_save_is_the_move_that_was_previewed(db, manager, client, duplicate):  # noqa: F811
    wing = _second_site(db, client)
    joins, other = [(duplicate.main_site, client.main_site)], [(duplicate.main_site, wing)]
    shown = _ok(_preview(manager, duplicate, client, joins))
    seen, preview_id = shown["seen"], shown["preview_id"]
    before = _state(db)
    for response in (_move(manager, client, duplicate, seen=seen, preview_id=preview_id),  # the other way round
                     _move(manager, duplicate, client, other, seen, preview_id=preview_id)):
        assert _why(response) == "differs from the preview"
    assert _why(_preview(manager, duplicate, client, joins + other)) == "site chosen twice"
    assert _why(_move(manager, duplicate, client, joins + other, seen, preview_id=preview_id)) == "site chosen twice"
    assert _state(db) == before

    _ok(_move(manager, duplicate, client, joins, seen, preview_id=preview_id))
    after = _state(db)
    assert _why(_move(manager, duplicate, client, other, seen)) == "already moved differently"
    assert _why(_preview(manager, duplicate, client, other)) == "already moved differently"
    last = _new_client(db, "Example Hospital Group")
    assert _why(_move(manager, duplicate, last, [(duplicate.main_site, last.main_site)], seen)) == (
        "already moved differently")
    db.expire_all()
    assert _state(db)["events"] == after["events"]


def test_a_finished_move_is_answered_whatever_happened_since(db, manager, client, duplicate):  # noqa: F811
    joins = [(duplicate.main_site, client.main_site)]
    shown = _ok(_preview(manager, duplicate, client, joins))
    _ok(_move(manager, duplicate, client, joins, shown["seen"], preview_id=shown["preview_id"]))
    last = _new_client(db, "Example Hospital Group")
    _ok(_move(manager, client, last, [(client.main_site, last.main_site)]))
    site = db.get(ClientSite, client.main_site, populate_existing=True)
    site.archived_at = dt.datetime.now(dt.timezone.utc)
    db.commit()
    done = _ok(_preview(manager, duplicate, client, joins))
    assert done["done"] and done["right"]["id"] == last.id
    replay = _move(manager, duplicate, client, joins, shown["seen"], f"  {WHY} ", shown["preview_id"])
    assert _ok(replay) == {"client_id": last.id}


def test_a_site_archived_after_the_preview_is_a_change(db, manager, client, duplicate):  # noqa: F811
    wing = _second_site(db, client)
    joins = [(duplicate.main_site, wing)]
    shown = _ok(_preview(manager, duplicate, client, joins))
    site = db.get(ClientSite, wing, populate_existing=True)
    site.archived_at, site.version = dt.datetime.now(dt.timezone.utc), site.version + 1
    db.commit()
    before = _state(db)
    response = _move(manager, duplicate, client, joins, shown["seen"], preview_id=shown["preview_id"])
    assert response.status_code == 409
    assert _state(db) == before


def test_the_choices_of_one_preview_cannot_carry_the_records_of_another(db, manager, client,  # noqa: F811
                                                                        duplicate, products):
    wing = _second_site(db, client)
    line = _line(manager, db, duplicate, products())
    first = _ok(_preview(manager, duplicate, client, [(duplicate.main_site, client.main_site)]))
    _agreement(db, line)
    db.commit()
    second = _ok(_preview(manager, duplicate, client, [(duplicate.main_site, wing)]))
    before = _state(db)
    mixed = _move(manager, duplicate, client, [(duplicate.main_site, client.main_site)], second["seen"],
                  preview_id=first["preview_id"])
    assert _why(mixed) == "differs from the preview"
    assert _state(db) == before


def test_only_the_same_person_with_the_same_reason_pressed_twice(db, app, hrflow, manager, client,  # noqa: F811
                                                                duplicate):
    joins = [(duplicate.main_site, client.main_site)]
    shown = _ok(_preview(manager, duplicate, client, joins))
    sent = {"joins": joins, "seen": shown["seen"], "preview_id": shown["preview_id"]}
    _ok(_move(manager, duplicate, client, **sent))
    after = _state(db)
    other = _signed_in(app, hrflow, MANAGER | {"public_id": "5f0c1d2e-0000-4000-8000-00000000c124"})
    assert _move(other, duplicate, client, **sent).status_code == 409
    assert _move(manager, duplicate, client, reason="Another reason", **sent).status_code == 409
    assert _state(db) == after


def test_a_product_carried_over_by_a_move_asks_for_no_confirmation(db, manager, client, duplicate, products):  # noqa: F811
    """CON-13 sets a cloud cover waiting when a subscription product is added. A move is a transfer, not a new sale."""
    product = products("Example subscription")
    db.get(ProductSetting, product).included_in_subscription = True
    db.commit()
    _line(manager, db, duplicate, product)
    waiting = select(Entitlement.id).where(Entitlement.status == "to_confirm")
    before = db.scalars(waiting).all()
    assert len(before) == 1  # the one asked for when the duplicate got the product
    _ok(_move(manager, duplicate, client, [(duplicate.main_site, client.main_site)]))
    db.rollback()
    carried = db.scalars(select(ClientProduct.id).where(ClientProduct.site_id == client.main_site,
                                                        ClientProduct.product_id == product)).one()
    assert db.scalars(select(Entitlement.id).where(Entitlement.client_product_id == carried)).all() == []
    assert db.scalars(waiting).all() == before


def test_cover_without_a_contract_read_before_a_move_cannot_be_changed_after_it(db, manager, client,  # noqa: F811
                                                                               duplicate, products):  # noqa: F811
    """CON-13: the line changes client without a join, so nothing else in the cover would change."""
    product = products("Example subscription")
    db.get(ProductSetting, product).included_in_subscription = True
    db.commit()
    _second_site(db, duplicate, "Annex")
    annex = db.scalar(select(ClientSite.id).where(ClientSite.client_id == duplicate.id, ClientSite.name == "Annex"))
    line = _line(manager, db, duplicate, product, site=annex)
    [cover_] = db.scalars(select(Entitlement).where(Entitlement.client_product_id == line.id)).all()
    seen = cover_.version
    _ok(_move(manager, duplicate, client, [(duplicate.main_site, client.main_site)]))
    old = manager.post(f"/api/contracts/direct-cover/{cover_.id}/confirm",
                       json={"version": seen, "start_date": str(TODAY), "reason": WHY})
    assert old.status_code == 409, old.text
    [row] = manager.get("/api/contracts/waiting").json()["rows"]
    assert (row["client_id"], row["version"]) == (client.id, seen + 1)


def test_a_subscription_waiting_at_a_joined_site_is_listed_at_the_site_that_counts(db, manager, client,  # noqa: F811
                                                                                  duplicate, products):  # noqa: F811
    product = products("Example subscription")
    db.get(ProductSetting, product).included_in_subscription = True
    db.commit()
    annex = _second_site(db, duplicate, "Annex")
    old = _line(manager, db, duplicate, product, site=annex).id
    _ok(_move(manager, duplicate, client, [(duplicate.main_site, client.main_site), (annex, client.main_site)]))
    db.rollback()
    carried = db.scalars(select(ClientProduct.id).where(ClientProduct.site_id == client.main_site,
                                                        ClientProduct.product_id == product)).one()
    [row] = manager.get("/api/contracts/waiting").json()["rows"]
    assert carried != old and (row["line_id"], row["site_name"], row["joined_from_site_name"]) == (
        carried, db.get(ClientSite, client.main_site).name, "Annex")
