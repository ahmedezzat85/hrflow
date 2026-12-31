"""The desk receives no messages of its own. Loaded by app.registry.load_message_handlers, so that every process that
applies messages also tells the desk when paid work may start (app/desk/offers.py)."""
from app.desk import offers  # noqa: F401
