"""In-process, bounded, content-free metrics.

Only a fixed set of metric names is accepted, and a metric can only be a counter, a gauge or a duration series, so nothing the user
typed (a prompt, patient-like text), no key and no header value can ever become a label or a value. Duration series keep the most
recent `window` observations (bounded memory) and report count, mean, p50, p95 and max over that window.

This is an in-process view for one worker: it is not a time-series database, it resets when the process restarts, and with several
workers each reports only its own numbers. Token usage is recorded only when the provider supplies it; nothing is estimated.
"""

from __future__ import annotations

import math
from collections import defaultdict, deque

COUNTERS = frozenset(
    {
        "http_requests_total",
        "http_status_2xx",
        "http_status_3xx",
        "http_status_4xx",
        "http_status_5xx",
        "gemini_calls_total",
        "gemini_call_errors_total",
        "gemini_retries_total",
        "gemini_fallback_total",
        "gemini_timeouts_total",
        "gemini_budget_rejections_total",
        "auth_rejections_total",
        "rate_limit_overflow_total",
        "cache_hits_total",
        "cache_misses_total",
        "cache_dedup_joins_total",
        "cache_evictions_total",
        "cache_expired_purged_total",
        "inflight_cancelled_total",
        "tokens_input_total",
        "tokens_output_total",
        "token_usage_reported_calls_total",
        "report_partial_total",
        "report_failed_total",
    }
)
SERIES = frozenset(
    {
        "http_request_seconds",
        "task_seconds_assess",
        "task_seconds_quantum",
        "task_seconds_ask",
        "task_seconds_report",
        "gemini_call_seconds",
        "gemini_queue_wait_seconds",
    }
)
GAUGES = frozenset({"gemini_inflight", "gemini_concurrency_limit"})


def _percentile(sorted_values: list[float], q: float) -> float:
    """Nearest-rank percentile of an ascending list (q in 0..1)."""
    if not sorted_values:
        return 0.0
    rank = max(1, math.ceil(q * len(sorted_values)))
    return sorted_values[rank - 1]


class Metrics:
    """Fixed-name, in-process counters, gauges and duration series. A name outside the fixed sets raises ValueError, so no user text can
    ever become a metric.
    """

    def __init__(self, window: int = 512) -> None:
        self._window = window
        self._counters: dict[str, int] = defaultdict(int)
        self._gauges: dict[str, int] = defaultdict(int)
        self._series: dict[str, deque[float]] = defaultdict(lambda: deque(maxlen=window))

    def inc(self, name: str, amount: int = 1) -> None:
        """Add to a counter (the name must be in COUNTERS)."""
        if name not in COUNTERS:
            raise ValueError(f"unknown counter {name!r}")
        self._counters[name] += amount

    def observe(self, name: str, seconds: float) -> None:
        """Record a duration in seconds in a bounded window (the name must be in SERIES)."""
        if name not in SERIES:
            raise ValueError(f"unknown duration series {name!r}")
        self._series[name].append(max(0.0, float(seconds)))

    def gauge_add(self, name: str, amount: int) -> None:
        """Change a gauge by `amount` (the name must be in GAUGES)."""
        if name not in GAUGES:
            raise ValueError(f"unknown gauge {name!r}")
        self._gauges[name] += amount

    def gauge_set(self, name: str, value: int) -> None:
        """Set a gauge to `value` (the name must be in GAUGES)."""
        if name not in GAUGES:
            raise ValueError(f"unknown gauge {name!r}")
        self._gauges[name] = value

    def counter(self, name: str) -> int:
        """Current value of a counter (0 if it was never incremented)."""
        return self._counters.get(name, 0)

    def reset(self) -> None:
        """Clear every counter, gauge and series (tests)."""
        self._counters.clear()
        self._gauges.clear()
        self._series.clear()

    def snapshot(self) -> dict:
        """A content-free summary: counters, gauges, duration percentiles (count, mean, p50, p95, max over the recent window) and derived
        rates.
        """
        durations = {}
        for name in sorted(SERIES):
            values = sorted(self._series.get(name, ()))
            if values:
                durations[name] = {
                    "count_in_window": len(values),
                    "mean_ms": round(sum(values) / len(values) * 1000, 2),
                    "p50_ms": round(_percentile(values, 0.50) * 1000, 2),
                    "p95_ms": round(_percentile(values, 0.95) * 1000, 2),
                    "max_ms": round(values[-1] * 1000, 2),
                }
        requests = self.counter("http_requests_total")
        lookups = self.counter("cache_hits_total") + self.counter("cache_misses_total") + self.counter("cache_dedup_joins_total")
        return {
            "counters": {name: self._counters.get(name, 0) for name in sorted(COUNTERS)},
            "gauges": {name: self._gauges.get(name, 0) for name in sorted(GAUGES)},
            "durations": durations,
            "derived": {
                "http_5xx_rate": round(self.counter("http_status_5xx") / requests, 4) if requests else None,
                "http_4xx_rate": round(self.counter("http_status_4xx") / requests, 4) if requests else None,
                "cache_hit_rate": round(self.counter("cache_hits_total") / lookups, 4) if lookups else None,
                "gemini_error_rate": (
                    round(self.counter("gemini_call_errors_total") / self.counter("gemini_calls_total"), 4)
                    if self.counter("gemini_calls_total")
                    else None
                ),
            },
            "notes": [
                "In-process, single worker, resets on restart; durations cover the most recent observations only.",
                "Contains no prompts, patient data, keys or headers. Token counts appear only when the provider reports them.",
            ],
        }


metrics = Metrics()  # the process-wide registry used by the application
