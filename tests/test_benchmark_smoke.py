"""The benchmark is reproducible and honest: it runs, its counts are deterministic facts about the code (not timings), and the committed
results document states the method, the machine, the mocked-model caveat and the limitations."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def report():
    spec = importlib.util.spec_from_file_location("benchmark_script", ROOT / "scripts" / "benchmark.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["benchmark_script"] = module
    spec.loader.exec_module(module)
    return module.main(["--iterations", "12", "--latency-ms", "5", "--concurrency", "1", "3", "--repeats", "1"])


def _row(report, prefix):
    return next(r for r in report["results"] if r["scenario"].startswith(prefix))


def test_the_benchmark_runs_and_reports_every_scenario_with_sane_statistics(report):
    assert len(report["results"]) == 1 + 2 + 6 + 2  # A, B for two limits, C1 C2 D E1 E2 F, G for two client counts
    for row in report["results"]:
        assert row["throughput_rps"] > 0 and 0 <= row["p50_ms"] <= row["p95_ms"] <= row["max_ms"] and 0 <= row["error_rate"] <= 1
    assert report["machine"]["python"] and report["machine"]["cpu_count"]


def test_counts_that_are_facts_about_the_code_not_about_timing(report):
    n = report["iterations"]
    assert _row(report, "C1")["upstream_calls"] == n, "no cache: every identical request goes upstream"
    assert _row(report, "C2")["upstream_calls"] == 1, "cache on: one upstream call serves all identical requests"
    assert _row(report, "D.")["upstream_calls"] == 1, "an identical burst shares one upstream call"
    assert _row(report, "B. Concurrent burst, limit 1,")["max_in_flight"] == 1
    assert _row(report, "B. Concurrent burst, limit 3,")["max_in_flight"] <= 3
    assert _row(report, "E1")["error_rate"] == 0 and _row(report, "E1")["retries"] >= 1, "retries absorb the injected transient faults"
    assert _row(report, "E2")["error_rate"] > 0, "with a single attempt the same faults reach the caller"


def test_the_committed_results_document_states_how_the_numbers_were_made_and_what_they_do_not_show():
    text = " ".join((ROOT / "docs" / "BENCHMARK.md").read_text(encoding="utf-8").split())
    for needle in (
        "The model is mocked",
        "Command: `python scripts/benchmark.py",
        "Machine:",
        "CPython",
        "Requests per scenario:",
        "repeats per scenario",
        "Mocked model latency",
        "concurrency limits tried",
        "No network, no Gemini",
        "Not a prediction of real performance",
        "Limitations",
        "p50",
        "p95",
        "Throughput",
        "Error rate",
    ):
        assert needle in text, needle
    assert "sub-second" not in text.lower() and "blazing" not in text.lower() and "optimal" not in text.lower()
