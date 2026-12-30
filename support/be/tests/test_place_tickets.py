"""TKT-8: the tickets of a client and of a site, through the browser API. Made-up data only."""
import datetime as dt

from app.clients import api as clients
from app.clients import moving
from app.clients.models import ClientSite
from app.desk.models_tickets import Ticket
from tests.test_clients_products import _new_client, client, products, seller  # noqa: F401
from tests.test_clients_search import READER, _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_tables import TODAY, _new, pinned_today  # noqa: F401
from tests.test_tickets import AGENT, LOOKER, OUTSIDER, _has, _open, agent  # noqa: F401


def _listed(browser, kind, place_id) -> list[dict]:
    answer = browser.get(f"/api/desk/{kind}/{place_id}/tickets")
    assert answer.status_code == 200, answer.text
    return answer.json()["tickets"]


def _move(db, duplicate, right, joins):  # noqa: F811
    clients.lock_for_move(db, duplicate.id, {right.id})
    moving.move_records(db, duplicate.id, right.id, joins)
    db.commit()


def test_a_client_lists_what_is_not_done_and_a_site_all_of_it(db, agent, client, products, app, hrflow):  # noqa: F811
    product = products("RadView Example")
    _has(db, client, product)
    first = _open(agent, client, product, title="Worklist is empty")
    done = _open(agent, client, product, title="Old question")
    db.rollback()
    closed = db.get(Ticket, done["id"])
    closed.status, closed.close_reason = "closed", "solved"
    db.commit()

    reader = _signed_in(app, hrflow, LOOKER)  # desk.ticket.read alone is enough
    (row,) = _listed(reader, "clients", client.id)
    assert (row["id"], row["number"], row["title"], row["status"]) == (
        first["id"], first["number"], "Worklist is empty", "new")
    assert (row["site_name"], row["product_name"]) == ("Main site", "RadView Example")
    at_site = _listed(reader, "sites", client.main_site)
    assert [(t["title"], t["status"], t["close_reason"]) for t in at_site] == [
        ("Old question", "closed", "solved"), ("Worklist is empty", "new", None)]


def test_contract_permission_alone_gets_nothing(db, agent, client, app, hrflow):  # noqa: F811
    _open(agent, client, title="Worklist is empty")
    outsider = _signed_in(app, hrflow, OUTSIDER)
    for path in (f"/api/desk/clients/{client.id}/tickets", f"/api/desk/sites/{client.main_site}/tickets"):
        answer = outsider.get(path)
        assert answer.status_code == 403 and "Worklist" not in answer.text


def test_what_is_not_there(db, agent):  # noqa: F811
    for path in ("clients/none", "sites/none", f"clients/{'x' * 37}", "sites/%00"):
        assert agent.get(f"/api/desk/{path}/tickets").status_code == 404


def test_a_joined_site_and_a_moved_client(db, agent, client, products):  # noqa: F811
    """The ticket keeps naming the old site (CON-12); it is listed at the site joined into, and on the right client."""
    right = _new_client(db, "Right Example Hospital")
    second = _new(db, ClientSite(client_id=right.id, name="Second site"))
    product = products("RadView Example")
    _has(db, client, product)
    ticket = _open(agent, client, product, title="Images are slow")
    _move(db, client, right, {client.main_site: (right.main_site, TODAY)})

    assert _listed(agent, "clients", client.id) == []
    (row,) = _listed(agent, "clients", right.id)
    assert (row["id"], row["site_name"], row["product_name"]) == (ticket["id"], "Main site", "RadView Example")
    assert [t["id"] for t in _listed(agent, "sites", right.main_site)] == [ticket["id"]]
    assert _listed(agent, "sites", client.main_site) == []  # a joined site has no page of its own
    assert _listed(agent, "sites", second.id) == []

    # Joined on once more: still found, under the name of the site it counts at.
    old = db.get(ClientSite, right.main_site)
    old.merged_into_id, old.merged_from, old.archived_at = second.id, TODAY, dt.datetime.now(dt.timezone.utc)
    db.commit()
    assert [t["id"] for t in _listed(agent, "sites", second.id)] == [ticket["id"]]
    assert _listed(agent, "clients", right.id)[0]["site_name"] == "Second site"
