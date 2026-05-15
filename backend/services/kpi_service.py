"""
KPIService — single point of access for all KPI data operations.

Owns:
  - InfluxDB reads (snapshot, timeseries, aggregates, cell list)
  - Redis caching for snapshot and network summary
  - Rule-based anomaly scoring (no ML required)

Used by: api/kpi.py, api/predict.py, api/rca.py, services/network_service.py
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Optional

logger = logging.getLogger(__name__)

try:
    from db.redis_client import redis_cache  # type: ignore
except Exception:  # pragma: no cover - allow tests to patch the module seam
    redis_cache = None

try:
    from db.influx import influx_client  # type: ignore
except Exception:  # pragma: no cover - allow tests to patch the module seam
    influx_client = None


class KPIService:

    # ── Snapshot ──────────────────────────────────────────────────────────────

    async def get_snapshot(
        self, cell_id: str, vendor: str, use_cache: bool = True
    ) -> Optional[dict]:
        """Latest KPI snapshot for one cell. Redis-cached (TTL 60 s) by default."""
        if use_cache:
            cached = await redis_cache.get_kpi_snapshot(cell_id, vendor)
            if cached:
                return cached

        data = await influx_client.get_latest_snapshot(cell_id=cell_id, vendor=vendor)
        if data and use_cache:
            await redis_cache.set_kpi_snapshot(cell_id, vendor, data)
        return data

    # ── Cell directory ────────────────────────────────────────────────────────

    async def list_cells(self, vendor: Optional[str] = None) -> list[dict]:
        return await influx_client.list_cells(vendor=vendor)

    # ── Network-wide aggregates ───────────────────────────────────────────────

    async def get_network_summary(self, use_cache: bool = True) -> dict:
        """Vendor-level 1 h KPI averages. Redis-cached (TTL 60 s) by default."""
        if use_cache:
            cached = await redis_cache.get_network_summary()
            if cached:
                return cached

        summary = await influx_client.get_network_summary()
        if use_cache:
            await redis_cache.set_network_summary(summary)
        return summary

    async def get_capacity_risk_cells(self, vendor: Optional[str] = None) -> list[dict]:
        return await influx_client.get_capacity_risk_cells(vendor=vendor)

    async def get_worst_cells(
        self, kpi_name: str = "sinr_db", limit: int = 5, ascending: bool = True, vendor: str = None
    ) -> list[dict]:
        return await influx_client.get_worst_cells(
            kpi_name, limit=limit, ascending=ascending
        )

    # ── Time-series ───────────────────────────────────────────────────────────

    async def get_timeseries(
        self, cell_id: str, kpi_name: str, vendor: str, hours: int = 24
    ) -> list[dict]:
        return await influx_client.query_timeseries(
            cell_id=cell_id,
            kpi_name=kpi_name,
            vendor=vendor,
            start=datetime.utcnow() - timedelta(hours=hours),
        )

    async def get_vendor_compare(self, kpi_name: str, hours: int = 24) -> dict:
        result: dict = {}
        for vendor in ["ericsson", "nokia", "huawei"]:
            result[vendor] = await influx_client.query_vendor_aggregate(
                kpi_name=kpi_name, vendor=vendor, hours=hours
            )
        return result

    # ── Anomaly scoring ───────────────────────────────────────────────────────

    def score_anomaly(self, kpis: dict) -> tuple[float, bool, list[str]]:
        """
        Rule-based anomaly score (0–1).
        Returns (score, is_anomaly, triggered_reasons).
        Requires no ML model — always available.
        """
        CHECKS = [
            ("sinr_db",               "lt",  0,    0.25, "SINR below 0 dB (severe interference)"),
            ("sinr_db",               "lt",  5,    0.12, "SINR below 5 dB (poor coverage)"),
            ("prb_utilization_pct",   "gt",  85,   0.20, "PRB utilization >85% (near congestion)"),
            ("prb_utilization_pct",   "gt",  70,   0.10, "PRB utilization >70% (high load)"),
            ("bler_pct",              "gt",  10,   0.15, "BLER >10% (radio quality degraded)"),
            ("drop_call_rate_pct",    "gt",  1.5,  0.20, "Drop call rate >1.5% (service impact)"),
            ("drop_call_rate_pct",    "gt",  0.5,  0.08, "Drop call rate >0.5%"),
            ("handover_failure_rate", "gt",  5,    0.12, "HO failure rate >5%"),
            ("rlc_retx_rate_pct",     "gt",  1.0,  0.08, "RLC retx rate >1% (link instability)"),
            ("rsrp_dbm",              "lt", -110,  0.15, "RSRP below -110 dBm (coverage edge)"),
            ("volte_mos_score",       "lt",  3.5,  0.12, "VoLTE MOS <3.5 (voice quality poor)"),
            ("cssr_pct",              "lt",  95,   0.10, "CSSR <95% (setup failures)"),
        ]
        score = 0.0
        reasons: list[str] = []
        seen_kpis: set[str] = set()
        for kpi, op, threshold, weight, reason in CHECKS:
            val = kpis.get(kpi)
            if val is None:
                continue
            is_higher_better = kpi in {
                "sinr_db",
                "rsrp_dbm",
                "cssr_pct",
                "volte_mos_score",
                "user_throughput_dl_mbps",
                "cell_availability_pct",
            }
            triggered = (op == "gt" and val > threshold) or (op == "lt" and val < threshold)
            if not triggered:
                continue
            if not is_higher_better and kpi in seen_kpis:
                continue
            score += weight
            reasons.append(reason)
            if not is_higher_better:
                seen_kpis.add(kpi)
        score = min(1.0, round(score, 3))
        return score, score >= 0.3, reasons

    async def score_all_cells(
        self, vendor: Optional[str] = None, limit: int = 20
    ) -> dict:
        """Score every known cell and return sorted by score descending."""
        cells = await self.list_cells(vendor=vendor)
        results: list[dict] = []
        for cell in cells:
            kpis = await self.get_snapshot(cell["cell_id"], cell["vendor"])
            if not kpis:
                continue
            score, is_anomaly, reasons = self.score_anomaly(kpis)
            results.append({
                "cell_id":       cell["cell_id"],
                "vendor":        cell["vendor"],
                "anomaly_score": score,
                "is_anomaly":    is_anomaly,
                "reasons":       reasons[:2],
                "key_kpis": {
                    k: kpis[k]
                    for k in ("sinr_db", "prb_utilization_pct", "bler_pct",
                              "drop_call_rate_pct", "rsrp_dbm")
                    if k in kpis
                },
            })
        results.sort(key=lambda x: x["anomaly_score"], reverse=True)
        return {"cells": results[:limit], "total_scored": len(results)}


kpi_service = KPIService()
