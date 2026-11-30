"""Caching and in-flight de-duplication, proven rather than assumed (audit, performance and resilience).

* identical concurrent requests share ONE upstream request;
* the cache key changes when the model, the prompt version or any relevant input changes;
* failures are never cached as successes; the size is bounded; expired entries are removed;
* cancellation neither corrupts the cache nor leaves a model call running for a result nobody wants.
"""

from __future__ import annotations

import asyncio

import pytest

from app import prompts
from app.cache import ResultCache
from app.config import Settings
from app.metrics import Metrics
from app.schemas import Domain, DomainRequest
from app.service import AdvisorService
from tests.test_service import FakeGateway


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _cache(ttl=60, max_items=256, clock=None):
    metrics = Metrics()
    return ResultCache(ttl, max_items=max_items, clock=clock or Clock(), metrics=metrics), metrics


class Counter:
    def __init__(self, delay: float = 0.0, fail_first: int = 0) -> None:
        self.calls = 0
        self.finished = 0
        self.delay = delay
        self.fail_first = fail_first

    async def __call__(self) -> str:
        self.calls += 1
        try:
            if self.delay:
                await asyncio.sleep(self.delay)
            if self.fail_first > 0:
                self.fail_first -= 1
                raise RuntimeError("upstream failed")
            self.finished += 1
            return f"value-{self.calls}"
        finally:
            await asyncio.sleep(0)


# ------------------------------------------------------------------ de-duplication


async def test_identical_concurrent_requests_share_one_upstream_request():
    cache, metrics = _cache()
    factory = Counter(delay=0.05)
    results = await asyncio.gather(*(cache.get_or_compute("k", factory) for _ in range(10)))
    assert factory.calls == 1 and len(set(results)) == 1
    assert metrics.counter("cache_misses_total") == 1 and metrics.counter("cache_dedup_joins_total") == 9
    assert cache.inflight_count == 0 and len(cache) == 1


async def test_a_repeated_request_is_served_from_the_cache():
    cache, metrics = _cache()
    factory = Counter()
    first = await cache.get_or_compute("k", factory)
    second = await cache.get_or_compute("k", factory)
    assert first == second and factory.calls == 1 and metrics.counter("cache_hits_total") == 1


async def test_different_keys_are_not_deduplicated():
    cache, _ = _cache()
    factory = Counter(delay=0.02)
    await asyncio.gather(cache.get_or_compute("a", factory), cache.get_or_compute("b", factory))
    assert factory.calls == 2


# ------------------------------------------------------------------ cache keys


def _svc(model_name="gemini-a") -> AdvisorService:
    gw = FakeGateway()
    gw.model_name = model_name
    s = Settings(_env_file=None, GEMINI_API_KEY="k" * 20)
    return AdvisorService(gw, s, ResultCache(60), metrics=Metrics())


def test_the_cache_key_is_stable_for_identical_input_and_changes_with_every_relevant_part(monkeypatch):
    base = _svc()._key("domain", "ecommerce", "ecom-refund-high", "text", "policy-json")
    assert base == _svc()._key("domain", "ecommerce", "ecom-refund-high", "text", "policy-json")  # same input, same key
    assert base != _svc("gemini-b")._key("domain", "ecommerce", "ecom-refund-high", "text", "policy-json"), "model must be part of the key"
    for changed in (
        ("domain", "medical", "ecom-refund-high", "text", "policy-json"),  # domain
        ("domain", "ecommerce", "ecom-refund-small", "text", "policy-json"),  # scenario
        ("domain", "ecommerce", "ecom-refund-high", "other text", "policy-json"),  # user text
        ("domain", "ecommerce", "ecom-refund-high", "text", "other-policy"),  # policy decision
    ):
        assert _svc()._key(*changed) != base, changed
    monkeypatch.setattr(prompts, "PROMPT_VERSION", prompts.PROMPT_VERSION + "-changed")
    assert _svc()._key("domain", "ecommerce", "ecom-refund-high", "text", "policy-json") != base, "prompt version must be part of the key"


async def test_changing_the_model_or_the_task_really_causes_a_new_upstream_call():
    gw = FakeGateway()
    svc = AdvisorService(gw, Settings(_env_file=None, GEMINI_API_KEY="k" * 20), ResultCache(60), metrics=Metrics())
    req = DomainRequest(scenario_id="ecom-refund-high")
    await svc.assess(Domain.ECOMMERCE, req)
    await svc.assess(Domain.ECOMMERCE, req)
    assert len(gw.calls) == 1  # cached
    gw.model_name = "gemini-other"
    await svc.assess(Domain.ECOMMERCE, req)
    assert len(gw.calls) == 2  # a different model must not be served another model's answer
    await svc.assess(Domain.ECOMMERCE, DomainRequest(scenario_id="ecom-refund-small"))
    assert len(gw.calls) == 3


# ------------------------------------------------------------------ failures are never cached


async def test_a_failed_computation_is_not_cached_and_the_next_call_recomputes():
    cache, _ = _cache()
    factory = Counter(fail_first=1)
    with pytest.raises(RuntimeError):
        await cache.get_or_compute("k", factory)
    assert len(cache) == 0 and cache.inflight_count == 0
    assert await cache.get_or_compute("k", factory) == "value-2"  # recomputed
    assert await cache.get_or_compute("k", factory) == "value-2" and factory.calls == 2  # and now cached


async def test_a_failure_is_delivered_to_every_waiting_caller_and_cleaned_up():
    cache, _ = _cache()
    factory = Counter(delay=0.03, fail_first=1)
    results = await asyncio.gather(*(cache.get_or_compute("k", factory) for _ in range(5)), return_exceptions=True)
    assert all(isinstance(r, RuntimeError) for r in results) and factory.calls == 1
    assert len(cache) == 0 and cache.inflight_count == 0


# ------------------------------------------------------------------ size and expiry


async def test_the_cache_size_stays_bounded_and_evicts_the_least_recently_used():
    cache, metrics = _cache(max_items=5)
    for i in range(20):
        await cache.get_or_compute(f"k{i}", Counter())
    assert len(cache) == 5 and metrics.counter("cache_evictions_total") == 15
    assert cache._get("k19")[0] and not cache._get("k0")[0]


async def test_expired_entries_are_removed_even_if_never_read_again():
    clock = Clock()
    cache, metrics = _cache(ttl=60, clock=clock)
    for i in range(10):
        await cache.get_or_compute(f"old{i}", Counter())
    assert len(cache) == 10
    clock.now += 61  # all ten are now expired, and nobody asks for them again
    await cache.get_or_compute("fresh", Counter())  # any later store purges them
    assert len(cache) == 1 and metrics.counter("cache_expired_purged_total") == 10


async def test_an_entry_expires_exactly_after_the_ttl():
    clock = Clock()
    cache, _ = _cache(ttl=60, clock=clock)
    factory = Counter()
    await cache.get_or_compute("k", factory)
    clock.now += 60
    await cache.get_or_compute("k", factory)
    assert factory.calls == 1  # still valid at exactly ttl
    clock.now += 1
    await cache.get_or_compute("k", factory)
    assert factory.calls == 2


async def test_with_a_zero_ttl_nothing_is_stored_but_concurrent_callers_still_share_one_call():
    cache, _ = _cache(ttl=0)
    factory = Counter(delay=0.03)
    await asyncio.gather(*(cache.get_or_compute("k", factory) for _ in range(4)))
    assert factory.calls == 1 and len(cache) == 0
    await cache.get_or_compute("k", factory)
    assert factory.calls == 2


# ------------------------------------------------------------------ cancellation


async def test_when_the_only_waiter_is_cancelled_the_upstream_call_is_cancelled_and_nothing_is_cached():
    cache, metrics = _cache()
    factory = Counter(delay=5.0)
    waiter = asyncio.ensure_future(cache.get_or_compute("k", factory))
    await asyncio.sleep(0.05)
    assert cache.inflight_count == 1
    waiter.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiter
    await asyncio.sleep(0.05)
    assert factory.finished == 0, "the model call must not keep running for a result nobody wants"
    assert cache.inflight_count == 0 and len(cache) == 0 and metrics.counter("inflight_cancelled_total") == 1
    fresh = Counter()
    assert await cache.get_or_compute("k", fresh) == "value-1" and fresh.calls == 1  # the key is usable again


async def test_when_one_of_several_waiters_is_cancelled_the_shared_call_continues_and_is_cached():
    cache, metrics = _cache()
    factory = Counter(delay=0.15)
    first = asyncio.ensure_future(cache.get_or_compute("k", factory))
    second = asyncio.ensure_future(cache.get_or_compute("k", factory))
    await asyncio.sleep(0.03)
    first.cancel()  # the caller that started the computation leaves
    assert await second == "value-1"
    assert factory.calls == 1 and factory.finished == 1 and metrics.counter("inflight_cancelled_total") == 0
    assert cache.inflight_count == 0 and len(cache) == 1
    again = Counter()
    assert await cache.get_or_compute("k", again) == "value-1" and again.calls == 0  # the result was stored by the computation itself


async def test_cancelling_one_key_does_not_disturb_another():
    cache, _ = _cache()
    slow, other = Counter(delay=5.0), Counter(delay=0.05)
    victim = asyncio.ensure_future(cache.get_or_compute("slow", slow))
    survivor = asyncio.ensure_future(cache.get_or_compute("other", other))
    await asyncio.sleep(0.02)
    victim.cancel()
    assert await survivor == "value-1"
    assert cache.inflight_count == 0 and len(cache) == 1


async def test_a_waiter_that_joins_after_the_first_left_keeps_the_flight_alive():
    cache, _ = _cache()
    factory = Counter(delay=0.2)
    first = asyncio.ensure_future(cache.get_or_compute("k", factory))
    await asyncio.sleep(0.03)
    second = asyncio.ensure_future(cache.get_or_compute("k", factory))  # joins the running flight
    await asyncio.sleep(0.01)
    first.cancel()
    assert await second == "value-1" and factory.calls == 1
