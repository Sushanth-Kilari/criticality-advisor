# Architecture

One application serves all three challenge tasks. The modules share a single Gemini gateway, one set of prompt
components, one validation layer, one risk engine and one source registry. Only the domain rules differ.

```
Browser (vanilla JS, text nodes only, no secrets)
   │  JSON over /api
FastAPI  app/main.py ── CSP, size cap, rate limit, sanitised errors
   │
AdvisorService  app/service.py ── orchestration, cache, one repair attempt
   ├── safety.py      sanitise · injection flags · secret scrub · PII redaction · enforce_policy
   ├── classify.py    keywords → risk-factor floors and clinical tier (deterministic)
   ├── policy.py      criticality · ceiling · prohibitions · baseline controls · action gate (deterministic)
   ├── prompts.py     ChatPromptTemplate components (system = trusted, human = untrusted data)
   ├── llm.py         GeminiGateway: ChatGoogleGenerativeAI + with_structured_output + retries
   ├── schemas.py     Pydantic contracts (what Gemini must return, what the API returns)
   ├── sources.py     verified source registry (only ids the model may cite)
   └── report.py      Markdown report, evidence kept separate from recommendation
```

## Request flow (Tasks 1 and 2)

1. **Resolve** the input: a catalogue scenario or custom text. Custom text passes through one function,
   `AdvisorService._prepare_untrusted`: normalise and length-check, flag injection patterns, scrub secret-like strings,
   redact identifier-like strings. Nothing else may touch user text.
2. **Decide (no model).** `classify.infer_factors` reads the text for consequences (refund, payment, clinical verbs, amounts).
   User-adjusted factors can only *raise* consequence factors above those floors. `policy.evaluate` computes criticality
   from consequences, the automation ceiling, approvals, and the actions that are never autonomous.
3. **Explain (model).** Gemini receives the policy decision and the evidence list in the *system* message (both
   produced by our code), and the scenario plus untrusted text in the *human* message. It returns a Pydantic-typed assessment through Gemini's
   JSON-schema structured output.
4. **Validate.** Server-side validators check exactly five advantages and disadvantages, risk and mitigation cross-references,
   at least three distinct verified citations, and that every cited id exists in the registry. A failure triggers at most one repair
   attempt (the validation error is passed back as data), then the response is rejected.
5. **Enforce.** `safety.enforce_policy` caps the model's recommended level at the ceiling, clears any "unattended execution" recommendation the policy forbids,
   and corrects feasibility wording that contradicts the policy (for example "feasible" for autonomous clinical work).
6. **Return** policy, assessment, final level, safety notes and resolved sources. The UI labels which parts are code-computed and which are model-generated.

Task 3 makes three parallel structured calls (one per criticality level, five comparisons each) with the same
infrastructure, plus an optional fact-check call. Validators forbid a "quantum is better today" verdict and any maturity
claim stronger than "niche early access", so hype cannot pass validation.

## Trust boundaries and threat model

| Threat (OWASP LLM 2025) | Where it is handled | Mechanism |
|---|---|---|
| LLM01 prompt injection | `safety.py`, `prompts.py`, `service.py` | User text only in human message inside `<untrusted_user_input>`; delimiters cannot be closed; patterns flagged; policy engine ignores instructions; outputs validated |
| LLM06 excessive agency | `policy.py` | The model has no tools. Actions are *proposals*; `authorize_action` is the authority; unknown actions are denied; medical diagnose/prescribe/treat/triage denied for every approval set |
| LLM02 sensitive information disclosure | `safety.py` | Redaction before any model call; secrets scrubbed from input, logs and errors; metadata-only logging |
| LLM05 improper output handling | `app.js`, `report.py` | DOM built from text nodes only; report escapes `< > [ ] \| \`` ; CSP forbids inline script and style |
| LLM09 misinformation | `schemas.py`, `sources.py` | Citations restricted to a verified registry; evidence type and limitations travel with each source |
| Denial of wallet / abuse | `main.py`, `cache.py` | Per-client rate limit weighted by model calls; input and body caps; TTL cache with in-flight de-duplication |
| Secret exposure | `config.py`, `main.py` | Key read server-side only (`SecretStr`), never serialised, never in the static bundle; log filter scrubs records; generic 500 responses |

Prompt wording is guidance. Nothing safety-relevant depends on the model obeying it: ceilings, prohibitions, approvals and
citation checks are code.

## Key decisions and trade-offs

- **Deterministic engine plus LLM, not LLM alone.** The model explains and tailors; code decides. This costs flexibility (custom
  text is read with keyword rules and is therefore conservative) and buys enforceability and testability. The risk scores are transparent heuristics, not calibrated probabilities.
- **Gemini structured output, validated again.** Schema conformance does not guarantee correctness (`gemini-structured-output`), so counts, citations and cross-references are checked in code.
- **`method="json_schema"`** (Gemini-native) rather than function calling, which `langchain-google-genai` documents as less reliable for new code.
- **Retries in one place.** The LangChain client is built with `max_retries=0`; `GeminiGateway` retries only transient errors (429, 5xx, timeouts, connection failures)
  with exponential backoff and jitter, three attempts by default. Authentication, not-found, invalid-request and validation errors are never retried.
- **One client per process.** The chat model and its structured runnables are created once and reused.
- **No framework on the front end.** About 470 lines of vanilla JS with a strict CSP; no build step and no CDN, so a judge can run it offline apart from the Gemini call.
- **Model id is configuration.** Gemini ids and shutdown dates change (`gemini-models`).

## Extending

- New scenario: add a row to `app/scenarios.py` (factors are explicit and reviewable) and a case to `evals/cases.py`.
- New source: add to `app/sources.py` with its limitations; run `python scripts/export_evidence.py`.
- New domain module: add a `Domain`, domain rules in `prompts.py`, prohibited actions and the action table in `policy.py`.
- Real integrations (a shop or hospital system) are out of scope: the action gate is simulated and executes nothing.

## Known limitations

- The action gate (`/api/actions/authorize`) is a simulation that trusts the `approvals` and `user_confirmed` fields supplied by the caller. A real deployment must bind approvals to authenticated identities and execute actions only server-side after verifying them.
- Rate limiting and the cache are in-process; use a shared store behind multiple workers or a reverse proxy.
- Injection detection is pattern-based and incomplete by nature; it is a signal, not a defence. The defence is that user text cannot change the policy.
- PII redaction is regular-expression based and will miss names and free-text identifiers.
- Quantum content is written for the state of knowledge listed in `docs/EVIDENCE.md` and ages quickly.
