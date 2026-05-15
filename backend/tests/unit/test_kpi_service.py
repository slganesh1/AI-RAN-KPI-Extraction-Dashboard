"""
Unit tests — KPIService

Service methods are tested by mocking InfluxDB and Redis clients.
No real network calls are made.
"""

import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from services.kpi_service import KPIService
from tests.factories import (
    HEALTHY_SNAPSHOT,
    CONGESTED_SNAPSHOT,
    HIGH_ANOMALY_SNAPSHOT,
    MODERATE_ANOMALY_SNAPSHOT,
    make_cell_list,
    make_timeseries,
)

pytestmark = pytest.mark.unit


@pytest.fixture
def service():
    return KPIService()


# ── score_anomaly (pure function — no I/O) ────────────────────────────────────

class TestScoreAnomaly:
    def test_healthy_snapshot_score_is_zero(self, service):
        score, is_anomaly, reasons = service.score_anomaly(HEALTHY_SNAPSHOT)
        assert score == 0.0
        assert is_anomaly is False
        assert reasons == []

    def test_high_anomaly_score_is_capped_at_one(self, service):
        score, is_anomaly, reasons = service.score_anomaly(HIGH_ANOMALY_SNAPSHOT)
        assert score == 1.0
        assert is_anomaly is True
        assert len(reasons) >= 3

    def test_moderate_anomaly_score_meets_threshold(self, service):
        score, is_anomaly, reasons = service.score_anomaly(MODERATE_ANOMALY_SNAPSHOT)
        assert score >= 0.3
        assert is_anomaly is True

    def test_score_is_between_zero_and_one(self, service):
        for snap in [HEALTHY_SNAPSHOT, CONGESTED_SNAPSHOT, HIGH_ANOMALY_SNAPSHOT]:
            score, _, _ = service.score_anomaly(snap)
            assert 0.0 <= score <= 1.0, f"Score out of bounds: {score}"

    def test_empty_snapshot_returns_zero(self, service):
        score, is_anomaly, reasons = service.score_anomaly({})
        assert score == 0.0
        assert is_anomaly is False

    def test_sinr_below_zero_adds_large_weight(self, service):
        snap = {"sinr_db": -5.0}
        score, _, reasons = service.score_anomaly(snap)
        assert score >= 0.25
        assert any("SINR below 0" in r for r in reasons)

    def test_sinr_between_zero_and_five_adds_moderate_weight(self, service):
        snap = {"sinr_db": 3.0}
        score, _, reasons = service.score_anomaly(snap)
        assert 0.10 <= score <= 0.20
        assert any("SINR below 5" in r for r in reasons)

    def test_prb_above_85_adds_congestion_weight(self, service):
        snap = {"prb_utilization_pct": 90.0}
        score, _, reasons = service.score_anomaly(snap)
        assert score >= 0.20
        assert any("PRB" in r for r in reasons)

    def test_drop_call_rate_above_1_5_triggers(self, service):
        snap = {"drop_call_rate_pct": 2.0}
        score, _, reasons = service.score_anomaly(snap)
        assert score >= 0.20
        assert any("Drop call rate" in r for r in reasons)

    def test_reasons_list_parallel_to_triggered_checks(self, service):
        snap = {
            "sinr_db": -1.0,       # triggers sinr<0 (+0.25) AND sinr<5 (+0.12)
            "prb_utilization_pct": 90.0,  # triggers prb>85 (+0.20)
        }
        score, _, reasons = service.score_anomaly(snap)
        assert len(reasons) == 3
        assert score == pytest.approx(0.25 + 0.12 + 0.20, abs=0.001)


# ── get_snapshot (async, uses Redis + InfluxDB) ────────────────────────────────

class TestGetSnapshot:
    @pytest.mark.asyncio
    async def test_cache_hit_returns_cached_value(self, service):
        with (
            patch("services.kpi_service.redis_cache") as mock_redis,
            patch("services.kpi_service.influx_client") as mock_influx,
        ):
            mock_redis.get_kpi_snapshot = AsyncMock(return_value=HEALTHY_SNAPSHOT)
            mock_influx.get_latest_snapshot = AsyncMock(return_value={})

            result = await service.get_snapshot("CELL_001", "ericsson")

        assert result == HEALTHY_SNAPSHOT
        mock_influx.get_latest_snapshot.assert_not_called()

    @pytest.mark.asyncio
    async def test_cache_miss_fetches_from_influx_and_caches(self, service):
        with (
            patch("services.kpi_service.redis_cache") as mock_redis,
            patch("services.kpi_service.influx_client") as mock_influx,
        ):
            mock_redis.get_kpi_snapshot  = AsyncMock(return_value=None)
            mock_redis.set_kpi_snapshot  = AsyncMock()
            mock_influx.get_latest_snapshot = AsyncMock(return_value=HEALTHY_SNAPSHOT)

            result = await service.get_snapshot("CELL_001", "ericsson")

        assert result == HEALTHY_SNAPSHOT
        mock_influx.get_latest_snapshot.assert_awaited_once_with(cell_id="CELL_001", vendor="ericsson")
        mock_redis.set_kpi_snapshot.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_use_cache_false_skips_redis(self, service):
        with (
            patch("services.kpi_service.redis_cache") as mock_redis,
            patch("services.kpi_service.influx_client") as mock_influx,
        ):
            mock_influx.get_latest_snapshot = AsyncMock(return_value=HEALTHY_SNAPSHOT)
            mock_redis.get_kpi_snapshot     = AsyncMock(return_value=HEALTHY_SNAPSHOT)

            await service.get_snapshot("CELL_001", "ericsson", use_cache=False)

        mock_redis.get_kpi_snapshot.assert_not_called()

    @pytest.mark.asyncio
    async def test_influx_returns_none_propagates_none(self, service):
        with (
            patch("services.kpi_service.redis_cache") as mock_redis,
            patch("services.kpi_service.influx_client") as mock_influx,
        ):
            mock_redis.get_kpi_snapshot     = AsyncMock(return_value=None)
            mock_redis.set_kpi_snapshot     = AsyncMock()
            mock_influx.get_latest_snapshot = AsyncMock(return_value=None)

            result = await service.get_snapshot("CELL_999", "ericsson")

        assert result is None


# ── get_network_summary ────────────────────────────────────────────────────────

class TestGetNetworkSummary:
    @pytest.mark.asyncio
    async def test_cache_hit_skips_influx(self, service):
        cached = {"vendors": {"ericsson": {"sinr_db": 12.0}}}
        with (
            patch("services.kpi_service.redis_cache") as mock_redis,
            patch("services.kpi_service.influx_client") as mock_influx,
        ):
            mock_redis.get_network_summary  = AsyncMock(return_value=cached)
            mock_influx.get_network_summary = AsyncMock(return_value={})

            result = await service.get_network_summary()

        assert result == cached
        mock_influx.get_network_summary.assert_not_called()

    @pytest.mark.asyncio
    async def test_cache_miss_fetches_and_stores(self, service):
        summary = {"vendors": {"nokia": {"sinr_db": 10.0}}}
        with (
            patch("services.kpi_service.redis_cache") as mock_redis,
            patch("services.kpi_service.influx_client") as mock_influx,
        ):
            mock_redis.get_network_summary  = AsyncMock(return_value=None)
            mock_redis.set_network_summary  = AsyncMock()
            mock_influx.get_network_summary = AsyncMock(return_value=summary)

            result = await service.get_network_summary()

        assert result == summary
        mock_redis.set_network_summary.assert_awaited_once_with(summary)


# ── list_cells ─────────────────────────────────────────────────────────────────

class TestListCells:
    @pytest.mark.asyncio
    async def test_delegates_to_influx(self, service):
        cells = make_cell_list(n=3)
        with patch("services.kpi_service.influx_client") as mock_influx:
            mock_influx.list_cells = AsyncMock(return_value=cells)
            result = await service.list_cells()
        assert result == cells
        mock_influx.list_cells.assert_awaited_once_with(vendor=None)

    @pytest.mark.asyncio
    async def test_vendor_filter_passed_through(self, service):
        with patch("services.kpi_service.influx_client") as mock_influx:
            mock_influx.list_cells = AsyncMock(return_value=[])
            await service.list_cells(vendor="nokia")
        mock_influx.list_cells.assert_awaited_once_with(vendor="nokia")


# ── get_timeseries ─────────────────────────────────────────────────────────────

class TestGetTimeseries:
    @pytest.mark.asyncio
    async def test_returns_timeseries_from_influx(self, service):
        ts = make_timeseries("rsrp_dbm", hours=24, n_points=24)
        with patch("services.kpi_service.influx_client") as mock_influx:
            mock_influx.query_timeseries = AsyncMock(return_value=ts)
            result = await service.get_timeseries("CELL_001", "rsrp_dbm", "ericsson", hours=24)
        assert result == ts
        assert mock_influx.query_timeseries.await_count == 1

    @pytest.mark.asyncio
    async def test_hours_determines_start_window(self, service):
        with patch("services.kpi_service.influx_client") as mock_influx:
            mock_influx.query_timeseries = AsyncMock(return_value=[])
            await service.get_timeseries("CELL_001", "sinr_db", "nokia", hours=48)
        call_kwargs = mock_influx.query_timeseries.call_args.kwargs
        from datetime import datetime, timedelta
        now = datetime.utcnow()
        start = call_kwargs["start"]
        diff = now - start
        assert 47.5 < diff.total_seconds() / 3600 < 48.5


# ── score_all_cells ────────────────────────────────────────────────────────────

class TestScoreAllCells:
    @pytest.mark.asyncio
    async def test_results_sorted_by_score_descending(self, service):
        cells = make_cell_list(n=3)
        snapshots = {
            "CELL_001": HEALTHY_SNAPSHOT,
            "CELL_002": HIGH_ANOMALY_SNAPSHOT,
            "CELL_003": MODERATE_ANOMALY_SNAPSHOT,
        }

        async def mock_get_snapshot(cell_id, vendor):
            return snapshots.get(cell_id)

        with (
            patch.object(service, "list_cells", AsyncMock(return_value=cells)),
            patch.object(service, "get_snapshot", side_effect=mock_get_snapshot),
        ):
            result = await service.score_all_cells()

        items = result["cells"]
        scores = [c["anomaly_score"] for c in items]
        assert scores == sorted(scores, reverse=True)

    @pytest.mark.asyncio
    async def test_limit_respected(self, service):
        cells = make_cell_list(n=10, vendor="ericsson")

        async def mock_get_snapshot(cell_id, vendor):
            return HEALTHY_SNAPSHOT

        with (
            patch.object(service, "list_cells", AsyncMock(return_value=cells)),
            patch.object(service, "get_snapshot", side_effect=mock_get_snapshot),
        ):
            result = await service.score_all_cells(limit=3)

        assert len(result["cells"]) <= 3

    @pytest.mark.asyncio
    async def test_scores_all_cells_without_internal_cap(self, service):
        cells = make_cell_list(n=60)

        async def mock_get_snapshot(cell_id, vendor):
            return HEALTHY_SNAPSHOT

        with (
            patch.object(service, "list_cells", AsyncMock(return_value=cells)),
            patch.object(service, "get_snapshot", side_effect=mock_get_snapshot),
        ):
            result = await service.score_all_cells(limit=None)

        assert result["total_scored"] == 60
        assert len(result["cells"]) == 60
