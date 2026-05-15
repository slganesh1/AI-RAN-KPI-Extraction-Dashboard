"""
Vendor Counter → Normalized KPI Mapper
Handles Ericsson, Nokia, Huawei counter name differences.
"""

import json
import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

_MAPPINGS_PATH = Path(__file__).resolve().parents[2] / "data" / "schemas" / "kpi_mappings.json"

with open(_MAPPINGS_PATH) as f:
    _REGISTRY = json.load(f)["kpi_registry"]

# Build reverse lookup: vendor_counter_name → (kpi_name, vendor)
_REVERSE_MAP: dict[str, tuple[str, str]] = {}

for kpi_name, kpi_def in _REGISTRY.items():
    for vendor, counters in kpi_def.get("vendor_counters", {}).items():
        for key in ("counter", "numerator", "denominator"):
            if key in counters:
                _REVERSE_MAP[counters[key].lower()] = (kpi_name, vendor)


class VendorMapper:
    """Normalizes vendor-specific counter names into standard KPI names."""

    SUPPORTED_VENDORS = ["ericsson", "nokia", "huawei"]

    def get_kpi_meta(self, kpi_name: str) -> Optional[dict]:
        return _REGISTRY.get(kpi_name)

    def resolve_counter(self, counter_name: str) -> Optional[tuple[str, str]]:
        """Return (kpi_name, vendor) for a raw counter name, or None."""
        return _REVERSE_MAP.get(counter_name.lower())

    def get_vendor_counters(self, kpi_name: str, vendor: str) -> Optional[dict]:
        """Return the counter definitions for a specific KPI + vendor."""
        kpi = _REGISTRY.get(kpi_name)
        if not kpi:
            return None
        return kpi.get("vendor_counters", {}).get(vendor.lower())

    def normalize_row(self, raw_row: dict, vendor: str) -> dict:
        """
        Convert a raw vendor CSV/XML row into normalized KPI dict.
        raw_row: {counter_name: value, ...}
        Returns: {kpi_name: value, ...}
        """
        normalized = {}
        vendor = vendor.lower()

        for kpi_name, kpi_def in _REGISTRY.items():
            vc = kpi_def.get("vendor_counters", {}).get(vendor)
            if not vc:
                continue

            if "counter" in vc:
                raw_val = raw_row.get(vc["counter"])
                if raw_val is not None:
                    try:
                        normalized[kpi_name] = float(raw_val)
                    except (ValueError, TypeError):
                        pass

            elif "numerator" in vc and "denominator" in vc:
                num = raw_row.get(vc["numerator"])
                den = raw_row.get(vc["denominator"])
                if num is not None and den is not None:
                    try:
                        num, den = float(num), float(den)
                        if den > 0:
                            # Apply formula based on KPI
                            formula = kpi_def.get("formula", "")
                            if "* 100" in formula or "_pct" in kpi_name or "_rate" in kpi_name:
                                normalized[kpi_name] = round((num / den) * 100, 3)
                            else:
                                normalized[kpi_name] = round(num / den, 3)
                    except (ValueError, TypeError):
                        pass

        return normalized

    def get_thresholds(self, kpi_name: str) -> dict:
        """Return warning/critical thresholds for a KPI."""
        kpi = _REGISTRY.get(kpi_name, {})
        return {
            "warning": kpi.get("threshold_warning"),
            "critical": kpi.get("threshold_critical"),
            "direction": kpi.get("direction", "lower_is_better"),
            "unit": kpi.get("unit", ""),
        }

    def check_threshold(self, kpi_name: str, value: float) -> Optional[str]:
        """Return 'critical', 'warning', or None based on thresholds."""
        meta = self._REGISTRY_get(kpi_name)
        if not meta:
            return None

        direction = meta.get("direction", "lower_is_better")
        warn = meta.get("threshold_warning")
        crit = meta.get("threshold_critical")

        if direction == "lower_is_better":
            if crit is not None and value >= crit:
                return "critical"
            if warn is not None and value >= warn:
                return "warning"
        else:  # higher_is_better
            if crit is not None and value <= crit:
                return "critical"
            if warn is not None and value <= warn:
                return "warning"

        return None

    def _REGISTRY_get(self, kpi_name: str) -> Optional[dict]:
        return _REGISTRY.get(kpi_name)

    def coerce_and_validate(self, kpis: dict) -> dict:
        """
        Validate an already-canonical KPI dict (e.g. from Kafka 'kpis' field).
        - Strips any key not in NormalizedKPI (unknown fields never reach InfluxDB)
        - Coerces remaining values to float
        - Logs a warning when unknown fields are found

        Use this for every ingestion path that receives pre-normalized data.
        Paths that start from raw vendor counters should use normalize_row() instead.
        """
        from normalization.kpi_schema import NormalizedKPI
        return NormalizedKPI.from_raw(kpis).populated()

    def list_kpis(self, category: Optional[str] = None) -> list[dict]:
        """List all KPIs, optionally filtered by category."""
        result = []
        for name, meta in _REGISTRY.items():
            if category and meta.get("category") != category:
                continue
            result.append({
                "kpi_name": name,
                "display_name": meta.get("display_name", name),
                "category": meta.get("category"),
                "unit": meta.get("unit"),
                "direction": meta.get("direction"),
                "threshold_warning": meta.get("threshold_warning"),
                "threshold_critical": meta.get("threshold_critical"),
            })
        return result


# Singleton
vendor_mapper = VendorMapper()
