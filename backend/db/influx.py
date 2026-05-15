"""
InfluxDB v2 Client — time-series KPI storage
"""

from datetime import datetime, timedelta, timezone
from typing import Optional
import logging

from influxdb_client import InfluxDBClient, Point, WritePrecision
from influxdb_client.client.write_api import ASYNCHRONOUS

from config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


class InfluxClient:
    def __init__(self):
        self._client: Optional[InfluxDBClient] = None
        self._write_api = None
        self._query_api = None

    def _get_client(self) -> InfluxDBClient:
        if self._client is None:
            self._client = InfluxDBClient(
                url=settings.influxdb_url,
                token=settings.influxdb_token,
                org=settings.influxdb_org,
            )
            self._write_api = self._client.write_api(write_options=ASYNCHRONOUS)
            self._query_api = self._client.query_api()
        return self._client

    async def write_normalized_records(self, records: list[dict], vendor: str) -> int:
        """Write normalized KPI records to InfluxDB."""
        self._get_client()
        points = []

        for rec in records:
            cell_id = rec.get("cell_id", "UNKNOWN")
            ts_raw = rec.get("timestamp", None)
            try:
                ts = datetime.fromisoformat(ts_raw).replace(tzinfo=timezone.utc) if ts_raw else datetime.now(timezone.utc)
            except (ValueError, TypeError):
                ts = datetime.now(timezone.utc)
            kpis = rec.get("kpis", {})

            for kpi_name, value in kpis.items():
                if value is None:
                    continue
                try:
                    point = (
                        Point("ran_kpi")
                        .tag("cell_id", cell_id)
                        .tag("vendor", vendor)
                        .tag("kpi_name", kpi_name)
                        .field("value", float(value))
                        .time(ts)
                    )
                    points.append(point)
                except Exception as e:
                    logger.warning(f"Skip point {kpi_name}={value}: {e}")

        if points:
            self._write_api.write(
                bucket=settings.influxdb_bucket,
                org=settings.influxdb_org,
                record=points,
            )

        return len(points)

    async def get_latest_snapshot(self, cell_id: str, vendor: str) -> Optional[dict]:
        """Get the most recent KPI values for a cell."""
        self._get_client()

        query = f'''
        from(bucket: "{settings.influxdb_bucket}")
          |> range(start: -2h)
          |> filter(fn: (r) => r["_measurement"] == "ran_kpi")
          |> filter(fn: (r) => r["cell_id"] == "{cell_id}")
          |> filter(fn: (r) => r["vendor"] == "{vendor}")
          |> last()
          |> pivot(rowKey: ["_time"], columnKey: ["kpi_name"], valueColumn: "_value")
        '''

        try:
            tables = self._query_api.query(query, org=settings.influxdb_org)
            result = {}
            for table in tables:
                for record in table.records:
                    for kpi_name, value in record.values.items():
                        if kpi_name.startswith("_") or kpi_name in ("result", "table", "cell_id", "vendor"):
                            continue
                        if isinstance(value, (int, float)):
                            result[kpi_name] = round(value, 4)
            return result if result else None
        except Exception as e:
            logger.error(f"InfluxDB snapshot query failed: {e}")
            return None

    async def query_timeseries(
        self,
        cell_id: str,
        kpi_name: str,
        vendor: str,
        start: datetime,
    ) -> list[dict]:
        """Get time-series data for a specific KPI."""
        self._get_client()

        start_str = start.strftime("%Y-%m-%dT%H:%M:%SZ")
        query = f'''
        from(bucket: "{settings.influxdb_bucket}")
          |> range(start: {start_str})
          |> filter(fn: (r) => r["_measurement"] == "ran_kpi")
          |> filter(fn: (r) => r["cell_id"] == "{cell_id}")
          |> filter(fn: (r) => r["vendor"] == "{vendor}")
          |> filter(fn: (r) => r["kpi_name"] == "{kpi_name}")
          |> sort(columns: ["_time"])
        '''

        try:
            tables = self._query_api.query(query, org=settings.influxdb_org)
            series = []
            for table in tables:
                for record in table.records:
                    series.append({
                        "timestamp": record.get_time().isoformat(),
                        "value": round(record.get_value(), 4),
                    })
            return series
        except Exception as e:
            logger.error(f"InfluxDB timeseries query failed: {e}")
            return []

    async def list_cells(self, vendor: Optional[str] = None) -> list[dict]:
        """List all cells with their last seen timestamp."""
        vendor_filter = f'|> filter(fn: (r) => r["vendor"] == "{vendor}")' if vendor else ""
        query = f'''
        from(bucket: "{settings.influxdb_bucket}")
          |> range(start: -24h)
          |> filter(fn: (r) => r["_measurement"] == "ran_kpi")
          {vendor_filter}
          |> group(columns: ["cell_id", "vendor"])
          |> last()
        '''

        try:
            self._get_client()
            tables = self._query_api.query(query, org=settings.influxdb_org)
            cells = []
            seen = set()
            for table in tables:
                for record in table.records:
                    cell_id = record.values.get("cell_id")
                    v = record.values.get("vendor")
                    if not cell_id or not v:
                        continue
                    key = (cell_id, v)
                    if key not in seen:
                        seen.add(key)
                        cells.append({
                            "cell_id": cell_id,
                            "vendor": v,
                            "last_seen": record.get_time().isoformat() if record.get_time() else None,
                        })
            return sorted(cells, key=lambda c: (c["cell_id"], c["vendor"]))
        except Exception as e:
            logger.error(f"InfluxDB list cells failed: {e}")
            return []

    async def get_network_summary(self) -> dict:
        """Aggregate KPI summary across all vendors."""
        self._get_client()

        query = f'''
        from(bucket: "{settings.influxdb_bucket}")
          |> range(start: -1h)
          |> filter(fn: (r) => r["_measurement"] == "ran_kpi")
          |> filter(fn: (r) => r["kpi_name"] == "sinr_db" or
                               r["kpi_name"] == "rsrp_dbm" or
                               r["kpi_name"] == "prb_utilization_pct" or
                               r["kpi_name"] == "cssr_pct" or
                               r["kpi_name"] == "drop_call_rate_pct" or
                               r["kpi_name"] == "user_throughput_dl_mbps")
          |> mean()
          |> group(columns: ["vendor", "kpi_name"])
        '''

        try:
            tables = self._query_api.query(query, org=settings.influxdb_org)
            summary: dict = {}
            for table in tables:
                for record in table.records:
                    vendor = record.values.get("vendor", "unknown")
                    kpi = record.values.get("kpi_name", "")
                    val = record.get_value()
                    if vendor not in summary:
                        summary[vendor] = {}
                    if kpi and val is not None:
                        summary[vendor][kpi] = round(val, 3)
            return {"vendors": summary, "timestamp": datetime.utcnow().isoformat()}
        except Exception as e:
            logger.error(f"Network summary query failed: {e}")
            return {}

    async def query_vendor_aggregate(
        self, kpi_name: str, vendor: str, hours: int = 24
    ) -> list[dict]:
        """Get hourly aggregated KPI for a vendor (for cross-vendor comparison)."""
        self._get_client()

        query = f'''
        from(bucket: "{settings.influxdb_bucket}")
          |> range(start: -{hours}h)
          |> filter(fn: (r) => r["_measurement"] == "ran_kpi")
          |> filter(fn: (r) => r["vendor"] == "{vendor}")
          |> filter(fn: (r) => r["kpi_name"] == "{kpi_name}")
          |> group(columns: ["vendor"])
          |> aggregateWindow(every: 1h, fn: mean, createEmpty: false)
          |> sort(columns: ["_time"])
        '''

        try:
            tables = self._query_api.query(query, org=settings.influxdb_org)
            return [
                {"timestamp": r.get_time().isoformat(), "value": round(r.get_value(), 3)}
                for table in tables
                for r in table.records
                if r.get_value() is not None
            ]
        except Exception as e:
            logger.error(f"Vendor aggregate query failed: {e}")
            return []

    async def get_capacity_risk_cells(self, vendor: Optional[str] = None) -> list[dict]:
        """Get cells with PRB utilization > 70% in last hour."""
        self._get_client()

        vendor_filter = f'|> filter(fn: (r) => r["vendor"] == "{vendor}")' if vendor else ""
        query = f'''
        from(bucket: "{settings.influxdb_bucket}")
          |> range(start: -1h)
          |> filter(fn: (r) => r["_measurement"] == "ran_kpi")
          |> filter(fn: (r) => r["kpi_name"] == "prb_utilization_pct")
          {vendor_filter}
          |> mean()
          |> filter(fn: (r) => r["_value"] > 70.0)
          |> sort(columns: ["_value"], desc: true)
        '''

        try:
            tables = self._query_api.query(query, org=settings.influxdb_org)
            return [
                {
                    "cell_id": r.values.get("cell_id"),
                    "vendor": r.values.get("vendor"),
                    "prb_utilization_avg": round(r.get_value(), 1),
                    "risk_level": "critical" if r.get_value() > 85 else "warning",
                }
                for table in tables
                for r in table.records
            ]
        except Exception as e:
            logger.error(f"Capacity risk query failed: {e}")
            return []

    async def get_worst_cells(self, kpi_name: str, limit: int = 5, ascending: bool = True) -> list[dict]:
        """Get top N cells ranked by a KPI (ascending=True means worst-first for SINR/RSRP)."""
        self._get_client()
        query = f'''
        from(bucket: "{settings.influxdb_bucket}")
          |> range(start: -1h)
          |> filter(fn: (r) => r["_measurement"] == "ran_kpi")
          |> filter(fn: (r) => r["kpi_name"] == "{kpi_name}")
          |> group(columns: ["cell_id", "vendor"])
          |> mean()
          |> group()
          |> sort(columns: ["_value"], desc: {"false" if ascending else "true"})
          |> limit(n: {limit})
        '''
        try:
            tables = self._query_api.query(query, org=settings.influxdb_org)
            return [
                {
                    "cell_id": r.values.get("cell_id"),
                    "vendor": r.values.get("vendor"),
                    kpi_name: round(r.get_value(), 2),
                }
                for table in tables
                for r in table.records
            ]
        except Exception as e:
            logger.error(f"Worst cells query failed: {e}")
            return []

    # ── Retention ─────────────────────────────────────────────────────────────

    async def get_retention(self) -> dict:
        import asyncio
        def _sync():
            client = self._get_client()
            buckets_api = client.buckets_api()
            bucket = buckets_api.find_bucket_by_name(settings.influxdb_bucket)
            if bucket and bucket.retention_rules:
                secs = bucket.retention_rules[0].every_seconds
                return {
                    "bucket": settings.influxdb_bucket,
                    "retention_seconds": secs,
                    "retention_hours": round(secs / 3600) if secs else None,
                    "retention_days": round(secs / 86400) if secs else None,
                    "infinite": secs == 0,
                }
            return {"bucket": settings.influxdb_bucket, "retention_seconds": 0, "infinite": True}
        return await asyncio.to_thread(_sync)

    async def set_retention(self, hours: int) -> dict:
        import asyncio
        from influxdb_client import BucketRetentionRules
        def _sync():
            client = self._get_client()
            buckets_api = client.buckets_api()
            bucket = buckets_api.find_bucket_by_name(settings.influxdb_bucket)
            if not bucket:
                raise ValueError(f"Bucket '{settings.influxdb_bucket}' not found")
            seconds = hours * 3600
            bucket.retention_rules = [BucketRetentionRules(type="expire", every_seconds=seconds)]
            buckets_api.update_bucket(bucket)
            return {"bucket": settings.influxdb_bucket, "retention_hours": hours, "retention_seconds": seconds, "updated": True}
        return await asyncio.to_thread(_sync)


# Singleton
influx_client = InfluxClient()
