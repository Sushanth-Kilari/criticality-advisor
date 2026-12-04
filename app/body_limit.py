"""Bounded request-body protection (size and time) that works on every route, whether or not the route reads its body.

Why this exists: FastAPI's `max_body_size` counts bytes a handler actually reads, and a header check only sees
`Content-Length`. `POST /api/quantum` never reads a body, so an oversized chunked request with no (or an understated)
`Content-Length` used to reach the handler, which then spent Gemini calls before anything could object.

How it works: before the downstream application is called, this middleware reads the request stream itself.
  * A declared `Content-Length` above the limit is rejected immediately, without reading anything.
  * Otherwise it reads `http.request` messages, counting the REAL bytes. The moment the total exceeds the limit it
    stops, answers 413 and never dispatches: no route runs, so no model call can happen.
  * Accepted bytes are replayed to the downstream app as a single `http.request` message, so FastAPI parses the body
    exactly as if it had read it itself. After the replay, `receive` passes through to the real channel so the app still
    sees `http.disconnect`.
  * If the client disconnects before the body is complete, nothing is dispatched.
  * The WHOLE body must arrive within `body_timeout` seconds, or the answer is 408 and nothing is dispatched. It is one deadline for the
    complete body, not a gap between chunks, so a client that trickles one byte at a time cannot keep extending it.

What this does not cover: a client that stalls while sending the request HEADERS never reaches the application, so only the server or a
reverse proxy can end that connection (see docs/DEPLOYMENT.md).

Memory is bounded: at most `max_bytes` plus one server-delivered chunk is held. For this small-JSON API buffering
the whole body before dispatch is cheap and is what makes the limit independent of the route.
"""

from __future__ import annotations

import asyncio
import logging

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

log = logging.getLogger("advisor.http")


class _Disconnected(Exception):
    """The client left before the body was complete."""


class _TooLarge(Exception):
    """The real bytes received passed the limit."""


class BodyLimitMiddleware:
    """Pure-ASGI middleware that answers 413 to any request body above `max_bytes`, and 408 to one that does not arrive completely within
    `body_timeout` seconds, before a route runs. It counts the real bytes received (not only Content-Length) and replays an accepted
    body to the application unchanged.
    """

    def __init__(self, app: ASGIApp, max_bytes: int, body_timeout: float = 15.0) -> None:
        self.app = app
        self.max_bytes = max_bytes
        self.body_timeout = body_timeout

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        declared = Headers(scope=scope).get("content-length", "")
        if declared.isdigit() and int(declared) > self.max_bytes:
            await self._reject(scope, receive, send)
            return

        try:
            async with asyncio.timeout(self.body_timeout):  # one deadline for the whole body; it covers reading only, never the response
                data = await self._read_body(receive)
        except TimeoutError:
            log.warning("request body not received within %.1f s; answered 408 without running a route", self.body_timeout)
            await self._reject(scope, receive, send, 408, "http_408", "The request body took too long to arrive.")
            return
        except _Disconnected:
            return  # nothing to run and nobody to answer
        except _TooLarge:
            await self._reject(scope, receive, send)
            return

        replayed = False

        async def replay() -> Message:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": data, "more_body": False}
            return await receive()  # afterwards the real channel, so the app still learns about a disconnect

        await self.app(scope, replay, send)

    async def _read_body(self, receive: Receive) -> bytes:
        chunks: list[bytes] = []
        total = 0
        more_body = True
        while more_body:
            message = await receive()
            if message["type"] == "http.disconnect":
                raise _Disconnected
            if message["type"] != "http.request":
                continue
            body = message.get("body", b"")
            total += len(body)
            if total > self.max_bytes:  # real bytes, regardless of any Content-Length header
                raise _TooLarge
            if body:
                chunks.append(body)
            more_body = message.get("more_body", False)
        return b"".join(chunks)

    @staticmethod
    async def _reject(
        scope: Scope, receive: Receive, send: Send, status: int = 413, code: str = "http_413", message: str = "The request is too large."
    ) -> None:
        body = {"error": {"code": code, "message": message}}
        await JSONResponse(body, status_code=status, headers={"Connection": "close"})(scope, receive, send)
