"""Finds what each module brings: its tables, for Alembic and the schema checks, and its message handlers."""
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


def load_message_handlers() -> None:
    """Imports `handlers.py` of every module that has one, which registers its handlers with app.service.inbox. Every
    process that applies messages calls this first."""
    for module in MODULE_SCHEMAS:
        package = importlib.import_module(f"app.{module}")
        if any(info.name == "handlers" for info in pkgutil.iter_modules(package.__path__)):
            importlib.import_module(f"app.{module}.handlers")


def table_owners(base) -> dict[str, str]:
    """Maps each table to the module that defines it: the second part of its class's import path."""
    owners = {}
    for mapper in base.registry.mappers:
        table = mapper.local_table
        owners[table.fullname] = mapper.class_.__module__.split(".")[1]
    return owners


__all__ = ["load_all_models", "load_message_handlers", "table_owners", "app"]
