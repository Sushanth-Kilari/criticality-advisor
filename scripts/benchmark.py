"""Reproducible benchmark of the application's OWN overhead, with a local fake Gemini model. It never calls Gemini.

    python scripts/benchmark.py                       # print results
    python scripts/benchmark.py --write docs/BENCHMARK.md
    python scripts/benchmark.py --iterations 120 --latency-ms 80 --concurrency 1 2 4 8 --repeats 5

What is measured, honestly:
  * The model is MOCKED: a local object that waits a fixed `--latency-ms` (asyncio.sleep) and returns a valid reply. The real
    GeminiGateway runs around it (concurrency limit, retry policy, hard timeout, error translation, metrics), and the real
    AdvisorService, cache and policy engine run in front of it. So the numbers show scheduling, queueing, caching and per-request
    overhead of THIS code. They say nothing about how fast Gemini answers: real analyses took on the order of a minute or two in the
    only live run recorded (docs/LIVE_VERIFICATION.md), several orders of magnitude more than the mocked latency used here.
  * Latency is per request, from the moment it is issued to the moment the result is returned, measured with time.perf_counter.
    p50/p95 use nearest-rank over all requests of a run, then the MEDIAN across repeats is reported (with the min-max range of the
    throughput) because one run on a shared machine is noisy.
  * The HTTP rows drive the ASGI application in-process (httpx ASGITransport): they include routing, middleware, validation and JSON
    encoding but no sockets and no network.
It is a development tool: it imports the test fixtures for a valid model reply, so it needs the dev requirements.
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import json
import math
import os
import platform
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402
from langchain_core.runnables import RunnableLambda  # noqa: E402

from app.cache import ResultCache  # noqa: E402
from app.config import Settings  # noqa: E402
from app.llm import GeminiGateway  # noqa: E402
from app.main import create_app  # noqa: E402
from app.metrics import Metrics  # noqa: E402
from app.schemas import Domain, DomainRequest  # noqa: E402
from app.service import AdvisorService  # noqa: E402
from tests.conftest import valid_domain_payload, valid_quantum_level_payload  # noqa: E402


class MockModel:
    """Stands in for ChatGoogleGenerativeAI: fixed latency, valid reply, optional deterministic transient faults."""

    def __init__(self, latency: float, fail_every: int = 0) -> None:
        self.latency, self.fail_every = latency, fail_every
        self.calls = 0
        self.inflight = 0
        self.max_inflight = 0

    def with_structured_output(self, schema, method="json_schema", **_):
        title = schema.get("title", "")

        async def run(prompt_value, config=None):
            self.calls += 1
            number = self.calls
            self.inflight += 1
            self.max_inflight = max(self.max_inflight, self.inflight)
            try:
                if self.latency:
                    await asyncio.sleep(self.latency)
                if self.fail_every and number % self.fail_every == 0:
                    raise TimeoutError("injected transient fault")  # retried by the gateway, like a real timeout
                return copy.deepcopy(valid_domain_payload() if title == "DomainAssessmentLLM" else valid_quantum_level_payload())
            finally:
                self.inflight -= 1

        return RunnableLambda(run)


async def _instant_sleep(_: float) -> None:
    return None  # retries do not wait: this benchmark measures the application, not backoff timers


def build(latency: float, concurrency: int, ttl: int, fail_every: int = 0, attempts: int = 3):
    settings = Settings(
        _env_file=None,
        GEMINI_API_KEY="benchmark-key-not-real-000000",
        GEMINI_MODEL="mock",
        gemini_max_concurrency=concurrency,
        gemini_max_attempts=attempts,
        cache_ttl_seconds=ttl,
        rate_limit_per_minute=600,
    )
    metrics = Metrics()
    model = MockModel(latency, fail_every)
    gateway = GeminiGateway(settings, model_factory=lambda: model, sleep=_instant_sleep, metrics=metrics)
    return AdvisorService(gateway, settings, ResultCache(ttl, metrics=metrics), metrics=metrics), model, metrics


def percentile(values: list[float], q: float) -> float:
    """Nearest-rank percentile."""
    ordered = sorted(values)
    return ordered[max(1, math.ceil(q * len(ordered))) - 1] if ordered else 0.0


def request(i: int, same: bool) -> DomainRequest:
    return DomainRequest(task="Send order status emails to customers" if same else f"Send order status email number {i} to customers")


async def timed(svc: AdvisorService, req: DomainRequest, errors: list) -> float:
    started = time.perf_counter()
    try:
        await svc.assess(Domain.ECOMMERCE, req)
    except Exception as exc:
        errors.append(type(exc).__name__)
    return time.perf_counter() - started


async def scenario(
    name: str, n: int, latency: float, concurrency: int, ttl: int, mode: str, same: bool, fail_every: int = 0, attempts: int = 3
) -> dict:
    svc, model, metrics = build(latency, concurrency, ttl, fail_every, attempts)
    errors: list = []
    started = time.perf_counter()
    if mode == "sequential":
        latencies = [await timed(svc, request(i, same), errors) for i in range(n)]
    else:  # all issued at once
        latencies = list(await asyncio.gather(*(timed(svc, request(i, same), errors) for i in range(n))))
    wall = time.perf_counter() - started
    return {
        "scenario": name,
        "requests": n,
        "wall_s": wall,
        "throughput_rps": n / wall,
        "p50_ms": percentile(latencies, 0.50) * 1000,
        "p95_ms": percentile(latencies, 0.95) * 1000,
        "max_ms": max(latencies) * 1000,
        "first_ms": latencies[0] * 1000,
        "repeat_median_ms": statistics.median(latencies[1:]) * 1000 if n > 1 else None,
        "error_rate": len(errors) / n,
        "upstream_calls": model.calls,
        "max_in_flight": model.max_inflight,
        "retries": metrics.counter("gemini_retries_total"),
        "cache_hits": metrics.counter("cache_hits_total"),
        "dedup_joins": metrics.counter("cache_dedup_joins_total"),
    }


async def http_scenario(n: int, concurrency: int) -> dict:
    app = create_app(
        Settings(_env_file=None, GEMINI_API_KEY="benchmark-key-not-real-000000", rate_limit_per_minute=600), registry=Metrics()
    )
    sem = asyncio.Semaphore(concurrency)
    latencies: list[float] = []
    errors = 0
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://bench") as client:

        async def one() -> None:
            nonlocal errors
            async with sem:
                started = time.perf_counter()
                response = await client.post("/api/policy/ecommerce", json={"scenario_id": "ecom-refund-high"})
                latencies.append(time.perf_counter() - started)
                errors += response.status_code != 200

        started = time.perf_counter()
        await asyncio.gather(*(one() for _ in range(n)))
        wall = time.perf_counter() - started
    return {
        "scenario": f"G. HTTP in-process, deterministic route, {concurrency} client(s)",
        "requests": n,
        "wall_s": wall,
        "throughput_rps": n / wall,
        "p50_ms": percentile(latencies, 0.50) * 1000,
        "p95_ms": percentile(latencies, 0.95) * 1000,
        "max_ms": max(latencies) * 1000,
        "error_rate": errors / n,
    }


def median_runs(runs: list[dict]) -> dict:
    out = {"scenario": runs[0]["scenario"], "requests": runs[0]["requests"]}
    for key in ("throughput_rps", "p50_ms", "p95_ms", "max_ms", "error_rate"):
        out[key] = statistics.median(r[key] for r in runs)
    out["throughput_min"], out["throughput_max"] = min(r["throughput_rps"] for r in runs), max(r["throughput_rps"] for r in runs)
    for key in ("first_ms", "repeat_median_ms", "upstream_calls", "max_in_flight", "retries", "cache_hits", "dedup_joins"):
        if key in runs[0]:
            values = [r[key] for r in runs if r[key] is not None]
            out[key] = statistics.median(values) if values else None
    return out


async def run_all(n: int, latency_ms: float, levels: list[int], repeats: int) -> list[dict]:
    latency = latency_ms / 1000
    plan = [lambda: scenario("A. Sequential, cache off, distinct requests", n, latency, 4, 0, "sequential", False)]
    for level in levels:
        plan.append(
            lambda level=level: scenario(f"B. Concurrent burst, limit {level}, cache off, distinct", n, latency, level, 0, "burst", False)
        )
    plan += [
        lambda: scenario("C1. Identical requests one after another, cache OFF", n, latency, 4, 0, "sequential", True),
        lambda: scenario("C2. Identical requests one after another, cache ON", n, latency, 4, 900, "sequential", True),
        lambda: scenario("D. Identical burst at once, cache ON (in-flight de-duplication)", n, latency, 4, 900, "burst", True),
        lambda: scenario(
            "E1. Burst, 1 in 10 upstream calls fails once, retries on", n, latency, 4, 0, "burst", False, fail_every=10, attempts=3
        ),
        lambda: scenario("E2. Same faults, retries off (1 attempt)", n, latency, 4, 0, "burst", False, fail_every=10, attempts=1),
        lambda: scenario("F. Application overhead only: mock latency 0, sequential", n, 0.0, 4, 0, "sequential", False),
    ]
    results = []
    for make in plan:
        results.append(median_runs([await make() for _ in range(repeats)]))
    for clients in (1, 16):
        results.append(median_runs([await http_scenario(max(n, 100), clients) for _ in range(repeats)]))
    return results


def machine() -> dict:
    loop = asyncio.new_event_loop()
    name = type(loop).__name__
    loop.close()
    return {
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "event_loop": name,
    }


def fmt(value, digits=1):
    return "-" if value is None else f"{value:.{digits}f}"


def by_prefix(results: list[dict], prefix: str) -> dict:
    return next(r for r in results if r["scenario"].startswith(prefix))


def markdown(results: list[dict], meta: dict, args) -> str:
    rows = [
        "| Scenario | Requests | Throughput, req/s (min-max) | p50 (ms) | p95 (ms) | Max (ms) | Error rate | Upstream calls | Max in flight | Retries |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        rows.append(
            f"| {r['scenario']} | {r['requests']} | {fmt(r['throughput_rps'])} ({fmt(r['throughput_min'], 0)}-{fmt(r['throughput_max'], 0)}) | "
            f"{fmt(r['p50_ms'])} | {fmt(r['p95_ms'])} | {fmt(r['max_ms'])} | {r['error_rate']:.0%} | {fmt(r.get('upstream_calls'), 0)} | "
            f"{fmt(r.get('max_in_flight'), 0)} | {fmt(r.get('retries'), 0)} |"
        )
    lo, hi = min(args.concurrency), max(args.concurrency)
    a, b_lo, b_hi = (
        by_prefix(results, "A."),
        by_prefix(results, f"B. Concurrent burst, limit {lo},"),
        by_prefix(results, f"B. Concurrent burst, limit {hi},"),
    )
    c1, c2, d = by_prefix(results, "C1"), by_prefix(results, "C2"), by_prefix(results, "D.")
    e1, e2, f = by_prefix(results, "E1"), by_prefix(results, "E2"), by_prefix(results, "F.")
    observations = [
        f"- Concurrency: with the mocked {args.latency_ms:g} ms model, limit {hi} finished a burst of {args.iterations} requests at "
        f"{fmt(b_hi['throughput_rps'])} req/s against {fmt(b_lo['throughput_rps'])} req/s at limit {lo} (sequential: {fmt(a['throughput_rps'])} req/s). "
        f"The limit was never exceeded: the most calls in flight at once were {fmt(b_hi.get('max_in_flight'), 0)} at limit {hi} and "
        f"{fmt(b_lo.get('max_in_flight'), 0)} at limit {lo}. Queued requests wait, so p95 latency grows as the limit shrinks "
        f"({fmt(b_lo['p95_ms'], 0)} ms at limit {lo}, {fmt(b_hi['p95_ms'], 0)} ms at limit {hi}).",
        f"- Caching: identical requests one after another made {fmt(c1.get('upstream_calls'), 0)} upstream calls with the cache off and "
        f"{fmt(c2.get('upstream_calls'), 0)} with it on; the first request took {fmt(c2['first_ms'])} ms and repeats {fmt(c2['repeat_median_ms'], 2)} ms.",
        f"- De-duplication: {args.iterations} identical requests issued at once made {fmt(d.get('upstream_calls'), 0)} upstream call(s).",
        f"- Faults: with 1 in 10 upstream calls failing once, retries turned a {e2['error_rate']:.0%} error rate into {e1['error_rate']:.0%} at the cost of "
        f"{fmt(e1.get('upstream_calls'), 0)} instead of {fmt(e2.get('upstream_calls'), 0)} upstream calls ({fmt(e1.get('retries'), 0)} retries).",
        f"- Application overhead: with a zero-latency mock the median request took {fmt(f['p50_ms'])} ms (p95 {fmt(f['p95_ms'])} ms) end to end through "
        "the service, so the application's own work is small next to a real model call.",
    ]
    lines = [
        "# Performance benchmark (mocked model)",
        "",
        "Generated by `python scripts/benchmark.py`. **The model is mocked: these numbers measure this application's scheduling, queueing, caching and",
        "overhead, not Gemini.** Real Gemini latency was not benchmarked; the only live timings are in [LIVE_VERIFICATION.md](LIVE_VERIFICATION.md).",
        "",
        "## Results",
        "",
        *rows,
        "",
        f"Throughput is the median over {args.repeats} repeats with the min-max range in brackets; latencies are medians of per-run nearest-rank "
        'percentiles. "Upstream calls" and "Retries" count calls to the mocked model per run (median).',
        "",
        "## What the results show",
        "",
        *observations,
        "",
        "## Method",
        "",
        f"- Command: `python scripts/benchmark.py --iterations {args.iterations} --latency-ms {args.latency_ms:g} "
        f"--concurrency {' '.join(map(str, args.concurrency))} --repeats {args.repeats}`",
        f"- Machine: {meta['platform']}; {meta['cpu_count']} logical CPUs; {meta['implementation']} {meta['python']}; event loop: {meta['event_loop']}",
        f"- Requests per scenario: {args.iterations} (the two HTTP rows use at least 100); repeats per scenario: {args.repeats}",
        f"- Mocked model latency: {args.latency_ms:g} ms per call (a fixed `asyncio.sleep`, chosen to expose queueing, not to imitate Gemini); "
        f"gateway concurrency limits tried: {', '.join(map(str, args.concurrency))} (the application's default is 4)",
        "- Real code under test: `AdvisorService`, `ResultCache`, the policy engine and prompt building, and `GeminiGateway` (concurrency limit, retry "
        "policy, hard timeout, error translation, metrics).",
        "- Mocked: the chat model only. No network, no Gemini. Retry backoff is replaced by an instant sleep, so the fault scenarios measure retry "
        "overhead, not waiting.",
        "- Fault injection (E): every 10th upstream call raises a timeout once. With retries the request still succeeds; with a single attempt it fails.",
        "- Latency is per request, from issue to result, with `time.perf_counter`. The HTTP rows drive the ASGI application in-process (httpx "
        "`ASGITransport`): routing, middleware, validation and JSON encoding, but no sockets.",
        "",
        "## Limitations",
        "",
        "- Not a prediction of real performance. A real Gemini analysis takes seconds to minutes (the one recorded live run took about 3 min 40 s for "
        "two analyses), so model time dominates; the real limits are the provider's latency and quotas.",
        "- One process, one event loop, one machine, with other programs running. "
        "Run-to-run variance can be large. In a second run of the documented command on the same machine the counts were identical to this table, but timings differed by up to about 3x (for example application overhead p50 1.5 ms against 4.4 ms here, and in-process HTTP about 1720 req/s against about 580) because the machine was under different load. Treat timings as an order of magnitude, rely on the counts, and re-run on an otherwise idle machine before quoting a figure; the throughput min-max range shown is within one run only.",
        "- The cache and the metrics are in-process: several workers would each have their own cache.",
        "- The mocked latency is arbitrary. Throughput at a given concurrency limit depends on it and must not be extrapolated to Gemini.",
        "- Timer resolution: `asyncio.sleep` is only as precise as the platform timer (about 15 ms on Windows), so a mocked 50 ms call can take longer, "
        "which is why scenario A's p50 is above 50 ms while the zero-latency scenario F is a few ms. Compare rows with each other, not with the nominal latency.",
        "- Memory and CPU profiles were not measured.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> dict:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--iterations", type=int, default=60)
    parser.add_argument("--latency-ms", type=float, default=50.0)
    parser.add_argument("--concurrency", type=int, nargs="+", default=[1, 2, 4, 8, 16])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--write", help="write the Markdown results to this file")
    parser.add_argument("--json", action="store_true", help="print the raw results as JSON")
    args = parser.parse_args(argv)
    meta = machine()
    results = asyncio.run(run_all(args.iterations, args.latency_ms, args.concurrency, args.repeats))
    report = {
        "machine": meta,
        "iterations": args.iterations,
        "latency_ms": args.latency_ms,
        "concurrency": args.concurrency,
        "repeats": args.repeats,
        "results": results,
    }
    text = markdown(results, meta, args)
    print(json.dumps(report, indent=2, default=float) if args.json else text)
    if args.write:
        Path(args.write).write_text(text, encoding="utf-8")
    return report


if __name__ == "__main__":
    main()
