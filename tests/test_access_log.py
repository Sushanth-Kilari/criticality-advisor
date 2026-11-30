"""Uvicorn's access log prints the full URL including the query string. A secret a client puts in a URL would be written to a log that this
application's secret filter does not cover. The application strips query strings from that log itself; this is tested against a REAL uvicorn
process, because the failure was found by running one."""

from __future__ import annotations

import logging
import os
import secrets
import socket
import string
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

from app.observability import AccessLogQueryFilter, protect_uvicorn_access_log

ROOT = Path(__file__).resolve().parent.parent


def _record(args):
    return logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d', args, None)


def test_the_filter_removes_the_query_string_and_leaves_other_records_alone():
    record = _record(("127.0.0.1:5", "GET", "/api/health?api_key=SECRET&x=1", "1.1", 200))
    assert AccessLogQueryFilter().filter(record) is True
    line = record.getMessage()
    assert "SECRET" not in line and "/api/health?[query string removed]" in line and "200" in line
    plain = _record(("127.0.0.1:5", "GET", "/api/health", "1.1", 200))
    AccessLogQueryFilter().filter(plain)
    assert "/api/health" in plain.getMessage() and "[query string removed]" not in plain.getMessage()
    odd = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, "plain message", None, None)
    assert AccessLogQueryFilter().filter(odd) is True and odd.getMessage() == "plain message"


def test_the_application_installs_the_filter_once():
    protect_uvicorn_access_log()
    protect_uvicorn_access_log()
    assert sum(isinstance(f, AccessLogQueryFilter) for f in logging.getLogger("uvicorn.access").filters) == 1


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_a_real_uvicorn_process_does_not_write_a_client_supplied_secret_to_its_access_log(tmp_path):
    port = _free_port()
    log_file = tmp_path / "uvicorn.log"
    fake_key = "AIza" + "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(35))
    # the child inherits the normal environment (a minimal one leaves Windows variables such as SystemDrive unset, which made Windows write a
    # literal "%SystemDrive%" directory into the repository), minus anything that could configure a key or a token for it
    env = {k: v for k, v in os.environ.items() if k not in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "API_ACCESS_TOKEN")}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    with log_file.open("w", encoding="utf-8") as out:
        proc = subprocess.Popen(  # noqa: S603 - fixed arguments, no user input
            [sys.executable, "-B", "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=ROOT,
            env=env,
            stdout=out,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 40
            while time.monotonic() < deadline:
                try:
                    urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2).read()
                    break
                except OSError:
                    time.sleep(0.3)
            else:
                pytest.fail("uvicorn did not start")
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health?api_key={fake_key}&token=abc", timeout=5).read()
            time.sleep(0.5)
        finally:
            proc.terminate()
            proc.wait(timeout=15)
    logged = log_file.read_text(encoding="utf-8", errors="replace")
    assert "GET /api/health" in logged, "the access log line must still be written"
    assert fake_key not in logged and "token=abc" not in logged
    assert "[query string removed]" in logged
