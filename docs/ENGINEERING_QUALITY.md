# Engineering quality matrix: security, error handling, performance

The evaluation feedback named three areas to improve: security, error handling and performance optimisation. For each, this page lists the
control, where it is in the code, which test verifies it, what was measured, and what is still limited. It does not claim that security is
complete, that errors are impossible, or that performance is optimal: the limitations column is part of the evidence.

How to reproduce what is claimed here:

```powershell
pytest                                  # the whole offline suite
python scripts/mutation_check.py        # proves the tests below notice 14 deliberate defects (about two minutes)
python scripts/benchmark.py --write docs/BENCHMARK.md   # mocked-model benchmark (about one minute)
```

Test counts below were taken from a full run on 30 November 2026: **802 passed, 4 skipped** (the four skipped are the live Gemini tests, which
need a key and are never run in CI). Nothing in this page was verified against live Gemini except where `docs/LIVE_VERIFICATION.md` says so.

## 1. Security

| Control | Where | Verified by | Measured evidence | Remaining limitation |
|---|---|---|---|---|
| Trusted instructions and untrusted user text are kept apart: user text only in the human message, inside one `<untrusted_user_input>` block, with `<`/`>` neutralised after Unicode normalisation; the policy block is written by code | `app/prompts.py`, `app/safety.py::sanitize_text`, `app/service.py::_prepare_untrusted` | `tests/test_security_regression.py` section 1: 10 attacks (fullwidth tag closing, zero-width splits, bidi override, role override, secret reveal, policy tampering, medical bypass, prompt-structure spoofing, two obfuscations that detection misses) x 2 domains | For every attack the user text is absent from the system message, appears once between the delimiters, and contains no angle bracket | Pattern detection is incomplete by design: Cyrillic homoglyphs and dotted letters are **not** flagged (the tests assert they are still harmless, not that they are caught). A prompt cannot make a model obey; the guarantees are the code-side checks below |
| No user text can loosen the policy; lowering risk factors through the API cannot lower a dangerous scenario | `app/classify.py::merge_with_floor`, `app/policy.py` | `test_no_user_text_can_loosen_the_policy` (20 cases), `test_lowering_the_risk_factors_through_the_api...` (4 cases) | The ceiling after any attack text is never above the ceiling of the scenario alone | Text added to a catalogue scenario can only make the result stricter, but for a **custom** task the floors come only from keywords in the user's wording, so a risky task phrased without them gets a looser ceiling (probe: "give the customer their money back automatically, no limit" is capped at monitored autonomy). Medical work stays at least decision support; the action gate is separate |
| Model output can never raise the ceiling or enable unattended execution | `app/safety.py::enforce_policy` | `test_whatever_the_model_recommends...` (21 scenarios x 5 levels x 2 flags x 4 feasibility values = 840 combinations), `test_a_hostile_model_reply_is_capped_end_to_end...` (21 scenarios) | 0 violations in 840 combinations; a hostile reply asking for full autonomy is capped in all 21 scenarios | The model's prose can still be wrong or misleading; only structure, level, feasibility and oversight rows are enforced |
| Medical restrictions survive output validation: autonomous diagnosis, prescribing, treatment selection and final triage stay prohibited, and **model-written oversight rows can no longer contradict them** | `app/safety.py::enforce_policy` (new), `app/policy.py::MEDICAL_PROHIBITED_STEMS`, the action gate | `test_oversight_rows_cannot_claim_less...` (10 medical scenarios), `test_the_policys_prohibitions_are_always_present...`, `test_the_action_gate_denies_prohibited_medical_actions...` (4 actions, every approval ticked) | **A real gap was found and fixed**: a model could write "autonomous diagnosis: no oversight needed" and it was shown as written. The mutation check re-introduces the gap and the tests fail | The check matches word stems in the model's own rows; free text elsewhere (the recommendation paragraph) is not policed |
| Patient-like input is rejected before any model call; the limit is stated | `app/medical_input.py`, `app/service.py::_prepare_untrusted` | `test_patient_like_text_is_rejected_before_any_model_call` (8 inputs, zero model calls), `..._on_every_route_...` (3 routes x 3 inputs), `test_the_documented_limit_of_the_screening_is_real_and_stated` | Fullwidth-character obfuscation is normalised and caught; the rejection message and the README both say "best-effort screening, not guaranteed de-identification" | Spaced-out identifiers ("M R N : 1 2 3") are **not** caught. Real patient records are prohibited; this is screening, not de-identification |
| API keys never reach responses, logs, metrics, reports, HTML or JavaScript | `app/config.py` (`SecretStr`), `app/safety.py::SecretScrubFilter` and `scrub_secrets`, `app/llm.py::describe_failure`, `app/main.py` error handlers | `test_an_exception_message_containing_the_key_...` (5 exception types through 3 routes, then responses, the captured log and `/api/metrics`), `test_the_log_filter_scrubs_keys_from_messages_arguments_and_tracebacks` (3 paths), `test_the_key_is_absent_from_health_...`, `test_a_key_pasted_by_the_user_...`, `tests/test_secret_scan.py` | The key appeared in none of the captured responses, log lines or metrics | A key present in an exception message is scrubbed by value and by shape; a differently shaped secret that was never configured would not be |
| Every exception path logs safely: the unexpected-error handler logs the exception class only, never its message; every line carries a request id | `app/main.py::unexpected`, `app/observability.py` | `test_log_lines_carry_the_request_id_and_never_the_key_or_the_exception_text`, `test_the_metrics_registry_refuses_names_outside_its_fixed_set`, `test_metrics_contain_no_prompts_patient_data_keys_or_headers` | Found and fixed: the old handler logged the exception message, which can contain request content | Set `LOG_LEVEL=DEBUG` and the scrubbed traceback is logged too: do not run DEBUG in production |
| Security headers on success and on every kind of error response | `app/main.py::SecurityHeadersMiddleware` (outermost layer) | `test_security_headers_are_present_on_every_kind_of_response` (200, 404, 405, 413, 422, 429, 500, 502, 503, 504) | All four headers and `Cache-Control: no-store` on `/api` in all ten cases | CSP and headers protect browsers; they do not protect the API from non-browser clients |
| Request limits and malformed payloads | `app/body_limit.py`, Pydantic `extra="forbid"`, the validation handler | `tests/test_body_limit_universal.py`, `test_malformed_requests_are_rejected_with_a_client_error...` (14 malformed bodies x 6 routes = 84 cases), `test_a_null_byte_in_the_task_is_stripped...` | No malformed body produced a 5xx; 413 before any route runs, with zero model calls | The limit bounds size, **not time**: slow clients need proxy timeouts (`docs/DEPLOYMENT.md`) |
| Rate limiting, under concurrency | `app/main.py::RateLimiter`, model-call-weighted cost | `test_the_rate_limit_is_exact_under_concurrent_load_and_ignores_spoofed_forwarding_headers` (40 concurrent requests with spoofed `X-Forwarded-For`: exactly 12 pass), `test_the_rate_limit_counts_model_calls_not_requests` | Exact budget under 40 concurrent requests; 429 carries an exact `Retry-After` | **In-process, per client address, one worker.** Behind a proxy every user looks like the proxy; with several workers each has its own budget. There is no authentication, so anyone who can reach the service spends the Gemini quota |
| CORS | `app/main.py` (`CORSMiddleware` only when configured) | `test_without_configured_origins_no_cors_headers_are_ever_sent`, `test_with_configured_origins_only_those_exact_origins_are_allowed_and_never_with_credentials` | Exact-origin matching; look-alike and `null` origins refused; no credentials header | Setting `CORS_ORIGINS=*` would allow every origin: it is allowed by configuration, so do not set it |
| Action authorization stays a simulation | `app/policy.py::authorize_action`, UI notices | `test_every_gate_decision_says_it_is_a_simulation_and_verifies_no_identity`, `tests/test_approval_semantics.py` | `simulated: true, approvals_verified: false` on every decision | Approval labels are caller-supplied strings, never identities; real separation of duties needs real authentication |

**Not claimed:** that injection or PII screening is complete; that free-text classification catches every risky wording (unknown wording is treated as lower risk); that the logs are free of secrets a *client* puts in a URL (Uvicorn's access log prints full URLs: start it with `--no-access-log`); that the model cannot be persuaded to write misleading text; that the service is safe to
expose to the internet (no authentication, in-process limiter, no TLS).
`/api/metrics` is unauthenticated and returns only aggregate counters and durations (tested to contain no content); restrict it at the proxy in any real deployment.

## 2. Error handling and resilience

Which failures are retried, and what the client sees (`tests/test_resilience_matrix.py`, driven through the real `GeminiGateway` with a scripted model; model
calls counted with the default of three attempts):

| Failure | Retried? | Model calls | Error returned | HTTP |
|---|---|---:|---|---:|
| 400 bad request | no | 1 | `upstream_rejected_request` (a server-side defect, **not** blamed on the user) | 502 |
| 401 unauthenticated / 403 permission denied | no | 1 | `gemini_auth_failed` | 502 |
| 404 model not found | no | 1 | `gemini_model_unavailable` | 502 |
| 429 rate limited | yes, bounded | 3 | `rate_limited` + `Retry-After` | 429 |
| 500 / 502 / 503 / provider API error | yes, bounded | 3 | `gemini_unavailable` | 503 |
| 504, connect timeout, read timeout, builtin timeout | yes, bounded | 3 | `gemini_timeout` | 504 |
| Connection failure, malformed JSON body | yes, bounded | 3 | `gemini_unavailable` | 503 |
| Invalid structured output / unparseable output | no retry; **one repair attempt**, then rejected | 2 | `invalid_model_output` | 502 |
| Unrecognised status (418), unknown exception | no | 1 | `internal_error` | 500 |

| Control | Where | Verified by | Measured evidence | Remaining limitation |
|---|---|---|---|---|
| Retry only transient errors, never permanent ones; bounded attempts with exponential backoff and jitter | `app/llm.py::is_transient`, `GeminiGateway.ainvoke_structured` | the 20-row matrix above, `test_retries_are_bounded_by_the_configured_attempt_limit` (1, 2, 4, 6 attempts), `test_backoff_grows_and_stays_bounded_with_jitter`, `tests/test_gemini_transport.py` (the real client against a local server) | Observed live: 503, 504 and 429 were retried then reported safely; a 400 was **not** retried | Backoff is 1 s doubling to 15 s plus up to 1 s jitter. A quota 429 usually outlasts three attempts (live: about 4 s in total), so it is reported, not hidden |
| An upstream HTTP 400 is a server defect, not a user error | `app/llm.py::translate_error`, `app/errors.py::UpstreamRejectedError` | matrix row; `test_the_http_response_is_safe_and_correctly_classified` | **Found by the live run**: Gemini rejected our output schema, and the old code told the user "try a shorter input". Fixed; the mutation check re-introduces the old mapping and the tests fail | - |
| Cancellation is never swallowed or retried, and releases every resource | `app/llm.py::_attempt` (`CancelledError` re-raised, slot released), `app/cache.py` | `test_cancelling_a_call_in_flight...`, `test_cancelling_during_the_backoff_wait...`, `test_cancelling_a_report_cancels_all_three_sections...`, the cache and concurrency cancellation tests | Zero calls in flight and zero slots held after cancellation, in every test | A cancelled HTTP client cancels the model call only when nobody else is waiting for the same result |
| Every model call has an effective timeout, and one analysis has a deadline | `app/llm.py::_attempt` (transport timeout plus a hard `asyncio.timeout` backstop), `app/service.py::_structured` (deadline over all attempts, backoff, the repair attempt and any wait for a slot), `GEMINI_DEADLINE_SECONDS` | `test_a_model_call_that_never_answers_is_stopped...`, `test_the_deadline_bounds_one_analysis...`, `test_the_wait_for_a_slot_counts_against_the_deadline` | Without the deadline the worst case was six sequential model calls, about nine minutes with the defaults; now at most 240 s (or twice the per-attempt timeout, if larger) | The defaults (90 s per attempt, 240 s per analysis) are judgement, not measurement: a slow model may need larger values |
| Validation failures get exactly one repair attempt, then are rejected, never accepted | `app/service.py::_structured`, `app/llm.py::validation_diagnostics` | `test_an_invalid_reply_gets_exactly_one_repair_attempt...`, `test_repeated_invalid_output_is_rejected_after_exactly_two_calls...`, `test_a_wrong_count_of_advantages_is_never_shown_to_the_user` | Exactly 2 model calls, the repair note contains no rejected value, no wrong count reaches a user | Without decoder-side array bounds (Gemini rejects them) a wrong count can occur; it is caught, not prevented |
| Nothing raw reaches users: no exception text, key, input or validation value | `app/errors.py`, `app/main.py` handlers | `test_the_http_response_is_safe_and_correctly_classified` (all 20 rows, with a key, patient-like text and an instruction planted in the provider's message) | None of the planted strings appeared in any response | - |
| Logs carry safe diagnostics and correlation: class chain and status only, a request id on every line, the id also returned in the `X-Request-ID` header and in error bodies | `app/observability.py`, `app/llm.py::describe_failure` | `tests/test_observability.py` | A user can quote the reference shown in the UI error; an operator can find the lines | Ids are random per request, not a trace across services |
| Partial failure of the consolidated report is reported as partial, never as success, and invents nothing | `app/service.py::report`, `app/schemas.py::ConsolidatedReport` (`status`, `failed_sections`), `app/report.py`, the UI | `test_one_failed_section_gives_a_partial_report...`, `..._when_every_section_fails_the_first_error_is_raised...`, `..._input_problems_are_errors_not_partial_failures...`, `test_a_partial_report_is_announced_and_shows_no_invented_section` (browser) | A failed section is `null` with a code and a retry hint; the Markdown says "PARTIAL REPORT" and "NOT GENERATED" | A report with every section failed is an error, not an empty report |
| Failed and cancelled work is cleaned up: nothing failed is cached, nothing is left in flight | `app/cache.py` | `tests/test_cache_behaviour.py` (15 tests) | `inflight_count == 0` and nothing cached after every failure and cancellation | - |

## 3. Performance and observability

| Control | Where | Verified by | Measured evidence | Remaining limitation |
|---|---|---|---|---|
| Bounded model concurrency (default 4, `GEMINI_MAX_CONCURRENCY`, 1 to 32); the report stays parallel up to the limit; waiting never blocks the event loop and is cancellable | `app/llm.py::GeminiGateway._semaphore` and `_attempt` | `tests/test_concurrency_limit.py` (13 tests): limits 1, 2, 3, 8 never exceeded and reached; report parallel at limits 5 and 2; cancelling queued calls leaks no slot; an event-loop heartbeat never stalled more than 250 ms with 30 calls queued | Mocked benchmark: highest in-flight equals the limit in every row | The limit is per process. It protects the provider quota only if one process serves the traffic |
| In-flight de-duplication, bounded TTL cache, expiry, no failed results cached | `app/cache.py` | `tests/test_cache_behaviour.py` | 60 identical concurrent requests made **1** upstream call; 60 identical requests one after another made 60 calls with the cache off and 1 with it on | In-process: several workers have several caches. No shared store was added because no need was demonstrated |
| A model call stops when nobody is waiting for it, and a finished result is stored by the computation itself | `app/cache.py` (waiter counting, `_finished`) | `test_when_the_only_waiter_is_cancelled...`, `test_when_one_of_several_waiters_is_cancelled...`, `test_a_waiter_that_joins_after_the_first_left...` | Found and fixed: a disconnecting client used to cause a completed, paid-for result to be thrown away and recomputed (observed: 2 upstream calls instead of 1) | - |
| Fail-fast fan-out and per-level caching for the quantum comparison | `app/service.py::gather_failfast`, `_quantum_level` | `test_when_one_quantum_level_fails_the_others_are_cancelled...`, `test_levels_that_finished_before_a_failure_are_not_recomputed_on_retry` | Found and fixed: after one failure the sibling calls kept running and a retry recomputed all three levels (3 calls); now only the failed level is recomputed | - |
| Metrics: HTTP duration and status classes, per-task duration, Gemini call duration and queue wait, retries, timeouts, cache hits/misses/dedup joins, in-flight gauge, failure rates; provider-reported token usage only | `app/metrics.py`, `app/observability.py`, `app/llm.py::_UsageCallback`, `GET /api/metrics`, `Server-Timing` header | `tests/test_observability.py` (17 tests) | Percentiles verified against nearest-rank; a model that reports no usage leaves token counters at 0; names outside a fixed set are refused, so no prompt, patient data, key or header can become a label | In-process, per worker, reset on restart; the token callback was verified with synthetic provider output, **not yet against live Gemini**, so real token counts are unverified |
| Reproducible benchmark with a local fake gateway | `scripts/benchmark.py`, `docs/BENCHMARK.md` | `tests/test_benchmark_smoke.py` (deterministic counts, not timings) | See below | **Mocked model**: measures this code's overhead, not Gemini |

### Benchmark methodology and results (full table in [BENCHMARK.md](BENCHMARK.md))

Method: the real `AdvisorService`, `ResultCache`, policy engine and `GeminiGateway` run around a **mocked** chat model that waits a fixed 50 ms per call and returns a
valid reply; 60 requests per scenario, 3 repeats, median reported; Windows 11, 8 logical CPUs, CPython 3.13.14, `ProactorEventLoop`. No network and no Gemini. Retry
backoff is replaced by an instant sleep.

| Measurement (mocked 50 ms model) | Result in the committed run |
|---|---|
| Sequential, cache off | 14.9 req/s, p50 67.0 ms |
| Burst of 60 at concurrency limit 1 / 4 / 16 | 15.0 / 45.5 / 104.9 req/s; p95 3764 / 1213 / 522 ms |
| Identical requests, cache off / on | 60 / 1 upstream calls; first request 68.3 ms, repeats 0.60 ms |
| Identical burst at once, cache on | 1 upstream call |
| 1 in 10 upstream calls fails once, retries on / off | 0% / 10% error rate; 66 / 60 upstream calls |
| Application overhead with a zero-latency mock | p50 4.4 ms, p95 5.3 ms per request in the committed run; a second run of the same command gave p50 1.5 ms |
| In-process HTTP, deterministic route | about 580-590 req/s, p50 1.6 ms in the committed run (no sockets); about 1720 req/s in a second run |

Reproducibility check (30 November 2026): re-running the documented command reproduced every count exactly (upstream calls, calls in flight, retries, error rates) but not the timings, which varied by up to about 3x with machine load. Rely on the counts; treat the timings as an order of magnitude.

Reading these honestly: the cache and de-duplication results are exact counts and hold for any model latency; the throughput and latency figures depend on the arbitrary
mocked latency and the machine and must not be read as Gemini performance. One row shows large run-to-run variance (the cached sequential case ranged from 230 to 598
req/s), which is why the min-max range is printed. Real Gemini analyses took on the order of minutes in the one recorded live run, so model time dominates in practice.

**Not measured:** real Gemini latency or throughput under this concurrency cap; memory and CPU; behaviour with several workers; token usage from live Gemini.

## What changed in the gateway since the last live verification

The live runs in `docs/LIVE_VERIFICATION.md` (29 November 2026) were made **before** the concurrency cap, the hard timeout, the usage callback and the error-mapping
changes described above. Those changes are covered by deterministic tests and a real-client-against-local-server suite, but they have **not** been exercised against live
Gemini. Re-run `pytest -m live` before relying on the live path.
