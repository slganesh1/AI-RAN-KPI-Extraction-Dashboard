"""
Grafana proxy + SLA computation.

Routes:
  GET  /datasources           — list Grafana datasources
  GET  /alert-rules           — list provisioned alert rules
  POST /alert-rules           — create alert rule from a simple form body
  DELETE /alert-rules/{uid}   — delete alert rule
  GET  /sla                   — CSSR + drop-call-rate SLA compliance per vendor
"""

import asyncio
import base64
import datetime
import logging
import os

import httpx
from fastapi import APIRouter, Depends, HTTPException

from api.auth import User, get_current_user

logger = logging.getLogger(__name__)

router = APIRouter()

GRAFANA_URL  = os.getenv("GRAFANA_INTERNAL_URL", "http://grafana:3000")
GRAFANA_USER = os.getenv("GF_SECURITY_ADMIN_USER", "admin")
GRAFANA_PASS = os.getenv("GF_SECURITY_ADMIN_PASSWORD", "ranpassword123")
FOLDER_UID   = "ran-alerts"
RULE_GROUP   = "ran-kpi-rules"

_OP_MAP = {">": "gt", "<": "lt", ">=": "gte", "<=": "lte", "==": "eq"}


def _headers() -> dict:
    creds = base64.b64encode(f"{GRAFANA_USER}:{GRAFANA_PASS}".encode()).decode()
    return {"Authorization": f"Basic {creds}", "Content-Type": "application/json"}


async def _ensure_folder(client: httpx.AsyncClient) -> None:
    r = await client.get(f"{GRAFANA_URL}/api/folders/{FOLDER_UID}", headers=_headers())
    if r.status_code == 404:
        await client.post(
            f"{GRAFANA_URL}/api/folders",
            json={"uid": FOLDER_UID, "title": "RAN KPI Alerts"},
            headers=_headers(),
        )


# ── Datasources ───────────────────────────────────────────────────────────────

@router.get("/datasources")
async def list_datasources(current_user: User = Depends(get_current_user)):
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.get(f"{GRAFANA_URL}/api/datasources", headers=_headers())
    if not r.is_success:
        raise HTTPException(502, f"Grafana error: {r.text[:200]}")
    return r.json()


# ── Alert rules ───────────────────────────────────────────────────────────────

@router.get("/alert-rules")
async def list_alert_rules(current_user: User = Depends(get_current_user)):
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.get(f"{GRAFANA_URL}/api/v1/provisioning/alert-rules", headers=_headers())
    if not r.is_success:
        raise HTTPException(502, f"Grafana error: {r.text[:200]}")
    return r.json()


@router.post("/alert-rules")
async def create_alert_rule(
    body: dict,
    current_user: User = Depends(get_current_user),
):
    """
    body:
      kpi          str   — field name, e.g. "prb_utilization_pct"
      operator     str   — ">", "<", ">=", "<=", "=="
      threshold    float
      vendor       str   — "ericsson"|"nokia"|"huawei"|"" (empty = all)
      for_minutes  int   — alert must fire for N minutes (default 5)
      title        str   — optional custom title
    """
    kpi       = body.get("kpi", "sinr_db")
    operator  = body.get("operator", ">")
    threshold = float(body.get("threshold", 0))
    vendor    = body.get("vendor", "")
    for_min   = int(body.get("for_minutes", 5))
    title     = body.get("title") or f"RAN: {kpi} {operator} {threshold}"

    # Resolve InfluxDB datasource UID
    async with httpx.AsyncClient(timeout=10) as c:
        ds_r = await c.get(f"{GRAFANA_URL}/api/datasources", headers=_headers())
    datasources = ds_r.json() if ds_r.is_success else []
    influx_uid  = next(
        (ds["uid"] for ds in datasources if ds.get("type") == "influxdb"), None
    )
    if not influx_uid:
        raise HTTPException(400, "InfluxDB datasource not found in Grafana")

    vendor_filter = f' |> filter(fn: (r) => r["vendor"] == "{vendor}")' if vendor else ""
    flux = (
        f'from(bucket: "ran_kpis")'
        f' |> range(start: -5m)'
        f' |> filter(fn: (r) => r["_measurement"] == "ran_kpi"'
        f'   and r["_field"] == "value" and r["kpi_name"] == "{kpi}")'
        f'{vendor_filter}'
        f' |> mean()'
    )

    rule = {
        "title": title,
        "condition": "B",
        "data": [
            {
                "datasourceUid": influx_uid,
                "model": {"query": flux, "queryType": "flux", "refId": "A", "hide": False},
                "refId": "A",
                "relativeTimeRange": {"from": 300, "to": 0},
            },
            {
                "datasourceUid": "-100",
                "model": {
                    "conditions": [
                        {
                            "evaluator": {
                                "params": [threshold],
                                "type": _OP_MAP.get(operator, "gt"),
                            },
                            "operator": {"type": "and"},
                            "query": {"params": ["A"]},
                            "reducer": {"params": [], "type": "last"},
                            "type": "query",
                        }
                    ],
                    "datasource": {"type": "__expr__", "uid": "-100"},
                    "expression": "A",
                    "hide": False,
                    "refId": "B",
                    "type": "threshold",
                },
                "refId": "B",
                "relativeTimeRange": {"from": 300, "to": 0},
            },
        ],
        "execErrState": "Error",
        "folderUID": FOLDER_UID,
        "for": f"{for_min}m0s",
        "isPaused": False,
        "labels": {"kpi": kpi, "vendor": vendor or "all"},
        "noDataState": "NoData",
        "orgId": 1,
        "ruleGroup": RULE_GROUP,
        "annotations": {
            "description": (
                f"Alert when {kpi} {operator} {threshold}"
                + (f" (vendor: {vendor})" if vendor else "")
            )
        },
    }

    async with httpx.AsyncClient(timeout=10) as c:
        await _ensure_folder(c)
        r = await c.post(
            f"{GRAFANA_URL}/api/v1/provisioning/alert-rules",
            json=rule,
            headers=_headers(),
        )
    if not r.is_success:
        raise HTTPException(502, f"Grafana error: {r.text[:300]}")
    return r.json()


@router.delete("/alert-rules/{uid}")
async def delete_alert_rule(uid: str, current_user: User = Depends(get_current_user)):
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.delete(
            f"{GRAFANA_URL}/api/v1/provisioning/alert-rules/{uid}",
            headers=_headers(),
        )
    if not r.is_success:
        raise HTTPException(502, f"Grafana error: {r.text[:200]}")
    return {"deleted": uid}


# ── SLA compliance ────────────────────────────────────────────────────────────

@router.get("/sla")
async def get_sla(
    weeks: int = 1,
    current_user: User = Depends(get_current_user),
):
    """
    Compute per-vendor SLA compliance % for:
      • CSSR          ≥ 95 %
      • Drop Call Rate ≤ 1.0 %
    over the last `weeks` calendar weeks.
    """
    from config import get_settings
    from db.influx import influx_client

    settings = get_settings()
    bucket   = settings.influxdb_bucket
    horizon  = weeks * 7

    # Ensure client is initialised and grab the query API
    influx_client._get_client()
    query_api = influx_client._query_api

    SLA_TARGETS = {
        "cssr_pct":           {"op": "gte", "target": 95.0,  "label": "CSSR ≥ 95%"},
        "drop_call_rate_pct": {"op": "lte", "target": 1.0,   "label": "Drop Call Rate ≤ 1%"},
    }

    vendors = ["ericsson", "nokia", "huawei"]
    output  = {}

    for vendor in vendors:
        vendor_out = {}
        for field, meta in SLA_TARGETS.items():
            flux = f"""
from(bucket: "{bucket}")
  |> range(start: -{horizon}d)
  |> filter(fn: (r) => r["_measurement"] == "ran_kpi"
      and r["_field"] == "value"
      and r["kpi_name"] == "{field}"
      and r["vendor"] == "{vendor}")
  |> keep(columns: ["_value"])
"""
            try:
                tables = await asyncio.to_thread(query_api.query, flux)
                values = [
                    r["_value"]
                    for table in tables
                    for r in table.records
                    if r["_value"] is not None
                ]
                if values:
                    target = meta["target"]
                    if meta["op"] == "gte":
                        compliant = sum(1 for v in values if v >= target)
                    else:
                        compliant = sum(1 for v in values if v <= target)
                    pct = round(compliant / len(values) * 100, 1)
                    avg = round(sum(values) / len(values), 2)
                    vendor_out[field] = {
                        "compliance_pct": pct,
                        "avg_value":      avg,
                        "total_samples":  len(values),
                        "compliant_samples": compliant,
                        "target":  target,
                        "label":   meta["label"],
                    }
                else:
                    vendor_out[field] = {
                        "compliance_pct": None,
                        "total_samples":  0,
                        "target":  meta["target"],
                        "label":   meta["label"],
                    }
            except Exception as exc:
                logger.warning("SLA query failed vendor=%s field=%s: %s", vendor, field, exc)
                vendor_out[field] = {
                    "compliance_pct": None,
                    "total_samples":  0,
                    "target":  meta["target"],
                    "label":   meta["label"],
                }
        output[vendor] = vendor_out

    return {
        "vendors":     output,
        "weeks":       weeks,
        "computed_at": datetime.datetime.utcnow().isoformat() + "Z",
    }
