"""
Data Ingestion API — file upload (CSV/XML), live generation, and Kafka stream trigger
"""

import io
import random
import math
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from typing import Optional
from api.auth import get_current_user, User

router = APIRouter()


@router.post("/generate-live")
async def generate_live(current_user: User = Depends(get_current_user)):
    """Generate one cycle of synthetic live KPI data for all vendors and write to InfluxDB."""
    from db.influx import influx_client
    from db.postgres import pg_client
    from correlation.rule_engine import rule_engine

    VENDORS = ["ericsson", "nokia", "huawei"]
    CELLS = [f"CELL_{i:03d}" for i in range(1, 11)]
    now = datetime.now(timezone.utc)

    all_records = []
    for vendor in VENDORS:
        for cell_id in CELLS:
            kpis = {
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
            all_records.append({
                "cell_id": cell_id,
                "vendor": vendor,
                "timestamp": now.isoformat(),
                "kpis": kpis,
            })

    total_points = 0
    all_alerts = []
    for vendor in VENDORS:
        vendor_records = [r for r in all_records if r["vendor"] == vendor]
        written = await influx_client.write_normalized_records(vendor_records, vendor)
        total_points += written
        for rec in vendor_records:
            alerts = rule_engine.evaluate(rec["kpis"], rec["cell_id"], vendor)
            all_alerts.extend(alerts)

    if all_alerts:
        await pg_client.save_alerts(all_alerts)

    return {
        "status": "success",
        "timestamp": now.isoformat(),
        "vendors": VENDORS,
        "cells_per_vendor": len(CELLS),
        "points_written": total_points,
        "alerts_generated": len(all_alerts),
    }


@router.post("/live-agent/start")
async def start_live_agent(
    interval_seconds: int = 60,
    current_user: User = Depends(get_current_user),
):
    """Start the persistent live-traffic agent on the backend (survives tab changes)."""
    from ml.scheduler import get_scheduler
    scheduler = get_scheduler()
    if scheduler.get_job("live_traffic_agent"):
        return {"status": "already_running", "interval_seconds": interval_seconds}
    scheduler.add_job(
        _live_agent_tick,
        trigger="interval",
        seconds=interval_seconds,
        id="live_traffic_agent",
        name="Live Traffic Agent",
        replace_existing=True,
    )
    # Run one tick immediately so the user sees data right away
    import asyncio
    asyncio.create_task(_live_agent_tick())
    return {"status": "started", "interval_seconds": interval_seconds}


@router.post("/live-agent/stop")
async def stop_live_agent(current_user: User = Depends(get_current_user)):
    """Stop the persistent live-traffic agent."""
    from ml.scheduler import get_scheduler
    scheduler = get_scheduler()
    if scheduler.get_job("live_traffic_agent"):
        scheduler.remove_job("live_traffic_agent")
        return {"status": "stopped"}
    return {"status": "not_running"}


@router.get("/live-agent/status")
async def live_agent_status(current_user: User = Depends(get_current_user)):
    """Return running state and last result of the live-traffic agent."""
    from ml.scheduler import get_scheduler
    scheduler = get_scheduler()
    job = scheduler.get_job("live_traffic_agent")
    return {
        "running": job is not None,
        "next_run": job.next_run_time.isoformat() if job and job.next_run_time else None,
        "last_result": _live_agent_last_result,
    }


# ── shared state for agent results ───────────────────────────────────────────
_live_agent_last_result: dict = {}


async def _live_agent_tick():
    """One generation cycle — called by scheduler and on-demand."""
    global _live_agent_last_result
    from db.influx import influx_client
    from db.postgres import pg_client
    from correlation.rule_engine import rule_engine
    import random
    from datetime import datetime, timezone

    VENDORS = ["ericsson", "nokia", "huawei"]
    CELLS   = [f"CELL_{i:03d}" for i in range(1, 11)]
    now     = datetime.now(timezone.utc)

    all_records, all_alerts = [], []
    for vendor in VENDORS:
        for cell_id in CELLS:
            kpis = {
                "rsrp_dbm":                    round(random.gauss(-88, 8), 2),
                "sinr_db":                     round(random.gauss(8, 4), 2),
                "prb_utilization_pct":         round(min(100, max(0, random.gauss(55, 20))), 2),
                "bler_pct":                    round(max(0, random.gauss(5, 3)), 2),
                "harq_retx_rate_pct":          round(max(0, random.gauss(10, 5)), 2),
                "rlc_retx_rate_pct":           round(max(0, random.gauss(0.5, 0.3)), 3),
                "handover_failure_rate":       round(max(0, random.gauss(2, 1.5)), 2),
                "handover_latency_ms":         round(max(0, random.gauss(35, 10)), 1),
                "cssr_pct":                    round(min(100, max(0, random.gauss(99, 1))), 2),
                "drop_call_rate_pct":          round(max(0, random.gauss(0.3, 0.2)), 3),
                "user_throughput_dl_mbps":     round(max(0, random.gauss(40, 15)), 2),
                "spectral_efficiency_bps_hz":  round(max(0, random.gauss(3.2, 0.5)), 3),
                "cell_availability_pct":       round(min(100, max(0, random.gauss(99.8, 0.1))), 3),
                "volte_mos_score":             round(min(5, max(1, random.gauss(4.0, 0.4))), 2),
                "video_buffering_rate_pct":    round(max(0, random.gauss(0.8, 0.5)), 3),
            }
            all_records.append({"cell_id": cell_id, "vendor": vendor,
                                 "timestamp": now.isoformat(), "kpis": kpis})

    total_points = 0
    for vendor in VENDORS:
        vendor_recs = [r for r in all_records if r["vendor"] == vendor]
        written = await influx_client.write_normalized_records(vendor_recs, vendor)
        total_points += written
        for rec in vendor_recs:
            alerts = rule_engine.evaluate(rec["kpis"], rec["cell_id"], vendor)
            all_alerts.extend(alerts)

    if all_alerts:
        await pg_client.save_alerts(all_alerts)

    _live_agent_last_result = {
        "ran_at":           now.isoformat(),
        "points_written":   total_points,
        "alerts_generated": len(all_alerts),
    }


@router.post("/upload")
async def upload_file(
    file: UploadFile = File(...),
    vendor: str = Form(..., description="ericsson|nokia|huawei"),
    current_user: User = Depends(get_current_user),
):
    """
    Upload a vendor PM export file (CSV or XML).
    Parses, normalizes, and stores KPIs in InfluxDB.
    """
    if current_user.role not in ("admin", "engineer"):
        raise HTTPException(status_code=403, detail="Insufficient permissions")

    filename = file.filename.lower()
    content = await file.read()

    # Archive raw file to MinIO (non-blocking, optional)
    try:
        from db.minio_client import get_minio_client
        minio = get_minio_client()
        if minio:
            content_type = "application/xml" if filename.endswith(".xml") else "text/csv"
            minio.upload_raw_file(content, file.filename, vendor, content_type)
    except Exception as e:
        pass  # MinIO is optional — continue without archiving

    try:
        if filename.endswith(".xml"):
            from ingestion.xml_parser import EricssomXMLParser
            parser = EricssomXMLParser()
            records = parser.parse(io.BytesIO(content))
        elif filename.endswith(".csv"):
            from ingestion.csv_parser import VendorCSVParser
            parser = VendorCSVParser(vendor=vendor)
            records = parser.parse(io.StringIO(content.decode("utf-8")))
        else:
            raise HTTPException(status_code=400, detail="Unsupported file type. Use .csv or .xml")

        from db.influx import influx_client
        written = await influx_client.write_normalized_records(records, vendor=vendor)

        # Run correlation rules on ingested data
        from correlation.rule_engine import rule_engine
        from db.postgres import pg_client
        all_alerts = []
        for rec in records[-100:]:  # check last 100 records for alerts
            alerts = rule_engine.evaluate(
                kpi_snapshot=rec.get("kpis", {}),
                cell_id=rec.get("cell_id", "UNKNOWN"),
                vendor=vendor,
            )
            all_alerts.extend(alerts)

        if all_alerts:
            await pg_client.save_alerts(all_alerts)

        return {
            "status": "success",
            "filename": file.filename,
            "vendor": vendor,
            "records_processed": len(records),
            "points_written": written,
            "alerts_generated": len(all_alerts),
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Parse error: {str(e)}")


@router.post("/kafka/start")
async def start_kafka_consumer(
    topic: Optional[str] = None,
    current_user: User = Depends(get_current_user),
):
    """Start the Kafka consumer for real-time KPI ingestion."""
    if current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin only")

    try:
        from ingestion.kafka_consumer import kafka_manager
        await kafka_manager.start(topic=topic)
        return {"status": "started", "topic": topic or "default"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/kafka/stop")
async def stop_kafka_consumer(current_user: User = Depends(get_current_user)):
    """Stop the Kafka consumer."""
    if current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin only")
    try:
        from ingestion.kafka_consumer import kafka_manager
        await kafka_manager.stop()
        return {"status": "stopped"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/kafka/status")
async def kafka_status(current_user: User = Depends(get_current_user)):
    """Get Kafka consumer status."""
    try:
        from ingestion.kafka_consumer import kafka_manager
        return kafka_manager.status()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── Demo data seed ─────────────────────────────────────────────────────────────

@router.post("/seed-demo")
async def seed_demo_data(
    body: dict = {},
    current_user: User = Depends(get_current_user),
):
    """
    Inject 7 days of realistic simulated KPI data (15-min intervals) for all cells.
    Returns total points written and elapsed time.
    """
    import time
    import asyncio
    from datetime import timedelta
    from db.influx import influx_client
    from ingestion.kpi_simulator import CELLS, VENDOR_BASELINES, KPI_CONFIG, _check_alert
    from db.postgres import pg_client

    days = int((body or {}).get("days", 7))
    days = max(1, min(days, 14))           # cap at 14 days
    interval_minutes = 15                  # 15-min resolution
    steps = days * 24 * (60 // interval_minutes)  # e.g. 7*24*4 = 672 steps

    started = time.monotonic()
    now = datetime.now(timezone.utc)
    total_points = 0
    total_alerts = 0

    # Pre-compute time offsets (newest last so InfluxDB deduplication is clean)
    timestamps = [
        now - timedelta(minutes=interval_minutes * (steps - 1 - i))
        for i in range(steps)
    ]

    # Per-cell per-kpi drift state (independent random walk per cell)
    import random as _rnd
    cell_drift: dict[str, dict[str, float]] = {}

    BATCH = 50          # flush every N time-steps to keep memory bounded

    for batch_start in range(0, steps, BATCH):
        batch_ts = timestamps[batch_start: batch_start + BATCH]
        records = []

        for ts in batch_ts:
            hour = ts.hour
            # Rush-hour load multiplier (peaks at 08:00 and 19:00)
            load = 1.0 + 0.4 * math.sin(math.pi * (hour - 7) / 12)

            for cell in CELLS:
                vendor   = cell["vendor"]
                cell_id  = cell["cell_id"]
                baseline = VENDOR_BASELINES[vendor]

                if cell_id not in cell_drift:
                    cell_drift[cell_id] = {}

                kpis: dict[str, float] = {}
                for kpi, base in baseline.items():
                    cfg = KPI_CONFIG.get(kpi, {"noise": 1.0, "min": 0.0, "max": 100.0})
                    # Advance drift (slow random walk)
                    drift = cell_drift[cell_id].get(kpi, 0.0)
                    drift += _rnd.gauss(0, cfg["noise"] * 0.08)
                    drift = max(-cfg["noise"] * 1.5, min(cfg["noise"] * 1.5, drift))
                    cell_drift[cell_id][kpi] = drift

                    noise = _rnd.gauss(0, cfg["noise"] * 0.45)
                    if kpi in ("prb_utilization_pct", "active_users"):
                        val = base * load + drift + noise
                    elif kpi in ("user_throughput_dl_mbps", "user_throughput_ul_mbps"):
                        val = base / max(0.5, load * 0.8) + drift + noise
                    else:
                        val = base + drift + noise

                    kpis[kpi] = round(max(cfg["min"], min(cfg["max"], val)), 4)

                records.append({
                    "cell_id":   cell_id,
                    "vendor":    vendor,
                    "timestamp": ts.isoformat(),
                    "kpis":      kpis,
                })

        # Write batch grouped by vendor
        for vendor in ("ericsson", "nokia", "huawei"):
            vendor_recs = [r for r in records if r["vendor"] == vendor]
            if vendor_recs:
                written = await influx_client.write_normalized_records(vendor_recs, vendor)
                total_points += written

        # Yield so the event loop stays responsive
        await asyncio.sleep(0)

    elapsed = round(time.monotonic() - started, 1)

    return {
        "points_written": total_points,
        "cells":          len(CELLS),
        "time_steps":     steps,
        "days":           days,
        "interval_min":   interval_minutes,
        "elapsed_seconds": elapsed,
    }
