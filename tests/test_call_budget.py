"""The model-call budget bounds the TOTAL number of Gemini calls per window, whatever the number of clients (an independent review found that 60
addresses, each within its own rate limit, made 720 model calls). It counts real upstream attempts, costs nothing for cached or shared answers, and
a spent budget is refused with an exact Retry-After and never retried."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from app import llm, prompts
from app.budget import CallBudget
from app.cache import ResultCache
from app.config import Settings
from app.errors import (
    AdvisorError,
    AuthenticationRequiredError,
    CallBudgetExhaustedError,
    RateLimitedError,
    UpstreamRejectedError,
    UpstreamTimeoutError,
    UpstreamUnavailableError,
)
from app.main import create_app
from app.metrics import Metrics
from app.schemas import Domain, DomainAssessmentLLM, DomainRequest, ReportRequest
from app.service import AdvisorService
from tests.fakes import HttpStatusError, ScriptedModel, make_gateway

VARS = {"policy_json": "{}", "evidence": "", "scenario_context": "c", "user_task": "t", "repair_note": ""}


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


async def _call(gw):
    return await gw.ainvoke_structured(prompts.domain_prompt(Domain.ECOMMERCE), VARS, DomainAssessmentLLM)


# ------------------------------------------------------------------ the window itself


def test_the_budget_allows_exactly_its_limit_then_refuses_with_an_exact_retry_after():
    clock = Clock()
    budget = CallBudget(3, window_seconds=60, clock=clock, metrics=Metrics())
    budget.acquire()
    clock.now += 10
    budget.acquire()
    clock.now += 10
    budget.acquire()
    clock.now += 5  # t = 25 s: the first call (t = 0) frees up at t = 60, so 35 s to wait
    with pytest.raises(CallBudgetExhaustedError) as refused:
        budget.acquire()
    assert refused.value.retry_after == 35 and refused.value.status_code == 429 and refused.value.code == "call_budget_exhausted"
    assert budget.used() == 3


def test_the_window_slides_one_call_at_a_time():
    clock = Clock()
    budget = CallBudget(2, window_seconds=60, clock=clock, metrics=Metrics())
    budget.acquire()
    clock.now += 30
    budget.acquire()
    clock.now += 31  # the first call has left the window, the second has not
    budget.acquire()
    with pytest.raises(CallBudgetExhaustedError):
        budget.acquire()
    assert budget.used() == 2


def test_a_limit_of_zero_disables_the_budget_and_the_default_is_documented():
    budget = CallBudget(0, metrics=Metrics())
    for _ in range(10_000):
        budget.acquire()
    assert Settings(_env_file=None).gemini_max_calls_per_hour == 600
    assert Settings(_env_file=None, gemini_max_calls_per_hour=0).gemini_max_calls_per_hour == 0
    with pytest.raises(ValueError):
        Settings(_env_file=None, gemini_max_calls_per_hour=-1)


# ------------------------------------------------------------------ through the real gateway


async def test_the_budget_is_never_exceeded_under_concurrent_load_and_refusals_are_not_retried():
    model = ScriptedModel(delay=0.01)
    gw, _, metrics, sleeps = make_gateway(model, gemini_max_calls_per_hour=5, gemini_max_concurrency=4)
    results = await asyncio.gather(*(_call(gw) for _ in range(20)), return_exceptions=True)
    assert model.calls == 5, "exactly the budget reached the model"
    refused = [r for r in results if isinstance(r, CallBudgetExhaustedError)]
    assert len(refused) == 15 and sum(isinstance(r, DomainAssessmentLLM) for r in results) == 5
    assert sleeps.delays == [], "a refusal is never retried"
    assert metrics.counter("gemini_budget_rejections_total") == 15
    assert all(r.retry_after >= 1 for r in refused)


async def test_retries_count_against_the_budget_because_each_is_a_real_call():
    model = ScriptedModel([HttpStatusError(503)] * 20)
    gw, _, _, _ = make_gateway(model, gemini_max_calls_per_hour=4, gemini_max_attempts=3)
    with pytest.raises(UpstreamUnavailableError):
        await _call(gw)  # 3 attempts, all fail: 3 of the 4 calls
    assert model.calls == 3
    with pytest.raises(CallBudgetExhaustedError):  # attempt 1 is allowed (4th call), attempt 2 is refused and ends the retrying
        await _call(gw)
    assert model.calls == 4


async def test_calls_that_never_start_do_not_use_the_budget():
    model = ScriptedModel(delay=0.2)
    gw, _, _, _ = make_gateway(model, gemini_max_calls_per_hour=2, gemini_max_concurrency=1)
    running = asyncio.ensure_future(_call(gw))
    await asyncio.sleep(0.02)
    queued = [asyncio.ensure_future(_call(gw)) for _ in range(3)]
    await asyncio.sleep(0.02)
    for t in queued:
        t.cancel()
    await asyncio.gather(*queued, return_exceptions=True)
    await running
    assert gw._budget.used() == 1, "cancelled queued calls never consumed the budget"
    await _call(gw)
    assert gw._budget.used() == 2


async def test_cached_and_shared_answers_cost_nothing():
    model = ScriptedModel(delay=0.02)
    gw, settings, metrics, _ = make_gateway(model, gemini_max_calls_per_hour=1, cache_ttl_seconds=60)
    svc = AdvisorService(gw, settings, ResultCache(60, metrics=metrics), metrics=metrics)
    req = DomainRequest(scenario_id="ecom-refund-high")
    await asyncio.gather(*(svc.assess(Domain.ECOMMERCE, req) for _ in range(10)))  # one flight, one call
    for _ in range(10):
        await svc.assess(Domain.ECOMMERCE, req)  # all cache hits
    assert model.calls == 1 and gw._budget.used() == 1


def test_our_own_errors_are_never_treated_as_transient_provider_faults():
    """Several of our errors carry an HTTP status attribute (429, 502, 503, 504). A status-based retry rule must never mistake them for a
    provider fault: a refused budget or a rejected request must not be retried."""
    for error in (
        CallBudgetExhaustedError(retry_after=5),
        RateLimitedError(retry_after=5),
        UpstreamRejectedError(),
        UpstreamTimeoutError(),
        UpstreamUnavailableError(),
        AuthenticationRequiredError(),
        AdvisorError(),
    ):
        assert llm.is_transient(error) is False, type(error).__name__


# ------------------------------------------------------------------ end to end


async def test_many_different_clients_cannot_exceed_the_total_budget():
    model = ScriptedModel(delay=0.005)
    gw, settings, registry, _ = make_gateway(model, gemini_max_calls_per_hour=100, cache_ttl_seconds=0)
    app = create_app(settings.model_copy(update={"rate_limit_per_minute": 12}), gw, registry)

    async def client(i: int):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, client=(f"198.51.100.{i}", 1000 + i)), base_url="http://t"
        ) as c:
            return await asyncio.gather(
                *(c.post("/api/assess/ecommerce", json={"task": f"Client {i} order status email {j}"}) for j in range(12))
            )

    results = [r for batch in await asyncio.gather(*(client(i) for i in range(60))) for r in batch]  # 720 requests from 60 addresses
    served = [r for r in results if r.status_code == 200]
    refused = [r for r in results if r.status_code == 429]
    assert len(served) == 100 and model.calls == 100, f"{len(served)} served, {model.calls} model calls"
    assert len(refused) == 620 and all(r.json()["error"]["code"] == "call_budget_exhausted" for r in refused)
    assert all(int(r.headers["Retry-After"]) >= 1 for r in refused)
    assert registry.counter("gemini_budget_rejections_total") >= 620


async def test_a_report_that_runs_out_of_budget_is_partial_and_marks_the_failures_as_retryable_later():
    model = ScriptedModel()
    gw, settings, metrics, _ = make_gateway(model, gemini_max_calls_per_hour=3, cache_ttl_seconds=0)
    svc = AdvisorService(gw, settings, ResultCache(0, metrics=metrics), metrics=metrics)
    report = await svc.report(
        ReportRequest(ecommerce=DomainRequest(scenario_id="ecom-refund-high"), medical=DomainRequest(scenario_id="med-record-summary"))
    )  # a full report needs 5 calls; only 3 are allowed
    assert report.status == "partial" and model.calls <= 3, "never more model calls than the budget allows"
    assert gw._budget.used() == 3  # a call cancelled in the instant after it was counted is still counted: conservative
    assert report.failed_sections and all(f.code == "call_budget_exhausted" and f.retryable for f in report.failed_sections)
    assert "PARTIAL REPORT" in report.markdown


def test_the_budget_state_is_visible_in_the_metrics_and_contains_no_content():
    from fastapi.testclient import TestClient

    model = ScriptedModel()
    gw, settings, registry, _ = make_gateway(model, gemini_max_calls_per_hour=1, cache_ttl_seconds=0)
    client = TestClient(create_app(settings.model_copy(update={"rate_limit_per_minute": 600}), gw, registry))
    assert client.post("/api/assess/ecommerce", json={"task": "Send order status to jane.roe@example.com"}).status_code == 200
    refused = client.post("/api/assess/ecommerce", json={"task": "Send order status to jane.roe@example.com again"})
    assert refused.status_code == 429 and refused.json()["error"]["code"] == "call_budget_exhausted"
    response = client.get("/api/metrics")
    assert response.json()["counters"]["gemini_budget_rejections_total"] == 1 and "jane.roe" not in response.text
