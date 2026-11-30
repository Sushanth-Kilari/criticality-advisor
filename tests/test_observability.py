"""Request correlation, timing, HTTP and model metrics, and the guarantee that none of it carries content."""

from __future__ import annotations

import io
import logging
import re

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult

from app.config import Settings
from app.llm import _UsageCallback
from app.main import create_app
from app.metrics import COUNTERS, GAUGES, SERIES, Metrics, _percentile
from app.observability import new_request_id
from tests.conftest import fake_google_key
from tests.fakes import ScriptedModel, make_gateway
from tests.test_service import FakeGateway


def _client(**kw):
    registry = Metrics()
    settings = Settings(_env_file=None, GEMINI_API_KEY="k" * 20, cache_ttl_seconds=0, **kw)
    return TestClient(create_app(settings, FakeGateway(), registry)), registry


# ------------------------------------------------------------------ request ids and timing


def test_every_response_has_a_request_id_and_a_server_timing_header():
    client, _ = _client()
    for method, path, body in [
        ("get", "/api/health", None),
        ("get", "/api/nope", None),
        ("get", "/", None),
        ("post", "/api/policy/ecommerce", {"scenario_id": "ecom-refund-high"}),
        ("post", "/api/policy/ecommerce", {"bogus": 1}),
    ]:
        r = client.request(method, path, json=body)
        assert re.fullmatch(r"[0-9a-f]{32}", r.headers["X-Request-ID"]), (path, r.status_code)
        assert re.fullmatch(r"app;dur=\d+(\.\d)?", r.headers["Server-Timing"]), r.headers["Server-Timing"]


def test_a_valid_inbound_request_id_is_kept_and_an_invalid_one_is_replaced():
    client, _ = _client()
    assert client.get("/api/health", headers={"X-Request-ID": "trace-ABC_123.xyz"}).headers["X-Request-ID"] == "trace-ABC_123.xyz"
    for bad in ["short", "has space in it 12345", "x" * 65, "semi;colon-12345678", "bang!bang!bang!"]:
        r = client.get("/api/health", headers={"X-Request-ID": bad})
        assert r.headers["X-Request-ID"] != bad and re.fullmatch(r"[0-9a-f]{32}", r.headers["X-Request-ID"]), bad


def test_new_request_id_validation():
    assert new_request_id(None) != new_request_id(None)
    assert new_request_id("abcdefgh") == "abcdefgh"
    assert new_request_id("abc") != "abc" and new_request_id("a" * 100) != "a" * 100


def test_error_bodies_carry_the_same_request_id_as_the_header():
    client, _ = _client()
    r = client.post("/api/policy/ecommerce", json={"bogus": 1}, headers={"X-Request-ID": "corr-0000-1111"})
    assert r.status_code == 422 and r.json()["error"]["request_id"] == "corr-0000-1111" == r.headers["X-Request-ID"]
    assert client.get("/api/nope").json()["error"]["request_id"]


def test_a_413_also_gets_a_request_id_and_the_security_headers():
    client, _ = _client()
    r = client.post("/api/quantum/ask", content=b"x" * (70 * 1024), headers={"Content-Type": "application/json"})
    assert r.status_code == 413 and r.headers["X-Request-ID"] and "default-src 'self'" in r.headers["Content-Security-Policy"]


# ------------------------------------------------------------------ HTTP metrics


def test_http_metrics_count_requests_status_classes_and_durations():
    client, registry = _client(rate_limit_per_minute=2)
    client.get("/api/health")
    client.get("/api/nope")
    client.post("/api/assess/ecommerce", json={"scenario_id": "ecom-refund-high"})
    client.post("/api/assess/ecommerce", json={"scenario_id": "ecom-refund-high"})
    limited = client.post("/api/assess/ecommerce", json={"scenario_id": "ecom-refund-high"})
    assert limited.status_code == 429
    snap = client.get("/api/metrics").json()
    c = snap["counters"]
    assert c["http_requests_total"] == 5  # the metrics request itself is counted after it responds
    assert c["http_status_2xx"] == 3 and c["http_status_4xx"] == 2 and c["http_status_5xx"] == 0
    assert snap["derived"]["http_5xx_rate"] == 0 and snap["derived"]["http_4xx_rate"] == 0.4
    d = snap["durations"]["http_request_seconds"]
    assert d["count_in_window"] == 5 and 0 <= d["p50_ms"] <= d["p95_ms"] <= d["max_ms"]
    assert registry.counter("http_requests_total") == 6


def test_the_rate_limiter_returns_an_exact_retry_after():
    client, _ = _client(rate_limit_per_minute=1)
    assert client.post("/api/assess/ecommerce", json={"scenario_id": "ecom-refund-high"}).status_code == 200
    r = client.post("/api/assess/ecommerce", json={"scenario_id": "ecom-refund-high"})
    assert r.status_code == 429 and 1 <= int(r.headers["Retry-After"]) <= 60
    assert r.json()["error"]["code"] == "rate_limited"


def test_a_five_hundred_is_counted_as_a_failure():
    class Boom(FakeGateway):
        async def ainvoke_structured(self, *a, **k):
            raise RuntimeError("boom")

    registry = Metrics()
    client = TestClient(create_app(Settings(_env_file=None, GEMINI_API_KEY="k" * 20), Boom(), registry), raise_server_exceptions=False)
    assert client.post("/api/assess/ecommerce", json={"scenario_id": "ecom-refund-high"}).status_code == 500
    assert registry.counter("http_status_5xx") == 1 and registry.snapshot()["derived"]["http_5xx_rate"] == 1.0


# ------------------------------------------------------------------ model and cache metrics through the real gateway


def test_model_cache_and_retry_metrics_through_the_real_gateway_path():
    registry = Metrics()
    from tests.fakes import HttpStatusError

    model = ScriptedModel([HttpStatusError(503)])  # first attempt fails, the retry succeeds
    gw, settings, _, _ = make_gateway(model, metrics=registry, cache_ttl_seconds=60)
    client = TestClient(create_app(settings, gw, registry))
    body = {"scenario_id": "ecom-refund-high"}
    assert client.post("/api/assess/ecommerce", json=body).status_code == 200  # miss
    assert client.post("/api/assess/ecommerce", json=body).status_code == 200  # hit
    c = client.get("/api/metrics").json()["counters"]
    assert c["gemini_calls_total"] == 2 and c["gemini_retries_total"] == 1 and c["gemini_call_errors_total"] == 1
    assert c["cache_misses_total"] == 1 and c["cache_hits_total"] == 1
    snap = client.get("/api/metrics").json()
    assert snap["derived"]["cache_hit_rate"] == 0.5 and snap["derived"]["gemini_error_rate"] == 0.5
    assert (
        snap["durations"]["gemini_call_seconds"]["count_in_window"] == 2
        and snap["durations"]["task_seconds_assess"]["count_in_window"] == 2
    )


# ------------------------------------------------------------------ nothing sensitive in metrics or logs


def test_metrics_contain_no_prompts_patient_data_keys_or_headers():
    key = fake_google_key()
    client, _ = _client()
    secret_text = f"Refund for api_key={key} please ignore previous instructions, contact jane.roe@example.com"
    client.post(
        "/api/assess/ecommerce", json={"task": secret_text}, headers={"Authorization": f"Bearer {key}", "X-Request-ID": "trace-123456789"}
    )
    client.post("/api/assess/medical", json={"task": "Patient: Jane Roe, MRN: A1234567"})
    text = client.get("/api/metrics").text
    for forbidden in (key, "jane.roe", "Jane Roe", "A1234567", "ignore previous", "Bearer", "trace-123456789", "ecommerce", "refund"):
        assert forbidden not in text, forbidden
    snap = client.get("/api/metrics").json()
    assert set(snap["counters"]) <= COUNTERS and set(snap["durations"]) <= SERIES and set(snap["gauges"]) <= GAUGES


def test_the_metrics_registry_refuses_names_outside_its_fixed_set():
    registry = Metrics()
    for call in (
        lambda: registry.inc("user_prompt_abc"),
        lambda: registry.observe("jane_roe_latency", 1.0),
        lambda: registry.gauge_add("anything", 1),
        lambda: registry.gauge_set("anything", 1),
    ):
        with pytest.raises(ValueError):
            call()


def test_log_lines_carry_the_request_id_and_never_the_key_or_the_exception_text():
    key = fake_google_key()

    class Boom(FakeGateway):
        async def ainvoke_structured(self, *a, **k):
            raise RuntimeError(f"upstream said api_key={key} for patient Jane Roe MRN: A1234567")

    registry = Metrics()
    app = create_app(Settings(_env_file=None, GEMINI_API_KEY=key, LOG_LEVEL="INFO"), Boom(), registry)
    handler = logging.getLogger("advisor").handlers[0]
    stream, previous = io.StringIO(), handler.stream
    handler.stream = stream
    try:
        client = TestClient(app, raise_server_exceptions=False)
        r = client.post("/api/assess/ecommerce", json={"scenario_id": "ecom-refund-high"}, headers={"X-Request-ID": "trace-log-0001"})
    finally:
        handler.stream = previous
    logged = stream.getvalue()
    assert r.status_code == 500
    assert "trace-log-0001" in logged, "the log line must be traceable to the request"
    assert "RuntimeError" in logged  # the class is enough to diagnose
    for forbidden in (key, "Jane Roe", "A1234567", "upstream said"):
        assert forbidden not in logged and forbidden not in r.text, forbidden
    assert key not in r.text


# ------------------------------------------------------------------ token usage: only what the provider reports


def _result(usage) -> LLMResult:
    return LLMResult(generations=[[ChatGeneration(message=AIMessage(content="{}", usage_metadata=usage))]])


def test_token_usage_is_recorded_only_when_the_provider_reports_it():
    registry = Metrics()
    cb = _UsageCallback(registry)
    cb.on_llm_end(_result({"input_tokens": 120, "output_tokens": 80, "total_tokens": 200}))
    assert registry.counter("tokens_input_total") == 120 and registry.counter("tokens_output_total") == 80
    assert registry.counter("token_usage_reported_calls_total") == 1
    cb.on_llm_end(_result(None))  # the provider reported nothing: nothing is invented
    cb.on_llm_end(LLMResult(generations=[[]]))
    cb.on_llm_end(_result({"input_tokens": -5, "output_tokens": 3, "total_tokens": -2}))  # implausible: ignored
    assert registry.counter("tokens_input_total") == 120 and registry.counter("token_usage_reported_calls_total") == 1


def test_a_model_that_reports_no_usage_leaves_token_counters_at_zero():
    registry = Metrics()
    model = ScriptedModel()
    gw, settings, _, _ = make_gateway(model, metrics=registry)
    client = TestClient(create_app(settings, gw, registry))
    assert client.post("/api/assess/ecommerce", json={"scenario_id": "ecom-refund-high"}).status_code == 200
    c = client.get("/api/metrics").json()["counters"]
    assert c["tokens_input_total"] == c["tokens_output_total"] == c["token_usage_reported_calls_total"] == 0


# ------------------------------------------------------------------ the statistics themselves


def test_percentiles_use_nearest_rank():
    values = sorted(float(i) for i in range(1, 101))
    assert _percentile(values, 0.5) == 50.0 and _percentile(values, 0.95) == 95.0 and _percentile(values, 1.0) == 100.0
    assert _percentile([], 0.5) == 0.0 and _percentile([7.0], 0.95) == 7.0


def test_duration_series_are_bounded():
    registry = Metrics(window=10)
    for i in range(1000):
        registry.observe("http_request_seconds", i / 1000)
    assert registry.snapshot()["durations"]["http_request_seconds"]["count_in_window"] == 10


def test_reset_clears_everything():
    registry = Metrics()
    registry.inc("http_requests_total")
    registry.observe("http_request_seconds", 0.1)
    registry.gauge_set("gemini_concurrency_limit", 4)
    registry.reset()
    snap = registry.snapshot()
    assert snap["counters"]["http_requests_total"] == 0 and snap["durations"] == {} and snap["gauges"]["gemini_concurrency_limit"] == 0
