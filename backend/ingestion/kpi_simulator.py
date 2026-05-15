"""
Live KPI Simulator — generates synthetic cell KPI data and writes to InfluxDB.
Simulates a realistic multi-vendor RAN with cells that drift, degrade, and recover.
"""

import asyncio
import logging
import math
import random
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger(__name__)

# ── Cell topology (5 cells per vendor) ────────────────────────────────────────
CELLS = [
    # Ericsson
    {"cell_id": "ERB_CELL_001", "vendor": "ericsson", "region": "north", "cluster": "ERB-01"},
    {"cell_id": "ERB_CELL_002", "vendor": "ericsson", "region": "north", "cluster": "ERB-01"},
    {"cell_id": "ERB_CELL_003", "vendor": "ericsson", "region": "south", "cluster": "ERB-02"},
    {"cell_id": "ERB_CELL_004", "vendor": "ericsson", "region": "south", "cluster": "ERB-02"},
    {"cell_id": "ERB_CELL_005", "vendor": "ericsson", "region": "east",  "cluster": "ERB-03"},
    # Nokia
    {"cell_id": "NKA_CELL_001", "vendor": "nokia",    "region": "north", "cluster": "NKA-01"},
    {"cell_id": "NKA_CELL_002", "vendor": "nokia",    "region": "north", "cluster": "NKA-01"},
    {"cell_id": "NKA_CELL_003", "vendor": "nokia",    "region": "west",  "cluster": "NKA-02"},
    {"cell_id": "NKA_CELL_004", "vendor": "nokia",    "region": "west",  "cluster": "NKA-02"},
    {"cell_id": "NKA_CELL_005", "vendor": "nokia",    "region": "east",  "cluster": "NKA-03"},
    # Huawei
    {"cell_id": "HWI_CELL_001", "vendor": "huawei",   "region": "south", "cluster": "HWI-01"},
    {"cell_id": "HWI_CELL_002", "vendor": "huawei",   "region": "south", "cluster": "HWI-01"},
    {"cell_id": "HWI_CELL_003", "vendor": "huawei",   "region": "east",  "cluster": "HWI-02"},
    {"cell_id": "HWI_CELL_004", "vendor": "huawei",   "region": "west",  "cluster": "HWI-02"},
    {"cell_id": "HWI_CELL_005", "vendor": "huawei",   "region": "north", "cluster": "HWI-03"},
]

# ── Baseline KPI profiles per vendor ──────────────────────────────────────────
VENDOR_BASELINES = {
    "ericsson": {
        "sinr_db":               8.0,
        "rsrp_dbm":             -85.0,
        "prb_utilization_pct":   58.0,
        "cssr_pct":              99.1,
        "drop_call_rate_pct":     0.3,
        "bler_pct":               1.5,
        "handover_failure_rate":  1.2,
        "rlc_retx_rate_pct":      0.4,
        "user_throughput_dl_mbps": 42.0,
        "user_throughput_ul_mbps": 18.0,
        "active_users":          28.0,
        "volte_mos_score":        4.1,
    },
    "nokia": {
        "sinr_db":               7.2,
        "rsrp_dbm":             -88.0,
        "prb_utilization_pct":   62.0,
        "cssr_pct":              98.8,
        "drop_call_rate_pct":     0.5,
        "bler_pct":               2.0,
        "handover_failure_rate":  1.5,
        "rlc_retx_rate_pct":      0.6,
        "user_throughput_dl_mbps": 38.0,
        "user_throughput_ul_mbps": 15.0,
        "active_users":          32.0,
        "volte_mos_score":        3.9,
    },
    "huawei": {
        "sinr_db":               7.5,
        "rsrp_dbm":             -86.0,
        "prb_utilization_pct":   55.0,
        "cssr_pct":              99.0,
        "drop_call_rate_pct":     0.4,
        "bler_pct":               1.8,
        "handover_failure_rate":  1.3,
        "rlc_retx_rate_pct":      0.5,
        "user_throughput_dl_mbps": 40.0,
        "user_throughput_ul_mbps": 16.0,
        "active_users":          25.0,
        "volte_mos_score":        4.0,
    },
}

# KPI-specific noise and drift parameters
KPI_CONFIG = {
    "sinr_db":               {"noise": 1.2,  "min":  -5.0, "max":  25.0},
    "rsrp_dbm":              {"noise": 3.0,  "min": -120.0,"max": -60.0},
    "prb_utilization_pct":   {"noise": 6.0,  "min":   5.0, "max":  98.0},
    "cssr_pct":              {"noise": 0.5,  "min":  90.0, "max": 100.0},
    "drop_call_rate_pct":    {"noise": 0.15, "min":   0.0, "max":   5.0},
    "bler_pct":              {"noise": 0.8,  "min":   0.0, "max":  20.0},
    "handover_failure_rate": {"noise": 0.6,  "min":   0.0, "max":  15.0},
    "rlc_retx_rate_pct":     {"noise": 0.2,  "min":   0.0, "max":   5.0},
    "user_throughput_dl_mbps":{"noise": 8.0, "min":   1.0, "max": 150.0},
    "user_throughput_ul_mbps":{"noise": 4.0, "min":   0.5, "max":  60.0},
    "active_users":          {"noise": 8.0,  "min":   0.0, "max": 120.0},
    "volte_mos_score":       {"noise": 0.2,  "min":   1.0, "max":   5.0},
}

# Alert rules (used to generate PostgreSQL alerts)
ALERT_RULES = [
    {"rule_id": "R001", "rule_name": "Low SINR",       "kpi": "sinr_db",              "op": "lt", "crit": 0,   "major": 5,   "minor": 8,   "unit": "dB"},
    {"rule_id": "R002", "rule_name": "Weak RSRP",      "kpi": "rsrp_dbm",             "op": "lt", "crit": -110,"major": -100,"minor": -95, "unit": "dBm"},
    {"rule_id": "R003", "rule_name": "High PRB Load",  "kpi": "prb_utilization_pct",  "op": "gt", "crit": 90,  "major": 80,  "minor": 70,  "unit": "%"},
    {"rule_id": "R004", "rule_name": "High Drop Rate", "kpi": "drop_call_rate_pct",   "op": "gt", "crit": 2.0, "major": 1.0, "minor": 0.5, "unit": "%"},
    {"rule_id": "R005", "rule_name": "High BLER",      "kpi": "bler_pct",             "op": "gt", "crit": 10,  "major": 5,   "minor": 3,   "unit": "%"},
    {"rule_id": "R006", "rule_name": "Low CSSR",       "kpi": "cssr_pct",             "op": "lt", "crit": 95,  "major": 97,  "minor": 98,  "unit": "%"},
    {"rule_id": "R007", "rule_name": "High HO Fail",   "kpi": "handover_failure_rate","op": "gt", "crit": 8,   "major": 5,   "minor": 3,   "unit": "%"},
]


def _check_alert(rule: dict, value: float) -> Optional[str]:
    """Return severity string or None based on rule thresholds."""
    op = rule["op"]
    if op == "gt":
        if value > rule["crit"]:   return "critical"
        if value > rule["major"]:  return "major"
        if value > rule["minor"]:  return "minor"
    else:  # lt
        if value < rule["crit"]:   return "critical"
        if value < rule["major"]:  return "major"
        if value < rule["minor"]:  return "minor"
    return None


class KPISimulator:
    def __init__(self):
        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._records_written = 0
        self._alerts_generated = 0
        self._errors = 0
        self._started_at: Optional[str] = None
        self._last_tick: Optional[str] = None
        self._interval = 30
        # Per-cell drift state (slow-moving degradation / recovery)
        self._cell_drift: dict[str, dict[str, float]] = {}

    def _get_drift(self, cell_id: str, kpi: str) -> float:
        if cell_id not in self._cell_drift:
            self._cell_drift[cell_id] = {}
        cell = self._cell_drift[cell_id]
        if kpi not in cell:
            cell[kpi] = 0.0
        # Random walk drift (±10% of noise range each tick)
        cfg = KPI_CONFIG.get(kpi, {"noise": 1.0})
        cell[kpi] += random.gauss(0, cfg["noise"] * 0.1)
        # Clamp drift to ±1.5 × noise range (slow recovery)
        cell[kpi] = max(-cfg["noise"] * 1.5, min(cfg["noise"] * 1.5, cell[kpi]))
        return cell[kpi]

    def _generate_kpis(self, cell: dict, tick: int) -> dict:
        vendor = cell["vendor"]
        cell_id = cell["cell_id"]
        baselines = VENDOR_BASELINES[vendor]
        now_hour = datetime.now(timezone.utc).hour
        # Time-of-day load multiplier (morning/evening rush)
        load_factor = 1.0 + 0.4 * math.sin(math.pi * (now_hour - 7) / 12)

        kpis = {}
        for kpi, baseline in baselines.items():
            cfg = KPI_CONFIG.get(kpi, {"noise": 1.0, "min": 0.0, "max": 100.0})
            drift = self._get_drift(cell_id, kpi)
            noise = random.gauss(0, cfg["noise"] * 0.5)

            # Apply load factor to utilization-type KPIs
            if kpi in ("prb_utilization_pct", "active_users"):
                value = baseline * load_factor + drift + noise
            elif kpi in ("user_throughput_dl_mbps", "user_throughput_ul_mbps"):
                # Throughput inversely related to load
                value = baseline / max(0.5, load_factor * 0.8) + drift + noise
            else:
                value = baseline + drift + noise

            value = round(max(cfg["min"], min(cfg["max"], value)), 4)
            kpis[kpi] = value

        return kpis

    async def _tick(self, tick: int):
        from db.influx import influx_client
        from db.postgres import pg_client

        now = datetime.now(timezone.utc)
        now_iso = now.isoformat()
        records_this_tick = 0
        alerts_this_tick = []

        for cell in CELLS:
            kpis = self._generate_kpis(cell, tick)
            record = {
                "cell_id": cell["cell_id"],
                "vendor": cell["vendor"],
                "timestamp": now_iso,
                "kpis": kpis,
            }
            try:
                written = await influx_client.write_normalized_records([record], cell["vendor"])
                records_this_tick += written
            except Exception as e:
                logger.error("Simulator InfluxDB write error for %s: %s", cell["cell_id"], e)
                self._errors += 1

            # Check alert rules
            for rule in ALERT_RULES:
                kpi_val = kpis.get(rule["kpi"])
                if kpi_val is None:
                    continue
                severity = _check_alert(rule, kpi_val)
                if severity:
                    import uuid
                    alert_id = f"SIM-{cell['cell_id']}-{rule['rule_id']}-{now.strftime('%Y%m%d%H%M')}"
                    alerts_this_tick.append({
                        "alert_id": alert_id,
                        "rule_id": rule["rule_id"],
                        "rule_name": rule["rule_name"],
                        "cell_id": cell["cell_id"],
                        "vendor": cell["vendor"],
                        "severity": severity,
                        "diagnosis": f"{rule['rule_name']}: {kpi_val:.2f}{rule['unit']} exceeds threshold",
                        "recommendations": [f"Check {rule['kpi']} for {cell['cell_id']}"],
                        "kpi_values": {rule["kpi"]: kpi_val},
                        "matched_conditions": [{"rule": rule["rule_id"], "value": kpi_val}],
                        "triggered_at": now_iso,
                    })

        if alerts_this_tick:
            try:
                saved = await pg_client.save_alerts(alerts_this_tick)
                self._alerts_generated += saved
            except Exception as e:
                logger.error("Simulator alert save error: %s", e)
                self._errors += 1

        self._records_written += records_this_tick
        self._last_tick = now_iso
        logger.debug("Simulator tick %d: %d points, %d alerts", tick, records_this_tick, len(alerts_this_tick))

    async def _run_loop(self):
        tick = 0
        while self._running:
            try:
                await self._tick(tick)
            except Exception as e:
                logger.error("Simulator tick error: %s", e)
                self._errors += 1
            tick += 1
            await asyncio.sleep(self._interval)

    async def start(self, interval_seconds: int = 30):
        if self._running:
            return
        self._running = True
        self._interval = interval_seconds
        self._started_at = datetime.now(timezone.utc).isoformat()
        self._task = asyncio.create_task(self._run_loop())
        logger.info("KPI simulator started — interval %ds, %d cells", interval_seconds, len(CELLS))

    async def stop(self):
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        logger.info("KPI simulator stopped")

    def status(self) -> dict:
        return {
            "running": self._running,
            "interval_seconds": self._interval,
            "cells": len(CELLS),
            "records_written": self._records_written,
            "alerts_generated": self._alerts_generated,
            "errors": self._errors,
            "started_at": self._started_at,
            "last_tick": self._last_tick,
            "cell_list": [c["cell_id"] for c in CELLS],
        }


kpi_simulator = KPISimulator()
