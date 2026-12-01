"""Request correlation, per-request timing and HTTP metrics.

A pure-ASGI middleware (same style as the security-headers and body-limit layers, so request streaming is untouched):
  * gives every request an id (a valid inbound `X-Request-ID` is kept, anything else is replaced) and returns it as `X-Request-ID`;
  * times the request and returns `Server-Timing: app;dur=<ms>`;
  * counts requests and status classes and records the duration;
  * puts the id in a context variable that the logging filter and the error handlers read, so one request can be followed
    through the logs and quoted by a user.
Nothing from the request body, query string or headers other than the validated id is logged or recorded.
"""

from __future__ import annotations

import contextvars
import logging
import re
import time
import uuid

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.metrics import Metrics
from app.metrics import metrics as default_metrics

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")
_VALID_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
log = logging.getLogger("advisor.http")


def new_request_id(inbound: str | None) -> str:
    """Return the inbound request id if it is a valid one, otherwise a new random id."""
    return inbound if inbound and _VALID_ID.fullmatch(inbound) else uuid.uuid4().hex


class RequestIdFilter(logging.Filter):
    """Adds `request_id` to every log record so the log format can show it."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


class AccessLogQueryFilter(logging.Filter):
    """Uvicorn's access log prints every URL including its query string, so a secret a client puts in a URL would be logged. This removes the
    query string from those records (the application never takes secrets in a URL; this protects against a client that does)."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str) and "?" in args[2]:
            record.args = (*args[:2], args[2].split("?", 1)[0] + "?[query string removed]", *args[3:])
        return True


def protect_uvicorn_access_log() -> None:
    """Install a filter on uvicorn's access logger that removes the query string from logged request lines, so a client-supplied secret
    in a URL never reaches the log.
    """
    logger = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, AccessLogQueryFilter) for f in logger.filters):
        logger.addFilter(AccessLogQueryFilter())


def _safe_path(path: str) -> str:
    """The route only: printable ASCII, bounded. A 404 path is attacker-controlled, so it is never logged verbatim."""
    cleaned = "".join(ch if 32 < ord(ch) < 127 else "?" for ch in path)
    return cleaned[:80]


class ObservabilityMiddleware:
    """Pure-ASGI middleware: gives each request an id (`X-Request-ID`), times it (`Server-Timing`), counts requests and status classes in
    the metrics, and puts the id in a context variable for logs and error bodies. Nothing from the body, query string or other headers
    is recorded.
    """

    def __init__(self, app: ASGIApp, metrics: Metrics | None = None) -> None:
        self.app = app
        self.metrics = metrics or default_metrics

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        rid = new_request_id(Headers(scope=scope).get("x-request-id"))
        token = request_id_var.set(rid)
        started = time.perf_counter()
        status = {"code": 500}  # if the app dies before responding, the outer layer answers 500

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = rid
                headers["Server-Timing"] = f"app;dur={(time.perf_counter() - started) * 1000:.1f}"
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            elapsed = time.perf_counter() - started
            code = status["code"]
            self.metrics.inc("http_requests_total")
            self.metrics.inc(f"http_status_{code // 100}xx" if 200 <= code < 600 else "http_status_5xx")
            self.metrics.observe("http_request_seconds", elapsed)
            if scope.get("path", "").startswith("/api"):
                log.info("%s %s -> %d in %.0f ms", scope.get("method", "?"), _safe_path(scope.get("path", "")), code, elapsed * 1000)
            request_id_var.reset(token)
