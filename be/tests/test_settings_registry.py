"""The settings registry (config/settings.toml) matches the code, and its tool (tools/envreg.py) is safe to use."""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import envreg  # noqa: E402

REGISTRY = """
[environments.dev]
about = "Development"
file = ".env"
template = ".env.example"

[environments.live]
about = "Live"
template = ".env.live.example"

[groups]
app = "App"
other = "Other"

[scan]
python = ["app/*.py"]

[[scan.patterns]]
files = ["compose.yml"]
find = '\\$\\{([A-Z_]+)'

[settings.PORT]
group = "app"
about = "Port"
environments = ["dev", "live"]
type = "number"
default = "80"

[settings.APP_KEY]
group = "app"
about = "Signs things"
environments = ["dev", "live"]
required = ["dev", "live"]
secret = true
generate = "random"
"""


@pytest.fixture
def project(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for name, text in {
        "config/settings.toml": REGISTRY,
        "app/main.py": 'import os\nos.getenv("APP_KEY")\n',
        "compose.yml": "ports: ${PORT}\n",
        ".gitignore": ".env\n",
    }.items():
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    assert run(tmp_path, "templates") == 0
    return tmp_path


def run(project, *args):
    return envreg.main(["--registry", str(project / "config" / "settings.toml"), *args])


def test_hrflow_code_compose_registry_and_templates_agree(capsys):
    assert envreg.main(["verify"]) == 0, capsys.readouterr().err


def test_verify_finds_settings_nobody_registered(project, capsys):
    assert run(project, "verify") == 0
    (project / "app" / "more.py").write_text(
        'import os\nfrom os import environ, getenv\n'
        'os.getenv("ONE"); getenv("TWO"); os.environ["THREE"]; environ.get("FOUR"); os.environ.get(\n  "FIVE", "x")\n'
        'os.environ["ONLY_WRITTEN"] = "x"\n', encoding="utf-8")
    (project / "compose.yml").write_text("ports: ${PORT} ${SIX}\n", encoding="utf-8")
    assert run(project, "verify") == 1
    err = capsys.readouterr().err
    assert all(f"uses {name}," in err for name in ("ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX"))
    assert "ONLY_WRITTEN" not in err


def test_verify_finds_hidden_names_unused_settings_and_edited_templates(project, capsys):
    (project / "app" / "main.py").write_text('import os\nname = "X"\nos.getenv(name)\n', encoding="utf-8")
    (project / ".env.example").write_text("PORT=81\n", encoding="utf-8")
    assert run(project, "verify") == 1
    err = capsys.readouterr().err
    assert "app/main.py:3" in err
    assert "APP_KEY is registered, but nothing uses it" in err
    assert ".env.example does not match" in err


def test_registry_never_holds_a_real_secret(project, capsys):
    path = project / "config" / "settings.toml"
    path.write_text(REGISTRY + 'values.dev = "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822c"\n', encoding="utf-8")
    assert run(project, "verify") == 1
    err = capsys.readouterr().err
    assert "real secret" in err and "9f86d081" not in err


def test_init_makes_the_file_and_later_adds_only_what_is_new(project, capsys):
    assert run(project, "init", "dev") == 0
    env = project / ".env"
    first = envreg.read_env(env)
    assert first["PORT"] == "80" and len(first["APP_KEY"]) == 64
    assert run(project, "check", "dev") == 0

    env.write_text(env.read_text(encoding="utf-8").replace("PORT=80", "PORT=9000"), encoding="utf-8")
    (project / "app" / "main.py").write_text('import os\nos.getenv("APP_KEY"), os.getenv("COLOUR"), os.getenv("OLD_DATA_KEY")\n', encoding="utf-8")
    assert run(project, "add", "COLOUR", "--about", "Colour", "--default", "blue") == 0
    assert run(project, "add", "OLD_DATA_KEY", "--about", "Optional key", "--generate", "fernet") == 0
    assert run(project, "verify") == 0
    assert run(project, "init", "dev") == 0
    # What was there is unchanged, and an optional key is not switched on in a file that is already in use.
    assert envreg.read_env(env) == {**first, "PORT": "9000", "COLOUR": "blue", "OLD_DATA_KEY": ""}
    out = capsys.readouterr()
    assert first["APP_KEY"] not in out.out + out.err


def test_init_refuses_a_file_that_git_would_commit(project, capsys):
    assert run(project, "init", "live", "--file", str(project / "live.txt")) == 1
    assert not (project / "live.txt").exists()
    assert "not ignored by Git" in capsys.readouterr().err


def test_check_names_problems_without_values(project, tmp_path_factory, capsys):
    other = tmp_path_factory.mktemp("elsewhere") / "live.env"
    other.write_text("PORT=80 # usual\nAPP_KEY='same-private-value'\n", encoding="utf-8")
    assert run(project, "check", "live", "--file", str(other)) == 0
    (project / ".env").write_text("PORT=private-text\nAPP_KEY=same-private-value\nTYPO=private-typo\n", encoding="utf-8")
    assert run(project, "check", "dev", "--different-from", str(other)) == 1
    out = capsys.readouterr()
    assert "PORT: must be a number" in out.err
    assert "TYPO: not in the registry" in out.err
    assert "APP_KEY: the same secret is used in" in out.err
    assert "private-" not in out.out + out.err.replace(str(other), "")
    (project / ".env").write_text("PORT=80\nAPP_KEY=\n", encoding="utf-8")
    assert run(project, "check", "dev") == 1
    assert "APP_KEY: needs a value" in capsys.readouterr().err


def test_add_that_is_not_valid_changes_nothing(project):
    path = project / "config" / "settings.toml"
    before = path.read_text(encoding="utf-8")
    assert run(project, "add", "lower_case", "--about", "x") == 1
    assert run(project, "add", "PORT", "--about", "again") == 1
    assert path.read_text(encoding="utf-8") == before
