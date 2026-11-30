"""Show that the security / resilience / concurrency / cache / observability tests really detect regressions.

    python scripts/mutation_check.py

For each deliberate defect in scripts/mutation_plugin.py (removing a control, weakening a rule, reverting a fix) it runs the
relevant tests and expects them to FAIL. A defect that no test notices ("survived") makes this script exit with status 1.
It changes no file: each defect is applied in memory inside the test process only. It takes about two minutes.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = [
    "tests/test_security_regression.py",
    "tests/test_resilience_matrix.py",
    "tests/test_cache_behaviour.py",
    "tests/test_concurrency_limit.py",
    "tests/test_observability.py",
]
MUTATIONS = {
    "oversight_unenforced": "medical oversight rows are no longer checked against the prohibited actions",
    "ceiling_not_enforced": "the model's recommended level is no longer capped by the policy ceiling",
    "key_logged_raw": "the log filter that scrubs keys is disabled",
    "no_request_id_header": "responses no longer carry a request id",
    "retry_everything": "every failure is retried, including permanent ones",
    "retry_nothing": "no failure is retried, including transient ones",
    "400_blamed_on_user": "an upstream HTTP 400 is reported as the user's input being wrong",
    "no_deadline": "the end-to-end deadline for one analysis is removed",
    "no_retry_after": "429 responses lose their Retry-After header",
    "no_concurrency_limit": "the cap on concurrent Gemini calls is removed",
    "siblings_keep_running": "when one quantum level fails the other model calls keep running",
    "partial_report_hidden": "a partial report is presented as complete",
    "cache_result_not_stored": "a finished result is no longer stored in the cache",
    "cache_never_cancels_unwatched_flights": "a model call keeps running after its last caller has gone",
}


def main() -> int:
    survived = []
    print(f"{'mutation':42s} result    first failing test / note")
    for name, description in MUTATIONS.items():
        env = {**os.environ, "MUT": name, "PYTHONPATH": str(ROOT / "scripts"), "PYTHONDONTWRITEBYTECODE": "1"}
        for key in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
            env.pop(key, None)
        proc = subprocess.run(  # noqa: S603 - fixed arguments, no user input
            [
                sys.executable,
                "-B",
                "-m",
                "pytest",
                "-o",
                "addopts=",
                "-p",
                "no:cacheprovider",
                "-p",
                "mutation_plugin",
                "-q",
                "-x",
                "--no-header",
                "-rf",
                *TESTS,
            ],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        failing = next((line.split(" ")[1] for line in proc.stdout.splitlines() if line.startswith("FAILED ")), "")
        caught = proc.returncode != 0 and bool(failing)
        print(f"{name:42s} {'CAUGHT' if caught else 'SURVIVED':9s} {failing.split('::')[-1][:60] if caught else description}")
        if not caught:
            survived.append(name)
    print(f"\n{len(MUTATIONS) - len(survived)} of {len(MUTATIONS)} deliberate defects were caught by the tests.")
    return 1 if survived else 0


if __name__ == "__main__":
    sys.exit(main())
