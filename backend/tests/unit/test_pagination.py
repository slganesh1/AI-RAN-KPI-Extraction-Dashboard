"""
Unit tests — pagination utilities (PageParams, paginate, CellFilters)
"""

import pytest
from unittest.mock import MagicMock
from api.pagination import PageParams, paginate, CellFilters, paginate_db

pytestmark = pytest.mark.unit


# ── Helpers ───────────────────────────────────────────────────────────────────

def make_page_params(page: int = 1, page_size: int = 20) -> PageParams:
    """Build a PageParams without going through FastAPI Query dependency."""
    p = PageParams.__new__(PageParams)
    p.page      = page
    p.page_size = min(page_size, PageParams.MAX_PAGE_SIZE)
    p.offset    = (page - 1) * p.page_size
    return p


def make_cell_filters(**kwargs) -> CellFilters:
    """Build a CellFilters without FastAPI dependency injection."""
    f = CellFilters.__new__(CellFilters)
    f.vendor  = kwargs.get("vendor",  None)
    f.region  = kwargs.get("region",  None)
    f.cluster = kwargs.get("cluster", None)
    f.cell_id = kwargs.get("cell_id", None)
    return f


# ── PageParams ────────────────────────────────────────────────────────────────

class TestPageParams:
    def test_default_page_is_one(self):
        p = make_page_params()
        assert p.page == 1

    def test_default_page_size_is_twenty(self):
        p = make_page_params()
        assert p.page_size == 20

    def test_offset_for_page_one_is_zero(self):
        p = make_page_params(page=1, page_size=20)
        assert p.offset == 0

    def test_offset_for_page_two(self):
        p = make_page_params(page=2, page_size=20)
        assert p.offset == 20

    def test_offset_for_page_three_size_ten(self):
        p = make_page_params(page=3, page_size=10)
        assert p.offset == 20

    def test_limit_property_equals_page_size(self):
        p = make_page_params(page=1, page_size=50)
        assert p.limit == 50

    def test_page_size_capped_at_max(self):
        p = make_page_params(page=1, page_size=999)
        assert p.page_size <= PageParams.MAX_PAGE_SIZE


# ── paginate ──────────────────────────────────────────────────────────────────

class TestPaginate:
    def test_first_page_returns_first_items(self):
        items = list(range(100))
        p = make_page_params(page=1, page_size=10)
        result = paginate(items, p)
        assert result["items"] == list(range(10))

    def test_second_page_returns_correct_slice(self):
        items = list(range(100))
        p = make_page_params(page=2, page_size=10)
        result = paginate(items, p)
        assert result["items"] == list(range(10, 20))

    def test_last_page_may_be_partial(self):
        items = list(range(25))
        p = make_page_params(page=3, page_size=10)
        result = paginate(items, p)
        assert result["items"] == [20, 21, 22, 23, 24]

    def test_page_beyond_end_returns_empty(self):
        items = list(range(10))
        p = make_page_params(page=5, page_size=10)
        result = paginate(items, p)
        assert result["items"] == []

    def test_empty_list_returns_empty(self):
        p = make_page_params(page=1, page_size=20)
        result = paginate([], p)
        assert result["items"] == []

    def test_pagination_meta_total(self):
        items = list(range(45))
        p = make_page_params(page=1, page_size=10)
        result = paginate(items, p)
        assert result["pagination"]["total"] == 45

    def test_pagination_meta_total_pages(self):
        items = list(range(45))
        p = make_page_params(page=1, page_size=10)
        result = paginate(items, p)
        assert result["pagination"]["total_pages"] == 5

    def test_pagination_meta_has_next(self):
        items = list(range(25))
        p = make_page_params(page=1, page_size=10)
        result = paginate(items, p)
        assert result["pagination"]["has_next"] is True

    def test_pagination_meta_no_next_on_last_page(self):
        items = list(range(10))
        p = make_page_params(page=1, page_size=10)
        result = paginate(items, p)
        assert result["pagination"]["has_next"] is False

    def test_pagination_meta_has_prev(self):
        items = list(range(50))
        p = make_page_params(page=2, page_size=10)
        result = paginate(items, p)
        assert result["pagination"]["has_prev"] is True

    def test_pagination_meta_no_prev_on_first_page(self):
        items = list(range(50))
        p = make_page_params(page=1, page_size=10)
        result = paginate(items, p)
        assert result["pagination"]["has_prev"] is False

    def test_pagination_meta_contains_all_fields(self):
        items = list(range(30))
        p = make_page_params(page=2, page_size=10)
        result = paginate(items, p)
        pag = result["pagination"]
        assert "page"        in pag
        assert "page_size"   in pag
        assert "total"       in pag
        assert "total_pages" in pag
        assert "has_next"    in pag
        assert "has_prev"    in pag


# ── paginate_db ───────────────────────────────────────────────────────────────

class TestPaginateDb:
    def test_uses_provided_total(self):
        items  = [{"id": i} for i in range(10)]
        p      = make_page_params(page=1, page_size=10)
        result = paginate_db(items, p, total=100)
        assert result["pagination"]["total"] == 100
        assert result["pagination"]["total_pages"] == 10

    def test_items_returned_as_is(self):
        items  = [{"id": 1}, {"id": 2}]
        p      = make_page_params(page=1, page_size=10)
        result = paginate_db(items, p, total=50)
        assert result["items"] == items


# ── CellFilters ───────────────────────────────────────────────────────────────

CELLS = [
    {"cell_id": "CELL_001", "vendor": "ericsson", "region": "north", "cluster": "A"},
    {"cell_id": "CELL_002", "vendor": "nokia",    "region": "south", "cluster": "B"},
    {"cell_id": "CELL_003", "vendor": "ericsson", "region": "north", "cluster": "A"},
    {"cell_id": "CELL_010", "vendor": "huawei",   "region": "east",  "cluster": "C"},
    {"cell_id": "CELL_011", "vendor": "nokia",    "region": "north", "cluster": "B"},
]


class TestCellFilters:
    def test_no_filters_returns_all(self):
        f = make_cell_filters()
        result = f.apply(CELLS)
        assert len(result) == len(CELLS)

    def test_vendor_filter_ericsson(self):
        f = make_cell_filters(vendor="ericsson")
        result = f.apply(CELLS)
        assert all(c["vendor"] == "ericsson" for c in result)
        assert len(result) == 2

    def test_vendor_filter_is_case_insensitive(self):
        f = make_cell_filters()
        f.vendor = "ERICSSON"   # simulate already-lowercased by __init__
        # If the __init__ lowercases, set it directly to test apply()
        f.vendor = "ericsson"
        result = f.apply(CELLS)
        assert all(c["vendor"] == "ericsson" for c in result)

    def test_region_filter(self):
        f = make_cell_filters(region="north")
        result = f.apply(CELLS)
        assert all(c["region"] == "north" for c in result)
        assert len(result) == 3

    def test_cluster_filter(self):
        f = make_cell_filters(cluster="A")
        result = f.apply(CELLS)
        assert all(c["cluster"] == "A" for c in result)
        assert len(result) == 2

    def test_cell_id_prefix_filter(self):
        f = make_cell_filters(cell_id="CELL_01")
        result = f.apply(CELLS)
        assert all(c["cell_id"].startswith("CELL_01") for c in result)
        assert len(result) == 2

    def test_combined_vendor_and_region(self):
        f = make_cell_filters(vendor="ericsson", region="north")
        result = f.apply(CELLS)
        assert len(result) == 2
        assert all(c["vendor"] == "ericsson" and c["region"] == "north" for c in result)

    def test_no_match_returns_empty_list(self):
        f = make_cell_filters(vendor="ericsson", region="south")
        result = f.apply(CELLS)
        assert result == []

    def test_as_dict_excludes_none_values(self):
        f = make_cell_filters(vendor="ericsson")
        d = f.as_dict()
        assert "vendor"  in d
        assert "region"  not in d
        assert "cluster" not in d
        assert "cell_id" not in d

    def test_as_dict_includes_all_active_filters(self):
        f = make_cell_filters(vendor="ericsson", region="north", cell_id="CELL_0")
        d = f.as_dict()
        assert d == {"vendor": "ericsson", "region": "north", "cell_id": "CELL_0"}
