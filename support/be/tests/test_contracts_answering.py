"""CON-9b: answering what an import left waiting, through the API. Made-up clients and products only."""
import datetime as dt
import uuid

import pytest
from sqlalchemy import event, select
from sqlalchemy.engine import Engine

from app.clients.models import Client, ClientProduct, ClientSite
from app.contracts import answering, cover, decisions, moving, starting
from app.contracts.models import Agreement, Entitlement, Event, ManagerRequest
from tests.test_clients_page import staff  # noqa: F401
from tests.test_clients_products import client, products  # noqa: F401  (fixtures)
from tests.test_contracts_deals import _ok
from tests.test_contracts_move import MANAGER as MOVER, _move
from tests.test_clients_search import OTHER, _signed_in, app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contract_import_preview import MANAGER, _cloud, _row, officer, pacs  # noqa: F401
from tests.test_contract_import_save import (_all, _by_client, _import, cover_today, no_batches,  # noqa: F401
                                            today)

DAY = dt.date(2026, 12, 28)
WHY = "Made-up answer"
RIGHTS = ["contracts.cover.release", "contracts.agreement.read", "contracts.client.read"]
ANSWERER = dict(MANAGER, permissions=sorted(set(MANAGER["permissions"] + RIGHTS)))


@pytest.fixture(autouse=True)
def answered_on(monkeypatch):
    monkeypatch.setattr(answering, "today_in", lambda _zone, _at=None: DAY)


@pytest.fixture()
def manager(db, app, hrflow, officer):  # noqa: F811
    return _signed_in(app, hrflow, ANSWERER)


def _grace(**changes) -> dict:
    return _row(**dict(client="Grace Hospital", situation="Expired, in grace", start_date="2025-12-01",
                       end_date="2026-11-30", grace_end_date="2026-12-30", reason="Renewal agreed") | changes)


def _free() -> dict:
    return _cloud(client="Free Hospital", situation="Free, by our decision", start_date=None, end_date="2027-06-30")


def _waiting(browser) -> list[dict]:
    answer = browser.get("/api/requests")
    assert answer.status_code == 200, answer.text
    return answer.json()["requests"]


def _send(browser, request, how, reason=WHY):
    return browser.post(f"/api/requests/{request['id']}/{how}",
                        json={"version": request["version"], "seen": request["seen"],
                              "reason": reason})


@pytest.fixture()
def asked(officer, manager, pacs):  # noqa: F811
    """An officer imports a grace row and a free one: both wait."""
    _import(officer, _grace(), _free())
    return {one["kind"]: one for one in _waiting(manager)}


def _answer_of(db, cover_row):
    db.expire_all()
    return cover.check_cover(db, cover_row.client_product_id, DAY, "problem").result


def test_what_waits_is_listed_with_what_accepting_would_give(asked):
    assert sorted(asked) == ["free", "grace"]
    grace, free = asked["grace"], asked["free"]
    assert (grace["client_name"], grace["reason"], grace["out_of_date"]) == ("Grace Hospital", "Renewal agreed", False)
    assert grace["number"] and free["number"] is None
    assert [(line["start_date"], line["end_date"]) for line in grace["lines"]] == [("2026-12-01", "2026-12-30")]
    assert [(line["site_name"], line["end_date"]) for line in free["lines"]] == [("Main site", "2027-06-30")]


def test_accepting_gives_the_cover_of_the_sheet_and_lists_the_decision(db, manager, asked):  # noqa: F811
    before = _by_client(db)["Grace Hospital"]
    assert _answer_of(db, before[0]) == "not_covered"
    for request in asked.values():
        assert _send(manager, request, "accept").status_code == 200
    assert _waiting(manager) == []
    covers = _by_client(db)
    source, grace = covers["Grace Hospital"]
    assert [(c.status, c.covered_from, c.start_kind) for c in (source, grace, *covers["Free Hospital"])] == [
        ("active", dt.date(2025, 12, 1), "direct"), ("active", dt.date(2026, 12, 1), "direct"),
        ("active", DAY, "direct")]
    assert _answer_of(db, grace) == _answer_of(db, covers["Free Hospital"][0]) == "covered"
    [contract] = _all(db, Agreement)
    assert contract.status == "active"
    given = {e.kind: e for e in _all(db, Event) if e.manager_reason}
    assert sorted(given) == ["free_given", "grace_given"]
    assert given["grace_given"].detail["lines"][0]["entitlement_id"] == source.id
    assert given["grace_given"].agreement_line_id == source.agreement_line_id
    listed = sorted(d.decision for d in decisions.month_of(db, None).rows)
    assert listed == ["free", "grace"]


def test_refusing_cancels_the_cover_but_keeps_the_old_term(db, manager, asked):  # noqa: F811
    for request in asked.values():
        assert _send(manager, request, "refuse").status_code == 200
    covers = _by_client(db)
    source, grace = covers["Grace Hospital"]
    assert (source.status, grace.status, grace.cancel_kind) == ("active", "cancelled", "refused")
    assert [c.status for c in covers["Free Hospital"]] == ["cancelled"]
    assert _answer_of(db, grace) == "not_covered"
    later = dt.datetime.now(dt.timezone.utc).date() + dt.timedelta(days=2)  # after the day of the refusal
    for row in (grace, *covers["Free Hospital"]):
        assert cover.check_cover(db, row.client_product_id, later, "problem").reason_code == cover.REFUSED
    assert sorted((e.kind, e.manager_reason) for e in _all(db, Event) if e.manager_reason) == [
        ("import_refused", WHY)] * 2
    assert decisions.month_of(db, None).rows == []


def test_only_the_same_answer_again_counts_as_done(db, app, hrflow, manager, asked):  # noqa: F811
    other = _signed_in(app, hrflow, dict(OTHER, public_id="5f0c1d2e-0000-4000-8000-00000000c1a9",
                                         permissions=RIGHTS))
    request = asked["free"]
    assert _send(manager, request, "accept").status_code == 200
    assert _send(manager, request, "accept").status_code == 200
    for browser, how, reason in ((manager, "refuse", WHY), (manager, "accept", "Something else"),
                                 (other, "accept", WHY)):
        answer = _send(browser, request, how, reason)
        assert (answer.status_code, answer.json()["detail"]) == (409, "changed by someone else")
    assert [e.kind for e in _all(db, Event) if e.manager_reason] == ["free_given"]


def test_cover_changed_since_it_was_asked_can_only_be_refused(db, manager, asked):  # noqa: F811
    free = _by_client(db)["Free Hospital"][0]
    db.get(Entitlement, free.id).end_date = dt.date(2027, 5, 31)
    db.commit()
    request = next(one for one in _waiting(manager) if one["kind"] == "free")
    assert request["out_of_date"]
    answer = _send(manager, request, "accept")
    assert (answer.status_code, answer.json()["detail"]) == (422, "request is out of date")
    assert _by_client(db)["Free Hospital"][0].status == "pending_approval"
    assert _send(manager, request, "refuse").status_code == 200
    assert _by_client(db)["Free Hospital"][0].status == "cancelled"


def test_a_reason_and_all_three_rights_are_needed(db, app, hrflow, officer, manager, asked):  # noqa: F811
    request = asked["grace"]
    answer = _send(manager, request, "accept", "  ")
    assert (answer.status_code, answer.json()["detail"]) == (422, "reason is needed")
    lacking = [_signed_in(app, hrflow, dict(OTHER, public_id=f"5f0c1d2e-0000-4000-8000-00000000c1d{number}",
                                            permissions=[r for r in RIGHTS if r != right]))
               for number, right in enumerate(RIGHTS)]
    for browser in (officer, *lacking):
        assert browser.get("/api/requests").status_code == 403
        for how in ("accept", "refuse"):
            assert _send(browser, request, how).status_code == 403
    assert _send(manager, request | {"id": "no-such-request"}, "accept").status_code == 404
    assert {r.status for r in _all(db, ManagerRequest)} == {"open"}


@pytest.mark.parametrize("end", ("2026-12-28", "2026-12-31"))  # the last day is today, or still to come
def test_refusing_a_grace_never_starts_a_term_that_is_not_over(db, officer, manager, pacs, end):  # noqa: F811
    _import(officer, _grace(end_date=end, grace_end_date="2027-01-20"))
    [request] = _waiting(manager)
    assert _send(manager, request, "refuse").status_code == 200
    source, grace = _by_client(db)["Grace Hospital"]
    assert [(c.status, c.cancel_kind) for c in (source, grace)] == [("cancelled", "refused")] * 2
    assert _answer_of(db, source) == "not_covered"
    assert [a.status for a in _all(db, Agreement)] == ["agreed"]


@pytest.mark.parametrize("which", ("annual", "grace"))
def test_refusing_after_one_of_the_pair_changed(db, officer, manager, pacs, which):  # noqa: F811
    _import(officer, _grace())
    source, grace = _by_client(db)["Grace Hospital"]
    row = db.get(Entitlement, (source if which == "annual" else grace).id)
    if which == "annual":
        row.end_date = dt.date(2026, 11, 29)
    else:
        row.status, row.cancel_kind = "cancelled", "ended_early"
    db.commit()
    [request] = _waiting(manager)
    assert request["out_of_date"]
    assert _send(manager, request, "accept").status_code == 422
    assert _send(manager, request, "refuse").status_code == 200
    source, grace = _by_client(db)["Grace Hospital"]
    # A changed term never starts; an unchanged one that is over is history whatever became of its grace.
    expected = ("cancelled", "agreed") if which == "annual" else ("active", "active")
    assert (source.status, _all(db, Agreement)[0].status) == expected
    assert grace.status == "cancelled"


def test_a_refusal_that_straddles_midnight_changes_nothing(db, manager, asked, monkeypatch):  # noqa: F811
    days = iter((DAY, DAY + dt.timedelta(days=1)))
    monkeypatch.setattr(answering, "today_in", lambda _zone: next(days))
    answer = _send(manager, asked["grace"], "refuse")
    assert (answer.status_code, answer.json()["detail"]) == (409, "the day changed")
    assert [c.status for c in _by_client(db)["Grace Hospital"]] == ["pending_approval"] * 2


@pytest.mark.parametrize("how", ("accept", "refuse"))
def test_two_terms_of_one_product_are_answered_once_each_on_its_own_line(db, officer, manager, pacs, how):  # noqa: F811
    _import(officer, _grace(start_date="2024-12-01", end_date="2025-11-30", grace_end_date="2025-12-20"), _grace())
    [request] = _waiting(manager)
    for _press in (1, 2):
        assert _send(manager, request, how).status_code == 200
    [saved] = _all(db, ManagerRequest)
    assert saved.version == request["version"] + 1
    covers = {c.id: c for c in _by_client(db)["Grace Hospital"]}
    graces = {e.entitlement_id: e.agreement_line_id for e in _all(db, Event)
              if e.manager_reason and covers[e.entitlement_id].kind == "grace"}
    assert graces == {c.id: covers[c.grace_for_id].agreement_line_id for c in covers.values() if c.kind == "grace"}
    assert len(set(graces.values())) == 2


@pytest.mark.parametrize("first", ("free", "grace"))
def test_free_cover_and_a_grace_at_one_place_answer_in_either_order(db, officer, manager, pacs, first):  # noqa: F811
    _import(officer, _grace(), _cloud(client="Grace Hospital", situation="Free, by our decision",
                                      start_date="2026-12-15", end_date="2027-06-30"))
    asked = {one["kind"]: one for one in _waiting(manager)}
    assert _send(manager, asked.pop(first), "accept").status_code == 200
    [other] = _waiting(manager)
    assert not other["out_of_date"]
    if first == "free":
        assert other["lines"][0]["end_date"] == "2026-12-14"  # not the sheet's 30 December
    assert _send(manager, other, "accept").status_code == 200
    [grace] = [c for c in _by_client(db)["Grace Hospital"] if c.kind == "grace"]
    assert grace.capped_on == dt.date(2026, 12, 14)
    assert cover.check_cover(db, grace.client_product_id, dt.date(2026, 12, 10), "problem").result == "covered"


def test_an_archived_client_can_only_be_refused(db, manager, asked):  # noqa: F811
    request = asked["free"]
    db.get(Client, request["client_id"]).archived_at = dt.datetime.now(dt.timezone.utc)
    db.commit()
    listed = next(one for one in _waiting(manager) if one["id"] == request["id"])
    assert listed["out_of_date"]
    answer = _send(manager, request, "accept")
    assert (answer.status_code, answer.json()["detail"]) == (409, "changed by someone else")
    for _press in (1, 2):
        assert _send(manager, request, "refuse").status_code == 200
    assert [c.status for c in _by_client(db)["Free Hospital"]] == ["cancelled"]


def _two_requests(db, officer, manager) -> tuple[dict, dict]:
    """A: a term and its grace. B: the next term, on another contract, over too and asked with its own grace."""
    _import(officer, _grace(start_date="2024-12-01", end_date="2025-11-30", grace_end_date="2025-12-20"))
    [a] = _waiting(manager)
    _import(officer, _grace(contract_reference="C-2", start_date="2025-12-01", end_date="2026-11-30",
                            grace_end_date="2026-12-30"))
    [b] = [one for one in _waiting(manager) if one["id"] != a["id"]]
    return a, b


def _now_open(manager, request) -> dict:  # noqa: F811
    """The request as it is asked now: it is asked again when a cap changes what it gives."""
    [found] = [one for one in _waiting(manager) if one["number"] == request["number"]]
    return found


@pytest.mark.parametrize("order", ("accept first", "refuse first"))
def test_history_kept_on_a_refusal_caps_an_earlier_grace_in_either_order(db, officer, manager, pacs,  # noqa: F811
                                                                         order):
    a, b = _two_requests(db, officer, manager)
    if order == "accept first":
        assert _send(manager, a, "accept").status_code == 200
        assert _send(manager, b, "refuse").status_code == 200
    else:
        assert _send(manager, b, "refuse").status_code == 200
        assert _send(manager, a, "accept").status_code == 409  # it showed more than it would give now
        a = _now_open(manager, a)
        assert not a["out_of_date"] and a["lines"][0]["no_days"]
        assert _send(manager, a, "accept").status_code == 200
    grace = next(c for c in _by_client(db)["Grace Hospital"]
                 if c.kind == "grace" and c.start_date == dt.date(2025, 12, 1))
    assert (grace.status, grace.capped_on) == ("active", dt.date(2025, 11, 30))


def _free_from_15() -> dict:
    return _cloud(client="Grace Hospital", situation="Free, by our decision", start_date="2026-12-15",
                  end_date="2026-12-20")


def test_a_cap_stays_when_the_cover_that_made_it_is_gone(db, officer, manager, pacs):  # noqa: F811
    _import(officer, _grace(), _free_from_15())
    asked = {one["kind"]: one for one in _waiting(manager)}
    assert _send(manager, asked["free"], "accept").status_code == 200
    free = next(c for c in _by_client(db)["Grace Hospital"] if c.kind == "free")
    db.get(Entitlement, free.id).status, db.get(Entitlement, free.id).cancel_kind = "cancelled", "ended_early"
    db.commit()
    assert _send(manager, asked["grace"], "accept").status_code == 409  # the old screen showed 30 December
    [again] = _waiting(manager)
    assert (again["out_of_date"], again["lines"][0]["end_date"]) == (False, "2026-12-14")
    grace = next(c for c in _by_client(db)["Grace Hospital"] if c.kind == "grace")
    assert cover.check_cover(db, grace.client_product_id, dt.date(2026, 12, 18), "problem").result == "not_covered"
    assert _send(manager, again, "accept").status_code == 200


def test_asking_again_after_a_cap_does_not_revive_a_stale_request(db, officer, manager, pacs):  # noqa: F811
    _import(officer, _grace(), _free_from_15())
    asked = {one["kind"]: one for one in _waiting(manager)}
    source = next(c for c in _by_client(db)["Grace Hospital"] if c.kind == "annual")
    db.get(Entitlement, source.id).end_date = dt.date(2026, 11, 29)
    db.commit()
    assert _send(manager, asked["free"], "accept").status_code == 200
    [again] = _waiting(manager)
    assert again["id"] != asked["grace"]["id"] and again["out_of_date"]
    assert _send(manager, again, "accept").status_code == 422


@pytest.mark.parametrize("end, effect", (("2026-11-30", "kept"), ("2026-12-31", "cancelled")))
def test_the_term_a_grace_follows_is_shown_and_recorded(db, officer, manager, pacs, end, effect):  # noqa: F811
    _import(officer, _grace(end_date=end, grace_end_date="2026-12-30" if effect == "kept" else "2027-01-10"))
    [request] = _waiting(manager)
    assert request["lines"][0]["term"] == {"start_date": "2025-12-01", "end_date": end, "if_refused": effect}
    assert _send(manager, request, "refuse").status_code == 200
    terms = [e.detail["term"] for e in _all(db, Event) if "term" in e.detail]
    assert [(t["end_date"], t["outcome"]) for t in terms] == [(end, effect)]


@pytest.mark.parametrize("next_start, last", (("2026-12-15", "2026-12-14"), ("2026-12-01", None)))
def test_the_preview_counts_the_other_terms_of_the_same_request(db, officer, manager, pacs,  # noqa: F811
                                                                next_start, last):
    _import(officer, _grace(),
            _grace(start_date=next_start, end_date="2027-11-30", grace_end_date="2027-12-20"))
    [request] = _waiting(manager)
    first = min(request["lines"], key=lambda line: line["start_date"])
    assert (first["end_date"], first["no_days"]) == (last, last is None)
    assert _send(manager, request, "accept").status_code == 200
    grace = min((c for c in _by_client(db)["Grace Hospital"] if c.kind == "grace"), key=lambda c: c.start_date)
    until = dt.date.fromisoformat(next_start) - dt.timedelta(days=1)
    assert grace.capped_on == until
    [event] = [e for e in _all(db, Event) if e.entitlement_id == grace.id and e.kind == "grace_given"]
    assert (event.detail["until"], event.detail.get("no_days", False)) == (last, last is None)


def _accept_during(monkeypatch, app, request) -> None:  # noqa: F811
    """Another acceptance commits in the middle of the next listing, after it has read what the requests name."""
    read, waited = answering.names_of, [request]

    def names_of(db, ids):
        if waited and db.connection().get_isolation_level() == "REPEATABLE READ":  # the listing, not the answer
            one = waited.pop()
            with app.state.sessions() as other:
                answering.answer(other, one["id"], one["version"], one["seen"], WHY,
                                 accept=True)
                other.commit()
        return read(db, ids)

    monkeypatch.setattr(answering, "names_of", names_of)


@pytest.mark.parametrize("after", ("reading", "answering"))
def test_the_list_is_one_snapshot_when_another_answer_commits_meanwhile(db, app, officer, manager, pacs,  # noqa: F811
                                                                        monkeypatch, after):
    a, b = _two_requests(db, officer, manager)  # accepting B starts a term that replaces A's grace
    _accept_during(monkeypatch, app, b)
    if after == "reading":
        answer, then = manager.get("/api/requests"), {a["id"], b["id"]}
    else:
        answer, then = _send(manager, a, "refuse"), {b["id"]}
    assert answer.status_code == 200, answer.text
    assert {one["id"] for one in answer.json()["requests"]} == then  # as it was when the listing began
    assert [one["number"] for one in _waiting(manager)] == ([a["number"]] if after == "reading" else [])


def test_refusing_after_midnight_is_told_when_it_would_keep_the_term(db, officer, manager, pacs,  # noqa: F811
                                                                     monkeypatch):
    _import(officer, _grace(end_date="2026-12-28", grace_end_date="2027-01-10"))
    [shown] = _waiting(manager)
    assert shown["lines"][0]["term"]["if_refused"] == "cancelled"  # it still runs on its last day
    monkeypatch.setattr(answering, "today_in", lambda _zone, _at=None: DAY + dt.timedelta(days=1))
    assert _send(manager, shown, "refuse").status_code == 409
    [again] = _waiting(manager)
    assert again["lines"][0]["term"]["if_refused"] == "kept"
    assert _send(manager, again, "refuse").status_code == 200


def test_the_list_reads_the_database_as_often_for_three_graces_as_for_one(officer, manager, pacs):  # noqa: F811
    def reads() -> int:
        statements = []
        listener = lambda *args: statements.append(args[2])  # noqa: E731
        event.listen(Engine, "before_cursor_execute", listener)
        try:
            _waiting(manager)
        finally:
            event.remove(Engine, "before_cursor_execute", listener)
        return len(statements)

    _import(officer, _grace())
    one = reads()
    _import(officer, _grace(client="Second Hospital", contract_reference="C-2"), _free())
    _import(officer, _grace(client="Third Hospital", contract_reference="C-3"))
    assert len(_waiting(manager)) == 4 and reads() == one


@pytest.mark.parametrize("how", ("accept", "refuse"))
def test_an_answer_is_given_on_what_the_list_showed(officer, manager, pacs, monkeypatch, how):  # noqa: F811
    _import(officer, _grace(end_date="2026-12-28", grace_end_date="2027-01-10"), _free())
    shown = {one["kind"]: one for one in _waiting(manager)}
    grace, free = shown["grace"], shown["free"]
    for bad in ("", "x" * 64, grace["seen"].upper()):
        assert _send(manager, dict(grace, seen=bad), how).status_code == 422
    for request, other in ((grace, free), (free, grace)):
        assert _send(manager, dict(request, seen=other["seen"]), how).status_code == 409
    monkeypatch.setattr(answering, "today_in", lambda _zone, _at=None: DAY + dt.timedelta(days=1))
    assert _send(manager, grace, how).status_code == 409  # listed on the last day of the term
    [again] = [one for one in _waiting(manager) if one["id"] == grace["id"]]
    assert _send(manager, again, how).status_code == 200
    assert _send(manager, again, how).status_code == 200  # the second press


def test_cover_without_a_contract_asks_about_a_waiting_grace_again(db, manager, asked):  # noqa: F811
    """CON-13: free or cloud cover shortens a grace that waits. The request is asked again and can be answered."""
    old = asked["grace"]
    grace = db.scalars(select(Entitlement).where(Entitlement.kind == "grace")).one()
    line = db.get(ClientProduct, grace.client_product_id)
    given = manager.post("/api/contracts/direct-cover", json={
        "id": str(uuid.uuid4()), "line_id": line.id, "version": line.version, "kind": "free",
        "start_date": "2026-12-15", "end_date": "2027-06-30", "reason": WHY})
    assert given.status_code == 200, given.text
    assert _send(manager, old, "accept").status_code == 409
    new = {one["kind"]: one for one in _waiting(manager)}["grace"]
    assert new["id"] != old["id"] and not new["out_of_date"]
    assert _send(manager, new, "accept").status_code == 200
    db.expire_all()
    grace = db.get(Entitlement, grace.id)
    assert (grace.status, grace.capped_on) == ("active", dt.date(2026, 12, 14))


@pytest.mark.parametrize("how", ("accept", "refuse"))
def test_an_imported_row_moved_to_another_client_is_asked_again(db, app, hrflow, officer, manager, pacs,  # noqa: F811
                                                                client, how):  # noqa: F811
    """CON-12, no site joined: an answer read before the move conflicts, a fresh one works."""
    _import(officer, _free())
    [old] = _waiting(manager)
    mover = _signed_in(app, hrflow, MOVER | {"public_id": "5f0c1d2e-0000-4000-8000-00000000c13f"})
    duplicate = db.get(Client, old["client_id"])
    db.get(ClientSite, client.main_site).name = "Head office"  # nothing is joined, so the names must differ
    db.commit()
    _ok(_move(mover, duplicate, client))
    assert _send(manager, old, how).status_code == 409
    [new] = _waiting(manager)
    assert new["id"] != old["id"] and new["client_id"] == client.id and not new["out_of_date"]
    assert _send(manager, new, how).status_code == 200


def _joined(db, app, hrflow, officer, manager, client, row, before=None) -> tuple[dict, dict]:  # noqa: F811
    """An imported row's client is moved into `client`, its site into the main site there. The request before and after."""
    _import(officer, row)
    [old] = _waiting(manager)
    mover = _signed_in(app, hrflow, MOVER | {"public_id": "5f0c1d2e-0000-4000-8000-00000000c13f"})
    db.get(ClientSite, client.main_site).name = "Head office"
    db.commit()
    duplicate = db.get(Client, old["client_id"])
    [theirs] = db.scalars(select(ClientSite.id).where(ClientSite.client_id == duplicate.id)).all()
    if before:
        before(theirs)
    _ok(_move(mover, duplicate, client, [(theirs, client.main_site)]))
    [new] = _waiting(manager)
    return old, new


@pytest.mark.parametrize("how", ("accept", "refuse"))
@pytest.mark.parametrize("row", (_free, _grace))
def test_an_imported_row_at_a_joined_site_is_asked_again_and_answered(db, app, hrflow, officer, manager,  # noqa: F811
                                                                      pacs, client, row, how):  # noqa: F811
    old, new = _joined(db, app, hrflow, officer, manager, client, row())
    assert new["id"] != old["id"] and new["client_id"] == client.id and not new["out_of_date"]
    assert [line["site_name"] for line in new["lines"]] == ["Head office"]  # where it counts now
    assert _send(manager, old, how).status_code == 409
    answer = _send(manager, new, how)
    assert answer.status_code == 200, answer.text
    db.expire_all()
    rows = db.scalars(select(Entitlement)).all()
    kept = {"active"} if row is _grace else set()  # a term that is over stays as history when its grace is refused
    assert {c.status for c in rows} == ({"active"} if how == "accept" else {"cancelled"} | kept)
    if how == "accept":  # the cover stays on its own line, and counts at the site that was joined into
        [line_at] = db.scalars(select(ClientProduct.id).where(ClientProduct.site_id == client.main_site)).all()
        assert line_at not in {c.client_product_id for c in rows}
        assert cover.check_cover(db, line_at, DAY, "problem").result == "covered"


def test_a_joined_row_whose_line_was_removed_since_can_only_be_refused(db, app, hrflow, officer,  # noqa: F811
                                                                       manager, pacs, client):  # noqa: F811
    _old, new = _joined(db, app, hrflow, officer, manager, client, _free())
    line = db.scalars(select(ClientProduct).where(ClientProduct.site_id == client.main_site)).one()
    line.archived_at = dt.datetime.now(dt.timezone.utc)  # behind the guard's back
    db.commit()
    [listed] = _waiting(manager)
    assert listed["id"] == new["id"] and listed["out_of_date"]
    refused = _send(manager, listed, "accept")
    assert (refused.status_code, refused.json()["detail"]) == (422, "request is out of date")
    assert _send(manager, listed, "refuse").status_code == 200


def _removed(db, site_id) -> None:  # noqa: F811
    """The product line of a site is removed, behind the guard's back."""
    line = db.scalars(select(ClientProduct).where(ClientProduct.site_id == site_id,
                                                  ClientProduct.archived_at.is_(None))).one()
    line.archived_at = dt.datetime.now(dt.timezone.utc)
    db.commit()


def _right_line(db, client, pacs) -> ClientProduct:  # noqa: F811
    line = ClientProduct(id=str(uuid.uuid4()), client_id=client.id, site_id=client.main_site, product_id=pacs)
    db.add(line)
    db.commit()
    return line


@pytest.mark.parametrize("has_line", (False, True))
def test_a_line_removed_before_the_join_stays_removed(db, app, hrflow, officer, manager, pacs, client,  # noqa: F811
                                                      has_line):
    if has_line:
        _right_line(db, client, pacs)  # the right site has the product in use all along
    _old, new = _joined(db, app, hrflow, officer, manager, client, _free(), before=lambda site: _removed(db, site))
    assert new["out_of_date"]
    assert _send(manager, new, "accept").status_code == 422
    assert _send(manager, new, "refuse").status_code == 200


@pytest.mark.parametrize("removed", (False, True))
def test_two_joins_need_a_line_at_every_step(db, app, hrflow, officer, manager, pacs, client, removed):  # noqa: F811
    _joined(db, app, hrflow, officer, manager, client, _free())
    third = Client(id=str(uuid.uuid4()), name="Third Clinic")
    site = ClientSite(id=str(uuid.uuid4()), client_id=third.id, name="Only site")
    db.add(third)
    db.flush()
    db.add(site)
    db.commit()
    if removed:  # from the site in the middle, before it is joined on
        _removed(db, client.main_site)
    mover = _signed_in(app, hrflow, MOVER | {"public_id": "5f0c1d2e-0000-4000-8000-00000000c13e"})
    _ok(_move(mover, client, third, [(client.main_site, site.id)]))
    [listed] = _waiting(manager)
    assert listed["out_of_date"] is removed
    assert _send(manager, listed, "accept").status_code == (422 if removed else 200)


def _renewal(db, line, start) -> Entitlement:  # noqa: F811
    cover_ = Entitlement(client_product_id=line.id, site_id=line.site_id, product_id=line.product_id,
                         guard_site_id=line.site_id, kind="cloud", start_date=start, status="active",
                         covered_from=start, created_by="u-1001")
    db.add(cover_)
    db.commit()
    return cover_


def _the_grace(db) -> Entitlement:  # noqa: F811
    db.expire_all()
    return db.scalars(select(Entitlement).where(Entitlement.kind == "grace")).one()


@pytest.fixture()
def joined_on(monkeypatch):
    """A move joins sites on this day, whatever the clock says."""
    monkeypatch.setattr(moving, "today_in", lambda _zone: dt.date(2026, 12, 29))


def test_a_join_keeps_the_shorter_grace_it_lists(db, app, hrflow, officer, manager, pacs, client,  # noqa: F811
                                                 joined_on):
    renewal = _renewal(db, _right_line(db, client, pacs), dt.date(2026, 12, 29))
    _old, new = _joined(db, app, hrflow, officer, manager, client, _grace())
    assert [line["end_date"] for line in new["lines"]] == ["2026-12-28"] and not new["out_of_date"]
    assert _the_grace(db).capped_on == dt.date(2026, 12, 28)
    renewal.status, renewal.cancel_kind = "cancelled", "refused"
    db.commit()
    [listed] = _waiting(manager)
    assert [line["end_date"] for line in listed["lines"]] == ["2026-12-28"]  # grace never comes back
    assert _send(manager, listed, "accept").status_code == 200
    assert _the_grace(db).capped_on == dt.date(2026, 12, 28)


@pytest.mark.parametrize("how", ("accept", "refuse"))
def test_an_answer_on_another_last_day_of_grace_is_not_taken(db, officer, manager, pacs, how):  # noqa: F811
    _import(officer, _grace())
    [request] = _waiting(manager)
    line = db.scalars(select(ClientProduct)).one()
    _renewal(db, line, dt.date(2026, 12, 29))  # nothing told the request
    answer = _send(manager, request, how)
    assert answer.status_code == 409, answer.text
    assert _the_grace(db).status == "pending_approval"
    [listed] = _waiting(manager)
    assert _send(manager, listed, how).status_code == 200


@pytest.mark.parametrize("start,end,last", (
    (dt.date(2026, 1, 1), None, dt.date(2026, 12, 28)),  # running all along: replaces only from the day of joining
    (dt.date(2026, 1, 1), dt.date(2026, 12, 20), None),  # over before the sites were one
    (dt.date(2026, 12, 12), None, dt.date(2026, 12, 28)),
))
def test_cover_of_the_other_site_takes_no_day_of_grace_before_the_join(db, app, hrflow, officer,  # noqa: F811
                                                                       manager, pacs, client,  # noqa: F811
                                                                       joined_on, start, end, last):
    renewal = _renewal(db, _right_line(db, client, pacs), start)
    renewal.end_date = end
    db.commit()
    _import(officer, _grace())
    [request] = _waiting(manager)
    assert _send(manager, request, "accept").status_code == 200  # given while the sites were two
    duplicate = db.get(Client, request["client_id"])
    [theirs] = db.scalars(select(ClientSite.id).where(ClientSite.client_id == duplicate.id)).all()
    db.get(ClientSite, client.main_site).name = "Head office"
    db.commit()
    mover = _signed_in(app, hrflow, MOVER | {"public_id": "5f0c1d2e-0000-4000-8000-00000000c13d"})
    _ok(_move(mover, duplicate, client, [(theirs, client.main_site)]))
    assert _the_grace(db).capped_on == last
    starting.cap_graces(db, [_the_grace(db).client_product_id])  # any later look gives the same
    db.commit()
    assert _the_grace(db).capped_on == last


def test_the_dashboard_lists_what_waits_to_who_may_answer_it(db, app, hrflow, manager, client, asked,  # noqa: F811
                                                             products):  # noqa: F811
    line = ClientProduct(id=str(uuid.uuid4()), client_id=client.id, site_id=client.main_site,
                         product_id=products("Example subscription"))
    db.add(line)
    db.flush()
    db.add(Entitlement(client_product_id=line.id, site_id=line.site_id, product_id=line.product_id,
                       guard_site_id=line.site_id, kind="cloud", start_date=dt.date(2027, 1, 1), status="to_confirm",
                       created_by="u-1001"))
    db.commit()

    def items(browser) -> list[tuple]:
        answer = browser.get("/api/dashboard")
        assert answer.status_code == 200, answer.text
        return sorted((i["kind"], i["client_name"], i["number"] is None) for i in answer.json()["attention"]
                      if i["kind"] in ("import_asked", "cloud_to_confirm"))

    assert items(manager) == [("cloud_to_confirm", client.name, True), ("import_asked", "Free Hospital", True),
                              ("import_asked", "Grace Hospital", False)]
    [cloud] = [i for i in manager.get("/api/dashboard").json()["attention"] if i["kind"] == "cloud_to_confirm"]
    assert cloud["days"] == 0 and cloud["on"] > str(dt.date.today())  # added now: the next working day
    without = [right for right in ANSWERER["permissions"] if right != "contracts.client.read"]
    other = ANSWERER | {"public_id": "5f0c1d2e-0000-4000-8000-00000000c13c", "permissions": without}
    assert items(_signed_in(app, hrflow, other)) == []
