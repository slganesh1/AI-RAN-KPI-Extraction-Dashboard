"""
Alerts API — retrieve and manage network alerts.

All responses are wrapped by ResponseWrapperMiddleware into:
  {"status": "success", "data": <payload>, "error": null, ...}

Endpoints return plain dicts; the middleware handles the envelope.
"""

from fastapi import APIRouter, Depends, Query, HTTPException
from typing import Optional

import httpx

from api.auth import get_current_user, User
from api.pagination import AlertFilters, PageParams, paginate, paginate_db
from api.schemas import AlertListOut, AlertStatsOut, AcknowledgeOut

try:
    from db.postgres import pg_client  # type: ignore
except Exception:  # pragma: no cover - allow tests to patch the module seam
    pg_client = None

router = APIRouter()


@router.get("/active", response_model=AlertListOut)
async def get_active_alerts(
    filters: AlertFilters = Depends(),
    page: PageParams = Depends(),
    sort_by: str = Query("triggered_at", description="triggered_at|severity|cell_id|rule_id"),
    sort_dir: str = Query("desc", description="asc|desc"),
    current_user: User = Depends(get_current_user),
):
    """Get currently active alerts across all cells, paginated."""
    try:
        result = await pg_client.get_active_alerts(
            vendor=filters.vendor,
            severity=filters.severity,
            offset=page.offset,
            limit=page.page_size,
        )
        if isinstance(result, tuple) and len(result) == 2:
            alerts, total = result
        else:
            alerts = list(result or [])
            total = len(alerts)

        # Apply in-memory filters for fields not pushed to DB query
        if filters.rule_id:
            alerts = [a for a in alerts if a.get("rule_id") == filters.rule_id]
        if filters.cell_id:
            alerts = [a for a in alerts if str(a.get("cell_id", "")).startswith(filters.cell_id)]
        if filters.source:
            alerts = [a for a in alerts if a.get("source") == filters.source]

        result = paginate_db(alerts, page, total)
        return {**result, "filters": filters.as_dict(), "sort_by": sort_by, "sort_dir": sort_dir}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/history", response_model=AlertListOut)
async def get_alert_history(
    filters: AlertFilters = Depends(),
    page: PageParams = Depends(),
    hours: int = Query(24, ge=1, le=168, description="Look-back window (1–168 h)"),
    sort_by: str = Query("triggered_at", description="triggered_at|severity|cell_id"),
    sort_dir: str = Query("desc", description="asc|desc"),
    current_user: User = Depends(get_current_user),
):
    """Get alert history with filters and pagination."""
    try:
        alerts = await pg_client.get_alert_history(
            cell_id=filters.cell_id, hours=hours
        )

        # Apply additional filters
        if filters.vendor:
            alerts = [a for a in alerts if str(a.get("vendor", "")).lower() == filters.vendor]
        if filters.severity:
            alerts = [a for a in alerts if a.get("severity") == filters.severity]
        if filters.rule_id:
            alerts = [a for a in alerts if a.get("rule_id") == filters.rule_id]
        if filters.source:
            alerts = [a for a in alerts if a.get("source") == filters.source]

        # Sort
        reverse = sort_dir.lower() != "asc"
        alerts.sort(key=lambda a: str(a.get(sort_by, "")), reverse=reverse)

        result = paginate(alerts, page)
        return {
            **result,
            "filters": filters.as_dict(),
            "hours": hours,
            "sort_by": sort_by,
            "sort_dir": sort_dir,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.patch("/{alert_id}/acknowledge", response_model=AcknowledgeOut)
async def acknowledge_alert(
    alert_id: str,
    current_user: User = Depends(get_current_user),
):
    """Acknowledge an alert."""
    try:
        await pg_client.acknowledge_alert(alert_id=alert_id, user=current_user.username)
        return {"acknowledged": True, "alert_id": alert_id, "acknowledged_by": current_user.username}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/webhook/send")
async def send_webhook(
    body: dict,
    current_user: User = Depends(get_current_user),
):
    """Proxy a webhook payload to an external URL (avoids browser CORS restrictions)."""
    url = body.get("url")
    payload = body.get("payload", {})
    if not url or not url.startswith("http"):
        raise HTTPException(status_code=400, detail="A valid http(s) url is required")
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(url, json=payload)
        return {"ok": resp.is_success, "status": resp.status_code, "body": resp.text[:500]}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@router.get("/stats")
async def get_alert_stats(
    vendor: Optional[str] = Query(None, description="Filter stats by vendor"),
    current_user: User = Depends(get_current_user),
):
    """Get alert statistics summary."""
    try:
        stats = await pg_client.get_alert_stats()
        return stats
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
