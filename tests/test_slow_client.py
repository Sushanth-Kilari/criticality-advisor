"""Third audit: the body limit bounds SIZE, not TIME. These tests pin what the application does and does not do about slow clients,
and keep docs/DEPLOYMENT.md honest about the infrastructure protections a public deployment needs.

They do not claim the application defends against slow-upload exhaustion: it does not (see docs/DEPLOYMENT.md).
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from tests.test_body_limit import _app

ROOT = Path(__file__).resolve().parent.parent


def _scope(path: str) -> dict:
    return {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [(b"content-type", b"application/json")],
        "client": ("127.0.0.1", 5000),
        "server": ("testserver", 80),
    }


async def _stalled_request(path: str):
    """A client that sends part of a body and then goes silent until `release` is set (then disconnects)."""
    app, gateway = _app()
    release = asyncio.Event()
    pending = [{"type": "http.request", "body": b"{", "more_body": True}]
    sent: list[dict] = []

    async def receive():
        if pending:
            return pending.pop(0)
        await release.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    task = asyncio.create_task(app(_scope(path), receive, send))
    return task, release, gateway, sent


async def test_a_stalled_body_is_never_dispatched_and_spends_no_model_calls():
    for path in ("/api/quantum", "/api/assess/ecommerce"):
        task, release, gateway, sent = await _stalled_request(path)
        await asyncio.sleep(0.3)
        assert not task.done(), "the request should still be waiting for the rest of the body"
        assert gateway.calls == [] and sent == [], f"{path}: a route ran or a response was sent before the body completed"
        release.set()  # the client finally disconnects
        await asyncio.wait_for(task, timeout=5)
        assert gateway.calls == [], f"{path}: the disconnect must not trigger the route"


async def test_the_application_has_no_timer_of_its_own_so_infrastructure_must_end_a_stalled_request():
    """Documents a limitation rather than a protection: the wait lasts as long as the server lets it."""
    task, release, _, _ = await _stalled_request("/api/quantum")
    await asyncio.sleep(1.0)
    assert not task.done()
    release.set()
    await asyncio.wait_for(task, timeout=5)


def test_the_deployment_document_covers_every_required_protection_and_does_not_claim_they_exist():
    text = " ".join((ROOT / "docs" / "DEPLOYMENT.md").read_text(encoding="utf-8").split()).lower()
    for needle in (
        "request-header timeout",
        "request-body read timeout",
        "connection limits",
        "reverse proxy",
        "does not replace infrastructure-level protection",
        "slow-client",
        "not production-hardened",
        "no option for a request-header read timeout",
        "none of the protections below is implemented here",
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
