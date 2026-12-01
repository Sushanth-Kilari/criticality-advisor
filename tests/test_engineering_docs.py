"""docs/ENGINEERING_QUALITY.md must not drift from the code: every file, symbol, test and setting it names must exist, its error matrix must match the tests, and it
must keep stating what is NOT claimed. A matrix that names a test which no longer exists would be marketing, not evidence."""

from __future__ import annotations

import re
from pathlib import Path

from app.config import Settings

ROOT = Path(__file__).resolve().parent.parent
DOC = (ROOT / "docs" / "ENGINEERING_QUALITY.md").read_text(encoding="utf-8")
TICKS = set(re.findall(r"`([^`\n]+)`", DOC))


def _all_test_names() -> set[str]:
    names: set[str] = set()
    for path in (ROOT / "tests").glob("test_*.py"):
        names |= set(re.findall(r"^(?:async )?def (test_\w+)", path.read_text(encoding="utf-8"), re.M))
    return names


def test_every_file_the_page_names_exists():
    paths = [t for t in TICKS if re.fullmatch(r"(?:app|tests|scripts|docs)/[\w./-]+\.(?:py|md|js)", t)]
    assert len(paths) >= 25
    for path in paths:
        assert (ROOT / path).exists(), path


def test_every_symbol_the_page_names_exists_in_the_named_file():
    checked = 0
    for token in TICKS:
        match = re.fullmatch(r"(app/[\w/]+\.py)::(\w+)(?:\.(\w+))?", token)
        if not match:
            continue
        source = (ROOT / match.group(1)).read_text(encoding="utf-8")
        for name in filter(None, match.groups()[1:]):
            assert re.search(rf"\b{name}\b", source), f"{token}: {name} not found"
        checked += 1
    assert checked >= 15


def test_every_test_the_page_names_exists():
    known = _all_test_names()
    named = [t for t in TICKS if t.startswith("test_")]
    assert len(named) >= 40
    for token in named:
        prefix = token.rstrip(".").rstrip("_") if token.endswith("...") else token.removesuffix("...")
        assert any(name == prefix or name.startswith(prefix) for name in known), f"no test named or starting with {token}"


def test_the_settings_the_page_names_exist():
    fields = {name.upper() for name in Settings.model_fields}
    for env in ("GEMINI_MAX_CONCURRENCY", "GEMINI_DEADLINE_SECONDS"):
        assert env in DOC and env in fields


def test_the_error_matrix_in_the_page_matches_the_codes_the_application_defines():
    from app import errors

    codes = {c.code for c in vars(errors).values() if isinstance(c, type) and issubclass(c, errors.AdvisorError)}
    for code in re.findall(r"`([a-z_]+)`", DOC.split("## 2. Error handling and resilience")[1].split("| Control |")[0]):
        if code in {
            "internal_error",
            "gemini_unavailable",
            "gemini_timeout",
            "rate_limited",
            "upstream_rejected_request",
            "gemini_auth_failed",
            "gemini_model_unavailable",
            "invalid_model_output",
        }:
            assert code in codes, code


def test_the_page_states_what_is_not_claimed_and_makes_no_marketing_claims():
    text = " ".join(DOC.split()).lower()
    for needle in (
        "does not claim that security is complete",
        "not claimed",
        "mocked model",
        "not yet against live gemini",
        "been exercised against live gemini",
        "no user authentication",
        "in-process",
        "best-effort",
        "not measured",
    ):
        assert needle in text, needle
    for banned in (
        "production-ready",
        "fully secure",
        "100% secure",
        "blazing",
        "state-of-the-art",
        "industry-leading",
        "optimal performance",
    ):
        assert banned not in text, banned


def test_the_benchmark_numbers_quoted_in_the_page_come_from_the_committed_benchmark():
    """Every figure the page quotes must appear in docs/BENCHMARK.md (whole numbers may be rounded from the table's one decimal)."""
    bench = (ROOT / "docs" / "BENCHMARK.md").read_text(encoding="utf-8")
    table_numbers = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", bench)]
    for quoted in ("14.9", "67.0", "45.5", "104.9", "3764", "1213", "522", "68.3", "0.60", "4.4", "5.3", "1.5", "1720"):
        assert quoted in DOC, quoted
        if "." in quoted:
            assert any(abs(n - float(quoted)) < 0.006 for n in table_numbers), quoted
        else:
            assert any(abs(n - float(quoted)) <= 0.5 for n in table_numbers), quoted


# ------------------------------------------------------------------ the claims an independent review found unsupported are now stated correctly

README = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
ARCH = " ".join((ROOT / "docs" / "ARCHITECTURE.md").read_text(encoding="utf-8").split())
BENCH = " ".join((ROOT / "docs" / "BENCHMARK.md").read_text(encoding="utf-8").split())
# the generator writes long sentences as adjacent string literals; join them the way Python does before comparing
BENCH_SCRIPT = " ".join(re.sub(r'"\s*\n\s*"', "", (ROOT / "scripts" / "benchmark.py").read_text(encoding="utf-8")).split())


def test_the_ci_statement_names_the_run_that_actually_passed_and_the_python_versions_it_covered():
    assert "`24cb149`" in README and "actions/runs/46470853046" in README and "Python 3.11, 3.12 and 3.13" in README
    for what in (
        "Ruff lint",
        "Ruff format check",
        "syntax checks",
        "browser-smoke",
        "evidence freshness",
        "dependency vulnerability audit",
    ):
        assert what in README.replace("generated-evidence freshness", "evidence freshness"), what
    for stale in (
        "e49279e",
        "46423899072",
        "becf45c",
        "first CI run is still to come",
        "a later commit may not have been run yet",
        "later commit may not",
    ):
        assert stale not in README, f"stale CI wording: {stale}"
    assert "makes no live Gemini API calls" in README


def test_the_documents_state_the_test_counts_with_the_right_word_for_the_live_tests():
    """pytest.ini deselects the live tests (`-m "not live"`), so the default run says "deselected"; only a run that overrides addopts says "skipped"."""
    quality = " ".join((ROOT / "docs" / "ENGINEERING_QUALITY.md").read_text(encoding="utf-8").split())
    assert "deselected" in quality and "skipped" in quality and 'addopts=""' in quality
    assert re.search(r"\d+ passed, 4 deselected", quality) and re.search(r"\d+ passed, 4 skipped", quality)
    assert "deselected" in README


def test_the_readme_error_table_lists_every_error_code_the_application_can_return():
    """The README promises a complete picture of error handling; a code added to app/errors.py must be added to the table."""
    from app.errors import AdvisorError

    def subclasses(cls):
        for sub in cls.__subclasses__():
            yield sub
            yield from subclasses(sub)

    codes = {c.code for c in (AdvisorError, *subclasses(AdvisorError))}
    assert "Error handling at a glance" in README
    missing = sorted(code for code in codes if f"`{code}`" not in README)
    assert not missing, f"error codes missing from the README error table: {missing}"
    for promise in ("never blamed on the user", "One** repair attempt", "request_id", "No stack trace, key, path or raw provider text"):
        assert promise in README, promise


def test_the_command_line_the_fallback_model_and_the_prompt_notes_are_documented_honestly():
    deployment = " ".join((ROOT / "docs" / "DEPLOYMENT.md").read_text(encoding="utf-8").split())
    design = (ROOT / "docs" / "PROMPT_DESIGN.md").read_text(encoding="utf-8")
    assert "python -m app --task all" in README and "has no mock mode" in README and "writes nothing" in README
    assert "GEMINI_FALLBACK_MODEL" in README and "GEMINI_FALLBACK_MODEL" in deployment
    assert "not yet exercised against the real API" in README, "the fallback has not run live: the README must say so until it has"
    assert "docs/PROMPT_DESIGN.md" in README
    for heading in ("## 1. Principle", "## 2. Structure", "## 4. Structured output", "## 6. What is not claimed"):
        assert heading in design, heading
    assert "**not been tuned against real model output.**" in design.replace("\n", " ")


def test_security_md_states_the_controls_and_the_limits_and_points_at_real_files():
    text = (ROOT / "SECURITY.md").read_text(encoding="utf-8")
    flat = " ".join(text.split())
    assert "not a production service" in flat and "No user authentication" in flat and "off by default" in flat
    for target in (
        "docs/ENGINEERING_QUALITY.md",
        "docs/ARCHITECTURE.md",
        "docs/DEPLOYMENT.md",
        "docs/PROMPT_DESIGN.md",
        "app/main.py",
    ):
        assert (ROOT / target).exists(), target
    assert "Report a vulnerability" in text


def test_the_cors_and_rate_limiter_changes_are_documented_with_their_trade_offs():
    deployment = " ".join((ROOT / "docs" / "DEPLOYMENT.md").read_text(encoding="utf-8").split())
    quality = " ".join((ROOT / "docs" / "ENGINEERING_QUALITY.md").read_text(encoding="utf-8").split())
    env = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "RATE_LIMIT_MAX_CLIENTS" in README and "RATE_LIMIT_MAX_CLIENTS" in deployment and "RATE_LIMIT_MAX_CLIENTS" in env
    assert "overflow" in README and "genuine new clients share" in README and "X-Forwarded-For" in README
    assert "X-API-Key" in README and "Authorization" in README and "No wildcard" in README
    assert "tests/test_cors_and_token.py" in quality and "tests/test_rate_limiter_bounds.py" in quality
    assert "CORS only decides what a browser may read" in quality


def test_free_text_classification_is_not_described_as_conservative_in_both_directions():
    for text in (README, ARCH):
        assert "under-restrict" in text, "the documents must say the keyword classifier can under-restrict"
    assert "and conservative (it can over-restrict)" not in README and "deliberately conservative (it can over-restrict)" not in ARCH
    assert "fails closed" in README.replace("**", "") and "benign words" in README, "the fail-closed rule and its stated limit"


def test_the_access_log_limitation_is_documented_where_the_run_command_is():
    assert "--no-access-log" in README and "query string" in README
    deployment = " ".join((ROOT / "docs" / "DEPLOYMENT.md").read_text(encoding="utf-8").split())
    assert "--no-access-log" in deployment and "outside this application's secret-scrubbing filter" in deployment


def test_the_benchmark_documents_state_that_timings_vary_with_load_and_counts_do_not():
    assert "3x" in BENCH and "3x" in " ".join(DOC.split())
    assert "Differences of a few percent are noise" not in BENCH
    assert "Run-to-run variance can be large" in BENCH and "Run-to-run variance can be large" in BENCH_SCRIPT, (
        "generator and document must agree"
    )
    assert "rely on the counts" in BENCH
