"""Universal request-body protection: the limit must hold on EVERY route.

FastAPI's `max_body_size` only counts bytes a handler actually reads, and the declared-length guard only looks at a
header. POST /api/quantum never reads a body, so an oversized chunked request with no Content-Length (or an understated
one) used to reach it: the handler ran and spent Gemini calls. These tests pin the fixed behaviour: the stream is
inspected and bounded BEFORE any route executes, whether or not the route would have read it.
"""

from __future__ import annotations

import json
import threading
import time

import pytest
import uvicorn

from app.main import MAX_BODY_BYTES, create_app
from tests.test_body_limit import CHUNK, OK_JSON, _app, asgi, chunked_post, padded

ALL_POST_ROUTES = [
    "/api/quantum",  # reads no body, so a limit that only counts what a handler reads would miss it
    "/api/quantum/ask",
    "/api/assess/ecommerce",
    "/api/assess/medical",
    "/api/report",
    "/api/policy/ecommerce",
    "/api/actions/authorize",
]


# ---------------------------------------------------------------- the bypass reproduced, and its variants


async def test_oversized_chunked_body_without_content_length_never_reaches_the_quantum_endpoint():
    app, gateway = _app()
    status, headers, _, served = await asgi(app, path="/api/quantum", chunks=[b"x" * CHUNK] * 200)  # 3.2 MB, no Content-Length
    assert status == 413
    assert gateway.calls == [], "the quantum handler ran and spent model calls for a request that should have been rejected"
    assert served <= MAX_BODY_BYTES + CHUNK, f"buffered {served} bytes: the oversized body was not cut off at the limit"
    assert "default-src 'self'" in headers["content-security-policy"]  # the 413 still carries the security headers


async def test_understated_content_length_does_not_hide_an_oversized_body_from_the_quantum_endpoint():
    app, gateway = _app()
    status, _, _, served = await asgi(app, path="/api/quantum", headers=[("content-length", "10")], chunks=[b"x" * CHUNK] * 50)
    assert status == 413 and gateway.calls == [] and served <= MAX_BODY_BYTES + CHUNK


@pytest.mark.parametrize("bogus", ["abc", "-1", "1e9", ""])
async def test_unparsable_content_length_on_a_bodyless_route_is_still_bounded(bogus):
    app, gateway = _app()
    status, *_ = await asgi(app, path="/api/quantum", headers=[("content-length", bogus)], chunks=[b"x" * CHUNK] * 50)
    assert status == 413 and gateway.calls == []


@pytest.mark.parametrize("path", ALL_POST_ROUTES)
async def test_no_route_runs_and_no_model_is_called_for_an_oversized_chunked_body(path):
    app, gateway = _app()
    status, *_ = await asgi(app, path=path, chunks=[b"x" * CHUNK] * 40)
    assert status == 413
    assert gateway.calls == [], f"{path}: a model call happened for a rejected request"


@pytest.mark.parametrize("path", ALL_POST_ROUTES)
async def test_no_route_runs_for_a_huge_declared_content_length(path):
    app, gateway = _app()
    status, _, _, served = await asgi(app, path=path, headers=[("content-length", str(10**9))], chunks=[OK_JSON])
    assert status == 413 and gateway.calls == [] and served == 0


async def test_a_client_that_disconnects_mid_body_does_not_trigger_the_endpoint():
    app, gateway = _app()
    messages = [{"type": "http.request", "body": b"{", "more_body": True}, {"type": "http.disconnect"}]

    async def receive():
        return messages.pop(0) if messages else {"type": "http.disconnect"}

    sent: list[dict] = []

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/api/quantum",
        "raw_path": b"/api/quantum",
        "query_string": b"",
        "root_path": "",
        "headers": [(b"content-type", b"application/json")],
        "client": ("127.0.0.1", 5000),
        "server": ("testserver", 80),
    }
    await app(scope, receive, send)
    assert gateway.calls == [], "the endpoint must not run for a request whose body never completed"


# ---------------------------------------------------------------- normal requests keep working, bodies are preserved


async def test_a_normal_quantum_request_without_a_body_still_works():
    app, gateway = _app()
    status, _, body, _ = await asgi(app, path="/api/quantum", chunks=[b""])  # what a real server sends for an empty POST
    assert status == 200 and len(json.loads(body)["levels"]) == 3
    assert len([c for c in gateway.calls if c[0] == "QuantumLevelLLM"]) == 3


async def test_a_normal_quantum_request_with_a_small_body_still_works():
    app, gateway = _app()
    status, *_ = await asgi(app, path="/api/quantum", chunks=[b"{}"])
    assert status == 200 and len(gateway.calls) == 3


async def test_a_normal_json_assessment_is_processed_with_the_exact_body_the_client_sent():
    app, gateway = _app()
    pieces = [OK_JSON[:7], OK_JSON[7:20], OK_JSON[20:]]  # split mid-token: the body must be replayed intact
    status, _, body, _ = await asgi(app, chunks=pieces)
    result = json.loads(body)
    assert status == 200 and result["scenario_id"] == "ecom-order-status" and len(gateway.calls) == 1


async def test_valid_matching_content_length_is_accepted():
    app, gateway = _app()
    status, *_ = await asgi(app, headers=[("content-length", str(len(OK_JSON)))], chunks=[OK_JSON])
    assert status == 200 and len(gateway.calls) == 1


async def test_a_body_exactly_at_the_limit_is_accepted_and_one_byte_more_is_not_on_any_route():
    for path, ok_calls in (("/api/quantum", 3), ("/api/assess/ecommerce", 1)):
        app, gateway = _app()
        at_limit, *_ = await asgi(app, path=path, chunks=[padded(MAX_BODY_BYTES)])
        assert at_limit == 200 and len(gateway.calls) == ok_calls, path
        calls_before = len(gateway.calls)
        over, *_ = await asgi(app, path=path, chunks=[padded(MAX_BODY_BYTES + 1)])
        assert over == 413 and len(gateway.calls) == calls_before, path


async def test_get_requests_are_unaffected():
    app, _ = _app()
    status, *_ = await asgi(app, method="GET", path="/api/health", chunks=[b""])
    assert status == 200


async def test_buffering_is_bounded_regardless_of_how_much_the_client_would_send():
    app, _ = _app()
    for chunks in ([b"x" * CHUNK] * 5000, [b"x"] * 200_000, [b"x" * (MAX_BODY_BYTES + 1)]):
        _, _, _, served = await asgi(app, path="/api/quantum", chunks=chunks)
        assert served <= MAX_BODY_BYTES + CHUNK, f"read {served} bytes"


# ---------------------------------------------------------------- a real server


@pytest.fixture(scope="module")
def live():
    app, gateway = _app()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning", lifespan="off"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    assert server.started
    yield server.servers[0].sockets[0].getsockname()[1], gateway
    server.should_exit = True
    thread.join(timeout=10)


def test_real_server_rejects_an_oversized_chunked_body_sent_to_the_quantum_endpoint(live):
    port, gateway = live
    before = len(gateway.calls)
    assert chunked_post(port, [b"x" * CHUNK] * 40, path="/api/quantum") == 413
    assert len(gateway.calls) == before, "a model call happened for a rejected request"


def test_real_server_still_serves_a_normal_chunked_quantum_request(live):
    port, gateway = live
    before = len(gateway.calls)
    assert chunked_post(port, [b"{", b"}"], path="/api/quantum") == 200
    assert len(gateway.calls) == before + 3


def test_create_app_exposes_the_documented_limit():
    assert MAX_BODY_BYTES == 64 * 1024 and callable(create_app)
