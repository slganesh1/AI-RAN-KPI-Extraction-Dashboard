"""
Kafka Test Producer — generates synthetic RAN KPI messages for testing the consumer.

Message format (ran.kpi.raw topic):
{
    "cell_id": "CELL_001",
    "vendor": "ericsson",
    "timestamp": "2024-01-15T10:00:00Z",
    "kpis": {
        "rsrp_dbm": -88.5,
        "sinr_db": 9.2,
        ...
    }
}

OR with raw vendor counters (consumer will normalize via vendor_mapper):
{
    "cell_id": "CELL_001",
    "vendor": "ericsson",
    "timestamp": "...",
    "counters": {
        "pmRsrpPuschBased": -88.5,
        "pmSinrPuschBased": 9.2,
        ...
    }
}
"""

import asyncio
import json
import logging
import random
from datetime import datetime, timezone
from typing import Optional

from config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

VENDORS = ["ericsson", "nokia", "huawei"]
CELLS = [f"CELL_{i:03d}" for i in range(1, 21)]


def _generate_kpis(vendor: str) -> dict:
    base = {
        "rsrp_dbm":               round(random.gauss(-88, 8), 2),
        "sinr_db":                round(random.gauss(8, 4), 2),
        "prb_utilization_pct":    round(min(100, max(0, random.gauss(55, 20))), 2),
        "bler_pct":               round(max(0, random.gauss(5, 3)), 2),
        "harq_retx_rate_pct":     round(max(0, random.gauss(10, 5)), 2),
        "rlc_retx_rate_pct":      round(max(0, random.gauss(0.5, 0.3)), 3),
        "handover_failure_rate":  round(max(0, random.gauss(2, 1.5)), 2),
        "handover_latency_ms":    round(max(0, random.gauss(35, 10)), 1),
        "cssr_pct":               round(min(100, max(0, random.gauss(99, 1))), 2),
        "drop_call_rate_pct":     round(max(0, random.gauss(0.3, 0.2)), 3),
        "user_throughput_dl_mbps":round(max(0, random.gauss(40, 15)), 2),
        "spectral_efficiency_bps_hz": round(max(0, random.gauss(3.2, 0.5)), 3),
        "cell_availability_pct":  round(min(100, max(0, random.gauss(99.8, 0.1))), 3),
        "volte_mos_score":        round(min(5, max(1, random.gauss(4.0, 0.4))), 2),
        "video_buffering_rate_pct": round(max(0, random.gauss(0.8, 0.5)), 3),
    }
    # Inject occasional bad values to trigger alerts
    if random.random() < 0.08:
        base["drop_call_rate_pct"] = round(random.uniform(1.5, 3.0), 3)
    if random.random() < 0.08:
        base["prb_utilization_pct"] = round(random.uniform(86, 98), 2)
    if random.random() < 0.06:
        base["sinr_db"] = round(random.uniform(-5, 3), 2)
    return base


class KafkaTestProducer:
    def __init__(self):
        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._messages_sent = 0
        self._errors = 0
        self._started_at: Optional[str] = None
        self._interval_seconds = 30

    async def start(self, interval_seconds: int = 30):
        if self._running:
            return
        self._running = True
        self._interval_seconds = interval_seconds
        self._started_at = datetime.now(timezone.utc).isoformat()
        self._task = asyncio.create_task(self._produce_loop())
        logger.info("Kafka test producer started (interval=%ds)", interval_seconds)

    async def stop(self):
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("Kafka test producer stopped")

    async def _produce_loop(self):
        while self._running:
            try:
                await self._send_batch()
            except Exception as e:
                logger.error("Producer loop error: %s", e)
                self._errors += 1
            await asyncio.sleep(self._interval_seconds)

    async def _send_batch(self):
        from confluent_kafka import Producer

        conf = {"bootstrap.servers": settings.kafka_bootstrap}
        producer = Producer(conf)
        topic = settings.kafka_topic_raw
        now = datetime.now(timezone.utc).isoformat()
        batch_size = 0

        for vendor in VENDORS:
            for cell_id in random.sample(CELLS, k=min(5, len(CELLS))):
                msg = {
                    "cell_id": cell_id,
                    "vendor": vendor,
                    "timestamp": now,
                    "kpis": _generate_kpis(vendor),
                }
                producer.produce(topic, json.dumps(msg).encode("utf-8"))
                batch_size += 1

        producer.flush(timeout=5)
        self._messages_sent += batch_size
        logger.info("[KafkaProducer] Sent %d messages to %s", batch_size, topic)

    async def send_single(self, cell_id: str, vendor: str, kpis: Optional[dict] = None) -> bool:
        """Send a single test message — useful from API endpoint."""
        try:
            from confluent_kafka import Producer

            conf = {"bootstrap.servers": settings.kafka_bootstrap}
            producer = Producer(conf)
            msg = {
                "cell_id": cell_id,
                "vendor": vendor,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "kpis": kpis or _generate_kpis(vendor),
            }
            producer.produce(settings.kafka_topic_raw, json.dumps(msg).encode("utf-8"))
            producer.flush(timeout=5)
            self._messages_sent += 1
            return True
        except Exception as e:
            logger.error("Single message send failed: %s", e)
            self._errors += 1
            return False

    def status(self) -> dict:
        return {
            "running": self._running,
            "messages_sent": self._messages_sent,
            "errors": self._errors,
            "started_at": self._started_at,
            "interval_seconds": self._interval_seconds,
            "broker": settings.kafka_bootstrap,
            "topic": settings.kafka_topic_raw,
        }


# Singleton
kafka_producer = KafkaTestProducer()
