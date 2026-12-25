"""Database access. Each module keeps its tables in its own PostgreSQL schema (architecture plan, section 2)."""
from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

# One schema per module. "service" holds what the whole service shares: sessions, outbox, inbox, audit.
MODULE_SCHEMAS = ("clients", "contracts", "desk", "service")

NAMING = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)
