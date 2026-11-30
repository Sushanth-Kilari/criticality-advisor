"""The rate limiter's memory is bounded, and the bound cannot be used to get around the limit.

Design under test (see RateLimiter): at most `max_clients` entries; idle ones are swept first (at most once a second); a client that is still
not tracked is counted in ONE shared overflow bucket with the same limit. So a flood of unique addresses cannot grow the table and cannot
earn an allowance per address; the trade-off (new clients share one allowance while the table is full of active ones) is stated, not hidden.
X-Forwarded-For is never trusted: the client identity is the socket peer, with an IPv6 address reduced to its /64.
"""

from __future__ import annotations

import asyncio

import httpx
import pytest

from app.config import Settings
from app.errors import RateLimitedError
from app.main import OVERFLOW_CLIENT, RateLimiter, client_key, create_app
from app.metrics import Metrics
from tests.test_service import FakeGateway

KEY = "k" * 20


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def _try(rl: RateLimiter, client: str, cost: int = 1) -> int | None:
    """None if admitted, else the Retry-After seconds."""
    try:
        rl.check(client, cost)
    except RateLimitedError as exc:
        return exc.retry_after
    return None


# ------------------------------------------------------------------ high cardinality: bounded state, no easy bypass


def test_a_flood_of_unique_clients_cannot_grow_the_table_beyond_the_bound():
    clock = Clock()
    rl = RateLimiter(3, 60, clock=clock, max_clients=100)
    for i in range(20_000):
        _try(rl, f"10.{i // 65536}.{(i // 256) % 256}.{i % 256}")
        assert rl.tracked_clients <= 100
    assert rl.tracked_clients <= 100


def test_a_flood_of_unique_clients_cannot_earn_an_allowance_per_address():
    clock = Clock()
    limit, cap = 3, 100
    rl = RateLimiter(limit, 60, clock=clock, max_clients=cap)
    admitted = sum(1 for i in range(20_000) if _try(rl, f"198.51.{i // 256 % 256}.{i % 256}.x{i}") is None)
    # (cap - 1) clients get their own allowance of one request each here, and everyone else shares the overflow allowance: nothing more
    assert admitted <= (cap - 1) + limit
    assert admitted >= limit  # the limiter still serves people: it throttles, it does not shut down


def test_excess_clients_are_throttled_never_waved_through_and_get_an_exact_retry_after():
    clock = Clock()
    rl = RateLimiter(2, 60, clock=clock, max_clients=3)  # two real slots + the overflow bucket
    assert _try(rl, "a") is None and _try(rl, "b") is None  # both slots taken (each has used 1 of 2)
    assert _try(rl, "c") is None and _try(rl, "d") is None  # overflow allowance of 2, shared by c and d
    clock.now = 10.0
    assert _try(rl, "e") == 50  # a third unseen client: refused, told when the oldest shared hit leaves the window
    assert _try(rl, "f") == 50
    clock.now = 59.5
    assert _try(rl, "g") == 1  # rounded up, never 0
    clock.now = 60.5
    assert _try(rl, "h") is None  # the shared hits at t=0 have left the window: admitted again


def test_clients_already_tracked_keep_their_own_allowance_while_the_overflow_bucket_is_exhausted():
    clock = Clock()
    rl = RateLimiter(2, 60, clock=clock, max_clients=3)
    assert _try(rl, "a") is None and _try(rl, "b") is None
    for newcomer in ("x", "y", "z"):
        _try(rl, newcomer)
    assert _try(rl, "x") is not None  # the overflow bucket is spent
    assert _try(rl, "a") is None  # but a is tracked and has one request left of its own
    assert _try(rl, "a") is not None  # then a is limited by its own count, exactly as before


def test_idle_clients_are_reclaimed_so_newcomers_get_their_own_slot_again():
    clock = Clock()
    rl = RateLimiter(1, 60, clock=clock, max_clients=4)
    for name in ("a", "b", "c"):
        assert _try(rl, name) is None
    assert _try(rl, "d") is None and _try(rl, "e") is not None  # d took the overflow allowance; e shares it
    assert rl.tracked_clients == 4
    clock.now = 61.0  # everyone has been idle for more than a window
    assert _try(rl, "f") is None  # the sweep frees the idle slots and f is tracked on its own
    assert rl.tracked_clients <= 4
    assert OVERFLOW_CLIENT not in rl._hits  # the idle overflow bucket was reclaimed too
    assert _try(rl, "g") is None and _try(rl, "h") is None  # newcomers get their own slots, not a shared one


def test_the_full_table_is_swept_at_most_once_a_second_so_a_flood_cannot_make_every_request_pay_for_a_sweep():
    clock = Clock()
    rl = RateLimiter(5, 60, clock=clock, max_clients=50)
    sweeps = []
    real_sweep = rl._sweep
    rl._sweep = lambda now: (sweeps.append(now), real_sweep(now))[1]
    for i in range(5_000):
        _try(rl, f"flood-{i}")
    assert len(sweeps) == 1  # the clock never advanced, so only the first full table triggered a sweep
    clock.now = 1.5
    for i in range(5_000, 5_100):
        _try(rl, f"flood-{i}")
    assert len(sweeps) == 2


def test_a_refused_request_from_an_unseen_client_does_not_create_state():
    rl = RateLimiter(2, 60, clock=Clock(), max_clients=100)
    for i in range(1_000):
        assert _try(rl, f"c{i}", cost=3) is not None  # more than the whole allowance: always refused
    assert rl.tracked_clients == 0


def test_the_overflow_hook_is_called_once_per_request_that_was_counted_in_the_shared_bucket():
    seen = []
    rl = RateLimiter(100, 60, clock=Clock(), max_clients=3, on_overflow=lambda: seen.append(1))
    for name in ("a", "b"):
        _try(rl, name)
    assert seen == []
    for name in ("c", "d", "e"):
        _try(rl, name)
    assert len(seen) == 3


def test_a_bound_below_two_is_rejected():
    with pytest.raises(ValueError):
        RateLimiter(1, max_clients=1)


# ------------------------------------------------------------------ existing semantics are intact


def test_limits_cost_and_retry_after_are_still_exact():
    clock = Clock()
    rl = RateLimiter(5, 60, clock=clock)
    assert _try(rl, "a", 3) is None
    clock.now = 20.0
    assert _try(rl, "a", 2) is None
    assert _try(rl, "a", 1) == 40  # the 3 hits at t=0 free one slot at t=60
    assert _try(rl, "a", 4) == 60  # needs 4 hits gone: the 3 at t=0 are not enough, the 4th-oldest (t=20) leaves at t=80
    clock.now = 60.5
    assert _try(rl, "a", 3) is None
    assert _try(rl, "other") is None  # another client is never affected


# ------------------------------------------------------------------ identity: IPv6 /64, no X-Forwarded-For


def test_client_identity_is_the_peer_address_with_ipv6_reduced_to_its_64_prefix():
    assert client_key("203.0.113.9") == "203.0.113.9"
    assert client_key("2001:db8:1:2::1") == client_key("2001:db8:1:2:ffff:ffff:ffff:ffff") == "2001:db8:1:2::/64"
    assert client_key("2001:db8:1:2::1") != client_key("2001:db8:1:3::1")
    assert client_key("::ffff:203.0.113.9") == "203.0.113.9"  # an IPv4 client on a dual-stack socket is one client
    assert client_key("testclient") == "testclient" and client_key("unknown") == "unknown"


def test_one_ipv6_subscriber_cannot_multiply_its_allowance_by_changing_the_low_64_bits():
    rl = RateLimiter(3, 60, clock=Clock())
    admitted = sum(1 for i in range(2_000) if _try(rl, f"2001:db8:aaaa:bbbb:{i:x}::{i:x}") is None)
    assert admitted == 3 and rl.tracked_clients == 1


# ------------------------------------------------------------------ over HTTP


def _app(**kw):
    settings = Settings(_env_file=None, GEMINI_API_KEY=KEY, cache_ttl_seconds=0, **kw)
    registry = Metrics()
    return create_app(settings, FakeGateway(), registry), registry


def _from(app, ip: str) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=(ip, 50000)), base_url="http://test")


def test_x_forwarded_for_is_ignored_so_it_cannot_be_used_to_get_a_fresh_allowance():
    async def run():
        app, _ = _app(rate_limit_per_minute=2)
        async with _from(app, "203.0.113.5") as c:
            codes = []
            for i in range(5):
                r = await c.post(
                    "/api/assess/ecommerce",
                    json={"scenario_id": "ecom-order-status"},
                    headers={"X-Forwarded-For": f"198.51.100.{i}", "X-Real-IP": f"198.51.100.{i}", "Forwarded": f"for=198.51.100.{i}"},
                )
                codes.append(r.status_code)
            return codes

    assert asyncio.run(run()) == [200, 200, 429, 429, 429]


def test_over_http_a_flood_from_many_addresses_is_bounded_throttled_with_retry_after_and_counted():
    async def run():
        app, registry = _app(rate_limit_per_minute=1, rate_limit_max_clients=3)  # two real slots + the overflow bucket
        results = []
        for i in range(10):
            async with _from(app, f"192.0.2.{i + 1}") as c:
                r = await c.post("/api/assess/ecommerce", json={"scenario_id": "ecom-order-status"})
                results.append((r.status_code, r.headers.get("retry-after")))
        return results, registry.counter("rate_limit_overflow_total")

    results, overflow = asyncio.run(run())
    codes = [code for code, _ in results]
    assert codes[:3] == [200, 200, 200]  # two tracked clients + the single request the shared bucket allows
    assert codes[3:] == [429] * 7
    assert all(retry and int(retry) >= 1 for code, retry in results if code == 429)
    assert overflow == 8  # every request counted in the shared bucket, admitted or not


def test_concurrent_requests_from_one_client_are_limited_exactly():
    async def run():
        app, _ = _app(rate_limit_per_minute=5)
        async with _from(app, "203.0.113.77") as c:
            rs = await asyncio.gather(*[c.post("/api/assess/ecommerce", json={"scenario_id": "ecom-order-status"}) for _ in range(40)])
        return sorted(r.status_code for r in rs)

    codes = asyncio.run(run())
    assert codes.count(200) == 5 and codes.count(429) == 35


def test_the_bound_is_configurable_and_validated():
    assert Settings(_env_file=None, GEMINI_API_KEY=KEY).rate_limit_max_clients == 10_000
    assert Settings(_env_file=None, GEMINI_API_KEY=KEY, RATE_LIMIT_MAX_CLIENTS=500).rate_limit_max_clients == 500
    with pytest.raises(ValueError):
        Settings(_env_file=None, GEMINI_API_KEY=KEY, rate_limit_max_clients=1)
