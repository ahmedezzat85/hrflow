"""TKT-0b: Support's copy says who may work tickets, from the staff message; only they are offered for a ticket.
Made-up data only."""
import uuid

import pytest

from platform_kit import messages
from platform_kit.messages import APPLIED, ContractError, Envelope
from app.service import people
from app.service.models import StaffRef
from tests.test_hrflow_copies import _message, _outcome, client, sessions  # noqa: F401


def _held(sessions, person_id):
    """(the copy, may this person be given a ticket, are they in the list to choose from)."""
    with sessions() as s:
        return (s.get(StaffRef, person_id).may_work_tickets, people.may_work_tickets(s, person_id),
                person_id in [i for i, _name in people.ticket_workers(s)])


def _old_message(version, record_id):
    """A staff message as HRFlow sent it before TKT-0b: without the field."""
    data = _message("staff.changed", version, record_id).to_dict()
    data["payload"].pop("may_work_tickets")
    return Envelope.from_dict(data)


def test_only_an_active_person_who_may_work_tickets_is_offered(client, sessions):  # noqa: F811
    person = str(uuid.uuid4())
    for version, content, expected in (
            (1, {"may_work_tickets": True}, (True, True, True)),
            (2, {"may_work_tickets": False}, (False, False, False)),
            (3, {"may_work_tickets": True, "active": False}, (True, False, False))):
        assert _outcome(client, _message("staff.changed", version, person, **content)) == APPLIED
        assert _held(sessions, person) == expected
    with sessions() as s:
        assert not people.may_work_tickets(s, str(uuid.uuid4()))  # nobody HRFlow has told us about


def test_a_message_without_the_field_means_not_offered(client, sessions):  # noqa: F811
    person = str(uuid.uuid4())
    assert _outcome(client, _old_message(1, person)) == APPLIED
    assert _held(sessions, person) == (False, False, False)
    assert _outcome(client, _message("staff.changed", 2, person, may_work_tickets=True)) == APPLIED
    assert _outcome(client, _old_message(3, person)) == APPLIED  # an older HRFlow release has not said
    assert _held(sessions, person) == (False, False, False)


def test_the_contract_takes_only_a_yes_or_no():
    assert messages.example("staff.changed.v1")["payload"]["may_work_tickets"] is True
    for content in ({"may_work_tickets": "yes"}, {"may_work_tickets": None}, {"permissions": []}):
        with pytest.raises(ContractError):
            _message("staff.changed", **content)
