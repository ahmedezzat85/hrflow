"""0098_suggested_app_roles

Platform plan, SIGN-1c. Adds four suggested app roles (area "apps") with the
permissions of the table in docs/platform/m2-story-plans.md (SIGN-1a): Support
agent, Support manager, Contracts officer and Viewer. They are unlocked, have no
system key and are assigned to nobody, so an administrator can change or delete
them. Nothing re-creates them at start (sync_catalog only touches Super-Admin).

A role that already has one of these names is left alone, whatever it holds.
Missing permission rows for the keys are added (startup would add them too).

The downgrade removes only suggested roles that are still as this migration made
them and that nobody holds; any other role stays.

Revision ID: 0098_suggested_app_roles
Revises: 0097_role_area
Create Date: 2026-12-27
"""
from datetime import datetime
from typing import Sequence, Union

from alembic import op
from sqlalchemy import text

revision: str = '0098_suggested_app_roles'
down_revision: Union[str, None] = '0097_role_area'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Descriptions as in core/permission_catalog.py.
KEY_DESCRIPTIONS = {
    "contracts.client.read": "See clients, sites and contacts",
    "contracts.client.write": "Edit sites, contacts and product support settings",
    "contracts.agreement.read": "See agreements and cover, with prices",
    "contracts.agreement.write": "Record and change agreements",
    "contracts.billing.request": "Ask Finance for an invoice",
    "contracts.cover.release": "Release early, give grace",
    "contracts.trusted_client.manage": "Set trusted clients and their limits",
    "contracts.unpaid.read": "See the unpaid list",
    "contracts.sla.manage": "Set response and resolution targets",
    "desk.ticket.read": "See tickets",
    "desk.ticket.write": "Open and work tickets, record sessions and versions",
    "desk.charge.price": "Price extra work on a ticket and ask for its invoice",
    "desk.release.manage": "Add product releases, mark one as faulty or no longer supported",
    "desk.connection.read": "View connection details",
    "desk.charge.waive": "Waive charges",
    "desk.file.purge": "Delete a file for good",
}

_OFFICER = (
    "contracts.client.read", "contracts.client.write",
    "contracts.agreement.read", "contracts.agreement.write",
    "contracts.billing.request",
    "desk.ticket.read",
)
_AGENT = _OFFICER + (
    "desk.ticket.write", "desk.charge.price", "desk.connection.read",
)

# name -> (description, keys). Every list is already closed under "write includes read".
SUGGESTED_ROLES = {
    "Support agent": (
        "Suggested: works tickets and contracts, with amounts",
        _AGENT,
    ),
    "Support manager": (
        "Suggested: everything in Contracts and Support Desk",
        tuple(KEY_DESCRIPTIONS),
    ),
    "Contracts officer": (
        "Suggested: records clients and agreements, sees their tickets",
        _OFFICER,
    ),
    "Viewer": (
        "Suggested: sees clients, agreements and tickets",
        ("contracts.client.read", "contracts.agreement.read", "desk.ticket.read"),
    ),
}


def _permission_ids(bind):
    ids = {k: i for i, k in bind.execute(text("SELECT id, key FROM permissions")).fetchall()}
    now = datetime.utcnow()
    for key, desc in KEY_DESCRIPTIONS.items():
        if key not in ids:
            bind.execute(
                text("INSERT INTO permissions (key, description, created_at) VALUES (:k, :d, :now)"),
                {"k": key, "d": desc, "now": now},
            )
            ids[key] = bind.execute(text("SELECT id FROM permissions WHERE key = :k"), {"k": key}).scalar()
    return ids


def upgrade() -> None:
    bind = op.get_bind()
    existing_names = {n for (n,) in bind.execute(text("SELECT name FROM roles")).fetchall()}
    perm_ids = _permission_ids(bind)
    now = datetime.utcnow()
    for name, (desc, keys) in SUGGESTED_ROLES.items():
        if name in existing_names:
            continue
        bind.execute(
            text("INSERT INTO roles (name, system_key, is_locked, description, area, created_at) "
                 "VALUES (:n, NULL, :locked, :d, 'apps', :now)"),
            {"n": name, "locked": False, "d": desc, "now": now},
        )
        role_id = bind.execute(text("SELECT id FROM roles WHERE name = :n"), {"n": name}).scalar()
        for key in keys:
            bind.execute(
                text("INSERT INTO role_permissions (role_id, permission_id, created_at) VALUES (:r, :p, :now)"),
                {"r": role_id, "p": perm_ids[key], "now": now},
            )


def downgrade() -> None:
    bind = op.get_bind()
    for name, (desc, keys) in SUGGESTED_ROLES.items():
        row = bind.execute(
            text("SELECT id, description, area, is_locked, system_key FROM roles WHERE name = :n"), {"n": name},
        ).fetchone()
        if row is None:
            continue
        role_id, role_desc, area, is_locked, system_key = row
        if role_desc != desc or area != 'apps' or is_locked or system_key is not None:
            continue
        held = {k for (k,) in bind.execute(text(
            "SELECT p.key FROM role_permissions rp JOIN permissions p ON p.id = rp.permission_id WHERE rp.role_id = :r"
        ), {"r": role_id}).fetchall()}
        if held != set(keys):
            continue
        if bind.execute(text("SELECT COUNT(*) FROM user_roles WHERE role_id = :r"), {"r": role_id}).scalar():
            continue
        bind.execute(text("DELETE FROM role_permissions WHERE role_id = :r"), {"r": role_id})
        bind.execute(text("DELETE FROM roles WHERE id = :r"), {"r": role_id})
