"""A test that reloads config.py must not leave later tests with two Config classes (conftest's
_keep_one_config). Checked in a child pytest with a fixed order, so random ordering can't hide it. The child runs
in its own directory under its own worker name, so its test database never touches this process's one."""
import os
import subprocess
import sys


def test_a_config_reload_does_not_leak_into_the_next_test(tmp_path):
    be = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env = {k: v for k, v in os.environ.items() if k != "PYTEST_ADDOPTS"}
    env["PYTEST_XDIST_WORKER"] = "reload-order-check"
    env["PYTHONPATH"] = os.pathsep.join(p for p in (be, env.get("PYTHONPATH", "")) if p)
    out = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:randomly", "-p", "no:xdist",
                          "-p", "no:cacheprovider", "--rootdir", be, "-c", os.path.join(be, "pytest.ini"),
                          os.path.join(be, "tests", "order_checks", "reload_then_read.py")],
                         cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stdout[-2000:]
    assert "2 passed" in out.stdout
