"""
/api/vendors — vendor registry, KPI stream, and correlation endpoints
Covers the /api/vendors, /api/stream, and /api/correlate paths from the architecture.
"""

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from typing import Optional
import asyncio
import json
from datetime import datetime

from api.auth import get_current_user, User
from normalization.vendor_mapper import vendor_mapper
from correlation.rule_engine import rule_engine

router = APIRouter()

# ── Vendor registry ────────────────────────────────────────────────────────────

VENDOR_META = {
    "ericsson": {
        "name": "Ericsson",
        "oss": "ENM (Ericsson Network Manager)",
        "pm_format": "3GPP PM XML (32.401 / 32.435)",
        "file_pattern": "A*.xml",
        "connection": {"type": "ENM REST API", "port": 443, "protocol": "HTTPS"},
        "supported_kpis": 15,
        "status": "active",
    },
    "nokia": {
        "name": "Nokia",
        "oss": "NetAct",
        "pm_format": "CSV export",
        "file_pattern": "*.csv",
        "connection": {"type": "NetAct CORBA/REST", "port": 8080, "protocol": "HTTP"},
        "supported_kpis": 15,
        "status": "active",
    },
    "huawei": {
        "name": "Huawei",
        "oss": "U2000 / iManager",
        "pm_format": "CSV export",
        "file_pattern": "*.csv",
        "connection": {"type": "U2000 SOAP/REST", "port": 8443, "protocol": "HTTPS"},
        "supported_kpis": 15,
        "status": "active",
    },
}


@router.get("/")
async def list_vendors(current_user: User = Depends(get_current_user)):
    """List all supported vendors with metadata."""
    return {
        "vendors": list(VENDOR_META.values()),
        "total": len(VENDOR_META),
        "supported": list(VENDOR_META.keys()),
    }


@router.get("/{vendor}")
async def get_vendor(vendor: str, current_user: User = Depends(get_current_user)):
    """Get vendor details and supported KPI list."""
    from fastapi import HTTPException
    meta = VENDOR_META.get(vendor.lower())
    if not meta:
        raise HTTPException(status_code=404, detail=f"Vendor '{vendor}' not supported")

    kpis = vendor_mapper.list_kpis()
    vendor_kpis = [
        k for k in kpis
        if vendor_mapper.get_vendor_counters(k["kpi_name"], vendor.lower()) is not None
    ]

    return {
        **meta,
        "vendor_id": vendor.lower(),
        "kpis": vendor_kpis,
    }


@router.get("/{vendor}/cells")
async def get_vendor_cells(vendor: str, current_user: User = Depends(get_current_user)):
    """Get all cells for a specific vendor."""
    from db.influx import influx_client
    cells = await influx_client.list_cells(vendor=vendor.lower())
    return {"vendor": vendor, "cells": cells, "total": len(cells)}


@router.get("/{vendor}/health")
async def get_vendor_health(vendor: str, current_user: User = Depends(get_current_user)):
    """Check vendor data freshness — last seen timestamp per cell."""
    from db.influx import influx_client
    cells = await influx_client.list_cells(vendor=vendor.lower())
    now = datetime.utcnow()
    stale_threshold_minutes = 30

    healthy = []
    stale = []
    for cell in cells:
        last_seen = cell.get("last_seen")
        if last_seen:
            from datetime import timezone
            import dateutil.parser
            try:
                last_dt = dateutil.parser.parse(last_seen)
                if last_dt.tzinfo:
                    delta = (datetime.now(timezone.utc) - last_dt).total_seconds() / 60
                else:
                    delta = (now - last_dt.replace(tzinfo=None)).total_seconds() / 60
                if delta > stale_threshold_minutes:
                    stale.append({**cell, "minutes_since_update": round(delta)})
                else:
                    healthy.append(cell)
            except Exception:
                stale.append(cell)

    return {
        "vendor": vendor,
        "total_cells": len(cells),
        "healthy": len(healthy),
        "stale": len(stale),
        "stale_cells": stale,
        "stale_threshold_minutes": stale_threshold_minutes,
    }


# ── /api/stream — real-time KPI Server-Sent Events ────────────────────────────

@router.get("/stream/kpi")
async def stream_kpi(
    cell_id: str = Query(...),
    vendor: str = Query(...),
    kpis: str = Query("sinr_db,prb_utilization_pct,rsrp_dbm", description="Comma-separated KPI names"),
    interval: int = Query(15, ge=5, le=60, description="Push interval in seconds"),
    current_user: User = Depends(get_current_user),
):
    """
    Server-Sent Events stream of live KPI values for a cell.
    Frontend subscribes and gets pushed updates every `interval` seconds.
    """
    kpi_list = [k.strip() for k in kpis.split(",")]

    async def event_generator():
        while True:
            try:
                from db.influx import influx_client
                from db.redis_client import redis_cache

                # Try Redis first (fastest)
                snapshot = await redis_cache.get_kpi_snapshot(cell_id, vendor)
                if not snapshot:
                    snapshot = await influx_client.get_latest_snapshot(cell_id=cell_id, vendor=vendor)
                    if snapshot:
                        await redis_cache.set_kpi_snapshot(cell_id, vendor, snapshot)

                filtered = {k: snapshot.get(k) for k in kpi_list if snapshot and k in snapshot}

                payload = {
                    "cell_id": cell_id,
                    "vendor": vendor,
                    "timestamp": datetime.utcnow().isoformat(),
                    "kpis": filtered,
                }
                yield f"data: {json.dumps(payload)}\n\n"

            except Exception as e:
                yield f"data: {json.dumps({'error': str(e)})}\n\n"

            await asyncio.sleep(interval)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/stream/alerts")
async def stream_alerts(
    severity: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
):
    """SSE stream of new alerts as they are generated."""
    async def alert_generator():
        last_count = 0
        while True:
            try:
                from db.redis_client import redis_cache
                count = await redis_cache.get_active_alert_count()
                if count != last_count:
                    from db.postgres import pg_client
                    alerts = await pg_client.get_active_alerts(severity=severity, limit=10)
                    payload = {"new_alerts": alerts, "total": count}
                    yield f"data: {json.dumps(payload, default=str)}\n\n"
                    last_count = count
                else:
                    yield f"data: {json.dumps({'heartbeat': True, 'total': count})}\n\n"
            except Exception as e:
                yield f"data: {json.dumps({'error': str(e)})}\n\n"

            await asyncio.sleep(10)

    return StreamingResponse(
        alert_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ── /api/correlate — standalone cross-layer correlation ───────────────────────

@router.post("/correlate")
async def correlate_kpis(
    request: dict,
    current_user: User = Depends(get_current_user),
):
    """
    Run cross-layer correlation rules against a batch of cells.
    Request: {"cells": [{"cell_id": ..., "vendor": ..., "kpis": {...}}, ...]}
    """
    cells = request.get("cells", [])
    if not cells:
        return {"alerts": [], "total": 0}

    all_alerts = rule_engine.evaluate_batch(cells)
    return {
        "total_cells_checked": len(cells),
        "alerts_triggered": len(all_alerts),
        "alerts": all_alerts,
    }
