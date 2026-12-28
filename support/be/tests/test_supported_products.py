"""CLI-4: HRFlow's products with our three settings. Made-up products and people. The rows of HRFlow's copy are made
directly, as the messages would write them."""
import contextlib
import datetime as dt
import threading
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text

from platform_kit import context
from app.clients import products
from app.clients.models import ProductRef, ProductSetting
from app.service.models import AuditLog, StaffRef
from app.service.session import make_session_factory
from tests.origins import TEST_ORIGIN
from tests.test_sign_in import _browser, _sign_in, app, hrflow, sign_in  # noqa: F401  (fixtures)

NOW = dt.datetime(2027, 1, 5, 9, 30, tzinfo=dt.timezone.utc)
OFFICER = dict(public_id="5f0c1d2e-0000-4000-8000-00000000c4a1", name="Officer Example",
               permissions=["contracts.client.read", "contracts.client.write"])
READER = dict(OFFICER, public_id="5f0c1d2e-0000-4000-8000-00000000c4a2", permissions=["contracts.client.read"])
OTHER = dict(OFFICER, public_id="5f0c1d2e-0000-4000-8000-00000000c4a3",
             permissions=["contracts.agreement.write", "contracts.sla.manage", "desk.ticket.write"])
UNSET = {"is_supported": False, "included_in_subscription": False, "invoice_as": None, "version": 0}


@pytest.fixture()
def sessions(migrated, app_engine):
    """The products and staff copies empty before and after: the runtime login cannot delete them."""
    owner = create_engine(migrated.owner_url)
    empty = text("TRUNCATE clients.product_ref, service.staff_ref CASCADE")
    with owner.begin() as c:
        c.execute(empty)
    yield make_session_factory(app_engine)
    with owner.begin() as c:
        c.execute(empty)
    owner.dispose()


@pytest.fixture()
def officer(sessions, app, hrflow):  # noqa: F811
    return _signed_in(app, hrflow, OFFICER)


def _signed_in(app, hrflow, person) -> TestClient:  # noqa: F811
    browser = _browser(app)
    browser.headers["Origin"] = TEST_ORIGIN
    assert _sign_in(browser, hrflow, person=person)[1].status_code == 302
    return browser


@contextlib.contextmanager
def _as_hrflow():
    token = context.set_actor(context.Actor(kind="service", service="hrflow"))
    try:
        yield
    finally:
        context.reset_actor(token)


def _from_hrflow(sessions, name, product_id=None, version=1, active=True, code="EX-1") -> str:
    """Writes HRFlow's copy of one product, as its message does."""
    with _as_hrflow(), sessions() as s:
        row = s.get(ProductRef, product_id) if product_id else None
        if row is None:
            row = ProductRef(id=product_id or str(uuid.uuid4()))
            s.add(row)
        row.name, row.code, row.product_type, row.is_active = name, code, "license", active
        row.version, row.received_at = version, NOW
        s.commit()
        return row.id


def _save(browser, product_id, version=0, supported=True, included=False, invoice_as=None):
    return browser.put(f"/api/products/{product_id}/settings", json={
        "is_supported": supported, "included_in_subscription": included, "invoice_as_product_id": invoice_as,
        "version": version})


def _saved(*args, **kw) -> None:
    r = _save(*args, **kw)
    assert r.status_code == 204, r.text


def _list(browser) -> dict[str, dict]:
    r = browser.get("/api/products")
    assert r.status_code == 200, r.text
    return {p["id"]: p for p in r.json()["products"]}


def _audit(sessions, product_id) -> list[AuditLog]:
    with sessions() as s:
        return list(s.scalars(select(AuditLog).where(AuditLog.entity == "clients.product_setting",
                                                     AuditLog.entity_id == product_id).order_by(AuditLog.id)))


def test_nothing_is_supported_until_someone_says_so(sessions, officer):
    viewer, archive = _from_hrflow(sessions, "example viewer", code="EV"), _from_hrflow(sessions, "Example Archive")
    _from_hrflow(sessions, "Example Old", active=False)  # archived in HRFlow: not listed
    found = _list(officer)
    assert list(found) == [archive, viewer]  # by name, whatever the case
    assert found[viewer] == {"id": viewer, "name": "example viewer", "code": "EV"} | UNSET
    _saved(officer, viewer, supported=False)  # saving what is already so makes no row and no audit entry
    assert _list(officer)[viewer]["version"] == 0 and _audit(sessions, viewer) == []


def test_the_three_settings_are_saved_and_audited(sessions, officer):
    cloud, line = _from_hrflow(sessions, "Example Cloud"), _from_hrflow(sessions, "Example Support Plan", code="PLAN")
    _saved(officer, cloud, included=True, invoice_as=line)
    assert _list(officer)[cloud] == {
        "id": cloud, "name": "Example Cloud", "code": "EX-1", "is_supported": True, "included_in_subscription": True,
        "invoice_as": {"id": line, "name": "Example Support Plan", "code": "PLAN", "archived": False}, "version": 1}
    assert _list(officer)[line]["version"] == 0  # the other product is not touched
    _saved(officer, cloud, version=1, supported=False)
    assert _list(officer)[cloud] == {"id": cloud, "name": "Example Cloud", "code": "EX-1"} | UNSET | {"version": 2}

    first, second = _audit(sessions, cloud)
    assert (first.action, second.action) == ("insert", "update")
    assert {first.actor_person_id, second.actor_person_id} == {OFFICER["public_id"]}
    assert second.changes == {"is_supported": {"old": True, "new": False},
                              "included_in_subscription": {"old": True, "new": False},
                              "invoice_as_product_id": {"old": line, "new": None}}


def test_a_product_renamed_in_hrflow_keeps_its_settings(sessions, officer):
    product, line = _from_hrflow(sessions, "Example Viewer"), _from_hrflow(sessions, "Example Plan")
    _saved(officer, product, included=True, invoice_as=line)
    before = _list(officer)[product]
    _from_hrflow(sessions, "Example Viewer Pro", product, version=2, code="EX-2")
    assert _list(officer)[product] == before | {"name": "Example Viewer Pro", "code": "EX-2"}
    # Archived and active again: off the list, then back with the same settings.
    _from_hrflow(sessions, "Example Viewer Pro", product, version=3, active=False, code="EX-2")
    assert product not in _list(officer)
    _from_hrflow(sessions, "Example Viewer Pro", product, version=4, code="EX-2")
    assert _list(officer)[product] == before | {"name": "Example Viewer Pro", "code": "EX-2"}


def test_an_archived_product_cannot_be_chosen(sessions, officer):
    product, old = _from_hrflow(sessions, "Example Viewer"), _from_hrflow(sessions, "Example Old", active=False)
    for wrong in (old, product, str(uuid.uuid4())):  # archived, itself, unknown
        assert _save(officer, product, invoice_as=wrong).status_code == 422
    assert _list(officer)[product]["version"] == 0 and _audit(sessions, product) == []


def test_a_choice_archived_later_stays_with_a_warning(sessions, officer):
    product, line = _from_hrflow(sessions, "Example Viewer"), _from_hrflow(sessions, "Example Plan")
    _saved(officer, product, invoice_as=line)
    _from_hrflow(sessions, "Example Plan", line, version=2, active=False)
    assert _list(officer)[product]["invoice_as"] == {"id": line, "name": "Example Plan", "code": "EX-1",
                                                     "archived": True}
    _saved(officer, product, version=1, included=True, invoice_as=line)  # the other settings can still be changed
    _saved(officer, product, version=2)
    # Once left, it cannot be chosen again.
    assert _save(officer, product, version=3, invoice_as=line).status_code == 422


def test_the_second_of_two_people_is_refused(sessions, officer, app, hrflow):  # noqa: F811
    product = _from_hrflow(sessions, "Example Viewer")
    colleague = _signed_in(app, hrflow, dict(OFFICER, public_id="5f0c1d2e-0000-4000-8000-00000000c4a4"))
    _saved(officer, product, included=True)
    assert _save(colleague, product, supported=False).status_code == 409  # both opened it before any settings existed
    _saved(officer, product, version=1)
    assert _save(colleague, product, version=1, supported=False).status_code == 409
    now = _list(colleague)[product]
    assert (now["is_supported"], now["included_in_subscription"], now["version"]) == (True, False, 2)
    _saved(colleague, product, version=2, supported=False)  # after seeing the change they can save again


def test_the_second_person_is_told_who_saved_first(sessions, officer, app, hrflow, migrated):  # noqa: F811
    product = _from_hrflow(sessions, "Example Viewer")
    colleague = _signed_in(app, hrflow, dict(OFFICER, public_id="5f0c1d2e-0000-4000-8000-00000000c4a4"))
    _saved(officer, product)
    refused = {"detail": "changed by someone else", "minutes_ago": 0}
    assert _save(colleague, product).json() == refused | {"saved_by": None}  # HRFlow has not sent this person yet
    with sessions() as s, _as_hrflow():
        s.add(StaffRef(id=OFFICER["public_id"], name="Officer From Staff", email="officer@example.test", is_active=True,
                       version=1, received_at=NOW))
        s.commit()
    assert _save(colleague, product).json() == refused | {"saved_by": "Officer From Staff"}


def test_a_product_archived_while_it_is_edited_keeps_its_settings(sessions, officer):
    fresh, known = _from_hrflow(sessions, "Example Viewer"), _from_hrflow(sessions, "Example Archive")
    _saved(officer, known, included=True)
    before, audit = _list(officer), len(_audit(sessions, known))
    for product, version in ((fresh, 0), (known, 1)):
        _from_hrflow(sessions, before[product]["name"], product, version=2, active=False)
        assert _save(officer, product, version=version, supported=version == 0).status_code == 404
        _from_hrflow(sessions, before[product]["name"], product, version=3)
    assert _list(officer) == before
    assert _audit(sessions, fresh) == [] and len(_audit(sessions, known)) == audit


@pytest.mark.parametrize("which", ["product", "choice"])
def test_a_product_cannot_be_archived_between_the_check_and_the_save(sessions, officer, which):
    """The archive message waits for the save, or the save sees it: here the message is first and not saved yet."""
    product, line = _from_hrflow(sessions, "Example Viewer"), _from_hrflow(sessions, "Example Plan")
    answers = []
    with sessions() as s, _as_hrflow():
        s.get(ProductRef, product if which == "product" else line).is_active = False
        s.flush()
        save = threading.Thread(target=lambda: answers.append(_save(officer, product, invoice_as=line).status_code))
        save.start()
        save.join(1)
        assert save.is_alive() and answers == []  # it waits
        s.commit()
    save.join(20)
    assert answers == [404 if which == "product" else 422]
    assert _audit(sessions, product) == []


@pytest.mark.parametrize("known", [False, True])
def test_two_saves_at_the_same_moment(sessions, officer, known):
    product = _from_hrflow(sessions, "Example Viewer")
    if known:
        _saved(officer, product)
    version, outcomes, both_read = int(known), [], threading.Barrier(2)

    def save(supported):
        token = context.set_actor(context.Actor(kind="person", person_id="u-1001"))
        try:
            with sessions() as s:
                s.get(ProductSetting, product)
                both_read.wait(10)
                try:
                    products.save_settings(s, product, version, is_supported=supported, included_in_subscription=True,
                                           invoice_as_product_id=None)
                    s.commit()
                    outcomes.append("saved")
                except products.ChangedMeanwhile:
                    outcomes.append("refused")
        finally:
            context.reset_actor(token)

    threads = [threading.Thread(target=save, args=(value,)) for value in (True, False)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    assert sorted(outcomes) == ["refused", "saved"]
    assert _list(officer)[product]["version"] == version + 1


def test_permissions(sessions, app, hrflow):  # noqa: F811
    product = _from_hrflow(sessions, "Example Viewer")
    reader, other = _signed_in(app, hrflow, READER), _signed_in(app, hrflow, OTHER)
    assert product in _list(reader)
    assert _save(reader, product).status_code == 403
    assert other.get("/api/products").status_code == 403 and _save(other, product).status_code == 403
    assert _browser(app).get("/api/products").status_code == 401
    assert _list(reader)[product]["version"] == 0


def test_an_unknown_product_or_a_wrong_value_is_refused(sessions, officer):
    product = _from_hrflow(sessions, "Example Viewer")
    for unknown in (str(uuid.uuid4()), "a%00b"):
        assert _save(officer, unknown).status_code == 404
    for wrong in (dict(version=-1), dict(version=2**31), dict(invoice_as="a\0b"), dict(supported=None)):
        assert _save(officer, product, **wrong).status_code == 422
