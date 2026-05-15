"""
Test data factories — canonical KPI snapshots, cells, and alerts.

All thresholds are sourced directly from data/schemas/kpi_mappings.json.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

# ── Canonical KPI snapshots ────────────────────────────────────────────────────

HEALTHY_SNAPSHOT: dict[str, float] = {
    "rsrp_dbm":              -80.0,   # good  (warn=-100, crit=-110, higher_better)
    "sinr_db":               15.0,    # good  (warn=5,    crit=0,    higher_better)
    "prb_utilization_pct":   45.0,    # good  (warn=70,   crit=85,   lower_better)
    "bler_pct":               2.0,    # good  (warn=10,   crit=20,   lower_better)
    "harq_retx_rate_pct":     5.0,    # good  (warn=15,   crit=25,   lower_better)
    "rlc_retx_rate_pct":      0.2,    # good  (warn=1.0,  crit=2.0,  lower_better)
    "drop_call_rate_pct":     0.1,    # good  (warn=0.5,  crit=1.0,  lower_better)
    "cssr_pct":              99.5,    # good  (warn=98,   crit=95,   higher_better)
    "volte_mos_score":        4.2,    # good  (warn=3.5,  crit=3.0,  higher_better)
    "handover_failure_rate":  1.0,    # good  (warn=3.0,  crit=5.0,  lower_better)
    "user_throughput_dl_mbps": 80.0,  # good  (warn=10,   crit=5,    higher_better)
    "cell_availability_pct":  99.9,   # good  (warn=99.5, crit=99.0, higher_better)
}

# Triggers CONGESTION rule: sinr_db < 5 AND prb_utilization_pct > 80
CONGESTED_SNAPSHOT: dict[str, float] = {
    **HEALTHY_SNAPSHOT,
    "sinr_db":             2.0,    # below warning=5 → triggers condition
    "prb_utilization_pct": 88.0,   # above rule threshold=80 → triggers condition
}

# Triggers COVERAGE_ISSUE rule: bler_pct > 10 AND harq_retx_rate_pct > 15
COVERAGE_ISSUE_SNAPSHOT: dict[str, float] = {
    **HEALTHY_SNAPSHOT,
    "bler_pct":            18.0,   # above rule threshold=10
    "harq_retx_rate_pct":  22.0,   # above rule threshold=15
}

# High anomaly score: sinr<0 (+0.25), prb>85 (+0.20), drop>1.5 (+0.20),
# rsrp<-110 (+0.15), bler>10 (+0.15), cssr<95 (+0.10) = 1.05 → capped at 1.0
HIGH_ANOMALY_SNAPSHOT: dict[str, float] = {
    "rsrp_dbm":            -115.0,  # below critical=-110
    "sinr_db":               -2.0,  # below critical=0 → +0.25
    "prb_utilization_pct":   92.0,  # above 85 → +0.20
    "bler_pct":              18.0,  # above 10 → +0.15
    "harq_retx_rate_pct":   22.0,
    "rlc_retx_rate_pct":     1.5,
    "drop_call_rate_pct":    2.5,   # above 1.5 → +0.20
    "cssr_pct":              90.0,  # below 95 → +0.10
    "volte_mos_score":        2.8,
    "handover_failure_rate":  7.0,
    "user_throughput_dl_mbps": 8.0,
    "cell_availability_pct":  97.0,
}

# Triggers anomaly score >= 0.3 but not max
MODERATE_ANOMALY_SNAPSHOT: dict[str, float] = {
    **HEALTHY_SNAPSHOT,
    "sinr_db":             3.0,    # below 5 → +0.12
    "prb_utilization_pct": 75.0,   # above 70 → +0.10
    "drop_call_rate_pct":  0.8,    # above 0.5 → +0.08  total=0.30 → is_anomaly
}


# ── Cell factories ─────────────────────────────────────────────────────────────

def make_cell(
    cell_id: str = "CELL_001",
    vendor: str = "ericsson",
    region: str = "north",
    cluster: str = "cluster_A",
    last_seen: str | None = None,
) -> dict:
    return {
        "cell_id":   cell_id,
        "vendor":    vendor,
        "region":    region,
        "cluster":   cluster,
        "last_seen": last_seen or datetime.utcnow().isoformat(),
    }


def make_cell_list(n: int = 5, vendor: str = "ericsson") -> list[dict]:
    return [
        make_cell(cell_id=f"CELL_{i:03d}", vendor=vendor, region=f"region_{i % 3}")
        for i in range(1, n + 1)
    ]


# ── Alert factories ────────────────────────────────────────────────────────────

def make_alert(
    cell_id: str = "CELL_001",
    vendor: str = "ericsson",
    severity: str = "critical",
    rule_id: str = "CONGESTION",
    source: str = "rule",
    acknowledged: bool = False,
) -> dict:
    return {
        "alert_id":      str(uuid.uuid4()),
        "rule_id":       rule_id,
        "rule_name":     rule_id.replace("_", " ").title(),
        "cell_id":       cell_id,
        "vendor":        vendor,
        "severity":      severity,
        "source":        source,
        "confidence":    0.9,
        "diagnosis":     f"Simulated {rule_id} alert for testing",
        "recommendation": "Take corrective action",
        "kpi_values":    CONGESTED_SNAPSHOT if rule_id == "CONGESTION" else HEALTHY_SNAPSHOT,
        "triggered_at":  datetime.utcnow().isoformat(),
        "acknowledged":  acknowledged,
        "acknowledged_by": "test_user" if acknowledged else None,
        "status":        "acknowledged" if acknowledged else "active",
    }


def make_alert_list(n: int = 3) -> list[dict]:
    severities = ["critical", "major", "minor"]
    vendors    = ["ericsson", "nokia", "huawei"]
    return [
        make_alert(
            cell_id=f"CELL_{i:03d}",
            vendor=vendors[i % 3],
            severity=severities[i % 3],
        )
        for i in range(n)
    ]


# ── Timeseries factory ─────────────────────────────────────────────────────────

def make_timeseries(
    kpi_name: str = "rsrp_dbm",
    hours: int = 24,
    base_value: float = -85.0,
    n_points: int = 24,
) -> list[dict]:
    now = datetime.utcnow()
    step = timedelta(hours=hours) / n_points
    return [
        {
            "timestamp": (now - timedelta(hours=hours) + step * i).isoformat(),
            "value":     round(base_value + (i % 5) - 2, 2),
        }
        for i in range(n_points)
    ]


# ── JWT token helper (uses real auth logic) ────────────────────────────────────

def make_token(username: str = "admin", role: str = "admin") -> str:
    """Create a valid JWT for testing without hitting the auth endpoint."""
    from api.auth import create_access_token
    return create_access_token({"sub": username, "role": role})
