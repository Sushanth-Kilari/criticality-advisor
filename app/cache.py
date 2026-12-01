"""Small TTL cache with in-flight de-duplication and cancellation-safe cleanup.

* Identical concurrent requests share ONE upstream computation (a "flight"); the other callers wait for it.
* A result is stored by the computation itself when it finishes, not by whichever caller happens to be waiting, so a caller that
  disconnects can never cause a finished (and paid for) result to be thrown away.
* Callers are counted. When the LAST caller waiting for a flight is cancelled, the flight is cancelled too, so no model call keeps
  running (and spending quota) for a result nobody wants. While at least one caller still waits, it keeps running.
* Failures and cancellations are never stored. Expired entries are purged on every store; the size is bounded (least recently used
  entries are evicted first).
"""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

from app.metrics import Metrics
from app.metrics import metrics as default_metrics

T = TypeVar("T")


class _Flight:
    __slots__ = ("task", "waiters")

    def __init__(self, task: asyncio.Future[Any]) -> None:
        self.task = task
        self.waiters = 0


class ResultCache:
    """TTL cache of finished results with in-flight de-duplication (see the module docstring). A `ttl_seconds` of 0 or less stores
    nothing, but identical concurrent requests still share one computation.
    """

    def __init__(
        self,
        ttl_seconds: int,
        max_items: int = 256,
        clock: Callable[[], float] = time.monotonic,
        metrics: Metrics | None = None,
    ) -> None:
        self._ttl = ttl_seconds
        self._max = max_items
        self._clock = clock
        self._metrics = metrics or default_metrics
        self._items: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self._inflight: dict[str, _Flight] = {}

    # ------------------------------------------------------------------ introspection (tests, metrics)

    def __len__(self) -> int:
        return len(self._items)

    @property
    def inflight_count(self) -> int:
        """Number of computations running right now (for tests and metrics)."""
        return len(self._inflight)

    # ------------------------------------------------------------------ storage

    def _get(self, key: str) -> tuple[bool, Any]:
        entry = self._items.get(key)
        if entry is None:
            return False, None
        if self._clock() - entry[0] > self._ttl:
            del self._items[key]
            self._metrics.inc("cache_expired_purged_total")
            return False, None
        self._items.move_to_end(key)
        return True, entry[1]

    def _purge_expired(self) -> None:
        now = self._clock()
        stale = [k for k, (stored_at, _) in self._items.items() if now - stored_at > self._ttl]
        for k in stale:
            del self._items[k]
        if stale:
            self._metrics.inc("cache_expired_purged_total", len(stale))

    def _put(self, key: str, value: Any) -> None:
        if self._ttl <= 0:
            return
        self._purge_expired()
        self._items[key] = (self._clock(), value)
        self._items.move_to_end(key)
        while len(self._items) > self._max:
            self._items.popitem(last=False)
            self._metrics.inc("cache_evictions_total")

    def _finished(self, key: str, flight: _Flight, task: asyncio.Future[Any]) -> None:
        """Runs when a computation ends, however it ends: clean up first, store only a successful result."""
        if self._inflight.get(key) is flight:
            del self._inflight[key]
        if task.cancelled():
            return
        if task.exception() is None:  # also marks a failure as retrieved, so an unwatched failure raises no warning
            self._put(key, task.result())

    # ------------------------------------------------------------------ public

    async def get_or_compute(self, key: str, factory: Callable[[], Awaitable[T]]) -> T:
        """Return the stored result for `key`, or run `factory()` once and share that one computation with every concurrent caller of the
        same key. A successful result is stored when it finishes; if the last waiting caller is cancelled, the computation is
        cancelled too.
        """
        hit, value = self._get(key)
        if hit:
            self._metrics.inc("cache_hits_total")
            return value  # type: ignore[no-any-return]
        flight = self._inflight.get(key)
        if flight is None:
            self._metrics.inc("cache_misses_total")
            task = asyncio.ensure_future(factory())
            flight = _Flight(task)
            self._inflight[key] = flight
            task.add_done_callback(lambda t, k=key, f=flight: self._finished(k, f, t))
        else:
            self._metrics.inc("cache_dedup_joins_total")
        flight.waiters += 1
        try:
            return await asyncio.shield(flight.task)  # type: ignore[no-any-return]
        finally:
            flight.waiters -= 1
            if flight.waiters == 0 and not flight.task.done():
                flight.task.cancel()  # nobody is waiting any more: stop spending on it
                self._metrics.inc("inflight_cancelled_total")

    def clear(self) -> None:
        """Drop every stored result. Computations that are still running are not touched."""
        self._items.clear()
