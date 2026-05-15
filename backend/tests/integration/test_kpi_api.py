"""
Integration tests — KPI API v1

All external I/O (InfluxDB, Redis, Postgres) is mocked via patch() so the
tests run without any real infrastructure.

Validates:
  - HTTP status codes
  - Response envelope structure (status/data/error/timestamp)
  - Pagination meta fields
  - Filter and sort passthrough
  - 404 / error handling
"""

import pytest
from unittest.mock import AsyncMock, patch, MagicMock

from tests.factories import (
    HEALTHY_SNAPSHOT,
    make_cell_list,
    make_timeseries,
)

pytestmark = pytest.mark.integration

# Shortcuts
_KPI_BASE = "/api/v1/kpi"


# ── /list ─────────────────────────────────────────────────────────────────────

class TestKpiList:
    @pytest.mark.asyncio
    async def test_returns_200_with_kpis(self, auth_client):
        resp = await auth_client.get(f"{_KPI_BASE}/list")
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert "kpis" in data
        assert isinstance(data["kpis"], list)
        assert len(data["kpis"]) > 0

    @pytest.mark.asyncio
    async def test_total_matches_kpis_length(self, auth_client):
        resp = await auth_client.get(f"{_KPI_BASE}/list")
        data = resp.json()["data"]
        assert data["total"] == len(data["kpis"])

    @pytest.mark.asyncio
    async def test_category_filter_coverage(self, auth_client):
        resp = await auth_client.get(f"{_KPI_BASE}/list?category=coverage")
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["category_filter"] == "coverage"
        for kpi in data["kpis"]:
            cat = kpi.get("category", kpi.get("kpi_category", "")).lower()
            assert "coverage" in cat

    @pytest.mark.asyncio
    async def test_unknown_category_returns_empty_list(self, auth_client):
        resp = await auth_client.get(f"{_KPI_BASE}/list?category=nonexistent_xyz")
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["kpis"] == []

    @pytest.mark.asyncio
    async def test_no_auth_returns_401(self, client):
        from tests.integration.conftest import _build_test_app
        from httpx import AsyncClient, ASGITransport
        bare = _build_test_app()
        bare.dependency_overrides = {}
        async with AsyncClient(transport=ASGITransport(app=bare), base_url="http://test") as c:
            resp = await c.get(f"{_KPI_BASE}/list")
        assert resp.status_code == 401


# ── /cells ─────────────────────────────────────────────────────────────────────

class TestCellsList:
    @pytest.mark.asyncio
    async def test_returns_200_with_cells(self, auth_client):
        cells = make_cell_list(n=5)
        with patch("services.kpi_service.kpi_service.list_cells", AsyncMock(return_value=cells)):
            resp = await auth_client.get(f"{_KPI_BASE}/cells")
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert "items" in data
        assert "pagination" in data

    @pytest.mark.asyncio
    async def test_pagination_meta_present(self, auth_client):
        cells = make_cell_list(n=25)
        with patch("services.kpi_service.kpi_service.list_cells", AsyncMock(return_value=cells)):
            resp = await auth_client.get(f"{_KPI_BASE}/cells?page=1&page_size=10")
        data = resp.json()["data"]
        pag = data["pagination"]
        for field in ("page", "page_size", "total", "total_pages", "has_next", "has_prev"):
            assert field in pag, f"Missing pagination field: {field}"

    @pytest.mark.asyncio
    async def test_page_two_returns_next_slice(self, auth_client):
        cells = make_cell_list(n=25)
        with patch("services.kpi_service.kpi_service.list_cells", AsyncMock(return_value=cells)):
            resp = await auth_client.get(f"{_KPI_BASE}/cells?page=2&page_size=10")
        data = resp.json()["data"]
        assert data["pagination"]["page"] == 2
        assert len(data["items"]) == 10

    @pytest.mark.asyncio
    async def test_vendor_filter_applied(self, auth_client):
        cells = make_cell_list(n=10, vendor="ericsson")
        with patch("services.kpi_service.kpi_service.list_cells", AsyncMock(return_value=cells)):
            resp = await auth_client.get(f"{_KPI_BASE}/cells?vendor=ericsson")
        data = resp.json()["data"]
        assert data["filters"].get("vendor") == "ericsson"

    @pytest.mark.asyncio
    async def test_empty_cells_returns_empty_items(self, auth_client):
        with patch("services.kpi_service.kpi_service.list_cells", AsyncMock(return_value=[])):
            resp = await auth_client.get(f"{_KPI_BASE}/cells")
        data = resp.json()["data"]
        assert data["items"] == []
        assert data["pagination"]["total"] == 0

    @pytest.mark.asyncio
    async def test_sort_by_param_echoed(self, auth_client):
        with patch("services.kpi_service.kpi_service.list_cells", AsyncMock(return_value=[])):
            resp = await auth_client.get(f"{_KPI_BASE}/cells?sort_by=last_seen")
        data = resp.json()["data"]
        assert data["sort_by"] == "last_seen"


# ── /snapshot ─────────────────────────────────────────────────────────────────

class TestSnapshot:
    @pytest.mark.asyncio
    async def test_returns_snapshot_for_known_cell(self, auth_client):
        with patch("services.kpi_service.kpi_service.get_snapshot", AsyncMock(return_value=HEALTHY_SNAPSHOT)):
            resp = await auth_client.get(f"{_KPI_BASE}/snapshot?cell_id=CELL_001&vendor=ericsson")
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["cell_id"] == "CELL_001"
        assert data["vendor"] == "ericsson"
        assert "kpis" in data
        assert "thresholds" in data

    @pytest.mark.asyncio
    async def test_kpis_contain_rsrp_sinr_prb(self, auth_client):
        with patch("services.kpi_service.kpi_service.get_snapshot", AsyncMock(return_value=HEALTHY_SNAPSHOT)):
            resp = await auth_client.get(f"{_KPI_BASE}/snapshot?cell_id=CELL_001&vendor=ericsson")
        kpis = resp.json()["data"]["kpis"]
        assert "rsrp_dbm" in kpis
        assert "sinr_db" in kpis
        assert "prb_utilization_pct" in kpis

    @pytest.mark.asyncio
    async def test_missing_cell_returns_404(self, auth_client):
        with patch("services.kpi_service.kpi_service.get_snapshot", AsyncMock(return_value=None)):
            resp = await auth_client.get(f"{_KPI_BASE}/snapshot?cell_id=CELL_999&vendor=ericsson")
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_missing_query_params_returns_422(self, auth_client):
        resp = await auth_client.get(f"{_KPI_BASE}/snapshot")
        assert resp.status_code == 422

    @pytest.mark.asyncio
    async def test_thresholds_keyed_by_kpi_name(self, auth_client):
        with patch("services.kpi_service.kpi_service.get_snapshot", AsyncMock(return_value=HEALTHY_SNAPSHOT)):
            resp = await auth_client.get(f"{_KPI_BASE}/snapshot?cell_id=CELL_001&vendor=ericsson")
        thresholds = resp.json()["data"]["thresholds"]
        assert isinstance(thresholds, dict)
        assert "rsrp_dbm" in thresholds


# ── /timeseries ───────────────────────────────────────────────────────────────

class TestTimeseries:
    @pytest.mark.asyncio
    async def test_returns_timeseries_points(self, auth_client):
        ts = make_timeseries("rsrp_dbm", hours=24, n_points=24)
        with patch("services.kpi_service.kpi_service.get_timeseries", AsyncMock(return_value=ts)):
            resp = await auth_client.get(
                f"{_KPI_BASE}/timeseries?cell_id=CELL_001&kpi_name=rsrp_dbm&vendor=ericsson"
            )
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["cell_id"] == "CELL_001"
        assert data["kpi_name"] == "rsrp_dbm"
        assert "items" in data
        assert "pagination" in data

    @pytest.mark.asyncio
    async def test_hours_param_passed_through(self, auth_client):
        with patch("services.kpi_service.kpi_service.get_timeseries", AsyncMock(return_value=[])) as mock_ts:
            await auth_client.get(
                f"{_KPI_BASE}/timeseries?cell_id=CELL_001&kpi_name=sinr_db&vendor=nokia&hours=48"
            )
        call_kwargs = mock_ts.call_args
        assert call_kwargs.kwargs.get("hours") == 48 or (call_kwargs.args and 48 in call_kwargs.args)

    @pytest.mark.asyncio
    async def test_empty_series_returns_empty_items(self, auth_client):
        with patch("services.kpi_service.kpi_service.get_timeseries", AsyncMock(return_value=[])):
            resp = await auth_client.get(
                f"{_KPI_BASE}/timeseries?cell_id=CELL_001&kpi_name=rsrp_dbm&vendor=ericsson"
            )
        data = resp.json()["data"]
        assert data["items"] == []

    @pytest.mark.asyncio
    async def test_hours_out_of_range_returns_422(self, auth_client):
        resp = await auth_client.get(
            f"{_KPI_BASE}/timeseries?cell_id=X&kpi_name=rsrp_dbm&vendor=ericsson&hours=999"
        )
        assert resp.status_code == 422


# ── /summary ──────────────────────────────────────────────────────────────────

class TestNetworkSummary:
    @pytest.mark.asyncio
    async def test_returns_summary_dict(self, auth_client):
        summary = {"vendors": {"ericsson": {"sinr_db": 12.0}}, "total_cells": 10}
        with patch("services.kpi_service.kpi_service.get_network_summary", AsyncMock(return_value=summary)):
            resp = await auth_client.get(f"{_KPI_BASE}/summary")
        assert resp.status_code == 200
        assert resp.json()["data"] == summary

    @pytest.mark.asyncio
    async def test_envelope_status_success(self, auth_client):
        with patch("services.kpi_service.kpi_service.get_network_summary", AsyncMock(return_value={})):
            resp = await auth_client.get(f"{_KPI_BASE}/summary")
        assert resp.json()["status"] == "success"
        assert resp.json()["error"] is None


# ── /vendor-compare ───────────────────────────────────────────────────────────

class TestVendorCompare:
    @pytest.mark.asyncio
    async def test_returns_vendor_stats(self, auth_client):
        compare_data = {
            "ericsson": {"avg": -85.0, "p95": -95.0},
            "nokia":    {"avg": -87.0, "p95": -97.0},
        }
        with patch("services.kpi_service.kpi_service.get_vendor_compare", AsyncMock(return_value=compare_data)):
            resp = await auth_client.get(f"{_KPI_BASE}/vendor-compare?kpi_name=rsrp_dbm")
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["kpi_name"] == "rsrp_dbm"
        assert "vendors" in data

    @pytest.mark.asyncio
    async def test_missing_kpi_name_returns_422(self, auth_client):
        resp = await auth_client.get(f"{_KPI_BASE}/vendor-compare")
        assert resp.status_code == 422


# ── /worst-cells ──────────────────────────────────────────────────────────────

class TestWorstCells:
    @pytest.mark.asyncio
    async def test_returns_worst_cells_list(self, auth_client):
        cells = make_cell_list(n=5)
        with patch("services.kpi_service.kpi_service.get_worst_cells", AsyncMock(return_value=cells)):
            resp = await auth_client.get(f"{_KPI_BASE}/worst-cells")
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert "cells" in data
        assert "total" in data

    @pytest.mark.asyncio
    async def test_limit_param_accepted(self, auth_client):
        with patch("services.kpi_service.kpi_service.get_worst_cells", AsyncMock(return_value=[])):
            resp = await auth_client.get(f"{_KPI_BASE}/worst-cells?limit=5")
        assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_limit_too_large_returns_422(self, auth_client):
        resp = await auth_client.get(f"{_KPI_BASE}/worst-cells?limit=999")
        assert resp.status_code == 422
