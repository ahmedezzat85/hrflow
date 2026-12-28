"""What the clients module offers. Other modules import only this (tools/check_boundaries.py)."""
from app.clients.routes import router
from app.clients.search import find_clients, mark_opened
from app.clients.similar import find_similar

__all__ = ["find_clients", "find_similar", "mark_opened", "router"]
