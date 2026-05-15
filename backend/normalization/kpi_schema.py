"""
Canonical KPI schema — single source of truth for all KPI field names and types.

Every ingestion path produces a NormalizedKPI before data reaches InfluxDB.
Unknown field names are rejected; non-numeric values are dropped.

Usage
-----
# validate an incoming dict (Kafka, SNMP, etc.)
kpi = NormalizedKPI.from_raw({"rsrp_dbm": -90.5, "bad_field": 1})
# → NormalizedKPI(rsrp_dbm=-90.5, ...)   "bad_field" is silently dropped

# wrap with record context
record = KPIRecord(cell_id="CELL_001", vendor="ericsson",
                   timestamp="2026-04-20T08:00:00", kpis=kpi)

# write only populated fields to InfluxDB
influx_client.write(record.kpis.populated())
"""
from __future__ import annotations

import logging
from typing import Optional

from pydantic import BaseModel, ConfigDict, field_validator

logger = logging.getLogger(__name__)


class NormalizedKPI(BaseModel):
    """
    Canonical representation of one cell's KPI snapshot.

    All 15 fields mirror the keys in data/schemas/kpi_mappings.json.
    Fields are Optional[float] — only values present in the source are set.
    Extra keys that don't exist here are forbidden at construction time.
    """

    model_config = ConfigDict(extra="forbid")

    # ── Coverage ──────────────────────────────────────────────────────────────
    rsrp_dbm:                   Optional[float] = None   # dBm, higher is better
    sinr_db:                    Optional[float] = None   # dB,  higher is better

    # ── Capacity ──────────────────────────────────────────────────────────────
    prb_utilization_pct:        Optional[float] = None   # %, lower is better
    spectral_efficiency_bps_hz: Optional[float] = None   # bps/Hz, higher is better
    user_throughput_dl_mbps:    Optional[float] = None   # Mbps, higher is better

    # ── Reliability ───────────────────────────────────────────────────────────
    cssr_pct:                   Optional[float] = None   # %, higher is better
    drop_call_rate_pct:         Optional[float] = None   # %, lower is better
    cell_availability_pct:      Optional[float] = None   # %, higher is better

    # ── Radio quality ─────────────────────────────────────────────────────────
    bler_pct:                   Optional[float] = None   # %, lower is better
    harq_retx_rate_pct:         Optional[float] = None   # %, lower is better
    rlc_retx_rate_pct:          Optional[float] = None   # %, lower is better

    # ── Mobility ──────────────────────────────────────────────────────────────
    handover_failure_rate:      Optional[float] = None   # %, lower is better
    handover_latency_ms:        Optional[float] = None   # ms, lower is better

    # ── QoE ───────────────────────────────────────────────────────────────────
    volte_mos_score:            Optional[float] = None   # 1-5, higher is better
    video_buffering_rate_pct:   Optional[float] = None   # %, lower is better

    # ── Helpers ───────────────────────────────────────────────────────────────

    def populated(self) -> dict[str, float]:
        """Return only non-None fields as a plain dict (safe to write to InfluxDB)."""
        return {k: v for k, v in self.model_dump().items() if v is not None}

    @classmethod
    def from_raw(cls, raw: dict) -> "NormalizedKPI":
        """
        Lenient constructor: keep only recognised field names, coerce to float.
        Unknown keys are logged and dropped — they never reach storage.
        """
        known = set(cls.model_fields)
        clean: dict[str, float] = {}
        unknown: list[str] = []

        for k, v in raw.items():
            if k not in known:
                unknown.append(k)
                continue
            try:
                clean[k] = float(v)
            except (TypeError, ValueError):
                logger.debug("Non-numeric value for %s=%r — dropped", k, v)

        if unknown:
            logger.warning(
                "Stripped %d unrecognised KPI field(s): %s", len(unknown), unknown
            )

        return cls(**clean)

    @classmethod
    def canonical_fields(cls) -> frozenset[str]:
        """All valid KPI field names — useful for validation outside this class."""
        return frozenset(cls.model_fields)


class KPIRecord(BaseModel):
    """Wire format for one cell measurement, ready for InfluxDB storage."""

    model_config = ConfigDict(extra="forbid")

    cell_id:   str
    vendor:    str
    timestamp: str
    kpis:      NormalizedKPI

    def to_influx_record(self) -> dict:
        """Flatten to the dict format expected by influx_client.write_normalized_records."""
        return {
            "cell_id":   self.cell_id,
            "vendor":    self.vendor,
            "timestamp": self.timestamp,
            "kpis":      self.kpis.populated(),
        }
