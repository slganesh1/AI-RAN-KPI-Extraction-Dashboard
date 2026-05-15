"""
Hybrid Correlation Engine — Rule + ML + Graph-based RCA

Three-layer evaluation pipeline:

  Layer 1 — Static Rules (baseline, deterministic)
    ↓ always runs, fast, interpretable
  Layer 2 — ML Scoring (probabilistic)
    ↓ IsolationForest anomaly score + XGBoost fault classification
    ↓ skipped if models not yet trained (graceful degradation)
  Layer 3 — Causal Graph RCA
    ↓ walks KPI causal DAG to identify root cause
    ↓ assigns causal chain, root_cause_kpi, category

Output of evaluate():
  Same list[dict] format as the original rule_engine so all existing
  callers (Kafka consumer, RCA agent, api/rca) work without changes.
  Each alert dict is enriched with extra fields:
    confidence, ml_agreement, causal_path, root_cause_kpi

evaluate_full() returns structured HybridResult for the RCA agent.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from time import time
from typing import Optional

from correlation.rule_engine import rule_engine
from correlation.causal_graph import kpi_graph, GraphAnalysis
from observability.logging_config import get_logger
from observability.metrics import (
    ALERT_ENGINE_DURATION,
    ALERTS_TRIGGERED_TOTAL,
    ML_ANOMALY_SCORE,
    ML_INFERENCE_DURATION,
)

logger = get_logger(__name__)

# ML fault class labels — must match ml/trainer.py FAULT_CLASSES
_FAULT_CLASSES = {
    0: "NORMAL",
    1: "CONGESTION",
    2: "COVERAGE_ISSUE",
    3: "RADIO_INSTABILITY",
    4: "VOLTE_DEGRADATION",
}

# Map fault class to rule ID for cross-validation
_FAULT_TO_RULE = {
    "CONGESTION":        "CONGESTION",
    "COVERAGE_ISSUE":    "COVERAGE_ISSUE",
    "RADIO_INSTABILITY": "RADIO_INSTABILITY",
    "VOLTE_DEGRADATION": "VOLTE_DEGRADATION",
}


@dataclass
class MLResult:
    available: bool = False
    anomaly_score: float = 0.0
    is_anomaly: bool = False
    fault_class: str = "UNKNOWN"
    fault_confidence: float = 0.0
    class_probabilities: dict = field(default_factory=dict)
    feature_importance: list = field(default_factory=list)


@dataclass
class HybridResult:
    cell_id: str
    vendor: str
    evaluated_at: str

    # Layer 1
    rule_alerts: list[dict]

    # Layer 2
    ml: MLResult

    # Layer 3
    graph: GraphAnalysis

    # Synthesized
    alerts: list[dict]               # merged, ranked, enriched
    overall_severity: Optional[str]
    overall_confidence: float
    root_cause_kpi: Optional[str]
    root_cause_category: str
    causal_chain: list[str]
    triggered: bool


class HybridCorrelationEngine:
    """
    Composes rule evaluation, ML inference, and graph RCA into one
    unified evaluation call. Designed to be a drop-in upgrade for
    CorrelationRuleEngine.
    """

    # ── Public API ─────────────────────────────────────────────────────────────

    def evaluate(
        self,
        kpi_snapshot: dict,
        cell_id: str,
        vendor: str,
    ) -> list[dict]:
        """
        Backward-compatible interface: returns list[dict] alert format.
        Enriches each alert with ML and graph context.
        """
        result = self.evaluate_full(kpi_snapshot, cell_id, vendor)
        return result.alerts

    def evaluate_full(
        self,
        kpi_snapshot: dict,
        cell_id: str,
        vendor: str,
    ) -> HybridResult:
        """Full structured evaluation result with all three layers."""
        _t0 = time()
        now = datetime.utcnow().isoformat()

        # ── Layer 1: Static rules ─────────────────────────────────────────────
        rule_alerts = rule_engine.evaluate(kpi_snapshot, cell_id, vendor)

        # ── Layer 2: ML inference ─────────────────────────────────────────────
        _ml_t0 = time()
        ml = self._run_ml(kpi_snapshot, vendor)
        ML_INFERENCE_DURATION.labels(model_type="hybrid_ml").observe(time() - _ml_t0)
        if ml.available:
            ML_ANOMALY_SCORE.labels(vendor=vendor).observe(ml.anomaly_score)

        # ── Layer 3: Graph RCA ────────────────────────────────────────────────
        graph = kpi_graph.analyze(kpi_snapshot)

        # ── Synthesise ────────────────────────────────────────────────────────
        alerts = self._build_alerts(rule_alerts, ml, graph, cell_id, vendor)
        severity = self._top_severity(alerts)
        confidence = self._overall_confidence(rule_alerts, ml, graph)
        chain = graph.causal_paths[0].chain if graph.causal_paths else []

        # ── Metrics ───────────────────────────────────────────────────────────
        ALERT_ENGINE_DURATION.observe(time() - _t0)
        for alert in alerts:
            ALERTS_TRIGGERED_TOTAL.labels(
                severity=alert.get("severity", "unknown"),
                vendor=vendor,
                source=alert.get("source", "rule"),
            ).inc()

        return HybridResult(
            cell_id=cell_id,
            vendor=vendor,
            evaluated_at=now,
            rule_alerts=rule_alerts,
            ml=ml,
            graph=graph,
            alerts=alerts,
            overall_severity=severity,
            overall_confidence=round(confidence, 3),
            root_cause_kpi=graph.primary_root_cause,
            root_cause_category=graph.primary_category,
            causal_chain=chain,
            triggered=bool(alerts),
        )

    def get_rules(self) -> list[dict]:
        return rule_engine.get_rules()

    # ── Layer 2: ML ───────────────────────────────────────────────────────────

    def _run_ml(self, kpi_snapshot: dict, vendor: str) -> MLResult:
        try:
            import pandas as pd
            from datetime import datetime as dt
            from ml.trainer import _active_detector, _active_classifier

            if _active_detector is None:
                return MLResult(available=False)

            row = {"cell_id": "eval", "vendor": vendor,
                   "timestamp": dt.utcnow().isoformat()}
            row.update(kpi_snapshot)
            df = pd.DataFrame([row])

            # Anomaly score
            ad_results = _active_detector.predict(df)
            if not ad_results:
                return MLResult(available=True)
            ad = ad_results[0]

            # Fault classification (optional)
            fault_class = "UNKNOWN"
            fault_conf = 0.0
            class_proba = {}
            feature_imp = []
            if _active_classifier is not None:
                cls_results = _active_classifier.predict(df)
                if cls_results:
                    c = cls_results[0]
                    fault_class = c.get("predicted_fault", "UNKNOWN")
                    fault_conf  = c.get("confidence", 0.0)
                    class_proba = c.get("class_probabilities", {})
                    feature_imp = (c.get("explanation") or {}).get("feature_importance", [])

            return MLResult(
                available=True,
                anomaly_score=ad.get("anomaly_score", 0.0),
                is_anomaly=ad.get("is_anomaly", False),
                fault_class=fault_class,
                fault_confidence=fault_conf,
                class_probabilities=class_proba,
                feature_importance=feature_imp,
            )
        except Exception as e:
            logger.debug("ML inference skipped: %s", e)
            return MLResult(available=False)

    # ── Synthesis ─────────────────────────────────────────────────────────────

    def _build_alerts(
        self,
        rule_alerts: list[dict],
        ml: MLResult,
        graph: GraphAnalysis,
        cell_id: str,
        vendor: str,
    ) -> list[dict]:
        enriched = []
        causal_chain = [n.kpi for n in graph.nodes.values() if n.degraded]
        primary_rc = graph.primary_root_cause
        chain_list = graph.causal_paths[0].chain if graph.causal_paths else []

        # Enrich each rule alert with ML and graph context
        for alert in rule_alerts:
            rule_id = alert.get("rule_id", "")
            expected_fault = _FAULT_TO_RULE.get(rule_id, rule_id)
            ml_agrees = (
                ml.is_anomaly
                and ml.fault_class.upper() == expected_fault.upper()
            ) if ml.available else False

            # Elevate confidence when ML + graph agree
            rule_conf = alert.get("confidence", 0.5)
            if ml_agrees:
                rule_conf = min(1.0, rule_conf + 0.15)
            if primary_rc and primary_rc in alert.get("kpi_values", {}):
                rule_conf = min(1.0, rule_conf + 0.10)

            enriched.append({
                **alert,
                "confidence":      round(rule_conf, 3),
                "ml_agreement":    ml_agrees,
                "ml_anomaly_score":ml.anomaly_score if ml.available else None,
                "causal_path":     chain_list,
                "root_cause_kpi":  primary_rc,
                "root_cause_category": graph.primary_category,
                "source":          "rule+ml+graph" if ml_agrees else "rule+graph",
            })

        # If ML detects anomaly but NO rules triggered → synthesise an ML alert
        if ml.available and ml.is_anomaly and not rule_alerts:
            enriched.append(self._ml_only_alert(ml, graph, cell_id, vendor))

        # If graph finds clear root cause not covered by any alert → add graph alert
        if (
            graph.primary_root_cause
            and graph.graph_confidence >= 0.6
            and not any(a.get("root_cause_kpi") == graph.primary_root_cause for a in enriched)
        ):
            enriched.append(self._graph_only_alert(graph, cell_id, vendor))

        # Sort by severity then confidence descending
        return sorted(
            enriched,
            key=lambda a: (
                {"critical": 3, "major": 2, "minor": 1, "warning": 0}.get(a.get("severity", "warning"), 0),
                a.get("confidence", 0.0),
            ),
            reverse=True,
        )

    def _ml_only_alert(
        self,
        ml: MLResult,
        graph: GraphAnalysis,
        cell_id: str,
        vendor: str,
    ) -> dict:
        severity = "major" if ml.anomaly_score > 0.6 else "minor"
        category = ml.fault_class.replace("_", " ").title()
        chain = graph.causal_paths[0].chain if graph.causal_paths else []
        return {
            "alert_id":        f"{cell_id}_ML_{datetime.utcnow().strftime('%Y%m%d%H%M%S')}",
            "rule_id":         "ML_ANOMALY",
            "rule_name":       f"ML Anomaly Detection — {category}",
            "cell_id":         cell_id,
            "vendor":          vendor,
            "severity":        severity,
            "diagnosis":       (
                f"ML model detected anomaly (score={ml.anomaly_score:.2f}). "
                f"Predicted fault class: {category} "
                f"(confidence={ml.fault_confidence:.0%}). "
                f"No static rules matched — this is a novel or subtle degradation pattern."
            ),
            "recommendations": [
                f"Inspect {ml.fault_class.lower().replace('_', ' ')} indicators",
                "Run full RCA analysis for detailed root cause",
                "Compare with historical baseline for this cell",
            ],
            "triggered_at":    datetime.utcnow().isoformat(),
            "matched_conditions": [],
            "unmatched_conditions": [],
            "kpi_values":      {},
            "confidence":      round(ml.anomaly_score * ml.fault_confidence, 3),
            "match_mode":      "ml_only",
            "ml_agreement":    True,
            "ml_anomaly_score":ml.anomaly_score,
            "causal_path":     chain,
            "root_cause_kpi":  graph.primary_root_cause,
            "root_cause_category": graph.primary_category,
            "source":          "ml+graph",
        }

    def _graph_only_alert(self, graph: GraphAnalysis, cell_id: str, vendor: str) -> dict:
        rc = graph.primary_root_cause
        rc_node = graph.nodes.get(rc)
        chain = graph.causal_paths[0].chain if graph.causal_paths else []
        category = graph.primary_category
        return {
            "alert_id":        f"{cell_id}_GRAPH_{datetime.utcnow().strftime('%Y%m%d%H%M%S')}",
            "rule_id":         f"GRAPH_{category}",
            "rule_name":       f"Graph RCA — {category.replace('_', ' ').title()}",
            "cell_id":         cell_id,
            "vendor":          vendor,
            "severity":        "warning",
            "diagnosis":       (
                f"Causal graph analysis identified {rc} as the primary root cause "
                f"({rc_node.deviation_pct:.1f}% beyond warning threshold). "
                f"Category: {category}. "
                f"Downstream KPIs affected: {', '.join(chain[1:]) if len(chain) > 1 else 'none traced yet'}."
            ),
            "recommendations": [
                f"Investigate {rc.replace('_', ' ')} — root cause in causal chain",
                f"Monitor downstream KPIs: {', '.join(chain[1:3])}",
                "Run RCA for LLM-enhanced diagnosis",
            ],
            "triggered_at":    datetime.utcnow().isoformat(),
            "matched_conditions": [
                {"kpi": rc, "value": rc_node.value, "condition": f"degraded ({rc_node.state})"}
            ] if rc_node else [],
            "unmatched_conditions": [],
            "kpi_values":      {rc: rc_node.value} if rc_node else {},
            "confidence":      graph.graph_confidence,
            "match_mode":      "graph_only",
            "ml_agreement":    False,
            "ml_anomaly_score":None,
            "causal_path":     chain,
            "root_cause_kpi":  rc,
            "root_cause_category": category,
            "source":          "graph",
        }

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _top_severity(alerts: list[dict]) -> Optional[str]:
        if not alerts:
            return None
        rank = {"critical": 3, "major": 2, "minor": 1, "warning": 0}
        return max(alerts, key=lambda a: rank.get(a.get("severity", "warning"), 0))["severity"]

    @staticmethod
    def _overall_confidence(
        rule_alerts: list[dict],
        ml: MLResult,
        graph: GraphAnalysis,
    ) -> float:
        scores = []
        if rule_alerts:
            scores.append(max(a.get("confidence", 0.5) for a in rule_alerts))
        if ml.available and ml.is_anomaly:
            scores.append(ml.anomaly_score)
        if graph.degraded_kpis:
            scores.append(graph.graph_confidence)
        return sum(scores) / len(scores) if scores else 0.0


# Singleton — replaces rule_engine as the primary evaluation interface
hybrid_engine = HybridCorrelationEngine()
