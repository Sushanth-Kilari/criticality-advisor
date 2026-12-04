# Security

This is a hackathon demonstration, not a production service: every workflow is **simulated**, the medical module uses synthetic data only, and the
service is not hardened for exposure to the open internet (see "Known limitations"). The controls below are implemented and tested; the evidence for each
(code, test, measured result, remaining limitation) is in [docs/ENGINEERING_QUALITY.md](docs/ENGINEERING_QUALITY.md), and the threat mapping is in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Reporting a problem

Please do not post exploit details publicly. Use the repository's **Security** tab ("Report a vulnerability") if it is enabled; otherwise open an issue
that says only that you found a security problem and how to reach you, and details will be exchanged privately. A real key or real patient data found
in the repository history is a vulnerability: report it the same way.

## What is protected, and how

| Area | Control | Where |
|---|---|---|
| API key | Server-side only (`SecretStr`); never sent to the browser; scrubbed from logs, errors, metrics and every output file; a repository secret scan runs in the test suite | `app/config.py`, `app/safety.py`, `tests/test_secret_scan.py` |
| Untrusted text | User text is confined to one `<untrusted_user_input>` block in the human message, never the system message; the model's output cannot raise the deterministic ceiling or weaken a medical prohibition | `app/prompts.py`, `app/safety.py::enforce_policy`, [docs/PROMPT_DESIGN.md](docs/PROMPT_DESIGN.md) |
| Medical input | Common patient identifiers and record-style inputs are rejected before any model call (best-effort screening, not de-identification) | `app/medical_input.py` |
| HTTP | Security headers on every response including errors; request-body size limit (413) and a total time limit for the body (408) before routing; typed errors with no stack traces or provider text | `app/main.py`, `app/body_limit.py`, `app/errors.py` |
| Abuse | Per-client rate limit with bounded memory (IPv6 as /64, `X-Forwarded-For` never trusted); a total Gemini call budget per hour; bounded concurrency; a hard timeout and an end-to-end deadline per analysis | `app/main.py::RateLimiter`, `app/budget.py`, `app/llm.py` |
| Access | Optional shared token (`API_ACCESS_TOKEN`, 16 or more characters, constant-time comparison) for the Gemini-backed routes and `/api/metrics`; failed guesses are rate limited | `app/main.py::require_token` |
| Browsers | CORS is off unless origins are listed; listed origins are matched exactly, with GET and POST only and `Content-Type`, `Authorization`, `X-API-Key`; no wildcard, no credentials | `app/main.py` |
| Logs | Uvicorn's access log is filtered so a query string is never recorded | `app/observability.py` |
| Dependencies | Runtime versions are locked; `pip-audit` runs in CI on the locked set | `requirements.lock`, `.github/workflows/ci.yml` |
| Tests that prove it | A security regression suite and a mutation check that re-introduces 19 deliberate defects and requires the tests to fail | `tests/test_security_regression.py`, `scripts/mutation_check.py` |

## Known limitations

- **No user authentication.** The optional token authenticates a deployment, not a person, and it is **off by default**. The simulated action gate verifies no identity.
- **Pattern-based safety at the edges.** Injection detection, patient-identifier screening and free-text risk classification are keyword readers. They fail closed
  where they can, and their documented gaps are tested, but they are not complete. Prompt-injection resistance is not a property of the prompt.
- **In-process state.** The rate limiter, cache and call budget live in one process; several workers each keep their own. Behind a reverse proxy every user shares the proxy's address.
- **Not covered by the application:** TLS, request-header read timeouts, connection limits and the rest of slow-client protection (the application bounds only the request body, in size and time). They are deployment requirements ([docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)).
- **Model text can be wrong.** Counts, citations and policy ceilings are enforced by code; the wording and the analysis are not guaranteed.

Never type real patient information or a real secret into the application.
