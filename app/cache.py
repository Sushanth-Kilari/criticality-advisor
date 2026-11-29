"""Small TTL cache with in-flight de-duplication (identical concurrent requests share one model call)."""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

T = TypeVar("T")


class ResultCache:
    def __init__(self, ttl_seconds: int, max_items: int = 256, clock: Callable[[], float] = time.monotonic) -> None:
        self._ttl = ttl_seconds
        self._max = max_items
        self._clock = clock
        self._items: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self._inflight: dict[str, asyncio.Future[Any]] = {}

    def _get(self, key: str) -> tuple[bool, Any]:
        entry = self._items.get(key)
        if entry is None:
            return False, None
        if self._clock() - entry[0] > self._ttl:
            del self._items[key]
            return False, None
        self._items.move_to_end(key)
        return True, entry[1]

    def _put(self, key: str, value: Any) -> None:
        if self._ttl <= 0:
            return
        self._items[key] = (self._clock(), value)
        self._items.move_to_end(key)
        while len(self._items) > self._max:
            self._items.popitem(last=False)

    async def get_or_compute(self, key: str, factory: Callable[[], Awaitable[T]]) -> T:
        hit, value = self._get(key)
        if hit:
            return value  # type: ignore[no-any-return]
        task = self._inflight.get(key)
        if task is None:
            task = asyncio.ensure_future(factory())
            self._inflight[key] = task
            task.add_done_callback(lambda t, k=key: self._inflight.pop(k, None) if self._inflight.get(k) is t else None)
        value = await asyncio.shield(task)  # one waiter cancelling must not cancel the shared call
        self._put(key, value)
        return value  # type: ignore[no-any-return]

    def clear(self) -> None:
        self._items.clear()
