"""
Cross-Layer Correlation Rule Engine — enhanced with:
  - OR (ANY) logic in addition to AND (ALL)
  - Partial match support (min_conditions threshold)
  - Confidence scoring per alert
  - Severity downgrade for partial matches

Rule JSON schema (new optional fields, backward compatible):
  "logic":          "ALL" | "ANY"   (default "ALL")
  "min_conditions": int             (default = len(conditions), ALL must match)
  "partial_severity": str           (severity to use when partially matched)
"""

import json
import logging
import operator
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

_MAPPINGS_PATH = Path(__file__).resolve().parents[2] / "data" / "schemas" / "kpi_mappings.json"

with open(_MAPPINGS_PATH) as f:
    _RULES = json.load(f)["correlation_rules"]

_OPS = {
    ">":  operator.gt,
    "<":  operator.lt,
    ">=": operator.ge,
    "<=": operator.le,
    "==": operator.eq,
}

_SEVERITY_RANK = {"critical": 3, "major": 2, "minor": 1, "warning": 0}
_SEVERITY_DOWNGRADE = {"critical": "major", "major": "minor", "minor": "warning", "warning": "warning"}


class CorrelationRuleEngine:
    """
    Evaluates KPI snapshots against JSON-defined correlation rules.

    Each rule may define:
      logic: "ALL" (default) — all conditions must match
             "ANY"           — at least one condition must match
      min_conditions: N      — at least N of the conditions must match
                               (enables partial-match mode)
      partial_severity: str  — severity to use when partially matched
                               (defaults to one level below the rule's severity)
    """

    def __init__(self, rules: list[dict] = None):
        self.rules = rules or _RULES

    # ── Public API ─────────────────────────────────────────────────────────────

    def evaluate(
        self,
        kpi_snapshot: dict,
        cell_id: str,
        vendor: str,
    ) -> list[dict]:
        """
        Evaluate all rules. Returns list of triggered alert dicts.
        Backward-compatible with previous format — adds 'confidence' field.
        """
        triggered = []
        for rule in self.rules:
            result = self._evaluate_rule(rule, kpi_snapshot)
            if result["triggered"]:
                severity = result["effective_severity"]
                triggered.append({
                    "alert_id":           f"{cell_id}_{vendor}_{rule['id']}",
                    "rule_id":            rule["id"],
                    "rule_name":          rule["name"],
                    "cell_id":            cell_id,
                    "vendor":             vendor,
                    "severity":           severity,
                    "diagnosis":          rule["diagnosis"],
                    "recommendations":    rule["recommendations"],
                    "triggered_at":       datetime.utcnow().isoformat(),
                    "matched_conditions": result["matched_conditions"],
                    "unmatched_conditions": result["unmatched_conditions"],
                    "kpi_values": {
                        k: kpi_snapshot[k]
                        for k in rule["conditions"]
                        if k in kpi_snapshot
                    },
                    "confidence":  result["confidence"],
                    "match_mode":  result["match_mode"],   # "full" | "partial"
                    "source":      "rule",
                })
        return triggered

    def evaluate_batch(self, snapshots: list[dict]) -> list[dict]:
        """Evaluate across multiple cells."""
        all_alerts = []
        for snap in snapshots:
            all_alerts.extend(self.evaluate(
                kpi_snapshot=snap["kpis"],
                cell_id=snap["cell_id"],
                vendor=snap.get("vendor", "unknown"),
            ))
        return all_alerts

    def get_rules(self) -> list[dict]:
        return self.rules

    def get_rule_by_id(self, rule_id: str) -> Optional[dict]:
        return next((r for r in self.rules if r["id"] == rule_id), None)

    # ── Internal ───────────────────────────────────────────────────────────────

    def _evaluate_rule(self, rule: dict, kpi_snapshot: dict) -> dict:
        conditions = rule.get("conditions", {})
        logic = rule.get("logic", "ALL").upper()
        total = len(conditions)
        min_required = rule.get("min_conditions", total if logic == "ALL" else 1)

        matched = []
        unmatched = []

        for kpi_name, condition in conditions.items():
            value = kpi_snapshot.get(kpi_name)
            if value is None:
                unmatched.append({"kpi": kpi_name, "reason": "missing"})
                continue
            op_fn = _OPS.get(condition["operator"])
            if op_fn is None:
                logger.warning("Unknown operator: %s", condition["operator"])
                unmatched.append({"kpi": kpi_name, "reason": "bad_operator"})
                continue
            if op_fn(value, condition["value"]):
                matched.append({
                    "kpi":       kpi_name,
                    "value":     round(value, 3),
                    "condition": f"{condition['operator']} {condition['value']}",
                })
            else:
                unmatched.append({
                    "kpi":       kpi_name,
                    "value":     round(value, 3),
                    "condition": f"{condition['operator']} {condition['value']}",
                    "reason":    "not_met",
                })

        n_matched = len(matched)
        triggered = n_matched >= min_required
        is_partial = triggered and n_matched < total

        confidence = round(n_matched / total, 3) if total else 0.0

        if triggered and is_partial:
            effective_severity = rule.get(
                "partial_severity",
                _SEVERITY_DOWNGRADE.get(rule["severity"], rule["severity"]),
            )
            match_mode = "partial"
        else:
            effective_severity = rule["severity"] if triggered else None
            match_mode = "full" if triggered else "none"

        return {
            "triggered":           triggered,
            "matched_conditions":  matched,
            "unmatched_conditions":unmatched,
            "confidence":          confidence,
            "match_mode":          match_mode,
            "effective_severity":  effective_severity,
        }


# Singleton
rule_engine = CorrelationRuleEngine()
