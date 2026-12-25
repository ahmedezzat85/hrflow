"""BASE-3: which pull requests run the Support checks. A documentation-only change skips them."""
import os
import subprocess

import pytest

SCRIPT = os.path.join(os.path.dirname(__file__), "..", "..", "..", ".github", "scripts", "support-changes.sh")
WORKFLOW = os.path.join(os.path.dirname(__file__), "..", "..", "..", ".github", "workflows", "support-ci.yml")


def _decide(*files: str) -> dict:
    out = subprocess.run(["bash", SCRIPT], input="\n".join(files) + "\n", capture_output=True, text=True, check=True)
    return dict(line.split("=") for line in out.stdout.split())


@pytest.mark.parametrize(
    "files, support, boundaries, stack",
    [
        (["docs/platform/implementation-status.md", "AGENTS.md", "support/README.md"], "false", "false", "false"),
        (["support/be/app/main.py"], "true", "true", "true"),
        (["libs/platform_kit/platform_kit/db.py", "docs/x.md"], "true", "true", "true"),
        (["be/finance/models.py"], "false", "true", "false"),
        (["deploy/test/compose.yml"], "false", "false", "true"),
        (["fe/src/app.js"], "false", "false", "false"),
        (["be/platform_link/link.py"], "false", "true", "true"),
        (["be/migrations/versions/0094_platform_link_tables.py"], "false", "true", "true"),
    ],
)
def test_which_checks_run(files, support, boundaries, stack):
    assert _decide(*files) == {"support": support, "boundaries": boundaries, "stack": stack}


def test_pipeline_never_uses_the_production_runner():
    with open(WORKFLOW, encoding="utf-8") as fh:
        lines = [l for l in fh if l.strip().startswith("runs-on:")]
    assert lines and all(l.split(":", 1)[1].strip() == "ubuntu-latest" for l in lines)
