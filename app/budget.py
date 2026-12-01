"""A budget on the TOTAL number of Gemini calls this process makes in a sliding window (default: per hour).

The per-address rate limit and the concurrency cap bound how fast calls happen and how many run at once, but not how many there are in total: 60
different addresses, each within its own limit, made 720 model calls in a probe. This budget bounds the total, so a runaway client, a loop or a
public deployment without authentication spends at most a known number of calls (and so a known amount of quota or money) per window.

  * it counts upstream attempts, retries included, at the moment a call actually starts (not while it waits for a free slot);
  * answers served from the cache or shared with another caller cost nothing, because no call is made;
  * when it is spent the call is refused with HTTP 429 and an exact `Retry-After`, never retried, and nothing is sent to Gemini;
  * `limit == 0` disables it.
In-process, like the rate limiter and the cache: several workers each have their own budget.
"""

from __future__ import annotations

import math
import time
from collections import deque
from collections.abc import Callable

from app.errors import CallBudgetExhaustedError
from app.metrics import Metrics
from app.metrics import metrics as default_metrics


class CallBudget:
    """Sliding-window counter of the Gemini calls this process makes. `acquire()` records one call or raises CallBudgetExhaustedError; a
    `limit` of 0 disables the budget.
    """

    def __init__(
        self,
        limit: int,
        window_seconds: float = 3600.0,
        clock: Callable[[], float] = time.monotonic,
        metrics: Metrics | None = None,
    ) -> None:
        self._limit = limit
        self._window = window_seconds
        self._clock = clock
        self._metrics = metrics or default_metrics
        self._calls: deque[float] = deque()

    @property
    def limit(self) -> int:
        """The most calls allowed per window (0 means unlimited)."""
        return self._limit

    def used(self) -> int:
        """How many calls were made in the current window (expired ones are dropped first)."""
        self._expire()
        return len(self._calls)

    def _expire(self) -> None:
        now = self._clock()
        while self._calls and now - self._calls[0] >= self._window:
            self._calls.popleft()

    def acquire(self) -> None:
        """Record one call, or raise CallBudgetExhaustedError with the exact time until a slot frees up."""
        if self._limit == 0:
            return
        self._expire()
        if len(self._calls) >= self._limit:
            self._metrics.inc("gemini_budget_rejections_total")
            wait = self._calls[0] + self._window - self._clock()
            raise CallBudgetExhaustedError(retry_after=max(1, math.ceil(wait)))
        self._calls.append(self._clock())
