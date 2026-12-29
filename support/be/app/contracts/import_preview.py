"""The preview of the spreadsheet import (CON-9a): what each row would do, against what is saved. Nothing is written.

A name is matched to a saved client in this order: the person's choice; what an earlier import of the same name chose;
the one client that has exactly this name; else a similar one, preselected and shown as a choice. The checks between
rows then run again on the matched records, so two spellings of one client are one client.
"""
import datetime as dt
import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Sequence
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from platform_kit.names import clean_name

from app.clients import api as clients
from app.contracts.free_year import free_year_end
from app.contracts.import_rows import CAIRO, CONTRACT, ImportRow, Who, check_together, period
from app.contracts.models import (STANDING_KINDS, Agreement, Entitlement, ImportRow as Receipt, ManagerRequest,
                                  ManagerRequestTarget)
from app.contracts.prices import MAX_AMOUNT

NEW = "new"
# The other cancel reasons (refused, deal lost or reopened, contract cancelled) are only for cover that never started.
CANCELLED_AFTER_GIVING = ("ended_early", "replaced")
COVER_ONLY_FOR_MANAGERS = ("grace", "cloud", "free")
WAITS_FOR_PAYMENT = ("hrflow_invoice", "part_paid", "not_invoiced")


# A note that only tells what a client's page says: who may not see clients does not get it.
BOUGHT_OTHERWISE = "The client's page says this product was bought another way. It is not changed"

class UnknownChoice(ValueError):
    """A choice that the preview did not offer."""


@dataclass
class Choice:
    """A name of the file that needs a person to say which client it is."""

    key: str  # the cleaned name; sent back with the answer
    name: str
    rows: list[int]
    options: list[clients.NamedClient]
    chosen: str | None  # a client id, NEW, or None: not yet chosen


@dataclass
class PreviewRow:
    row: ImportRow
    status: str = "ready"  # error, already_here, changed, waits_for_manager, no_cover, not_covered_yet, ready
    notes: list[str] = field(default_factory=list)
    # What the row was matched to. None: it will be created.
    client_id: str | None = None
    payer_id: str | None = None
    distributor_id: str | None = None
    site_id: str | None = None
    product_id: str | None = None
    agreement_id: str | None = None  # the contract it joins
    agreement: Agreement | None = None  # as loaded with the others
    site_family: frozenset[str] = frozenset()
    in_subscription: bool = False
    installed_on: dt.date | None = None  # of the line in use at the site the row means
    time_zone: ZoneInfo = CAIRO  # of the site
    today: dt.date | None = None  # there
    earlier_line_id: str | None = None  # "changed": the contract line the first import of this row made


@dataclass
class Preview:
    rows: list[PreviewRow]
    choices: list[Choice]
    records: list = field(default_factory=list)  # the saved records that the rows were checked against
    named: dict = field(default_factory=dict)  # `destinations`: the client and site of each row, as named now
    hints: dict = field(default_factory=dict)  # `client_hints` of the offered clients


def payload_hash(found: PreviewRow) -> str:
    """Tells a repeated row from a changed one: the data and the matched records, not the client's or site's name."""
    row = found.row
    data = [row.situation, found.product_id, found.distributor_id, found.payer_id, row.end_date, row.currency,
            row.amount, row.reference, row.amount_paid, row.paid_date, row.grace_end_date, row.release_early, row.reason]
    return hashlib.sha256(json.dumps(data, default=str).encode()).hexdigest()


def seen_token(found: Preview, file_sha: str, choices: dict[str, str]) -> str:
    """Stands for what the person was shown: this file and these choices, what each row matched and would do on which
    days, the warnings, and the saved records behind it. The import is refused when checking again gives something else,
    also on a later day."""
    rows = [[f.row.number, f.status, f.notes, [[p.column, p.message] for p in f.row.problems], f.client_id, f.payer_id,
             f.distributor_id, f.site_id, sorted(f.site_family), f.product_id, f.in_subscription, f.agreement_id,
             f.installed_on, str(f.time_zone), f.today, payload_hash(f)] for f in found.rows]
    asked = [[c.key, c.chosen, [[o.id, o.name, o.city] for o in c.options]] for c in found.choices]
    # The names on the screen too: after a rename the person has not seen where the rows go.
    shown = [sorted(found.named.items()), sorted(found.hints.items())]
    data = [file_sha, sorted(choices.items()), rows, asked, found.records, shown]
    return hashlib.sha256(json.dumps(data, default=str).encode()).hexdigest()


def _plain(what: str) -> str:
    return f"{what} cannot be imported here. Ask someone who can see clients"


def typed_names(rows: Sequence[PreviewRow]) -> dict[str, str]:
    """The spelling a new client is saved with: the first one in the rows that are saved."""
    typed: dict[str, str] = {}
    for found in rows:
        row = found.row
        for name in (row.client, row.bought_through, row.billed_to, row.payer):
            if key := clean_name(name):
                typed.setdefault(key, name)
    return typed


def destinations(db: Session, found: Preview) -> dict[int, tuple[str | None, str | None]]:
    """Row number to the client and site the row would be saved at, as they are named there."""
    clients_saved = clients.client_names(db, {f.client_id for f in found.rows})
    sites_saved = clients.site_names(db, {f.site_id for f in found.rows if f.site_id})
    saving = [f for f in found.rows if f.status not in ("already_here", "changed")]
    typed = typed_names(saving)
    new_sites: dict[tuple, str | None] = {}
    named = {}
    for f in [*saving, *(f for f in found.rows if f not in saving)]:
        key = clean_name(f.row.client)
        client = clients_saved.get(f.client_id) or typed.get(key, f.row.client)
        site = sites_saved.get(f.site_id) or new_sites.setdefault((f.client_id or key, clean_name(f.row.site)),
                                                                  f.row.site)
        named[f.row.number] = client, site
    return named


def preview(db: Session, rows: Sequence[ImportRow], choices: dict[str, str], *, can_release: bool) -> Preview:
    matched = [PreviewRow(row) for row in rows]
    ids, asked = _match_clients(db, rows, choices)
    _match_records(db, matched, ids)
    by_number = {found.row.number: found for found in matched}

    def who(row: ImportRow) -> Who:
        found = by_number[row.number]
        client = ids.get(clean_name(row.client)) or clean_name(row.client)
        return Who(client, found.site_id or (client, clean_name(row.site)), found.product_id or clean_name(row.product),
                   ids.get(clean_name(row.payer)) or clean_name(row.payer), found.today)

    check_together(rows, who)
    _check_receipts(db, matched)
    _check_release(matched)
    _check_free(db, matched)
    _check_saved_cover(db, matched)
    _check_saved_contracts(db, matched)
    _check_amounts(matched)
    for found in matched:
        _status(found, can_release)
    result = Preview(matched, asked, _records(db, matched))
    result.named = destinations(db, result)
    result.hints = clients.client_hints(db, {o.id for c in asked for o in c.options})
    return result


def _match_clients(db: Session, rows: Sequence[ImportRow], choices: dict[str, str]):
    """Cleaned name to client id, or None for a new client, and the names that need a choice."""
    typed: dict[str, str] = {}
    used: dict[str, list[ImportRow]] = defaultdict(list)
    for row in rows:
        for name in (row.client, row.bought_through, row.billed_to):
            if key := clean_name(name):
                typed.setdefault(key, name)
                if not used[key] or used[key][-1] is not row:
                    used[key].append(row)
    exact = clients.clients_named(db, set(typed))
    before = _earlier_clients(db, set(typed))
    current = clients.clients_by_id(db, set().union(*before.values()) if before else set())
    if unknown := set(choices) - set(typed):
        raise UnknownChoice(f"{len(unknown)} choices are not in this file")
    meant: dict[str, list[clients.NamedClient]] = {}  # every client the name has, or has had in an earlier import
    for key in typed:
        earlier = {current[i] for i in before.get(key, ()) if i in current}
        meant[key] = sorted(earlier | set(exact.get(key, [])), key=lambda c: (c.name, c.id))
    similar = clients.find_similar_names(db, [name for key, name in typed.items()
                                             if all(c.archived for c in meant[key])])
    ids: dict[str, str | None] = {}
    asked: list[Choice] = []
    for key, name in typed.items():
        same = exact.get(key, [])
        options = [c for c in meant[key] if not c.archived]
        if len(options) == 1:
            chosen = options[0].id
        elif options:
            chosen = None  # more than one client fits: a person decides
        else:
            options = [clients.NamedClient(s.id, s.name, s.city, False) for s in similar[name] if not s.archived]
            chosen = options[0].id if options else NEW
        if key in choices:
            chosen = choices[key]
            if chosen != NEW and chosen not in {c.id for c in options}:
                raise UnknownChoice("a choice is not one of the offered clients")
        exactly_one = len(options) == 1 and options[0] in same
        if exactly_one and choices.get(key) == NEW:  # the name was saved after the choice was offered
            raise UnknownChoice("a new client was chosen for a name that is now saved")
        if options and not exactly_one:
            asked.append(Choice(key, name, [r.number for r in used[key]], options, chosen))
        ids[key] = None if chosen in (NEW, None) else chosen
        for row in used[key]:
            column = next(c for c in ("client", "bought_through", "billed_to") if clean_name(getattr(row, c)) == key)
            if chosen is None:
                row.wrong(column, f"More than one client fits the name {name}. Choose one on this page")
            elif not options and any(c.archived for c in meant[key]):
                row.wrong(column, "A client with this name is archived. Restore it first", _plain("This client"))
    return ids, asked


def _earlier_clients(db: Session, names: set[str]) -> dict[str, set[str]]:
    """Every client that earlier imports matched each of these client names to."""
    if not names:
        return {}
    found = db.execute(select(Receipt.source_client, Receipt.client_product_id).distinct()
                       .where(Receipt.source_client.in_(names), Receipt.client_product_id.is_not(None))).all()
    owners = clients.line_clients(db, {line for _, line in found})
    earlier: dict[str, set[str]] = defaultdict(set)
    for name, line in found:
        if line in owners:
            earlier[name].add(owners[line])
    return earlier


def _match_records(db: Session, matched: list[PreviewRow], ids: dict[str, str | None]) -> None:
    for found in matched:
        row = found.row
        found.client_id = ids.get(clean_name(row.client))
        found.distributor_id = ids.get(clean_name(row.bought_through))
        found.payer_id = ids.get(clean_name(row.payer))
    sites = clients.sites_of(db, {f.client_id for f in matched if f.client_id})
    products = clients.products_named(db)
    for found in matched:
        row = found.row
        if row.bought_through and clean_name(row.client) and (
                clean_name(row.bought_through) == clean_name(row.client)
                or (found.client_id and found.client_id == found.distributor_id)):
            row.wrong("bought_through", "A client cannot buy through itself")
        site = sites.get((found.client_id, clean_name(row.site)))
        found.time_zone = ZoneInfo(site.time_zone) if site else CAIRO
        found.today = _today(found.time_zone)
        if site:
            if site.archived:
                row.wrong("site", "This site is archived. Restore it first", _plain("This site"))
            found.site_id, found.site_family = site.id, site.family
    lines = clients.lines_at(db, {f.site_id for f in matched if f.site_id})
    for found in matched:
        row = found.row
        if not row.product:
            continue
        same = products.get(clean_name(row.product), [])
        if len(same) != 1:
            row.wrong("product", "Two products in HRFlow have this name" if same
                      else "Unknown product. Products come from HRFlow")
            continue
        found.product_id, found.in_subscription = same[0].id, same[0].in_subscription
        line = lines.get((found.site_id, found.product_id))
        found.installed_on = line.installed_on if line else None
        mode = "distributor" if row.bought_through else "direct"
        if line is None and not same[0].supported:
            row.wrong("product", "This product is not marked as one we support")
        elif line and line.bought != "not_set" and (
                line.bought != mode or (row.bought_through and line.distributor_id != found.distributor_id)):
            found.notes.append(BOUGHT_OTHERWISE)


def _today(time_zone: ZoneInfo) -> dt.date:
    return dt.datetime.now(time_zone).date()


def reference_key(row: ImportRow) -> str:
    return clean_name(row.contract_reference)[:100]


def _check_receipts(db: Session, matched: list[PreviewRow]) -> None:
    """A row that an earlier import saved, found by site, product, reference and start date."""
    sites = set().union(*(f.site_family for f in matched)) if matched else set()
    if not sites:
        return
    saved = db.scalars(select(Receipt).where(Receipt.site_id.in_(sites), Receipt.result.in_(("created", "waiting"))))
    receipts = {(r.site_id, r.product_id, r.ref_clean, r.start_date): r for r in saved}
    for found in matched:
        for site in found.site_family:
            receipt = receipts.get((site, found.product_id, reference_key(found.row), found.row.start_date))
            if receipt:
                same = receipt.payload_hash == payload_hash(found)
                found.status = "already_here" if same else "changed"
                if not same:
                    found.earlier_line_id = receipt.agreement_line_id
                    found.notes.append("This row was imported before with other details. It will not be changed")


def _check_release(matched: list[PreviewRow]) -> None:
    for found in matched:
        row = found.row
        if found.status == "ready" and row.release_early and row.end_date and row.end_date < found.today:
            row.wrong("release_early", "Ended before today, so it cannot be released")


def _check_free(db: Session, matched: list[PreviewRow]) -> None:
    """Free cover must still have days left; a free first year also follows the product and its installation date.

    The installation date that counts is the one of the line in use at the site, where a manager also settles it after
    joining sites. Dates of removed or joined lines are not compared. With none saved, the row's start date is taken.
    """
    new = [f for f in matched if f.row.situation in ("free", "free_first_year") and f.status == "ready"]
    for found in new:
        row = found.row
        if row.situation == "free":
            if not row.start_date and row.end_date and row.end_date < found.today:
                row.wrong("end_date", "Ends before today, when it would start")
            continue
        if found.in_subscription:
            row.wrong("situation", "Support is included with this product, so there is no free year")
        if not row.start_date:
            continue
        if (end := free_year_end(row.start_date)) < found.today:
            row.wrong("start_date", f"This free year ended on {end:%d/%m/%Y}")
        if found.installed_on not in (None, row.start_date):
            row.wrong("start_date", f"The client's page says installed on {found.installed_on:%d/%m/%Y}. "
                                    "A free year starts on the installation date", _plain("A free year on this date"))


def counts_as_cover(cover: Entitlement, time_zone: ZoneInfo) -> bool | None:
    """Booked or given cover counts. Cancelled cover counts only if it had started when it was ended: a release for a
    later day that was cancelled first keeps its dates, and gave nothing.

    Only stored facts decide, never today's date, so the answer for a record does not change as time passes. None: it
    was due to start and no end time is stored, so it cannot be told.
    """
    if cover.kind == "on_demand":  # work for one ticket is not cover
        return False
    if cover.status != "cancelled":
        return True
    if cover.covered_from is None:
        return False
    if cover.ended_early_at is None:
        return None
    return cover.covered_from <= cover.ended_early_at.astimezone(time_zone).date()


def _check_saved_cover(db: Session, matched: list[PreviewRow]) -> None:
    """The same product at a site cannot be covered twice; a free first year is only for one that never was.

    Saved cover counts from its own start to its own end at every site of the family, also before the day a joined
    site's cover counts at the other for the database.
    """
    new = [f for f in matched if f.site_id and f.product_id and f.status == "ready" and period(f.row, f.today)]
    if not new:
        return
    family = set().union(*(f.site_family for f in new))
    saved: dict[tuple, dict[str, Entitlement]] = defaultdict(dict)
    for cover in db.scalars(select(Entitlement).where(
            or_(Entitlement.site_id.in_(family), Entitlement.guard_site_id.in_(family)),
            Entitlement.product_id.in_({f.product_id for f in new}),
            or_(Entitlement.status != "cancelled", Entitlement.cancel_kind.in_(CANCELLED_AFTER_GIVING)))):
        for site in (cover.site_id, cover.guard_site_id):
            saved[(site, cover.product_id)][cover.id] = cover
    for found in new:
        row = found.row
        earlier = [(c, counts_as_cover(c, found.time_zone))
                   for site in found.site_family for c in saved.get((site, found.product_id), {}).values()]
        had = [c for c, counts in earlier if counts]
        if row.situation == "free_first_year" and had:
            row.wrong("situation", "This product has had cover here, so it gets no free year", _plain("A free year"))
            continue
        if row.situation == "free_first_year" and any(counts is None for _, counts in earlier):
            row.wrong("situation", "Cancelled cover here has no recorded end, so a free year cannot be checked. "
                                   "Ask for the record to be corrected", _plain("A free year"))
            continue
        start, end = period(row, found.today)
        for cover in had:
            if (cover.kind in STANDING_KINDS and cover.status != "cancelled"
                    and start <= (cover.end_date or dt.date.max) and cover.start_date <= end):
                until = f"until {cover.end_date:%d/%m/%Y}" if cover.end_date else "with no end date"
                row.wrong("start_date", f"Already covered at this site {until}", _plain("This row"))
                break


def _check_saved_contracts(db: Session, matched: list[PreviewRow]) -> None:
    """A row whose reference an imported contract of the client already has joins it, if currency and payer agree."""
    joining = [f for f in matched if f.client_id and f.row.situation in CONTRACT and f.row.contract_reference
               and f.status == "ready"]
    if not joining:
        return
    saved: dict[tuple, list[Agreement]] = defaultdict(list)
    for contract in db.scalars(select(Agreement).where(Agreement.client_id.in_({f.client_id for f in joining}),
                                                       Agreement.external_ref.is_not(None),
                                                       Agreement.status.not_in(("lost", "cancelled")))):
        saved[(contract.client_id, clean_name(contract.external_ref))].append(contract)
    for found in joining:
        row = found.row
        same = saved.get((found.client_id, clean_name(row.contract_reference)), [])
        if len(same) > 1:
            row.wrong("contract_reference", "More than one saved contract has this reference")
        elif same:
            contract = same[0]
            found.agreement_id, found.agreement = contract.id, contract
            if contract.status == "proposed":
                row.wrong("contract_reference", f"Contract {contract.number} is a proposed deal again. Agree it first")
            if contract.end_scheduled_on:
                row.wrong("contract_reference", f"Contract {contract.number} is being ended early")
            if row.currency and row.currency != contract.currency:
                row.wrong("currency", f"Contract {contract.number} is in {contract.currency}")
            if contract.billed_to_id != found.payer_id:
                row.wrong("billed_to", f"Contract {contract.number} has another payer")
            found.notes.append(f"Joins contract {contract.number}")


def _check_amounts(matched: list[PreviewRow]) -> None:
    """The rows of one contract, with what it holds already, must fit the largest amount that can be saved."""
    contracts: dict[tuple, list[PreviewRow]] = defaultdict(list)
    for found in matched:
        if found.row.situation in CONTRACT and found.status == "ready":
            client = found.client_id or clean_name(found.row.client)
            contracts[(client, reference_key(found.row))].append(found)
    for rows in contracts.values():
        if any(f.row.situation == "hrflow_invoice" or f.row.amount is None for f in rows):
            continue  # such a contract has no total
        saved = rows[0].agreement
        if saved and saved.pricing == "from_invoice":
            continue
        if sum((f.row.amount for f in rows), (saved.total or 0) if saved else 0) > MAX_AMOUNT:
            for found in rows:
                found.row.wrong("amount", "The amounts of this contract together are too large")


def _records(db: Session, matched: list[PreviewRow]) -> list:
    """The saved product lines, cover, contracts and open manager requests that the rows meet, as they are now."""
    lines = clients.lines_at(db, {f.site_id for f in matched if f.site_id})
    found_lines = sorted([*key, line.id, line.bought, line.distributor_id, line.installed_on]
                         for key, line in lines.items())
    sites = set().union(*(f.site_family for f in matched)) if matched else set()
    cover = db.execute(select(Entitlement.id, Entitlement.version).where(
        or_(Entitlement.site_id.in_(sites), Entitlement.guard_site_id.in_(sites))).order_by(Entitlement.id)).all()
    contracts = db.execute(select(Agreement.id, Agreement.version).where(
        Agreement.client_id.in_({f.client_id for f in matched if f.client_id}),
        Agreement.external_ref.is_not(None)).order_by(Agreement.id)).all()
    requests = db.execute(
        select(ManagerRequest.id, ManagerRequest.version, ManagerRequestTarget.entitlement_id,
               ManagerRequestTarget.entitlement_version, Entitlement.version)
        .join(ManagerRequestTarget, ManagerRequestTarget.request_id == ManagerRequest.id)
        .join(Entitlement, Entitlement.id == ManagerRequestTarget.entitlement_id)
        .where(ManagerRequest.status == "open", ManagerRequest.agreement_id.in_([c.id for c in contracts]))
        .order_by(ManagerRequest.id, ManagerRequestTarget.entitlement_id)).all()
    return [found_lines, [list(r) for r in cover], [list(r) for r in contracts], [list(r) for r in requests]]


def _status(found: PreviewRow, can_release: bool) -> None:
    row = found.row
    if row.problems:
        found.status = "error"
    elif found.status != "ready":
        return
    elif not can_release and (row.situation in COVER_ONLY_FOR_MANAGERS or row.release_early):
        found.status = "waits_for_manager"
    elif row.no_cover:
        found.status = "no_cover"
        found.notes.append("Paid after the cover ended, so it covers no day")
    elif row.situation in WAITS_FOR_PAYMENT and not row.release_early:
        found.status = "not_covered_yet"
