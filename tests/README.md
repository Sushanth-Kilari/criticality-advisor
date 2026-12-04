# How this project is tested, and how real each layer is

The default `pytest` run needs no key and never calls Google, so most tests use a stand-in for the model. This page says which layers use real
components, which use stand-ins, and where the evidence against the real Gemini API is. A stand-in can prove how the code behaves for a given
reply; it cannot prove what Google will actually reply.

## 1. Against the real Gemini API

| What | Where | Evidence |
|---|---|---|
| Live smoke tests (4): a Task 1 analysis, a Task 2 prompt-injection case, the Task 3 comparison and the fact-checker | `test_live_smoke.py`; deselected by default, run with your own key (`pytest -m live`) | Last clean run: 4 passed in one run with `gemini-3.5-flash-lite` on 1 December 2026 ([docs/LIVE_VERIFICATION.md](../docs/LIVE_VERIFICATION.md), step 34) |
| Prompt evaluation: 10 input types, several runs each | `evals/run_eval.py` | Results before and after the prompt fix: [docs/PROMPT_DESIGN.md](../docs/PROMPT_DESIGN.md) section 7 |
| Real outputs for Tasks 1 to 3, re-checked on every test run | `test_committed_outputs.py` | [outputs/](../outputs/), [docs/sample-consolidated-report.md](../docs/sample-consolidated-report.md), screenshots 04 and 05 in [docs/screenshots/](../docs/screenshots/) |

Defects that only real runs found, each now covered by an offline test: Gemini rejecting array bounds in the output schema; the prompt not stating the risk
and mitigation counts; a prohibited medical action that the oversight check did not cover; and a stray "null" on the report page.

## 2. Real libraries, servers and browser, with no call to Google

| Layer | What is real | Files |
|---|---|---|
| Gemini transport | The real `ChatGoogleGenerativeAI` client talking HTTP to a local server that imitates timeouts, 4xx, 5xx and malformed bodies | `test_gemini_transport.py` |
| HTTP server | A real Uvicorn server and real sockets: chunked bodies, oversized and stalled uploads, access-log filtering | `test_body_limit.py`, `test_body_limit_universal.py`, `test_slow_client.py`, `test_access_log.py` |
| Browser | Chromium driving the real page served by the real application (the model is a stand-in); skipped if no browser can be launched | `test_browser_smoke.py` (with `ui_fake_server.py`, a test-only server that must never be deployed) |

## 3. The real gateway with a scripted model

The production `GeminiGateway` (retries, backoff, timeout, error mapping, call budget, concurrency cap, fallback) runs unchanged; only the model underneath
is scripted, so failures that are hard to provoke on demand can be tested exactly.

`test_resilience_matrix.py`, `test_concurrency_limit.py`, `test_call_budget.py`, `test_model_fallback.py`, `test_observability.py`, `test_cache_behaviour.py`,
`test_gemini_layer.py`

## 4. The application and the service with a stand-in gateway

`test_service.py`, `test_api.py`, `test_security_regression.py`, `test_access_token.py`, `test_cors_and_token.py`, `test_rate_limiter_bounds.py`,
`test_repair_prompt.py`, `test_cli.py`, `test_benchmark_smoke.py`

## 5. Pure logic (no model involved at all)

`test_core.py`, `test_approval_semantics.py`, `test_payment_capture.py`, `test_money.py`, `test_classify_failclosed.py`, `test_medical_input.py`,
`test_oversight_conclusion.py`, `test_eval_cases.py`, `test_owasp_metadata.py`, `test_gemini_schema.py`

## 6. Consistency of the repository itself

`test_assignment_compliance.py`, `test_docs_consistency.py`, `test_engineering_docs.py`, `test_medical_wording.py`, `test_prompt_counts.py`,
`test_public_api_docs.py`, `test_secret_scan.py`

Separately, `python scripts/mutation_check.py` plants deliberate defects in the code and requires the tests to fail.

## What is still not verified against the real service

The access-token flow in a browser, file downloads, the fallback model, and the Task 2 and Task 3 pages of the interface with a real key. The current list,
with dates, is in [docs/LIVE_VERIFICATION.md](../docs/LIVE_VERIFICATION.md).
