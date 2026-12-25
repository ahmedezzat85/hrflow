"""Database engine set-up shared by the services."""
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine


def make_engine(url: str, *, pool_size: int = 5, max_overflow: int = 5, application_name: str = "") -> Engine:
    """PostgreSQL engine with connection checks; `application_name` shows which service holds a connection."""
    connect_args = {"application_name": application_name} if application_name else {}
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_recycle=1800,
        connect_args=connect_args,
    )
