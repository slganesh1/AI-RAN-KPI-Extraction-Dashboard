"""
AI-RAN KPI Extraction Dashboard — FastAPI Backend
"""

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from config import get_settings
from api import auth, kpi, alerts, rca, predict, chat, copilot, ingest, train, vendors, data_sources, admin, grafana
from api import ws as ws_router
from api.middleware import (
    ResponseWrapperMiddleware,
    RateLimitMiddleware,
    RequestLoggingMiddleware,
)

# ── Observability (must be first — before any other import that uses logging) ──
from observability.logging_config import setup_logging, get_logger
from observability.metrics import SERVICE_INFO

setup_logging()                           # structured JSON logs from startup
logger = get_logger(__name__)

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("startup_begin", service=settings.app_name)

    # ── Service info metric ────────────────────────────────────────────────
    SERVICE_INFO.info({
        "version":     "1.0.0",
        "environment": os.getenv("ENVIRONMENT", "development"),
    })

    # ── Database ───────────────────────────────────────────────────────────
    from db.postgres import init_db
    await init_db()
    logger.info("database_initialized")

    # ── ML scheduler ──────────────────────────────────────────────────────
    from ml.scheduler import start_scheduler
    start_scheduler()
    logger.info("ml_scheduler_started")

    # ── Data ingestion services ────────────────────────────────────────────
    from ingestion.folder_watcher import folder_watcher
    from ingestion.snmp_receiver import snmp_receiver
    await folder_watcher.start(interval_seconds=15)
    logger.info("folder_watcher_started")
    await snmp_receiver.start()
    logger.info("snmp_receiver_started")

    # ── Kafka pipeline ─────────────────────────────────────────────────────
    from ingestion.kafka_consumer import kafka_manager
    from ingestion.kafka_producer import kafka_producer
    try:
        await kafka_manager.start()
        logger.info("kafka_consumer_started")
        await kafka_producer.start(interval_seconds=30)
        logger.info("kafka_producer_started", interval_seconds=30)
    except Exception as exc:
        logger.warning("kafka_unavailable_at_startup", error=str(exc))

    # ── KPI Simulator (auto-start) ─────────────────────────────────────────
    from ingestion.kpi_simulator import kpi_simulator
    try:
        await kpi_simulator.start(interval_seconds=30)
        logger.info("kpi_simulator_auto_started", cells=len(kpi_simulator.status()["cell_list"]))
    except Exception as exc:
        logger.warning("kpi_simulator_auto_start_failed", error=str(exc))

    logger.info("startup_complete", service=settings.app_name)

    yield

    # ── Shutdown ───────────────────────────────────────────────────────────
    logger.info("shutdown_begin")
    from ml.scheduler import stop_scheduler
    await folder_watcher.stop()
    await snmp_receiver.stop()
    try:
        from ingestion.kafka_consumer import kafka_manager
        from ingestion.kafka_producer import kafka_producer
        from ingestion.kpi_simulator import kpi_simulator
        await kafka_manager.stop()
        await kafka_producer.stop()
        await kpi_simulator.stop()
    except Exception:
        pass
    stop_scheduler()
    logger.info("shutdown_complete")


app = FastAPI(
    title="AI-RAN KPI Dashboard API",
    description="Multi-vendor RAN KPI extraction, normalization, AI analysis and recommendations",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)

# ── Tracing (must be before middleware — adds its own middleware) ──────────────
from observability.tracing import setup_tracing
setup_tracing(
    app,
    service_name="ran-backend",
    service_version="1.0.0",
    otlp_endpoint=os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", ""),
)

# ── Prometheus instrumentator (must be before app starts) ─────────────────────
try:
    from prometheus_fastapi_instrumentator import Instrumentator
    Instrumentator(
        should_group_status_codes=True,
        should_ignore_untemplated=True,
        should_respect_env_var=False,
        excluded_handlers=["/health", "/metrics"],
    ).instrument(app).expose(app, endpoint="/metrics", include_in_schema=False)
    logger.info("prometheus_instrumentator_active")
except ImportError:
    logger.warning("prometheus-fastapi-instrumentator not installed; /metrics unavailable")

# ── Middleware (add order = outermost first) ───────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:3001"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(RequestLoggingMiddleware)   # structured access log + X-Request-ID
app.add_middleware(RateLimitMiddleware)        # rate-limit before wrapping
app.add_middleware(ResponseWrapperMiddleware)  # wrap envelope — must run BEFORE GZip
app.add_middleware(GZipMiddleware, minimum_size=1000)  # compress AFTER wrapping

# ── v1 Routers ─────────────────────────────────────────────────────────────────
app.include_router(auth.router,         prefix="/api/v1/auth",         tags=["v1 · Auth"])
app.include_router(kpi.router,          prefix="/api/v1/kpi",          tags=["v1 · KPI"])
app.include_router(alerts.router,       prefix="/api/v1/alerts",       tags=["v1 · Alerts"])
app.include_router(rca.router,          prefix="/api/v1/rca",          tags=["v1 · RCA"])
app.include_router(predict.router,      prefix="/api/v1/predict",      tags=["v1 · Prediction"])
app.include_router(chat.router,         prefix="/api/v1/chat",         tags=["v1 · Chat"])
app.include_router(copilot.router,      prefix="/api/v1/copilot",      tags=["v1 · Copilot"])
app.include_router(ingest.router,       prefix="/api/v1/ingest",       tags=["v1 · Ingestion"])
app.include_router(train.router,        prefix="/api/v1/train",        tags=["v1 · Training"])
app.include_router(vendors.router,      prefix="/api/v1/vendors",      tags=["v1 · Vendors"])
app.include_router(data_sources.router, prefix="/api/v1/data-sources", tags=["v1 · DataSources"])
app.include_router(admin.router,        prefix="/api/v1/admin",        tags=["v1 · Admin"])
app.include_router(grafana.router,      prefix="/api/v1/grafana",      tags=["v1 · Grafana"])
app.include_router(ws_router.router,    prefix="/api/ws",              tags=["WebSocket"])

# ── Legacy aliases (deprecated, remove after client migration) ─────────────────
app.include_router(auth.router,         prefix="/api/auth",         tags=["legacy"])
app.include_router(kpi.router,          prefix="/api/kpi",          tags=["legacy"])
app.include_router(alerts.router,       prefix="/api/alerts",       tags=["legacy"])
app.include_router(rca.router,          prefix="/api/rca",          tags=["legacy"])
app.include_router(predict.router,      prefix="/api/predict",      tags=["legacy"])
app.include_router(chat.router,         prefix="/api/chat",         tags=["legacy"])
app.include_router(copilot.router,      prefix="/api/copilot",      tags=["legacy"])
app.include_router(ingest.router,       prefix="/api/ingest",       tags=["legacy"])
app.include_router(train.router,        prefix="/api/train",        tags=["legacy"])
app.include_router(vendors.router,      prefix="/api/vendors",      tags=["legacy"])
app.include_router(data_sources.router, prefix="/api/data-sources", tags=["legacy"])


@app.get("/health", include_in_schema=False)
async def health():
    from db.redis_client import redis_cache
    from ingestion.kafka_consumer import kafka_manager
    from ingestion.kafka_producer import kafka_producer
    from events import event_bus

    redis_ok = await redis_cache.ping()
    return {
        "status": "ok",
        "service": settings.app_name,
        "storage": {
            "influxdb":   "configured",
            "postgresql": "configured",
            "redis":      "ok" if redis_ok else "unreachable",
            "minio":      "enabled" if settings.minio_enabled else "disabled",
        },
        "streaming": {
            "kafka_consumer":  kafka_manager.status(),
            "kafka_producer":  kafka_producer.status(),
            "ws_subscribers":  event_bus.subscriber_count,
        },
        "agents": ["rca_agent", "chat_agent", "prediction_agent", "orchestrator"],
        "observability": {
            "metrics":  "/metrics",
            "tracing":  os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "disabled"),
            "log_fmt":  "json" if os.getenv("LOG_JSON", "true") == "true" else "console",
        },
    }
