"""Request-size enforcement (audit 4.2): the limit is applied to the bytes actually streamed, not to a header.

The old middleware only looked at Content-Length, so a request with no Content-Length (chunked), a wrong one, or
an unparsable one was never limited. These tests drive the ASGI app directly (to control chunks and headers
exactly) and also run a real uvicorn server with genuine HTTP/1.1 chunked transfer encoding.
"""

from __future__ import annotations

import asyncio
import socket
import threading
import time

import pytest
import uvicorn

from app.config import Settings
from app.main import MAX_BODY_BYTES, create_app
from tests.test_service import FakeGateway

OK_JSON = b'{"scenario_id":"ecom-order-status"}'
CHUNK = 16 * 1024


def _app():
    settings = Settings(_env_file=None, GEMINI_API_KEY="k" * 20, cache_ttl_seconds=0, rate_limit_per_minute=600)
    gateway = FakeGateway()
    return create_app(settings, gateway), gateway


async def asgi(app, *, path="/api/assess/ecommerce", method="POST", headers=(), chunks=()):
    """Call the ASGI app with exact chunks and headers. Returns (status, headers, body, bytes_served_to_the_app).

    Faithful to a real ASGI server: a request with no body still delivers ONE empty `http.request` message (never an
    immediate `http.disconnect`), which is why an empty `chunks` means "one empty message".
    """
    sent: list[dict] = []
    queue = list(chunks) or [b""]
    served = {"bytes": 0}

    async def receive():
        if queue:
            body = queue.pop(0)
            served["bytes"] += len(body)
            return {"type": "http.request", "body": body, "more_body": bool(queue)}
        await asyncio.sleep(0)
        return {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    raw_headers = [(b"content-type", b"application/json"), *[(k.encode(), v.encode()) for k, v in headers]]
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": raw_headers,
        "client": ("127.0.0.1", 5000),
        "server": ("testserver", 80),
    }
    await app(scope, receive, send)
    start = next(m for m in sent if m["type"] == "http.response.start")
    resp_headers = {k.decode().lower(): v.decode() for k, v in start["headers"]}
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return start["status"], resp_headers, body, served["bytes"]


def padded(size: int) -> bytes:
    assert size >= len(OK_JSON)
    return OK_JSON + b" " * (size - len(OK_JSON))  # trailing whitespace keeps it valid JSON


# ---------------------------------------------------------------- the bypasses named in the audit


async def test_streamed_body_without_content_length_is_rejected_and_reading_stops_early():
    app, gateway = _app()
    status, _, _, served = await asgi(app, chunks=[b"x" * CHUNK] * 200)  # 3.2 MB, no Content-Length at all
    assert status == 413 and gateway.calls == []
    assert served <= MAX_BODY_BYTES + CHUNK, f"read {served} bytes: the oversized body was consumed instead of cut off"


async def test_content_length_smaller_than_the_real_body_is_still_limited():
    app, gateway = _app()
    status, _, _, served = await asgi(app, headers=[("content-length", "10")], chunks=[b"x" * CHUNK] * 50)
    assert status == 413 and gateway.calls == [] and served <= MAX_BODY_BYTES + CHUNK


async def test_huge_declared_content_length_is_rejected_before_the_body_is_read():
    app, gateway = _app()
    status, _, _, served = await asgi(app, headers=[("content-length", str(10**9))], chunks=[OK_JSON])
    assert status == 413 and served == 0 and gateway.calls == []


@pytest.mark.parametrize("bogus", ["abc", "-5", "1e9", ""])
async def test_unparsable_content_length_is_ignored_and_the_stream_is_limited_instead(bogus):
    app, gateway = _app()
    ok, _, _, _ = await asgi(app, headers=[("content-length", bogus)], chunks=[OK_JSON])
    assert ok == 200 and len(gateway.calls) == 1  # a normal small request still works
    status, _, _, served = await asgi(app, headers=[("content-length", bogus)], chunks=[b"x" * CHUNK] * 50)
    assert status == 413 and served <= MAX_BODY_BYTES + CHUNK


async def test_exact_limit_is_accepted_and_one_byte_more_is_rejected():
    app, _ = _app()
    status_ok, *_ = await asgi(app, chunks=[padded(MAX_BODY_BYTES)])
    status_over, *_ = await asgi(app, chunks=[padded(MAX_BODY_BYTES + 1)])
    assert status_ok == 200 and status_over == 413


async def test_the_limit_counts_all_chunks_together_not_each_chunk():
    app, _ = _app()
    pieces = [OK_JSON] + [b" " * 1000] * 80  # each tiny, 80 KB together
    status, *_ = await asgi(app, chunks=pieces)
    assert status == 413


async def test_oversized_declared_body_is_rejected_even_for_an_endpoint_that_never_reads_a_body():
    app, gateway = _app()
    status, *_ = await asgi(app, path="/api/quantum", headers=[("content-length", str(10**7))], chunks=[b"x"])
    assert status == 413 and gateway.calls == []


# ---------------------------------------------------------------- normal behaviour is preserved


async def test_normal_requests_without_content_length_work():
    app, gateway = _app()
    status, _, body, _ = await asgi(app, chunks=[OK_JSON])
    assert status == 200 and b"assessment" in body and len(gateway.calls) == 1


async def test_validation_errors_are_still_422_not_413_or_400():
    app, _ = _app()
    status, _, body, _ = await asgi(app, chunks=[b'{"task": "   "}'])
    assert status == 422 and b"invalid_input" in body


async def test_get_requests_and_unknown_routes_are_unaffected_and_use_the_error_shape():
    app, _ = _app()
    assert (await asgi(app, method="GET", path="/api/health"))[0] == 200
    status, _, body, _ = await asgi(app, method="GET", path="/api/nope")
    assert status == 404 and b'"code":"http_404"' in body.replace(b" ", b"")


async def test_security_headers_are_present_on_413_responses_too():
    app, _ = _app()
    status, headers, _, _ = await asgi(app, headers=[("content-length", str(10**9))], chunks=[OK_JSON])
    assert status == 413
    assert "default-src 'self'" in headers["content-security-policy"] and headers["x-content-type-options"] == "nosniff"
    assert headers["cache-control"] == "no-store" and headers["referrer-policy"] == "no-referrer"


# ---------------------------------------------------------------- a real server, real chunked transfer encoding


@pytest.fixture(scope="module")
def live_port():
    app, _ = _app()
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


def chunked_post(port: int, chunks: list[bytes], path: str = "/api/assess/ecommerce") -> int:
    """POST with Transfer-Encoding: chunked (no Content-Length) over a raw socket; returns the HTTP status."""
    sock = socket.create_connection(("127.0.0.1", port), timeout=10)
    received = bytearray()

    def drain(wait: float) -> bool:
        """Read whatever the server has sent so far. False once the connection is closed or reset."""
        sock.settimeout(wait)
        try:
            data = sock.recv(65536)
        except TimeoutError:
            return True
        except OSError:  # a reset after the server already answered is expected; the answer was read earlier
            return False
        received.extend(data)
        return bool(data)

    try:
        sock.sendall(
            (
                f"POST {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\n"
                "Transfer-Encoding: chunked\r\nConnection: close\r\n\r\n"
            ).encode()
        )
        # Read interleaved with sending: on Windows a server that answers 413 and closes while we are still
        # writing can reset the connection and discard an answer we have not read yet.
        for c in chunks:
            sock.sendall(f"{len(c):x}\r\n".encode() + c + b"\r\n")
            drain(0.02)
        sock.sendall(b"0\r\n\r\n")
    except OSError:
        pass  # the server closed the connection while we were still sending: expected after a 413
    for _ in range(100):  # collect the rest of the answer (bounded)
        if not drain(0.1):
            break
    sock.close()
    line = bytes(received).split(b"\r\n", 1)[0].decode(errors="replace")
    assert line.startswith("HTTP/1.1 "), f"no HTTP response received: {line!r}"
    return int(line.split()[1])


def test_real_server_rejects_a_chunked_body_over_the_limit(live_port):
    assert chunked_post(live_port, [b"x" * CHUNK] * 40) == 413  # 640 KB, no Content-Length header exists


def test_real_server_accepts_a_small_chunked_body(live_port):
    assert chunked_post(live_port, [OK_JSON[:10], OK_JSON[10:]]) == 200
