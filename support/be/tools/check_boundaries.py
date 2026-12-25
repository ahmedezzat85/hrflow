"""Module boundary check for the Support service (BASE-2). Run: python -m tools.check_boundaries

Rules (AGENTS.md, Support Service; architecture plan, section 2):
1. A module never imports another module's tables or internals. Across modules only `app.<module>.api` is allowed.
2. `desk` may call `contracts`; `contracts` never calls `desk`; both may call `clients`; `clients` calls neither.
3. `service` (what the whole service shares) never imports a module, so the modules can be split out later.
4. `libs/platform_kit` never imports the Support service or HRFlow.
5. HRFlow (`be/`) and the Support service never import each other.
"""
import ast
import os
import sys
from dataclasses import dataclass

BE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_ROOT = os.path.dirname(os.path.dirname(BE_ROOT))

MODULES = ("clients", "contracts", "desk")
# Which modules each module may call (through their api only).
MAY_CALL = {"clients": set(), "contracts": {"clients"}, "desk": {"clients", "contracts"}, "service": set()}


def _hrflow_names(repo_root: str = REPO_ROOT) -> set[str]:
    """HRFlow's top-level packages and modules (be/ is run as the import root), which the Support service and
    platform_kit must never import."""
    be = os.path.join(repo_root, "be")
    if not os.path.isdir(be):
        return set()
    names = set()
    for entry in os.listdir(be):
        full = os.path.join(be, entry)
        if entry.endswith(".py"):
            names.add(entry[:-3])
        elif os.path.isdir(full) and os.path.exists(os.path.join(full, "__init__.py")):
            names.add(entry)
    return names


HRFLOW_NAMES = _hrflow_names()


@dataclass(frozen=True)
class Violation:
    path: str
    line: int
    message: str

    def __str__(self) -> str:
        return f"{os.path.relpath(self.path, REPO_ROOT)}:{self.line}: {self.message}"


def _imports(path: str):
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), filename=path)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            # "from app.clients import api" -> "app.clients.api"; "from app import desk" -> "app.desk"
            for alias in node.names:
                yield node.lineno, f"{node.module}.{alias.name}"
        elif isinstance(node, ast.ImportFrom) and node.level > 0:
            yield node.lineno, "." * node.level + (node.module or "")


def _python_files(root: str):
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in {"__pycache__", "node_modules", ".venv", "venv"}]
        for name in files:
            if name.endswith(".py"):
                yield os.path.join(folder, name)


def check_support_app(app_root: str) -> list[Violation]:
    found = []
    for path in _python_files(app_root):
        rel = os.path.relpath(path, app_root).split(os.sep)
        owner = rel[0] if len(rel) > 1 else None  # None: app/main.py, app/config.py and similar
        for line, name in _imports(path):
            if name.startswith(".."):
                found.append(Violation(path, line, f"relative import '{name}' may cross a module; use 'app.<module>.api'"))
                continue
            parts = name.split(".")
            if parts[0] in HRFLOW_NAMES or parts[0] == "be":
                found.append(Violation(path, line, f"imports HRFlow ('{name}'); use /internal/v1 or messages"))
                continue
            if parts[0] != "app" or len(parts) < 2 or parts[1] not in MAY_CALL:
                continue
            target = parts[1]
            if owner is None or target == owner:
                continue
            if owner == "service":
                found.append(Violation(path, line, f"'service' must not import the '{target}' module"))
            elif target == "service":
                continue
            elif target not in MAY_CALL.get(owner, set()):
                found.append(Violation(path, line, f"'{owner}' must not call '{target}'"))
            elif len(parts) < 3 or parts[2] != "api":
                found.append(Violation(path, line, f"'{owner}' may use only 'app.{target}.api', not '{name}'"))
    return found


def check_not_importing(root: str, forbidden: set[str], label: str) -> list[Violation]:
    found = []
    for path in _python_files(root):
        if os.sep + "tests" + os.sep in path:
            continue
        for line, name in _imports(path):
            if name.split(".")[0] in forbidden:
                found.append(Violation(path, line, f"{label} must not import '{name}'"))
    return found


def check_repository(repo_root: str = REPO_ROOT) -> list[Violation]:
    found = check_support_app(os.path.join(repo_root, "support", "be", "app"))
    kit = os.path.join(repo_root, "libs", "platform_kit", "platform_kit")
    found += check_not_importing(kit, {"app", "be"} | HRFLOW_NAMES, "platform_kit")
    be = os.path.join(repo_root, "be")
    if os.path.isdir(be):
        found += check_not_importing(be, {"app", "support"}, "HRFlow")
    return found


def check_table_schemas(owners: dict[str, str], schemas: dict[str, str | None]) -> list[str]:
    """Each table lives in the schema named after the module that defines it."""
    problems = []
    for table, owner in sorted(owners.items()):
        if schemas.get(table) != owner:
            problems.append(f"table {table} is defined in '{owner}' but lives in schema '{schemas.get(table)}'")
    return problems


def check_support_tables() -> list[str]:
    sys.path.insert(0, BE_ROOT)
    from app.db import Base
    from app.registry import load_all_models, table_owners

    load_all_models()
    schemas = {t.fullname: t.schema for t in Base.metadata.tables.values()}
    return check_table_schemas(table_owners(Base), schemas)


def main() -> int:
    found = check_repository()
    for problem in check_support_tables():
        print(problem)
        found.append(problem)
    for v in found:
        print(v)
    if found:
        print(f"{len(found)} module boundary violation(s)", file=sys.stderr)
        return 1
    print("Module boundaries: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
