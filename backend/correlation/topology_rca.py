"""
Topology-Aware RCA Engine

Extends KPI-level causal analysis with network topology context.

Core insight:
  If Cell_A is degrading AND its neighbors (sharing the same transport node)
  are ALSO degrading, the root cause is NOT Cell_A — it's the shared
  upstream infrastructure (transport/cluster/core).

Algorithm:
  1. Get upstream path for the primary cell: cell → cluster → transport → core
  2. For each upstream node, find sibling cells (all cells under that node)
  3. Check what fraction of siblings are degraded
  4. The highest upstream node where ≥ SIBLING_THRESHOLD siblings are degraded
     is the topology root cause
  5. Assign cascade_score = degraded_siblings / total_siblings at that node

Output enriches the HybridResult with topology_rca field.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from correlation.network_graph import NetworkGraph, TopologyAnalysis, network_graph
from observability.logging_config import get_logger

logger = get_logger(__name__)

# Fraction of siblings that must be degraded to implicate a shared upstream node
_SIBLING_THRESHOLD = 0.4

# Score contribution weights
_TYPE_SEVERITY = {"core": 1.0, "transport": 0.85, "cluster": 0.65, "cell": 0.3}


@dataclass
class TopologyRCAResult:
    primary_cell:      str
    topology_root:     Optional[str]    # node ID of the root cause (may be None)
    root_node_type:    str              # "cell_specific" | "cluster" | "transport" | "core"
    cascade_score:     float            # 0–1: confidence that this is a cascade failure
    upstream_path:     list[str]        # cell → cluster → transport → core
    degraded_siblings: list[str]        # other cells that share the root and are degraded
    total_siblings:    int              # total cells that share the root
    neighbors_checked: list[str]        # immediate radio neighbors examined
    is_infrastructure: bool             # True when root is upstream of the cell
    explanation:       str
    recommendations:   list[str] = field(default_factory=list)


class TopologyRCAEngine:
    """
    Given a primary cell, its KPI snapshot, and snapshots for neighboring cells,
    determine whether the failure is cell-specific or caused by shared
    upstream infrastructure.
    """

    def __init__(self, graph: NetworkGraph = None):
        self._graph = graph or network_graph

    def analyze(
        self,
        primary_cell: str,
        kpi_snapshot: dict,
        neighbor_snapshots: dict[str, dict],
        degraded_threshold_fn=None,
    ) -> TopologyRCAResult:
        """
        Parameters
        ----------
        primary_cell        : cell being investigated
        kpi_snapshot        : KPI values for the primary cell
        neighbor_snapshots  : {cell_id: kpi_snapshot} for neighbor cells
        degraded_threshold_fn : callable(cell_id, snapshot) → bool
                               Defaults to internal heuristic (anomaly_score-like)
        """
        if degraded_threshold_fn is None:
            degraded_threshold_fn = _default_degraded

        # All cells we know are degraded (primary + any degraded neighbors)
        degraded_cells = {primary_cell}
        for cell_id, snap in neighbor_snapshots.items():
            if degraded_threshold_fn(cell_id, snap):
                degraded_cells.add(cell_id)

        neighbors = self._graph.get_neighbors(primary_cell)
        upstream  = self._graph.get_upstream_path(primary_cell)

        # Walk upstream looking for the shared failure point
        for node_id in upstream[1:]:   # skip the cell itself
            node_type = (
                self._graph._g.nodes[node_id].get("node_type", "unknown")
                if self._graph.has_node(node_id) else "unknown"
            )
            sibling_cells = self._graph.get_cells_under(node_id)

            if not sibling_cells:
                continue

            degraded_here = [c for c in sibling_cells if c in degraded_cells]
            fraction      = len(degraded_here) / len(sibling_cells)

            if fraction >= _SIBLING_THRESHOLD:
                score = fraction * _TYPE_SEVERITY.get(node_type, 0.5)
                expl  = (
                    f"{len(degraded_here)} of {len(sibling_cells)} cells under "
                    f"{node_id} ({node_type}) are degraded ({fraction:.0%}). "
                    f"Root cause is likely at the {node_type} level, not cell-specific."
                )
                return TopologyRCAResult(
                    primary_cell=primary_cell,
                    topology_root=node_id,
                    root_node_type=node_type,
                    cascade_score=round(score, 3),
                    upstream_path=upstream,
                    degraded_siblings=[c for c in degraded_here if c != primary_cell],
                    total_siblings=len(sibling_cells),
                    neighbors_checked=neighbors,
                    is_infrastructure=True,
                    explanation=expl,
                    recommendations=_infrastructure_recommendations(node_type, node_id),
                )

        # No upstream shared point found — cell-specific issue
        expl = (
            f"No shared upstream failure detected. "
            f"Checked {len(upstream) - 1} upstream node(s) and "
            f"{len(neighbors)} radio neighbor(s). "
            f"Degradation is isolated to {primary_cell}."
        )
        return TopologyRCAResult(
            primary_cell=primary_cell,
            topology_root=None,
            root_node_type="cell_specific",
            cascade_score=0.0,
            upstream_path=upstream,
            degraded_siblings=[],
            total_siblings=0,
            neighbors_checked=neighbors,
            is_infrastructure=False,
            explanation=expl,
            recommendations=[
                f"Investigate cell-specific RF conditions on {primary_cell}",
                "Check for hardware faults, antenna tilt, or local interference",
                "Compare KPIs with historical baseline for this cell",
            ],
        )

    def get_infrastructure_risk_map(
        self,
        cell_snapshots: dict[str, dict],
        degraded_fn=None,
    ) -> list[dict]:
        """
        Scan all transport and cluster nodes and return risk scores.
        Useful for a "network health heatmap" view.
        """
        if degraded_fn is None:
            degraded_fn = _default_degraded

        degraded_cells = {
            cell_id for cell_id, snap in cell_snapshots.items()
            if degraded_fn(cell_id, snap)
        }

        risk_map = []
        for node_id, data in self._graph._g.nodes(data=True):
            node_type = data.get("node_type", "")
            if node_type not in ("cluster", "transport", "core"):
                continue

            siblings = self._graph.get_cells_under(node_id)
            if not siblings:
                continue

            degraded_here = [c for c in siblings if c in degraded_cells]
            fraction      = len(degraded_here) / len(siblings)
            risk_map.append({
                "node_id":        node_id,
                "node_type":      node_type,
                "total_cells":    len(siblings),
                "degraded_cells": len(degraded_here),
                "risk_fraction":  round(fraction, 3),
                "risk_score":     round(fraction * _TYPE_SEVERITY.get(node_type, 0.5), 3),
                "affected_cells": degraded_here,
            })

        return sorted(risk_map, key=lambda x: x["risk_score"], reverse=True)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _default_degraded(cell_id: str, snapshot: dict) -> bool:
    """
    Simple threshold-based degradation check (no ML required).
    Returns True if any critical KPI is beyond its warning threshold.
    """
    checks = [
        ("sinr_db",             "higher", 5.0),
        ("rsrp_dbm",            "higher", -100.0),
        ("prb_utilization_pct", "lower",  70.0),
        ("bler_pct",            "lower",  10.0),
        ("drop_call_rate_pct",  "lower",  0.5),
        ("cssr_pct",            "higher", 98.0),
    ]
    for kpi, direction, threshold in checks:
        val = snapshot.get(kpi)
        if val is None:
            continue
        if direction == "higher" and val < threshold:
            return True
        if direction == "lower" and val > threshold:
            return True
    return False


def _infrastructure_recommendations(node_type: str, node_id: str) -> list[str]:
    if node_type == "transport":
        return [
            f"Check transport node {node_id} for link congestion or hardware fault",
            "Review backhaul utilization and latency metrics",
            "Engage transport team for physical layer investigation",
            "Consider traffic rerouting if redundant path available",
        ]
    if node_type == "cluster":
        return [
            f"Investigate cluster aggregation node {node_id}",
            "Check inter-cluster signaling and S1 interface",
            "Review cluster-level configuration for recent changes",
        ]
    if node_type == "core":
        return [
            "Escalate to core network team — possible MME/SGW issue",
            "Check S1-MME interface availability",
            "Review core capacity and signaling load",
        ]
    return [f"Investigate shared node {node_id}"]


# Singleton
topology_rca_engine = TopologyRCAEngine()
