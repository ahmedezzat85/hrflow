"""
be/tests/test_home_apps.py
SIGN-6c: the home page fields of /api/auth/me (apps, hrflow_areas, landing), docs/platform/m2-story-plans.md.

- with the link off, every person gets no apps, no areas and today's landing; the existing fields do not change;
- HRFlow counts as one app; Contracts and Support Desk show with their address only when it is set;
- the suggested roles (architecture-plan.md, built here from their keys as 1c is not on main yet) get their cards;
- one app opens directly, two get the home page, an employee-portal person keeps the employee portal;
- no permission key leaks into the new fields.
All people and addresses are made up.
"""
import pytest

from core.permissions import AccessContext, has_admin_surface
from routers.auth import _home

SUPPORT = "https://support.demo.localhost"

# The suggested roles, as in the SIGN-1a table (docs/platform/m2-story-plans.md) and support/fe/tests/ui/roles.ts.
AGENT = {"contracts.client.read", "contracts.client.write", "contracts.agreement.read", "contracts.agreement.write",
         "contracts.billing.request", "desk.ticket.read", "desk.ticket.write", "desk.charge.price",
         "desk.connection.read"}
MANAGER = AGENT | {"contracts.cover.release", "contracts.trusted_client.manage", "contracts.unpaid.read",
                   "contracts.sla.manage", "desk.release.manage", "desk.charge.waive", "desk.file.purge"}
OFFICER = {"contracts.client.read", "contracts.client.write", "contracts.agreement.read",
           "contracts.agreement.write", "contracts.billing.request", "desk.ticket.read"}
VIEWER = {"contracts.client.read", "contracts.agreement.read", "desk.ticket.read"}
# A made-up role with one app only, for the direct-open cases.
CONTRACTS_ONLY = {"contracts.client.read", "contracts.agreement.read"}
FINANCE = {"finance.invoice.read", "finance.payroll.read"}


def _ctx(perms, employee_id=None):
    perms = set(perms)
    portal = "admin" if has_admin_surface(perms) else "employee"
    return AccessContext(user_id=1, email="pat@example.test", employee_id=employee_id, permissions=perms,
                         role_names=[], portal=portal)


@pytest.fixture
def link(monkeypatch):
    def _set(on, url=SUPPORT):
        monkeypatch.setattr("routers.auth.Config.PLATFORM_LINK_ENABLED", on)
        monkeypatch.setattr("routers.auth.Config.PLATFORM_SUPPORT_PUBLIC_URL", url)
    return _set


def _ids(home):
    return [a["id"] for a in home["apps"]]


@pytest.mark.parametrize("perms,employee_id,landing", [
    (FINANCE | AGENT, 7, "portal"),
    ({"self.profile.read"} | AGENT, 7, "portal"),
    (AGENT, None, "home"),   # the home page with no cards, as 1a's plain page was
    (CONTRACTS_ONLY, None, "home"),
    (set(), None, "portal"),
    (FINANCE, None, "portal"),
])
def test_link_off_gives_no_apps_no_areas_and_todays_landing(link, perms, employee_id, landing):
    link(False)
    assert _home(_ctx(perms, employee_id)) == {"apps": [], "hrflow_areas": [], "landing": landing}


@pytest.mark.parametrize("perms", [AGENT, MANAGER, OFFICER, VIEWER], ids=["agent", "manager", "officer", "viewer"])
def test_each_suggested_role_gets_the_contracts_and_desk_cards(link, perms):
    link(True)
    home = _home(_ctx(perms))
    assert home["apps"] == [{"id": "contracts", "name": "Contracts", "url": f"{SUPPORT}/contracts/"},
                            {"id": "desk", "name": "Support Desk", "url": f"{SUPPORT}/desk/"}]
    assert home["landing"] == "home"
    assert home["hrflow_areas"] == []


@pytest.mark.parametrize("perms,url", [
    (CONTRACTS_ONLY, f"{SUPPORT}/contracts/"),
    ({"desk.ticket.read"}, f"{SUPPORT}/desk/"),
    ({"desk.ticket.write", "desk.ticket.read"}, f"{SUPPORT}/desk/"),
    ({"desk.release.manage"}, f"{SUPPORT}/desk/settings"),   # Settings is the only Desk page they may open
])
def test_one_app_opens_directly_on_its_first_permitted_page(link, perms, url):
    link(True)
    home = _home(_ctx(perms))
    assert [a["url"] for a in home["apps"]] == [url]
    assert home["landing"] == "app"


@pytest.mark.parametrize("perms,path", [
    ({"desk.ticket.write"}, "/desk/new"),   # only the main button (write without read cannot be given; rule check)
    ({"desk.release.manage", "contracts.unpaid.read"}, "/desk/decisions"),
    ({"desk.charge.price"}, "/desk/"),   # no Desk page at all: the Support site shows its own No access page
    ({"contracts.sla.manage"}, "/contracts/"),
    ({"contracts.client.read", "contracts.client.write"}, "/contracts/"),   # Settings is shown, the dashboard is first
])
def test_first_permitted_page_follows_the_support_menu_rule(perms, path):
    from routers.auth import _app_home_path
    app = path.split("/")[1]
    assert _app_home_path(app, set(perms)) == path


def test_app_menus_match_the_support_site():
    """_APP_MENUS is kept equal to MENUS in support/fe/src/shared/nav.ts, which appHome reads."""
    import pathlib
    import re
    from routers.auth import _APP_MENUS
    nav = (pathlib.Path(__file__).resolve().parents[2] / "support/fe/src/shared/nav.ts").read_text()
    block = nav[nav.index("export const MENUS"):]
    block = block[:block.index("\n};")]
    found = {}
    for app, body in re.findall(r"\n  (\w+): \[(.*?)\n  \],", block, re.S):
        items = []
        for item in re.findall(r"\{ name:.*?\}", body, re.S):
            path = re.search(r'path: "([^"]*)"', item).group(1)
            rule = re.search(r"rule: (has|anyOf|allOf)\(([^)]*)\)|rule: (contractsRead)", item)
            kind = set if rule.group(1) == "allOf" else tuple
            keys = "contracts." if rule.group(3) else kind(re.findall(r'"([^"]+)"', rule.group(2)))
            items.append((path, keys, "primary: true" in item))
        found[app] = tuple(items)
    assert found == _APP_MENUS


def test_one_app_without_its_address_gets_the_home_page_not_a_dead_link(link):
    link(True, "")
    home = _home(_ctx(CONTRACTS_ONLY))
    assert home["apps"] == [{"id": "contracts", "name": "Contracts", "url": None}]
    assert home["landing"] == "home"


def test_hrflow_counts_as_one_app_for_an_admin_portal_person(link):
    link(True)
    home = _home(_ctx(FINANCE | {"hr.employee.read", "system.users.manage"} | VIEWER, employee_id=3))
    assert home["apps"][0] == {"id": "hrflow", "name": "HRFlow", "url": None}
    assert _ids(home) == ["hrflow", "contracts", "desk"]
    assert home["hrflow_areas"] == ["finance", "hr", "payroll", "system"]
    assert home["landing"] == "home"


def test_admin_portal_person_without_apps_sees_no_change(link):
    link(True)
    home = _home(_ctx(FINANCE, employee_id=3))
    assert home == {"apps": [{"id": "hrflow", "name": "HRFlow", "url": None}],
                    "hrflow_areas": ["finance", "payroll"], "landing": "portal"}


def test_admin_portal_person_whose_apps_have_no_address_sees_no_change(link):
    link(True, "")
    home = _home(_ctx(FINANCE | AGENT, employee_id=3))
    assert _ids(home) == ["hrflow", "contracts", "desk"]
    assert home["landing"] == "portal"


def test_employee_portal_person_with_an_app_keeps_the_employee_portal(link):
    link(True)
    home = _home(_ctx({"self.profile.read"} | AGENT, employee_id=4))
    assert _ids(home) == ["hrflow", "contracts", "desk"]
    assert home["hrflow_areas"] == []
    assert home["landing"] == "portal"


def test_no_permission_key_leaks_into_the_new_fields(link):
    link(True)
    home = _home(_ctx(MANAGER | FINANCE, employee_id=2))
    text = repr(home)
    assert not any(k in text for k in MANAGER | FINANCE)


# ---------------------------------------------------------------------------
# Through /api/auth/me
# ---------------------------------------------------------------------------

def test_me_keeps_every_field_and_adds_the_home_fields(app_client, monkeypatch):
    from conftest import create_test_user
    monkeypatch.setattr("routers.auth.Config.PLATFORM_LINK_ENABLED", False)
    cookies = create_test_user("pat.admin@example.test", role_key="hr_admin", employee_id=1)
    data = app_client.get("/api/auth/me", cookies=cookies).json()
    assert {"portal", "roles", "employee_id", "name", "permissions", "app_links"} <= set(data)
    assert data["portal"] == "admin" and data["employee_id"] == 1 and data["app_links"] == []
    assert data["apps"] == [] and data["hrflow_areas"] == [] and data["landing"] == "portal"


def test_me_for_an_app_only_person_with_the_link_on(app_client, monkeypatch):
    from core.role_seed import sync_catalog
    from db import get_db_context
    from test_app_permissions import _external_user, _role_with
    with get_db_context() as db:
        sync_catalog(db)
        _external_user(db, "two.apps@example.test", _role_with(db, "Home test viewer", VIEWER))
    monkeypatch.setattr("routers.auth.Config.PLATFORM_LINK_ENABLED", True)
    monkeypatch.setattr("routers.auth.Config.PLATFORM_SUPPORT_PUBLIC_URL", SUPPORT)
    from oauth_helpers import fake_google, google_sign_in
    fake_google(monkeypatch, {"email": "two.apps@example.test", "name": "Sam Field", "email_verified": True})
    google_sign_in(app_client)
    data = app_client.get("/api/auth/me").json()
    assert data["portal"] == "employee" and data["employee_id"] is None
    assert data["apps"] == [{"id": "contracts", "name": "Contracts", "url": f"{SUPPORT}/contracts/"},
                            {"id": "desk", "name": "Support Desk", "url": f"{SUPPORT}/desk/"}]
    assert data["app_links"] == [{"app": "contracts", "name": "Contracts", "url": f"{SUPPORT}/contracts"},
                                 {"app": "desk", "name": "Support Desk", "url": f"{SUPPORT}/desk"}]  # unchanged (1a)
    assert data["landing"] == "home"
