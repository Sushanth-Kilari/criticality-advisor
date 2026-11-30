"""CORS together with the optional access token.

A browser page on another origin can only call the API if (a) its origin is configured and (b) the headers it needs are allowed. The access token
travels in `Authorization` or `X-API-Key`, so both must be permitted, or a configured origin could never present the token. Allowing a header
must not weaken anything: origins stay an exact allow-list, methods stay GET/POST, there is no wildcard and no credentialed cross-origin access,
and the app still checks the token itself, because CORS only decides what a browser is allowed to READ.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.metrics import Metrics
from tests.test_service import FakeGateway

KEY = "k" * 20
TOKEN = "unit-test-access-token-0123456789"
GOOD = "https://good.example"
EVIL = "https://evil.example"
ROUTE = "/api/assess/ecommerce"
BODY = {"scenario_id": "ecom-refund-high"}


def _client(token: str | None = TOKEN, origins: str = GOOD) -> TestClient:
    settings = Settings(
        _env_file=None, GEMINI_API_KEY=KEY, API_ACCESS_TOKEN=token, CORS_ORIGINS=origins, cache_ttl_seconds=0, rate_limit_per_minute=600
    )
    return TestClient(create_app(settings, FakeGateway(), Metrics()))


def _preflight(client, origin: str, method: str, request_headers: str):
    return client.options(
        ROUTE, headers={"Origin": origin, "Access-Control-Request-Method": method, "Access-Control-Request-Headers": request_headers}
    )


def _allowed(response, header: str) -> list[str]:
    return [part.strip().lower() for part in response.headers.get(header, "").split(",") if part.strip()]


# ---------------------------------------------------------------- 1 and 2: the token headers are permitted for a configured origin


@pytest.mark.parametrize("token_header", ["Authorization", "X-API-Key"])
def test_a_configured_origin_may_send_the_token_header_in_a_post(token_header):
    client = _client()
    pre = _preflight(client, GOOD, "POST", f"{token_header}, Content-Type")
    assert pre.status_code == 200
    assert pre.headers["access-control-allow-origin"] == GOOD  # the exact origin, never "*"
    assert token_header.lower() in _allowed(pre, "access-control-allow-headers")
    assert "content-type" in _allowed(pre, "access-control-allow-headers")
    assert "post" in _allowed(pre, "access-control-allow-methods")
    assert "access-control-allow-credentials" not in pre.headers

    value = f"Bearer {TOKEN}" if token_header == "Authorization" else TOKEN
    real = client.post(ROUTE, json=BODY, headers={"Origin": GOOD, token_header: value})
    assert real.status_code == 200
    assert real.headers["access-control-allow-origin"] == GOOD
    assert "access-control-allow-credentials" not in real.headers


# ---------------------------------------------------------------- 3: an unconfigured origin is rejected


def test_an_unconfigured_origin_is_rejected_even_with_the_token_headers_and_the_correct_token():
    client = _client()
    for origin in (EVIL, "https://good.example.evil.example", "http://good.example", "null"):
        pre = _preflight(client, origin, "POST", "Authorization, X-API-Key, Content-Type")
        assert pre.status_code == 400, origin
        assert "access-control-allow-origin" not in pre.headers, origin
        # the request itself is not a CORS matter (the server cannot know a browser sent it), but the browser is given nothing to read it with
        real = client.post(ROUTE, json=BODY, headers={"Origin": origin, "Authorization": f"Bearer {TOKEN}"})
        assert "access-control-allow-origin" not in real.headers, origin
        assert "access-control-allow-credentials" not in real.headers, origin


# ---------------------------------------------------------------- 4: unsupported methods and headers stay refused


def test_delete_and_other_unsupported_methods_are_rejected_for_a_configured_origin():
    client = _client()
    for method in ("DELETE", "PUT", "PATCH"):
        pre = _preflight(client, GOOD, method, "Authorization")
        assert pre.status_code == 400, method
        assert "Disallowed CORS method" in pre.text, method
    ok = _preflight(client, GOOD, "POST", "Authorization")
    assert set(_allowed(ok, "access-control-allow-methods")) == {"get", "post"}
    # and the application itself does not route DELETE either
    assert client.delete(ROUTE, headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 405


def test_other_request_headers_are_still_refused_and_nothing_is_wildcarded():
    client = _client()
    for header in ("X-Evil", "Cookie", "X-Forwarded-For", "Authorization, X-Evil"):
        pre = _preflight(client, GOOD, "POST", header)
        assert pre.status_code == 400, header
        assert "Disallowed CORS headers" in pre.text, header
    ok = _preflight(client, GOOD, "POST", "Authorization")
    for name, value in ok.headers.items():
        if name.lower().startswith("access-control-"):
            assert "*" not in value, (name, value)
    assert set(_allowed(ok, "access-control-allow-headers")) == {
        "accept",
        "accept-language",
        "content-language",
        "content-type",
        "authorization",
        "x-api-key",
    }


# ---------------------------------------------------------------- 5: CORS succeeding does not replace the token check


def test_the_app_still_requires_the_correct_token_after_cors_succeeds():
    client = _client()
    assert _preflight(client, GOOD, "POST", "Authorization").status_code == 200  # CORS is satisfied...

    no_token = client.post(ROUTE, json=BODY, headers={"Origin": GOOD})
    assert no_token.status_code == 401 and no_token.json()["error"]["code"] == "unauthorized"
    assert no_token.headers["access-control-allow-origin"] == GOOD  # ...so the page can read the refusal, but only the refusal
    wrong = client.post(ROUTE, json=BODY, headers={"Origin": GOOD, "Authorization": "Bearer " + "x" * len(TOKEN)})
    assert wrong.status_code == 401
    wrong_key = client.post(ROUTE, json=BODY, headers={"Origin": GOOD, "X-API-Key": "x" * len(TOKEN)})
    assert wrong_key.status_code == 401
    right = client.post(ROUTE, json=BODY, headers={"Origin": GOOD, "Authorization": f"Bearer {TOKEN}"})
    assert right.status_code == 200 and right.json()["assessment"]


def test_the_preflight_itself_never_needs_or_reveals_the_token_and_no_response_exposes_a_secret():
    client = _client()
    pre = _preflight(client, GOOD, "POST", "Authorization")
    responses = [
        pre,
        client.post(ROUTE, json=BODY, headers={"Origin": GOOD}),
        client.post(ROUTE, json=BODY, headers={"Origin": GOOD, "Authorization": f"Bearer {TOKEN}"}),
    ]
    for r in responses:
        assert KEY not in r.text and TOKEN not in r.text
        assert KEY not in str(dict(r.headers)) and TOKEN not in str(dict(r.headers))
    assert "access-control-expose-headers" not in pre.headers


# ---------------------------------------------------------------- defaults are unchanged


def test_with_no_configured_origin_nothing_cross_origin_is_ever_allowed_whatever_the_headers():
    client = _client(origins="")
    pre = _preflight(client, GOOD, "POST", "Authorization, X-API-Key")
    assert "access-control-allow-origin" not in pre.headers and "access-control-allow-headers" not in pre.headers
    real = client.post(ROUTE, json=BODY, headers={"Origin": GOOD, "Authorization": f"Bearer {TOKEN}"})
    assert real.status_code == 200  # same-origin use, and any non-browser caller, is unaffected
    assert "access-control-allow-origin" not in real.headers


def test_same_origin_requests_and_a_deployment_without_a_token_are_unchanged():
    client = _client(token=None)
    assert client.post(ROUTE, json=BODY).status_code == 200  # no Origin header: a same-origin page or a script
    assert client.post(ROUTE, json=BODY, headers={"Origin": GOOD}).headers["access-control-allow-origin"] == GOOD
    assert "access-control-allow-origin" not in client.post(ROUTE, json=BODY, headers={"Origin": EVIL}).headers


def test_several_configured_origins_are_each_matched_exactly():
    client = _client(origins=f"{GOOD}, https://other.example")
    for origin in (GOOD, "https://other.example"):
        assert _preflight(client, origin, "POST", "X-API-Key").headers["access-control-allow-origin"] == origin
    assert _preflight(client, EVIL, "POST", "X-API-Key").status_code == 400
