"""BASE-2: the module rules are checked on every pull request, and the check itself is proven to catch breaches."""
import os
import textwrap

from tools.check_boundaries import (
    check_not_importing,
    check_repository,
    check_support_app,
    check_support_tables,
    check_table_schemas,
)


def _write(root, rel, body):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(textwrap.dedent(body))


def test_repository_respects_the_module_rules():
    assert [str(v) for v in check_repository()] == []


def test_every_table_lives_in_its_module_schema():
    assert check_support_tables() == []


def test_check_catches_each_kind_of_breach(tmp_path):
    root = str(tmp_path / "app")
    _write(root, "contracts/rules.py", "from app.desk.api import open_ticket\n")          # contracts calls desk
    _write(root, "desk/work.py", "from app.contracts.models import Agreement\n")         # another module's tables
    _write(root, "desk/ok.py", "from app.contracts import api\nfrom app.clients.api import x\nfrom app.service.audit import y\n")
    _write(root, "clients/sites.py", "import app.contracts.api\n")                         # clients calls nobody
    _write(root, "service/outbox.py", "from app.desk import api\n")                         # shared code imports a module
    _write(root, "desk/rel.py", "from ..contracts import models\n")                         # relative import across modules
    _write(root, "desk/hr.py", "from finance.models import CustomerDB\n")                   # HRFlow's tables
    _write(root, "main.py", "from app.desk.api import router\n")                            # the app may wire modules

    found = sorted((os.path.relpath(v.path, root), v.message) for v in check_support_app(root))
    files = [f for f, _ in found]
    assert files == [
        "clients/sites.py",
        "contracts/rules.py",
        "desk/hr.py",
        "desk/rel.py",
        "desk/work.py",
        "service/outbox.py",
    ], found


def test_shared_library_and_hrflow_may_not_import_the_support_service(tmp_path):
    root = str(tmp_path / "kit")
    _write(root, "storage.py", "from app.service import audit\n")
    _write(root, "tests/test_x.py", "import app\n")  # tests are not shipped code
    found = check_not_importing(root, {"app"}, "platform_kit")
    assert [os.path.basename(v.path) for v in found] == ["storage.py"]


def test_table_in_the_wrong_schema_is_caught():
    owners = {"clients.client_site": "clients", "contracts.ticket": "desk", "agreement": "contracts"}
    schemas = {"clients.client_site": "clients", "contracts.ticket": "contracts", "agreement": None}
    problems = check_table_schemas(owners, schemas)
    assert len(problems) == 2
    assert any("contracts.ticket" in p for p in problems) and any("agreement" in p for p in problems)
