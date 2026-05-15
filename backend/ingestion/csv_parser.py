"""
Multi-vendor CSV Parser — Nokia NetAct and Huawei U2000 formats
"""

import csv
import io
from datetime import datetime
from typing import Union

from normalization.vendor_mapper import vendor_mapper

# Timestamp column names per vendor
TIMESTAMP_COLS = {
    "nokia":  ["PERIOD_START_TIME", "DateTime", "Period Start Time"],
    "huawei": ["Start Time", "StartTime", "DATE_TIME"],
    "ericsson": ["DateTime", "PERIOD_START_TIME"],
}

# Cell ID column names per vendor
CELL_ID_COLS = {
    "nokia":  ["MOID", "Cell Name", "CellName"],
    "huawei": ["Cell Name", "CellName", "CELLNAME"],
    "ericsson": ["Cell", "CellId", "CELL_ID"],
}


class VendorCSVParser:
    def __init__(self, vendor: str):
        self.vendor = vendor.lower()

    def parse(self, source: Union[str, io.StringIO]) -> list[dict]:
        """
        Parse a vendor CSV file and return normalized KPI records.

        Returns list of:
        {
            "cell_id": str,
            "vendor": str,
            "timestamp": ISO8601 str,
            "kpis": {kpi_name: float, ...},
            "raw": {counter_name: raw_value, ...},
        }
        """
        if isinstance(source, str):
            source = io.StringIO(source)

        reader = csv.DictReader(source)
        headers = reader.fieldnames or []

        ts_col = self._find_col(headers, TIMESTAMP_COLS.get(self.vendor, []))
        id_col = self._find_col(headers, CELL_ID_COLS.get(self.vendor, []))

        records = []
        for row in reader:
            raw_dict = {}
            for key, val in row.items():
                if key in (ts_col, id_col, "VENDOR", "Vendor", "eNodeB Name", "eNodeBName"):
                    continue
                try:
                    raw_dict[key] = float(val)
                except (ValueError, TypeError):
                    pass

            cell_id = row.get(id_col, "UNKNOWN") if id_col else "UNKNOWN"
            timestamp = self._parse_timestamp(row.get(ts_col, "") if ts_col else "")
            normalized = vendor_mapper.normalize_row(raw_dict, self.vendor)

            if not normalized:
                continue

            records.append({
                "cell_id": str(cell_id).strip(),
                "vendor": self.vendor,
                "timestamp": timestamp,
                "kpis": normalized,
                "raw": raw_dict,
            })

        return records

    def _find_col(self, headers: list[str], candidates: list[str]) -> str | None:
        for col in candidates:
            if col in headers:
                return col
        # Case-insensitive fallback
        lower_headers = {h.lower(): h for h in headers}
        for col in candidates:
            if col.lower() in lower_headers:
                return lower_headers[col.lower()]
        return None

    def _parse_timestamp(self, raw: str) -> str:
        """Normalize various timestamp formats to ISO8601."""
        formats = [
            "%Y-%m-%d %H:%M:%S",
            "%Y/%m/%d %H:%M",
            "%Y-%m-%dT%H:%M:%SZ",
            "%Y-%m-%dT%H:%M:%S",
            "%d/%m/%Y %H:%M",
        ]
        for fmt in formats:
            try:
                return datetime.strptime(raw.strip(), fmt).isoformat()
            except (ValueError, AttributeError):
                continue
        return datetime.utcnow().isoformat()
