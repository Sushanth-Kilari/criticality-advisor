"""Bounded model concurrency: the configured limit is never exceeded, the consolidated report still runs in parallel, queued calls can be
cancelled safely, and the event loop is never blocked by waiting."""

from __future__ import annotations

import asyncio

import pytest

from app import prompts
from app.cache import ResultCache
from app.errors import UpstreamTimeoutError
from app.schemas import Domain, DomainAssessmentLLM, DomainRequest, ReportRequest
from app.service import AdvisorService
from tests.fakes import ScriptedModel, make_gateway

VARS = {"policy_json": "{}", "evidence": "", "scenario_context": "c", "user_task": "t", "repair_note": ""}


async def _call(gw):
    return await gw.ainvoke_structured(prompts.domain_prompt(Domain.ECOMMERCE), VARS, DomainAssessmentLLM)


@pytest.mark.parametrize("limit", [1, 2, 3, 8])
async def test_the_concurrency_limit_is_never_exceeded_and_is_actually_reached(limit):
    model = ScriptedModel(delay=0.03)
    gw, _, metrics, _ = make_gateway(model, gemini_max_concurrency=limit)
    results = await asyncio.gather(*(_call(gw) for _ in range(24)))
    assert len(results) == 24 and all(isinstance(r, DomainAssessmentLLM) for r in results)
    assert model.max_inflight == limit, f"limit {limit}: observed at most {model.max_inflight} in flight at once"
    snapshot = metrics.snapshot()
    assert snapshot["gauges"]["gemini_inflight"] == 0 and snapshot["gauges"]["gemini_concurrency_limit"] == limit
    assert metrics.counter("gemini_calls_total") == 24
    assert snapshot["durations"]["gemini_queue_wait_seconds"]["count_in_window"] == 24


async def test_calls_above_the_limit_wait_their_turn_and_the_wait_is_measured():
    model = ScriptedModel(delay=0.05)
    gw, _, metrics, _ = make_gateway(model, gemini_max_concurrency=1)
    await asyncio.gather(*(_call(gw) for _ in range(5)))
    waits = metrics.snapshot()["durations"]["gemini_queue_wait_seconds"]
    assert waits["max_ms"] >= 150, "the last of five serialised 50 ms calls must have queued for about 200 ms"
    assert model.max_inflight == 1


async def test_the_default_limit_is_four():
    model = ScriptedModel(delay=0.03)
    gw, settings, _, _ = make_gateway(model)
    assert settings.gemini_max_concurrency == 4
    await asyncio.gather(*(_call(gw) for _ in range(12)))
    assert model.max_inflight == 4


@pytest.mark.parametrize("limit", [5, 2])
async def test_the_consolidated_report_stays_parallel_up_to_the_limit(limit):
    model = ScriptedModel(delay=0.05)
    gw, settings, metrics, _ = make_gateway(model, gemini_max_concurrency=limit, cache_ttl_seconds=0)
    svc = AdvisorService(gw, settings, ResultCache(0, metrics=metrics), metrics=metrics)
    report = await svc.report(
        ReportRequest(ecommerce=DomainRequest(scenario_id="ecom-refund-high"), medical=DomainRequest(scenario_id="med-record-summary"))
    )
    assert report.status == "complete" and model.calls == 5
    assert model.max_inflight == limit  # five calls available; parallel up to the configured limit, never more


async def test_a_call_cancelled_while_queued_never_runs_and_leaks_no_slot():
    model = ScriptedModel(delay=0.2)
    gw, _, metrics, _ = make_gateway(model, gemini_max_concurrency=1)
    running = asyncio.ensure_future(_call(gw))
    await asyncio.sleep(0.02)
    queued = asyncio.ensure_future(_call(gw))
    await asyncio.sleep(0.02)
    assert model.calls == 1  # the second is waiting for the single slot
    queued.cancel()
    with pytest.raises(asyncio.CancelledError):
        await queued
    await running
    assert model.calls == 1, "a cancelled queued call must never reach the model"
    assert gw._semaphore()._value == 1, "every slot is free again"
    await _call(gw)  # and the gateway still works
    assert model.calls == 2 and metrics.snapshot()["gauges"]["gemini_inflight"] == 0


async def test_cancelling_many_queued_calls_at_once_leaves_the_gateway_healthy():
    model = ScriptedModel(delay=0.05)
    gw, _, _, _ = make_gateway(model, gemini_max_concurrency=2)
    tasks = [asyncio.ensure_future(_call(gw)) for _ in range(30)]
    await asyncio.sleep(0.02)
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    await asyncio.sleep(0.1)
    assert model.inflight == 0 and gw._semaphore()._value == 2
    await _call(gw)


async def test_waiting_for_a_slot_does_not_block_the_event_loop():
    model = ScriptedModel(delay=0.02)
    gw, _, _, _ = make_gateway(model, gemini_max_concurrency=1)
    gaps: list[float] = []

    async def heartbeat() -> None:
        loop = asyncio.get_running_loop()
        last = loop.time()
        while True:
            await asyncio.sleep(0.005)
            now = loop.time()
            gaps.append(now - last)
            last = now

    beat = asyncio.ensure_future(heartbeat())
    await asyncio.gather(*(_call(gw) for _ in range(30)))  # 30 queued calls, one slot
    beat.cancel()
    assert gaps and max(gaps) < 0.25, f"the loop stalled for {max(gaps):.3f}s while calls were queued"


async def test_the_wait_for_a_slot_counts_against_the_deadline():
    model = ScriptedModel(delay=1.0)
    gw, settings, metrics, _ = make_gateway(
        model, gemini_max_concurrency=1, gemini_timeout_seconds=0.5, gemini_deadline_seconds=0.6, cache_ttl_seconds=0
    )
    svc = AdvisorService(gw, settings, ResultCache(0, metrics=metrics), metrics=metrics)
    hog = asyncio.ensure_future(_call(gw))  # occupies the only slot for a full second
    await asyncio.sleep(0.02)
    started = asyncio.get_running_loop().time()
    with pytest.raises(UpstreamTimeoutError):
        await svc.assess(Domain.ECOMMERCE, DomainRequest(scenario_id="ecom-refund-high"))
    assert asyncio.get_running_loop().time() - started < 1.0, "a queued analysis must not wait past its deadline"
    hog.cancel()
    await asyncio.gather(hog, return_exceptions=True)
    assert gw._semaphore()._value == 1


async def test_the_gateway_survives_being_used_from_a_new_event_loop():
    model = ScriptedModel()
    gw, _, _, _ = make_gateway(model, gemini_max_concurrency=2)
    await _call(gw)
    first = gw._semaphore()

    def other_loop() -> asyncio.Semaphore:
        async def inner() -> asyncio.Semaphore:
            await _call(gw)
            return gw._semaphore()

        return asyncio.run(inner())

    second = await asyncio.get_running_loop().run_in_executor(None, other_loop)
    assert second is not first  # a semaphore is never shared between loops
