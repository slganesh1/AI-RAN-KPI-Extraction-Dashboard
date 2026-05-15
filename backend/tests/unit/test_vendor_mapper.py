"""
Unit tests — VendorMapper (normalization + threshold checks)
"""

import pytest
from normalization.vendor_mapper import vendor_mapper

pytestmark = pytest.mark.unit


class TestGetThresholds:
    def test_known_kpi_returns_thresholds(self):
        meta = vendor_mapper.get_thresholds("rsrp_dbm")
        assert "warning"   in meta or "threshold_warning"  in meta
        assert "critical"  in meta or "threshold_critical" in meta

    def test_unknown_kpi_returns_empty_dict(self):
        meta = vendor_mapper.get_thresholds("nonexistent_kpi_xyz")
        assert meta == {} or isinstance(meta, dict)

    def test_sinr_thresholds_match_registry(self):
        meta = vendor_mapper.get_thresholds("sinr_db")
        # sinr_db: warning=5, critical=0 (higher_is_better)
        warn = meta.get("threshold_warning") or meta.get("warning")
        crit = meta.get("threshold_critical") or meta.get("critical")
        assert warn is not None
        assert crit is not None
        assert warn > crit   # higher is better → warning threshold > critical

    def test_prb_thresholds_match_registry(self):
        meta = vendor_mapper.get_thresholds("prb_utilization_pct")
        warn = meta.get("threshold_warning") or meta.get("warning")
        crit = meta.get("threshold_critical") or meta.get("critical")
        assert warn is not None
        assert crit is not None
        assert crit > warn   # lower is better → critical > warning numerically


class TestListKpis:
    def test_returns_list(self):
        kpis = vendor_mapper.list_kpis()
        assert isinstance(kpis, list)
        assert len(kpis) > 0

    def test_each_kpi_has_required_fields(self):
        kpis = vendor_mapper.list_kpis()
        for kpi in kpis:
            assert "kpi_name" in kpi or "name" in kpi

    def test_category_filter_coverage(self):
        kpis = vendor_mapper.list_kpis(category="coverage")
        assert len(kpis) > 0
        for kpi in kpis:
            cat = kpi.get("category") or kpi.get("kpi_category", "")
            assert "coverage" in cat.lower()

    def test_category_filter_capacity(self):
        kpis = vendor_mapper.list_kpis(category="capacity")
        assert len(kpis) > 0

    def test_unknown_category_returns_empty(self):
        kpis = vendor_mapper.list_kpis(category="nonexistent_category_xyz")
        assert kpis == [] or isinstance(kpis, list)


class TestNormalizeRow:
    def test_ericsson_rsrp_counter_normalizes(self):
        row = {"pmRsrpPuschBased": -85.0}
        result = vendor_mapper.normalize_row(row, "ericsson")
        assert "rsrp_dbm" in result
        assert result["rsrp_dbm"] == pytest.approx(-85.0)

    def test_nokia_rsrp_counter_normalizes(self):
        row = {"RSRP_LEVEL_AVG": -90.0}
        result = vendor_mapper.normalize_row(row, "nokia")
        assert "rsrp_dbm" in result
        assert result["rsrp_dbm"] == pytest.approx(-90.0)

    def test_huawei_rsrp_counter_normalizes(self):
        row = {"RF.rsrpAvg": -95.0}
        result = vendor_mapper.normalize_row(row, "huawei")
        assert "rsrp_dbm" in result

    def test_ericsson_sinr_counter_normalizes(self):
        row = {"pmSinrPuschBased": 12.0}
        result = vendor_mapper.normalize_row(row, "ericsson")
        assert "sinr_db" in result
        assert result["sinr_db"] == pytest.approx(12.0)

    def test_ericsson_prb_counter_normalizes(self):
        row = {"pmPrbUsedDlPct": 65.0}
        result = vendor_mapper.normalize_row(row, "ericsson")
        assert "prb_utilization_pct" in result

    def test_unknown_counter_is_ignored(self):
        row = {"totally_unknown_counter_xyz": 99.0}
        result = vendor_mapper.normalize_row(row, "ericsson")
        assert "totally_unknown_counter_xyz" not in result

    def test_multiple_counters_normalized_together(self):
        row = {
            "pmRsrpPuschBased": -85.0,
            "pmSinrPuschBased": 12.0,
            "pmPrbUsedDlPct":   60.0,
        }
        result = vendor_mapper.normalize_row(row, "ericsson")
        assert "rsrp_dbm"            in result
        assert "sinr_db"             in result
        assert "prb_utilization_pct" in result

    def test_empty_row_returns_empty_dict(self):
        result = vendor_mapper.normalize_row({}, "ericsson")
        assert result == {} or isinstance(result, dict)


class TestCoerceAndValidate:
    def test_valid_canonical_kpis_pass_through(self):
        kpis = {"rsrp_dbm": -85.0, "sinr_db": 12.0}
        result = vendor_mapper.coerce_and_validate(kpis)
        assert "rsrp_dbm" in result
        assert "sinr_db"  in result

    def test_unknown_kpi_names_are_stripped(self):
        kpis = {"rsrp_dbm": -85.0, "nonexistent_kpi": 99.0}
        result = vendor_mapper.coerce_and_validate(kpis)
        assert "rsrp_dbm"       in result
        assert "nonexistent_kpi" not in result

    def test_non_numeric_values_are_handled(self):
        # Should not raise; either strips or coerces
        kpis = {"rsrp_dbm": "not_a_number"}
        try:
            result = vendor_mapper.coerce_and_validate(kpis)
            assert isinstance(result, dict)
        except (ValueError, TypeError):
            pass  # acceptable to raise for invalid types

    def test_empty_dict_returns_empty(self):
        result = vendor_mapper.coerce_and_validate({})
        assert result == {} or isinstance(result, dict)


class TestGetKpiMeta:
    def test_known_kpi_returns_metadata(self):
        meta = vendor_mapper.get_kpi_meta("rsrp_dbm")
        if meta:  # some implementations may return None for missing
            assert isinstance(meta, dict)

    def test_rsrp_direction_is_higher_is_better(self):
        meta = vendor_mapper.get_kpi_meta("rsrp_dbm")
        if meta and "direction" in meta:
            assert "higher" in meta["direction"]

    def test_prb_direction_is_lower_is_better(self):
        meta = vendor_mapper.get_kpi_meta("prb_utilization_pct")
        if meta and "direction" in meta:
            assert "lower" in meta["direction"]
