"""Database sessions. Every session the service makes writes audit rows in the same transaction as the change."""
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

from app.service import audit


def make_session_factory(engine: Engine) -> sessionmaker:
    factory = sessionmaker(bind=engine, class_=audit.AuditedSession, autoflush=False, expire_on_commit=False)
    audit.install(factory)
    return factory
