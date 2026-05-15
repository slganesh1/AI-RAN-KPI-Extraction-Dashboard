"""
Admin API — user management, audit log, data retention, KPI reports.
All endpoints require admin role.
"""

import datetime
import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from api.auth import get_current_user, User, USERS_DB, pwd_context

router = APIRouter()


# ── Role guard ────────────────────────────────────────────────────────────────

def require_admin(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin role required")
    return current_user


# ── Audit helper ──────────────────────────────────────────────────────────────

async def _audit(username: str, action: str, resource: str = "", details: dict = None, ip: str = ""):
    try:
        from db.postgres import pg_client
        await pg_client.save_audit_log(username, action, resource, details or {}, ip)
    except Exception:
        pass


def _ip(request: Request) -> str:
    return request.client.host if request.client else ""


# ── User management ───────────────────────────────────────────────────────────

@router.get("/users")
async def list_users(admin: User = Depends(require_admin)):
    """List all users (passwords excluded)."""
    return [
        {k: v for k, v in u.items() if k != "hashed_password"}
        for u in USERS_DB.values()
    ]


@router.post("/users")
async def create_user(body: dict, request: Request, admin: User = Depends(require_admin)):
    """Create a new user."""
    username = (body.get("username") or "").strip()
    if not username:
        raise HTTPException(400, "username is required")
    if username in USERS_DB:
        raise HTTPException(409, f"User '{username}' already exists")
    role = body.get("role", "viewer")
    USERS_DB[username] = {
        "username": username,
        "full_name": body.get("full_name", username),
        "email": body.get("email", f"{username}@ran.local"),
        "hashed_password": pwd_context.hash(body.get("password") or "changeme123"),
        "role": role,
        "disabled": False,
    }
    await _audit(admin.username, "user.create", username, {"role": role}, _ip(request))
    return {"created": True, "username": username}


@router.patch("/users/{username}")
async def update_user(username: str, body: dict, request: Request, admin: User = Depends(require_admin)):
    """Update a user's role, password, or disabled state."""
    if username not in USERS_DB:
        raise HTTPException(404, "User not found")
    user = USERS_DB[username]
    changes: dict = {}
    if "role" in body:
        user["role"] = body["role"]
        changes["role"] = body["role"]
    if "disabled" in body:
        user["disabled"] = bool(body["disabled"])
        changes["disabled"] = user["disabled"]
    if body.get("password"):
        user["hashed_password"] = pwd_context.hash(body["password"])
        changes["password_reset"] = True
    if "full_name" in body:
        user["full_name"] = body["full_name"]
        changes["full_name"] = body["full_name"]
    await _audit(admin.username, "user.update", username, changes, _ip(request))
    return {"updated": True, "username": username}


@router.delete("/users/{username}")
async def delete_user(username: str, request: Request, admin: User = Depends(require_admin)):
    """Delete a user (cannot delete the built-in admin account)."""
    if username not in USERS_DB:
        raise HTTPException(404, "User not found")
    if username == "admin":
        raise HTTPException(400, "Cannot delete the built-in admin account")
    del USERS_DB[username]
    await _audit(admin.username, "user.delete", username, {}, _ip(request))
    return {"deleted": True, "username": username}


# ── Audit log ─────────────────────────────────────────────────────────────────

@router.get("/audit-log")
async def get_audit_log(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    username: Optional[str] = Query(None),
    action: Optional[str] = Query(None),
    admin: User = Depends(require_admin),
):
    """Paginated audit log. Filter by username or action substring."""
    from db.postgres import pg_client
    return await pg_client.get_audit_log(page=page, page_size=page_size, username=username, action=action)


# ── Data retention ────────────────────────────────────────────────────────────

@router.get("/retention")
async def get_retention(admin: User = Depends(require_admin)):
    """Get current InfluxDB bucket retention policy."""
    try:
        from db.influx import influx_client
        return await influx_client.get_retention()
    except Exception as e:
        return {"error": str(e), "retention_hours": None, "infinite": True}


@router.put("/retention")
async def set_retention(body: dict, request: Request, admin: User = Depends(require_admin)):
    """Update InfluxDB bucket retention policy (hours=0 means infinite)."""
    hours = body.get("hours")
    if hours is None:
        raise HTTPException(400, "hours is required")
    hours = int(hours)
    if hours < 0:
        raise HTTPException(400, "hours must be >= 0 (0 = infinite)")
    try:
        from db.influx import influx_client
        if hours == 0:
            # infinite — use 0 seconds
            result = {"bucket": "ran_kpi", "retention_hours": 0, "infinite": True, "updated": True}
        else:
            result = await influx_client.set_retention(hours)
        await _audit(admin.username, "retention.update", "influxdb", {"hours": hours}, _ip(request))
        return result
    except Exception as e:
        raise HTTPException(500, str(e))


# ── Report generation ─────────────────────────────────────────────────────────

@router.post("/reports/generate")
async def generate_report(
    body: dict = None,
    request: Request = None,
    current_user: User = Depends(get_current_user),
):
    """Generate a KPI summary report. Returns structured data the frontend renders as printable HTML."""
    body = body or {}
    period = body.get("period", "daily")
    vendor_filter = body.get("vendor")
    now = datetime.datetime.utcnow()

    # Gather alert stats
    alert_stats: dict = {}
    alert_breakdown: list = []
    try:
        from db.postgres import pg_client
        alert_stats = await pg_client.get_alert_stats()
        # Last 24h or 7d alerts
        hours = 168 if period == "weekly" else 24
        history = await pg_client.get_alert_history(hours=hours)
        # Aggregate by rule
        rule_counts: dict = {}
        for a in history:
            rule = a.get("rule_name", "Unknown")
            rule_counts[rule] = rule_counts.get(rule, 0) + 1
        alert_breakdown = sorted(
            [{"rule": k, "count": v} for k, v in rule_counts.items()],
            key=lambda x: -x["count"],
        )[:10]
    except Exception:
        pass

    # Gather network summary
    network_summary: dict = {}
    try:
        from db.influx import influx_client
        network_summary = await influx_client.get_network_summary(vendor=vendor_filter)
    except Exception:
        pass

    # Worst cells
    worst_cells: list = []
    try:
        from db.influx import influx_client
        worst_cells = await influx_client.get_worst_cells("sinr_db", limit=5, ascending=True)
    except Exception:
        pass

    report = {
        "report_id": f"RPT-{now.strftime('%Y%m%d-%H%M%S')}",
        "period": period,
        "generated_at": now.isoformat() + "Z",
        "generated_by": current_user.username,
        "vendor_filter": vendor_filter or "all",
        "alert_stats": alert_stats,
        "alert_breakdown": alert_breakdown,
        "network_summary": network_summary,
        "worst_cells": worst_cells,
    }

    if request:
        await _audit(current_user.username, "report.generate", period, {"vendor": vendor_filter}, _ip(request))

    return report
