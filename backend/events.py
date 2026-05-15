"""
In-process event bus — fans Kafka-processed events to all connected WebSocket clients.
Kept in its own module to avoid circular imports between ingestion and api layers.
"""
import asyncio
import logging
from typing import Set

logger = logging.getLogger(__name__)


class EventBus:
    def __init__(self):
        self._queues: Set[asyncio.Queue] = set()

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._queues.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._queues.discard(q)

    async def publish(self, event: dict) -> None:
        if not self._queues:
            return
        dead: Set[asyncio.Queue] = set()
        for q in self._queues:
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                dead.add(q)
        self._queues -= dead
        if dead:
            logger.debug("Dropped events for %d slow WebSocket client(s)", len(dead))

    @property
    def subscriber_count(self) -> int:
        return len(self._queues)


# Singleton imported by both kafka_consumer and api/ws
event_bus = EventBus()
