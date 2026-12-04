"""HTTP API and static frontend. The API key never leaves the server: the browser only talks to /api."""

from __future__ import annotations

import hmac
import ipaddress
import logging
import math
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import policy
from app.body_limit import BodyLimitMiddleware
from app.config import Settings, get_settings
from app.errors import AdvisorError, AuthenticationRequiredError, RateLimitedError
from app.llm import GeminiGateway, ModelGateway
from app.metrics import Metrics
from app.metrics import metrics as default_metrics
from app.observability import ObservabilityMiddleware, RequestIdFilter, protect_uvicorn_access_log, request_id_var
from app.safety import SecretScrubFilter
from app.scenarios import scenarios_for
from app.schemas import (
    ActionDecision,
    ActionRequest,
    ConsolidatedReport,
    Domain,
    DomainAssessmentResult,
    DomainRequest,
    QuantumAnswerResult,
    QuantumAskRequest,
    QuantumResult,
    ReportRequest,
)
from app.service import AdvisorService
from app.sources import SOURCES

log = logging.getLogger("advisor.api")
STATIC_DIR = Path(__file__).parent / "static"
MAX_BODY_BYTES = 64 * 1024
VERSION = "1.0.0"

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
    "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)


SECURITY_HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


class SecurityHeadersMiddleware:
    """Pure ASGI middleware: adds the security headers to EVERY response, including the 413 and 500 responses
    produced by the layers outside any user middleware. It wraps only `send`, so request streaming is untouched."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        is_api = scope.get("path", "").startswith("/api")

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in SECURITY_HEADERS.items():
                    headers[name] = value
                if is_api:
                    headers["Cache-Control"] = "no-store"
            await send(message)

        await self.app(scope, receive, send_with_headers)


class SecureFastAPI(FastAPI):
    """FastAPI with the security headers, request tracing and the universal body limit, all outside the framework.

    Order, outermost first: security headers -> observability (request id, timing, HTTP metrics) -> body limit -> FastAPI (its own
    `max_body_size` stays as a second layer). The body limit runs before routing, so it protects routes that never read a body
    (see app/body_limit.py), and a 413 or 408 still carries the security headers and a request id.
    """

    def __init__(self, *args, metrics_registry: Metrics | None = None, body_timeout: float = 15.0, **kwargs) -> None:
        self._metrics_registry = metrics_registry or default_metrics
        self._body_timeout = body_timeout
        super().__init__(*args, **kwargs)

    def build_middleware_stack(self) -> ASGIApp:
        """Wrap the framework's stack, outermost first: security headers, observability, the body limit, then FastAPI itself."""
        limited = BodyLimitMiddleware(super().build_middleware_stack(), MAX_BODY_BYTES, self._body_timeout)
        return SecurityHeadersMiddleware(ObservabilityMiddleware(limited, self._metrics_registry))


OVERFLOW_CLIENT = "*overflow*"  # not a possible peer address, so no real client can collide with it


def client_key(host: str) -> str:
    """The identity a client is limited under. An IPv6 address is reduced to its /64, because one subscriber is normally given a whole /64
    and could otherwise present 2**64 'different' clients; an IPv4-mapped IPv6 address counts as its IPv4 address. Anything that is
    not an IP literal (a test client's name, 'unknown') is used as it is. X-Forwarded-For is deliberately never read: a client can write it."""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return str(ip.ipv4_mapped)
        return str(ipaddress.ip_network(f"{ip}/64", strict=False))
    return str(ip)


class RateLimiter:
    """Sliding-window limiter per client (in-process: fine for one worker; use a shared store behind many).

    Memory is bounded. At most `max_clients` entries exist at once (one of them is the overflow bucket), each holding at most `limit` timestamps. When the table
    is full, entries that have gone idle for a whole window are dropped first (at most once a second, so a flood cannot make every
    request pay for a sweep). If it is still full, a client that is not yet tracked is counted in ONE shared overflow bucket that has
    the same limit: it is throttled, never waved through, and a flood of unique addresses cannot grow the table or earn each address a
    fresh allowance. The price is deliberate: while the table is full of recently active clients, new clients share one allowance and may
    see 429 until a tracked client falls idle. Clients already tracked are not affected."""

    def __init__(
        self,
        limit: int,
        window: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
        max_clients: int = 10_000,
        on_overflow: Callable[[], None] | None = None,
    ) -> None:
        if max_clients < 2:
            raise ValueError("max_clients must be at least 2 (one slot is the shared overflow bucket)")
        self._limit, self._window, self._clock = limit, window, clock
        self._max_clients, self._on_overflow = max_clients, on_overflow
        self._hits: dict[str, deque[float]] = {}
        self._last_sweep = float("-inf")

    @property
    def tracked_clients(self) -> int:
        """Number of entries currently held (never more than `max_clients`)."""
        return len(self._hits)

    def _is_idle(self, q: deque[float], now: float) -> bool:
        return not q or now - q[-1] > self._window

    def _sweep(self, now: float) -> None:
        self._last_sweep = now
        for k in [k for k, q in self._hits.items() if self._is_idle(q, now)]:
            del self._hits[k]

    def _has_room(self) -> bool:
        real = len(self._hits) - (OVERFLOW_CLIENT in self._hits)  # one slot of max_clients is always kept for the overflow bucket
        return real < self._max_clients - 1

    def _slot_for(self, client: str, now: float) -> str:
        if client in self._hits or self._has_room():
            return client
        if now - self._last_sweep >= 1.0:
            self._sweep(now)
            if self._has_room():
                return client
        if self._on_overflow is not None:
            self._on_overflow()
        return OVERFLOW_CLIENT

    def check(self, client: str, cost: int = 1) -> None:
        """Count a request of weight `cost` (the number of model calls the route can make) against `client`, or raise RateLimitedError
        with an exact Retry-After.
        """
        now = self._clock()
        key = self._slot_for(client_key(client), now)
        q = self._hits.get(key)
        if q is None:
            q = deque()
        while q and now - q[0] > self._window:
            q.popleft()
        if len(q) + cost > self._limit:
            # exact: the moment enough of the oldest hits have left the window for this request to fit
            needed = len(q) + cost - self._limit
            frees_at = q[min(needed, len(q)) - 1] + self._window if q else now + self._window
            raise RateLimitedError(retry_after=max(1, math.ceil(frees_at - now)))
        q.extend([now] * cost)
        self._hits[key] = q  # a rejected request never creates an entry


def _configure_logging(settings: Settings) -> None:
    logger = logging.getLogger("advisor")
    logger.setLevel(getattr(logging, settings.log_level.upper(), logging.INFO))
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s [%(request_id)s]: %(message)s"))
        logger.addHandler(handler)
    protect_uvicorn_access_log()
    secrets = tuple(s.get_secret_value() for s in (settings.gemini_api_key, settings.api_access_token) if s)
    for h in logger.handlers:
        if not any(isinstance(f, RequestIdFilter) for f in h.filters):
            h.addFilter(RequestIdFilter())  # first: gives every record its request id
        existing = next((f for f in h.filters if isinstance(f, SecretScrubFilter)), None)
        if existing is None:
            h.addFilter(SecretScrubFilter(*secrets))
        else:
            existing.add_secrets(*secrets)  # found by a test: a second app in one process used to leave its own secrets unscrubbed


def create_app(settings: Settings | None = None, gateway: ModelGateway | None = None, registry: Metrics | None = None) -> FastAPI:
    """Build the FastAPI application: routes, security headers, CORS (only for configured origins), the rate limiters, the optional
    access token, the error handlers and the static frontend. `gateway` and `registry` can be injected (tests do); otherwise the real
    Gemini gateway and the process-wide metrics are used.
    """
    settings = settings or get_settings()
    _configure_logging(settings)
    registry = registry or default_metrics
    service = AdvisorService(gateway or GeminiGateway(settings, metrics=registry), settings, metrics=registry)

    def overflowed() -> None:
        registry.inc("rate_limit_overflow_total")

    limiter = RateLimiter(settings.rate_limit_per_minute, max_clients=settings.rate_limit_max_clients, on_overflow=overflowed)
    # failed token attempts per client per minute; a correct token is never counted or blocked
    auth_failures = RateLimiter(10, max_clients=settings.rate_limit_max_clients, on_overflow=overflowed)
    token = settings.api_access_token.get_secret_value().strip() if settings.api_access_token else None
    # Interactive docs are disabled: Swagger UI loads scripts from a CDN, which the strict CSP (and a small attack surface) forbids.
    # The universal limit is BodyLimitMiddleware (SecureFastAPI): it bounds the stream before any route runs. FastAPI's own
    # max_body_size is kept as a second, independent layer for routes that parse a body.
    app = SecureFastAPI(
        title="Criticality-Aware AI Automation Advisor",
        version=VERSION,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        max_body_size=MAX_BODY_BYTES,
        metrics_registry=registry,
        body_timeout=settings.request_body_timeout_seconds,
    )

    def require_token(request: Request) -> None:
        """If an access token is configured, the request must present it. Checked before the rate limit, so a refused request costs no budget."""
        if token is None:
            return
        header = request.headers.get("authorization", "")
        supplied = header[7:].strip() if header[:7].lower() == "bearer " else request.headers.get("x-api-key", "").strip()
        if supplied and hmac.compare_digest(supplied.encode("utf-8"), token.encode("utf-8")):
            return
        registry.inc("auth_rejections_total")
        auth_failures.check(request.client.host if request.client else "unknown")  # raises 429 for a client that keeps guessing
        raise AuthenticationRequiredError()

    protected = Depends(require_token)

    def limited(cost: int):
        def dep(request: Request) -> None:
            limiter.check(request.client.host if request.client else "unknown", cost)

        return Depends(dep)

    if settings.cors_origin_list:
        # Only the listed origins, only the methods the API uses, and only the headers a browser client needs: the body type and the two
        # ways of presenting the optional access token. No wildcard and no credentials (cookies are never used), so a page on another
        # origin gets nothing it was not explicitly given. CORS only lets a browser READ the answer: the token is still checked by the app.
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origin_list,
            allow_methods=["GET", "POST"],
            allow_headers=["Content-Type", "Authorization", "X-API-Key"],
            allow_credentials=False,
        )

    def error_body(code: str, message: str, **extra) -> dict:
        # `request_id` lets a user quote the failing request and an operator find its log lines; it carries no request content.
        return {"error": {"code": code, "message": message, "request_id": request_id_var.get(), **extra}}

    @app.exception_handler(AdvisorError)
    async def advisor_error(_: Request, exc: AdvisorError):
        headers = dict(exc.headers or {})
        if getattr(exc, "retry_after", None):
            headers["Retry-After"] = str(exc.retry_after)
        return JSONResponse(error_body(exc.code, exc.user_message), status_code=exc.status_code, headers=headers or None)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException):
        messages = {404: "Not found.", 405: "Method not allowed.", 413: "The request is too large."}
        return JSONResponse(
            error_body(f"http_{exc.status_code}", messages.get(exc.status_code, "The request could not be handled.")),
            status_code=exc.status_code,
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        # Report where and why, never echo the submitted values back.
        problems = [{"field": ".".join(str(p) for p in e["loc"] if p != "body"), "message": e["msg"]} for e in exc.errors()]
        return JSONResponse(error_body("invalid_input", "The request was not valid.", problems=problems), status_code=422)

    @app.exception_handler(Exception)
    async def unexpected(_: Request, exc: Exception):
        # Class name only: the message of an unexpected exception can contain request content, which must not reach the logs.
        # Set LOG_LEVEL=DEBUG to also log the (scrubbed) traceback while debugging.
        log.error("unexpected error: %s", type(exc).__name__, exc_info=log.isEnabledFor(logging.DEBUG))
        return JSONResponse(error_body("internal_error", AdvisorError.user_message), status_code=500)

    # ---------------------------------------------------------------- read-only
    @app.get("/api/health")
    async def health():
        return {
            "status": "ok",
            "version": VERSION,
            "model": settings.gemini_model,
            "gemini_configured": settings.gemini_configured,
            "access_token_required": token is not None,  # only whether one is needed, never the token
        }

    @app.get("/api/metrics", dependencies=[protected])
    async def metrics_view():
        """Aggregate counters and durations for this process. Contains no prompts, patient data, keys or headers (see app/metrics.py)."""
        return registry.snapshot()

    @app.get("/api/scenarios")
    async def scenarios():
        def row(s):
            p = policy.evaluate(s.domain, s.factors, s.tier)
            return {
                "id": s.id,
                "title": s.title,
                "description": s.description,
                "clinical_tier": s.tier.value,
                "factors": s.factors.model_dump(),
                "policy": {
                    "criticality": p.criticality.value,
                    "consequence_score": p.consequence_score,
                    "max_automation_level": p.max_automation_level.value,
                    "proposed_automation_level": p.proposed_automation_level.value,
                    "human_approval_required": p.human_approval_required,
                },
            }

        return {d.value: [row(s) for s in scenarios_for(d)] for d in Domain} | {"limits": {"max_input_chars": settings.max_input_chars}}

    @app.get("/api/sources")
    async def sources():
        return {"sources": [s.model_dump() for s in SOURCES]}

    @app.get("/api/actions")
    async def actions():
        return {d.value: a for d, a in policy.KNOWN_ACTIONS.items()}

    # ---------------------------------------------------------------- deterministic (no Gemini key needed)
    @app.post("/api/policy/{domain}")
    async def evaluate_policy(domain: Domain, req: DomainRequest):
        rt, decision = service.evaluate_policy(domain, req)
        return {"title": rt.title, "policy": decision.model_dump(mode="json"), "notes": rt.notes}

    @app.post("/api/actions/authorize", response_model=ActionDecision)
    async def authorize(req: ActionRequest):
        return policy.authorize_action(req)

    # ---------------------------------------------------------------- Gemini-backed
    @app.post("/api/assess/{domain}", response_model=DomainAssessmentResult, dependencies=[protected, limited(1)])
    async def assess(domain: Domain, req: DomainRequest):
        return await service.assess(domain, req)

    @app.post("/api/quantum", response_model=QuantumResult, dependencies=[protected, limited(3)])
    async def quantum():
        return await service.quantum()

    @app.post("/api/quantum/ask", response_model=QuantumAnswerResult, dependencies=[protected, limited(1)])
    async def quantum_ask(req: QuantumAskRequest):
        return await service.ask_quantum(req.question)

    @app.post("/api/report", response_model=ConsolidatedReport, dependencies=[protected, limited(5)])
    async def report(req: ReportRequest):
        return await service.report(req)

    if STATIC_DIR.exists():
        app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app


app = create_app()
