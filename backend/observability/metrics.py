"""
Prometheus metrics registry for AI-RAN KPI Dashboard.

All metrics are prefixed with `ran_` to avoid collision.
Import and call these from anywhere in the codebase; they are
module-level singletons registered with the default Prometheus registry.
"""

from prometheus_client import Counter, Histogram, Gauge, Info

# ── HTTP (augmented by prometheus-fastapi-instrumentator) ──────────────────
# Instrumentator auto-creates http_request_duration_seconds and
# http_requests_total. These custom metrics cover business-level events.

# ── KPI Ingestion ──────────────────────────────────────────────────────────
KPI_INGEST_TOTAL = Counter(
    "ran_kpi_ingest_total",
    "Total KPI records successfully ingested into InfluxDB",
    ["vendor"],
)
KPI_INGEST_ERRORS = Counter(
    "ran_kpi_ingest_errors_total",
    "KPI ingest failures",
    ["vendor", "error_type"],
)
KPI_INGEST_DURATION = Histogram(
    "ran_kpi_ingest_duration_seconds",
    "End-to-end latency for a single KPI record (parse → InfluxDB write)",
    ["vendor"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5),
)

# ── Kafka ──────────────────────────────────────────────────────────────────
KAFKA_MESSAGES_TOTAL = Counter(
    "ran_kafka_messages_total",
    "Kafka messages consumed",
    ["topic", "status"],   # status: processed | error | skipped
)
KAFKA_LAG = Gauge(
    "ran_kafka_consumer_lag",
    "Estimated Kafka consumer lag (messages behind)",
    ["topic"],
)

# ── Alerts ─────────────────────────────────────────────────────────────────
ALERTS_TRIGGERED_TOTAL = Counter(
    "ran_alerts_triggered_total",
    "Alerts fired by the correlation / hybrid engine",
    ["severity", "vendor", "source"],   # source: rule | ml | graph
)
ALERT_ENGINE_DURATION = Histogram(
    "ran_alert_engine_duration_seconds",
    "Time to evaluate the full hybrid rule+ML+graph engine for one snapshot",
    buckets=(0.001, 0.005, 0.01, 0.05, 0.1, 0.5, 1.0),
)

# ── ML Inference ───────────────────────────────────────────────────────────
ML_INFERENCE_DURATION = Histogram(
    "ran_ml_inference_duration_seconds",
    "ML model inference latency",
    ["model_type"],   # isolation_forest | xgboost | prophet
    buckets=(0.001, 0.005, 0.01, 0.05, 0.1, 0.5, 1.0, 5.0),
)
ML_ANOMALY_SCORE = Histogram(
    "ran_ml_anomaly_score_distribution",
    "Distribution of anomaly scores (0–1) produced by IsolationForest",
    ["vendor"],
    buckets=(0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0),
)

# ── LLM / Agent calls ──────────────────────────────────────────────────────
LLM_CALLS_TOTAL = Counter(
    "ran_llm_calls_total",
    "Total LLM API calls made by agents",
    ["provider", "agent", "status"],   # status: success | error | timeout
)
LLM_CALL_DURATION = Histogram(
    "ran_llm_call_duration_seconds",
    "LLM round-trip latency (prompt → first token / full response)",
    ["provider", "agent"],
    buckets=(0.5, 1.0, 2.5, 5.0, 10.0, 20.0, 40.0, 60.0),
)
LLM_TOKENS_TOTAL = Counter(
    "ran_llm_tokens_total",
    "Approximate token usage across all LLM calls",
    ["provider", "direction"],   # direction: prompt | completion
)

# ── WebSocket ──────────────────────────────────────────────────────────────
WS_CONNECTIONS_ACTIVE = Gauge(
    "ran_ws_connections_active",
    "Current number of active WebSocket /events connections",
)
WS_EVENTS_PUBLISHED = Counter(
    "ran_ws_events_published_total",
    "Events pushed to WebSocket subscribers",
    ["event_type"],   # kpi | alert | ping
)

# ── Cache (Redis) ──────────────────────────────────────────────────────────
REDIS_CACHE_HITS = Counter(
    "ran_redis_cache_hits_total",
    "Redis cache hits",
    ["operation"],
)
REDIS_CACHE_MISSES = Counter(
    "ran_redis_cache_misses_total",
    "Redis cache misses",
    ["operation"],
)

# ── Rate limiting ──────────────────────────────────────────────────────────
RATE_LIMIT_HITS = Counter(
    "ran_rate_limit_hits_total",
    "Requests rejected by the in-memory rate limiter",
    ["path"],
)

# ── Service info ───────────────────────────────────────────────────────────
SERVICE_INFO = Info(
    "ran_service",
    "Static metadata about the running service",
)
