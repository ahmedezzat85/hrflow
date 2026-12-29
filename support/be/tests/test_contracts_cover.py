"""CON-3a: is it covered, starting waiting cover, and cover ending soon. Made-up data only."""
import datetime as dt
import threading
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.orm.exc import StaleDataError

from platform_kit import context

from app.clients.models import ClientProduct, ClientSite, ProductSetting
from app.contracts import api as contracts
from app.contracts import cover as rules
from app.contracts import events
from app.contracts.models import Agreement, AgreementLine, CoverageDecision, Entitlement, Event
from app.service import audit
from app.service.session import make_session_factory
from tests.test_clients_editing import editor  # noqa: F401  (fixture)
from tests.test_clients_products import client, products, seller  # noqa: F401
from tests.test_clients_search import app, db, hrflow, owner, sign_in  # noqa: F401
from tests.test_contracts_tables import (TODAY, WHY, _agreement, _booked, _cover, _new, line,  # noqa: F401
                                         pinned_today)

DAY = dt.timedelta(days=1)
START, END = TODAY - 100 * DAY, TODAY + 265 * DAY


def _product_line(db, client, product_id, site_id=None, **kw) -> ClientProduct:  # noqa: F811
    site_id = site_id or client.main_site
    return _new(db, ClientProduct(client_id=client.id, site_id=site_id, product_id=product_id, **kw))


def _contract(db, line, *, start=START, end=END, status="agreed", **kw) -> Agreement:  # noqa: F811
    return _agreement(db, line, status=status, billed_to_id=line.client_id, start_date=start, end_date=end,
                      total=Decimal("1000"), **kw)


def _annual(db, line, agreement=None, *, start=START, end=END, status="waiting", **kw) -> Entitlement:  # noqa: F811
    agreement = agreement or _contract(db, line, start=start, end=end)
    booked = _booked(db, line, agreement)
    if status == "active":
        kw.setdefault("covered_from", start)
    return _cover(db, line, "annual", start, end, status=status, agreement_line_id=booked.id, **kw)


def _active(db, line, kind="cloud", start=START, end=END, **kw) -> Entitlement:  # noqa: F811
    return _cover(db, line, kind, start, end, status="active", **{"covered_from": start} | kw)


def _ask(db, line, day=TODAY, work="problem") -> contracts.CoverAnswer:  # noqa: F811
    return contracts.check_cover(db, line.id, day, work)


def _said(db, line, day=TODAY, work="problem") -> tuple[str, str]:  # noqa: F811
    answer = _ask(db, line, day, work)
    return answer.result, answer.reason_code


def _release(db, agreement, **kw) -> contracts.Started:  # noqa: F811
    with events.decision(db, "released", WHY, agreement_id=agreement.id):
        started = contracts.start_cover(db, agreement.id, start_kind="release", **kw)
    return started


# ---- The answer ------------------------------------------------------------------------------------------------------

def test_the_owners_three_examples_and_a_client_with_three_products(db, client, products):  # noqa: F811
    supported, plain, cloud = (_product_line(db, client, products(name))
                               for name in ("Archive Example", "Viewer Example", "Cloud Example"))
    agreement = _contract(db, supported, status="active")
    _annual(db, supported, agreement, status="active")
    _active(db, cloud, "cloud", end=None)

    answers = contracts.check_cover_many(db, [supported.id, plain.id, cloud.id])
    assert [(answers[p.id].result, answers[p.id].kind) for p in (supported, plain, cloud)] == [
        ("covered", "annual"), ("not_covered", None), ("covered", "cloud")]
    assert answers[supported.id].agreement_number == agreement.number and answers[supported.id].covered_until == END
    assert answers[cloud.id].covered_until is None
    assert contracts.explain(answers[plain.id]) == "Not covered: no cover yet"
    assert contracts.explain(answers[cloud.id]) == "Covered: cloud subscription, no end date"


def test_the_first_and_the_last_day_count(db, line):  # noqa: F811
    _annual(db, line, status="active")
    assert [_said(db, line, day)[1] for day in (START - DAY, START, END, END + DAY)] == [
        "starts_later", "active", "active", "ended"]
    ended = _ask(db, line, END + DAY)
    assert ended.ended_on == END
    assert contracts.explain(ended) == f"Not covered: contract {ended.agreement_number} ended on {rules._date(END)}"


def test_cover_waits_until_release_and_counts_from_that_day(db, line):  # noqa: F811
    cover = _annual(db, line)
    assert _said(db, line) == ("not_covered", "waits_release")
    cover.status, cover.covered_from = "active", TODAY
    db.flush()
    assert _said(db, line, TODAY - DAY) == ("not_covered", "not_yet_covered")
    assert _said(db, line) == ("covered", "active")
    assert _ask(db, line, END + DAY).reason_code == "ended"


def test_cover_that_never_started_and_cover_for_later(db, line):  # noqa: F811
    _annual(db, line, start=TODAY - 400 * DAY, end=TODAY - 36 * DAY)
    assert _said(db, line) == ("not_covered", "never_started")
    later = _annual(db, line, start=TODAY + 5 * DAY)
    assert _said(db, line) == ("not_covered", "waits_release")
    later.status, later.covered_from = "active", later.start_date
    db.flush()
    answer = _ask(db, line)
    assert (answer.reason_code, answer.starts_on) == ("starts_later", TODAY + 5 * DAY)


@pytest.mark.parametrize("status,said", [("to_confirm", ("to_confirm", "to_confirm")),
                                         ("pending_approval", ("not_covered", "waits_manager"))])
def test_cover_a_manager_has_not_decided(db, line, status, said):  # noqa: F811
    _cover(db, line, "cloud", TODAY, None, status=status)
    assert _said(db, line) == said


def test_a_refused_subscription_says_when(db, line):  # noqa: F811
    cover = _cover(db, line, "cloud", TODAY, None, status="to_confirm")
    with events.decision(db, "cloud_refused", WHY, entitlement_id=cover.id):
        cover.status, cover.cancel_kind = "cancelled", "refused"
    answer = _ask(db, line)
    assert (answer.reason_code, answer.kind) == ("refused", "cloud")
    assert answer.refused_on is not None and contracts.explain(answer).startswith("Not covered: cloud subscription")


@pytest.mark.parametrize("kind", ["annual", "free_first_year", "cloud", "free", "grace"])
def test_every_cover_includes_the_same_work_and_new_installations_are_charged(db, line, kind):  # noqa: F811
    if kind == "annual":
        _annual(db, line, status="active")
    elif kind == "grace":
        source = _annual(db, line, start=START - 100 * DAY, end=TODAY - DAY, status="active")
        _active(db, line, "grace", TODAY, TODAY + 29 * DAY, grace_for_id=source.id)
    else:
        _active(db, line, kind)
    assert [_said(db, line, work=work)[0] for work in ("problem", "request", "upgrade")] == ["covered"] * 3
    assert _said(db, line, work="installation") == ("not_covered", "installation_chargeable")


def test_a_contract_can_include_new_installations(db, line):  # noqa: F811
    _annual(db, line, _contract(db, line, includes_new_installations=True), status="active")
    assert _said(db, line, work="installation") == ("covered", "active")
    with pytest.raises(ValueError):
        _ask(db, line, work="other")


def test_grace_covers_after_the_end_and_cover_for_one_ticket_does_not_count(db, line):  # noqa: F811
    source = _annual(db, line, start=START - 100 * DAY, end=TODAY - DAY, status="active")
    _active(db, line, "on_demand", TODAY - DAY, TODAY + DAY)
    assert _said(db, line) == ("not_covered", "ended")
    _active(db, line, "grace", TODAY, TODAY + 29 * DAY, grace_for_id=source.id)
    assert (_ask(db, line).kind, _ask(db, line).covered_until) == ("grace", TODAY + 29 * DAY)
    _annual(db, line, start=TODAY, status="active")
    assert _ask(db, line).kind == "annual"  # standing cover answers before grace


def test_the_free_year_is_over(db, client, products):  # noqa: F811
    installed = _product_line(db, client, products("Viewer Example"), installed_on=TODAY - 500 * DAY)
    assert _said(db, installed) == ("not_covered", "free_year_over")
    assert _said(db, installed, installed.installed_on + 100 * DAY) == ("not_covered", "no_cover")
    cloud = products("Cloud Example")
    db.get(ProductSetting, cloud).included_in_subscription = True
    assert _said(db, _product_line(db, client, cloud, installed_on=TODAY - 500 * DAY)) == ("not_covered", "no_cover")


def test_today_is_the_sites_today(db, client, line, products, monkeypatch):  # noqa: F811
    far = _new(db, ClientSite(client_id=client.id, name="Far site", time_zone="Pacific/Auckland"))
    there = _product_line(db, client, line.product_id, far.id)
    day = dt.date(2027, 3, 1)
    for each in (line, there):
        _cover(db, each, "cloud", day, day, status="active", covered_from=day)
    monkeypatch.setattr(rules, "today_in", lambda zone, at=None: day if zone == "Africa/Cairo" else day + DAY)
    answers = contracts.check_cover_many(db, [line.id, there.id])
    assert [answers[p.id].result for p in (line, there)] == ["covered", "not_covered"]


def test_a_joined_site_and_an_archived_line_keep_their_history(db, client, line):  # noqa: F811
    old = _new(db, ClientSite(client_id=client.id, name="Old name"))
    earlier = _product_line(db, client, line.product_id, old.id)
    _active(db, earlier, "cloud", START, TODAY - DAY)
    old.archived_at, old.merged_into_id, old.merged_from = func.now(), line.site_id, TODAY - 10 * DAY
    earlier.archived_at = func.now()
    db.flush()
    for asked in (line, earlier):
        assert _said(db, asked, TODAY - 5 * DAY) == ("covered", "active")
        assert _said(db, asked) == ("not_covered", "ended")


def test_an_unknown_line_and_a_fixed_number_of_queries(db, client, products, app_engine):  # noqa: F811
    with pytest.raises(contracts.UnknownLine):
        contracts.check_cover(db, "no-such-line", TODAY, "problem")
    lines = [_product_line(db, client, products(f"Example {n}")) for n in range(12)]
    for each in lines:
        _active(db, each)
    db.commit()
    counted = []
    count = lambda *_: counted.append(1)  # noqa: E731
    event.listen(app_engine, "before_cursor_execute", count)
    try:
        contracts.check_cover_many(db, [lines[0].id])
        one, counted[:] = len(counted), []
        contracts.check_cover_many(db, [each.id for each in lines])
        assert len(counted) == one <= 8
    finally:
        event.remove(app_engine, "before_cursor_execute", count)


def test_only_a_decision_is_kept(db, line):  # noqa: F811
    cover = _active(db, line)
    _ask(db, line)
    assert db.scalar(select(func.count()).select_from(CoverageDecision)) == 0
    made = contracts.decide_cover(db, line.id, TODAY, "upgrade", decided_rule="ticket")
    db.commit()
    kept = db.get(CoverageDecision, made.id)
    assert (kept.result, kept.reason_code, kept.entitlement_id, kept.covered_until, kept.site_id, kept.work_kind,
            kept.decided_rule, kept.decided_by) == (
        "covered", "active", cover.id, END, line.site_id, "upgrade", "ticket", None)
    for who in ({}, {"decided_by": "u-1001", "decided_rule": "ticket"}):
        with pytest.raises(ValueError):
            contracts.decide_cover(db, line.id, TODAY, "problem", **who)


# ---- Starting --------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("start,expected", [(TODAY - 100 * DAY, TODAY), (TODAY + 10 * DAY, TODAY + 10 * DAY)])
def test_release_covers_from_today_or_the_later_start_and_dates_stay(db, line, start, expected):  # noqa: F811
    cover = _annual(db, line, start=start)
    agreement = db.scalar(select(Agreement))
    version = agreement.version
    db.commit()
    assert _release(db, agreement, seen_version=version).started == (cover.id,)
    db.commit()
    assert (cover.status, cover.covered_from, cover.start_kind, cover.released_early, cover.start_date,
            cover.end_date) == ("active", expected, "release", True, start, END)
    assert (agreement.status, agreement.version) == ("active", version + 1)
    assert _release(db, agreement) == contracts.Started((), ())  # asked twice
    assert agreement.version == version + 1


def test_payment_and_paid_outside_cover_from_the_day_given(db, line):  # noqa: F811
    cover = _annual(db, line)
    agreement = db.scalar(select(Agreement))
    contracts.start_cover(db, agreement.id, start_kind="paid_outside", day=TODAY - 20 * DAY)
    assert (cover.covered_from, cover.released_early) == (TODAY - 20 * DAY, False)


def test_a_release_without_a_reason_is_refused(db, line):  # noqa: F811
    _annual(db, line)
    agreement = db.scalar(select(Agreement))
    db.commit()
    with pytest.raises(audit.AuditError):
        contracts.start_cover(db, agreement.id, start_kind="release")


def test_only_the_given_lines_start_and_expired_cover_never_does(db, client, line, products):  # noqa: F811
    other = _product_line(db, client, products("Viewer Example"))
    third = _product_line(db, client, products("Cloud Example"))
    agreement = _contract(db, line)
    first = _annual(db, line, agreement)
    second = _annual(db, other, agreement)
    over = _annual(db, third, agreement, start=TODAY - 400 * DAY, end=TODAY - 35 * DAY)
    chosen = [second.agreement_line_id, over.agreement_line_id]
    assert _release(db, agreement, line_ids=chosen) == contracts.Started((second.id,), (over.id,))
    assert (first.status, over.status, over.covered_from) == ("waiting", "waiting", None)


def test_a_renewal_cuts_grace_short_and_it_does_not_come_back(db, line):  # noqa: F811
    source = _annual(db, line, start=START - 100 * DAY, end=TODAY - 10 * DAY, status="active")
    grace = _active(db, line, "grace", TODAY - 9 * DAY, TODAY + 20 * DAY, grace_for_id=source.id)
    renewal = _annual(db, line, start=TODAY - 9 * DAY)
    agreement = db.get(Agreement, db.get(AgreementLine, renewal.agreement_line_id).agreement_id)
    _release(db, agreement)
    assert (grace.capped_on, grace.end_date) == (TODAY - DAY, TODAY + 20 * DAY)
    assert _ask(db, line).kind == "annual" and _ask(db, line, TODAY - 5 * DAY).kind == "grace"
    renewal.end_date = TODAY  # ended early afterwards
    db.flush()
    assert _said(db, line, TODAY + DAY) == ("not_covered", "ended")


@pytest.mark.parametrize("status", ["proposed", "lost", "cancelled"])
def test_only_an_agreed_or_active_contract_starts(db, line, status):  # noqa: F811
    closed = {} if status == "proposed" else {"closed_at": func.now(), "closed_by": "u-1001", "closed_reason": WHY}
    agreement = _agreement(db, line, status=status, **closed)
    with pytest.raises(contracts.CannotStart):
        contracts.start_cover(db, agreement.id, start_kind="payment")


def test_an_older_version_is_refused(db, line):  # noqa: F811
    _annual(db, line)
    agreement = db.scalar(select(Agreement))
    with pytest.raises(StaleDataError):
        contracts.start_cover(db, agreement.id, start_kind="payment", seen_version=agreement.version + 1)


def test_two_starting_at_once_start_it_once(db, line, app_engine):  # noqa: F811
    _annual(db, line)
    agreement_id = db.scalar(select(Agreement.id))
    db.commit()
    factory, first_holds, results = make_session_factory(app_engine), threading.Event(), []

    def start(wait: bool):
        token = context.set_actor(context.Actor(kind="person", person_id="u-1001"))
        try:
            with factory() as session:
                if wait:
                    first_holds.wait(10)
                results.append(contracts.start_cover(session, agreement_id, start_kind="payment"))
                if not wait:
                    first_holds.set()
                    second.join(0.5)  # it has to wait for this commit
                    assert second.is_alive()
                session.commit()
        finally:
            context.reset_actor(token)

    second = threading.Thread(target=start, args=(True,))
    second.start()
    start(False)
    second.join(10)
    assert sorted(len(r.started) for r in results) == [0, 1]


def test_a_session_that_loaded_cover_before_answers_from_what_is_saved_now(db, line, app_engine):  # noqa: F811
    source = _annual(db, line, start=START - 100 * DAY, end=TODAY - 10 * DAY, status="active")
    grace = _active(db, line, "grace", TODAY - 9 * DAY, TODAY + 20 * DAY, grace_for_id=source.id)
    renewal = _annual(db, line, start=TODAY - 9 * DAY)
    agreement_id = db.get(AgreementLine, renewal.agreement_line_id).agreement_id
    db.commit()
    with make_session_factory(app_engine)() as first:
        held = first.scalars(select(Entitlement)).all()  # kept by the session after its commit
        first.commit()
        assert contracts.check_cover(first, line.id, TODAY, "problem").entitlement_id == grace.id
        _release(db, db.get(Agreement, agreement_id))
        db.commit()
        answer = contracts.check_cover(first, line.id, TODAY, "problem")
        assert (answer.reason_code, answer.entitlement_id) == ("active", renewal.id)
        assert contracts.decide_cover(first, line.id, TODAY, "problem", decided_rule="ticket").entitlement_id == renewal.id
        assert len(held) == 3


def test_starting_reads_locked_rows_fresh_and_keeps_what_the_caller_changed(db, line, app_engine):  # noqa: F811
    source = _annual(db, line, start=START - 100 * DAY, end=TODAY - 10 * DAY, status="active")
    grace = _active(db, line, "grace", TODAY - 9 * DAY, TODAY + 20 * DAY, grace_for_id=source.id)
    renewal = _annual(db, line, start=TODAY - 9 * DAY)
    agreement_id = db.get(AgreementLine, renewal.agreement_line_id).agreement_id
    db.commit()
    with make_session_factory(app_engine)() as first:
        old = first.get(Entitlement, grace.id)
        first.commit()
        grace.capped_on = TODAY - 5 * DAY  # another session cuts it first
        db.commit()
        token = context.set_actor(context.Actor(kind="person", person_id="u-1001"))
        try:
            mine = first.get(Agreement, agreement_id)
            mine.external_ref = "EXAMPLE-REF"  # not flushed by the caller
            contracts.start_cover(first, agreement_id, start_kind="payment", day=TODAY - 2 * DAY)
            first.commit()
        finally:
            context.reset_actor(token)
        assert (old.capped_on, mine.external_ref) == (TODAY - 5 * DAY, "EXAMPLE-REF")  # never raised again
    db.expire_all()
    assert db.get(Entitlement, grace.id).capped_on == TODAY - 5 * DAY


def test_a_release_takes_no_day_and_a_payment_is_judged_on_its_day(db, line):  # noqa: F811
    cover = _annual(db, line, end=TODAY - DAY)
    agreement = db.scalar(select(Agreement))
    db.commit()
    with pytest.raises(ValueError):
        _release(db, agreement, day=TODAY - 3 * DAY)
    assert _release(db, agreement) == contracts.Started((), (cover.id,))
    paid = contracts.start_cover(db, agreement.id, start_kind="payment", day=TODAY - 3 * DAY)
    assert (paid.started, cover.covered_from) == ((cover.id,), TODAY - 3 * DAY)


def test_work_for_one_ticket_cuts_no_grace(db, line):  # noqa: F811
    source = _annual(db, line, start=START - 100 * DAY, end=TODAY - 10 * DAY, status="active")
    grace = _active(db, line, "grace", TODAY - 9 * DAY, TODAY + 20 * DAY, grace_for_id=source.id)
    agreement = _contract(db, line, start=TODAY, end=TODAY + DAY)
    booked = _booked(db, line, agreement)
    ticket = _cover(db, line, "on_demand", TODAY, TODAY + DAY, status="waiting", agreement_line_id=booked.id)
    assert _release(db, agreement).started == (ticket.id,)
    assert grace.capped_on is None and _ask(db, line).kind == "grace"


def test_starting_reads_as_often_for_many_lines_as_for_one(db, client, products, app_engine):  # noqa: F811
    agreements = []
    for size in (1, 6):
        lines = [_product_line(db, client, products(f"Example {size}-{n}")) for n in range(size)]
        agreement = _contract(db, lines[0])
        for each in lines:
            _annual(db, each, agreement)
        agreements.append(agreement.id)
    db.commit()
    counted = []

    def count(conn, cursor, statement, *_):
        if statement.lstrip().upper().startswith(("SELECT", "WITH")):
            counted.append(1)

    event.listen(app_engine, "before_cursor_execute", count)
    try:
        reads = []
        for agreement_id in agreements:
            counted.clear()
            contracts.start_cover(db, agreement_id, start_kind="payment")
            reads.append(len(counted))
            db.commit()
        assert reads[0] == reads[1]
    finally:
        event.remove(app_engine, "before_cursor_execute", count)


def test_the_refusal_day_is_that_of_the_sites_time_zone(db, client, line):  # noqa: F811
    days = []
    for zone in ("Pacific/Kiritimati", "Pacific/Pago_Pago"):  # their dates always differ
        site = _new(db, ClientSite(client_id=client.id, name=zone, time_zone=zone))
        there = _product_line(db, client, line.product_id, site.id)
        cover = _cover(db, there, "cloud", TODAY, None, status="to_confirm")
        with events.decision(db, "cloud_refused", WHY, entitlement_id=cover.id):
            cover.status, cover.cancel_kind = "cancelled", "refused"
        at = db.scalar(select(Event.at).where(Event.entitlement_id == cover.id))
        answer = _ask(db, there, TODAY + 5 * DAY)
        assert answer.refused_on == at.astimezone(ZoneInfo(zone)).date()
        days.append(answer.refused_on)
    assert days[0] > days[1]


# ---- Ending soon -----------------------------------------------------------------------------------------------------

def test_ending_soon_takes_day_60_and_not_day_61(db, client, products):  # noqa: F811
    ends = {left: _active(db, _product_line(db, client, products(f"Example {left}")), end=TODAY + left * DAY)
            for left in (60, 61, 0, -1)}
    found = contracts.ending_soon(db, 60, today=TODAY)
    assert [(e.entitlement_id, e.days_left) for e in found] == [(ends[0].id, 0), (ends[60].id, 60)]
    assert [e.days_left for e in contracts.ending_soon(db, 60, include_ended=True, today=TODAY)] == [-1, 0, 60]
    assert [e.days_left for e in contracts.ending_soon(db, 30)] == [0]


def test_ending_soon_marks_what_is_followed(db, client, line, products):  # noqa: F811
    renewed = _annual(db, line, end=TODAY + 10 * DAY, status="active")
    booked = _booked(db, line, _contract(db, line, start=TODAY + 11 * DAY), renews_entitlement_id=renewed.id)
    stopped = _active(db, _product_line(db, client, products("Viewer Example")), end=TODAY + 20 * DAY)
    stopped.not_renewing_at, stopped.not_renewing_by, stopped.not_renewing_reason = func.now(), "u-1001", WHY
    other = _product_line(db, client, products("Cloud Example"))
    _active(db, other, "free_first_year", end=TODAY + 30 * DAY)
    _cover(db, other, "cloud", TODAY + 31 * DAY, None)
    assert booked.state == "live"
    assert [(e.followed, e.not_renewing) for e in contracts.ending_soon(db, today=TODAY)] == [
        (True, False), (False, True), (True, False)]
