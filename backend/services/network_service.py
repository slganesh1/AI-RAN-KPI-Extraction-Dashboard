"""
NetworkInsightService — assembles grounding context for LLM agents.

Owns the multi-query fan-out that builds the structured KPI block
injected into every LLM system prompt. Keeping this here lets ChatAgent
stay pure LLM orchestration with no direct DB imports.

Used by: agents/chat_agent.py
"""
from __future__ import annotations

import logging
import re

logger = logging.getLogger(__name__)


class NetworkInsightService:

    async def build_chat_context(self, query: str) -> str:
        """
        Fan out to InfluxDB + Postgres to collect the data most likely
        relevant to *query*, then return a structured text block ready
        to paste into a system prompt.
        """
        from services.kpi_service import kpi_service
        from db.postgres import pg_client

        parts: list[str] = []
        q = query.lower()

        try:
            # 1. Always: vendor-level 1 h averages (cache hit most of the time)
            summary = await kpi_service.get_network_summary()
            if summary.get("vendors"):
                parts.append("=== LIVE NETWORK SUMMARY (last 1h averages) ===")
                for vendor, kpis in summary["vendors"].items():
                    kpi_str = ", ".join(f"{k}: {v}" for k, v in kpis.items())
                    parts.append(f"  {vendor.upper()}: {kpi_str}")

            # 2. Always: cells approaching PRB saturation
            at_risk = await kpi_service.get_capacity_risk_cells()
            if at_risk:
                parts.append("\n=== CAPACITY RISK CELLS (PRB > 70%) ===")
                for c in at_risk[:5]:
                    parts.append(
                        f"  {c['cell_id']} ({c['vendor']}): "
                        f"PRB={c['prb_utilization_avg']}% [{c['risk_level']}]"
                    )

            # 3. Conditional: worst SINR when query touches coverage / interference
            if any(w in q for w in ["sinr", "coverage", "interference", "worst", "bad", "poor"]):
                worst_sinr = await kpi_service.get_worst_cells("sinr_db", limit=5, ascending=True)
                if worst_sinr:
                    parts.append("\n=== WORST SINR CELLS (lowest 5) ===")
                    for c in worst_sinr:
                        parts.append(
                            f"  {c['cell_id']} ({c['vendor']}): SINR={c['sinr_db']} dB"
                        )

            # 4. Conditional: worst RSRP when query mentions signal / coverage / weak
            if any(w in q for w in ["rsrp", "signal", "coverage", "weak", "worst"]):
                worst_rsrp = await kpi_service.get_worst_cells("rsrp_dbm", limit=5, ascending=True)
                if worst_rsrp:
                    parts.append("\n=== WORST RSRP CELLS (lowest 5) ===")
                    for c in worst_rsrp:
                        parts.append(
                            f"  {c['cell_id']} ({c['vendor']}): RSRP={c['rsrp_dbm']} dBm"
                        )

            # 5. Conditional: cell snapshot when the query mentions a specific cell ID
            cell_match = re.search(r"(cell[_\s]?\d+|[a-z]+_cell[_\s]?\d+)", q)
            if cell_match:
                raw_cell = cell_match.group(0).upper().replace(" ", "_")
                vendor_hint = next(
                    (v for v in ["ericsson", "nokia", "huawei"] if v in q), "ericsson"
                )
                snapshot = await kpi_service.get_snapshot(raw_cell, vendor_hint)
                if snapshot:
                    parts.append(f"\n=== CELL SNAPSHOT: {raw_cell} ({vendor_hint}) ===")
                    for k, v in snapshot.items():
                        parts.append(f"  {k}: {v}")

            # 6. Active alerts — top 3, non-fatal if Postgres is unavailable
            try:
                alerts = await pg_client.get_active_alerts(limit=5)
                if alerts:
                    parts.append(f"\n=== ACTIVE ALERTS ({len(alerts)} shown) ===")
                    for a in alerts[:3]:
                        parts.append(
                            f"  [{a.get('severity', '?').upper()}] "
                            f"{a.get('cell_id')} — {a.get('alert_type')}"
                        )
            except Exception:
                pass

        except Exception as e:
            logger.warning("KPI context fetch failed: %s", e)
            return "KPI database available. Live data may still be loading."

        return (
            "\n".join(parts)
            if parts
            else "Live KPI data available. Ask about specific cells or vendors."
        )


network_insight_service = NetworkInsightService()
