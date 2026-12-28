"""What the clients module offers. Other modules import only this (tools/check_boundaries.py)."""
from app.clients.changing import UnknownClient
from app.clients.cover_lines import CoverLine, cover_lines
from app.clients.guard import Line, set_guard, site_time_zones
from app.clients.guard import Refused as ProductRefused
from app.clients.places import Place, client_names, places
from app.clients.product_lines import line_for
from app.clients.product_routes import router as product_router
from app.clients.record_routes import router as record_router
from app.clients.records import RecordChanged
from app.clients.records import lock as lock_client
from app.clients.routes import router
from app.clients.search import find_clients, ids_matching, mark_opened
from app.clients.similar import find_similar

__all__ = ["CoverLine", "Line", "Place", "ProductRefused", "RecordChanged", "UnknownClient", "client_names",
           "cover_lines", "find_clients", "find_similar", "ids_matching",
           "line_for", "lock_client", "mark_opened", "places",
           "product_router", "record_router", "router", "set_guard", "site_time_zones"]
