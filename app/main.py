"""HTTP API and static frontend. The API key never leaves the server: the browser only talks to /api."""

from __future__ import annotations

import logging
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Callable

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app import policy
from app.config import Settings, get_settings
from app.errors import AdvisorError, RateLimitedError
from app.llm import GeminiGateway, ModelGateway
from app.safety import SecretScrubFilter, scrub_secrets
from app.scenarios import SCENARIOS, scenarios_for
from app.schemas import (
    ActionDecision, ActionRequest, ConsolidatedReport, Domain, DomainAssessmentResult, DomainRequest,
    PolicyDecision, QuantumAnswerResult, QuantumAskRequest, QuantumResult, ReportRequest,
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
    app = FastAPI(title="Criticality-Aware AI Automation Advisor", version=VERSION, docs_url=None, redoc_url=None, openapi_url=None)

    def limited(cost: int):
        def dep(request: Request) -> None:
            limiter.check(request.client.host if request.client else "unknown", cost)
        return Depends(dep)

    if settings.cors_origin_list:
        app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list, allow_methods=["GET", "POST"],
                           allow_headers=["Content-Type"])

    @app.middleware("http")
    async def guards(request: Request, call_next):
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > MAX_BODY_BYTES:
            return JSONResponse({"error": {"code": "payload_too_large", "message": "The request is too large."}}, status_code=413)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if request.url.path.startswith("/api"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(AdvisorError)
    async def advisor_error(_: Request, exc: AdvisorError):
        return JSONResponse({"error": {"code": exc.code, "message": exc.user_message}}, status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        # Report where and why, never echo the submitted values back.
        problems = [{"field": ".".join(str(p) for p in e["loc"] if p != "body"), "message": e["msg"]} for e in exc.errors()]
        return JSONResponse({"error": {"code": "invalid_input", "message": "The request was not valid.", "problems": problems}},
                            status_code=422)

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
            return {"id": s.id, "title": s.title, "description": s.description, "clinical_tier": s.tier.value,
                    "factors": s.factors.model_dump(),
                    "policy": {"criticality": p.criticality.value, "consequence_score": p.consequence_score,
                               "max_automation_level": p.max_automation_level.value,
                               "proposed_automation_level": p.proposed_automation_level.value,
                               "human_approval_required": p.human_approval_required}}
        return {d.value: [row(s) for s in scenarios_for(d)] for d in Domain} | {
            "limits": {"max_input_chars": settings.max_input_chars}}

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
