"""
Pagination utilities for list endpoints.

Query params:   ?page=1&page_size=20
Cursor variant: ?cursor=<opaque>&page_size=20  (for time-series)

Standard paginated response (nested under "data"):
{
  "items":       [...],
  "pagination": {
    "page":        1,
    "page_size":   20,
    "total":       143,
    "total_pages": 8,
    "has_next":    true,
    "has_prev":    false
  }
}
"""

import math
from typing import Any, Optional

from fastapi import Query


class PageParams:
    """Inject as FastAPI dependency: page: PageParams = Depends()."""

    MAX_PAGE_SIZE = 200

    def __init__(
        self,
        page: int = Query(1, ge=1, description="1-indexed page number"),
        page_size: int = Query(20, ge=1, le=200, description="Items per page (max 200)"),
    ):
        self.page = page
        self.page_size = min(page_size, self.MAX_PAGE_SIZE)
        self.offset = (page - 1) * self.page_size

    @property
    def limit(self) -> int:
        return self.page_size


def paginate(items: list[Any], params: PageParams) -> dict:
    """
    Slice an in-memory list and return the standard paginated dict.
    For DB-backed lists, pass the pre-sliced items and real total.
    """
    total = len(items)
    sliced = items[params.offset : params.offset + params.page_size]
    return _build(sliced, params, total)


def paginate_db(items: list[Any], params: PageParams, total: int) -> dict:
    """
    Use when DB already returns the sliced page.
    `items` is the current page, `total` is the full count.
    """
    return _build(items, params, total)


def _build(items: list[Any], params: PageParams, total: int) -> dict:
    total_pages = math.ceil(total / params.page_size) if params.page_size else 1
    return {
        "items": items,
        "pagination": {
            "page":        params.page,
            "page_size":   params.page_size,
            "total":       total,
            "total_pages": total_pages,
            "has_next":    params.page < total_pages,
            "has_prev":    params.page > 1,
        },
    }


class CellFilters:
    """
    Reusable filter set for cell/KPI list endpoints.

    query params:
      vendor   — ericsson | nokia | huawei
      region   — logical network region label (north, south, …)
      cluster  — site/cluster name
      cell_id  — exact match or prefix filter
    """

    def __init__(
        self,
        vendor:  Optional[str] = Query(None, description="ericsson|nokia|huawei"),
        region:  Optional[str] = Query(None, description="Logical region label"),
        cluster: Optional[str] = Query(None, description="Site / cluster name"),
        cell_id: Optional[str] = Query(None, description="Cell ID prefix filter"),
    ):
        self.vendor  = vendor.lower() if vendor else None
        self.region  = region
        self.cluster = cluster
        self.cell_id = cell_id

    def apply(self, items: list[dict]) -> list[dict]:
        """Filter an in-memory list by active filter fields."""
        result = items
        if self.vendor:
            result = [i for i in result if str(i.get("vendor", "")).lower() == self.vendor]
        if self.region:
            result = [i for i in result if i.get("region") == self.region]
        if self.cluster:
            result = [i for i in result if i.get("cluster") == self.cluster]
        if self.cell_id:
            result = [i for i in result if str(i.get("cell_id", "")).startswith(self.cell_id)]
        return result

    def as_dict(self) -> dict:
        return {k: v for k, v in {
            "vendor": self.vendor, "region": self.region,
            "cluster": self.cluster, "cell_id": self.cell_id,
        }.items() if v is not None}


class AlertFilters:
    """Filter set for alert list endpoints."""

    def __init__(
        self,
        vendor:   Optional[str] = Query(None),
        severity: Optional[str] = Query(None, description="critical|major|minor|warning"),
        rule_id:  Optional[str] = Query(None, description="Filter by rule ID"),
        cell_id:  Optional[str] = Query(None, description="Cell ID prefix"),
        source:   Optional[str] = Query(None, description="rule|ml|graph"),
    ):
        self.vendor   = vendor.lower() if vendor else None
        self.severity = severity
        self.rule_id  = rule_id
        self.cell_id  = cell_id
        self.source   = source

    def as_dict(self) -> dict:
        return {k: v for k, v in {
            "vendor": self.vendor, "severity": self.severity,
            "rule_id": self.rule_id, "cell_id": self.cell_id,
            "source": self.source,
        }.items() if v is not None}
