"""
PostgreSQL async client — alerts, RCA reports, anomaly scores
"""

import json
import logging
from datetime import datetime, timedelta
from typing import Optional

import asyncpg
from config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

_pool: Optional[asyncpg.Pool] = None


def _parse_alert_row(row) -> dict:
    """Convert an asyncpg alert row to a dict, parsing stored JSON string columns."""
    d = dict(row)
    for col in ("recommendations", "kpi_values", "matched_conditions"):
        val = d.get(col)
        if isinstance(val, str):
            try:
                d[col] = json.loads(val)
            except (json.JSONDecodeError, TypeError):
                d[col] = [] if col != "kpi_values" else {}
        elif val is None:
            d[col] = [] if col != "kpi_values" else {}
    if "triggered_at" in d and hasattr(d["triggered_at"], "isoformat"):
        d["triggered_at"] = d["triggered_at"].isoformat()
    return d


async def init_db():
    global _pool
    _pool = await asyncpg.create_pool(settings.postgres_url, min_size=2, max_size=10)
    async with _pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS audit_log (
                id SERIAL PRIMARY KEY,
                ts TIMESTAMPTZ DEFAULT NOW(),
                username TEXT NOT NULL,
                action TEXT NOT NULL,
                resource TEXT DEFAULT '',
                details JSONB DEFAULT '{}',
                ip_address TEXT DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS idx_audit_log_ts ON audit_log(ts DESC);
            CREATE INDEX IF NOT EXISTS idx_audit_log_username ON audit_log(username);
        """)
    logger.info("PostgreSQL pool initialized")


async def get_pool() -> asyncpg.Pool:
    global _pool
    if _pool is None:
        await init_db()
    return _pool


class PostgresClient:
    async def _pool(self) -> asyncpg.Pool:
        return await get_pool()

    # ── Alerts ────────────────────────────────────────────────────────────────

    async def save_alerts(self, alerts: list[dict]) -> int:
        pool = await self._pool()
        async with pool.acquire() as conn:
            count = 0
            for alert in alerts:
                try:
                    await conn.execute(
                        """
                        INSERT INTO alerts (
                            alert_id, rule_id, rule_name, cell_id, vendor,
                            severity, diagnosis, recommendations, kpi_values,
                            matched_conditions, triggered_at
                        ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
                        ON CONFLICT (alert_id) DO UPDATE SET
                            triggered_at = EXCLUDED.triggered_at,
                            kpi_values   = EXCLUDED.kpi_values,
                            diagnosis    = EXCLUDED.diagnosis,
                            status       = 'active'
                        """,
                        alert["alert_id"],
                        alert["rule_id"],
                        alert.get("rule_name"),
                        alert["cell_id"],
                        alert["vendor"],
                        alert["severity"],
                        alert.get("diagnosis"),
                        json.dumps(alert.get("recommendations", [])),
                        json.dumps(alert.get("kpi_values", {})),
                        json.dumps(alert.get("matched_conditions", [])),
                        datetime.fromisoformat(alert["triggered_at"]),
                    )
                    count += 1
                except Exception as e:
                    logger.error(f"Failed to save alert {alert.get('alert_id')}: {e}")
        return count

    async def get_active_alerts(
        self,
        vendor: Optional[str] = None,
        severity: Optional[str] = None,
        offset: int = 0,
        limit: int = 100,
    ) -> tuple[list[dict], int]:
        """Returns (alerts, total_count) for proper DB-backed pagination."""
        pool = await self._pool()
        conditions = ["status = 'active'"]
        params: list = []

        if vendor:
            params.append(vendor)
            conditions.append(f"vendor = ${len(params)}")
        if severity:
            params.append(severity)
            conditions.append(f"severity = ${len(params)}")

        where = " AND ".join(conditions)

        async with pool.acquire() as conn:
            total = await conn.fetchval(
                f"SELECT COUNT(*) FROM alerts WHERE {where}", *params
            )
            params.extend([limit, offset])
            rows = await conn.fetch(
                f"""
                SELECT alert_id, rule_id, rule_name, cell_id, vendor, severity,
                       diagnosis, recommendations, kpi_values, triggered_at, status
                FROM alerts
                WHERE {where}
                ORDER BY
                  CASE severity WHEN 'critical' THEN 1 WHEN 'major' THEN 2 ELSE 3 END,
                  triggered_at DESC
                LIMIT ${len(params) - 1} OFFSET ${len(params)}
                """,
                *params,
            )
        parsed = []
        for r in rows:
            try:
                parsed.append(_parse_alert_row(r))
            except Exception as e:
                logger.warning("Skipping malformed alert row: %s", e)
        return parsed, int(total or 0)

    async def get_alert_history(
        self, cell_id: Optional[str] = None, hours: int = 24
    ) -> list[dict]:
        pool = await self._pool()
        since = datetime.utcnow() - timedelta(hours=hours)
        async with pool.acquire() as conn:
            if cell_id:
                rows = await conn.fetch(
                    "SELECT * FROM alerts WHERE cell_id=$1 AND triggered_at > $2 ORDER BY triggered_at DESC",
                    cell_id, since,
                )
            else:
                rows = await conn.fetch(
                    "SELECT * FROM alerts WHERE triggered_at > $1 ORDER BY triggered_at DESC LIMIT 200",
                    since,
                )
        return [_parse_alert_row(r) for r in rows]

    async def acknowledge_alert(self, alert_id: str, user: str):
        pool = await self._pool()
        async with pool.acquire() as conn:
            await conn.execute(
                "UPDATE alerts SET status='acknowledged', acknowledged_at=NOW(), acknowledged_by=$1 WHERE alert_id=$2",
                user, alert_id,
            )

    async def get_alert_stats(self) -> dict:
        pool = await self._pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT severity, COUNT(*) as count
                FROM alerts WHERE status='active'
                GROUP BY severity
                """
            )
            total = await conn.fetchval(
                "SELECT COUNT(*) FROM alerts WHERE triggered_at > NOW() - INTERVAL '24 hours'"
            )
        return {
            "by_severity": {r["severity"]: r["count"] for r in rows},
            "last_24h": total,
        }

    # ── RCA Reports ───────────────────────────────────────────────────────────

    async def save_rca_report(self, report: dict):
        pool = await self._pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO rca_reports (
                    report_id, cell_id, vendor, root_cause, root_cause_category,
                    confidence, evidence, cause_chain, impact_assessment,
                    recommendations, feature_importance, kpi_snapshot, generated_at
                ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)
                ON CONFLICT (report_id) DO NOTHING
                """,
                report["report_id"],
                report["cell_id"],
                report["vendor"],
                report.get("root_cause"),
                report.get("root_cause_category"),
                report.get("confidence"),
                json.dumps(report.get("evidence", [])),
                json.dumps(report.get("cause_chain", [])),
                report.get("impact_assessment"),
                json.dumps(report.get("recommendations", [])),
                json.dumps(report.get("feature_importance", [])),
                json.dumps(report.get("kpi_snapshot", {})),
                datetime.fromisoformat(report.get("generated_at", datetime.utcnow().isoformat())),
            )

    # ── Anomaly Scores ────────────────────────────────────────────────────────

    async def save_anomaly_score(self, cell_id: str, vendor: str, score: float, is_anomaly: bool, features: dict = None):
        pool = await self._pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO anomaly_scores (cell_id, vendor, score, is_anomaly, features, scored_at)
                VALUES ($1,$2,$3,$4,$5,$6)
                """,
                cell_id, vendor, score, is_anomaly, json.dumps(features or {}), datetime.utcnow(),
            )

    async def get_latest_anomaly_score(self, cell_id: str, vendor: str) -> dict:
        pool = await self._pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT score, is_anomaly, scored_at
                FROM anomaly_scores
                WHERE cell_id=$1 AND vendor=$2
                ORDER BY scored_at DESC LIMIT 1
                """,
                cell_id, vendor,
            )
        if row:
            return {"score": row["score"], "is_anomaly": row["is_anomaly"], "timestamp": row["scored_at"].isoformat()}
        return {"score": None, "is_anomaly": False, "timestamp": None}

    # ── Audit Log ─────────────────────────────────────────────────────────────

    async def save_audit_log(
        self,
        username: str,
        action: str,
        resource: str = "",
        details: dict = None,
        ip_address: str = "",
    ) -> None:
        try:
            pool = await self._pool()
            async with pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO audit_log (username, action, resource, details, ip_address)
                    VALUES ($1, $2, $3, $4, $5)
                    """,
                    username,
                    action,
                    resource or "",
                    json.dumps(details or {}),
                    ip_address or "",
                )
        except Exception as e:
            logger.warning("audit_log_save_failed: %s", e)

    async def get_audit_log(
        self,
        page: int = 1,
        page_size: int = 50,
        username: Optional[str] = None,
        action: Optional[str] = None,
    ) -> dict:
        pool = await self._pool()
        conditions = []
        params: list = []
        if username:
            params.append(username)
            conditions.append(f"username = ${len(params)}")
        if action:
            params.append(f"%{action}%")
            conditions.append(f"action ILIKE ${len(params)}")
        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        offset = (page - 1) * page_size
        async with pool.acquire() as conn:
            total = await conn.fetchval(f"SELECT COUNT(*) FROM audit_log {where}", *params)
            params.extend([page_size, offset])
            rows = await conn.fetch(
                f"SELECT id, ts, username, action, resource, details, ip_address FROM audit_log {where} ORDER BY ts DESC LIMIT ${len(params)-1} OFFSET ${len(params)}",
                *params,
            )
        items = []
        for r in rows:
            d = dict(r)
            d["ts"] = d["ts"].isoformat() if hasattr(d["ts"], "isoformat") else str(d["ts"])
            if isinstance(d.get("details"), str):
                try:
                    d["details"] = json.loads(d["details"])
                except Exception:
                    d["details"] = {}
            items.append(d)
        return {
            "items": items,
            "pagination": {
                "page": page,
                "page_size": page_size,
                "total": int(total or 0),
                "total_pages": max(1, -(-int(total or 0) // page_size)),
            },
        }


# Singleton
pg_client = PostgresClient()
