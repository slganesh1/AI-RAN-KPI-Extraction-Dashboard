"""
RCA API v1 — Root Cause Analysis

Three analysis modes:
  POST /analyze        — full LLM-enhanced RCA (slow path, LangGraph pipeline)
  POST /correlate      — rule + ML + KPI graph only (fast path, no LLM)
  POST /topology       — topology-aware cascade RCA (cell → cluster → transport → core)
  GET  /topology/graph — serialized network topology for frontend visualization
  GET  /topology/risk  — infrastructure risk map (heatmap data)
  GET  /rules          — list all correlation rules
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from typing import Optional

from api.auth import get_current_user, User
from agents.rca_agent import run_rca
from services.kpi_service import kpi_service

router = APIRouter()


class RCARequest(BaseModel):
    cell_id:      str
    vendor:       str
    kpi_snapshot: Optional[dict] = None
    llm_provider: Optional[str] = None


class TopologyRCARequest(BaseModel):
    cell_id:            str
    vendor:             str
    kpi_snapshot:       Optional[dict] = None
    neighbor_snapshots: Optional[dict[str, dict]] = None  # {cell_id: kpi_dict}
    include_risk_map:   bool = False


# ── Full LLM RCA ──────────────────────────────────────────────────────────────

@router.post("/analyze")
async def trigger_rca(
    request: RCARequest,
    current_user: User = Depends(get_current_user),
):
    """Full RCA pipeline: correlation + ML + KPI graph + topology + LLM explanation."""
    try:
        kpi_snapshot = request.kpi_snapshot
        if not kpi_snapshot:
            kpi_snapshot = await kpi_service.get_snapshot(
                cell_id=request.cell_id,
                vendor=request.vendor,
            )
            if not kpi_snapshot:
                # No live data yet — use an empty snapshot so correlation rules
                # can still fire and the LLM can explain based on the cell context
                kpi_snapshot = {}

        # Run topology RCA alongside the LLM pipeline
        try:
            topology_result = await _run_topology_rca(
                cell_id=request.cell_id,
                vendor=request.vendor,
                kpi_snapshot=kpi_snapshot,
            )
        except Exception as topo_exc:
            topology_result = {"error": str(topo_exc), "is_infrastructure": False}

        report = await run_rca(
            cell_id=request.cell_id,
            vendor=request.vendor,
            kpi_snapshot=kpi_snapshot,
            llm_provider=request.llm_provider,
        )

        # Inject topology findings into the report
        report["topology_rca"] = topology_result

        # Ensure frontend-required fields always exist with safe defaults
        report.setdefault("causal_chain", [])
        report.setdefault("graph_degraded_kpis", [])
        report.setdefault("overall_confidence", 0.0)
        report.setdefault("overall_severity", None)
        report.setdefault("root_cause_kpi", None)
        report.setdefault("ml_anomaly_score", None)
        report.setdefault("triggered", len(report.get("correlation_alerts", [])) > 0)
        report.setdefault("alerts", [])
        report.setdefault("cause_chain", [])
        report.setdefault("evidence", [])
        report.setdefault("recommendations", [])

        return report

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── Fast correlation (no LLM) ─────────────────────────────────────────────────

@router.post("/correlate")
async def run_correlation(
    request: RCARequest,
    current_user: User = Depends(get_current_user),
):
    """Rule + ML + KPI graph + topology — fast path, no LLM call."""
    from correlation.hybrid_engine import hybrid_engine

    kpi_snapshot = request.kpi_snapshot
    if not kpi_snapshot:
        raise HTTPException(status_code=400, detail="kpi_snapshot required for fast correlation")

    result = hybrid_engine.evaluate_full(
        kpi_snapshot=kpi_snapshot,
        cell_id=request.cell_id,
        vendor=request.vendor,
    )

    topology_result = await _run_topology_rca(
        cell_id=request.cell_id,
        vendor=request.vendor,
        kpi_snapshot=kpi_snapshot,
    )

    return {
        "cell_id":             request.cell_id,
        "vendor":              request.vendor,
        "alerts_triggered":    len(result.alerts),
        "alerts":              result.alerts,
        "overall_severity":    result.overall_severity,
        "overall_confidence":  result.overall_confidence,
        "root_cause_kpi":      result.root_cause_kpi,
        "root_cause_category": result.root_cause_category,
        "causal_chain":        result.causal_chain,
        "graph_degraded_kpis": result.graph.degraded_kpis,
        "ml_anomaly_score":    result.ml.anomaly_score if result.ml.available else None,
        "ml_fault_class":      result.ml.fault_class if result.ml.available else None,
        "topology_rca":        topology_result,
    }


# ── Topology RCA ──────────────────────────────────────────────────────────────

@router.post("/topology")
async def topology_rca(
    request: TopologyRCARequest,
    current_user: User = Depends(get_current_user),
):
    """
    Topology-aware cascade RCA.

    Checks whether the degradation in cell_id is isolated or shared across
    neighbors/transport/cluster, indicating an infrastructure-level root cause.
    """
    try:
        kpi_snapshot = request.kpi_snapshot
        if not kpi_snapshot:
            kpi_snapshot = await kpi_service.get_snapshot(
                cell_id=request.cell_id,
                vendor=request.vendor,
            )
            if not kpi_snapshot:
                raise HTTPException(
                    status_code=404,
                    detail=f"No KPI data for cell {request.cell_id}"
                )

        # Fetch neighbor snapshots if not provided
        neighbor_snapshots = request.neighbor_snapshots or {}
        if not neighbor_snapshots:
            neighbor_snapshots = await _fetch_neighbor_snapshots(
                request.cell_id, request.vendor
            )

        result = await _run_topology_rca(
            cell_id=request.cell_id,
            vendor=request.vendor,
            kpi_snapshot=kpi_snapshot,
            neighbor_snapshots=neighbor_snapshots,
        )

        response = {**result}

        if request.include_risk_map:
            response["risk_map"] = await _build_risk_map(
                {request.cell_id: kpi_snapshot, **neighbor_snapshots}
            )

        return response

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/topology/graph")
async def get_topology_graph(
    current_user: User = Depends(get_current_user),
):
    """Return the current network topology as a node/edge graph for visualization."""
    from correlation.network_graph import network_graph
    await _ensure_topology_built()
    return {
        "graph":      network_graph.to_dict(),
        "node_count": network_graph.node_count,
        "edge_count": network_graph.edge_count,
    }


@router.get("/topology/risk")
async def get_topology_risk(
    current_user: User = Depends(get_current_user),
):
    """Infrastructure risk map — which transport/cluster nodes have the most degraded cells."""
    from correlation.network_graph import network_graph
    from correlation.topology_rca import topology_rca_engine

    await _ensure_topology_built()

    try:
        cells = await kpi_service.list_cells()
        snapshots = {}
        for cell in cells[:50]:   # cap at 50 to avoid timeout
            snap = await kpi_service.get_snapshot(
                cell_id=cell["cell_id"],
                vendor=cell.get("vendor", "ericsson"),
            )
            if snap:
                snapshots[cell["cell_id"]] = snap

        risk_map = topology_rca_engine.get_infrastructure_risk_map(snapshots)
        return {"risk_map": risk_map, "cells_analyzed": len(snapshots)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── Rules ────────────────────────────────────────────────────────────────────

@router.get("/rules")
async def list_correlation_rules(current_user: User = Depends(get_current_user)):
    """List all correlation rules."""
    from correlation.hybrid_engine import hybrid_engine
    return {"rules": hybrid_engine.get_rules()}


# ── Internal helpers ──────────────────────────────────────────────────────────

async def _ensure_topology_built() -> None:
    """Lazily build the network graph from live cells if not already populated."""
    from correlation.network_graph import network_graph
    if network_graph.node_count == 0:
        try:
            cells = await kpi_service.list_cells()
            if cells:
                network_graph.build_from_cells(cells)
        except Exception:
            pass  # graph stays empty — topology endpoints gracefully degrade


async def _run_topology_rca(
    cell_id: str,
    vendor: str,
    kpi_snapshot: dict,
    neighbor_snapshots: dict = None,
) -> dict:
    from correlation.topology_rca import topology_rca_engine

    await _ensure_topology_built()
    nb_snaps = neighbor_snapshots or {}

    if not nb_snaps:
        nb_snaps = await _fetch_neighbor_snapshots(cell_id, vendor)

    result = topology_rca_engine.analyze(
        primary_cell=cell_id,
        kpi_snapshot=kpi_snapshot,
        neighbor_snapshots=nb_snaps,
    )
    return {
        "topology_root":      result.topology_root,
        "root_node_type":     result.root_node_type,
        "cascade_score":      result.cascade_score,
        "upstream_path":      result.upstream_path,
        "degraded_siblings":  result.degraded_siblings,
        "total_siblings":     result.total_siblings,
        "neighbors_checked":  result.neighbors_checked,
        "is_infrastructure":  result.is_infrastructure,
        "explanation":        result.explanation,
        "recommendations":    result.recommendations,
    }


async def _fetch_neighbor_snapshots(cell_id: str, vendor: str) -> dict[str, dict]:
    """Fetch KPI snapshots for radio neighbors of cell_id."""
    from correlation.network_graph import network_graph
    snapshots = {}
    neighbors = network_graph.get_neighbors(cell_id)
    for nb in neighbors[:6]:   # cap at 6 neighbors to bound latency
        try:
            snap = await kpi_service.get_snapshot(cell_id=nb, vendor=vendor)
            if snap:
                snapshots[nb] = snap
        except Exception:
            pass
    return snapshots


async def _build_risk_map(cell_snapshots: dict) -> list[dict]:
    from correlation.topology_rca import topology_rca_engine
    return topology_rca_engine.get_infrastructure_risk_map(cell_snapshots)
