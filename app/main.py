"""HTTP API and static frontend. The API key never leaves the server: the browser only talks to /api."""

from __future__ import annotations

import logging
import time
from collections import defaultdict, deque
from collections.abc import Callable
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import policy
from app.config import Settings, get_settings
from app.errors import AdvisorError, RateLimitedError
from app.llm import GeminiGateway, ModelGateway
from app.safety import SecretScrubFilter, scrub_secrets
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


class DeclaredLengthGuard:
    """Pure ASGI: reject a request whose declared Content-Length already exceeds the limit BEFORE any endpoint runs.

    FastAPI's streaming `max_body_size` enforces the real byte count while a body is being read. An endpoint that
    never reads a body (POST /api/quantum) would otherwise run to completion, spending model calls, and only then
    have its response replaced by a 413. This guard closes that gap; the streaming limit still covers chunked
    bodies and wrong or missing Content-Length headers.
    """

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            declared = Headers(scope=scope).get("content-length", "")
            if declared.isdigit() and int(declared) > self.max_bytes:
                body = {"error": {"code": "http_413", "message": "The request is too large."}}
                await JSONResponse(body, status_code=413, headers={"Connection": "close"})(scope, receive, send)
                return
        await self.app(scope, receive, send)


class SecureFastAPI(FastAPI):
    """FastAPI with the security headers on every response and an early declared-length check, both outermost."""

    def build_middleware_stack(self) -> ASGIApp:
        return SecurityHeadersMiddleware(DeclaredLengthGuard(super().build_middleware_stack(), MAX_BODY_BYTES))


class RateLimiter:
    """Sliding-window limiter per client (in-process: fine for one worker; use a shared store behind many)."""

    def __init__(self, limit: int, window: float = 60.0, clock: Callable[[], float] = time.monotonic) -> None:
        self._limit, self._window, self._clock = limit, window, clock
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, client: str, cost: int = 1) -> None:
        now = self._clock()
        q = self._hits[client]
        while q and now - q[0] > self._window:
            q.popleft()
        if len(q) + cost > self._limit:
            raise RateLimitedError()
        q.extend([now] * cost)
        if len(self._hits) > 5000:  # bound memory: drop idle clients
            for k in [k for k, v in self._hits.items() if not v or now - v[-1] > self._window]:
                del self._hits[k]


def _configure_logging(settings: Settings) -> None:
    logger = logging.getLogger("advisor")
    logger.setLevel(getattr(logging, settings.log_level.upper(), logging.INFO))
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        logger.addHandler(handler)
    secrets = (settings.gemini_api_key.get_secret_value(),) if settings.gemini_api_key else ()
    for h in logger.handlers:
        if not any(isinstance(f, SecretScrubFilter) for f in h.filters):
            h.addFilter(SecretScrubFilter(*secrets))


def create_app(settings: Settings | None = None, gateway: ModelGateway | None = None) -> FastAPI:
    settings = settings or get_settings()
    _configure_logging(settings)
    service = AdvisorService(gateway or GeminiGateway(settings), settings)
    limiter = RateLimiter(settings.rate_limit_per_minute)
    # Interactive docs are disabled: Swagger UI loads scripts from a CDN, which the strict CSP (and a small attack surface) forbids.
    # max_body_size counts bytes while the ASGI request stream is read (and checks Content-Length up front), so
    # chunked bodies, a missing Content-Length and a lying Content-Length are all limited, and reading stops at the limit.
    app = SecureFastAPI(
        title="Criticality-Aware AI Automation Advisor",
        version=VERSION,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        max_body_size=MAX_BODY_BYTES,
    )

    def limited(cost: int):
        def dep(request: Request) -> None:
            limiter.check(request.client.host if request.client else "unknown", cost)

        return Depends(dep)

    if settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware, allow_origins=settings.cors_origin_list, allow_methods=["GET", "POST"], allow_headers=["Content-Type"]
        )

    @app.exception_handler(AdvisorError)
    async def advisor_error(_: Request, exc: AdvisorError):
        return JSONResponse({"error": {"code": exc.code, "message": exc.user_message}}, status_code=exc.status_code)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException):
        messages = {404: "Not found.", 405: "Method not allowed.", 413: "The request is too large."}
        return JSONResponse(
            {"error": {"code": f"http_{exc.status_code}", "message": messages.get(exc.status_code, "The request could not be handled.")}},
            status_code=exc.status_code,
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        # Report where and why, never echo the submitted values back.
        problems = [{"field": ".".join(str(p) for p in e["loc"] if p != "body"), "message": e["msg"]} for e in exc.errors()]
        return JSONResponse(
            {"error": {"code": "invalid_input", "message": "The request was not valid.", "problems": problems}}, status_code=422
        )

    @app.exception_handler(Exception)
    async def unexpected(_: Request, exc: Exception):
        log.error("unexpected error: %s", scrub_secrets(f"{type(exc).__name__}: {exc}"))
        return JSONResponse({"error": {"code": "internal_error", "message": AdvisorError.user_message}}, status_code=500)

    # ---------------------------------------------------------------- read-only
    @app.get("/api/health")
    async def health():
        return {"status": "ok", "version": VERSION, "model": settings.gemini_model, "gemini_configured": settings.gemini_configured}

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
    @app.post("/api/assess/{domain}", response_model=DomainAssessmentResult, dependencies=[limited(1)])
    async def assess(domain: Domain, req: DomainRequest):
        return await service.assess(domain, req)

    @app.post("/api/quantum", response_model=QuantumResult, dependencies=[limited(3)])
    async def quantum():
        return await service.quantum()

    @app.post("/api/quantum/ask", response_model=QuantumAnswerResult, dependencies=[limited(1)])
    async def quantum_ask(req: QuantumAskRequest):
        return await service.ask_quantum(req.question)

    @app.post("/api/report", response_model=ConsolidatedReport, dependencies=[limited(5)])
    async def report(req: ReportRequest):
        return await service.report(req)

    if STATIC_DIR.exists():
        app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app


app = create_app()
