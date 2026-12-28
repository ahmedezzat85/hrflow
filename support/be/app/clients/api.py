"""What the clients module offers. Other modules import only this (tools/check_boundaries.py)."""
from app.clients.product_routes import router as product_router
from app.clients.record_routes import router as record_router
from app.clients.routes import router
from app.clients.search import find_clients, mark_opened
from app.clients.similar import find_similar

__all__ = ["find_clients", "find_similar", "mark_opened", "product_router", "record_router", "router"]
