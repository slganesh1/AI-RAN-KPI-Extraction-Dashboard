"""
Locust load test — AI-RAN KPI Dashboard

Usage:
  locust -f tests/load/locustfile.py --host=http://localhost:8000

  # Headless (CI):
  locust -f tests/load/locustfile.py --host=http://localhost:8000 \
         --users=50 --spawn-rate=5 --run-time=2m --headless \
         --csv=results/load_test

Target scenario:
  - 50–200 concurrent virtual users
  - KPI polling dominates (60 % of traffic) — realistic dashboard refresh
  - Alert checks second-most frequent (20 %)
  - Network summary and worst-cells periodic (10 % each)
  - RCA and anomaly scoring under load (5 % each)

All users authenticate once during on_start and reuse the JWT.
"""

from __future__ import annotations

import random
import time
from locust import HttpUser, task, between, events


# ── Shared helpers ─────────────────────────────────────────────────────────────

VENDORS    = ["ericsson", "nokia", "huawei"]
CELL_IDS   = [f"CELL_{i:03d}" for i in range(1, 21)]   # CELL_001 … CELL_020
KPI_NAMES  = [
    "rsrp_dbm", "sinr_db", "prb_utilization_pct",
    "bler_pct", "drop_call_rate_pct", "cssr_pct",
]
RULE_IDS   = ["CONGESTION", "COVERAGE_ISSUE", "HIGH_DROP_RATE"]


def _login(client, username: str, password: str) -> str | None:
    """Authenticate and return the JWT access token, or None on failure."""
    with client.post(
        "/api/auth/token",
        data={"username": username, "password": password},
        catch_response=True,
        name="/api/auth/token",
    ) as resp:
        if resp.status_code == 200:
            body = resp.json()
            token = (body.get("data") or body).get("access_token")
            resp.success()
            return token
        resp.failure(f"Login failed: {resp.status_code}")
        return None


def _auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# ── User classes ───────────────────────────────────────────────────────────────

class KpiApiUser(HttpUser):
    """
    Simulates a dashboard operator who regularly polls KPI data.
    60 % of total traffic — highest weight.
    """
    weight     = 6
    wait_time  = between(1, 3)

    def on_start(self):
        self.token   = _login(self.client, "admin", "ranpassword123")
        self.headers = _auth_headers(self.token) if self.token else {}
        self.vendor  = random.choice(VENDORS)
        self.cell_id = random.choice(CELL_IDS)

    # ── Tasks ──────────────────────────────────────────────────────────────────

    @task(5)
    def get_kpi_snapshot(self):
        cell_id = random.choice(CELL_IDS)
        vendor  = random.choice(VENDORS)
        self.client.get(
            f"/api/v1/kpi/snapshot?cell_id={cell_id}&vendor={vendor}",
            headers=self.headers,
            name="/api/v1/kpi/snapshot",
        )

    @task(3)
    def list_cells_paginated(self):
        page      = random.randint(1, 3)
        page_size = random.choice([10, 20, 50])
        self.client.get(
            f"/api/v1/kpi/cells?page={page}&page_size={page_size}&vendor={self.vendor}",
            headers=self.headers,
            name="/api/v1/kpi/cells",
        )

    @task(3)
    def get_timeseries(self):
        cell_id  = random.choice(CELL_IDS)
        kpi_name = random.choice(KPI_NAMES)
        vendor   = random.choice(VENDORS)
        hours    = random.choice([6, 12, 24, 48])
        self.client.get(
            f"/api/v1/kpi/timeseries?cell_id={cell_id}&kpi_name={kpi_name}"
            f"&vendor={vendor}&hours={hours}",
            headers=self.headers,
            name="/api/v1/kpi/timeseries",
        )

    @task(2)
    def list_kpis(self):
        category = random.choice(["coverage", "capacity", "mobility", None])
        url      = "/api/v1/kpi/list"
        if category:
            url += f"?category={category}"
        self.client.get(url, headers=self.headers, name="/api/v1/kpi/list")

    @task(1)
    def vendor_compare(self):
        kpi_name = random.choice(KPI_NAMES)
        hours    = random.choice([24, 48])
        self.client.get(
            f"/api/v1/kpi/vendor-compare?kpi_name={kpi_name}&hours={hours}",
            headers=self.headers,
            name="/api/v1/kpi/vendor-compare",
        )


class AlertUser(HttpUser):
    """
    Simulates a NOC engineer monitoring alerts.
    20 % of total traffic.
    """
    weight    = 2
    wait_time = between(2, 5)

    def on_start(self):
        self.token   = _login(self.client, "engineer", "engineer123")
        self.headers = _auth_headers(self.token) if self.token else {}

    @task(5)
    def get_active_alerts(self):
        severity = random.choice(["critical", "major", "minor", None])
        vendor   = random.choice([*VENDORS, None])
        params   = []
        if severity:
            params.append(f"severity={severity}")
        if vendor:
            params.append(f"vendor={vendor}")
        qs = "?" + "&".join(params) if params else ""
        self.client.get(
            f"/api/v1/alerts/active{qs}",
            headers=self.headers,
            name="/api/v1/alerts/active",
        )

    @task(3)
    def get_alert_history(self):
        hours = random.choice([6, 12, 24, 48])
        page  = random.randint(1, 3)
        self.client.get(
            f"/api/v1/alerts/history?hours={hours}&page={page}&page_size=20",
            headers=self.headers,
            name="/api/v1/alerts/history",
        )

    @task(1)
    def get_alert_stats(self):
        self.client.get(
            "/api/v1/alerts/stats",
            headers=self.headers,
            name="/api/v1/alerts/stats",
        )

    @task(1)
    def acknowledge_random_alert(self):
        # Simulate acknowledging an alert — will 404 in most cases, that's expected
        import uuid
        alert_id = str(uuid.uuid4())
        with self.client.patch(
            f"/api/v1/alerts/{alert_id}/acknowledge",
            headers=self.headers,
            catch_response=True,
            name="/api/v1/alerts/:id/acknowledge",
        ) as resp:
            # 404 is acceptable — alert may not exist in test load environment
            if resp.status_code in (200, 404):
                resp.success()
            else:
                resp.failure(f"Unexpected: {resp.status_code}")


class NetworkOpsUser(HttpUser):
    """
    Simulates an operations user viewing the network-level summary and worst cells.
    10 % of total traffic.
    """
    weight    = 1
    wait_time = between(5, 15)

    def on_start(self):
        self.token   = _login(self.client, "admin", "ranpassword123")
        self.headers = _auth_headers(self.token) if self.token else {}

    @task(3)
    def get_network_summary(self):
        vendor = random.choice([*VENDORS, None])
        qs     = f"?vendor={vendor}" if vendor else ""
        self.client.get(
            f"/api/v1/kpi/summary{qs}",
            headers=self.headers,
            name="/api/v1/kpi/summary",
        )

    @task(2)
    def get_worst_cells(self):
        limit  = random.choice([5, 10, 20])
        vendor = random.choice([*VENDORS, None])
        qs     = f"?limit={limit}"
        if vendor:
            qs += f"&vendor={vendor}"
        self.client.get(
            f"/api/v1/kpi/worst-cells{qs}",
            headers=self.headers,
            name="/api/v1/kpi/worst-cells",
        )

    @task(1)
    def get_anomaly_scores(self):
        vendor    = random.choice([*VENDORS, None])
        threshold = round(random.uniform(0.3, 0.9), 2)
        params    = [f"threshold={threshold}"]
        if vendor:
            params.append(f"vendor={vendor}")
        self.client.get(
            f"/api/v1/predict/anomaly-scores?{'&'.join(params)}",
            headers=self.headers,
            name="/api/v1/predict/anomaly-scores",
        )


class RcaUser(HttpUser):
    """
    Simulates a senior engineer triggering RCA on degraded cells.
    Low weight — RCA is expensive (LLM call).
    """
    weight    = 1
    wait_time = between(10, 30)

    def on_start(self):
        self.token   = _login(self.client, "admin", "ranpassword123")
        self.headers = _auth_headers(self.token) if self.token else {}

    @task(1)
    def trigger_rca(self):
        cell_id = random.choice(CELL_IDS)
        vendor  = random.choice(VENDORS)
        with self.client.get(
            f"/api/v1/rca/analyze?cell_id={cell_id}&vendor={vendor}",
            headers=self.headers,
            catch_response=True,
            name="/api/v1/rca/analyze",
            timeout=30,
        ) as resp:
            # 200 OK or 503 (LLM unavailable) are both acceptable under load
            if resp.status_code in (200, 422, 503):
                resp.success()
            else:
                resp.failure(f"RCA returned {resp.status_code}")


# ── Event hooks for CSV export of custom stats ─────────────────────────────────

@events.quitting.add_listener
def on_quitting(environment, **kwargs):
    stats = environment.stats
    total = stats.total
    print(
        f"\n[LOAD TEST SUMMARY]\n"
        f"  Requests:     {total.num_requests}\n"
        f"  Failures:     {total.num_failures} ({total.fail_ratio*100:.1f}%)\n"
        f"  Median RT:    {total.median_response_time:.0f} ms\n"
        f"  95th pct RT:  {total.get_response_time_percentile(0.95):.0f} ms\n"
        f"  99th pct RT:  {total.get_response_time_percentile(0.99):.0f} ms\n"
        f"  RPS:          {total.current_rps:.1f}\n"
    )
    # Fail the run if error rate exceeds 5 % or p95 > 2 s
    if total.fail_ratio > 0.05:
        print(f"[FAIL] Error rate {total.fail_ratio*100:.1f}% exceeds 5% threshold")
        environment.process_exit_code = 1
    if total.get_response_time_percentile(0.95) > 2000:
        print(f"[FAIL] P95 latency exceeds 2 000 ms SLA")
        environment.process_exit_code = 1
