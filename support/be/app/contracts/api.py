"""What the contracts module offers. Other modules and app/main.py import only this (tools/check_boundaries.py)."""
from app.contracts.line_guard import LineGuard

__all__ = ["LineGuard"]
