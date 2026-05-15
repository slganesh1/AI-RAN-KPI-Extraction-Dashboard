"""
OpenAPI Response Schemas — canonical Pydantic models for every endpoint.

Usage:
    @router.get("/list", response_model=KpiListOut)
    async def list_kpis(...):
        ...   # return plain dict; FastAPI validates + documents the schema

The ResponseWrapperMiddleware wraps these into the standard envelope:
    {"status": "success", "data": <payload>, "error": null, "meta": {...}, "timestamp": "..."}

Clients should unwrap `data`; the axios interceptor in client.ts does this automatically.
"""

from typing import Any, Generic, Optional, TypeVar

from pydantic import BaseModel, ConfigDict

T = TypeVar("T")


# ── Standard envelope (documentation reference) ───────────────────────────────

class Envelope(BaseModel, Generic[T]):
    """
    Every /api/v1/ response is wrapped in this envelope by middleware.
    Individual endpoint response_model= refers to the INNER `data` type.
    """
    status:    str
    data:      Optional[T]        = None
    error:     Optional[dict]     = None
    meta:      dict[str, Any]
    timestamp: str

    model_config = ConfigDict(arbitrary_types_allowed=True)


# ── Pagination ─────────────────────────────────────────────────────────────────

class Pagination(BaseModel):
    page:        int
    page_size:   int
    total:       int
    total_pages: int
    has_next:    bool
    has_prev:    bool


# ── KPI List ──────────────────────────────────────────────────────────────────

class KpiMetaOut(BaseModel):
    kpi_name:           str
    display_name:       Optional[str]   = None
    category:           Optional[str]   = None
    unit:               Optional[str]   = None
    direction:          Optional[str]   = None   # higher_is_better | lower_is_better
    threshold_warning:  Optional[float] = None
    threshold_critical: Optional[float] = None


class KpiListOut(BaseModel):
    kpis:            list[KpiMetaOut]
    total:           int
    category_filter: Optional[str] = None


# ── Cells ─────────────────────────────────────────────────────────────────────

class CellOut(BaseModel):
    cell_id:   str
    vendor:    str
    region:    Optional[str] = None
    cluster:   Optional[str] = None
    last_seen: Optional[str] = None


class CellListOut(BaseModel):
    items:      list[CellOut]
    pagination: Pagination
    filters:    dict[str, Any] = {}
    sort_by:    str = "cell_id"


# ── KPI Snapshot ──────────────────────────────────────────────────────────────

class KpiSnapshotOut(BaseModel):
    cell_id:    str
    vendor:     str
    kpis:       dict[str, float]
    thresholds: dict[str, Any]  = {}


# ── Timeseries ────────────────────────────────────────────────────────────────

class TimePointOut(BaseModel):
    timestamp: str
    value:     float


class TimeseriesOut(BaseModel):
    cell_id:    str
    kpi_name:   str
    vendor:     str
    hours:      int
    unit:       Optional[str] = None
    thresholds: dict[str, Any] = {}
    items:      list[TimePointOut]
    pagination: Pagination


# ── Network Summary ───────────────────────────────────────────────────────────

class NetworkSummaryOut(BaseModel):
    total_cells:             Optional[int]            = None
    active_alerts:           Optional[int]            = None
    avg_rsrp_dbm:            Optional[float]          = None
    avg_sinr_db:             Optional[float]          = None
    avg_prb_utilization_pct: Optional[float]          = None
    cells_by_vendor:         dict[str, int]           = {}
    alerts_by_severity:      dict[str, int]           = {}
    vendors:                 Optional[dict[str, Any]] = None
    timestamp:               Optional[str]            = None


# ── Vendor Compare ────────────────────────────────────────────────────────────

class VendorKpiStats(BaseModel):
    vendor:     str
    avg:        Optional[float] = None
    min:        Optional[float] = None
    max:        Optional[float] = None
    p95:        Optional[float] = None
    cell_count: int             = 0


class VendorCompareOut(BaseModel):
    kpi_name:   str
    unit:       Optional[str] = None
    direction:  Optional[str] = None
    thresholds: dict[str, Any] = {}
    hours:      int
    vendors:    dict[str, Any] = {}


# ── Worst Cells ───────────────────────────────────────────────────────────────

class WorstCellOut(BaseModel):
    cell_id:         str
    vendor:          str
    composite_score: Optional[float]      = None
    kpi_values:      dict[str, float]     = {}
    alerts:          list[str]            = []


class WorstCellsOut(BaseModel):
    cells:   list[WorstCellOut]
    total:   int
    filters: dict[str, Any] = {}


# ── Alerts ────────────────────────────────────────────────────────────────────

class AlertOut(BaseModel):
    alert_id:        Optional[str]        = None
    rule_id:         Optional[str]        = None
    rule_name:       Optional[str]        = None
    cell_id:         str
    vendor:          str
    severity:        str                            # critical | major | minor | warning
    source:          Optional[str]        = "rule"  # rule | ml | graph
    confidence:      Optional[float]      = None
    diagnosis:       Optional[str]        = None
    recommendation:  Optional[str]        = None
    recommendations: list[Any]           = []
    kpi_values:      dict[str, Any]       = {}
    triggered_at:    Optional[str]        = None
    acknowledged:    bool                 = False
    acknowledged_by: Optional[str]        = None
    status:          Optional[str]        = "active"


class AlertListOut(BaseModel):
    items:    list[AlertOut]
    pagination: Pagination
    filters:  dict[str, Any] = {}
    sort_by:  str
    sort_dir: str
    hours:    Optional[int] = None


class AlertStatsOut(BaseModel):
    total:       int             = 0
    by_severity: dict[str, int] = {}
    by_vendor:   dict[str, int] = {}


class AcknowledgeOut(BaseModel):
    acknowledged:    bool
    alert_id:        str
    acknowledged_by: str


# ── RCA ───────────────────────────────────────────────────────────────────────

class FeatureImportanceOut(BaseModel):
    feature:          str
    contribution_pct: float
    value:            Optional[float] = None
    direction:        Optional[str]   = None
    shap_value:       Optional[float] = None


class RecommendationOut(BaseModel):
    priority:        Optional[int] = None
    action:          str
    expected_impact: Optional[str] = None
    vendor_specific: Optional[str] = None
    timeframe:       Optional[str] = None


class RCAOut(BaseModel):
    # Identifiers
    cell_id:    str
    vendor:     str
    report_id:  Optional[str] = None
    generated_at: Optional[str] = None
    evaluated_at: Optional[str] = None

    # Hybrid engine layers
    alerts:              list[AlertOut] = []
    root_cause_kpi:      Optional[str]  = None
    causal_chain:        list[str]      = []   # ordered KPI chain from root to downstream
    root_cause_category: str            = "UNKNOWN"
    ml_anomaly_score:    Optional[float] = None
    graph_degraded_kpis: list[str]      = []
    overall_severity:    Optional[str]  = None
    overall_confidence:  float          = 0.0
    triggered:           bool           = False

    # LLM enrichment (present when with_insights=True or RCA agent ran)
    root_cause:          Optional[str]  = None
    confidence:          Optional[str]  = None   # HIGH | MEDIUM | LOW
    cause_chain:         list[str]      = []     # human-readable narrative chain
    evidence:            list[str]      = []
    impact_assessment:   Optional[str]  = None
    recommendations:     list[Any]      = []
    feature_importance:  list[FeatureImportanceOut] = []
    correlation_alerts:  list[Any]      = []
    kpi_snapshot:        dict[str, float] = {}


class CorrelationRulesOut(BaseModel):
    rules: list[dict[str, Any]]
    total: int


# ── Prediction ────────────────────────────────────────────────────────────────

class ForecastPointOut(BaseModel):
    timestamp: str
    forecast:  float
    lower_95:  Optional[float] = None
    upper_95:  Optional[float] = None


class ForecastOut(BaseModel):
    cell_id:          str
    vendor:           str
    kpi_name:         str
    horizon_hours:    int
    forecast:         list[ForecastPointOut]
    trend_direction:  Optional[str]  = None
    anomaly_detected: Optional[bool] = None
    generated_at:     Optional[str]  = None
    # LLM enrichment
    llm_insight:      Optional[str]  = None
    llm_risks:        list[str]      = []
    llm_actions:      list[str]      = []


class AnomalyScoreOut(BaseModel):
    cell_id:       str
    vendor:        str
    anomaly_score: Optional[float] = None
    is_anomaly:    bool            = False
    reasons:       list[str]       = []
    kpis:          dict[str, float] = {}
    timestamp:     Optional[str]   = None


class AnomalyScoresOut(BaseModel):
    items:      list[AnomalyScoreOut]
    pagination: Pagination
    vendor:     Optional[str]   = None
    threshold:  Optional[float] = None


class CapacityRiskOut(BaseModel):
    cells_at_risk: list[Any] = []
    total:         int        = 0


# ── Chat ──────────────────────────────────────────────────────────────────────

class ChatOut(BaseModel):
    response:        str
    model:           str
    session_id:      str
    intent:          Optional[str] = None    # rca | prediction | kpi_query | general_chat
    suggestions:     list[str]    = []
    referenced_kpis: list[str]    = []
    agent_result:    Optional[Any] = None
    timestamp:       str


# ── Auth ──────────────────────────────────────────────────────────────────────

class TokenOut(BaseModel):
    access_token: str
    token_type:   str
    expires_in:   int
    user:         dict[str, Any]


class UserOut(BaseModel):
    username:  str
    full_name: Optional[str] = None
    email:     Optional[str] = None
    role:      str
    disabled:  bool = False
