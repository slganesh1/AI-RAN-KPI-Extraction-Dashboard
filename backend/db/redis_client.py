"""
Redis Client — caching layer for KPI snapshots, alert counts, and session data.

Usage:
  - Cache latest KPI snapshots (TTL: 60s) so the dashboard doesn't hammer InfluxDB
  - Cache alert stats (TTL: 30s)
  - Store real-time anomaly score per cell (TTL: 5 min)
  - Rate-limit LLM calls per session
"""

import json
import logging
from typing import Any, Optional
import redis.asyncio as aioredis

from config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

_redis: Optional[aioredis.Redis] = None


async def get_redis() -> aioredis.Redis:
    global _redis
    if _redis is None:
        _redis = await aioredis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
        )
        logger.info(f"Redis connected: {settings.redis_url}")
    return _redis


class RedisCache:
    """
    Typed cache operations for the RAN dashboard.
    All keys are namespaced under 'ran:'.
    """

    # ── KPI snapshot cache ────────────────────────────────────────────────────

    async def set_kpi_snapshot(self, cell_id: str, vendor: str, snapshot: dict, ttl: int = 60):
        """Cache latest KPI snapshot for a cell. TTL = 60s (1 refresh cycle)."""
        r = await get_redis()
        key = f"ran:kpi:snapshot:{vendor}:{cell_id}"
        await r.setex(key, ttl, json.dumps(snapshot))

    async def get_kpi_snapshot(self, cell_id: str, vendor: str) -> Optional[dict]:
        r = await get_redis()
        key = f"ran:kpi:snapshot:{vendor}:{cell_id}"
        raw = await r.get(key)
        return json.loads(raw) if raw else None

    # ── Alert stats cache ─────────────────────────────────────────────────────

    async def set_alert_stats(self, stats: dict, ttl: int = 30):
        r = await get_redis()
        await r.setex("ran:alerts:stats", ttl, json.dumps(stats))

    async def get_alert_stats(self) -> Optional[dict]:
        r = await get_redis()
        raw = await r.get("ran:alerts:stats")
        return json.loads(raw) if raw else None

    # ── Active alert count (for sidebar badge) ────────────────────────────────

    async def set_active_alert_count(self, count: int, ttl: int = 30):
        r = await get_redis()
        await r.setex("ran:alerts:count", ttl, str(count))

    async def get_active_alert_count(self) -> int:
        r = await get_redis()
        val = await r.get("ran:alerts:count")
        return int(val) if val else 0

    async def increment_alert_count(self):
        r = await get_redis()
        await r.incr("ran:alerts:count")

    # ── Anomaly score cache ───────────────────────────────────────────────────

    async def set_anomaly_score(self, cell_id: str, vendor: str, score: float, is_anomaly: bool, ttl: int = 300):
        """Cache anomaly score per cell. TTL = 5 min."""
        r = await get_redis()
        key = f"ran:anomaly:{vendor}:{cell_id}"
        await r.setex(key, ttl, json.dumps({"score": score, "is_anomaly": is_anomaly}))

    async def get_anomaly_score(self, cell_id: str, vendor: str) -> Optional[dict]:
        r = await get_redis()
        key = f"ran:anomaly:{vendor}:{cell_id}"
        raw = await r.get(key)
        return json.loads(raw) if raw else None

    # ── Network summary cache ─────────────────────────────────────────────────

    async def set_network_summary(self, summary: dict, ttl: int = 60):
        r = await get_redis()
        await r.setex("ran:kpi:network_summary", ttl, json.dumps(summary))

    async def get_network_summary(self) -> Optional[dict]:
        r = await get_redis()
        raw = await r.get("ran:kpi:network_summary")
        return json.loads(raw) if raw else None

    # ── LLM rate limiter ──────────────────────────────────────────────────────

    async def check_llm_rate_limit(self, session_id: str, max_calls: int = 30, window: int = 3600) -> bool:
        """
        Returns True if the session is within rate limit, False if exceeded.
        max_calls per window (seconds). Default: 30 calls/hour.
        """
        r = await get_redis()
        key = f"ran:ratelimit:llm:{session_id}"
        count = await r.incr(key)
        if count == 1:
            await r.expire(key, window)
        return count <= max_calls

    # ── Forecast cache ────────────────────────────────────────────────────────

    async def set_forecast(self, cell_id: str, kpi_name: str, result: dict, ttl: int = 900):
        """Cache forecast result for 15 min."""
        r = await get_redis()
        key = f"ran:forecast:{cell_id}:{kpi_name}"
        await r.setex(key, ttl, json.dumps(result))

    async def get_forecast(self, cell_id: str, kpi_name: str) -> Optional[dict]:
        r = await get_redis()
        key = f"ran:forecast:{cell_id}:{kpi_name}"
        raw = await r.get(key)
        return json.loads(raw) if raw else None

    # ── Cell registry cache ───────────────────────────────────────────────────

    async def set_cell_list(self, vendor: Optional[str], cells: list, ttl: int = 120):
        r = await get_redis()
        key = f"ran:cells:{vendor or 'all'}"
        await r.setex(key, ttl, json.dumps(cells))

    async def get_cell_list(self, vendor: Optional[str]) -> Optional[list]:
        r = await get_redis()
        key = f"ran:cells:{vendor or 'all'}"
        raw = await r.get(key)
        return json.loads(raw) if raw else None

    # ── Generic helpers ───────────────────────────────────────────────────────

    async def delete(self, key: str):
        r = await get_redis()
        await r.delete(key)

    async def flush_namespace(self, namespace: str = "ran:"):
        """Delete all keys with given prefix (use carefully)."""
        r = await get_redis()
        keys = await r.keys(f"{namespace}*")
        if keys:
            await r.delete(*keys)
        return len(keys)

    async def ping(self) -> bool:
        try:
            r = await get_redis()
            return await r.ping()
        except Exception:
            return False


# Singleton
redis_cache = RedisCache()
