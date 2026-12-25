"""Loads every module's tables onto the shared metadata, for Alembic and for the schema checks."""
import importlib
import pkgutil

import app
from app.db import MODULE_SCHEMAS


def load_all_models() -> None:
    for schema in MODULE_SCHEMAS:
        package = importlib.import_module(f"app.{schema}")
        for info in pkgutil.iter_modules(package.__path__):
            if info.name == "models" or info.name.startswith("models_"):
                importlib.import_module(f"app.{schema}.{info.name}")


def table_owners(base) -> dict[str, str]:
    """Maps each table to the module that defines it: the second part of its class's import path."""
    owners = {}
    for mapper in base.registry.mappers:
        table = mapper.local_table
        owners[table.fullname] = mapper.class_.__module__.split(".")[1]
    return owners


__all__ = ["load_all_models", "table_owners", "app"]
