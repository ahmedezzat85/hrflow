"""Saving the spreadsheet (CON-9b): everything that is missing, in one transaction, or nothing.

One import runs at a time. The rows are checked again under the clients' locks, and saved only if that gives what the
person was shown. No invoice, payment or ledger entry is ever made: the receipts keep what the spreadsheet said.

A row whose client, contract or cover is saved already is skipped. A row paid after its period ended gets its contract
line and receipt, and no cover.
"""
import datetime as dt
import hashlib
import json
import uuid
from collections import defaultdict
from contextlib import nullcontext
from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from platform_kit import context
from platform_kit.names import clean_name

from app.clients import api as clients
from app.contracts import deals, events, numbering
from app.contracts.cover import today_in
from app.contracts.free_year import free_year_end
from app.contracts.import_preview import Preview, PreviewRow, payload_hash, preview, reference_key, seen_token, typed_names
from app.contracts.import_rows import CONTRACT, ImportRow
from app.contracts.releasing import release_facts
from app.contracts.models import (Agreement, AgreementLine, Entitlement, Event, ImportBatch, ImportRow as Receipt,
                                  ManagerRequest, ManagerRequestTarget)
from app.contracts.starting import Started, cap_graces, start_cover

_ONE_AT_A_TIME = 0x494D504F5254  # the key of the database lock that imports share
SKIPPED = ("already_here", "changed")
SETTLED = {"hrflow_invoice": "hrflow_unmatched", "paid_outside": "outside", "part_paid": "outside"}
WITHOUT_CONTRACT = ("cloud", "free", "free_first_year")


class OutOfDate(Exception):
    """Checking again gives something else than the person was shown."""


class HasErrors(Exception):
    """A row has a problem, or a name still needs a choice."""


class MayNotEditClients(Exception):
    """The file adds to or fills in the client records, and the person may not."""


@dataclass
class _Row:
    found: PreviewRow
    client_id: str = ""
    site_id: str = ""
    line_id: str = ""  # the client's product line
    agreement_line_id: str | None = None
    cover: Entitlement | None = None
    source: Entitlement | None = None  # the expired cover of a grace row

    @property
    def row(self) -> ImportRow:
        return self.found.row

    @property
    def waits(self) -> bool:
        return self.found.status == "waits_for_manager"


def run(db: Session, batch_id: str, sha: str, read: Callable[[], list[ImportRow]], choices: dict[str, str], seen: str,
        *, can_release: bool, can_edit_clients: bool,
        can_read_clients: bool) -> dict:
    """Saves the file as batch `batch_id`, made by the browser, and returns the result (a `Result` as a dict). A second
    press of the same request gets the first answer again. `read` gives the rows afresh each time, because checking
    writes its findings on them. The caller commits."""
    db.execute(select(func.pg_advisory_xact_lock(_ONE_AT_A_TIME)))
    person = context.current_actor().person_id
    asked = hashlib.sha256(json.dumps([sha, sorted(choices.items()), seen]).encode()).hexdigest()
    if saved := db.get(ImportBatch, batch_id):
        first = db.scalar(select(Event.detail).where(Event.kind == "imported", Event.actor_id == person,
                                                     Event.detail["batch"].astext == batch_id))
        if saved.imported_by != person or not first or first["request"] != asked:
            raise OutOfDate
        return first["result"] if can_read_clients else _without_saved_names(db, batch_id, read(), first["result"])
    found = preview(db, read(), choices, can_release=can_release)
    named = {i for f in found.rows for i in (f.client_id, f.payer_id, f.distributor_id) if i}
    for client_id in sorted(named):
        try:
            clients.lock_client(db, client_id)
        except (clients.UnknownClient, clients.RecordChanged):
            raise OutOfDate from None
    db.expire_all()
    found = preview(db, read(), choices, can_release=can_release)
    if seen_token(found, sha, choices) != seen:
        raise OutOfDate
    if any(f.status == "error" for f in found.rows) or any(c.chosen is None for c in found.choices):
        raise HasErrors
    result = asdict(_save(db, batch_id, sha, found, can_edit_clients, can_read_clients))
    # The request and its answer, kept as they were: what is saved may change afterwards.
    events.record(db, "imported", detail={"batch": batch_id, "request": asked, "result": result})
    db.flush()
    # The clock may pass midnight at a site while the rows are saved: what was checked for that day is then not true.
    # Looked at only here, after the last write, those of the manager decisions included.
    if any(today_in(str(f.time_zone)) != f.today for f in found.rows):
        raise OutOfDate  # the caller commits nothing
    return result


def _without_saved_names(db: Session, batch_id: str, rows: list[ImportRow], result: dict) -> dict:
    """A first answer given again to who may not see clients (any more): each client goes by the name in the file, also
    where the answer was kept with the saved one."""
    names = set(result["not_covered_clients"])
    in_file = {row.number: row.client for row in rows}
    if names <= set(in_file.values()):
        return result
    saved = db.execute(select(Receipt.row_number, Receipt.client_product_id)
                       .where(Receipt.batch_id == batch_id, Receipt.result == "created")).all()
    owners = clients.line_clients(db, {line for _, line in saved})
    current = clients.client_names(db, set(owners.values()))
    shown = names & set(in_file.values())
    for name in names - shown:
        theirs = {in_file[number] for number, line in saved if current[owners[line]] == name}
        # None: renamed since. Then every client the import saved for is named, rather than any saved name.
        shown |= theirs or {in_file[number] for number, _ in saved}
    return result | {"not_covered_clients": sorted(shown)}


def _save(db: Session, batch_id: str, sha: str, found: Preview, can_edit_clients: bool,
          can_read_clients: bool) -> "Result":
    person = context.current_actor().person_id
    statuses = [f.status for f in found.rows]
    skipped, waiting = sum(s in SKIPPED for s in statuses), statuses.count("waits_for_manager")
    db.add(ImportBatch(id=batch_id, file_sha256=sha, imported_by=person, rows_total=len(statuses),
                       rows_created=len(statuses) - skipped - waiting, rows_skipped=skipped, rows_waiting=waiting))
    db.flush()
    rows = [_Row(f) for f in found.rows if f.status not in SKIPPED]
    if _save_records(db, rows) and not can_edit_clients:
        raise MayNotEditClients  # nothing is committed
    contracts = _save_contracts(db, batch_id, rows)
    agreement_of = {i.agreement_line_id: agreement_id for agreement_id, items in contracts.items() for i in items}
    _save_cover(db, batch_id, rows, contracts, agreement_of)
    _start(db, rows, agreement_of)
    cap_graces(db, {i.line_id for i in rows if i.source or (i.cover and i.row.situation in WITHOUT_CONTRACT)})
    _ask_managers(db, rows, agreement_of)
    _history(db, rows, contracts)
    for item in rows:
        _receipt(db, batch_id, item)
    for f in found.rows:
        if f.status in SKIPPED:
            db.add(Receipt(batch_id=batch_id, row_number=f.row.number, situation=f.row.situation, result=f.status,
                           ref_clean=reference_key(f.row), start_date=f.row.start_date,
                           source_client=clean_name(f.row.client)[:255], source_site=clean_name(f.row.site)[:255],
                           payload_hash=payload_hash(f)))
    db.flush()
    return _result(db, batch_id, rows, statuses, can_read_clients)


def _save_records(db: Session, rows: list[_Row]) -> bool:
    """The missing clients, their sites and the products used there. True if anything was added or filled in."""
    typed = typed_names([item.found for item in rows])
    ids: dict[str, str] = {}
    client_names = set()
    for item in rows:
        row, f = item.row, item.found
        client_names.add(clean_name(row.client))
        for name, known in ((row.client, f.client_id), (row.bought_through, f.distributor_id),
                            (row.billed_to, None), (row.payer, f.payer_id)):
            if known and (key := clean_name(name)):
                ids[key] = known
    new = [key for key in typed if key not in ids]
    changed = bool(new)
    for key in new:
        ids[key] = clients.import_client(db, typed[key], distributor=key not in client_names)
    for key in set(new) - client_names:
        clients.import_site(db, ids[key])  # a client always has a site
    sites: dict[tuple[str, str], str] = {}
    for item in rows:
        row, f = item.row, item.found
        item.client_id = f.client_id = ids[clean_name(row.client)]
        f.payer_id = ids[clean_name(row.payer)]
        f.distributor_id = ids[clean_name(row.bought_through)] if row.bought_through else None
        key = (item.client_id, clean_name(row.site))
        if key not in sites:
            sites[key] = f.site_id or clients.import_site(db, item.client_id, row.site)
            changed |= not f.site_id
        item.site_id = sites[key]
    saved = clients.lines_at(db, {item.site_id for item in rows})
    lines = {key: line.id for key, line in saved.items()}
    for item in rows:
        row, f = item.row, item.found
        key = (item.site_id, f.product_id)
        item.line_id, touched = clients.import_product(
            db, item.client_id, item.site_id, f.product_id, line_id=lines.get(key), distributor_id=f.distributor_id,
            installed_on=row.start_date if row.situation == "free_first_year" else None)
        lines[key] = item.line_id
        changed |= touched
    return changed


def _save_contracts(db: Session, batch_id: str, rows: list[_Row]) -> dict[str, list[_Row]]:
    """One contract for the rows of a client that share a reference, with a line for each. An imported contract that is
    saved already gets the missing lines. Without every amount, and for an invoice in HRFlow, there is no total yet."""
    grouped: dict[tuple, list[_Row]] = defaultdict(list)
    for item in rows:
        if item.row.situation in CONTRACT:
            grouped[(item.client_id, reference_key(item.row))].append(item)
    contracts: dict[str, list[_Row]] = {}
    now = dt.datetime.now(dt.timezone.utc)
    person = context.current_actor().person_id
    for (client_id, _), items in grouped.items():
        first = items[0]
        unpriced = any(i.row.situation == "hrflow_invoice" or i.row.amount is None for i in items)
        amounts = sum((i.row.amount or Decimal(0) for i in items), Decimal(0))
        start, end = min(i.row.start_date for i in items), max(i.row.end_date for i in items)
        if first.found.agreement_id:
            agreement = db.scalar(select(Agreement).where(Agreement.id == first.found.agreement_id).with_for_update()
                                  .execution_options(populate_existing=True))
            agreement.start_date, agreement.end_date = min(agreement.start_date, start), max(agreement.end_date, end)
            if unpriced or agreement.pricing == "from_invoice":
                agreement.pricing, agreement.total = "from_invoice", None
                agreement.import_batch_id = agreement.import_batch_id or batch_id
            else:
                agreement.total += amounts
            agreement.updated_at = now
        else:
            agreement = Agreement(
                id=str(uuid.uuid4()), number=numbering.next_number(db), client_id=client_id,
                billed_to_id=first.found.payer_id, currency=next((i.row.currency for i in items if i.row.currency),
                                                                 None),
                pricing="from_invoice" if unpriced else "per_line", total=None if unpriced else amounts,
                start_date=start, end_date=end, status="agreed", external_ref=first.row.contract_reference,
                import_batch_id=batch_id, created_by=person)
            db.add(agreement)
        db.flush()
        for item in items:
            line = AgreementLine(id=str(uuid.uuid4()), agreement_id=agreement.id, client_product_id=item.line_id,
                                 amount=item.row.amount, start_date=item.row.start_date, end_date=item.row.end_date,
                                 created_by=person)
            db.add(line)
            item.agreement_line_id = line.id
        db.flush()
        contracts[agreement.id] = items
    return contracts


def _save_cover(db: Session, batch_id: str, rows: list[_Row], contracts: dict[str, list[_Row]],
                agreement_of: dict[str, str]) -> None:
    """The cover of each row as it stands before anything starts it. What waits for a manager gives no cover yet. What
    a manager's own import gives is a decision for each grant, with its reason and the exact cover."""
    lines = clients.cover_lines(db, {item.line_id for item in rows})
    person = context.current_actor().person_id
    places = clients.places(db, set(lines))  # names for the decisions, as they are now
    names = clients.client_names(db, {item.client_id for item in rows})
    numbers = dict(db.execute(select(Agreement.id, Agreement.number).where(Agreement.id.in_(contracts))).all())

    def add(item: _Row, kind: str, start: dt.date, end: dt.date | None, status: str, **more) -> Entitlement:
        guard_site_id, guard_from = deals.guard_of(lines[item.line_id], end)
        if status == "active":
            more = {"covered_from": start, "start_kind": "direct"} | more
        cover = Entitlement(**{"id": str(uuid.uuid4())} | more,
            client_product_id=item.line_id, site_id=item.site_id, product_id=item.found.product_id,
            guard_site_id=guard_site_id, guard_from=guard_from, kind=kind, start_date=start, end_date=end,
            status=status, import_batch_id=batch_id, created_by=person)
        db.add(cover)
        return cover

    def grant(item: _Row, kind: str, cover_id: str, start: dt.date, end: dt.date | None, *, named: str | None = None,
              **more):
        """`named`: the cover the decision's line is about, where it is not the one made (a grace names its source)."""
        if item.waits:
            return nullcontext()
        agreement_id, place = agreement_of.get(item.agreement_line_id), places[item.line_id]
        line = {"entitlement_id": named or cover_id, "site_id": place.site_id, "site_name": place.site_name,
                "product_id": place.product_id, "product_name": place.product_name, "end_date": end}
        if named:
            line["grace_id"] = cover_id
        return events.decision(db, kind, item.row.reason, client_id=item.client_id, agreement_id=agreement_id,
                               agreement_line_id=item.agreement_line_id, entitlement_id=cover_id,
                               detail={"start_date": start, "end_date": end, "client_name": names[item.client_id],
                                       "number": numbers.get(agreement_id), "lines": [line]} | more)

    direct = []
    for item in rows:
        row = item.row
        if row.situation == "grace":
            given = "pending_approval" if item.waits else "active"
            source_id, cover_id = str(uuid.uuid4()), str(uuid.uuid4())
            start = row.end_date + dt.timedelta(days=1)
            with grant(item, "grace_given", cover_id, start, row.grace_end_date, named=source_id,
                       until=row.grace_end_date):
                item.source = add(item, "annual", row.start_date, row.end_date, given,
                                  agreement_line_id=item.agreement_line_id, id=source_id)
                db.flush()  # the grace names its source, which must be there first
                item.cover = add(item, "grace", start, row.grace_end_date, given, id=cover_id,
                                 grace_for_id=item.source.id)
        elif row.situation in CONTRACT:
            if not row.no_cover:
                item.cover = add(item, "annual", row.start_date, row.end_date, "waiting",
                                 agreement_line_id=item.agreement_line_id)
        else:
            direct.append(item)
    db.flush()
    for agreement_id, items in contracts.items():
        if any(i.source and not i.waits for i in items):
            db.get(Agreement, agreement_id).status = "active"
    # Cover without a contract.
    for item in direct:
        row = item.row
        if row.situation == "free_first_year":
            item.cover = add(item, row.situation, row.start_date, free_year_end(row.start_date), "active")
            continue
        start = row.start_date or item.found.today  # the day the person was shown
        cover_id = str(uuid.uuid4())
        with grant(item, "cloud_set" if row.situation == "cloud" else "free_given", cover_id, start, row.end_date):
            item.cover = add(item, row.situation, start, row.end_date,
                             "pending_approval" if item.waits else "active", id=cover_id)
    db.flush()


def _start(db: Session, rows: list[_Row], agreement_of: dict[str, str]) -> None:
    """Paid outside HRFlow: covered from the day of payment. Released early by a manager: from today. Exactly the
    cover meant starts, from the day the person was shown, or nothing is saved."""
    paid: dict[tuple, list[_Row]] = defaultdict(list)
    for item in rows:
        if item.row.situation == "paid_outside" and item.cover:
            paid[(agreement_of[item.agreement_line_id], item.row.paid_date)].append(item)
    for (agreement_id, day), items in paid.items():
        started = start_cover(db, agreement_id, start_kind="paid_outside", day=day,
                              line_ids={item.agreement_line_id for item in items})
        _check_started(started, items, day)
    for item in rows:
        if item.row.release_early and not item.waits:
            agreement_id = agreement_of[item.agreement_line_id]
            detail: dict = {}
            with events.decision(db, "released", item.row.reason, detail=detail, client_id=item.client_id,
                                 agreement_id=agreement_id, agreement_line_id=item.agreement_line_id,
                                 entitlement_id=item.cover.id):
                started = start_cover(db, agreement_id, start_kind="release", line_ids={item.agreement_line_id})
                _check_started(started, [item], item.found.today)
                detail.update(release_facts(db, db.get(Agreement, agreement_id), [item.cover]))


def _check_started(started: Started, items: list[_Row], day: dt.date) -> None:
    if set(started.started) != {item.cover.id for item in items} or any(
            item.cover.covered_from != max(item.row.start_date, day) for item in items):
        raise OutOfDate


def _ask_managers(db: Session, rows: list[_Row], agreement_of: dict[str, str]) -> None:
    """One open request for a contract and kind, naming exactly the cover it is about; without a contract, one for each
    cover. A request still open on the contract is replaced by one that also names the new cover. What it named before
    keeps the version and dates that were asked about, so a later change is still seen by the manager's answer."""
    wanted: dict[tuple, list[_Row]] = defaultdict(list)
    for item in rows:
        if not item.waits:
            continue
        agreement_id = agreement_of.get(item.agreement_line_id)
        kind = "release" if item.row.release_early else item.row.situation
        wanted[(agreement_id, kind, None if agreement_id else item.cover.id)].append(item)
    person, now = context.current_actor().person_id, dt.datetime.now(dt.timezone.utc)
    for (agreement_id, kind, _), items in wanted.items():
        targets = {c.id: (c.version, c.start_date, c.end_date) for i in items for c in (i.source, i.cover) if c}
        reasons = list(dict.fromkeys(i.row.reason for i in items))
        old = agreement_id and db.scalar(select(ManagerRequest).where(
            ManagerRequest.agreement_id == agreement_id, ManagerRequest.kind == kind, ManagerRequest.status == "open")
            .with_for_update())
        if old:
            for asked in db.scalars(
                    select(ManagerRequestTarget)
                    .join(Entitlement, Entitlement.id == ManagerRequestTarget.entitlement_id)
                    .where(ManagerRequestTarget.request_id == old.id,
                           Entitlement.status.in_(("waiting", "pending_approval")))):
                targets[asked.entitlement_id] = (asked.entitlement_version, asked.proposed_start, asked.proposed_end)
            old.status, old.answered_at, old.answered_by = "closed", now, person
            old.answer_reason = "replaced by an import"
            reasons = list(dict.fromkeys([old.reason, *reasons]))
            db.flush()
        request = ManagerRequest(id=str(uuid.uuid4()), kind=kind, agreement_id=agreement_id,
                                 reason="; ".join(reasons), asked_by=person)
        db.add(request)
        db.flush()
        for cover_id, (version, start, end) in targets.items():
            db.add(ManagerRequestTarget(request_id=request.id, entitlement_id=cover_id, entitlement_version=version,
                                        proposed_start=start, proposed_end=end))
        if kind == "release":
            named = db.scalars(select(Entitlement).where(Entitlement.id.in_(targets)).order_by(Entitlement.id)).all()
            events.record(db, "release_asked", note=request.reason, client_id=items[0].client_id,
                          agreement_id=agreement_id, detail=release_facts(db, db.get(Agreement, agreement_id), named)
                          | {"request_id": request.id})
    db.flush()


def _history(db: Session, rows: list[_Row], contracts: dict[str, list[_Row]]) -> None:
    for agreement_id, items in contracts.items():
        deals.record_event(db, "imported", db.get(Agreement, agreement_id),
                           cover=[i.cover for i in items if i.cover and not i.source]
                           + [i.source for i in items if i.source])
    for item in rows:
        if item.row.situation in WITHOUT_CONTRACT:
            kind = "free_year_started" if item.row.situation == "free_first_year" else "imported"
            events.record(db, kind, client_id=item.client_id, entitlement_id=item.cover.id,
                          detail={"start_date": item.cover.start_date, "end_date": item.cover.end_date})


def _receipt(db: Session, batch_id: str, item: _Row) -> None:
    row = item.row
    paid = row.amount_paid
    if row.situation == "paid_outside" and paid is None:
        paid = row.amount
    db.add(Receipt(
        batch_id=batch_id, row_number=row.number, situation=row.situation,
        result="waiting" if item.waits else "created", client_product_id=item.line_id, site_id=item.site_id,
        product_id=item.found.product_id, ref_clean=reference_key(row), start_date=row.start_date,
        agreement_line_id=item.agreement_line_id, entitlement_id=item.cover.id if item.cover else None,
        source_client=clean_name(row.client)[:255], source_site=clean_name(row.site)[:255],
        payload_hash=payload_hash(item.found), external_ref=row.reference, currency=row.currency, amount=row.amount,
        amount_paid=paid, paid_on=row.paid_date, settlement=SETTLED.get(row.situation)))


@dataclass(frozen=True)
class Result:
    imported: int
    covered: int
    waiting_for_manager: int
    not_covered_yet: int
    not_covered_clients: list[str]
    already_here: int
    changed: int
    contracts_created: int
    without_contract: int


def _covered_today(cover: Entitlement | None, time_zone: str) -> bool:
    if cover is None or cover.status != "active":
        return False
    last = min(cover.end_date or dt.date.max, cover.capped_on or dt.date.max)
    return cover.covered_from <= today_in(time_zone) <= last


def _result(db: Session, batch_id: str, rows: list[_Row], statuses: list[str], can_read_clients: bool) -> Result:
    """What was saved, as of today at each site: cover that begins later is not counted as covered."""
    lines = clients.cover_lines(db, {item.line_id for item in rows})
    created = [i for i in rows if not i.waits]
    uncovered = [i for i in created  # a grace row is covered by its old period, then by the grace
                 if not any(_covered_today(c, lines[i.line_id].time_zone) for c in (i.source, i.cover))]
    # Who may not see clients gets the names of the file, not the saved ones.
    names = (clients.client_names(db, {i.client_id for i in uncovered}) if can_read_clients
             else {i.client_id: i.row.client for i in uncovered})
    return Result(
        imported=len(rows), covered=len(created) - len(uncovered), waiting_for_manager=len(rows) - len(created),
        not_covered_yet=len(uncovered), not_covered_clients=sorted(set(names.values())),
        already_here=statuses.count("already_here"), changed=statuses.count("changed"),
        contracts_created=db.scalar(select(func.count()).select_from(Agreement).where(
            Agreement.import_batch_id == batch_id)),
        without_contract=sum(i.row.situation in WITHOUT_CONTRACT for i in rows))
