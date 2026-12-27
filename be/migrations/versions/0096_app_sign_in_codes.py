"""0096_app_sign_in_codes

Platform plan, SIGN-2c. Two new, empty tables for signing in to company services, nothing existing changes:
- app_sign_in_codes: one-time codes (only their SHA-256), the person, the HRFlow session, the return address, the
  PKCE challenge, the expiry, when it was used and the grant that use made.
- app_grants: what a code gave a service: the person, the HRFlow session, the service, the SHA-256 of the renewal
  credential and when the grant ended.
On a brand-new database migration 0013 has already created them from the models, so each is created only if
missing. They stay empty while PLATFORM_LINK_ENABLED is off.

Revision ID: 0096_app_sign_in_codes
Revises: 0095_user_public_id
Create Date: 2026-12-27
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0096_app_sign_in_codes'
down_revision: Union[str, None] = '0095_user_public_id'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    if 'app_sign_in_codes' not in existing:
        op.create_table(
            'app_sign_in_codes',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('code_hash', sa.String(64), nullable=False, unique=True),
            sa.Column('service', sa.String(32), nullable=False),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
            sa.Column('auth_session_id', sa.String(32), sa.ForeignKey('auth_sessions.id', ondelete='CASCADE'),
                      nullable=False),
            sa.Column('redirect_uri', sa.String(500), nullable=False),
            sa.Column('code_challenge', sa.String(128), nullable=False),
            sa.Column('code_challenge_method', sa.String(10), nullable=False),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('expires_at', sa.DateTime(), nullable=False),
            sa.Column('used_at', sa.DateTime(), nullable=True),
            sa.Column('grant_id', sa.String(36), nullable=True),
        )
        op.create_index('ix_app_sign_in_codes_user_id', 'app_sign_in_codes', ['user_id'])
        op.create_index('ix_app_sign_in_codes_auth_session_id', 'app_sign_in_codes', ['auth_session_id'])
    if 'app_grants' not in existing:
        op.create_table(
            'app_grants',
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
            sa.Column('auth_session_id', sa.String(32), sa.ForeignKey('auth_sessions.id', ondelete='CASCADE'),
                      nullable=False),
            sa.Column('service', sa.String(32), nullable=False),
            sa.Column('renewal_hash', sa.String(64), nullable=False, unique=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('ended_at', sa.DateTime(), nullable=True),
        )
        op.create_index('ix_app_grants_user_id', 'app_grants', ['user_id'])
        op.create_index('ix_app_grants_auth_session_id', 'app_grants', ['auth_session_id'])


def downgrade() -> None:
    op.drop_table('app_grants')
    op.drop_table('app_sign_in_codes')
