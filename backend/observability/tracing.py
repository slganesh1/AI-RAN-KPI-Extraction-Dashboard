"""
OpenTelemetry tracing setup.

Exports spans via OTLP/HTTP to Jaeger (or any OTLP-compatible collector).
Auto-instruments: FastAPI, AsyncPG, Redis, HTTPX (outbound LLM calls).

Usage:
    from observability.tracing import setup_tracing, get_tracer

    # In lifespan / startup:
    setup_tracing(app, service_name="ran-backend", otlp_endpoint="http://jaeger:4318")

    # In any module:
    tracer = get_tracer(__name__)
    with tracer.start_as_current_span("my-operation") as span:
        span.set_attribute("cell_id", cell_id)
        ...
"""

from __future__ import annotations

import logging
import os
from typing import Optional

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource, SERVICE_NAME, SERVICE_VERSION
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter

logger = logging.getLogger(__name__)

_tracer_provider: Optional[TracerProvider] = None


def setup_tracing(
    app,
    service_name: str = "ran-backend",
    service_version: str = "1.0.0",
    otlp_endpoint: Optional[str] = None,
) -> None:
    """
    Initialise the global TracerProvider and instrument FastAPI + libraries.
    Safe to call multiple times — second call is a no-op.
    """
    global _tracer_provider
    if _tracer_provider is not None:
        return

    resource = Resource.create({
        SERVICE_NAME:    service_name,
        SERVICE_VERSION: service_version,
        "deployment.environment": os.getenv("ENVIRONMENT", "development"),
    })

    provider = TracerProvider(resource=resource)

    # Exporter selection
    endpoint = otlp_endpoint or os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "")
    if endpoint:
        try:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
            exporter = OTLPSpanExporter(
                endpoint=f"{endpoint.rstrip('/')}/v1/traces",
            )
            provider.add_span_processor(BatchSpanProcessor(exporter))
            logger.info("OTel → OTLP exporter configured: %s", endpoint)
        except ImportError:
            logger.warning("opentelemetry-exporter-otlp-proto-http not installed; falling back to console.")
            provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
    else:
        # Dev fallback — print spans to stdout only in debug mode
        if os.getenv("OTEL_CONSOLE_EXPORT", "false").lower() == "true":
            provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
        logger.info("OTel → no OTLP endpoint configured (set OTEL_EXPORTER_OTLP_ENDPOINT).")

    trace.set_tracer_provider(provider)
    _tracer_provider = provider

    # ── Auto-instrumentation ───────────────────────────────────────────────
    _auto_instrument(app)


def _auto_instrument(app) -> None:
    """Best-effort auto-instrumentation; logs warnings for missing packages."""
    try:
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        # instrument_app must be called before the app starts (cannot add middleware
        # after startup). Use the uninstrumented class-level instrument() instead
        # when called from lifespan, falling back gracefully.
        instrumentor = FastAPIInstrumentor()
        if not instrumentor.is_instrumented_by_opentelemetry:
            instrumentor.instrument()  # instruments all FastAPI apps globally
        logger.info("OTel FastAPI instrumentation active.")
    except Exception:
        logger.warning("OTel FastAPI instrumentation skipped (called after startup).")

    try:
        from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
        HTTPXClientInstrumentor().instrument()
        logger.info("OTel HTTPX instrumentation active (LLM outbound calls).")
    except ImportError:
        logger.warning("opentelemetry-instrumentation-httpx not installed; skipping.")

    try:
        from opentelemetry.instrumentation.asyncpg import AsyncPGInstrumentor
        AsyncPGInstrumentor().instrument()
        logger.info("OTel AsyncPG instrumentation active.")
    except ImportError:
        logger.warning("opentelemetry-instrumentation-asyncpg not installed; skipping.")

    try:
        from opentelemetry.instrumentation.redis import RedisInstrumentor
        RedisInstrumentor().instrument()
        logger.info("OTel Redis instrumentation active.")
    except ImportError:
        logger.warning("opentelemetry-instrumentation-redis not installed; skipping.")


def get_tracer(name: str = "ran-backend") -> trace.Tracer:
    """Return a named tracer. Can be called before setup_tracing — returns noop tracer."""
    return trace.get_tracer(name)


def current_trace_context() -> dict:
    """Return trace_id and span_id from the active span for log correlation."""
    span = trace.get_current_span()
    ctx = span.get_span_context()
    if ctx.is_valid:
        return {
            "trace_id": format(ctx.trace_id, "032x"),
            "span_id":  format(ctx.span_id, "016x"),
        }
    return {}
