"""
Kafka Consumer — real-time KPI ingestion from ENM/NetAct feeds
Topic format: ran.kpi.raw
Message format: {"cell_id": ..., "vendor": ..., "timestamp": ..., "counters": {...}}
"""

import asyncio
import json
from datetime import datetime
from time import time
from typing import Optional

from config import get_settings
from observability.logging_config import get_logger
from observability.metrics import (
    KPI_INGEST_TOTAL,
    KPI_INGEST_ERRORS,
    KPI_INGEST_DURATION,
    KAFKA_MESSAGES_TOTAL,
)

logger = get_logger(__name__)
settings = get_settings()


class KafkaConsumerManager:
    def __init__(self):
        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._consumer = None
        self._downstream_producer = None   # publishes to normalized + alerts topics
        self._messages_processed = 0
        self._errors = 0
        self._started_at: Optional[str] = None

    async def start(self, topic: Optional[str] = None):
        if self._running:
            logger.info("Kafka consumer already running")
            return

        from confluent_kafka import Consumer, Producer, KafkaException
        topic = topic or settings.kafka_topic_raw

        conf = {
            "bootstrap.servers": settings.kafka_bootstrap,
            "group.id": "ran-kpi-dashboard",
            "auto.offset.reset": "latest",
            "enable.auto.commit": True,
        }

        self._consumer = Consumer(conf)
        self._consumer.subscribe([topic])

        # Downstream producer — writes normalized KPIs and alerts back to Kafka
        try:
            self._downstream_producer = Producer({"bootstrap.servers": settings.kafka_bootstrap})
            logger.info("Downstream Kafka producer ready")
        except Exception as e:
            logger.warning("Downstream producer unavailable (Kafka not running?): %s", e)
            self._downstream_producer = None

        self._running = True
        self._started_at = datetime.utcnow().isoformat()
        self._task = asyncio.create_task(self._consume_loop())
        logger.info(f"Kafka consumer started on topic: {topic}")

    async def stop(self):
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        if self._consumer:
            self._consumer.close()
        logger.info("Kafka consumer stopped")

    async def _consume_loop(self):
        from confluent_kafka import KafkaException

        loop = asyncio.get_event_loop()

        while self._running:
            try:
                msg = await loop.run_in_executor(
                    None, lambda: self._consumer.poll(timeout=1.0)
                )

                if msg is None:
                    continue
                if msg.error():
                    logger.error("kafka_error", error=str(msg.error()))
                    self._errors += 1
                    KAFKA_MESSAGES_TOTAL.labels(topic=settings.kafka_topic_raw, status="error").inc()
                    continue

                await self._process_message(msg.value().decode("utf-8"))
                self._messages_processed += 1
                KAFKA_MESSAGES_TOTAL.labels(topic=settings.kafka_topic_raw, status="processed").inc()

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("consumer_loop_error", error=str(e))
                self._errors += 1
                KAFKA_MESSAGES_TOTAL.labels(topic=settings.kafka_topic_raw, status="error").inc()
                await asyncio.sleep(1)

    async def _process_message(self, raw: str):
        """
        Process a single Kafka message.
        Expected JSON:
        {
            "cell_id": "CELL_001",
            "vendor": "ericsson",
            "timestamp": "2024-01-15T10:00:00",
            "counters": {"pmRsrpPuschBased": -92.5, ...}  ← vendor raw counters
        }
        OR already normalized:
        {
            "cell_id": "CELL_001",
            "vendor": "ericsson",
            "timestamp": "...",
            "kpis": {"rsrp_dbm": -92.5, ...}
        }
        """
        _t0 = time()
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            logger.warning("invalid_kafka_json", preview=raw[:100])
            KAFKA_MESSAGES_TOTAL.labels(topic=settings.kafka_topic_raw, status="skipped").inc()
            return

        cell_id = data.get("cell_id", "UNKNOWN")
        vendor = data.get("vendor", "unknown").lower()
        timestamp = data.get("timestamp", datetime.utcnow().isoformat())

        # Normalize if raw counters provided
        if "counters" in data:
            from normalization.vendor_mapper import vendor_mapper
            kpis = vendor_mapper.normalize_row(data["counters"], vendor)
        elif "kpis" in data:
            # validate + strip unknown fields — enforces canonical schema
            from normalization.vendor_mapper import vendor_mapper
            kpis = vendor_mapper.coerce_and_validate(data["kpis"])
        else:
            logger.warning(f"Message missing 'counters' or 'kpis': {cell_id}")
            return

        if not kpis:
            return

        # Write to InfluxDB
        try:
            from db.influx import influx_client
            record = {
                "cell_id": cell_id,
                "vendor": vendor,
                "timestamp": timestamp,
                "kpis": kpis,
            }
            await influx_client.write_normalized_records([record], vendor=vendor)
            KPI_INGEST_TOTAL.labels(vendor=vendor).inc()
            KPI_INGEST_DURATION.labels(vendor=vendor).observe(time() - _t0)
        except Exception as e:
            logger.error("influxdb_write_failed", vendor=vendor, cell_id=cell_id, error=str(e))
            KPI_INGEST_ERRORS.labels(vendor=vendor, error_type="influxdb_write").inc()

        # Publish normalized KPIs → ran.kpi.normalized topic + WebSocket EventBus
        self._publish_downstream(
            settings.kafka_topic_normalized,
            {"cell_id": cell_id, "vendor": vendor, "timestamp": timestamp, "kpis": kpis},
        )
        from events import event_bus
        await event_bus.publish({"type": "kpi", "cell_id": cell_id, "vendor": vendor,
                                  "timestamp": timestamp, "kpis": kpis})

        # Run hybrid correlation engine (rules + ML + graph RCA)
        try:
            from correlation.hybrid_engine import hybrid_engine
            from db.postgres import pg_client
            alerts = hybrid_engine.evaluate(
                kpi_snapshot=kpis,
                cell_id=cell_id,
                vendor=vendor,
            )
            if alerts:
                await pg_client.save_alerts(alerts)
                logger.info(f"[Kafka] {len(alerts)} alerts for {cell_id}")
                # Publish each alert → ran.alerts topic + WebSocket EventBus
                for alert in alerts:
                    self._publish_downstream(settings.kafka_topic_alerts, alert)
                    await event_bus.publish({"type": "alert", **alert})
        except Exception as e:
            logger.error(f"Correlation check failed: {e}")

        # Real-time anomaly scoring
        try:
            from ml.trainer import score_cell_anomaly
            await score_cell_anomaly(cell_id=cell_id, vendor=vendor, kpi_snapshot=kpis)
        except Exception as e:
            logger.debug(f"Anomaly scoring skipped (model may not be trained yet): {e}")

    def _publish_downstream(self, topic: str, payload: dict) -> None:
        """Fire-and-forget publish to a downstream Kafka topic."""
        if not self._downstream_producer:
            return
        try:
            self._downstream_producer.produce(
                topic, json.dumps(payload, default=str).encode("utf-8")
            )
            self._downstream_producer.poll(0)  # non-blocking flush trigger
        except Exception as e:
            logger.debug("Downstream publish to %s failed: %s", topic, e)

    def status(self) -> dict:
        return {
            "running": self._running,
            "messages_processed": self._messages_processed,
            "errors": self._errors,
            "started_at": self._started_at,
            "broker": settings.kafka_bootstrap,
        }


# Singleton
kafka_manager = KafkaConsumerManager()
