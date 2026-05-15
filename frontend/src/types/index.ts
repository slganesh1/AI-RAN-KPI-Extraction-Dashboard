// ── Primitives ────────────────────────────────────────────────────────────────
export type Vendor   = "ericsson" | "nokia" | "huawei";
export type Severity = "critical" | "major" | "minor" | "warning";
export type KpiCategory = "mobility" | "coverage" | "capacity" | "reliability" | "qoe";
export type AlertSource  = "rule" | "ml" | "graph";
export type ChatIntent   = "rca" | "prediction" | "kpi_query" | "general_chat";
export type TrendDir     = "increasing" | "decreasing" | "stable";
export type ConfidenceLevel = "HIGH" | "MEDIUM" | "LOW";

// ── Standard API envelope (axios interceptor unwraps `data` automatically) ────
export interface ApiEnvelope<T> {
  status:    "success" | "error";
  data:      T | null;
  error:     { code: number; message: string; details: unknown[] } | null;
  meta:      { api_version: string };
  timestamp: string;
}

// ── Pagination ─────────────────────────────────────────────────────────────────
export interface Pagination {
  page:        number;
  page_size:   number;
  total:       number;
  total_pages: number;
  has_next:    boolean;
  has_prev:    boolean;
}

export interface PagedResult<T> {
  items:      T[];
  pagination: Pagination;
}

// ── KPI metadata ───────────────────────────────────────────────────────────────
export interface KpiMeta {
  kpi_name:           string;
  display_name:       string;
  category:           KpiCategory;
  unit:               string;
  direction:          "higher_is_better" | "lower_is_better";
  threshold_warning:  number;
  threshold_critical: number;
}

export interface KpiThreshold {
  unit:      string;
  direction: string;
  warning?:  number;
  critical?: number;
  good?:     number;
}

export interface TimePoint {
  timestamp: string;
  value:     number;
}

export type KpiSnapshot = Record<string, number>;

// ── Cells ─────────────────────────────────────────────────────────────────────
export interface Cell {
  cell_id:   string;
  vendor:    Vendor;
  region?:   string;
  cluster?:  string;
  last_seen?: string;
}

export interface CellListResult extends PagedResult<Cell> {
  filters:  Record<string, string>;
  sort_by:  string;
}

export interface CellSnapshot {
  cell_id:    string;
  vendor:     Vendor;
  kpis:       KpiSnapshot;
  thresholds: Record<string, KpiThreshold>;
}

export interface TimeseriesResult extends PagedResult<TimePoint> {
  cell_id:    string;
  kpi_name:   string;
  vendor:     string;
  hours:      number;
  unit?:      string;
  thresholds: KpiThreshold;
}

// ── Network summary ────────────────────────────────────────────────────────────
export interface NetworkSummary {
  total_cells?:             number;
  active_alerts?:           number;
  avg_rsrp_dbm?:            number;
  avg_sinr_db?:             number;
  avg_prb_utilization_pct?: number;
  cells_by_vendor:          Record<string, number>;
  alerts_by_severity:       Record<string, number>;
  vendors?:                 Record<string, KpiSnapshot>;
  timestamp?:               string;
}

// ── Alerts ─────────────────────────────────────────────────────────────────────
export interface Alert {
  alert_id?:        string;
  rule_id?:         string;
  rule_name?:       string;
  cell_id:          string;
  vendor:           Vendor;
  severity:         Severity;
  source?:          AlertSource;
  confidence?:      number;
  diagnosis?:       string;
  recommendation?:  string;
  recommendations?: unknown[];
  kpi_values:       KpiSnapshot;
  triggered_at?:    string;
  acknowledged:     boolean;
  acknowledged_by?: string;
  status?:          "active" | "acknowledged" | "resolved";
}

export interface AlertListResult extends PagedResult<Alert> {
  filters:  Record<string, string>;
  sort_by:  string;
  sort_dir: string;
}

export interface AlertStats {
  total:       number;
  by_severity: Record<string, number>;
  by_vendor:   Record<string, number>;
}

// ── RCA ────────────────────────────────────────────────────────────────────────
export interface FeatureImportance {
  feature:          string;
  contribution_pct: number;
  value:            number | null;
  direction:        string;
  shap_value?:      number;
}

export interface RcaRecommendation {
  priority?:        number;
  action:           string;
  expected_impact?: string;
  vendor_specific?: string;
  timeframe?:       string;
}

export interface RCAReport {
  // identifiers
  report_id?:   string;
  generated_at?: string;
  evaluated_at?: string;
  cell_id:      string;
  vendor:       Vendor;

  // Hybrid engine results (always present)
  alerts:              Alert[];
  root_cause_kpi?:     string;
  causal_chain:        string[];   // ordered KPI names — root → downstream
  root_cause_category: string;
  ml_anomaly_score?:   number;
  graph_degraded_kpis: string[];
  overall_severity?:   string;
  overall_confidence:  number;
  triggered:           boolean;

  // LLM enrichment (present after RCA agent runs)
  root_cause?:         string;
  confidence?:         ConfidenceLevel;
  cause_chain:         string[];   // human-readable narrative steps
  evidence:            string[];
  impact_assessment?:  string;
  recommendations:     RcaRecommendation[];
  feature_importance:  FeatureImportance[];
  correlation_alerts:  { rule: string; severity: Severity; diagnosis: string }[];
  kpi_snapshot:        KpiSnapshot;
}

// ── Prediction ─────────────────────────────────────────────────────────────────
export interface ForecastPoint {
  timestamp: string;
  forecast:  number;
  lower_95?: number;
  upper_95?: number;
}

export interface ForecastResult {
  cell_id:          string;
  vendor:           string;
  kpi_name:         string;
  horizon_hours:    number;
  forecast:         ForecastPoint[];
  trend_direction?: TrendDir;
  anomaly_detected?: boolean;
  generated_at?:    string;
  llm_insight?:     string;
  llm_risks?:       string[];
  llm_actions?:     string[];
}

export interface AnomalyScore {
  cell_id:       string;
  vendor:        Vendor;
  anomaly_score?: number;
  is_anomaly:    boolean;
  reasons:       string[];
  kpis:          KpiSnapshot;
  timestamp?:    string;
}

export interface AnomalyScoresResult extends PagedResult<AnomalyScore> {
  vendor?:    string;
  threshold?: number;
}

// ── Vendor compare ─────────────────────────────────────────────────────────────
export interface VendorKpiStats {
  vendor:     string;
  avg?:       number;
  min?:       number;
  max?:       number;
  p95?:       number;
  cell_count: number;
}

export interface VendorSeriesPoint {
  timestamp: string;
  value:     number;
}

export interface VendorCompare {
  kpi_name:   string;
  unit?:      string;
  direction?: string;
  thresholds: KpiThreshold;
  hours:      number;
  vendors:    Record<string, VendorSeriesPoint[]>;
}

// ── Worst cells ────────────────────────────────────────────────────────────────
export interface WorstCell {
  cell_id:          string;
  vendor:           Vendor;
  composite_score?: number;
  kpi_values:       KpiSnapshot;
  alerts:           string[];
}

// ── Chat ───────────────────────────────────────────────────────────────────────
export interface ChatMessage {
  role:      "user" | "assistant";
  content:   string;
  timestamp: string;
  model?:    string;
  suggestions?: string[];
  intent?:   ChatIntent;
}

export interface ChatResponse {
  response:        string;
  model:           string;
  session_id:      string;
  intent?:         ChatIntent;
  suggestions:     string[];
  referenced_kpis: string[];
  timestamp:       string;
}

// ── Auth ───────────────────────────────────────────────────────────────────────
export interface User {
  username:   string;
  full_name:  string;
  email:      string;
  role:       "admin" | "engineer" | "viewer";
}
