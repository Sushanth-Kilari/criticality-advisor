"""Optional access token (API_ACCESS_TOKEN): off by default; when set, the routes that spend Gemini quota and the metrics need it.

It authenticates a DEPLOYMENT with a shared secret. It is not user authentication: there are no users, roles or identities, and the action gate stays
a simulation. The tests pin who needs the token, that a refused request costs nothing, and that the token itself never leaks.
"""

from __future__ import annotations

import asyncio
import io
import logging

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.main import SECURITY_HEADERS, create_app
from app.metrics import Metrics
from tests.test_service import FakeGateway

TOKEN = "unit-test-access-token-0123456789"
PROTECTED = [
    ("post", "/api/assess/ecommerce", {"scenario_id": "ecom-refund-high"}),
    ("post", "/api/assess/medical", {"scenario_id": "med-record-summary"}),
    ("post", "/api/quantum", {}),
    ("post", "/api/quantum/ask", {"question": "Will quantum replace LLMs?"}),
    ("post", "/api/report", {"ecommerce": {"scenario_id": "ecom-refund-high"}, "medical": {"scenario_id": "med-record-summary"}}),
    ("get", "/api/metrics", None),
]
OPEN = [
    ("get", "/api/health", None),
    ("get", "/api/scenarios", None),
    ("get", "/api/sources", None),
    ("get", "/api/actions", None),
    ("get", "/", None),
    ("post", "/api/policy/ecommerce", {"scenario_id": "ecom-refund-high"}),
    ("post", "/api/actions/authorize", {"domain": "ecommerce", "action": "issue_refund", "amount_usd": 10, "user_confirmed": True}),
]


def _app(token: str | None = TOKEN, gateway=None, **kw):
    kw.setdefault("rate_limit_per_minute", 600)
    settings = Settings(_env_file=None, GEMINI_API_KEY="k" * 20, API_ACCESS_TOKEN=token, cache_ttl_seconds=0, **kw)
    return create_app(settings, gateway or FakeGateway(), Metrics())


def _call(client, method, path, body, **kw):
    return client.request(method, path, json=body, **kw)


# ------------------------------------------------------------------ default: no token, nothing changes


def test_without_a_configured_token_every_route_works_as_before():
    client = TestClient(_app(token=None))
    assert client.get("/api/health").json()["access_token_required"] is False
    for method, path, body in PROTECTED + OPEN:
        assert _call(client, method, path, body).status_code == 200, path


def test_a_blank_token_in_the_environment_means_unset_and_a_short_token_is_refused():
    assert Settings(_env_file=None, API_ACCESS_TOKEN="   ").api_access_token is None
    assert Settings(_env_file=None, API_ACCESS_TOKEN="").api_access_token is None
    with pytest.raises(ValidationError, match="at least 16 characters"):
        Settings(_env_file=None, API_ACCESS_TOKEN="short-token")
    assert TOKEN not in repr(Settings(_env_file=None, API_ACCESS_TOKEN=TOKEN)) and TOKEN not in str(
        Settings(_env_file=None, API_ACCESS_TOKEN=TOKEN).model_dump()
    )


# ------------------------------------------------------------------ with a token: who needs it


@pytest.mark.parametrize(("method", "path", "body"), PROTECTED)
def test_the_quota_spending_routes_and_the_metrics_refuse_a_request_without_the_token(method, path, body):
    gateway = FakeGateway()
    client = TestClient(_app(gateway=gateway))
    for headers in (
        {},
        {"Authorization": "Bearer wrong-token-0123456789"},
        {"Authorization": f"Basic {TOKEN}"},
        {"X-API-Key": "nope"},
        {"Authorization": "Bearer"},
    ):
        r = _call(client, method, path, body, headers=headers)
        assert r.status_code == 401 and r.json()["error"]["code"] == "unauthorized", (path, headers)
        assert r.headers["WWW-Authenticate"] == "Bearer" and r.headers["X-Request-ID"]
        assert TOKEN not in r.text
        for header, value in SECURITY_HEADERS.items():
            assert r.headers.get(header) == value, f"401 lacks {header}"
    assert gateway.calls == [], "a refused request must never reach the model"


@pytest.mark.parametrize(("method", "path", "body"), PROTECTED)
def test_the_right_token_is_accepted_as_a_bearer_token_or_an_api_key_header(method, path, body):
    client = TestClient(_app())
    assert _call(client, method, path, body, headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 200
    assert _call(client, method, path, body, headers={"Authorization": f"bearer  {TOKEN}  "}).status_code == 200
    assert _call(client, method, path, body, headers={"X-API-Key": TOKEN}).status_code == 200


@pytest.mark.parametrize(("method", "path", "body"), OPEN)
def test_deterministic_and_static_routes_stay_open_because_they_spend_no_quota(method, path, body):
    client = TestClient(_app())
    assert _call(client, method, path, body).status_code == 200


def test_health_says_only_whether_a_token_is_required_never_the_token():
    health = TestClient(_app()).get("/api/health")
    assert health.json()["access_token_required"] is True and TOKEN not in health.text


def test_the_frontend_files_contain_no_token_and_no_server_key_names():
    from pathlib import Path

    for f in (Path(__file__).resolve().parent.parent / "app" / "static").iterdir():
        text = f.read_text(encoding="utf-8")
        assert TOKEN not in text and "API_ACCESS_TOKEN" not in text and "GEMINI_API_KEY" not in text, f.name


# ------------------------------------------------------------------ a refused request costs nothing; guessing is slowed


def test_authentication_is_checked_before_the_rate_limit_so_refused_requests_cost_no_budget():
    app = _app(rate_limit_per_minute=1)  # the explicit keyword overrides the helper's 600
    client = TestClient(app)
    for _ in range(5):
        assert client.post("/api/assess/ecommerce", json={"scenario_id": "ecom-refund-high"}).status_code == 401
    ok = client.post("/api/assess/ecommerce", json={"scenario_id": "ecom-refund-high"}, headers={"Authorization": f"Bearer {TOKEN}"})
    assert ok.status_code == 200, "five refused requests must not have used the single request allowed per minute"


def test_repeated_wrong_guesses_are_slowed_down_but_the_right_token_still_works():
    client = TestClient(_app())
    codes = [
        client.post(
            "/api/quantum/ask", json={"question": "x?"}, headers={"Authorization": f"Bearer guess-{i:04d}-aaaaaaaaaaaa"}
        ).status_code
        for i in range(15)
    ]
    assert codes[:10] == [401] * 10 and set(codes[10:]) == {429}
    blocked = client.post("/api/quantum/ask", json={"question": "x?"}, headers={"Authorization": "Bearer another-guess-aaaaaaaaaa"})
    assert blocked.status_code == 429 and int(blocked.headers["Retry-After"]) >= 1
    ok = client.post("/api/quantum/ask", json={"question": "Will quantum replace LLMs?"}, headers={"Authorization": f"Bearer {TOKEN}"})
    assert ok.status_code == 200, "the legitimate holder is never locked out by someone else's guesses"


def test_the_comparison_uses_hmac_compare_digest(monkeypatch):
    import app.main as main

    seen = []
    real = main.hmac.compare_digest
    monkeypatch.setattr(main.hmac, "compare_digest", lambda a, b: seen.append((len(a), len(b))) or real(a, b))
    client = TestClient(_app())
    r = client.post("/api/quantum/ask", json={"question": "x?"}, headers={"X-API-Key": "almost-the-token-0123456789"})
    assert r.status_code == 401 and seen, "hmac.compare_digest must be used for the comparison"


def test_refused_requests_are_counted_in_the_metrics_without_recording_the_token():
    registry = Metrics()
    settings = Settings(_env_file=None, GEMINI_API_KEY="k" * 20, API_ACCESS_TOKEN=TOKEN, rate_limit_per_minute=600)
    client = TestClient(create_app(settings, FakeGateway(), registry))
    client.post("/api/quantum", json={}, headers={"Authorization": "Bearer wrong-token-0123456789"})
    client.post("/api/quantum", json={})
    assert registry.counter("auth_rejections_total") == 2
    text = client.get("/api/metrics", headers={"Authorization": f"Bearer {TOKEN}"}).text
    assert TOKEN not in text and "wrong-token" not in text


def test_the_token_never_appears_in_logs_or_error_bodies():
    app = _app()
    handler = logging.getLogger("advisor").handlers[0]
    stream, previous = io.StringIO(), handler.stream
    handler.stream = stream
    try:
        client = TestClient(app, raise_server_exceptions=False)
        client.post("/api/quantum", json={}, headers={"Authorization": f"Bearer {TOKEN}x", "X-Request-ID": "token-log-test-1"})
        client.post("/api/quantum", json={}, headers={"Authorization": f"Bearer {TOKEN}"})
        logging.getLogger("advisor.test").error("something went wrong with %s", TOKEN)  # even if a developer logs it by mistake
    finally:
        handler.stream = previous
    logged = stream.getvalue()
    assert TOKEN not in logged and "token-log-test-1" in logged and "[REDACTED]" in logged


async def test_concurrent_valid_and_invalid_requests_are_each_answered_correctly():
    app = _app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client:
        good = [
            client.post("/api/assess/ecommerce", json={"scenario_id": "ecom-refund-high"}, headers={"Authorization": f"Bearer {TOKEN}"})
            for _ in range(20)
        ]
        bad = [
            client.post(
                "/api/assess/ecommerce",
                json={"scenario_id": "ecom-refund-high"},
                headers={"Authorization": f"Bearer bad-{i:04d}-aaaaaaaaaaaaaa"},
            )
            for i in range(20)
        ]
        results = await asyncio.gather(*good, *bad)
    assert all(r.status_code == 200 for r in results[:20])
    assert all(r.status_code in (401, 429) for r in results[20:]) and all(r.status_code < 500 for r in results)
