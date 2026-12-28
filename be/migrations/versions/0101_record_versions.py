"""0101_record_versions

Platform plan, MSG-3a. What HRFlow needs to tell other services about its products, staff and public holidays:
- finance_products.public_id: a random UUID, the id other services know a product by. Existing products get one; on
  PostgreSQL the database also fills it for an earlier release, which does not know the column (DEP-1).
- finance_products.record_version, users.record_version: start at 1.
- holiday_list_version: one row with the version of the whole holiday list, starting at 1.
Nothing uses them yet. On a brand-new database migration 0013 has already made all of it from the models (the
users column without its rules), so each part is added only if missing and the rules are always set.

Revision ID: 0101_record_versions
Revises: 0100_user_public_id_default
Create Date: 2026-12-28
"""
import uuid
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = '0101_record_versions'
down_revision: Union[str, None] = '0100_user_public_id_default'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INDEX = 'ix_finance_products_public_id'


def _columns(table: str) -> set:
    return {c['name'] for c in sa.inspect(op.get_bind()).get_columns(table)}


def _version_column(table: str) -> None:
    if 'record_version' not in _columns(table):
        with op.batch_alter_table(table) as batch_op:
            batch_op.add_column(sa.Column('record_version', sa.Integer(), nullable=False, server_default='1'))
        return
    rows = sa.table(table, sa.column('record_version', sa.Integer))
    op.execute(rows.update().where(rows.c.record_version.is_(None)).values(record_version=1))
    with op.batch_alter_table(table) as batch_op:
        batch_op.alter_column('record_version', existing_type=sa.Integer(), nullable=False, server_default='1')


def upgrade() -> None:
    bind = op.get_bind()
    _version_column('users')
    _version_column('finance_products')

    if 'public_id' not in _columns('finance_products'):
        with op.batch_alter_table('finance_products') as batch_op:
            batch_op.add_column(sa.Column('public_id', sa.String(36), nullable=True))
    products = sa.table('finance_products', sa.column('id', sa.Integer), sa.column('public_id', sa.String))
    for (product_id,) in bind.execute(sa.select(products.c.id).where(products.c.public_id.is_(None))).fetchall():
        bind.execute(products.update().where(products.c.id == product_id).values(public_id=str(uuid.uuid4())))
    has_index = INDEX in {i['name'] for i in sa.inspect(bind).get_indexes('finance_products')}
    with op.batch_alter_table('finance_products') as batch_op:
        batch_op.alter_column('public_id', existing_type=sa.String(36), nullable=False)
        if not has_index:
            batch_op.create_index(INDEX, ['public_id'], unique=True)
    if bind.dialect.name == 'postgresql':
        op.execute("ALTER TABLE finance_products ALTER COLUMN public_id SET DEFAULT gen_random_uuid()::text")

    if 'holiday_list_version' not in sa.inspect(bind).get_table_names():
        op.create_table(
            'holiday_list_version',
            sa.Column('id', sa.Integer(), primary_key=True, autoincrement=False),
            sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
            sa.CheckConstraint('id = 1', name='ck_holiday_list_version_one_row'),
        )
    op.execute("INSERT INTO holiday_list_version (id, version) SELECT 1, 1 "
               "WHERE NOT EXISTS (SELECT 1 FROM holiday_list_version)")


def downgrade() -> None:
    op.drop_table('holiday_list_version')
    with op.batch_alter_table('finance_products') as batch_op:
        batch_op.drop_index(INDEX)
        batch_op.drop_column('record_version')
        batch_op.drop_column('public_id')
    with op.batch_alter_table('users') as batch_op:
        batch_op.drop_column('record_version')
