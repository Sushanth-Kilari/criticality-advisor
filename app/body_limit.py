"""Bounded request-body protection that works on every route, whether or not the route reads its body.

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

Memory is bounded: at most `max_bytes` plus one server-delivered chunk is held. For this small-JSON API buffering
the whole body before dispatch is cheap and is what makes the limit independent of the route.
"""

from __future__ import annotations

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class BodyLimitMiddleware:
    """Pure-ASGI middleware that answers 413 to any request body above `max_bytes` before a route runs, counting the real bytes received
    (not only Content-Length), and replays an accepted body to the application unchanged.
    """

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        declared = Headers(scope=scope).get("content-length", "")
        if declared.isdigit() and int(declared) > self.max_bytes:
            await self._reject(scope, receive, send)
            return

        chunks: list[bytes] = []
        total = 0
        more_body = True
        while more_body:
            message = await receive()
            if message["type"] == "http.disconnect":
                return  # the client left before the body was complete: nothing to run and nobody to answer
            if message["type"] != "http.request":
                continue
            body = message.get("body", b"")
            total += len(body)
            if total > self.max_bytes:  # real bytes, regardless of any Content-Length header
                await self._reject(scope, receive, send)
                return
            if body:
                chunks.append(body)
            more_body = message.get("more_body", False)

        data = b"".join(chunks)
        replayed = False

        async def replay() -> Message:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": data, "more_body": False}
            return await receive()  # afterwards the real channel, so the app still learns about a disconnect

        await self.app(scope, replay, send)

    @staticmethod
    async def _reject(scope: Scope, receive: Receive, send: Send) -> None:
        body = {"error": {"code": "http_413", "message": "The request is too large."}}
        await JSONResponse(body, status_code=413, headers={"Connection": "close"})(scope, receive, send)
