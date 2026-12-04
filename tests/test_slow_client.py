"""Clients that are slow to send a request.

`app/body_limit.py` bounds a request body in SIZE (64 KB, 413) and in TIME: the whole body must arrive within REQUEST_BODY_TIMEOUT_SECONDS
or the answer is 408 and no route, and so no model call, ever runs. It is one deadline for the complete body, so trickled bytes cannot keep
extending it. A client that stalls while sending the request HEADERS never reaches the application: only the server or a reverse proxy can
end that connection, and docs/DEPLOYMENT.md says so. These tests pin both halves, against the ASGI app and against a real Uvicorn server.
"""

from __future__ import annotations

import asyncio
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from pydantic import ValidationError

from app.config import Settings
from app.main import create_app
from tests.test_body_limit import OK_JSON
from tests.test_service import FakeGateway

ROOT = Path(__file__).resolve().parent.parent


def _app(timeout: float):
    settings = Settings(
        _env_file=None, GEMINI_API_KEY="k" * 20, cache_ttl_seconds=0, rate_limit_per_minute=600, request_body_timeout_seconds=timeout
    )
    gateway = FakeGateway()
    return create_app(settings, gateway), gateway


def _scope(path: str, method: str = "POST") -> dict:
    return {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [(b"content-type", b"application/json")],
        "client": ("127.0.0.1", 5000),
        "server": ("testserver", 80),
    }


def _answer(sent: list[dict]) -> tuple[int, dict[str, str], bytes]:
    start = next(m for m in sent if m["type"] == "http.response.start")
    headers = {k.decode().lower(): v.decode() for k, v in start["headers"]}
    return start["status"], headers, b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")


async def _drive(app, path: str, receive, method: str = "POST") -> list[dict]:
    sent: list[dict] = []

    async def send(message):
        sent.append(message)

    await asyncio.wait_for(app(_scope(path, method), receive, send), timeout=10)
    return sent


def _stalls_after(chunks: list[bytes]):
    """A client that sends these chunks and then goes silent for ever."""
    pending = [{"type": "http.request", "body": c, "more_body": True} for c in chunks]

    async def receive():
        if pending:
            return pending.pop(0)
        await asyncio.sleep(3600)

    return receive


def _complete(body: bytes):
    """A client that sends its whole body at once and then simply waits for the answer."""
    queue = [{"type": "http.request", "body": body, "more_body": False}]

    async def receive():
        if queue:
            return queue.pop(0)
        await asyncio.sleep(3600)

    return receive


@pytest.mark.parametrize("path", ["/api/quantum", "/api/assess/ecommerce", "/api/report"])
async def test_a_body_that_never_finishes_is_answered_408_and_runs_no_route_and_no_model(path):
    app, gateway = _app(0.3)
    started = time.monotonic()
    status, headers, body = _answer(await _drive(app, path, _stalls_after([b"{"])))
    assert status == 408 and b"http_408" in body and b"took too long" in body
    assert 0.25 <= time.monotonic() - started < 3
    assert gateway.calls == [], "no model call for a request that was never complete"
    assert headers["connection"] == "close"
    assert "default-src 'self'" in headers["content-security-policy"] and headers["x-content-type-options"] == "nosniff"
    assert headers["cache-control"] == "no-store" and headers["x-request-id"]


async def test_trickling_bytes_does_not_extend_the_deadline_because_it_covers_the_whole_body():
    app, gateway = _app(0.5)
    served = []

    async def receive():
        await asyncio.sleep(0.1)  # always "making progress": a per-gap timeout would never fire
        served.append(1)
        return {"type": "http.request", "body": b" ", "more_body": True}

    started = time.monotonic()
    status, *_ = _answer(await _drive(app, "/api/assess/ecommerce", receive))
    assert status == 408 and gateway.calls == []
    assert time.monotonic() - started < 3 and 2 <= len(served) <= 8


async def test_a_slow_body_that_arrives_in_time_is_served_normally():
    app, gateway = _app(5.0)
    chunks = [OK_JSON[:10], OK_JSON[10:20], OK_JSON[20:]]

    async def receive():
        if chunks:
            await asyncio.sleep(0.05)
            body = chunks.pop(0)
            return {"type": "http.request", "body": body, "more_body": bool(chunks)}
        await asyncio.sleep(3600)

    status, _, body = _answer(await _drive(app, "/api/assess/ecommerce", receive))
    assert status == 200 and b"assessment" in body and len(gateway.calls) == 1


async def test_the_deadline_never_limits_how_long_the_response_may_take():
    """The timer covers reading the body only: a model call far longer than it must still be answered."""
    app, gateway = _app(0.2)
    gateway.delay = 0.8
    status, *_ = _answer(await _drive(app, "/api/assess/ecommerce", _complete(OK_JSON)))
    assert status == 200 and len(gateway.calls) == 1


async def test_a_client_that_disconnects_before_the_deadline_gets_no_answer_and_runs_nothing():
    app, gateway = _app(5.0)
    messages = [{"type": "http.request", "body": b"{", "more_body": True}, {"type": "http.disconnect"}]

    async def receive():
        return messages.pop(0) if messages else {"type": "http.disconnect"}

    assert await _drive(app, "/api/quantum", receive) == [] and gateway.calls == []


async def test_cancelling_a_waiting_request_is_not_turned_into_a_408():
    app, gateway = _app(30.0)
    sent: list[dict] = []

    async def send(message):
        sent.append(message)

    task = asyncio.create_task(app(_scope("/api/quantum"), _stalls_after([b"{"]), send))
    await asyncio.sleep(0.2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert sent == [] and gateway.calls == []


async def test_requests_without_a_body_are_not_affected_by_a_tiny_deadline():
    app, _ = _app(0.05)
    status, *_ = _answer(await _drive(app, "/api/health", _complete(b""), method="GET"))
    assert status == 200


def test_the_default_deadline_is_fifteen_seconds_and_nonsense_is_refused():
    assert Settings(_env_file=None).request_body_timeout_seconds == 15.0
    assert Settings(_env_file=None, REQUEST_BODY_TIMEOUT_SECONDS="2.5").request_body_timeout_seconds == 2.5
    for bad in (0, -1, 301):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, request_body_timeout_seconds=bad)


# ---------------------------------------------------------------- a real server and a real socket


@pytest.fixture(scope="module")
def live_port():
    app, _ = _app(0.5)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning", lifespan="off"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    assert server.started, "uvicorn did not start"
    yield server.servers[0].sockets[0].getsockname()[1]
    server.should_exit = True
    thread.join(timeout=10)


def _send_and_wait(port: int, payload: bytes, wait: float) -> bytes:
    """Send bytes, then stay silent; return whatever the server says within `wait` seconds (empty if it says nothing)."""
    with socket.create_connection(("127.0.0.1", port), timeout=10) as sock:
        sock.sendall(payload)
        sock.settimeout(wait)
        received = bytearray()
        try:
            while True:
                data = sock.recv(65536)
                if not data:
                    break
                received.extend(data)
        except (TimeoutError, OSError):
            pass
        return bytes(received)


def test_a_real_server_ends_a_stalled_upload_with_408(live_port):
    head = b"POST /api/assess/ecommerce HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\nContent-Length: 500\r\n\r\n{"
    answer = _send_and_wait(live_port, head, wait=5)
    assert answer.startswith(b"HTTP/1.1 408"), answer[:80]
    assert b"http_408" in answer and b"connection: close" in answer.lower()


def test_a_client_that_stalls_in_the_headers_is_not_ended_by_the_application_which_is_why_a_proxy_is_still_required(live_port):
    """States the remaining limit: the application is not called until the headers are complete, so its deadline cannot start."""
    answer = _send_and_wait(live_port, b"POST /api/quantum HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Le", wait=1.5)
    assert answer == b""


def test_the_deployment_document_covers_every_required_protection_and_does_not_claim_they_exist():
    text = " ".join((ROOT / "docs" / "DEPLOYMENT.md").read_text(encoding="utf-8").split()).lower()
    for needle in (
        "request-header timeout",
        "request-body read timeout",
        "request_body_timeout_seconds",
        "connection limits",
        "reverse proxy",
        "does not replace infrastructure-level protection",
        "slow-client",
        "not production-hardened",
        "no option for a request-header read timeout",
        "none of the infrastructure protections below is implemented here",
        "none of these checks has been performed against a deployed environment",
    ):
        assert needle in text, needle
    assert "production-ready" not in text.replace("not production-ready", "")


def test_the_readme_and_architecture_point_to_the_deployment_limits():
    readme = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
    arch = " ".join((ROOT / "docs" / "ARCHITECTURE.md").read_text(encoding="utf-8").split())
    for text in (readme, arch):
        assert "DEPLOYMENT.md" in text
        assert "slow" in text.lower()
