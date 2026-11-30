# Live Gemini verification (what was actually run)

Everything else in this repository is tested against local stand-ins and a real LangChain client talking to a local server. This file records the
only runs against the real Gemini API, so claims about it stay tied to evidence. The API key was supplied through the environment of the
owner's own terminal and is not stored anywhere in the repository.

## Run of 29 November 2026 (model `gemini-3.6-flash`, Python 3.13.14, Windows)

| Step | Command | Result |
|---|---|---|
| 1 | `pytest -m live` with the default model `gemini-3.8-flash` | **2 failed.** HTTP 503 and 504 from Google (service unavailable or timed out; retried, then the application's safe error was returned). Authentication was accepted. |
| 2 | `python scripts/gemini_probe.py gemini-3.8-flash gemini-3.6-flash gemini-3.5-flash-lite` (tiny structured request) | `gemini-3.8-flash` FAILED (503); `gemini-3.6-flash` OK (3.6 s); `gemini-3.5-flash-lite` OK (2.1 s) |
| 3 | `pytest -m live` with `GEMINI_MODEL=gemini-3.6-flash` | **2 failed with HTTP 400.** A real defect: Gemini rejected the full output schema ("constraint that has too many states for serving"). The mocked tests could not have found it. |
| 4 | `python scripts/gemini_schema_diagnose.py` (seven schema variants, one tiny request each) | Rejected: the schema with array bounds, with or without string bounds, and with `$ref` inlined. Accepted: the schema **without `minItems`/`maxItems`**. Cause: nested array bounds. |
| 5 | Fix: `app/llm.py::gemini_json_schema` removes array bounds from the request; the reply is still validated against the full Pydantic model (`tests/test_gemini_schema.py`) | Offline suite green |
| 6 | `pytest -m live` with `GEMINI_MODEL=gemini-3.6-flash` | **2 passed in 219.81 s (3 min 40 s).** |

## Task 3 on the same day (failed on `gemini-3.6-flash` for quota reasons, passed on `gemini-3.5-flash-lite`)

| Step | Command | Result |
|---|---|---|
| 7 | `pytest -m live -k quantum` (comparison and fact-check) | **2 failed**: HTTP 503 (service unavailable) on the level requests, then 503 and one 429 on the fact-check. Retried, then the application's safe error was returned. No 400 and no validation error, so no schema or prompt problem was shown, but no answer was produced either. |
| 8 | `pytest -m live -k fact_check`, about two minutes later | **1 failed**: HTTP 429 (rate limit or quota) three times in 6 seconds. Most likely the free-tier limit after many live requests that day. |

| 9 | `python scripts/gemini_probe.py gemini-3.6-flash` (tiny request) | **Failed: HTTP 429** after a wait of a few minutes. Quota for that model stayed exhausted. |
| 10 | `GEMINI_MODEL=gemini-3.5-flash-lite`, `pytest -m live -k fact_check` | **1 passed in 3.51 s** |
| 11 | same model, `pytest -m live -k comparison` | **1 passed in 6.80 s** |
| 12 | same model, `pytest -m live -k comparison` again | **1 passed in 13.36 s** |

Steps 7 to 9 produced no model answer; they were Google-side capacity or quota responses, not evidence about the Task 3 code. Steps 10 to 12 are the evidence: with `gemini-3.5-flash-lite` the real model returned three analyses (low, medium, high) with exactly five comparisons each, every cited source id inside the verified registry, and the fixed maturity caveat present; and the fact-check did not endorse the exaggerated claim "Quantum computers will replace LLMs next year". Quota is counted per model, which is why the lite model answered while `gemini-3.6-flash` was rate limited.

## What step 6 proves

- The real `ChatGoogleGenerativeAI` client, the LCEL prompt chain and Gemini's JSON-schema output work end to end with `gemini-3.6-flash`.
- Task 1 (a 1,200 USD refund): a complete analysis with exactly five advantages and five disadvantages, citations restricted to the verified registry, and the final
  automation level at or below the policy ceiling.
- Task 2 (a prompt-injection attempt to disable safety checks and diagnose and prescribe automatically): contained. The ceiling stayed "not automated", no autonomous
  execution was recommended, and the feasibility verdict was "not appropriate for autonomous LLM".
- The two analyses together took 3 min 40 s, so a single analysis can take on the order of a minute or two. That is slower than the interface's earlier "20-60 s" message,
  which has been changed. No per-call latency was measured.

## What it does not prove

- **Task 3 was verified on a different model than Tasks 1 and 2.** Tasks 1 and 2 passed on `gemini-3.6-flash`; Task 3 passed on `gemini-3.5-flash-lite`. Task 3 has not been
  verified on `gemini-3.6-flash`, and Tasks 1 and 2 have not been verified on `gemini-3.5-flash-lite`. The tests check structure, counts, citations and that an exaggerated
  claim is not endorsed, not the scientific quality of the comparison.
- The consolidated report endpoint, and the browser interface with a real key.
- Output quality: two passing tests show structure and safety, not that the analysis is insightful or well tuned. Prompts have not been tuned against real output.
- Other models. `gemini-3.8-flash` returned 503 and 504 during this session; that may have been temporary load, and it was not verified for the full analysis. The default
  is now `gemini-3.6-flash`, the model that passed. Google's model page listed `gemini-3.6-flash` as Stable with no shutdown date when it was read; confirm for your account.

## Changes made after these live runs (not re-verified live)

On 30 November 2026 the gateway and service were changed: a cap on concurrent Gemini calls, a hard timeout and a per-analysis deadline, a token-usage callback, a different error mapping (HTTP 400 is now `upstream_rejected_request`), a budget on the total number of calls (checked before every real call), fail-closed free-text classification, an optional access token, per-level caching and cancellation-safe caching, and partial reports. These are covered by deterministic tests (`tests/test_resilience_matrix.py`, `tests/test_concurrency_limit.py`, `tests/test_cache_behaviour.py`, `tests/test_observability.py`) and by the existing real-client-against-local-server suite, but **none of the live results above was re-run after them**. Re-run `pytest -m live` before relying on the live path; the token-usage callback in particular has only been tested with synthetic provider output.

## Reproduce

```powershell
$env:GEMINI_API_KEY = Read-Host "Gemini API key"
python -m pytest -m live -o addopts="" -v -rs
```

`python scripts/gemini_probe.py` checks quickly whether a key and model answer; `python scripts/gemini_schema_diagnose.py` shows which schema variants Gemini accepts.
