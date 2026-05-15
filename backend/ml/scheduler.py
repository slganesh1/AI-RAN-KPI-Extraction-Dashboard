"""
Scheduler — two jobs:
  1. Daily batch ML training at 02:00 UTC
  2. Live KPI data generation every 5 minutes (keeps Grafana/dashboards fresh)
"""

import asyncio
import logging
from datetime import datetime
from typing import Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

logger = logging.getLogger(__name__)

_scheduler: Optional[AsyncIOScheduler] = None
_last_run: Optional[dict] = None
_running_now: bool = False

# Live-data job state
_last_live_run: Optional[dict] = None
_live_running: bool = False


async def _training_job():
    global _last_run, _running_now
    if _running_now:
        logger.warning("Training job already running, skipping this trigger")
        return

    _running_now = True
    logger.info(f"[Scheduler] Daily training job started at {datetime.utcnow().isoformat()}")
    try:
        from ml.trainer import run_daily_training
        result = await run_daily_training()
        _last_run = result
        logger.info(f"[Scheduler] Training complete: {result.get('status')}")
    except Exception as e:
        logger.error(f"[Scheduler] Training failed: {e}")
        _last_run = {"status": "failed", "error": str(e), "ran_at": datetime.utcnow().isoformat()}
    finally:
        _running_now = False


async def _live_data_job():
    """Generate one cycle of synthetic KPI data every 5 minutes."""
    global _last_live_run, _live_running
    if _live_running:
        return
    _live_running = True
    try:
        import random
        from datetime import timezone
        from db.influx import influx_client
        from db.postgres import pg_client
        from correlation.rule_engine import rule_engine

        VENDORS = ["ericsson", "nokia", "huawei"]
        CELLS = [f"CELL_{i:03d}" for i in range(1, 11)]
        now = datetime.now(timezone.utc)

        # Vary the random seed based on time so values evolve realistically
        minute_bucket = int(now.timestamp() // 300)

        all_records = []
        for vendor in VENDORS:
            for cell_id in CELLS:
                # Each cell has a "personality" — a small persistent bias
                cell_num = int(cell_id.split("_")[1])
                rng = random.Random(minute_bucket * 1000 + cell_num + hash(vendor) % 1000)

                kpis = {
                    "rsrp_dbm":                  round(rng.gauss(-88 + cell_num * 0.5, 6), 2),
                    "sinr_db":                   round(rng.gauss(8 - (cell_num % 3), 4), 2),
                    "prb_utilization_pct":        round(min(100, max(0, rng.gauss(50 + cell_num * 2, 18))), 2),
                    "bler_pct":                  round(max(0, rng.gauss(5, 3)), 2),
                    "harq_retx_rate_pct":         round(max(0, rng.gauss(10, 5)), 2),
                    "rlc_retx_rate_pct":          round(max(0, rng.gauss(0.5, 0.3)), 3),
                    "handover_failure_rate":      round(max(0, rng.gauss(2, 1.5)), 2),
                    "handover_latency_ms":        round(max(0, rng.gauss(35, 10)), 1),
                    "cssr_pct":                  round(min(100, max(0, rng.gauss(99, 1))), 2),
                    "drop_call_rate_pct":         round(max(0, rng.gauss(0.3, 0.2)), 3),
                    "user_throughput_dl_mbps":    round(max(0, rng.gauss(40, 15)), 2),
                    "spectral_efficiency_bps_hz": round(max(0, rng.gauss(3.2, 0.5)), 3),
                    "cell_availability_pct":      round(min(100, max(0, rng.gauss(99.8, 0.1))), 3),
                    "volte_mos_score":            round(min(5, max(1, rng.gauss(4.0, 0.4))), 2),
                    "video_buffering_rate_pct":   round(max(0, rng.gauss(0.8, 0.5)), 3),
                }
                all_records.append({"cell_id": cell_id, "vendor": vendor,
                                     "timestamp": now.isoformat(), "kpis": kpis})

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

        _last_live_run = {
            "ran_at": now.isoformat(),
            "points_written": total_points,
            "alerts_generated": len(all_alerts),
        }
        logger.info(f"[LiveData] Wrote {total_points} points, {len(all_alerts)} alerts")
    except Exception as e:
        logger.error(f"[LiveData] Job failed: {e}")
        _last_live_run = {"ran_at": datetime.utcnow().isoformat(), "error": str(e)}
    finally:
        _live_running = False


def start_scheduler():
    global _scheduler
    _scheduler = AsyncIOScheduler(timezone="UTC")

    # Daily ML training at 02:00 UTC
    _scheduler.add_job(
        _training_job,
        trigger=CronTrigger(hour=2, minute=0),
        id="daily_training",
        name="Daily RAN KPI Model Training",
        replace_existing=True,
    )

    # Live KPI data every 5 minutes
    _scheduler.add_job(
        _live_data_job,
        trigger=IntervalTrigger(minutes=5),
        id="live_data",
        name="Live KPI Data Generation",
        replace_existing=True,
        next_run_time=datetime.utcnow(),  # run immediately on startup
    )

    _scheduler.start()
    logger.info("[Scheduler] Started — training @ 02:00 UTC, live data every 5 min")


def get_scheduler():
    """Return the running scheduler instance (for dynamic job management)."""
    return _scheduler


def stop_scheduler():
    global _scheduler
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
        logger.info("[Scheduler] Stopped")


async def trigger_manual_training() -> dict:
    """Trigger training immediately (for API/admin use)."""
    asyncio.create_task(_training_job())
    return {
        "status": "triggered",
        "message": "Training job started in background",
        "triggered_at": datetime.utcnow().isoformat(),
    }


def get_scheduler_status() -> dict:
    global _scheduler, _last_run, _running_now, _last_live_run, _live_running
    next_training = next_live = None
    if _scheduler and _scheduler.running:
        job = _scheduler.get_job("daily_training")
        if job and job.next_run_time:
            next_training = job.next_run_time.isoformat()
        job = _scheduler.get_job("live_data")
        if job and job.next_run_time:
            next_live = job.next_run_time.isoformat()

    return {
        "scheduler_running": bool(_scheduler and _scheduler.running),
        "training_in_progress": _running_now,
        "next_training_utc": next_training,
        "last_training_run": _last_run,
        "live_data": {
            "running": _live_running,
            "next_run_utc": next_live,
            "last_run": _last_live_run,
            "interval_minutes": 5,
        },
    }


def set_live_data_interval(minutes: int):
    """Change the live data generation interval at runtime."""
    global _scheduler
    if _scheduler and _scheduler.running:
        _scheduler.reschedule_job(
            "live_data",
            trigger=IntervalTrigger(minutes=minutes),
        )
        logger.info(f"[LiveData] Interval changed to {minutes} minutes")
