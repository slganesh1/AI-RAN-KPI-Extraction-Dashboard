"""
Unit tests — CorrelationRuleEngine

Tests the evaluation logic directly with synthetic rules so results
are deterministic regardless of changes to kpi_mappings.json.
"""

import pytest
from correlation.rule_engine import CorrelationRuleEngine
from tests.factories import (
    HEALTHY_SNAPSHOT,
    CONGESTED_SNAPSHOT,
    COVERAGE_ISSUE_SNAPSHOT,
)

pytestmark = pytest.mark.unit

# ── Synthetic rules for predictable testing ────────────────────────────────────

_CONGESTION_RULE = {
    "id":            "CONGESTION",
    "name":          "Cell Congestion",
    "severity":      "critical",
    "logic":         "ALL",
    "conditions": {
        "sinr_db":             {"operator": "<", "value": 5},
        "prb_utilization_pct": {"operator": ">", "value": 80},
    },
    "diagnosis":         "Congestion detected",
    "recommendations":   ["Load balance"],
}

_COVERAGE_RULE = {
    "id":            "COVERAGE_ISSUE",
    "name":          "Coverage Hole",
    "severity":      "major",
    "logic":         "ALL",
    "conditions": {
        "bler_pct":           {"operator": ">", "value": 10},
        "harq_retx_rate_pct": {"operator": ">", "value": 15},
    },
    "diagnosis":         "Coverage hole detected",
    "recommendations":   ["Check antenna tilt"],
}

_ANY_RULE = {
    "id":            "ANY_DEGRADATION",
    "name":          "Any KPI Degraded",
    "severity":      "minor",
    "logic":         "ANY",
    "conditions": {
        "sinr_db":             {"operator": "<", "value": 5},
        "prb_utilization_pct": {"operator": ">", "value": 80},
    },
    "diagnosis":         "At least one KPI degraded",
    "recommendations":   ["Monitor closely"],
}

_PARTIAL_RULE = {
    "id":              "PARTIAL_MATCH",
    "name":            "Partial Match Rule",
    "severity":        "critical",
    "partial_severity": "minor",
    "logic":           "ALL",
    "min_conditions":  2,
    "conditions": {
        "sinr_db":             {"operator": "<", "value": 5},
        "prb_utilization_pct": {"operator": ">", "value": 80},
        "drop_call_rate_pct":  {"operator": ">", "value": 1.0},
    },
    "diagnosis":         "Multiple KPIs degraded",
    "recommendations":   ["Investigate"],
}


@pytest.fixture
def engine_single_congestion():
    return CorrelationRuleEngine(rules=[_CONGESTION_RULE])


@pytest.fixture
def engine_all_rules():
    return CorrelationRuleEngine(rules=[_CONGESTION_RULE, _COVERAGE_RULE])


@pytest.fixture
def engine_any():
    return CorrelationRuleEngine(rules=[_ANY_RULE])


@pytest.fixture
def engine_partial():
    return CorrelationRuleEngine(rules=[_PARTIAL_RULE])


# ── Healthy baseline ───────────────────────────────────────────────────────────

class TestHealthySnapshot:
    def test_no_alerts_for_healthy_kpis(self, engine_all_rules):
        alerts = engine_all_rules.evaluate(HEALTHY_SNAPSHOT, "CELL_001", "ericsson")
        assert alerts == [], f"Expected no alerts, got {len(alerts)}: {[a['rule_id'] for a in alerts]}"

    def test_evaluate_returns_list(self, engine_all_rules):
        result = engine_all_rules.evaluate(HEALTHY_SNAPSHOT, "CELL_001", "ericsson")
        assert isinstance(result, list)


# ── ALL logic (default) ────────────────────────────────────────────────────────

class TestAllLogic:
    def test_congestion_triggers_when_both_conditions_met(self, engine_single_congestion):
        alerts = engine_single_congestion.evaluate(CONGESTED_SNAPSHOT, "CELL_001", "ericsson")
        assert len(alerts) == 1
        assert alerts[0]["rule_id"] == "CONGESTION"
        assert alerts[0]["severity"] == "critical"

    def test_congestion_does_not_trigger_when_only_sinr_bad(self, engine_single_congestion):
        snap = {**HEALTHY_SNAPSHOT, "sinr_db": 2.0}   # PRB still healthy
        alerts = engine_single_congestion.evaluate(snap, "CELL_001", "ericsson")
        assert alerts == []

    def test_congestion_does_not_trigger_when_only_prb_bad(self, engine_single_congestion):
        snap = {**HEALTHY_SNAPSHOT, "prb_utilization_pct": 92.0}  # SINR still healthy
        alerts = engine_single_congestion.evaluate(snap, "CELL_001", "ericsson")
        assert alerts == []

    def test_coverage_issue_triggers(self):
        engine = CorrelationRuleEngine(rules=[_COVERAGE_RULE])
        alerts = engine.evaluate(COVERAGE_ISSUE_SNAPSHOT, "CELL_002", "nokia")
        assert len(alerts) == 1
        assert alerts[0]["rule_id"] == "COVERAGE_ISSUE"
        assert alerts[0]["severity"] == "major"

    def test_multiple_rules_can_trigger_simultaneously(self, engine_all_rules):
        snap = {**CONGESTED_SNAPSHOT, "bler_pct": 18.0, "harq_retx_rate_pct": 22.0}
        alerts = engine_all_rules.evaluate(snap, "CELL_001", "ericsson")
        rule_ids = {a["rule_id"] for a in alerts}
        assert "CONGESTION"    in rule_ids
        assert "COVERAGE_ISSUE" in rule_ids


# ── ANY logic ─────────────────────────────────────────────────────────────────

class TestAnyLogic:
    def test_any_triggers_when_only_sinr_bad(self, engine_any):
        snap = {**HEALTHY_SNAPSHOT, "sinr_db": 2.0}
        alerts = engine_any.evaluate(snap, "CELL_001", "ericsson")
        assert len(alerts) == 1
        assert alerts[0]["rule_id"] == "ANY_DEGRADATION"

    def test_any_triggers_when_only_prb_bad(self, engine_any):
        snap = {**HEALTHY_SNAPSHOT, "prb_utilization_pct": 92.0}
        alerts = engine_any.evaluate(snap, "CELL_001", "ericsson")
        assert len(alerts) == 1

    def test_any_does_not_trigger_when_all_healthy(self, engine_any):
        alerts = engine_any.evaluate(HEALTHY_SNAPSHOT, "CELL_001", "ericsson")
        assert alerts == []


# ── Confidence scoring ─────────────────────────────────────────────────────────

class TestConfidenceScoring:
    def test_full_match_confidence_is_one(self, engine_single_congestion):
        alerts = engine_single_congestion.evaluate(CONGESTED_SNAPSHOT, "CELL_001", "ericsson")
        assert alerts[0]["confidence"] == 1.0
        assert alerts[0]["match_mode"] == "full"

    def test_partial_match_confidence_is_fractional(self, engine_partial):
        # Only 2 of 3 conditions met — sinr_db<5 and prb>80, but not drop_call_rate>1.0
        snap = {**CONGESTED_SNAPSHOT, "drop_call_rate_pct": 0.1}
        alerts = engine_partial.evaluate(snap, "CELL_001", "ericsson")
        assert len(alerts) == 1
        assert alerts[0]["match_mode"] == "partial"
        assert round(alerts[0]["confidence"], 2) == round(2 / 3, 2)

    def test_partial_match_uses_partial_severity(self, engine_partial):
        snap = {**CONGESTED_SNAPSHOT, "drop_call_rate_pct": 0.1}
        alerts = engine_partial.evaluate(snap, "CELL_001", "ericsson")
        assert alerts[0]["severity"] == "minor"   # partial_severity from rule

    def test_full_partial_match_all_conditions_met(self, engine_partial):
        snap = {**CONGESTED_SNAPSHOT, "drop_call_rate_pct": 2.0}
        alerts = engine_partial.evaluate(snap, "CELL_001", "ericsson")
        assert alerts[0]["match_mode"] == "full"
        assert alerts[0]["severity"] == "critical"  # no downgrade


# ── Alert structure ────────────────────────────────────────────────────────────

class TestAlertStructure:
    def test_alert_contains_required_fields(self, engine_single_congestion):
        alerts = engine_single_congestion.evaluate(CONGESTED_SNAPSHOT, "CELL_001", "ericsson")
        a = alerts[0]
        assert "alert_id"            in a
        assert "rule_id"             in a
        assert "cell_id"             in a
        assert "vendor"              in a
        assert "severity"            in a
        assert "diagnosis"           in a
        assert "recommendations"     in a
        assert "triggered_at"        in a
        assert "confidence"          in a
        assert "match_mode"          in a
        assert "matched_conditions"  in a
        assert "unmatched_conditions" in a
        assert "kpi_values"          in a
        assert "source"              in a

    def test_alert_cell_id_and_vendor_echoed(self, engine_single_congestion):
        alerts = engine_single_congestion.evaluate(CONGESTED_SNAPSHOT, "CELL_XYZ", "huawei")
        assert alerts[0]["cell_id"] == "CELL_XYZ"
        assert alerts[0]["vendor"]  == "huawei"

    def test_source_is_rule(self, engine_single_congestion):
        alerts = engine_single_congestion.evaluate(CONGESTED_SNAPSHOT, "CELL_001", "ericsson")
        assert alerts[0]["source"] == "rule"


# ── Missing KPI handling ──────────────────────────────────────────────────────

class TestMissingKpis:
    def test_missing_kpi_does_not_raise(self, engine_single_congestion):
        snap = {"sinr_db": 2.0}   # prb_utilization_pct missing
        alerts = engine_single_congestion.evaluate(snap, "CELL_001", "ericsson")
        assert alerts == []        # missing KPI treated as unmatched → ALL fails

    def test_missing_kpi_appears_in_unmatched(self, engine_single_congestion):
        snap = {"sinr_db": 2.0}
        engine = engine_single_congestion
        result = engine._evaluate_rule(_CONGESTION_RULE, snap)
        unmatched_kpis = [u["kpi"] for u in result["unmatched_conditions"]]
        assert "prb_utilization_pct" in unmatched_kpis

    def test_empty_snapshot_triggers_nothing(self, engine_all_rules):
        alerts = engine_all_rules.evaluate({}, "CELL_001", "ericsson")
        assert alerts == []


# ── Batch evaluation ──────────────────────────────────────────────────────────

class TestBatchEvaluation:
    def test_batch_aggregates_across_cells(self, engine_single_congestion):
        snapshots = [
            {"cell_id": "CELL_001", "vendor": "ericsson", "kpis": CONGESTED_SNAPSHOT},
            {"cell_id": "CELL_002", "vendor": "nokia",    "kpis": HEALTHY_SNAPSHOT},
            {"cell_id": "CELL_003", "vendor": "huawei",   "kpis": CONGESTED_SNAPSHOT},
        ]
        alerts = engine_single_congestion.evaluate_batch(snapshots)
        assert len(alerts) == 2
        cell_ids = {a["cell_id"] for a in alerts}
        assert "CELL_001" in cell_ids
        assert "CELL_003" in cell_ids
        assert "CELL_002" not in cell_ids


# ── Rule introspection ─────────────────────────────────────────────────────────

class TestRuleIntrospection:
    def test_get_rules_returns_list(self, engine_all_rules):
        rules = engine_all_rules.get_rules()
        assert isinstance(rules, list)
        assert len(rules) == 2

    def test_get_rule_by_id_found(self, engine_all_rules):
        rule = engine_all_rules.get_rule_by_id("CONGESTION")
        assert rule is not None
        assert rule["id"] == "CONGESTION"

    def test_get_rule_by_id_not_found(self, engine_all_rules):
        rule = engine_all_rules.get_rule_by_id("NONEXISTENT")
        assert rule is None


# ── Production rules smoke test ────────────────────────────────────────────────

class TestProductionRules:
    """Smoke-test the real rule_engine singleton with the actual kpi_mappings.json."""

    def test_real_engine_loads_without_error(self):
        from correlation.rule_engine import rule_engine
        assert rule_engine.rules  # at least one rule loaded

    def test_real_engine_healthy_snapshot_produces_no_alerts(self):
        from correlation.rule_engine import rule_engine
        alerts = rule_engine.evaluate(HEALTHY_SNAPSHOT, "CELL_001", "ericsson")
        assert alerts == [], f"Unexpected alerts: {[a['rule_id'] for a in alerts]}"

    def test_real_engine_congested_snapshot_triggers_congestion_rule(self):
        from correlation.rule_engine import rule_engine
        alerts = rule_engine.evaluate(CONGESTED_SNAPSHOT, "CELL_001", "ericsson")
        rule_ids = [a["rule_id"] for a in alerts]
        assert "CONGESTION" in rule_ids
