"""
Prediction API — KPI forecasting and anomaly scoring
"""

import logging
from fastapi import APIRouter, Depends, Query, HTTPException
from pydantic import BaseModel
from typing import Optional

from api.auth import get_current_user, User
from api.pagination import PageParams, paginate
from services.kpi_service import kpi_service

logger = logging.getLogger(__name__)
router = APIRouter()


class PredictionRequest(BaseModel):
    cell_id: str
    vendor: str
    kpi_name: str
    horizon_hours: int = 24
    llm_provider: Optional[str] = None
    with_insights: bool = False   # False = fast raw Prophet; True = LLM-enriched


@router.post("/forecast")
async def forecast_kpi(
    request: PredictionRequest,
    current_user: User = Depends(get_current_user),
):
    """
    Forecast a KPI for a specific cell.
    Always runs Prophet first; optionally enriches with LLM insights if
    with_insights=True and LLM credentials are configured.
    """
    from ml.trainer import get_forecast

    try:
        result = await get_forecast(
            cell_id=request.cell_id,
            vendor=request.vendor,
            kpi_name=request.kpi_name,
            horizon_hours=request.horizon_hours,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    if request.with_insights:
        try:
            from agents.prediction_agent import run_prediction
            enriched = await run_prediction(
                cell_id=request.cell_id,
                vendor=request.vendor,
                kpi_name=request.kpi_name,
                horizon_hours=request.horizon_hours,
                llm_provider=request.llm_provider,
            )
            result.update({k: v for k, v in enriched.items() if k not in result})
        except Exception as e:
            logger.warning("LLM enrichment skipped (%s) — returning raw Prophet result", e)

    return result


@router.get("/anomaly-score")
async def get_anomaly_score(
    cell_id: str = Query(...),
    vendor: str = Query(...),
    current_user: User = Depends(get_current_user),
):
    """Get current anomaly score for a cell (rule-based, always available)."""
    try:
        kpis = await kpi_service.get_snapshot(cell_id, vendor)
        if not kpis:
            return {
                "cell_id": cell_id, "vendor": vendor,
                "anomaly_score": None, "is_anomaly": False,
                "timestamp": None, "reasons": [],
            }
        score, is_anomaly, reasons = kpi_service.score_anomaly(kpis)
        return {
            "cell_id": cell_id,
            "vendor": vendor,
            "anomaly_score": score,
            "is_anomaly": is_anomaly,
            "reasons": reasons,
            "kpis": kpis,
            "timestamp": __import__("datetime").datetime.utcnow().isoformat(),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/anomaly-scores")
async def get_all_anomaly_scores(
    vendor: Optional[str] = Query(None),
    page: PageParams = Depends(),
    threshold: Optional[float] = Query(None, ge=0.0, le=1.0, description="Min anomaly score filter"),
    current_user: User = Depends(get_current_user),
):
    """Score all cells, optionally filter by threshold, then paginate the full ranked set."""
    try:
        data = await kpi_service.score_all_cells(vendor=vendor, limit=None)
        cell_list: list = data.get("cells", []) if isinstance(data, dict) else list(data)
        total_scored: int = data.get("total_scored", len(cell_list)) if isinstance(data, dict) else len(cell_list)

        if threshold is not None:
            cell_list = [c for c in cell_list if c.get("anomaly_score", 0) >= threshold]

        # Manual pagination (keeps response shape the Alerts tab expects)
        offset = (page.page - 1) * page.page_size
        sliced = cell_list[offset: offset + page.page_size]
        return {
            "cells":        sliced,
            "total_scored": total_scored,
            "vendor":       vendor,
            "threshold":    threshold,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/capacity-risk")
async def get_capacity_risk(
    vendor: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
):
    """Get capacity risk assessment — cells approaching PRB saturation."""
    try:
        at_risk = await kpi_service.get_capacity_risk_cells(vendor=vendor)
        return {"cells_at_risk": at_risk, "total": len(at_risk)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
