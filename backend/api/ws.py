"""
WebSocket endpoint — real-time KPI and alert event stream.

Connect: ws://localhost:8000/api/ws/events
         (with Authorization header or ?token=<jwt> query param)

Event shapes pushed to clients:
  {"type": "kpi",   "cell_id": "CELL_001", "vendor": "ericsson",
   "timestamp": "...", "kpis": {"sinr_db": 9.2, ...}}

  {"type": "alert", "rule_name": "CONGESTION", "cell_id": "CELL_001",
   "vendor": "ericsson", "severity": "critical", "diagnosis": "...",
   "triggered_at": "..."}

  {"type": "ping",  "ts": "..."}   ← keepalive every 25 s
"""
import asyncio
import json
import logging
from datetime import datetime

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query

from config import get_settings
from api.jwt_utils import JWTError, decode_jwt
from events import event_bus

router = APIRouter()
logger = logging.getLogger(__name__)
settings = get_settings()


def _verify_token(token: str) -> bool:
    try:
        decode_jwt(token, settings.secret_key, algorithms=[settings.algorithm])
        return True
    except JWTError:
        return False


@router.websocket("/events")
async def ws_events(
    websocket: WebSocket,
    token: str = Query(default=""),
):
    """
    Real-time event stream. Accepts JWT via ?token= query param
    (browsers cannot set Authorization headers on WebSocket).
    """
    if not _verify_token(token):
        await websocket.close(code=4001, reason="Unauthorized")
        return

    await websocket.accept()
    q = event_bus.subscribe()
    logger.info("WS client connected — total subscribers: %d", event_bus.subscriber_count)

    ping_task = asyncio.create_task(_ping_loop(websocket))

    try:
        while True:
            try:
                event = await asyncio.wait_for(q.get(), timeout=30.0)
                await websocket.send_text(json.dumps(event, default=str))
            except asyncio.TimeoutError:
                pass   # ping_task handles keepalive
            except WebSocketDisconnect:
                break
    except Exception as exc:
        logger.debug("WS connection closed: %s", exc)
    finally:
        ping_task.cancel()
        event_bus.unsubscribe(q)
        logger.info("WS client disconnected — total subscribers: %d", event_bus.subscriber_count)


async def _ping_loop(ws: WebSocket) -> None:
    try:
        while True:
            await asyncio.sleep(25)
            await ws.send_text(json.dumps({"type": "ping", "ts": datetime.utcnow().isoformat()}))
    except Exception:
        pass
