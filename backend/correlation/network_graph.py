"""
Network Topology Graph — Cell → Cluster → Transport → Core

Models the physical/logical network hierarchy as a directed graph so that
topology-aware RCA can detect infrastructure-level root causes:

  Cell_A ─x2─► Cell_B        (radio neighbor link)
  Cell_A ────► Cluster_1     (cell belongs to cluster)
  Cell_B ────► Cluster_1
  Cluster_1 ─► Transport_T1  (cluster aggregated at transport node)
  Transport_T1 ──► Core_1    (transport links to core)

When multiple cells attached to the same transport all degrade simultaneously,
the root cause is the transport node — not any individual cell.

The graph is populated in two ways:
  1. Explicitly via add_cell / add_link calls (production with real topology)
  2. Auto-generated from a cell list via build_from_cells (for POC / demo)
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Optional

import networkx as nx


# ── Node / Edge models ─────────────────────────────────────────────────────────

@dataclass
class NetworkNode:
    node_id:   str
    node_type: str        # "cell" | "cluster" | "transport" | "core"
    vendor:    Optional[str] = None
    region:    Optional[str] = None
    metadata:  dict = field(default_factory=dict)


@dataclass
class TopologyEdge:
    source:    str
    target:    str
    link_type: str        # "x2" | "s1" | "cluster" | "transport" | "backhaul"
    weight:    float = 1.0


@dataclass
class TopologyAnalysis:
    """Result of analyzing which topology nodes are implicated in a failure."""
    analyzed_cell:    str
    neighbor_cells:   list[str]
    upstream_path:    list[str]       # cell → cluster → transport → core
    common_ancestor:  Optional[str]   # first shared upstream node across degraded cells
    ancestor_type:    str             # "cell_specific" | "cluster" | "transport" | "core"
    degraded_siblings: list[str]      # neighbors that share the ancestor and are also degraded
    cascade_score:    float           # 0–1: how likely this is an infrastructure cascade
    explanation:      str


# ── NetworkGraph ───────────────────────────────────────────────────────────────

class NetworkGraph:
    """
    Directed multigraph of the RAN network topology.
    Edges point from child → parent (cell → cluster → transport → core).
    X2 neighbor links are undirected (added in both directions).
    """

    NODE_TYPES = ("cell", "cluster", "transport", "core")

    def __init__(self):
        self._g: nx.DiGraph = nx.DiGraph()
        self._nodes: dict[str, NetworkNode] = {}

    # ── Build API ──────────────────────────────────────────────────────────────

    def add_node(
        self,
        node_id:   str,
        node_type: str,
        vendor:    str = None,
        region:    str = None,
        **metadata,
    ) -> None:
        node = NetworkNode(
            node_id=node_id, node_type=node_type,
            vendor=vendor, region=region, metadata=metadata,
        )
        self._nodes[node_id] = node
        self._g.add_node(node_id, **{
            "node_type": node_type,
            "vendor":    vendor or "",
            "region":    region or "",
        })

    def add_link(
        self,
        source:    str,
        target:    str,
        link_type: str = "cluster",
        weight:    float = 1.0,
        bidirectional: bool = False,
    ) -> None:
        self._g.add_edge(source, target, link_type=link_type, weight=weight)
        if bidirectional:
            self._g.add_edge(target, source, link_type=link_type, weight=weight)

    def build_from_cells(self, cells: list[dict]) -> None:
        """
        Auto-build a plausible topology from a flat cell list.

        Topology constructed:
          - One core node
          - One transport node per region
          - One cluster per unique (region, cluster) pair
          - Each cell attached to its cluster
          - Nearest-neighbor X2 links within each cluster (ring topology)
        """
        self._g.clear()
        self._nodes.clear()

        # Core
        self.add_node("CORE_1", "core")
        self._g.nodes["CORE_1"]["label"] = "Core Network"

        regions   = {}   # region → transport_id
        clusters  = {}   # (region, cluster) → cluster_id

        for cell in cells:
            cell_id = cell.get("cell_id", "")
            vendor  = cell.get("vendor", "")
            region  = cell.get("region", "region_0")
            cluster = cell.get("cluster", "cluster_A")

            # Transport node per region
            t_id = f"TRANSPORT_{region.upper()}"
            if t_id not in regions:
                self.add_node(t_id, "transport", region=region)
                self.add_link(t_id, "CORE_1", link_type="backhaul", weight=1.0)
                regions[region] = t_id

            # Cluster node per (region, cluster)
            c_id = f"CLUSTER_{region.upper()}_{cluster.upper()}"
            if c_id not in clusters:
                self.add_node(c_id, "cluster", region=region)
                self.add_link(c_id, t_id, link_type="transport", weight=1.0)
                clusters[(region, cluster)] = c_id

            # Cell node
            self.add_node(cell_id, "cell", vendor=vendor, region=region,
                          cluster=cluster)
            cluster_id = clusters[(region, cluster)]
            self.add_link(cell_id, cluster_id, link_type="s1", weight=1.0)

        # Add X2 radio neighbor links within each cluster (circular ring)
        for (region, cluster), c_id in clusters.items():
            members = [
                n for n, d in self._g.nodes(data=True)
                if d.get("node_type") == "cell"
                and self._g.nodes[n].get("region") == region
            ]
            # filter to this cluster
            members = [
                m for m in members
                if self._nodes.get(m) and self._nodes[m].metadata.get("cluster") == cluster
                   or (self._nodes.get(m) and
                       self._nodes[m].metadata == {}
                       and cluster == "cluster_A")
            ]
            # Re-derive using actual cell metadata
            members = [
                cell["cell_id"]
                for cell in cells
                if cell.get("region") == region and cell.get("cluster") == cluster
            ]
            for i, cell_a in enumerate(members):
                cell_b = members[(i + 1) % len(members)]
                if cell_a != cell_b:
                    self.add_link(cell_a, cell_b, link_type="x2",
                                  weight=0.8, bidirectional=True)

    def load_topology_json(self, path: str) -> None:
        """Load topology from a JSON file (see data/topology.json schema)."""
        if not os.path.exists(path):
            return
        with open(path) as f:
            topo = json.load(f)
        for n in topo.get("nodes", []):
            self.add_node(**n)
        for e in topo.get("edges", []):
            self.add_link(**e)

    # ── Query API ──────────────────────────────────────────────────────────────

    def get_neighbors(self, cell_id: str) -> list[str]:
        """Return radio neighbor cells (X2 links)."""
        if cell_id not in self._g:
            return []
        return [
            nb for nb in self._g.neighbors(cell_id)
            if self._g.edges[cell_id, nb].get("link_type") == "x2"
        ]

    def get_upstream_path(self, cell_id: str) -> list[str]:
        """
        Return the path from cell to core following non-X2 upward edges:
        [cell_id, cluster_id, transport_id, core_id]
        """
        if cell_id not in self._g:
            return [cell_id]

        path = [cell_id]
        current = cell_id
        visited = {cell_id}

        for _ in range(10):  # max depth guard
            next_node = None
            for nb in self._g.neighbors(current):
                link_type = self._g.edges[current, nb].get("link_type", "")
                nb_type   = self._g.nodes[nb].get("node_type", "")
                if link_type != "x2" and nb not in visited:
                    # Pick the highest-tier node we can reach
                    tier = {"cell": 0, "cluster": 1, "transport": 2, "core": 3}
                    if next_node is None or tier.get(nb_type, 0) > tier.get(
                        self._g.nodes[next_node].get("node_type", ""), 0
                    ):
                        next_node = nb
            if next_node is None:
                break
            path.append(next_node)
            visited.add(next_node)
            current = next_node
            if self._g.nodes[current].get("node_type") == "core":
                break

        return path

    def get_cells_under(self, node_id: str) -> list[str]:
        """
        Return all cell nodes that are downstream of (i.e., depend on) node_id.
        Uses reverse-edge traversal.
        """
        if node_id not in self._g:
            return []
        rev = self._g.reverse(copy=False)
        descendants = nx.descendants(rev, node_id)
        return [
            n for n in descendants
            if self._g.nodes[n].get("node_type") == "cell"
        ]

    def get_all_cells(self) -> list[str]:
        return [
            n for n, d in self._g.nodes(data=True)
            if d.get("node_type") == "cell"
        ]

    def betweenness_centrality(self) -> dict[str, float]:
        """Compute betweenness centrality — high score = key infrastructure node."""
        try:
            return nx.betweenness_centrality(self._g, normalized=True)
        except Exception:
            return {}

    def node_info(self, node_id: str) -> Optional[NetworkNode]:
        return self._nodes.get(node_id)

    def has_node(self, node_id: str) -> bool:
        return node_id in self._g

    @property
    def node_count(self) -> int:
        return self._g.number_of_nodes()

    @property
    def edge_count(self) -> int:
        return self._g.number_of_edges()

    def to_dict(self) -> dict:
        """Serialise graph for API responses."""
        nodes = []
        for n, d in self._g.nodes(data=True):
            nodes.append({"id": n, **d})
        edges = []
        for u, v, d in self._g.edges(data=True):
            edges.append({"source": u, "target": v, **d})
        return {"nodes": nodes, "edges": edges}


# ── Singleton (rebuilt when topology changes) ──────────────────────────────────

network_graph = NetworkGraph()
