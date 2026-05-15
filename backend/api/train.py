"""
Training Management API — trigger and monitor ML training jobs
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from api.auth import get_current_user, User

router = APIRouter()


@router.post("/trigger")
async def trigger_training(current_user: User = Depends(get_current_user)):
    """Manually trigger daily batch training (admin only)."""
    if current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin only")
    try:
        from ml.scheduler import trigger_manual_training
        result = await trigger_manual_training()
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/status")
async def training_status(current_user: User = Depends(get_current_user)):
    """Get training scheduler status and last run details."""
    from ml.scheduler import get_scheduler_status
    return get_scheduler_status()


@router.post("/live-data/interval")
async def set_live_interval(
    minutes: int,
    current_user: User = Depends(get_current_user),
):
    """Change the live data generation interval (admin only). Min 1, max 60."""
    if current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin only")
    minutes = max(1, min(60, minutes))
    from ml.scheduler import set_live_data_interval
    set_live_data_interval(minutes)
    return {"status": "updated", "interval_minutes": minutes}


@router.get("/mlflow-runs")
async def get_mlflow_runs(
    limit: int = Query(10, ge=1, le=50),
    current_user: User = Depends(get_current_user),
):
    """Fetch recent MLflow training runs from the tracking server."""
    import httpx
    from config import get_settings
    settings = get_settings()

    base = settings.mlflow_tracking_uri.rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            exp_resp = await client.get(
                f"{base}/api/2.0/mlflow/experiments/get-by-name",
                params={"experiment_name": "ran-kpi-anomaly-detection"},
            )
            if exp_resp.status_code != 200:
                return {"runs": [], "note": "No training runs yet — trigger training first"}

            experiment_id = exp_resp.json()["experiment"]["experiment_id"]

            runs_resp = await client.post(
                f"{base}/api/2.0/mlflow/runs/search",
                json={
                    "experiment_ids": [experiment_id],
                    "max_results": limit,
                    "order_by": ["start_time DESC"],
                },
            )
            runs_raw = runs_resp.json().get("runs", [])

        runs = []
        for r in runs_raw:
            info = r.get("info", {})
            metrics = {m["key"]: round(m["value"], 4) for m in r.get("data", {}).get("metrics", [])}
            params  = {p["key"]: p["value"]           for p in r.get("data", {}).get("params",  [])}
            start_ms = info.get("start_time")
            end_ms   = info.get("end_time")
            duration_s = round((end_ms - start_ms) / 1000) if end_ms and start_ms else None
            runs.append({
                "run_id":     info.get("run_id", "")[:8],
                "run_name":   info.get("run_name", ""),
                "status":     info.get("status", ""),
                "started_at": start_ms,
                "duration_s": duration_s,
                "metrics":    metrics,
                "params":     params,
            })

        # Use external URL (port 5001 on host) not internal Docker hostname
        external_url = base.replace("http://mlflow:5000", "http://localhost:5001")
        return {"runs": runs, "experiment_id": experiment_id, "mlflow_url": f"{external_url}/#/experiments/{experiment_id}"}
    except Exception as e:
        return {"runs": [], "error": str(e)}


@router.post("/score-cell")
async def score_cell(
    cell_id: str,
    vendor: str,
    current_user: User = Depends(get_current_user),
):
    """Run real-time anomaly scoring for a specific cell."""
    try:
        from db.influx import influx_client
        from ml.trainer import score_cell_anomaly

        kpi_snapshot = await influx_client.get_latest_snapshot(cell_id=cell_id, vendor=vendor)
        if not kpi_snapshot:
            raise HTTPException(status_code=404, detail=f"No data for {cell_id}")

        result = await score_cell_anomaly(cell_id=cell_id, vendor=vendor, kpi_snapshot=kpi_snapshot)
        return result
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
