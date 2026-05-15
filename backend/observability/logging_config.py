"""
Structured logging via structlog.

Every log record is emitted as a JSON line in production (or coloured
console output in development) and automatically includes:
  - timestamp (ISO-8601)
  - log level
  - logger name
  - trace_id / span_id from the active OTel span (when tracing is active)
  - any context variables bound via `bind_request_context()`

Usage:

    # Module-level logger (drop-in for logging.getLogger):
    from observability.logging_config import get_logger
    logger = get_logger(__name__)
    logger.info("cell ingested", cell_id=cell_id, vendor=vendor, kpis=3)

    # Per-request context (called once in middleware):
    from observability.logging_config import bind_request_context, clear_request_context
    bind_request_context(request_id="abc", method="GET", path="/api/v1/kpi/list")
"""

from __future__ import annotations

import logging
import os
import sys
from typing import Any

try:
    import structlog  # type: ignore
except ImportError:  # pragma: no cover - fallback for stripped test envs
    structlog = None

try:
    from observability.tracing import current_trace_context
except Exception:  # pragma: no cover - tracing deps may be absent in tests
    def current_trace_context() -> dict:
        return {}


# ── OTel trace context processor ─────────────────────────────────────────────

def _add_trace_context(
    logger: Any, method_name: str, event_dict: dict
) -> dict:
    """Inject active OTel trace_id / span_id into every log record."""
    event_dict.update(current_trace_context())
    return event_dict


# ── Public API ────────────────────────────────────────────────────────────────

def setup_logging(
    level: str | None = None,
    json_logs: bool | None = None,
) -> None:
    """
    Configure structlog globally.  Call once at application startup.

    level     — "DEBUG" | "INFO" | "WARNING" | "ERROR"  (env: LOG_LEVEL)
    json_logs — True → JSON lines (prod), False → coloured console (dev)
                (env: LOG_JSON, default True)
    """
    log_level_name = (level or os.getenv("LOG_LEVEL", "INFO")).upper()
    log_level = getattr(logging, log_level_name, logging.INFO)

    use_json = json_logs if json_logs is not None else (
        os.getenv("LOG_JSON", "true").lower() == "true"
    )

    if structlog is None:
        logging.basicConfig(
            format="%(asctime)s %(levelname)s %(name)s %(message)s",
            stream=sys.stdout,
            level=log_level,
            force=True,
        )
        for noisy in ("urllib3", "httpx", "kafka", "confluent_kafka", "asyncio"):
            logging.getLogger(noisy).setLevel(logging.WARNING)
        return

    shared_processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        # add_logger_name requires stdlib loggers; we use PrintLoggerFactory
        # so we add the name manually via get_logger(name) calls.
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        _add_trace_context,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.ExceptionRenderer(),
    ]

    if use_json:
        final_renderer: Any = structlog.processors.JSONRenderer()
    else:
        final_renderer = structlog.dev.ConsoleRenderer(colors=True)

    structlog.configure(
        processors=shared_processors + [final_renderer],
        wrapper_class=structlog.make_filtering_bound_logger(log_level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(file=sys.stdout),
        cache_logger_on_first_use=True,
    )

    # Bridge stdlib `logging` → structlog so third-party libraries
    # (uvicorn, kafka, sqlalchemy, etc.) also emit structured records.
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=log_level,
        force=True,
    )
    # Replace all stdlib root handlers with structlog's foreign-pre-chain handler
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(_StdlibToStructlogFormatter(shared_processors))
    logging.root.handlers = [handler]
    logging.root.setLevel(log_level)

    # Quiet noisy libraries
    for noisy in ("urllib3", "httpx", "kafka", "confluent_kafka", "asyncio"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


class _FallbackLogger:
    def __init__(self, logger: logging.Logger):
        self._logger = logger

    def _emit(self, level: int, event: str, **kw: Any) -> None:
        if kw:
            self._logger.log(level, "%s %s", event, kw)
        else:
            self._logger.log(level, "%s", event)

    def debug(self, event: str, **kw: Any) -> None:
        self._emit(logging.DEBUG, event, **kw)

    def info(self, event: str, **kw: Any) -> None:
        self._emit(logging.INFO, event, **kw)

    def warning(self, event: str, **kw: Any) -> None:
        self._emit(logging.WARNING, event, **kw)

    def error(self, event: str, **kw: Any) -> None:
        self._emit(logging.ERROR, event, **kw)


def get_logger(name: str = ""):
    """Return a named logger compatible with both structlog and stdlib fallbacks."""
    if structlog is None:
        return _FallbackLogger(logging.getLogger(name))
    return structlog.get_logger(name)


def bind_request_context(**kw: Any) -> None:
    """Bind key-value pairs to the current async context (cleared per request)."""
    if structlog is None:
        return
    structlog.contextvars.bind_contextvars(**kw)


def clear_request_context() -> None:
    """Clear per-request context variables."""
    if structlog is None:
        return
    structlog.contextvars.clear_contextvars()


# ── Internal: stdlib → structlog formatter ────────────────────────────────────

class _StdlibToStructlogFormatter(logging.Formatter):
    """
    Formats stdlib LogRecord objects through the structlog processor chain
    so that third-party log output also gets timestamps, trace IDs, etc.
    """

    def __init__(self, processors: list) -> None:
        super().__init__()
        self._processors = processors + [structlog.processors.JSONRenderer()] if structlog else processors

    def format(self, record: logging.LogRecord) -> str:
        event_dict = {
            "event":   record.getMessage(),
            "level":   record.levelname.lower(),
            "_logger": record.name,
        }
        if record.exc_info:
            event_dict["exc_info"] = record.exc_info
        try:
            for proc in self._processors:
                event_dict = proc(None, record.levelname.lower(), event_dict)  # type: ignore[assignment]
            return event_dict if isinstance(event_dict, str) else str(event_dict)
        except Exception:
            return record.getMessage()
