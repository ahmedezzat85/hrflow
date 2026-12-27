"""Writes the browser API's OpenAPI schema (paths under /api only) for the generated client in support/fe.

Run: python -m tools.export_openapi ../fe/openapi.json   (or with no argument, to print it)

The service itself publishes no schema (openapi_url=None); this builds it offline, without a database or keys.
/internal is left out: browsers never call it.
"""
import json
import sys

from sqlalchemy import create_engine

from app.config import Settings
from app.main import create_app

BROWSER_PREFIX = "/api/"


def browser_schema() -> dict:
    settings = Settings(environment="development", database_url="", migration_database_url="", app_role="unused",
                        public_origin="https://support.invalid")
    # Never connects: the engine is only needed to build the app.
    app = create_app(settings, create_engine("postgresql://unused@localhost/unused"), pages_dir=None)
    schema = app.openapi()
    schema["paths"] = {p: v for p, v in schema["paths"].items() if p.startswith(BROWSER_PREFIX)}
    return schema


def render() -> str:
    return json.dumps(browser_schema(), indent=2, sort_keys=True) + "\n"


def main(argv: list[str]) -> int:
    text = render()
    if len(argv) > 1:
        with open(argv[1], "w", encoding="utf-8") as fh:
            fh.write(text)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
