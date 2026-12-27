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
    "files, support, boundaries, stack, frontend",
    [
        (["docs/platform/implementation-status.md", "AGENTS.md", "support/README.md"], "false", "false", "false", "false"),
        (["support/be/app/main.py"], "true", "true", "true", "true"),
        (["support/fe/src/desk/main.ts"], "true", "true", "true", "true"),
        (["support/fe/README.md"], "false", "false", "false", "false"),
        (["libs/platform_kit/platform_kit/db.py", "docs/x.md"], "true", "true", "true", "true"),
        (["be/finance/models.py"], "false", "true", "false", "false"),
        (["deploy/test/compose.yml"], "false", "false", "true", "false"),
        (["fe/src/app.js"], "false", "false", "false", "false"),
        (["fe/src/styles/tokens.css"], "false", "false", "false", "true"),
        (["be/platform_link/link.py"], "false", "true", "true", "false"),
        (["be/migrations/versions/0094_platform_link_tables.py"], "false", "true", "true", "false"),
        (["be/google_oauth.py"], "false", "true", "true", "false"),
        (["be/routers/auth.py"], "false", "true", "true", "false"),
        (["fe/api.js"], "false", "false", "true", "false"),
        (["deploy/prod/Dockerfile.web"], "false", "false", "true", "false"),
        (["deploy/test/browser/sign-in.spec.js"], "false", "false", "true", "false"),
    ],
)
def test_which_checks_run(files, support, boundaries, stack, frontend):
    assert _decide(*files) == {"support": support, "boundaries": boundaries, "stack": stack, "frontend": frontend}


def test_pipeline_never_uses_the_production_runner():
    with open(WORKFLOW, encoding="utf-8") as fh:
        lines = [l for l in fh if l.strip().startswith("runs-on:")]
    assert lines and all(l.split(":", 1)[1].strip() == "ubuntu-latest" for l in lines)
