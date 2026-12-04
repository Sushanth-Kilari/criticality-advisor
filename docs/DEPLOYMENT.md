# Deployment notes and operational limits

This repository ships an application and a demo command (`python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`). It does **not** ship
a reverse proxy, a container image, TLS, authentication, or any infrastructure configuration, and none of the infrastructure protections below is implemented here
(the application's own deadline for a request body, described next, does not replace them). They are requirements for anyone who exposes the service beyond a local demo. This prototype is not production-hardened.

## What the application does, and what it cannot do

`app/body_limit.py` bounds the **size** of a request body: it counts the real bytes of the ASGI stream, returns 413 once the limit
(64 KB) is passed, never runs a route for a rejected request, and replays an accepted body to the route unchanged.

It also bounds the **time** a request body may take: the whole body must arrive within `REQUEST_BODY_TIMEOUT_SECONDS` (default 15), or the answer is 408, the connection is
closed and no route or model call runs. It is one deadline for the complete body, so trickled bytes cannot extend it. `tests/test_slow_client.py` checks this against the
ASGI application and a real Uvicorn server.

It does **not** bound the time a client takes to send its request **headers**: the application is not called until they are complete. A client that opens a connection and
stalls in the headers is held for as long as the server lets it, and many such connections are the classic slow-client ("slowloris") resource-exhaustion pattern. An
application-level limit does not replace infrastructure-level protection against it.

What the application does not do either: request-header read timeouts, per-IP connection limits, TLS, authentication, shared rate limiting
across workers (the limiter and cache are in-process), spending caps on the Gemini account.

## What the ASGI server provides (Uvicorn 0.55, the version pinned in `requirements.lock`)

Uvicorn offers `--timeout-keep-alive` (closes an **idle** keep-alive connection), `--limit-concurrency` (caps concurrent connections or tasks and
answers 503 beyond it), `--h11-max-incomplete-event-size` (caps the bytes of a request line or header block the h11 parser will buffer, default
16 KiB), `--backlog`, `--limit-max-requests` and `--timeout-graceful-shutdown`. It has **no option for a request-header read timeout or a
request-body read timeout**, so Uvicorn alone does not stop a slow client. The application bounds the body itself (above); only a reverse proxy can bound the headers, so run it
behind one.

## Requirements for a public deployment

| Protection | Why it matters here | Consequence of setting it too tight | How to choose |
|---|---|---|---|
| **Request-header timeout** at the reverse proxy (for nginx, `client_header_timeout`) | Ends connections that open and never finish their headers | Legitimate clients on very slow or lossy links are cut off | Measure real client behaviour; start from the proxy's documented default and tighten only with evidence |
| **Request-body read timeout** at the proxy (nginx `client_body_timeout`: the gap between two reads, not the total time) | The application ends a body that has not fully arrived in time (408), but a proxy ends it earlier, before it occupies a Python connection | Large legitimate uploads on slow links fail; this app's bodies are at most 64 KB, so a short value is realistic here | Size it to the 64 KB limit, not to general uploads |
| **Request-size limit at the proxy** (nginx `client_max_body_size`) set at or below the application's 64 KB, so oversized requests are refused before reaching Python | Rejects oversized bodies cheaply and early; the app limit stays as the second layer | If set below 64 KB, legitimate requests get 413 from the proxy with a different body | Keep the two limits equal or the proxy slightly larger, and test both |
| **Request buffering at the proxy** (nginx buffers the request by default; `proxy_request_buffering` must not be turned off) | The proxy absorbs slow uploads and forwards a complete request to the app, so slow clients tie up the proxy, not a Python worker | Turning it off streams slow bodies straight to the app and removes this benefit | Leave it on |
| **Connection limits per client address and in total** (nginx `limit_conn`, plus `--limit-concurrency` on Uvicorn as a last guard) | Bounds how many connections one client, or all clients, can hold open | Clients behind one shared address (offices, carrier NAT) share the budget; too low a total returns 503 to everyone under load | Set from measured peak concurrency; the model-call path is slow (up to the 90 s Gemini timeout), so it needs headroom |
| **Request-rate limiting at the proxy** (nginx `limit_req`) | The in-app limiter is per process and keys on the socket peer, which behind a proxy is the proxy itself | A shared address can be throttled together | Key on the real client address that the proxy sees; do not trust unauthenticated `X-Forwarded-For` |
| **Idle keep-alive timeout** (`--timeout-keep-alive`, proxy upstream keep-alive) | Frees idle connections | Too short causes needless reconnects | Keep the proxy's upstream keep-alive shorter than Uvicorn's so the proxy never reuses a connection Uvicorn has closed |
| **TLS, authentication, a spending cap on the Gemini key** | Out of scope for the prototype; without authentication anyone who can reach the service can spend model calls | n/a | Required before any real use |

The numbers in the last column are deliberately not given: a timeout that is correct for one deployment cuts off legitimate clients in
another, so choose each from measurement, and re-test after any change that the 413 behaviour, the security headers, and the model-call
budget still hold.

## Concurrency, deadlines and metrics

- `RATE_LIMIT_MAX_CLIENTS` (default 10000) bounds the in-app limiter's table. When it is full of recently active clients, new clients share one overflow allowance (and may see 429) instead of each getting their own; `rate_limit_overflow_total` in `/api/metrics` counts those requests, so a steadily rising value means a flood or a limit that is too small for your traffic. The limiter keys on the socket peer (IPv6 as a /64) and never reads `X-Forwarded-For`.
- `CORS_ORIGINS` lists the exact origins allowed to call the API from a browser; they may send `Content-Type`, `Authorization` and `X-API-Key` (GET and POST only, no credentials), which is what lets a page on that origin present `API_ACCESS_TOKEN`. The token is still enforced by the application.
- `GEMINI_FALLBACK_MODEL` (default unset) names a second model for transient failures only. Its calls share the call budget, the concurrency cap and the deadline of the analysis; `gemini_fallback_total` in `/api/metrics` counts the switches, so a steadily rising value means the primary model is unhealthy. Model quotas are per model, so a fallback also helps when the primary is rate limited.
- `GEMINI_MAX_CONCURRENCY` (default 4) caps Gemini calls in flight **per process**. With several workers the real cap is workers x the setting, and each worker has its own cache and rate-limit budget; size the setting against the provider's quota, not against this application.
- `GEMINI_DEADLINE_SECONDS` bounds one analysis end to end. Keep a proxy or client timeout **longer** than it, or users will see the proxy's error instead of `gemini_timeout`.
- Uvicorn's loggers are outside this application's secret-scrubbing filter, and its access log prints the full URL including the query string. The application therefore removes query strings from those lines with a separate filter (tested against a real uvicorn process); `--no-access-log` remains available. The application's own request log never records the query string or body.
- `API_ACCESS_TOKEN` (optional, at least 16 characters; generate one with `python -c "import secrets; print(secrets.token_urlsafe(24))"`): when set, the Gemini-backed routes and `/api/metrics` require `Authorization: Bearer <token>` or `X-API-Key`; deterministic and static routes stay open because they spend no quota. Wrong guesses are limited to 10 per minute per address, and the right token is never blocked. It is a shared secret for a deployment, not user authentication, and it is only as private as the connection: use TLS.
- `GEMINI_MAX_CALLS_PER_HOUR` (default 600, 0 = unlimited) caps the total number of Gemini calls this process makes in a sliding hour, retries included. A spent budget returns 429 `call_budget_exhausted` with an exact `Retry-After` and nothing is sent to Gemini. It is per process: several workers each have their own budget, so size it as workers x the setting.
- `GET /api/metrics` is open unless `API_ACCESS_TOKEN` is set, and returns only aggregate counters and durations (tested to contain no prompts, patient data, keys or headers). Still restrict it at the proxy; it reveals traffic volume and failure rates.
- Every response has `X-Request-ID`; a valid inbound id (8 to 64 characters of letters, digits, `.`, `_`, `-`) is kept so a proxy can supply its own, anything else is replaced. The id is also in every log line and in error bodies.

## Verifying a deployment

- Send an oversized chunked body with no `Content-Length` to `POST /api/quantum`: expect 413 and no model call.
- Open a connection, send part of a header block, then stall: the proxy should close it within the configured header timeout.
- Send a valid request line and headers announcing a body, send a few bytes, then stall: the proxy should close it within the body timeout.
- Confirm responses still carry the security headers (CSP, `nosniff`, `no-referrer`) on 200, 413 and 500.

None of these checks has been performed against a deployed environment, because no deployment exists in this repository.
