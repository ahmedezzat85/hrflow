"""What the clients module offers. Other modules import only this (tools/check_boundaries.py)."""
from app.clients.routes import router
from app.clients.search import find_clients, mark_opened

__all__ = ["find_clients", "mark_opened", "router"]
