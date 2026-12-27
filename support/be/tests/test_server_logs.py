"""Logs written by a real uvicorn process go through the redacting handler, and its access log is off."""
import json
import os
import pathlib
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

BE = pathlib.Path(__file__).resolve().parents[1]
START_TIMEOUT = 60


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _get(url: str, headers: dict | None = None) -> int:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=5) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def test_a_real_uvicorn_process_logs_only_redacted_json():
    port = _free_port()
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "tests.servers.failing_app:app_factory", "--factory",
         "--host", "127.0.0.1", "--port", str(port)],
        cwd=BE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        env={**os.environ, "PYTHONUNBUFFERED": "1"},
    )
    try:
        base = f"http://127.0.0.1:{port}"
        # A fresh process imports the whole app; on a busy machine (a full parallel run) that can take a while.
        deadline = time.monotonic() + START_TIMEOUT
        while True:
            try:
                if _get(f"{base}/api/health") == 200:
                    break
            except OSError:
                pass
            if proc.poll() is not None:
                raise AssertionError(f"uvicorn stopped with code {proc.returncode}")
            if time.monotonic() > deadline:
                raise AssertionError(f"uvicorn did not start within {START_TIMEOUT} seconds")
            time.sleep(0.1)
        assert _get(f"{base}/api/health?code=SIGNIN1234&email=jane.doe@example.com") == 200
        assert _get(f"{base}/api/fail?access_token=abc123xyz", {"X-Correlation-Id": "trace-fail-0001"}) == 500
        time.sleep(0.5)
    finally:
        proc.terminate()
        out, _ = proc.communicate(timeout=10)

    lines = [l for l in out.splitlines() if l.strip()]
    assert lines, "the server wrote nothing"
    entries = []
    for line in lines:
        try:
            entries.append(json.loads(line))
        except ValueError:
            raise AssertionError(f"a line bypassed the JSON handler: {line[:120]}")
    for secret in ("SIGNIN1234", "jane.doe", "abc123xyz", "Jane Example"):
        assert secret not in out, secret
    assert not any(e["logger"] == "uvicorn.access" for e in entries)
    requests = [e for e in entries if e.get("event") == "request"]
    assert {e["path"] for e in requests} >= {"/api/health", "/api/fail"}
    failures = [e for e in entries if "error" in e]
    assert len(failures) == 1, "the error must be logged once"
    assert failures[0]["correlation_id"] == "trace-fail-0001" and failures[0]["event"] == "unexpected_error"
    assert failures[0]["path"] == "/api/fail" and "ValueError: [message hidden]" in failures[0]["error"]
    assert any(e["logger"] == "uvicorn.error" and "Uvicorn running" in e["message"] for e in entries)
