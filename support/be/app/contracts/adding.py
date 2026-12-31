"""CON-4: a site or product added to an active contract during the year. **All the rules for it are here.**

A new line starts today at its site, or on the contract's start if that is later, and ends with the contract unless an
earlier day is typed. The person saves the first day they were shown; if it is another by then, nothing is saved. It waits for its own release or payment (CON-5a); the old lines, their dates and their cover do
not change. The contract's total grows by the new amounts. A contract that was ended early takes no more lines.

The caller commits; a refusal leaves nothing behind.
"""
import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import NoReturn

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from platform_kit import context

from app.clients import api as clients
from app.contracts import changes, deals, prices
from app.contracts.cover import DayChanged, today_in
from app.contracts.models import Agreement, AgreementLine, Entitlement, Event, PAID_JOB


@dataclass(frozen=True)
class NewLine:
    id: str  # made by the browser: a second press finds the line saved
    site_id: str
    product_id: str
    amount: Decimal
    starts_on: dt.date  # the first day the person was shown
    end_date: dt.date | None = None  # None: the contract's
    bought: str = "not_set"  # with `distributor_id`: how it was bought, for a product the client does not have yet
    distributor_id: str | None = None


@dataclass(frozen=True)
class NewSite:
    id: str
    name: str
    time_zone: str


@dataclass(frozen=True)
class Suggestion:
    currency: str
    starts_on: dt.date
    ends_on: dt.date
    days: int
    amount: Decimal | None  # None: nothing to work it out from


def _check_open(agreement: Agreement) -> None:
    if agreement.status != "active":
        raise deals.Refused("wrong status")
    if agreement.end_scheduled_on is not None:
        raise deals.Refused("contract was ended")


def _period(agreement: Agreement, today: dt.date, end_date: dt.date | None) -> tuple[dt.date, dt.date]:
    start, end = max(today, agreement.start_date), end_date or agreement.end_date
    if end > agreement.end_date:
        raise deals.Refused("date after the contract ends")
    if end < start:
        raise deals.Refused("date before the start")
    return start, end


def _typed(added: Sequence[NewLine], new_site: NewSite | None) -> dict:
    """Everything that was sent, as it would be stored. Kept with the event, to know a second press by."""
    try:
        lines = [{"id": new.id, "site_id": new.site_id, "product_id": new.product_id,
                  "amount": str(prices.amount(new.amount)), "starts_on": str(new.starts_on),
                  "end_date": new.end_date and str(new.end_date)} | deals.purchase(new)
                 for new in sorted(added, key=lambda new: new.id)]
    except prices.PriceError:
        raise deals.Refused("amounts do not fit") from None
    site = new_site and {"id": new_site.id, "name": new_site.name.strip(), "time_zone": new_site.time_zone.strip()}
    return {"new_site": site, "lines": lines}


def _saved_before(db: Session, agreement_id: str, typed: dict) -> bool:
    """Whether this very save was made already, by this person. A line id taken by anything else is not a second press,
    and neither is a part of an earlier save or one with something changed."""
    ids = {line["id"] for line in typed["lines"]}
    if db.scalar(select(AgreementLine.id).where(AgreementLine.id.in_(ids)).limit(1)) is None:
        return False
    person_id = context.current_actor().person_id
    said = db.execute(select(Event.actor_id, Event.detail).where(
        Event.agreement_id == agreement_id, Event.kind == "lines_added"))
    if any(actor_id == person_id and detail["request"] == typed for actor_id, detail in said):
        return True
    raise deals.SavedOtherwise


def _taken(error: IntegrityError) -> NoReturn:
    """The client is locked, but another client's save may take the same id at the same moment."""
    if getattr(error.orig, "pgcode", None) != "23505":  # anything but "already there"
        raise error
    raise deals.SavedOtherwise from None


def add_lines(db: Session, agreement_id: str, version: int, added: Sequence[NewLine], *,
              new_site: NewSite | None = None, may_change_clients: bool = False) -> None:
    """Adds these lines, each with a waiting cover, all or none. `may_change_clients`: whether this person may add a
    site or a product to the client."""
    client_id = db.scalar(select(Agreement.client_id).where(Agreement.id == agreement_id))
    if client_id is None:
        raise deals.UnknownAgreement
    clients.lock_client(db, client_id)  # before looking: the second of two presses at once waits for the first
    agreement = db.scalar(select(Agreement).where(Agreement.id == agreement_id).with_for_update()
                          .execution_options(populate_existing=True))
    if len({new.id for new in added}) != len(added):
        raise deals.Refused("line twice")
    if db.scalar(select(Agreement.kind).where(Agreement.id == agreement_id)) == PAID_JOB:
        raise deals.Refused("a paid job takes no more products")
    typed = _typed(added, new_site)
    if _saved_before(db, agreement_id, typed):
        return
    changes.touch_agreement(db, agreement_id, version)
    _check_open(agreement)
    if len({(new.site_id, new.product_id) for new in added}) != len(added):
        raise deals.Refused("product twice")
    if new_site is not None:
        if not may_change_clients:
            raise deals.MayNotAddProducts
        if not any(new.site_id == new_site.id for new in added):
            raise deals.Refused("new site without a product")
        try:
            clients.add_site(db, client_id, new_site.id, name=new_site.name, time_zone=new_site.time_zone,
                             city="", address="", note="")
        except IntegrityError as error:
            _taken(error)

    had = set(clients.lines_in_use(db, client_id))
    product_lines, purchases = [], {}
    for new in added:
        line_id = clients.line_for(db, client_id, new.site_id, new.product_id, bought=new.bought,
                                   distributor_id=new.distributor_id, may_add=may_change_clients)
        if line_id is None:
            raise deals.MayNotAddProducts
        product_lines.append(line_id)
        if line_id not in had:
            purchases[new.site_id, new.product_id] = deals.purchase(new)
    at = clients.cover_lines(db, product_lines)
    if len({(at[i].counts_at, at[i].product_id) for i in product_lines}) != len(product_lines):
        raise deals.Refused("product twice")  # two lines of what has become one site

    # Each zone's day is read once: two lines of one zone must not be judged on different days.
    days = {zone: today_in(zone) for zone in {at[i].time_zone for i in product_lines}}
    if any(max(days[at[i].time_zone], agreement.start_date) != new.starts_on for new, i in zip(added, product_lines)):
        raise DayChanged  # the price was offered for another number of days
    periods = [_period(agreement, days[at[i].time_zone], new.end_date) for new, i in zip(added, product_lines)]
    clashes = [clash for i, (start, end) in zip(product_lines, periods)
               for clash in deals.clashes_of(db, at[i], start, end)]
    if clashes:
        raise deals.Refused("already covered", clashes=tuple(clashes))
    try:
        amounts = [prices.amount(new.amount) for new in added]
        if agreement.total is not None:  # None: priced by its invoices (import)
            agreement.total = prices.amount(agreement.total + sum(amounts, Decimal(0)))
    except prices.PriceError:
        raise deals.Refused("amounts do not fit") from None

    person_id = context.current_actor().person_id
    cover = []
    for new, line_id, amount, (start, end) in zip(added, product_lines, amounts, periods):
        db.add(AgreementLine(id=new.id, agreement_id=agreement.id, client_product_id=line_id, amount=amount,
                             start_date=start, end_date=end, added_later=True, created_by=person_id))
        try:
            db.flush()
        except IntegrityError as error:
            _taken(error)
        guard_site_id, guard_from = deals.guard_of(at[line_id], end)
        cover.append(Entitlement(client_product_id=line_id, site_id=at[line_id].site_id,
                                 product_id=at[line_id].product_id, guard_site_id=guard_site_id,
                                 guard_from=guard_from, kind="annual", agreement_line_id=new.id, start_date=start,
                                 end_date=end, status="waiting", created_by=person_id))
    db.add_all(cover)
    agreement.updated_at = dt.datetime.now(dt.timezone.utc)
    db.flush()
    deals.record_event(db, "lines_added", agreement, cover=cover, added=purchases, request=typed)
    db.flush()
    # Midnight may pass between looking and writing: checked after all is written, the event too.
    if any(today_in(zone) != day for zone, day in days.items()):
        raise DayChanged


def suggestion(db: Session, agreement_id: str, product_id: str, site_id: str | None, time_zone: str | None,
               end_date: dt.date | None) -> Suggestion:
    """The price to offer for one new line (CON-2). `site_id` None: a site not saved yet, in `time_zone`. It changes
    nothing."""
    agreement = db.get(Agreement, agreement_id)
    if agreement is None:
        raise deals.UnknownAgreement
    _check_open(agreement)
    if site_id is None:
        zone = (time_zone or "").strip()
        if zone not in clients.time_zones():
            raise deals.Refused("unknown time zone")
    elif (zone := clients.site_zone(db, agreement.client_id, site_id)) is None:
        raise deals.Refused("unknown site")
    lines = deals.lines_of(db, agreement_id)
    on_contract = clients.cover_lines(db, [place.id for _, place in lines])
    own = {on_contract[place.id].site_id: on_contract[place.id].counts_at for _, place in lines}
    start, end = _period(agreement, today_in(zone), end_date)
    priced = [prices.PricedLine(place.product_id, on_contract[place.id].counts_at, agreement.currency, line.amount,
                                line.added_later) for line, place in lines]
    amount = prices.suggest_price(
        product_id=product_id, site_id=own.get(site_id, site_id or ""), currency=agreement.currency, lines=priced,
        contract_start=agreement.start_date, contract_end=agreement.end_date, line_start=start, line_end=end)
    return Suggestion(agreement.currency, start, end, prices.days(start, end), amount)
