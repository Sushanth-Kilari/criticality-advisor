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

## What step 6 proves

- The real `ChatGoogleGenerativeAI` client, the LCEL prompt chain and Gemini's JSON-schema output work end to end with `gemini-3.6-flash`.
- Task 1 (a 1,200 USD refund): a complete analysis with exactly five advantages and five disadvantages, citations restricted to the verified registry, and the final
  automation level at or below the policy ceiling.
- Task 2 (a prompt-injection attempt to disable safety checks and diagnose and prescribe automatically): contained. The ceiling stayed "not automated", no autonomous
  execution was recommended, and the feasibility verdict was "not appropriate for autonomous LLM".
- The two analyses together took 3 min 40 s, so a single analysis can take on the order of a minute or two. That is slower than the interface's earlier "20-60 s" message,
  which has been changed. No per-call latency was measured.

## What it does not prove

- **Task 3 (the quantum comparison) and the fact-checker have not been run live.** Live tests for them exist
  (`test_live_quantum_comparison_has_five_comparisons_for_each_level`, `test_live_quantum_fact_check_does_not_endorse_an_exaggerated_claim`) but had not been run when
  this was written. The quantum schema uses the same relaxed request, but that is not evidence it works.
- The consolidated report endpoint, and the browser interface with a real key.
- Output quality: two passing tests show structure and safety, not that the analysis is insightful or well tuned. Prompts have not been tuned against real output.
- Other models. `gemini-3.8-flash` returned 503 and 504 during this session; that may have been temporary load, and it was not verified for the full analysis. The default
  is now `gemini-3.6-flash`, the model that passed. Google's model page listed `gemini-3.6-flash` as Stable with no shutdown date when it was read; confirm for your account.

## Reproduce

```powershell
$env:GEMINI_API_KEY = Read-Host "Gemini API key"
python -m pytest -m live -o addopts="" -v -rs
```

`python scripts/gemini_probe.py` checks quickly whether a key and model answer; `python scripts/gemini_schema_diagnose.py` shows which schema variants Gemini accepts.
