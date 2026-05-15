"""
Standard API response envelope.

Every endpoint in /api/v1/ returns:
{
  "status":      "success" | "error",
  "data":        <payload> | null,
  "error":       null | {"code": 422, "message": "...", "details": []},
  "meta":        {"api_version": "v1", "request_id": "...", ...},
  "timestamp":   "2026-04-20T10:00:00.000Z"
}

Usage in endpoint:
    return ok({"cells": cells, "total": 42})
    return ok(page_result(items, params))
    raise ApiError(404, "Cell not found")
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import HTTPException
from fastapi.responses import JSONResponse

API_VERSION = "v1"


# ── Helpers ────────────────────────────────────────────────────────────────────

def _envelope(
    status: str,
    data: Any = None,
    error: Optional[dict] = None,
    meta: Optional[dict] = None,
) -> dict:
    return {
        "status":    status,
        "data":      data,
        "error":     error,
        "meta":      {"api_version": API_VERSION, **(meta or {})},
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def ok(data: Any = None, meta: Optional[dict] = None) -> JSONResponse:
    """Return a 200 success envelope."""
    return JSONResponse(content=_envelope("success", data=data, meta=meta))


def created(data: Any = None) -> JSONResponse:
    """Return a 201 created envelope."""
    return JSONResponse(status_code=201, content=_envelope("success", data=data))


def error_response(
    status_code: int,
    message: str,
    details: Optional[list] = None,
) -> JSONResponse:
    """Return an error envelope."""
    return JSONResponse(
        status_code=status_code,
        content=_envelope(
            "error",
            error={"code": status_code, "message": message, "details": details or []},
        ),
    )


class ApiError(HTTPException):
    """Raise from any endpoint to produce a standardised error response."""

    def __init__(self, status_code: int, message: str, details: Optional[list] = None):
        super().__init__(status_code=status_code, detail={"message": message, "details": details or []})
