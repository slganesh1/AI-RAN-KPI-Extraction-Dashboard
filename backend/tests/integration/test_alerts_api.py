"""
Integration tests — Alerts API v1

Mocks pg_client at the module level so no Postgres connection is needed.
Validates pagination, sorting, filtering, acknowledgement, and alert stats.
"""

import pytest
from unittest.mock import AsyncMock, patch, MagicMock

from tests.factories import make_alert, make_alert_list

pytestmark = pytest.mark.integration

_BASE = "/api/v1/alerts"


# ── /active ───────────────────────────────────────────────────────────────────

class TestActiveAlerts:
    @pytest.mark.asyncio
    async def test_returns_200_with_envelope(self, auth_client):
        alerts = make_alert_list(n=5)
        mock_pg = AsyncMock()
        mock_pg.get_active_alerts = AsyncMock(return_value=alerts)
        with patch("api.alerts.pg_client", mock_pg):
            resp = await auth_client.get(f"{_BASE}/active")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "success"
        assert body["error"] is None

    @pytest.mark.asyncio
    async def test_items_returned_in_data(self, auth_client):
        alerts = make_alert_list(n=3)
        mock_pg = AsyncMock()
        mock_pg.get_active_alerts = AsyncMock(return_value=alerts)
        with patch("api.alerts.pg_client", mock_pg):
            resp = await auth_client.get(f"{_BASE}/active")
        data = resp.json()["data"]
        assert "items" in data
        assert len(data["items"]) == 3

    @pytest.mark.asyncio
    async def test_pagination_meta_fields(self, auth_client):
        alerts = make_alert_list(n=25)
        mock_pg = AsyncMock()
        mock_pg.get_active_alerts = AsyncMock(return_value=alerts)
        with patch("api.alerts.pg_client", mock_pg):
            resp = await auth_client.get(f"{_BASE}/active?page=1&page_size=10")
        data = resp.json()["data"]
        pag = data["pagination"]
        for f in ("page", "page_size", "total", "total_pages", "has_next", "has_prev"):
            assert f in pag, f"Missing: {f}"
        assert pag["total"] == 25
        assert pag["total_pages"] == 3
        assert pag["has_next"] is True
        assert pag["has_prev"] is False

    @pytest.mark.asyncio
    async def test_sort_by_severity_asc(self, auth_client):
        alerts = make_alert_list(n=3)
        mock_pg = AsyncMock()
        mock_pg.get_active_alerts = AsyncMock(return_value=alerts)
        with patch("api.alerts.pg_client", mock_pg):
            resp = await auth_client.get(f"{_BASE}/active?sort_by=severity&sort_dir=asc")
        data = resp.json()["data"]
        assert data["sort_by"] == "severity"
        assert data["sort_dir"] == "asc"

    @pytest.mark.asyncio
    async def test_filter_by_rule_id(self, auth_client):
        alerts = [
            make_alert(rule_id="CONGESTION"),
            make_alert(rule_id="COVERAGE_ISSUE"),
            make_alert(rule_id="CONGESTION"),
        ]
        mock_pg = AsyncMock()
        mock_pg.get_active_alerts = AsyncMock(return_value=alerts)
        with patch("api.alerts.pg_client", mock_pg):
            resp = await auth_client.get(f"{_BASE}/active?rule_id=CONGESTION")
        data = resp.json()["data"]
        assert all(a["rule_id"] == "CONGESTION" for a in data["items"])
        assert len(data["items"]) == 2

    @pytest.mark.asyncio
    async def test_filter_by_cell_id_prefix(self, auth_client):
        alerts = [
            make_alert(cell_id="CELL_001"),
            make_alert(cell_id="CELL_002"),
            make_alert(cell_id="NODE_010"),
        ]
        mock_pg = AsyncMock()
        mock_pg.get_active_alerts = AsyncMock(return_value=alerts)
        with patch("api.alerts.pg_client", mock_pg):
            resp = await auth_client.get(f"{_BASE}/active?cell_id=CELL")
        data = resp.json()["data"]
        assert len(data["items"]) == 2
        assert all(a["cell_id"].startswith("CELL") for a in data["items"])

    @pytest.mark.asyncio
    async def test_filter_by_source(self, auth_client):
        alerts = [
            make_alert(source="rule"),
            make_alert(source="ml"),
            make_alert(source="rule"),
        ]
        mock_pg = AsyncMock()
        mock_pg.get_active_alerts = AsyncMock(return_value=alerts)
        with patch("api.alerts.pg_client", mock_pg):
            resp = await auth_client.get(f"{_BASE}/active?source=ml")
        data = resp.json()["data"]
        assert len(data["items"]) == 1
        assert data["items"][0]["source"] == "ml"

    @pytest.mark.asyncio
    async def test_empty_active_alerts(self, auth_client):
        mock_pg = AsyncMock()
        mock_pg.get_active_alerts = AsyncMock(return_value=[])
        with patch("api.alerts.pg_client", mock_pg):
            resp = await auth_client.get(f"{_BASE}/active")
        data = resp.json()["data"]
        assert data["items"] == []
        assert data["pagination"]["total"] == 0

    @pytest.mark.asyncio
    async def test_no_auth_returns_401(self, client):
        from tests.integration.conftest import _build_test_app
        from httpx import AsyncClient, ASGITransport
        bare = _build_test_app()
        bare.dependency_overrides = {}
        async with AsyncClient(transport=ASGITransport(app=bare), base_url="http://test") as c:
            resp = await c.get(f"{_BASE}/active")
        assert resp.status_code == 401


# ── /history ──────────────────────────────────────────────────────────────────

class TestAlertHistory:
    @pytest.mark.asyncio
    async def test_returns_history_paginated(self, auth_client):
        alerts = make_alert_list(n=10)
        mock_pg = AsyncMock()
        mock_pg.get_alert_history = AsyncMock(return_value=alerts)
        with patch("api.alerts.pg_client", mock_pg):
            resp = await auth_client.get(f"{_BASE}/history")
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert "items" in data
        assert "pagination" in data
        assert "hours" in data

    @pytest.mark.asyncio
    async def test_hours_param_present_in_response(self, auth_client):
        mock_pg = AsyncMock()
        mock_pg.get_alert_history = AsyncMock(return_value=[])
        with patch("api.alerts.pg_client", mock_pg):
            resp = await auth_client.get(f"{_BASE}/history?hours=48")
        assert resp.json()["data"]["hours"] == 48

    @pytest.mark.asyncio
    async def test_hours_out_of_range_returns_422(self, auth_client):
        resp = await auth_client.get(f"{_BASE}/history?hours=999")
        assert resp.status_code == 422

    @pytest.mark.asyncio
    async def test_vendor_filter_applied_in_history(self, auth_client):
        alerts = [
            {**make_alert(vendor="ericsson"), "vendor": "ericsson"},
            {**make_alert(vendor="nokia"),    "vendor": "nokia"},
        ]
        mock_pg = AsyncMock()
        mock_pg.get_alert_history = AsyncMock(return_value=alerts)
        with patch("api.alerts.pg_client", mock_pg):
            resp = await auth_client.get(f"{_BASE}/history?vendor=ericsson")
        data = resp.json()["data"]
        assert all(a["vendor"] == "ericsson" for a in data["items"])

    @pytest.mark.asyncio
    async def test_severity_filter_applied_in_history(self, auth_client):
        alerts = [
            make_alert(severity="critical"),
            make_alert(severity="major"),
            make_alert(severity="critical"),
        ]
        mock_pg = AsyncMock()
        mock_pg.get_alert_history = AsyncMock(return_value=alerts)
        with patch("api.alerts.pg_client", mock_pg):
            resp = await auth_client.get(f"{_BASE}/history?severity=critical")
        data = resp.json()["data"]
        assert all(a["severity"] == "critical" for a in data["items"])


# ── /{alert_id}/acknowledge ────────────────────────────────────────────────────

class TestAcknowledgeAlert:
    @pytest.mark.asyncio
    async def test_acknowledge_returns_success(self, auth_client):
        mock_pg = AsyncMock()
        mock_pg.acknowledge_alert = AsyncMock(return_value=None)
        with patch("api.alerts.pg_client", mock_pg):
            resp = await auth_client.patch(f"{_BASE}/alert-uuid-123/acknowledge")
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["acknowledged"] is True
        assert data["alert_id"] == "alert-uuid-123"
        assert data["acknowledged_by"] == "admin"

    @pytest.mark.asyncio
    async def test_acknowledge_calls_pg_client(self, auth_client):
        mock_pg = AsyncMock()
        mock_pg.acknowledge_alert = AsyncMock(return_value=None)
        with patch("api.alerts.pg_client", mock_pg):
            await auth_client.patch(f"{_BASE}/some-alert-id/acknowledge")
        mock_pg.acknowledge_alert.assert_awaited_once_with(
            alert_id="some-alert-id", user="admin"
        )

    @pytest.mark.asyncio
    async def test_acknowledge_envelope_fields(self, auth_client):
        mock_pg = AsyncMock()
        mock_pg.acknowledge_alert = AsyncMock()
        with patch("api.alerts.pg_client", mock_pg):
            resp = await auth_client.patch(f"{_BASE}/test-id/acknowledge")
        body = resp.json()
        assert body["status"] == "success"
        assert "data" in body
        assert body["error"] is None


# ── /stats ────────────────────────────────────────────────────────────────────

class TestAlertStats:
    @pytest.mark.asyncio
    async def test_returns_stats_dict(self, auth_client):
        stats = {
            "total_active": 12,
            "by_severity": {"critical": 3, "major": 5, "minor": 4},
            "by_vendor": {"ericsson": 6, "nokia": 4, "huawei": 2},
        }
        mock_pg = AsyncMock()
        mock_pg.get_alert_stats = AsyncMock(return_value=stats)
        with patch("api.alerts.pg_client", mock_pg):
            resp = await auth_client.get(f"{_BASE}/stats")
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data == stats

    @pytest.mark.asyncio
    async def test_stats_envelope_success(self, auth_client):
        mock_pg = AsyncMock()
        mock_pg.get_alert_stats = AsyncMock(return_value={})
        with patch("api.alerts.pg_client", mock_pg):
            resp = await auth_client.get(f"{_BASE}/stats")
        assert resp.json()["status"] == "success"
