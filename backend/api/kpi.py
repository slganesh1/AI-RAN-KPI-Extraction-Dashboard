"""
KPI Query API v1 — query normalized KPIs from InfluxDB.

All responses are wrapped by ResponseWrapperMiddleware into:
  {"status": "success", "data": <payload>, "error": null, ...}

Endpoints return plain dicts; the middleware handles the envelope.
"""

from fastapi import APIRouter, Depends, Query, HTTPException
from typing import Optional

from api.auth import get_current_user, User
from api.pagination import PageParams, CellFilters, paginate
from api.schemas import (
    KpiListOut, CellListOut, KpiSnapshotOut, TimeseriesOut,
    NetworkSummaryOut, VendorCompareOut, WorstCellsOut,
)
from normalization.vendor_mapper import vendor_mapper
from services.kpi_service import kpi_service

router = APIRouter()


@router.get("/list", response_model=KpiListOut)
async def list_kpis(
    category: Optional[str] = Query(
        None, description="mobility|coverage|capacity|reliability|qoe"
    ),
    current_user: User = Depends(get_current_user),
):
    """List all available KPIs with metadata."""
    kpis = vendor_mapper.list_kpis(category=category)
    return {"kpis": kpis, "total": len(kpis), "category_filter": category}


@router.get("/cells", response_model=CellListOut)
async def list_cells(
    filters: CellFilters = Depends(),
    page: PageParams = Depends(),
    sort_by: str = Query("cell_id", description="cell_id|vendor|last_seen"),
    current_user: User = Depends(get_current_user),
):
    """
    List all cells with their latest status.
    Supports vendor/region/cluster/cell_id filters and pagination.
    """
    try:
        cells = await kpi_service.list_cells(vendor=filters.vendor)
        filtered = filters.apply(cells)

        # Sort
        filtered.sort(
            key=lambda c: str(c.get(sort_by, c.get("cell_id", ""))),
        )

        result = paginate(filtered, page)
        return {**result, "filters": filters.as_dict(), "sort_by": sort_by}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/snapshot", response_model=KpiSnapshotOut)
async def get_kpi_snapshot(
    cell_id: str = Query(..., description="Cell identifier"),
    vendor: str  = Query(..., description="ericsson|nokia|huawei"),
    current_user: User = Depends(get_current_user),
):
    """Get latest KPI snapshot for a cell (Redis-cached, TTL 60 s)."""
    try:
        data = await kpi_service.get_snapshot(cell_id, vendor)
        if not data:
            raise HTTPException(
                status_code=404, detail=f"No KPI data found for cell {cell_id}"
            )
        thresholds = {
            kpi: vendor_mapper.get_thresholds(kpi)
            for kpi in data
        }
        return {
            "cell_id":    cell_id,
            "vendor":     vendor,
            "kpis":       data,
            "thresholds": thresholds,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/timeseries", response_model=TimeseriesOut)
async def get_kpi_timeseries(
    cell_id:  str = Query(...),
    kpi_name: str = Query(..., description="rsrp_dbm|sinr_db|prb_utilization_pct|…"),
    vendor:   str = Query(...),
    hours:    int = Query(24, ge=1, le=168, description="Look-back window (1–168 h)"),
    page:     PageParams = Depends(),
    current_user: User = Depends(get_current_user),
):
    """
    Time-series data for a specific KPI, paginated by data points.
    Default page_size=20 returns 20 time points per page.
    """
    try:
        series = await kpi_service.get_timeseries(cell_id, kpi_name, vendor, hours)
        meta   = vendor_mapper.get_thresholds(kpi_name)

        # Paginate the time-series points
        paged = paginate(series, page)
        return {
            "cell_id":    cell_id,
            "kpi_name":   kpi_name,
            "vendor":     vendor,
            "hours":      hours,
            "unit":       meta.get("unit"),
            "thresholds": meta,
            **paged,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/summary", response_model=NetworkSummaryOut, response_model_exclude_unset=True)
async def get_network_summary(
    vendor: Optional[str] = Query(None, description="Filter by vendor"),
    current_user: User = Depends(get_current_user),
):
    """High-level network KPI summary (Redis-cached, TTL 60 s)."""
    try:
        summary = await kpi_service.get_network_summary()
        # Apply vendor filter client-side on the returned vendors dict
        if vendor and summary.get("vendors"):
            summary = {**summary, "vendors": {vendor: summary["vendors"].get(vendor, {})}}
        return summary
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/vendor-compare", response_model=VendorCompareOut)
async def compare_vendors(
    kpi_name: str = Query(...),
    hours:    int = Query(24, ge=1, le=168),
    current_user: User = Depends(get_current_user),
):
    """Compare a KPI across all vendors over the specified time window."""
    try:
        vendors = await kpi_service.get_vendor_compare(kpi_name, hours)
        meta    = vendor_mapper.get_thresholds(kpi_name)
        return {
            "kpi_name":   kpi_name,
            "unit":       meta.get("unit"),
            "direction":  meta.get("direction"),
            "thresholds": meta,
            "hours":      hours,
            "vendors":    vendors,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/worst-cells", response_model=WorstCellsOut)
async def get_worst_cells(
    filters:  CellFilters = Depends(),
    limit:    int = Query(10, ge=1, le=50, description="Number of worst cells to return"),
    kpi_name: Optional[str] = Query(None, description="Rank by this KPI (default: composite score)"),
    current_user: User = Depends(get_current_user),
):
    """Return the worst-performing cells ranked by KPI degradation."""
    try:
        kpi = kpi_name or "sinr_db"
        cells = await kpi_service.get_worst_cells(kpi_name=kpi, limit=limit)
        filtered = filters.apply(cells)
        return {
            "cells":   filtered,
            "total":   len(filtered),
            "filters": filters.as_dict(),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
