# Architecture

One application serves all three challenge tasks. The modules share a single Gemini gateway, one set of prompt
components, one validation layer, one risk engine and one source registry. Only the domain rules differ.

```
Browser (vanilla JS, text nodes only, no secrets)
   │  JSON over /api
FastAPI  app/main.py ── security headers on every response · declared-length guard · streaming body limit
   │                    · per-client rate limit · sanitised errors
AdvisorService  app/service.py ── orchestration, cache, one repair attempt
   ├── safety.py         sanitise · injection flags · secret scrub · PII redaction · enforce_policy
   ├── medical_input.py  best-effort patient-identifier / record-style detection (medical module; matched text is rejected before a model call)
   ├── money.py          currency-aware amounts and per-currency financial bands (no live FX)
   ├── classify.py       keywords + amounts -> risk-factor floors and clinical tier (deterministic)
   ├── policy.py         criticality · ceiling · prohibitions · baseline controls · approval rule · action gate (deterministic)
   ├── prompts.py        ChatPromptTemplate components (system = trusted, human = untrusted data)
   ├── llm.py            GeminiGateway: ChatGoogleGenerativeAI + with_structured_output + retries + error mapping
   ├── schemas.py        Pydantic contracts (what Gemini must return, what the API returns)
   ├── sources.py        verified source registry (only ids the model may cite)
   └── report.py         Markdown report, evidence kept separate from recommendation
```

## Request flow (Tasks 1 and 2)

1. **Resolve** the input: a catalogue scenario or custom text. Custom text passes through one function,
   `AdvisorService._prepare_untrusted`: normalise and length-check; **for the medical module, apply best-effort screening for
   common patient identifiers and record-style text and stop on a match, before anything else happens**; flag injection patterns; scrub secret-like strings;
   redact identifier-like strings. Nothing else may touch user text.
2. **Decide (no model).** `classify.infer_factors` reads the text for consequences (refund, payment, clinical verbs, and amounts
   parsed *with their currency* by `money.py`). User-adjusted factors can only *raise* consequence factors above those floors.
   `policy.evaluate` computes criticality from consequences, the automation ceiling, approvals and the actions that are never autonomous.
3. **Explain (model).** Gemini receives the policy decision and the evidence list in the *system* message (both produced by our
   code), and the scenario plus untrusted text in the *human* message. It returns a Pydantic-typed assessment through Gemini's
   JSON-schema structured output.
4. **Validate.** Server-side validators check exactly five advantages and disadvantages, risk and mitigation cross-references, at
   least three distinct verified citations, and that every cited id exists in the registry. A failure triggers at most one repair
   attempt. The diagnostics sent back are **value-free** (field paths and error codes only, never the rejected values), bounded,
   labelled untrusted data and placed in the human message, then the response is rejected if it fails again.
5. **Enforce.** `safety.enforce_policy` caps the model's recommended level at the ceiling, clears any "unattended execution"
   recommendation the policy forbids, and corrects feasibility wording that contradicts the policy.
6. **Return** policy, assessment, final level, safety notes and resolved sources. The UI labels which parts are code-computed and which are model-generated.

Task 3 makes three parallel structured calls (one per criticality level, five comparisons each) with the same infrastructure, plus an
optional fact-check call. Validators forbid a "quantum better today" verdict and any maturity claim stronger than "niche early access".

## One approval rule for the policy and the action gate

`policy.approval_roles_for_band(band)` is the single definition of who must approve a money-moving or irreversible action. The policy
decision shown to users (`evaluate`) and the gate that decides whether a proposed action may run (`authorize_action`) both call it, so they
cannot drift apart (they did before: a refund of 25 USD or less needed only a generic confirmation at the gate while the policy required a
support lead). A generic `user_confirmed` is a separate requirement and never substitutes for a role. `tests/test_core.py` checks every
financial band and every catalogue scenario: the gate is never looser than the policy.

What the financial bands require (amounts in USD; other currencies use their own thresholds, see below):

| Financial band | Amount (USD) | Roles required (plus the human confirmation) | Stated people rule | `dual_approval_required` |
|---|---|---|---|---|
| 1 to 3 | up to 500 | `support_lead` | none | false |
| 4 | above 500 up to 2,000 | `support_lead` and `finance_approver`: **two role approvals** | none stated | false |
| 5 | above 2,000, and every `capture_payment` whatever the amount | the same two roles | the two approvers must be **two different people** | true |

The required roles are identical at bands 4 and 5; what band 5 adds is the stated separation-of-duties rule. In this simulation **neither rule is
verifiable**: roles are caller-supplied labels, so two ticked roles are never evidence of two people (one person can tick both), and the responses,
UI and reasons say so (`TWO_ROLE_NOTE` for band 4, `DUAL_APPROVAL_NOTE` for band 5). Band 4 does not claim a distinct-person rule because the code
does not state one; a production system should enforce separation of duties for any two-role approval.

Currency: amounts keep their currency (`money.py`). INR, EUR and GBP use their own band thresholds; a missing or unsupported currency uses the
strictest thresholds and says so. The thresholds are planning values, not exchange rates. The gate's `amount_usd` field is explicitly USD-only.

**The action gate is a simulation.** It trusts caller-supplied `approvals` and `user_confirmed` and verifies no identity; every decision says
`simulated: true, approvals_verified: false` and the UI says so. A production system would need authenticated identities, server-side role
verification, a tamper-evident approval audit trail, separation of duties for dual approval (two *different* people), trusted backend
execution and the relevant compliance controls. None of that is faked here.

Dual approval: `capture_payment` needs the same approvers as any other financial band-5 action, and both the policy and the gate derive that from one rule
(`DUAL_APPROVAL_BAND`; `MONEY_ACTION_MIN_BAND` sets capture at band 5, refunds at band 1). Each decision exposes `dual_approval_required`. When it is true the reason says that two
different people must approve, and that this simulation cannot verify that the supplied role labels belong to two different people (they are caller-supplied strings, not identities).
Verifying distinct identities needs a production authentication system, which this project does not have and does not pretend to have.

## Gemini integration and failure handling

- `ChatGoogleGenerativeAI` (client created once) with `with_structured_output(<JSON schema>, method="json_schema")`; `max_retries=0` so retries are handled in one place.
- **Schema sent to Gemini (found by a live run).** The Pydantic schemas carry `minItems`/`maxItems` (exactly five advantages, five comparisons, ...). Gemini rejected that schema with HTTP 400 ("constraint that has too many states for serving"); a variant test (`scripts/gemini_schema_diagnose.py`) showed the array bounds were the cause, not string lengths or `$ref`. `llm.gemini_json_schema` therefore strips the array bounds from the request and writes them into each array's description; the reply is validated against the full Pydantic class, so a wrong count is rejected after one repair attempt. This moves enforcement of counts from the decoder to our validator: a wrong count can now occur and is caught, not prevented (`tests/test_gemini_schema.py`).
- **Retries** (tenacity): at most three attempts, exponential backoff with jitter, only for transient faults: 429, 5xx, timeouts, connection failures and a garbled (non-JSON) HTTP body.
  Authentication (401), permission (403), invalid request (400), not found (404) and validation failures are never retried.
- **Transport:** google-genai 3.x requires and defaults to `httpx2`, a fork whose exceptions are *not* subclasses of `httpx`'s. Classifying only `httpx` exceptions would never retry a
  real timeout (this was a defect, verified by observation and now covered by tests that run the real client against a local server). `llm.py` handles both namespaces.
- **One call, end to end (`GeminiGateway._attempt`):** wait for a free slot (`GEMINI_MAX_CONCURRENCY`, default 4; a semaphore per event loop), call Gemini under the transport timeout *and* a hard `asyncio.timeout` backstop, record the duration, queue wait and any provider-reported token usage, and let tenacity decide whether the failure is worth another attempt. Cancellation is never caught or retried: it releases the slot and propagates.
- **One analysis, end to end (`AdvisorService._structured`):** the whole thing, including backoff, the single repair attempt and any wait for a slot, runs inside one deadline (`GEMINI_DEADLINE_SECONDS`; default the larger of 240 s and twice the per-attempt timeout). Without it the worst case was six sequential calls, about nine minutes.
- **Error mapping:** 400 -> `upstream_rejected_request` (502; a server-side defect, found by a live run, never blamed on the user), 401/403 -> `gemini_auth_failed` (502), 404 -> `gemini_model_unavailable` (502), 429 -> `rate_limited` (429 with `Retry-After`), 5xx/connection/malformed body -> `gemini_unavailable` (503), timeouts and 504 -> `gemini_timeout` (504), invalid output after the repair attempt -> `invalid_model_output` (502). Which of these are retried is tabulated and tested in `docs/ENGINEERING_QUALITY.md`.
- **Cache and fan-out (`app/cache.py`, `AdvisorService`):** identical concurrent requests share one flight; the computation stores its own result; the last caller to leave cancels the flight; the quantum levels are cached one by one and run fail-fast (one failure cancels the others), so a retry recomputes only what is missing. The consolidated report runs its three sections in parallel and, if some fail, returns `status: partial` with the failed sections named and nothing invented (all three failing is an error).
- **Correlation and metrics (`app/observability.py`, `app/metrics.py`):** every response carries `X-Request-ID` and `Server-Timing`; the id is in every log line and in error bodies. `GET /api/metrics` returns aggregate counters, gauges and p50/p95 durations from a fixed set of names, so no prompt, patient data, key or header can appear in it.
- **Access and spend controls:** `API_ACCESS_TOKEN` (optional, off by default) protects the Gemini-backed routes and `/api/metrics` with a shared secret compared in constant time, checked before the rate limit so a refused request costs nothing, with wrong guesses limited per address; `CallBudget` counts real upstream attempts (retries included) in a sliding hour at the moment a call is about to start, so cached and shared answers and calls that never start cost nothing, and a spent budget is refused with an exact `Retry-After` and never retried (our own errors are never classed as provider faults). The application strips query strings from Uvicorn's access log, which is outside its secret-scrubbing filter.
- **Diagnostics:** the user sees only a safe message and error code; the log gets the exception class chain and HTTP status (scrubbed, bounded), never message text, bodies or keys.

## Trust boundaries and threat mapping (OWASP Top 10 for LLM Applications 2026)

| 2026 category | Where it is handled | What is and is not covered |
|---|---|---|
| LLM01 Prompt Injection | `safety.py`, `prompts.py`, `service.py`, `llm.py` | User text only in the human message inside `<untrusted_user_input>`; delimiters cannot be closed; patterns flagged; the policy engine never reads instructions; output validated; repair diagnostics value-free. OWASP says no reliable prevention exists: this limits impact, it does not prevent injection |
| LLM02 Sensitive Information Disclosure | `medical_input.py`, `safety.py` | Common, pattern-matched patient identifiers and patient-record-style inputs are rejected before a model call. This is best-effort screening, not guaranteed de-identification. PII is redacted and secrets scrubbed from input, logs and errors; logging is metadata-only. Pattern based: names without titles and indirect identifiers are missed, and real patient records remain prohibited |
| LLM03 Excessive Agency | `policy.py` | The model has no tools. Actions are proposals; `authorize_action` is the authority; unknown actions denied; medical diagnose/prescribe/treat/triage denied for every approval set. The gate is a simulation (see above) |
| LLM04 Supply Chain | `requirements.lock`, CI | Exact pins and `pip-audit`. **Not covered:** signed SBOM, artifact signing, hash-pinned installs |
| LLM06 Unbounded Consumption | `main.py`, `config.py`, `cache.py`, `llm.py` | Per-client rate limit weighted by model calls, streaming request-size limit, input-length cap, output-token cap, a cap on concurrent Gemini calls, per-attempt timeouts plus a per-analysis deadline, bounded retries, result cache with in-flight de-duplication and cancellation of calls nobody waits for, a budget on the TOTAL number of Gemini calls per hour (`budget.py`, default 600, in process), and an optional shared access token for the routes that spend quota. **Not covered:** per-user budgets (there are no users), a spending cap in money, a budget shared across several workers |
| LLM07 Misinformation | `schemas.py`, `sources.py` | Citations restricted to a verified registry; evidence type and limitations travel with each source; reasoning is labelled as such. A citation shows a source exists and is relevant, not that every sentence summarises it faithfully |
| LLM08 Hidden Context Exposure | `prompts.py` | The system prompt is assumed discoverable and holds no secrets; enforcement is in code, not in hidden instructions |
| LLM10 Improper Output Handling | `app.js`, `report.py`, `main.py` | DOM built from text nodes only; the report escapes `< > [ ] \| \``; CSP forbids inline script and style |
| LLM05 Data and Model Poisoning, LLM09 Vector and Embedding Weaknesses | n/a | The application trains no model and has no retrieval index or vector store |

OWASP renumbered categories between its 2025 and 2026 lists, so IDs from the two editions must not be mixed. Referencing OWASP does not make
this application secure; the table lists what is implemented and what is not.

Other web-layer controls: security headers (CSP without `unsafe-inline`, `nosniff`, `no-referrer`, `no-store` on the API) on **every** response including 413 and 500;
a pure-ASGI `BodyLimitMiddleware` (`app/body_limit.py`) wraps the whole application, so the limit holds on **every** route whether or not the route reads a body. It rejects an
oversized declared `Content-Length` immediately, and otherwise reads the actual stream, counting real bytes (chunked, missing or understated `Content-Length` are all covered),
stops at the limit (so buffering is bounded by 64 KB plus one chunk), returns 413 before any route executes (so no model call is made), and replays an accepted body to the route
unchanged as one `http.request` message. A client that disconnects mid-body never reaches the route. An earlier design relied on `FastAPI(max_body_size=...)`, which only counts bytes
a handler reads, and a declared-length check, which only reads a header; a chunked oversized body sent to the body-less `POST /api/quantum` therefore ran the handler and spent model
calls. `max_body_size` is kept as a second layer. Limitation: a body up to the limit is buffered in memory per request, which is small by design.
**The middleware bounds size and time:** the whole body must arrive within `REQUEST_BODY_TIMEOUT_SECONDS` (default 15) or the answer is 408 and nothing is dispatched.
It cannot bound a client that is slow to send its request headers, which never reaches the application; neither can Uvicorn. A public deployment needs reverse-proxy or server
protections (header read timeouts, connection limits, request buffering); they are not implemented in this repository, so the demo is not production-hardened. See [DEPLOYMENT.md](DEPLOYMENT.md).

## Key decisions and trade-offs

- **Deterministic engine plus LLM, not LLM alone.** The model explains and tailors; code decides. This costs flexibility (custom text is read with keyword rules that fail closed: wording that matches
  nothing is treated as needing human approval, though a keyword reader can still under-restrict unusual wording: see Limitations) and buys enforceability and testability. The risk scores are transparent heuristics, not calibrated probabilities. The "exposure-adjusted risk
  indicator" scales the consequence score by error rate, autonomy and missing supervision; it is not a residual risk because no control effect is modelled.
- **Gemini structured output, validated again.** Schema conformance does not guarantee correctness (`gemini-structured-output`), so counts, citations and cross-references are checked in code.
- **`method="json_schema"`** (Gemini-native) rather than function calling, which `langchain-google-genai` documents as less reliable for new code.
- **One client per process.** The chat model and its structured runnables are created once and reused.
- **No framework on the front end.** About 480 lines of vanilla JS with a strict CSP; no build step and no CDN, so a judge can run it offline apart from the Gemini call.
- **Model id is configuration.** Gemini ids and shutdown dates change (`gemini-models`).
- **Built-in body limit plus a guard.** A vetted framework feature is preferable to a hand-written limiter; the guard exists only for the case it does not cover.

## Extending

- New scenario: add a row to `app/scenarios.py` (factors are explicit and reviewable) and a case to `evals/cases.py`.
- New source: add to `app/sources.py` with its limitations; run `python scripts/export_evidence.py` and `python scripts/verify_citations.py`.
- New domain module: add a `Domain`, domain rules in `prompts.py`, prohibited actions and the action table in `policy.py`.
- Real integrations (a shop or hospital system) are out of scope.

## Known limitations

- The action gate is a simulation that trusts caller-supplied approvals (above).
- A second model can be configured (`GEMINI_FALLBACK_MODEL`); it is tried only after the primary's retries fail on a transient fault, and the model that answered is recorded on every result. Both models can still be down at once.
- Rate limiting and the cache are in-process; use a shared store behind multiple workers or a reverse proxy, and note the limiter keys on the socket peer address (an IPv6 address as its /64; `X-Forwarded-For` is ignored). The limiter's table is bounded (`RATE_LIMIT_MAX_CLIENTS`): beyond it, unseen clients share one overflow allowance, which keeps memory bounded and prevents a flood of addresses from earning an allowance each, at the cost of throttling genuine newcomers together during a flood.
- Injection detection is pattern-based and incomplete by nature; it is a signal, not a defence. The defence is that user text cannot change the policy.
- Medical-input detection and PII redaction are regular-expression based: they miss names without titles, free-text descriptions that identify someone indirectly, and anything without a pattern. They do not make arbitrary text anonymous.
- Free-text risk classification is a keyword reader that **fails closed**: custom e-commerce wording that matches no risk rule and no known low-consequence activity needs human approval, and a medical task in which the AI is to decide or act alone is autonomous clinical (never permitted). Limits, tested and stated: benign words added to risky text count as recognised, so unusual wording can still under-restrict; medical text that describes clinical work without an AI-decides phrase stays decision support (a human decides). Catalogue scenarios have fixed floors, text added to one can only raise them, and the action gate is separate.
- Quantum and regulatory content is written for the state of knowledge in `docs/EVIDENCE.md` and ages quickly.
- Live Gemini behaviour is only partly measured: on 29 November Tasks 1 and 2 passed live on `gemini-3.6-flash` and Task 3 on `gemini-3.5-flash-lite`, and on 30 November, with the current gateway, all four live tests passed on `gemini-3.5-flash-lite` (in two runs, and together in a single run on 1 December) (`docs/LIVE_VERIFICATION.md`); prompt quality and per-call latency are unmeasured unless you run `pytest -m live` and `python -m evals.run_eval`.
