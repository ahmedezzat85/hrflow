"""A test that reloads config.py must not leave later tests with two Config classes (conftest's
_keep_one_config). Checked in a child pytest with a fixed order, so random ordering can't hide it."""
import os
import subprocess
import sys


def test_a_config_reload_does_not_leak_into_the_next_test():
    be = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:randomly", "-p", "no:xdist", "-p", "no:cacheprovider",
                          "tests/order_checks/reload_then_read.py", "--rootdir", be, "-c", os.path.join(be, "pytest.ini")],
                         cwd=be, capture_output=True, text=True)
    assert out.returncode == 0, out.stdout[-2000:]
    assert "2 passed" in out.stdout
