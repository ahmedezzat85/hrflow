"""TKT-1: opening a ticket with its cover check, through the browser API. Made-up data only."""
import datetime as dt
import threading
import uuid

import pytest
from sqlalchemy import select, text

from app.clients.models import ClientContact, ClientProduct, ClientSite, ProductSetting
from app.contracts import cover as rules
from app.contracts.models import CoverageDecision
from app.desk import tickets
from app.desk.models_tickets import Ticket, TicketEvent
from app.service.models import AuditLog
from tests.test_clients_products import _new_client, client, products, seller  # noqa: F401
from tests.test_clients_search import READER, _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_tables import DAY, TODAY, YEAR, _cover, pinned_today  # noqa: F401

AGENT = dict(READER, public_id="5f0c1d2e-0000-4000-8000-00000000d101",
             permissions=["desk.ticket.read", "desk.ticket.write", "contracts.client.read", "contracts.client.write",
                          "contracts.agreement.read"])
NARROW = dict(READER, public_id="5f0c1d2e-0000-4000-8000-00000000d102",
              permissions=["desk.ticket.read", "desk.ticket.write", "contracts.client.read"])
LOOKER = dict(READER, public_id="5f0c1d2e-0000-4000-8000-00000000d103", permissions=["desk.ticket.read"])
REAL_TODAY_IN = rules.today_in  # pinned_today ignores the instant asked about

OUTSIDER = dict(READER, public_id="5f0c1d2e-0000-4000-8000-00000000d104",
                permissions=["contracts.client.read", "contracts.client.write"])


@pytest.fixture()
def agent(db, app, hrflow):  # noqa: F811
    return _signed_in(app, hrflow, AGENT)


def _has(db, client, product_id, **kw) -> ClientProduct:
    line = ClientProduct(client_id=client.id, site_id=kw.pop("site_id", client.main_site), product_id=product_id, **kw)
    db.add(line)
    db.commit()
    return line


def _covered(db, line, kind="annual", start=TODAY - DAY * 30, end=TODAY + YEAR, **kw):
    cover = _cover(db, line, kind, start=start, end=end, status="active", covered_from=start, **kw)
    db.commit()
    return cover


def _cloud(db, product_id) -> None:
    db.get(ProductSetting, product_id).included_in_subscription = True
    db.commit()


def _body(client, product_id="", **kw) -> dict:
    return {"id": str(uuid.uuid4()), "client_id": client.id, "product_id": product_id, "title": "Images are slow",
            "came_by": "phone", "work_kind": "problem", "priority": "normal"} | kw


def _open(browser, client, product_id="", **kw) -> dict:
    answer = browser.post("/api/desk/tickets", json=_body(client, product_id, **kw))
    assert answer.status_code == 200, answer.text
    return answer.json()


def _form(browser, client, **query) -> dict:
    answer = browser.get(f"/api/desk/ticket-form/{client.id}", params=query)
    assert answer.status_code == 200, answer.text
    return answer.json()


def _refused(answer, why, status=422):
    assert (answer.status_code, answer.json()["detail"]) == (status, why), answer.text


def _tickets(db) -> int:
    db.rollback()
    return len(list(db.scalars(select(Ticket.id))))


def _noon(day: dt.date) -> str:
    return f"{day.isoformat()}T09:00:00Z"


def test_the_three_examples(db, agent, client, seller, products):  # noqa: F811
    annual, bare, cloud = products("RadView Example"), products("Archive Example"), products("CloudPACS Example")
    _cloud(db, cloud)
    under = _covered(db, _has(db, client, annual))
    _has(db, client, bare)
    _covered(db, _has(db, client, cloud, bought="distributor", distributor_id=seller.id), "cloud", end=None)

    first = _open(agent, client, annual)
    assert (first["cover"]["result"], first["cover"]["kind"]) == ("covered", "annual")
    assert first["cover"]["agreement_number"] and first["cover"]["agreement_id"]
    assert first["cover"]["covered_until"] == under.end_date.isoformat()
    assert first["number"].startswith("SUP-") and first["status"] == "new" and first["site"]["name"] == "Main site"
    second = _open(agent, client, bare)
    assert (second["cover"]["result"], second["cover"]["reason_code"]) == ("not_covered", "no_cover")
    third = _open(agent, client, cloud)
    assert (third["cover"]["result"], third["cover"]["kind"]) == ("covered", "cloud")
    assert (third["bought"], third["distributor_name"]) == ("distributor", seller.name)

    db.rollback()
    decisions = {d.id: d for d in db.scalars(select(CoverageDecision))}
    for page in (first, second, third):
        ticket = db.get(Ticket, page["id"])
        assert decisions[ticket.coverage_decision_id].result == page["cover"]["result"]
        assert decisions[ticket.coverage_decision_id].decided_by == AGENT["public_id"]
    assert [page["number"][-4:] for page in (second, third)] == [
        f"{int(first['number'][-4:]) + 1:04d}", f"{int(first['number'][-4:]) + 2:04d}"]


def test_one_product_covered_and_another_not_at_the_same_site(db, agent, client, products):  # noqa: F811
    a, b = products("A Example"), products("B Example")
    _covered(db, _has(db, client, a))
    _has(db, client, b)
    lines = {line["product_id"]: line["cover"]["result"] for line in _form(agent, client)["lines"]}
    assert lines == {a: "covered", b: "not_covered"}


def test_cover_is_that_of_the_day_of_first_contact_and_stays_as_answered(db, agent, client, products, monkeypatch):  # noqa: F811
    monkeypatch.setattr(rules, "today_in", REAL_TODAY_IN)
    product = products()
    cover = _covered(db, _has(db, client, product), end=TODAY - DAY)
    before = _noon(TODAY - DAY * 3)
    assert _form(agent, client)["lines"][0]["cover"]["reason_code"] == "ended"
    assert _form(agent, client, first_contact_at=before)["lines"][0]["cover"]["result"] == "covered"
    page = _open(agent, client, product, first_contact_at=before)
    assert page["cover"]["result"] == "covered"
    late = _open(agent, client, product)
    assert (late["cover"]["reason_code"], late["cover"]["ended_on"]) == ("ended", (TODAY - DAY).isoformat())

    cover.end_date = TODAY - DAY * 10  # changed later: the ticket still shows what it was told
    db.commit()
    assert agent.get(f"/api/desk/tickets/{page['id']}").json()["cover"] == page["cover"]


def test_installation_is_charged_and_upgrade_is_not(db, agent, client, products):  # noqa: F811
    product = products()
    _covered(db, _has(db, client, product))
    assert _form(agent, client, work_kind="upgrade")["lines"][0]["cover"]["result"] == "covered"
    page = _open(agent, client, product, work_kind="installation")
    assert (page["cover"]["result"], page["cover"]["reason_code"]) == ("not_covered", "installation_chargeable")


def test_without_a_product_it_is_to_confirm(db, agent, client):  # noqa: F811
    page = _open(agent, client, description="  ")
    assert (page["cover"]["result"], page["cover"]["reason_code"]) == ("to_confirm", "product_unknown")
    assert page["product_name"] is None and page["description"] is None and page["site"]["name"] == "Main site"
    assert db.get(Ticket, page["id"]).coverage_decision_id is None


def test_a_cloud_product_new_to_the_client_is_added_and_to_confirm(db, agent, client, products):  # noqa: F811
    product = products("CloudPACS Example")
    _cloud(db, product)
    offered = _form(agent, client)["products"]
    assert [(p["id"], p["cover"]["result"]) for p in offered] == [(product, "to_confirm")]
    page = _open(agent, client, product)
    assert (page["cover"]["result"], page["cover"]["kind"]) == ("to_confirm", "cloud")
    assert _form(agent, client)["products"] == []
    assert len(_form(agent, client)["lines"]) == 1


def test_a_second_press_makes_one_ticket(db, agent, client, products):  # noqa: F811
    product = products()
    body = _body(client, product, contact_name="Karim Example")
    answers = []
    threads = [threading.Thread(target=lambda: answers.append(agent.post("/api/desk/tickets", json=body)))
               for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert [a.status_code for a in answers] == [200, 200], [a.text for a in answers]
    assert answers[0].json()["number"] == answers[1].json()["number"] and _tickets(db) == 1
    _refused(agent.post("/api/desk/tickets", json=body | {"title": "Another"}), "already added")
    assert len(list(db.scalars(select(ClientContact.id)))) == 1


def test_who_may_open_and_read(db, app, hrflow, agent, client, products):  # noqa: F811
    product = products()
    looker, outsider = _signed_in(app, hrflow, LOOKER), _signed_in(app, hrflow, OUTSIDER)
    for browser in (looker, outsider):
        assert browser.post("/api/desk/tickets", json=_body(client)).status_code == 403
        assert browser.get(f"/api/desk/ticket-form/{client.id}").status_code == 403
    narrow = _signed_in(app, hrflow, NARROW)  # may not change clients
    for added in ({"product_id": product}, {"contact_name": "Karim Example"}):
        _refused(narrow.post("/api/desk/tickets", json=_body(client) | added), "may not change the client", 403)
    assert _tickets(db) == 0 and db.scalar(select(ClientProduct.id)) is None

    _covered(db, _has(db, client, product))
    page = _open(narrow, client, product)
    assert page["cover"]["agreement_number"] is None and page["cover"]["agreement_id"] is None
    assert looker.get(f"/api/desk/tickets/{page['id']}").status_code == 200
    assert outsider.get(f"/api/desk/tickets/{page['id']}").status_code == 403
    assert looker.get(f"/api/desk/tickets/{uuid.uuid4()}").status_code == 404


def test_who_contacted_us(db, agent, client, seller, products):  # noqa: F811
    product, stranger = products(), _new_client(db, "Other Clinic Example")
    _has(db, client, product, bought="distributor", distributor_id=seller.id)
    theirs = ClientContact(client_id=seller.id, name="Sara Example", phone="0100 000 0000")
    other = ClientContact(client_id=stranger.id, name="Omar Example")
    db.add_all([theirs, other])
    db.commit()
    assert [(c["name"], c["distributor_name"]) for c in _form(agent, client)["contacts"]] == [
        ("Sara Example", seller.name)]
    page = _open(agent, client, product, contact_id=theirs.id)
    assert page["contact"] == {"name": "Sara Example", "phone": "0100 000 0000", "distributor_name": seller.name}
    _refused(agent.post("/api/desk/tickets", json=_body(client, contact_id=other.id)), "unknown contact")

    typed = _open(agent, client, contact_name=" Mona   Caller ")
    again = _open(agent, client, contact_name="mona caller")
    assert typed["contact"] == again["contact"] and typed["contact"]["distributor_name"] is None
    db.rollback()
    assert len(list(db.scalars(select(ClientContact.id).where(ClientContact.client_id == client.id)))) == 1


def test_refusals(db, agent, client, products):  # noqa: F811
    product = products()
    post = lambda **kw: agent.post("/api/desk/tickets", json=_body(client) | kw)  # noqa: E731
    later = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1)).isoformat()
    _refused(post(first_contact_at=later), "first contact is later than now")
    _refused(post(first_contact_at="0001-01-01T00:00:00+02:00"), "first contact is too long ago")
    _refused(post(site_id=str(uuid.uuid4())), "unknown site")
    for bad in ({"title": "  "}, {"first_contact_at": "2026-01-01T10:00:00"}, {"priority": "urgent"},
                {"contact_id": "x", "contact_name": "y"}, {"description": "a\0b"}):
        assert post(**bad).status_code == 422
    assert post(client_id=str(uuid.uuid4())).status_code == 404
    db.add(ClientSite(id=str(uuid.uuid4()), client_id=client.id, name="Branch"))
    db.commit()
    _refused(post(product_id=product), "site is needed")
    client.archived_at = dt.datetime.now(dt.timezone.utc)
    db.commit()
    _refused(post(), "client is archived")
    _refused(agent.get(f"/api/desk/ticket-form/{client.id}"), "client is archived")
    assert _tickets(db) == 0


def test_a_later_change_keeps_both_answers(db, agent, client, products):  # noqa: F811
    a, b = products("A Example"), products("B Example")
    _covered(db, _has(db, client, a))
    other = _has(db, client, b)
    page = _open(agent, client, a)
    ticket = db.get(Ticket, page["id"])
    ticket.client_product_id = other.id
    tickets.check_cover_again(db, ticket, AGENT["public_id"])
    db.commit()
    assert [d.result for d in db.scalars(select(CoverageDecision).order_by(CoverageDecision.decided_at))] == [
        "covered", "not_covered"]
    assert len(list(db.scalars(select(TicketEvent).where(TicketEvent.kind == "cover_checked")))) == 2
    assert agent.get(f"/api/desk/tickets/{page['id']}").json()["cover"]["result"] == "not_covered"


def test_typed_text_stays_out_of_the_audit(db, agent, client):  # noqa: F811
    _open(agent, client, title="Marker title", description="Marker description", contact_name="Marker Caller")
    db.rollback()
    kept = str([row.changes for row in db.scalars(select(AuditLog).where(AuditLog.entity.like("desk.%")))])
    assert "Marker" not in kept

def test_the_same_id_with_other_details_is_refused(db, agent, client, seller, products):  # noqa: F811
    product = products()
    _has(db, client, product, bought="distributor", distributor_id=seller.id)
    theirs = ClientContact(client_id=seller.id, name="Sara Example")
    db.add(theirs)
    db.commit()
    post = lambda body: agent.post("/api/desk/tickets", json=body)  # noqa: E731
    when = _noon(TODAY - DAY)

    plain = _body(client, product)
    assert post(plain).status_code == post(plain).status_code == 200
    for changed in ({"site_id": client.main_site}, {"contact_id": theirs.id}, {"contact_name": "Mona Caller"},
                    {"first_contact_at": when}):
        _refused(post(plain | changed), "already added")

    full = _body(client, product, site_id=client.main_site, contact_name="Mona Caller", first_contact_at=when)
    assert post(full).status_code == 200
    assert post(full | {"contact_name": " mona  CALLER "}).status_code == 200
    for changed in ({"site_id": ""}, {"contact_name": "Omar Caller"}, {"contact_name": ""},
                    {"first_contact_at": _noon(TODAY - DAY * 2)}, {"first_contact_at": None}):
        _refused(post(full | changed), "already added")

    picked = _body(client, product, contact_id=theirs.id)
    assert post(picked).status_code == post(picked).status_code == 200
    _refused(post(picked | {"contact_id": ""}), "already added")
    assert _tickets(db) == 3


@pytest.mark.parametrize("cloud", [False, True])
def test_a_product_removed_from_a_site_is_previewed_as_it_will_be_saved(db, agent, client, products, cloud):  # noqa: F811
    product = products()
    if cloud:
        _cloud(db, product)
    branch = ClientSite(id=str(uuid.uuid4()), client_id=client.id, name="Zoo Branch")
    db.add(branch)
    db.commit()
    gone = _has(db, client, product, site_id=branch.id, installed_on=TODAY - YEAR * 3)
    _covered(db, gone, start=TODAY - YEAR, end=TODAY - DAY)
    gone.archived_at = dt.datetime.now(dt.timezone.utc)
    db.commit()

    def offered(**query) -> dict:
        return next(p["cover"] for p in _form(agent, client, **query)["products"] if p["id"] == product)

    expected = ("to_confirm", "cloud") if cloud else ("not_covered", "annual")
    preview = offered(site_id=branch.id)
    assert (preview["result"], preview["kind"]) == expected
    assert offered(site_id=client.main_site)["kind"] == ("cloud" if cloud else None)
    saved = _open(agent, client, product, site_id=branch.id)["cover"]
    assert saved == preview
