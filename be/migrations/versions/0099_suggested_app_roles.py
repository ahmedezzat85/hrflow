"""0099_suggested_app_roles

Platform plan, SIGN-1c. Adds four suggested app roles (area "apps") with the
permissions of the table in docs/platform/m2-story-plans.md (SIGN-1a): Support
agent, Support manager, Contracts officer and Viewer. They are unlocked and
assigned to nobody, so an administrator can change or delete them. Like the
seeded HR-Admin, each carries a system key, which marks it as made by this
migration. Nothing re-creates them at start (sync_catalog only touches Super-Admin).

A role whose name matches one of these in any letter case is left alone. If a
role already has one of the four system keys, the upgrade stops before any write. Missing permission rows for the keys are added
(startup would add them too).

The downgrade removes the roles this migration made (found by system key) while
they are unchanged and held by nobody. If one of them was changed or is held, it
stops with a message and changes nothing. Roles it did not make are never touched.

Revision ID: 0099_suggested_app_roles
Revises: 0098_auth_session_last_action
Create Date: 2026-12-27

Numbered 0099 after SIGN-3b (0098).
"""
from datetime import datetime
from typing import Sequence, Union

from alembic import op
from sqlalchemy import text

revision: str = '0099_suggested_app_roles'
down_revision: Union[str, None] = '0098_auth_session_last_action'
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

# name -> (system key, description, keys). Every list is already closed under "write includes read".
SUGGESTED_ROLES = {
    "Support agent": (
        "support_agent",
        "Suggested: works tickets and contracts, with amounts",
        _AGENT,
    ),
    "Support manager": (
        "support_manager",
        "Suggested: everything in Contracts and Support Desk",
        tuple(KEY_DESCRIPTIONS),
    ),
    "Contracts officer": (
        "contracts_officer",
        "Suggested: records clients and agreements, sees their tickets",
        _OFFICER,
    ),
    "Viewer": (
        "apps_viewer",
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
    rows = bind.execute(text("SELECT name, system_key FROM roles")).fetchall()
    # Role names are unique without regard to case (AccessService R13).
    taken_names = {(n or "").strip().lower() for n, _k in rows}
    # The four system keys are new and cannot be set on the Access page; a role that already has one
    # would later be taken for this migration's own. Stop before any write.
    ours = {k for k, _d, _keys in SUGGESTED_ROLES.values()}
    clash = sorted(n for n, k in rows if k in ours)
    if clash:
        raise RuntimeError(
            "0099_suggested_app_roles stopped: the role(s) " + ", ".join(f"'{n}'" for n in clash)
            + " already use a system key reserved for the suggested app roles. Clear that system key, then run it "
            "again. Nothing was changed."
        )
    perm_ids = _permission_ids(bind)
    now = datetime.utcnow()
    for name, (system_key, desc, keys) in SUGGESTED_ROLES.items():
        if name.lower() in taken_names:
            continue
        bind.execute(
            text("INSERT INTO roles (name, system_key, is_locked, description, area, created_at) "
                 "VALUES (:n, :sk, :locked, :d, 'apps', :now)"),
            {"n": name, "sk": system_key, "locked": False, "d": desc, "now": now},
        )
        role_id = bind.execute(text("SELECT id FROM roles WHERE system_key = :sk"), {"sk": system_key}).scalar()
        for key in keys:
            bind.execute(
                text("INSERT INTO role_permissions (role_id, permission_id, created_at) VALUES (:r, :p, :now)"),
                {"r": role_id, "p": perm_ids[key], "now": now},
            )


def downgrade() -> None:
    bind = op.get_bind()
    remove, kept = [], []
    for name, (system_key, desc, keys) in SUGGESTED_ROLES.items():
        row = bind.execute(
            text("SELECT id, name, description, area, is_locked FROM roles WHERE system_key = :sk"), {"sk": system_key},
        ).fetchone()
        if row is None:
            continue  # never made here, or deleted by an administrator
        role_id, role_name, role_desc, area, is_locked = row
        held = {k for (k,) in bind.execute(text(
            "SELECT p.key FROM role_permissions rp JOIN permissions p ON p.id = rp.permission_id WHERE rp.role_id = :r"
        ), {"r": role_id}).fetchall()}
        assigned = bind.execute(text("SELECT COUNT(*) FROM user_roles WHERE role_id = :r"), {"r": role_id}).scalar()
        unchanged = (role_name, role_desc, area, bool(is_locked), held) == (name, desc, 'apps', False, set(keys))
        if unchanged and not assigned:
            remove.append(role_id)
        else:
            kept.append(role_name)
    if kept:
        raise RuntimeError(
            "0099_suggested_app_roles downgrade stopped: the suggested role(s) "
            + ", ".join(f"'{n}'" for n in sorted(kept))
            + " were changed or are held by someone. Remove them from every user and delete them, then run it "
            "again. Nothing was changed."
        )
    for role_id in remove:
        bind.execute(text("DELETE FROM role_permissions WHERE role_id = :r"), {"r": role_id})
        bind.execute(text("DELETE FROM roles WHERE id = :r"), {"r": role_id})
