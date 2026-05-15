"""
API Middleware — three layers applied globally (outermost → innermost):

1. RequestLoggingMiddleware
   Generates a request_id UUID, binds it + path/method to structlog's
   async context, times the request, logs a structured access-log line,
   and adds X-Request-ID to every response.

2. RateLimitMiddleware
   Sliding-window rate limiter keyed by client IP.
   Limits:
     /api/v1/rca/analyze      →  5  req / min  (LLM-heavy)
     /api/v1/train/trigger    →  5  req / min
     /api/v1/chat/message     →  30 req / min
     /api/v1/chat/stream      →  10 req / min
     everything else          → 120 req / min

3. ResponseWrapperMiddleware
   Intercepts all JSON responses from /api/v1/* and wraps them in the
   standard envelope. Passes through WebSocket, docs, health, and
   non-JSON responses unchanged.
"""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from datetime import datetime, timezone
from time import time
from typing import Callable
from uuid import uuid4

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from observability.logging_config import get_logger, bind_request_context, clear_request_context
from observability.metrics import RATE_LIMIT_HITS

logger = get_logger(__name__)
_std_logger = logging.getLogger(__name__)   # fallback for middleware boot-time logs

API_VERSION = "v1"

# ── Paths that bypass the response wrapper ─────────────────────────────────────
_SKIP_WRAP = frozenset({
    "/docs", "/redoc", "/openapi.json",
    "/health", "/metrics", "/",
})
_SKIP_WRAP_PREFIXES = ("/api/ws",)    # WebSocket — never touch


# ── Rate limit tiers (requests per minute per IP) ─────────────────────────────
_RATE_TIERS: list[tuple[str, int]] = [
    ("/api/v1/rca/analyze",   5),
    ("/api/v1/train/trigger", 5),
    ("/api/v1/chat/message",  30),
    ("/api/v1/chat/stream",   10),
]
_DEFAULT_RPM = 120


def _envelope(status: str, data=None, error=None) -> dict:
    return {
        "status":    status,
        "data":      data,
        "error":     error,
        "meta":      {"api_version": API_VERSION},
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


# ── 1. Request logging ─────────────────────────────────────────────────────────

class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """
    Per-request structured logging + X-Request-ID propagation.
    Skips /health and /metrics to avoid log spam.
    """

    _SKIP = frozenset({"/health", "/metrics", "/", "/docs", "/redoc", "/openapi.json"})

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        path = request.url.path

        if path in self._SKIP or path.startswith("/api/ws"):
            return await call_next(request)

        request_id = str(uuid4())
        start = time()

        # Bind context for this request; structlog contextvars are async-local
        clear_request_context()
        bind_request_context(
            request_id=request_id,
            method=request.method,
            path=path,
            client_ip=_client_ip(request),
        )

        response = await call_next(request)

        duration_ms = round((time() - start) * 1000, 2)
        status = response.status_code

        log_fn = logger.warning if status >= 500 else logger.info
        log_fn(
            "http_request",
            status=status,
            duration_ms=duration_ms,
            user_agent=request.headers.get("user-agent", ""),
        )

        response.headers["X-Request-ID"] = request_id
        return response


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


# ── 2. Rate limiter ────────────────────────────────────────────────────────────

class RateLimitMiddleware(BaseHTTPMiddleware):
    """Sliding-window in-memory rate limiter. Key: (client_ip, path_tier)."""

    def __init__(self, app, default_rpm: int = _DEFAULT_RPM):
        super().__init__(app)
        self._default_rpm = default_rpm
        self._windows: dict[str, list[float]] = defaultdict(list)

    def _get_limit(self, path: str) -> int:
        for prefix, rpm in _RATE_TIERS:
            if path.startswith(prefix):
                return rpm
        return self._default_rpm

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        path = request.url.path

        if not (path.startswith("/api/v1/") or path.startswith("/api/auth")):
            return await call_next(request)

        ip    = _client_ip(request)
        limit = self._get_limit(path)
        key   = f"{ip}:{path}"
        now   = time()
        cutoff = now - 60.0

        window = self._windows[key]
        while window and window[0] < cutoff:
            window.pop(0)

        if len(window) >= limit:
            retry_after = max(1, int(60 - (now - window[0])))
            RATE_LIMIT_HITS.labels(path=path).inc()
            logger.warning(
                "rate_limit_exceeded",
                ip=ip, path=path, limit=limit, retry_after=retry_after,
            )
            return JSONResponse(
                status_code=429,
                headers={"Retry-After": str(retry_after)},
                content=_envelope(
                    "error",
                    error={
                        "code": 429,
                        "message": f"Rate limit exceeded ({limit} req/min). Retry after {retry_after}s.",
                        "details": [{"retry_after_seconds": retry_after}],
                    },
                ),
            )

        window.append(now)
        response = await call_next(request)

        remaining = limit - len(window)
        response.headers["X-RateLimit-Limit"]     = str(limit)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        response.headers["X-RateLimit-Reset"]     = str(int(now + 60))
        return response


# ── 3. Response wrapper ────────────────────────────────────────────────────────

class ResponseWrapperMiddleware(BaseHTTPMiddleware):
    """Wraps all JSON responses from /api/v1/* in the standard envelope."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        path = request.url.path

        if path in _SKIP_WRAP or any(path.startswith(p) for p in _SKIP_WRAP_PREFIXES):
            return await call_next(request)

        if not (path.startswith("/api/v1/") or path.startswith("/api/auth")):
            return await call_next(request)

        response = await call_next(request)

        content_type = response.headers.get("content-type", "")
        if not content_type.startswith("application/json"):
            return response

        body_chunks: list[bytes] = []
        async for chunk in response.body_iterator:
            body_chunks.append(chunk)
        body = b"".join(body_chunks)

        try:
            data = json.loads(body)
        except Exception:
            return Response(
                content=body, status_code=response.status_code,
                media_type=content_type,
            )

        status_code = response.status_code

        if status_code >= 400:
            if isinstance(data, dict) and "detail" in data:
                detail = data["detail"]
                if isinstance(detail, dict):
                    message = detail.get("message", str(detail))
                    details = detail.get("details", [])
                else:
                    message = str(detail)
                    details = []
            else:
                message = str(data)
                details = []
            wrapped = _envelope(
                "error",
                error={"code": status_code, "message": message, "details": details},
            )
        else:
            wrapped = _envelope("success", data=data)

        return JSONResponse(content=wrapped, status_code=status_code)
