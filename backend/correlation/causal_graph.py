"""
KPI Causal Graph — domain knowledge encoded as a directed acyclic graph.

Each edge represents a proven telecom causal relationship:
  (cause_kpi, cause_state, effect_kpi, effect_state, weight)

  cause_state / effect_state: "high" | "low"
  weight: 0.0–1.0 (how strongly the cause produces the effect)

Root cause categories are nodes that have NO incoming causal edges
in the degraded subgraph — they are the "first mover" problems.

Traversal:
  1. Identify which KPIs are degraded (beyond warning threshold)
  2. Walk backwards through the causal graph to find root causes
  3. Assign confidence = product of edge weights along the path
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional

# ── Threshold table (warning level triggers "degraded" state) ─────────────────
# Format: kpi_name → (threshold, direction)
_THRESHOLDS: dict[str, tuple[float, str]] = {
    "rsrp_dbm":                   (-100.0,  "higher_is_better"),
    "sinr_db":                    (5.0,     "higher_is_better"),
    "prb_utilization_pct":        (70.0,    "lower_is_better"),
    "spectral_efficiency_bps_hz": (2.0,     "higher_is_better"),
    "user_throughput_dl_mbps":    (10.0,    "higher_is_better"),
    "cssr_pct":                   (98.0,    "higher_is_better"),
    "drop_call_rate_pct":         (0.5,     "lower_is_better"),
    "cell_availability_pct":      (99.5,    "higher_is_better"),
    "bler_pct":                   (10.0,    "lower_is_better"),
    "harq_retx_rate_pct":         (15.0,    "lower_is_better"),
    "rlc_retx_rate_pct":          (1.0,     "lower_is_better"),
    "handover_failure_rate":      (3.0,     "lower_is_better"),
    "handover_latency_ms":        (50.0,    "lower_is_better"),
    "volte_mos_score":            (3.5,     "higher_is_better"),
    "video_buffering_rate_pct":   (2.0,     "lower_is_better"),
}

# ── Root cause taxonomy ───────────────────────────────────────────────────────
# Maps KPI names to the fault category they indicate when they are ROOT causes
_ROOT_CAUSE_CATEGORY: dict[str, str] = {
    "rsrp_dbm":             "COVERAGE",
    "prb_utilization_pct":  "CONGESTION",
    "cell_availability_pct":"HARDWARE",
    "handover_latency_ms":  "CONFIGURATION",
    "sinr_db":              "INTERFERENCE",   # when it's primary, not derived
}

# ── Causal edges ──────────────────────────────────────────────────────────────
# (cause_kpi, cause_state, effect_kpi, effect_state, weight)
# weight: probability that cause → effect relationship holds
_CAUSAL_EDGES: list[tuple[str, str, str, str, float]] = [
    # ── Coverage degradation chain ────────────────────────────────────────────
    ("rsrp_dbm",              "low",  "sinr_db",                  "low",  0.85),
    ("rsrp_dbm",              "low",  "handover_failure_rate",     "high", 0.70),
    ("rsrp_dbm",              "low",  "harq_retx_rate_pct",        "high", 0.60),

    # ── SINR propagation ──────────────────────────────────────────────────────
    ("sinr_db",               "low",  "bler_pct",                  "high", 0.90),
    ("sinr_db",               "low",  "harq_retx_rate_pct",        "high", 0.85),
    ("sinr_db",               "low",  "spectral_efficiency_bps_hz","low",  0.75),
    ("sinr_db",               "low",  "user_throughput_dl_mbps",   "low",  0.70),
    ("sinr_db",               "low",  "volte_mos_score",           "low",  0.65),

    # ── Congestion chain ──────────────────────────────────────────────────────
    ("prb_utilization_pct",   "high", "sinr_db",                  "low",  0.75),
    ("prb_utilization_pct",   "high", "user_throughput_dl_mbps",  "low",  0.80),
    ("prb_utilization_pct",   "high", "spectral_efficiency_bps_hz","low",  0.65),
    ("prb_utilization_pct",   "high", "handover_latency_ms",      "high", 0.55),

    # ── BLER / HARQ retransmission chain ──────────────────────────────────────
    ("bler_pct",              "high", "rlc_retx_rate_pct",         "high", 0.80),
    ("bler_pct",              "high", "drop_call_rate_pct",        "high", 0.75),
    ("bler_pct",              "high", "volte_mos_score",           "low",  0.70),
    ("bler_pct",              "high", "video_buffering_rate_pct",  "high", 0.65),
    ("harq_retx_rate_pct",    "high", "rlc_retx_rate_pct",         "high", 0.75),
    ("harq_retx_rate_pct",    "high", "user_throughput_dl_mbps",   "low",  0.60),

    # ── RLC / reliability chain ───────────────────────────────────────────────
    ("rlc_retx_rate_pct",     "high", "drop_call_rate_pct",        "high", 0.85),
    ("rlc_retx_rate_pct",     "high", "user_throughput_dl_mbps",   "low",  0.65),
    ("handover_failure_rate", "high", "drop_call_rate_pct",        "high", 0.80),
    ("drop_call_rate_pct",    "high", "cssr_pct",                  "low",  0.90),

    # ── QoE effects ───────────────────────────────────────────────────────────
    ("user_throughput_dl_mbps","low", "video_buffering_rate_pct",  "high", 0.75),
    ("user_throughput_dl_mbps","low", "volte_mos_score",           "low",  0.55),

    # ── Hardware / availability ───────────────────────────────────────────────
    ("cell_availability_pct", "low",  "drop_call_rate_pct",        "high", 0.95),
    ("cell_availability_pct", "low",  "cssr_pct",                  "low",  0.90),

    # ── Handover config issues ────────────────────────────────────────────────
    ("handover_latency_ms",   "high", "handover_failure_rate",     "high", 0.70),
    ("handover_latency_ms",   "high", "drop_call_rate_pct",        "high", 0.60),
]


@dataclass
class CausalNode:
    kpi: str
    value: float
    state: str                  # "high" | "low" | "normal"
    degraded: bool
    threshold: Optional[float]
    direction: str
    deviation_pct: float        # how far beyond threshold (0 = at threshold)


@dataclass
class CausalPath:
    chain: list[str]            # ordered list of KPI names, cause → effect
    weights: list[float]
    confidence: float           # product of edge weights
    root_cause: str
    root_cause_category: str


@dataclass
class GraphAnalysis:
    degraded_kpis: list[str]
    root_causes: list[str]                # KPIs with no degraded predecessors
    causal_paths: list[CausalPath]
    primary_root_cause: Optional[str]
    primary_category: str
    graph_confidence: float
    nodes: dict[str, CausalNode] = field(default_factory=dict)


class KPIGraph:
    """Directed causal graph over canonical KPI fields."""

    def __init__(self):
        # Build forward adjacency: cause → [(effect, cause_state, effect_state, weight)]
        self._fwd: dict[str, list[tuple[str, str, str, float]]] = {}
        # Build backward adjacency: effect → [(cause, cause_state, effect_state, weight)]
        self._bwd: dict[str, list[tuple[str, str, str, float]]] = {}

        for cause, c_state, effect, e_state, w in _CAUSAL_EDGES:
            self._fwd.setdefault(cause, []).append((effect, c_state, e_state, w))
            self._bwd.setdefault(effect, []).append((cause, c_state, e_state, w))

    # ── Public API ─────────────────────────────────────────────────────────────

    def analyze(self, kpi_snapshot: dict) -> GraphAnalysis:
        """
        Analyse a KPI snapshot and return structured causal graph result.
        """
        nodes = self._classify_nodes(kpi_snapshot)
        degraded = [k for k, n in nodes.items() if n.degraded]

        if not degraded:
            return GraphAnalysis(
                degraded_kpis=[],
                root_causes=[],
                causal_paths=[],
                primary_root_cause=None,
                primary_category="NORMAL",
                graph_confidence=1.0,
                nodes=nodes,
            )

        root_causes = self._find_root_causes(degraded, nodes)
        paths = self._trace_paths(root_causes, degraded, nodes)
        primary = self._pick_primary(root_causes, paths, nodes)
        category = _ROOT_CAUSE_CATEGORY.get(primary, "UNKNOWN") if primary else "UNKNOWN"
        confidence = max((p.confidence for p in paths), default=0.5)

        return GraphAnalysis(
            degraded_kpis=degraded,
            root_causes=root_causes,
            causal_paths=paths,
            primary_root_cause=primary,
            primary_category=category,
            graph_confidence=round(confidence, 3),
            nodes=nodes,
        )

    def get_downstream_effects(self, kpi: str) -> list[str]:
        """Return all KPIs that this KPI can causally affect."""
        visited, queue = set(), [kpi]
        while queue:
            cur = queue.pop()
            for effect, *_ in self._fwd.get(cur, []):
                if effect not in visited:
                    visited.add(effect)
                    queue.append(effect)
        return list(visited)

    def get_upstream_causes(self, kpi: str) -> list[str]:
        """Return all KPIs that can causally lead to this KPI degrading."""
        visited, queue = set(), [kpi]
        while queue:
            cur = queue.pop()
            for cause, *_ in self._bwd.get(cur, []):
                if cause not in visited:
                    visited.add(cause)
                    queue.append(cause)
        return list(visited)

    # ── Internal helpers ───────────────────────────────────────────────────────

    def _classify_nodes(self, kpi_snapshot: dict) -> dict[str, CausalNode]:
        nodes: dict[str, CausalNode] = {}
        for kpi, (threshold, direction) in _THRESHOLDS.items():
            value = kpi_snapshot.get(kpi)
            if value is None:
                continue
            if direction == "higher_is_better":
                degraded = value < threshold
                state = "low" if degraded else "normal"
                deviation = max(0, (threshold - value) / (abs(threshold) + 1e-9))
            else:
                degraded = value > threshold
                state = "high" if degraded else "normal"
                deviation = max(0, (value - threshold) / (abs(threshold) + 1e-9))
            nodes[kpi] = CausalNode(
                kpi=kpi, value=value, state=state, degraded=degraded,
                threshold=threshold, direction=direction,
                deviation_pct=round(deviation * 100, 1),
            )
        return nodes

    def _find_root_causes(self, degraded: list[str], nodes: dict[str, CausalNode]) -> list[str]:
        """
        Root cause = degraded KPI whose causal predecessors are NOT all degraded.
        (i.e., it's the first thing going wrong in the chain.)
        """
        degraded_set = set(degraded)
        roots = []
        for kpi in degraded:
            predecessors_in_graph = [c for c, *_ in self._bwd.get(kpi, [])]
            if not predecessors_in_graph:
                # No predecessors at all — definitely a root
                roots.append(kpi)
            else:
                # Degraded predecessors that causally explain this node
                degraded_preds = [c for c in predecessors_in_graph if c in degraded_set]
                if not degraded_preds:
                    # No predecessor is degraded → this KPI originated the issue
                    roots.append(kpi)
        return roots or degraded[:1]  # fallback to most degraded

    def _trace_paths(
        self,
        root_causes: list[str],
        degraded: list[str],
        nodes: dict[str, CausalNode],
    ) -> list[CausalPath]:
        """Trace forward paths from each root cause through degraded KPIs."""
        degraded_set = set(degraded)
        paths: list[CausalPath] = []

        for root in root_causes:
            root_node = nodes.get(root)
            if not root_node:
                continue
            cause_state = root_node.state

            # BFS through degraded nodes
            queue = [(root, cause_state, [root], [1.0])]
            visited_paths: list[tuple[list, list]] = []

            while queue:
                cur, cur_state, chain, weights = queue.pop(0)

                for effect, exp_cause_state, exp_effect_state, w in self._fwd.get(cur, []):
                    if effect not in degraded_set:
                        continue
                    if cur_state != exp_cause_state:
                        continue
                    if effect in chain:
                        continue  # avoid cycles
                    new_chain = chain + [effect]
                    new_weights = weights + [w]
                    visited_paths.append((new_chain, new_weights))
                    queue.append((effect, exp_effect_state, new_chain, new_weights))

            # Pick the longest path from this root
            if visited_paths:
                best = max(visited_paths, key=lambda x: len(x[0]))
                chain, weights_list = best
            else:
                chain, weights_list = [root], [1.0]

            conf = 1.0
            for w in weights_list:
                conf *= w

            category = _ROOT_CAUSE_CATEGORY.get(root, "UNKNOWN")
            paths.append(CausalPath(
                chain=chain,
                weights=weights_list,
                confidence=round(conf, 3),
                root_cause=root,
                root_cause_category=category,
            ))

        return sorted(paths, key=lambda p: p.confidence, reverse=True)

    def _pick_primary(
        self,
        root_causes: list[str],
        paths: list[CausalPath],
        nodes: dict[str, CausalNode],
    ) -> Optional[str]:
        if not root_causes:
            return None
        # Prefer root cause with highest downstream reach + deviation
        def _score(kpi: str) -> float:
            reach = len(self.get_downstream_effects(kpi))
            deviation = nodes[kpi].deviation_pct if kpi in nodes else 0
            path_conf = next(
                (p.confidence for p in paths if p.root_cause == kpi), 0.0
            )
            return reach * 0.4 + deviation * 0.4 + path_conf * 100 * 0.2

        return max(root_causes, key=_score)


# Singleton
kpi_graph = KPIGraph()
