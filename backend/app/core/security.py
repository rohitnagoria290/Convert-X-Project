"""Tokens, rate limiting and request-level protections."""

from __future__ import annotations

import re
import secrets
import time
from collections import deque
from threading import Lock

from fastapi import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.exceptions import RateLimited, error_response

TOKEN_BYTES = 32
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")  # token_urlsafe(32) is always 43 chars


def new_token() -> str:
    """Unguessable 256-bit identifier used as the public download reference."""
    return secrets.token_urlsafe(TOKEN_BYTES)


def is_well_formed_token(value: str) -> bool:
    return bool(_TOKEN_RE.match(value))


class RateLimiter:
    """Sliding-window limiter keyed by client. In-memory, so per process.

    Behind a reverse proxy, run uvicorn with --proxy-headers and
    --forwarded-allow-ips so request.client reflects the real client address.
    """

    def __init__(self, limit: int, window_seconds: float = 60.0, clock=time.monotonic) -> None:
        self.limit = limit
        self.window = window_seconds
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._lock = Lock()
        self._calls = 0

    def check(self, key: str) -> None:
        now = self._clock()
        cutoff = now - self.window
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if len(hits) >= self.limit:
                raise RateLimited("Too many requests. Please wait a moment and try again.")
            hits.append(now)
            self._calls += 1
            if self._calls % 500 == 0:  # drop idle keys so memory stays bounded
                for k in [k for k, v in self._hits.items() if not v or v[-1] <= cutoff]:
                    del self._hits[k]


def client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


async def rate_limit(request: Request) -> None:
    """FastAPI dependency applied to conversion and inspection routes."""
    request.app.state.rate_limiter.check(client_key(request))


class BodySizeLimitMiddleware:
    """Reject request bodies larger than `max_bytes` before they are fully received.

    Checks Content-Length up front and also counts streamed bytes, so chunked
    uploads that lie about (or omit) their length are still cut off.
    """

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in {"POST", "PUT", "PATCH"}:
            await self.app(scope, receive, send)
            return

        too_large = error_response(
            413, "file_too_large",
            f"The upload is too large. The request limit is {self.max_bytes // (1024 * 1024)} MB.",
        )
        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None:
            try:
                if int(declared) > self.max_bytes:
                    await too_large(scope, receive, send)
                    return
            except ValueError:
                pass

        received = 0
        response_started = False

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise _BodyTooLarge
            return message

        async def tracking_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _BodyTooLarge:
            if not response_started:
                await too_large(scope, receive, send)


class _BodyTooLarge(BaseException):
    """Deliberately not an Exception: FastAPI turns body-parsing Exceptions into a generic 400,
    and this must instead reach BodySizeLimitMiddleware to become a 413."""


class SecurityHeadersMiddleware:
    """Adds conservative headers to every API response."""

    HEADERS = [
        (b"x-content-type-options", b"nosniff"),
        (b"referrer-policy", b"no-referrer"),
        (b"cache-control", b"no-store"),
    ]

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                existing = {name.lower() for name, _ in message.get("headers", [])}
                headers = list(message.get("headers", []))
                headers += [(n, v) for n, v in self.HEADERS if n not in existing]
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_with_headers)
