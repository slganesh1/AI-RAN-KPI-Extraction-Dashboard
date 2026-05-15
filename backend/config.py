from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # App
    app_name: str = "AI-RAN KPI Dashboard"
    debug: bool = False

    # JWT Auth
    secret_key: str = "ran-jwt-secret-key-change-in-prod"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 1440  # 24 hours

    # InfluxDB
    influxdb_url: str = "http://localhost:8086"
    influxdb_token: str = "ran-super-secret-token"
    influxdb_org: str = "ran-org"
    influxdb_bucket: str = "ran_kpis"

    # PostgreSQL
    postgres_url: str = "postgresql://ranuser:ranpassword123@localhost:5432/ran_dashboard"

    # Redis
    redis_url: str = "redis://localhost:6379"

    # Kafka
    kafka_bootstrap: str = "localhost:9092"
    kafka_topic_raw: str = "ran.kpi.raw"
    kafka_topic_normalized: str = "ran.kpi.normalized"
    kafka_topic_alerts: str = "ran.alerts"

    # MLflow
    mlflow_tracking_uri: str = "http://localhost:5001"

    # MinIO (optional — raw file archive)
    minio_endpoint: str = "localhost:9000"
    minio_access_key: str = "ranminioadmin"
    minio_secret_key: str = "ranminiopassword"
    minio_enabled: bool = False   # set True to enable file archiving

    # LLM
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    default_llm: str = "claude"   # "claude" | "openai"

    # Observability
    otel_endpoint: str = ""           # OTLP HTTP endpoint, e.g. http://jaeger:4318
    log_level: str = "INFO"           # DEBUG | INFO | WARNING | ERROR
    log_json: bool = True             # True = JSON, False = coloured console
    environment: str = "development"  # development | staging | production

    class Config:
        env_file = ".env"


@lru_cache()
def get_settings() -> Settings:
    return Settings()
