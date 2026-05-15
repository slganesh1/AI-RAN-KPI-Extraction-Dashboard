import React, { useState, useCallback, useRef, useEffect, useMemo } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Bell, CheckCircle, Filter, AlertTriangle, AlertOctagon, Info,
  ChevronDown, ChevronUp, Activity, Download, BellOff, Webhook,
  ShieldCheck, SlidersHorizontal, Network, Plus, Trash2, Send,
  RotateCcw, Save, TestTube2, BotMessageSquare, Loader2, ExternalLink,
  Zap, Brain, TrendingDown, List,
} from "lucide-react";
import { format } from "date-fns";
import { useNavigate } from "react-router-dom";
import {
  getActiveAlerts, getAlertHistory, getAlertStats, acknowledgeAlert,
  getAllAnomalyScores, listKpis, listCorrelationRules, sendWebhook,
  triggerRCA,
} from "../../api/client";
import type { Alert, Severity } from "../../types";
import clsx from "clsx";
import { useWebSocket } from "../../hooks/useWebSocket";
import type { WsAlertEvent } from "../../hooks/useWebSocket";
import { useAlertNotifications } from "../../hooks/useAlertNotifications";
import { Pagination } from "../../components/Pagination";
import { exportToCSV } from "../../utils/export";

// ── Types ─────────────────────────────────────────────────────────────────────

type SubTab = "alerts" | "rules" | "webhooks" | "correlation";

interface WebhookConfig {
  id:       string;
  name:     string;
  url:      string;
  type:     "slack" | "teams" | "generic";
  severity: "critical" | "major" | "all";
  enabled:  boolean;
}

// ── Constants ─────────────────────────────────────────────────────────────────

const SEVERITY_CONFIG: Record<Severity, { icon: React.FC<any>; color: string; bg: string; border: string }> = {
  critical: { icon: AlertOctagon,  color: "text-ran-danger",  bg: "bg-ran-danger/10",  border: "border-ran-danger/30" },
  major:    { icon: AlertTriangle, color: "text-ran-warning", bg: "bg-ran-warning/10", border: "border-ran-warning/30" },
  minor:    { icon: Info,          color: "text-ran-accent",  bg: "bg-ran-accent/10",  border: "border-ran-accent/30" },
  warning:  { icon: Info,          color: "text-ran-muted",   bg: "bg-ran-surface",    border: "border-ran-border" },
};

const PAGE_SIZE = 20;
const WEBHOOKS_KEY   = "ran-alert-webhooks";
const RULE_EDITS_KEY = "ran-alert-rule-edits";

// ── Helpers ───────────────────────────────────────────────────────────────────

function safeFormat(ts: string | null | undefined): string {
  if (!ts) return "—";
  try {
    const d = new Date(ts);
    if (isNaN(d.getTime())) return "—";
    return format(d, "HH:mm · dd MMM");
  } catch { return "—"; }
}

function toArray(v: unknown): unknown[] {
  if (Array.isArray(v)) return v;
  if (typeof v === "string") { try { const p = JSON.parse(v); return Array.isArray(p) ? p : []; } catch { return []; } }
  return [];
}

function toObject(v: unknown): Record<string, unknown> {
  if (v && typeof v === "object" && !Array.isArray(v)) return v as Record<string, unknown>;
  if (typeof v === "string") { try { return JSON.parse(v) || {}; } catch { return {}; } }
  return {};
}

function loadWebhooks(): WebhookConfig[] {
  try { return JSON.parse(localStorage.getItem(WEBHOOKS_KEY) ?? "[]"); } catch { return []; }
}

function saveWebhooks(whs: WebhookConfig[]) {
  localStorage.setItem(WEBHOOKS_KEY, JSON.stringify(whs));
}

function loadRuleEdits(): Record<string, number> {
  try { return JSON.parse(localStorage.getItem(RULE_EDITS_KEY) ?? "{}"); } catch { return {}; }
}

function saveRuleEdits(edits: Record<string, number>) {
  localStorage.setItem(RULE_EDITS_KEY, JSON.stringify(edits));
}

function newId() { return Math.random().toString(36).slice(2, 9); }

// ── Inline AI Analysis panel ──────────────────────────────────────────────────

type AiStatus = "idle" | "loading" | "done" | "error";

function AiAnalysisPanel({ alert }: { alert: Alert }) {
  const navigate  = useNavigate();
  const [status,  setStatus]  = useState<AiStatus>("idle");
  const [report,  setReport]  = useState<any>(null);
  const [errMsg,  setErrMsg]  = useState("");

  const kpiValues = toObject(alert.kpi_values);

  async function runAnalysis() {
    setStatus("loading");
    setErrMsg("");
    try {
      const res = await triggerRCA(
        alert.cell_id,
        alert.vendor,
        undefined,
        Object.keys(kpiValues).length > 0 ? (kpiValues as Record<string, number>) : undefined,
      );
      setReport(res);
      setStatus("done");
    } catch (e: any) {
      setErrMsg(e?.response?.data?.detail || e?.message || "Analysis failed");
      setStatus("error");
    }
  }

  function openInCopilot() {
    const kpiStr = Object.entries(kpiValues)
      .map(([k, v]) => `${k}=${typeof v === "number" ? (v as number).toFixed(2) : v}`)
      .join(", ");
    const prompt = `Analyse alert for cell ${alert.cell_id} (${alert.vendor}). ` +
      `Alert: ${alert.rule_name} [${alert.severity}]. ` +
      `Diagnosis: ${alert.diagnosis}. ` +
      (kpiStr ? `Current KPIs: ${kpiStr}. ` : "") +
      `What is the likely root cause and what actions should I take?`;
    sessionStorage.setItem("copilot_prefill", prompt);
    navigate("/copilot");
  }

  // Idle state — just show the button
  if (status === "idle") {
    return (
      <div className="flex items-center gap-2 pt-1">
        <button
          onClick={runAnalysis}
          className="flex items-center gap-2 px-3 py-2 rounded-lg bg-ran-accent/15 border border-ran-accent/30
                     text-ran-accent text-xs font-medium hover:bg-ran-accent/25 transition-colors"
        >
          <Brain className="w-3.5 h-3.5" />
          Analyse with AI
        </button>
        <button
          onClick={openInCopilot}
          className="flex items-center gap-2 px-3 py-2 rounded-lg border border-ran-border
                     text-ran-muted text-xs hover:text-ran-accent hover:border-ran-accent/30 transition-colors"
        >
          <BotMessageSquare className="w-3.5 h-3.5" />
          Ask Copilot
        </button>
      </div>
    );
  }

  // Loading
  if (status === "loading") {
    return (
      <div className="flex items-center gap-3 px-4 py-3 rounded-xl bg-ran-surface border border-ran-border">
        <Loader2 className="w-4 h-4 animate-spin text-ran-accent flex-shrink-0" />
        <div>
          <p className="text-xs font-medium text-ran-text">Running AI analysis on {alert.cell_id}…</p>
          <p className="text-[10px] text-ran-muted mt-0.5">Correlation engine · ML anomaly detection · LLM explanation</p>
        </div>
      </div>
    );
  }

  // Error
  if (status === "error") {
    return (
      <div className="flex items-center justify-between px-4 py-3 rounded-xl bg-ran-danger/10 border border-ran-danger/20">
        <p className="text-xs text-ran-danger">{errMsg}</p>
        <button onClick={() => setStatus("idle")} className="text-[10px] text-ran-muted hover:text-ran-text">Retry</button>
      </div>
    );
  }

  // Done — render structured findings
  const confidence = report?.overall_confidence ?? 0;
  const rootKpi    = report?.root_cause_kpi;
  const mlScore    = report?.ml_anomaly_score;
  const causal     = (report?.causal_chain ?? report?.cause_chain ?? []) as string[];
  const recs       = (report?.recommendations ?? []) as string[];
  const evidence   = (report?.evidence ?? []) as string[];
  const corrAlerts = (report?.correlation_alerts ?? []) as any[];

  const confidenceColor =
    confidence >= 0.7 ? "text-ran-danger" :
    confidence >= 0.4 ? "text-amber-400" : "text-ran-success";

  return (
    <div className="rounded-xl border border-ran-accent/25 bg-ran-accent/5 overflow-hidden">
      {/* Header bar */}
      <div className="flex items-center justify-between px-4 py-2.5 bg-ran-accent/10 border-b border-ran-accent/20">
        <div className="flex items-center gap-2">
          <Brain className="w-3.5 h-3.5 text-ran-accent" />
          <span className="text-xs font-semibold text-ran-accent">AI RCA — {alert.cell_id}</span>
        </div>
        <div className="flex items-center gap-3">
          {/* Confidence pill */}
          <span className={clsx("text-[10px] font-bold", confidenceColor)}>
            {Math.round(confidence * 100)}% confidence
          </span>
          {mlScore != null && (
            <span className={clsx("text-[10px] px-2 py-0.5 rounded-full font-medium",
              mlScore > 0.6 ? "bg-ran-danger/20 text-ran-danger" : "bg-ran-success/20 text-ran-success")}>
              ML score {(mlScore * 100).toFixed(0)}%
            </span>
          )}
          <button onClick={() => setStatus("idle")}
            className="text-ran-muted hover:text-ran-text transition-colors">
            <ChevronUp className="w-3 h-3" />
          </button>
        </div>
      </div>

      <div className="px-4 py-3 space-y-3">
        {/* Root cause KPI */}
        {rootKpi && (
          <div className="flex items-center gap-2">
            <TrendingDown className="w-3.5 h-3.5 text-ran-danger flex-shrink-0" />
            <span className="text-[10px] uppercase tracking-wider text-ran-muted">Root cause KPI:</span>
            <code className="text-xs font-mono font-bold text-ran-danger">{rootKpi}</code>
          </div>
        )}

        {/* Causal chain */}
        {causal.length > 0 && (
          <div>
            <p className="text-[10px] uppercase tracking-wider text-ran-muted mb-1.5 flex items-center gap-1.5">
              <Zap className="w-3 h-3" /> Causal Chain
            </p>
            <div className="flex flex-wrap items-center gap-1">
              {causal.map((step, i) => (
                <React.Fragment key={i}>
                  <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-ran-surface border border-ran-border text-ran-text">
                    {step}
                  </span>
                  {i < causal.length - 1 && <span className="text-ran-muted text-[10px]">→</span>}
                </React.Fragment>
              ))}
            </div>
          </div>
        )}

        {/* Evidence */}
        {evidence.length > 0 && (
          <div>
            <p className="text-[10px] uppercase tracking-wider text-ran-muted mb-1.5 flex items-center gap-1.5">
              <List className="w-3 h-3" /> Evidence
            </p>
            <ul className="space-y-0.5">
              {evidence.slice(0, 4).map((e, i) => (
                <li key={i} className="text-[11px] text-ran-muted flex gap-1.5">
                  <span className="text-ran-accent mt-0.5 flex-shrink-0">›</span>{e}
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Correlated alerts */}
        {corrAlerts.length > 0 && (
          <div className="flex items-center gap-2">
            <Network className="w-3.5 h-3.5 text-amber-400 flex-shrink-0" />
            <span className="text-[10px] text-ran-muted">
              {corrAlerts.length} correlated rule{corrAlerts.length > 1 ? "s" : ""} fired:&nbsp;
              <span className="text-ran-text">{corrAlerts.slice(0, 3).map((r: any) => r.rule_name || r).join(", ")}</span>
            </span>
          </div>
        )}

        {/* Recommendations */}
        {recs.length > 0 && (
          <div className="bg-ran-surface rounded-lg p-3">
            <p className="text-[10px] uppercase tracking-wider text-ran-muted mb-2">Recommendations</p>
            <ul className="space-y-1.5">
              {recs.map((r, i) => (
                <li key={i} className="flex gap-2 text-xs text-ran-text">
                  <span className="text-ran-accent font-bold mt-0.5 flex-shrink-0">{i + 1}.</span>
                  {r}
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Footer actions */}
        <div className="flex items-center gap-2 pt-1 border-t border-ran-border/40">
          <button
            onClick={openInCopilot}
            className="flex items-center gap-1.5 text-[11px] text-ran-accent hover:underline"
          >
            <BotMessageSquare className="w-3 h-3" />
            Continue deep-dive in AI Copilot →
          </button>
          <span className="text-ran-border">·</span>
          <button onClick={runAnalysis}
            className="text-[11px] text-ran-muted hover:text-ran-text transition-colors">
            Re-run
          </button>
        </div>
      </div>
    </div>
  );
}

// ── AlertRow ──────────────────────────────────────────────────────────────────

function AlertRow({
  alert,
  onAck,
  pendingAck,
}: {
  alert: Alert;
  onAck: (id: string) => void;
  pendingAck: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  const cfg = SEVERITY_CONFIG[alert.severity] || SEVERITY_CONFIG.warning;
  const Icon = cfg.icon;
  const recommendations = toArray(alert.recommendations);
  const kpiValues = toObject(alert.kpi_values);

  return (
    <div className={clsx(
      "border rounded-xl overflow-hidden transition-all duration-300",
      cfg.border, cfg.bg,
      pendingAck && "opacity-50 scale-[0.99]"
    )}>
      <div className="flex items-center gap-3 px-4 py-3 cursor-pointer" onClick={() => setExpanded((p) => !p)}>
        <Icon className={clsx("w-4 h-4 flex-shrink-0", cfg.color)} />

        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <span className={clsx("text-xs font-semibold uppercase px-2 py-0.5 rounded", cfg.color,
              alert.severity === "critical" ? "bg-ran-danger/20" : alert.severity === "major" ? "bg-ran-warning/20" : "bg-ran-accent/20"
            )}>
              {alert.severity}
            </span>
            <span className="text-sm font-medium text-ran-text">{alert.rule_name}</span>
            <span className="text-xs text-ran-muted">·</span>
            <span className="text-xs text-ran-muted font-mono">{alert.cell_id}</span>
            <span className="text-[10px] px-1.5 py-0.5 rounded border border-ran-border text-ran-muted uppercase">{alert.vendor}</span>
            {alert.status === "acknowledged" && (
              <span className="text-[10px] px-1.5 py-0.5 rounded bg-ran-success/10 border border-ran-success/20 text-ran-success flex items-center gap-1">
                <ShieldCheck className="w-2.5 h-2.5" /> acked
              </span>
            )}
          </div>
          <p className="text-xs text-ran-muted mt-1 truncate">{alert.diagnosis}</p>
        </div>

        <div className="flex items-center gap-3 flex-shrink-0">
          <span className="text-[11px] text-ran-muted">{safeFormat(alert.triggered_at)}</span>
          {alert.status === "active" && !pendingAck && (
            <button
              onClick={(e) => { e.stopPropagation(); onAck(alert.alert_id); }}
              className="text-[11px] px-2.5 py-1 rounded-lg bg-ran-surface border border-ran-border
                         text-ran-muted hover:text-ran-success hover:border-ran-success/40 transition-colors"
            >
              Ack
            </button>
          )}
          {expanded ? <ChevronUp className="w-4 h-4 text-ran-muted" /> : <ChevronDown className="w-4 h-4 text-ran-muted" />}
        </div>
      </div>

      {expanded && (
        <div className="px-4 pb-4 pt-1 border-t border-ran-border/40 space-y-3">
          {Object.entries(kpiValues).length > 0 && (
            <div>
              <p className="text-[10px] uppercase tracking-wider text-ran-muted mb-2">Triggered KPI Values</p>
              <div className="flex flex-wrap gap-2">
                {Object.entries(kpiValues).map(([kpi, val]) => (
                  <span key={kpi} className="text-xs font-mono px-2 py-1 rounded bg-ran-surface border border-ran-border text-ran-text">
                    {kpi}: <span className={cfg.color}>{typeof val === "number" ? val.toFixed(2) : String(val)}</span>
                  </span>
                ))}
              </div>
            </div>
          )}
          {recommendations.length > 0 && (
            <div>
              <p className="text-[10px] uppercase tracking-wider text-ran-muted mb-2">Recommendations</p>
              <ul className="space-y-1">
                {recommendations.map((r, i) => (
                  <li key={i} className="flex gap-2 text-xs text-ran-text">
                    <span className="text-ran-accent mt-0.5">›</span>
                    {String(r)}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {alert.acknowledged_by && (
            <p className="text-[10px] text-ran-muted">
              Acknowledged by <span className="text-ran-text font-medium">{alert.acknowledged_by}</span>
            </p>
          )}

          {/* AI Analysis */}
          <div className="border-t border-ran-border/40 pt-3">
            <AiAnalysisPanel alert={alert} />
          </div>
        </div>
      )}
    </div>
  );
}

// ── AlertsSubTab ──────────────────────────────────────────────────────────────

function AlertsSubTab({
  webhooks,
  onNewAlert,
}: {
  webhooks: WebhookConfig[];
  onNewAlert: (alert: WsAlertEvent) => void;
}) {
  const [severityFilter, setSeverityFilter] = useState<Severity | "all">("all");
  const [vendorFilter,   setVendorFilter]   = useState<string>("all");
  const [showAcked,      setShowAcked]      = useState(false);
  const [page,           setPage]           = useState(1);
  const [pendingAcks,    setPendingAcks]    = useState<Set<string>>(new Set());

  const queryClient = useQueryClient();
  const { enabled: notifEnabled, toggle: toggleNotif } = useAlertNotifications();

  const alertInvalidateTimer = useRef<ReturnType<typeof setTimeout>>();
  const handleAlert = useCallback((evt: WsAlertEvent) => {
    clearTimeout(alertInvalidateTimer.current);
    alertInvalidateTimer.current = setTimeout(() => {
      queryClient.invalidateQueries({ queryKey: ["alerts"] });
      queryClient.invalidateQueries({ queryKey: ["alert-stats"] });
    }, 5_000);
    onNewAlert(evt);
  }, [queryClient, onNewAlert]);

  const { connected } = useWebSocket({ onAlert: handleAlert });

  const queryFn = showAcked
    ? () => getAlertHistory({ vendor: vendorFilter !== "all" ? vendorFilter : undefined, severity: severityFilter !== "all" ? severityFilter : undefined, hours: 48, page, page_size: PAGE_SIZE })
    : () => getActiveAlerts({ vendor: vendorFilter !== "all" ? vendorFilter : undefined, severity: severityFilter !== "all" ? severityFilter : undefined, page, page_size: PAGE_SIZE });

  const { data: alertsData, isLoading } = useQuery({
    queryKey: ["alerts", severityFilter, vendorFilter, page, showAcked],
    queryFn,
    refetchInterval: 30_000,
  });

  const { data: stats } = useQuery({ queryKey: ["alert-stats"], queryFn: () => getAlertStats(), refetchInterval: 30_000 });
  const { data: anomalyData, isLoading: anomalyLoading } = useQuery({
    queryKey: ["anomaly-scores", vendorFilter],
    queryFn: () => getAllAnomalyScores({ vendor: vendorFilter !== "all" ? vendorFilter : undefined, page_size: 30 }),
    refetchInterval: 60_000,
  });

  const ackMutation = useMutation({
    mutationFn: acknowledgeAlert,
    onMutate: (alertId) => setPendingAcks((s) => new Set(s).add(alertId)),
    onSettled: (_, __, alertId) => {
      setPendingAcks((s) => { const n = new Set(s); n.delete(alertId); return n; });
      queryClient.invalidateQueries({ queryKey: ["alerts"] });
    },
  });

  const _alertsData = alertsData as any;
  const _stats = stats as any;
  const _anomalyData = anomalyData as any;
  const alerts: Alert[] = _alertsData?.items || [];
  const pagination = _alertsData?.pagination;
  const totalPages  = pagination?.total_pages ?? 1;
  const totalAlerts = pagination?.total ?? alerts.length;
  const bySeverity  = _stats?.by_severity || {};
  const allScoredCells: any[] = _anomalyData?.cells || [];
  const anomalyCells  = allScoredCells.filter((c: any) => c.is_anomaly);
  const totalScored   = _anomalyData?.total_scored ?? 0;

  function handleExportCSV() {
    const rows = alerts.map((a) => ({
      alert_id: a.alert_id, severity: a.severity, rule_name: a.rule_name,
      cell_id: a.cell_id, vendor: a.vendor, diagnosis: a.diagnosis,
      triggered_at: a.triggered_at, status: a.status,
    }));
    exportToCSV(rows as any, `alerts_${new Date().toISOString().slice(0, 10)}.csv`);
  }

  return (
    <div className="space-y-6">
      {/* Header row */}
      <div className="flex items-center justify-between flex-wrap gap-3">
        <p className="text-ran-muted text-sm">
          {totalAlerts} {showAcked ? "historical" : "active"} · last 24h: {_stats?.last_24h ?? "—"}
        </p>
        <div className="flex items-center gap-2 flex-wrap">
          <button
            onClick={() => setShowAcked((p) => !p)}
            className={clsx(
              "flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-medium transition-colors",
              showAcked
                ? "bg-ran-success/10 border-ran-success/30 text-ran-success"
                : "bg-ran-surface border-ran-border text-ran-muted hover:text-ran-text"
            )}
          >
            <ShieldCheck className="w-3.5 h-3.5" />
            {showAcked ? "Showing acknowledged" : "Show acknowledged"}
          </button>
          <button onClick={toggleNotif}
            className={clsx("flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-medium transition-colors",
              notifEnabled ? "bg-ran-accent/10 border-ran-accent/30 text-ran-accent" : "bg-ran-surface border-ran-border text-ran-muted hover:text-ran-text"
            )}>
            {notifEnabled ? <Bell className="w-3.5 h-3.5" /> : <BellOff className="w-3.5 h-3.5" />}
            {notifEnabled ? "Notifs on" : "Notifs off"}
          </button>
          <button onClick={handleExportCSV} disabled={alerts.length === 0}
            className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-ran-border text-xs font-medium text-ran-muted hover:text-ran-text hover:border-ran-accent transition-colors disabled:opacity-40 disabled:cursor-not-allowed">
            <Download className="w-3.5 h-3.5" />Export CSV
          </button>
          <div className={clsx("flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-medium",
            connected ? "text-ran-success bg-ran-success/10 border-ran-success/30" : "text-ran-muted bg-ran-surface border-ran-border")}>
            <span className={clsx("w-1.5 h-1.5 rounded-full", connected ? "bg-ran-success animate-pulse" : "bg-ran-muted")} />
            {connected ? "Live" : "Polling"}
          </div>
        </div>
      </div>

      {/* Stats */}
      <div className="grid grid-cols-4 gap-4">
        {[
          { label: "Critical", key: "critical", color: "text-ran-danger",  bg: "bg-ran-danger/10",  border: "border-ran-danger/30" },
          { label: "Major",    key: "major",    color: "text-ran-warning", bg: "bg-ran-warning/10", border: "border-ran-warning/30" },
          { label: "Minor",    key: "minor",    color: "text-ran-accent",  bg: "bg-ran-accent/10",  border: "border-ran-accent/30" },
          { label: "Total",    key: "_total",   color: "text-ran-text",    bg: "bg-ran-card",       border: "border-ran-border" },
        ].map(({ label, key, color, bg, border }) => (
          <div key={key} className={`rounded-xl border p-4 ${bg} ${border}`}>
            <p className="text-xs text-ran-muted">{label}</p>
            <p className={`text-3xl font-bold mt-1 tabular-nums ${color}`}>
              {key === "_total" ? _alertsData?.pagination?.total ?? 0 : bySeverity[key] ?? 0}
            </p>
          </div>
        ))}
      </div>

      {/* Anomaly panel */}
      <div className="bg-ran-card border border-ran-border rounded-xl p-5">
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-sm font-semibold text-ran-text flex items-center gap-2">
            <Activity className="w-4 h-4 text-ran-accent" />Cell Anomaly Scores
          </h3>
          <span className="text-[11px] text-ran-muted">
            {totalScored > 0 && <><span className={clsx("font-bold", anomalyCells.length > 0 ? "text-ran-danger" : "text-ran-success")}>{anomalyCells.length}</span>/{totalScored} anomalous · </>}
            rule-based · auto-refreshes
          </span>
        </div>
        {anomalyLoading ? (
          <div className="space-y-2">{[...Array(3)].map((_, i) => <div key={i} className="h-8 rounded bg-ran-surface animate-pulse" />)}</div>
        ) : anomalyCells.length === 0 ? (
          <div className="flex items-center justify-center py-8 gap-2 text-ran-success">
            <CheckCircle className="w-5 h-5" />
            <span className="text-sm">{totalScored > 0 ? `All ${totalScored} cells within normal thresholds` : "No cell data — start Live KPI Simulator"}</span>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-ran-border text-ran-muted text-left">
                  <th className="py-2 pr-4">Cell</th><th className="py-2 pr-4">Vendor</th>
                  <th className="py-2 pr-4 w-36">Score</th><th className="py-2 pr-4">SINR</th>
                  <th className="py-2 pr-4">PRB%</th><th className="py-2 pr-4">BLER%</th>
                  <th className="py-2">Triggered Reasons</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-ran-border/50">
                {anomalyCells.map((c: any) => {
                  const pct = Math.round(c.anomaly_score * 100);
                  const barColor  = pct >= 50 ? "bg-ran-danger" : "bg-ran-warning";
                  const textColor = pct >= 50 ? "text-ran-danger" : "text-ran-warning";
                  return (
                    <tr key={`${c.cell_id}-${c.vendor}`} className="hover:bg-ran-surface/40 transition-colors">
                      <td className="py-2.5 pr-4 font-mono font-medium text-ran-text">{c.cell_id}</td>
                      <td className="py-2.5 pr-4 capitalize text-ran-muted">{c.vendor}</td>
                      <td className="py-2.5 pr-4">
                        <div className="flex items-center gap-2">
                          <div className="w-24 h-2 rounded-full bg-ran-surface overflow-hidden">
                            <div className={`h-full rounded-full ${barColor}`} style={{ width: `${pct}%` }} />
                          </div>
                          <span className={`font-mono font-bold tabular-nums ${textColor}`}>{pct}%</span>
                        </div>
                      </td>
                      <td className={`py-2.5 pr-4 font-mono tabular-nums ${c.key_kpis?.sinr_db < 0 ? "text-ran-danger" : c.key_kpis?.sinr_db < 5 ? "text-ran-warning" : "text-ran-text"}`}>
                        {c.key_kpis?.sinr_db?.toFixed(1) ?? "—"}
                      </td>
                      <td className={`py-2.5 pr-4 font-mono tabular-nums ${c.key_kpis?.prb_utilization_pct > 85 ? "text-ran-danger" : c.key_kpis?.prb_utilization_pct > 70 ? "text-ran-warning" : "text-ran-text"}`}>
                        {c.key_kpis?.prb_utilization_pct?.toFixed(1) ?? "—"}
                      </td>
                      <td className={`py-2.5 pr-4 font-mono tabular-nums ${c.key_kpis?.bler_pct > 10 ? "text-ran-danger" : "text-ran-text"}`}>
                        {c.key_kpis?.bler_pct?.toFixed(1) ?? "—"}
                      </td>
                      <td className="py-2.5 text-ran-muted max-w-xs">
                        {(c.reasons || []).map((r: string, i: number) => <div key={i} className="truncate">{r}</div>)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Filters */}
      <div className="flex items-center gap-3 flex-wrap">
        <Filter className="w-4 h-4 text-ran-muted" />
        <div className="flex gap-1.5">
          {(["all", "critical", "major", "minor"] as const).map((s) => (
            <button key={s} onClick={() => { setSeverityFilter(s); setPage(1); }}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium capitalize transition-colors ${severityFilter === s ? "bg-ran-accent text-white" : "bg-ran-card border border-ran-border text-ran-muted hover:text-ran-text"}`}>
              {s}
            </button>
          ))}
        </div>
        <div className="w-px h-4 bg-ran-border" />
        <div className="flex gap-1.5">
          {["all", "ericsson", "nokia", "huawei"].map((v) => (
            <button key={v} onClick={() => { setVendorFilter(v); setPage(1); }}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium capitalize transition-colors ${vendorFilter === v ? "bg-ran-accent text-white" : "bg-ran-card border border-ran-border text-ran-muted hover:text-ran-text"}`}>
              {v}
            </button>
          ))}
        </div>
      </div>

      {/* Alert list */}
      {isLoading ? (
        <div className="space-y-3">{[...Array(5)].map((_, i) => <div key={i} className="h-16 rounded-xl bg-ran-card border border-ran-border animate-pulse" />)}</div>
      ) : alerts.length === 0 ? (
        <div className="flex flex-col items-center justify-center py-20 text-ran-muted">
          <CheckCircle className="w-12 h-12 mb-4 text-ran-success opacity-50" />
          <p className="text-sm">No {showAcked ? "acknowledged" : "active"} alerts</p>
        </div>
      ) : (
        <div className="space-y-2">
          {alerts.map((alert) => (
            <AlertRow
              key={alert.alert_id}
              alert={alert}
              onAck={(id) => ackMutation.mutate(id)}
              pendingAck={pendingAcks.has(alert.alert_id)}
            />
          ))}
        </div>
      )}

      <Pagination page={page} totalPages={totalPages} total={totalAlerts} onPageChange={setPage} />
    </div>
  );
}

// ── RulesSubTab ───────────────────────────────────────────────────────────────

function RulesSubTab() {
  const [edits, setEdits] = useState<Record<string, number>>(loadRuleEdits);
  const [saved, setSaved] = useState(false);

  const { data: kpisRaw } = useQuery({ queryKey: ["kpi-list"], queryFn: () => listKpis() });
  const { data: rulesRaw } = useQuery({ queryKey: ["correlation-rules"], queryFn: listCorrelationRules });

  const kpis: any[] = Array.isArray(kpisRaw) ? kpisRaw : [];
  const rules: any[] = Array.isArray(rulesRaw) ? rulesRaw : [];

  function editKey(kpi: string, type: "warning" | "critical") { return `${kpi}__${type}`; }
  function getVal(kpi: string, type: "warning" | "critical", fallback: number): number {
    const k = editKey(kpi, type);
    return k in edits ? edits[k] : fallback;
  }

  function handleChange(kpi: string, type: "warning" | "critical", val: string) {
    const n = parseFloat(val);
    if (!isNaN(n)) setEdits((e) => ({ ...e, [editKey(kpi, type)]: n }));
  }

  function handleSave() {
    saveRuleEdits(edits);
    setSaved(true);
    setTimeout(() => setSaved(false), 2000);
  }

  function handleReset() {
    setEdits({});
    localStorage.removeItem(RULE_EDITS_KEY);
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-sm font-semibold text-ran-text">KPI Threshold Editor</h2>
          <p className="text-xs text-ran-muted mt-0.5">
            Edits are saved locally. Apply changes to <code className="text-ran-accent">data/schemas/kpi_mappings.json</code> for permanent effect.
          </p>
        </div>
        <div className="flex gap-2">
          <button onClick={handleReset}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-ran-border text-xs text-ran-muted hover:text-ran-text transition-colors">
            <RotateCcw className="w-3.5 h-3.5" />Reset
          </button>
          <button onClick={handleSave}
            className={clsx("flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors",
              saved ? "bg-ran-success/15 border border-ran-success/30 text-ran-success" : "bg-ran-accent text-white hover:bg-ran-accent/90")}>
            <Save className="w-3.5 h-3.5" />{saved ? "Saved!" : "Save locally"}
          </button>
        </div>
      </div>

      {/* KPI thresholds table */}
      <div className="bg-ran-card border border-ran-border rounded-xl overflow-hidden">
        <div className="px-4 py-3 border-b border-ran-border">
          <h3 className="text-xs font-semibold text-ran-muted uppercase tracking-wider">KPI Thresholds</h3>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-ran-border text-ran-muted text-left">
                <th className="px-4 py-2.5">KPI</th>
                <th className="px-4 py-2.5">Category</th>
                <th className="px-4 py-2.5">Unit</th>
                <th className="px-4 py-2.5">Direction</th>
                <th className="px-4 py-2.5 text-ran-warning">Warning</th>
                <th className="px-4 py-2.5 text-ran-danger">Critical</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-ran-border/50">
              {kpis.map((kpi: any) => (
                <tr key={kpi.kpi_name} className="hover:bg-ran-surface/30 transition-colors">
                  <td className="px-4 py-2.5 font-medium text-ran-text">{kpi.display_name || kpi.kpi_name}</td>
                  <td className="px-4 py-2.5 text-ran-muted capitalize">{kpi.category || "—"}</td>
                  <td className="px-4 py-2.5 text-ran-muted font-mono">{kpi.unit || "—"}</td>
                  <td className="px-4 py-2.5">
                    <span className={clsx("text-[10px] px-1.5 py-0.5 rounded",
                      kpi.direction === "higher_is_better"
                        ? "bg-ran-success/10 text-ran-success"
                        : "bg-ran-warning/10 text-ran-warning"
                    )}>
                      {kpi.direction === "higher_is_better" ? "↑ higher" : "↓ lower"}
                    </span>
                  </td>
                  <td className="px-4 py-2.5">
                    <input
                      type="number"
                      step="any"
                      value={getVal(kpi.kpi_name, "warning", kpi.threshold_warning ?? 0)}
                      onChange={(e) => handleChange(kpi.kpi_name, "warning", e.target.value)}
                      className="w-20 bg-ran-surface border border-ran-warning/30 rounded px-2 py-1 text-ran-warning font-mono text-xs focus:outline-none focus:border-ran-warning"
                    />
                  </td>
                  <td className="px-4 py-2.5">
                    <input
                      type="number"
                      step="any"
                      value={getVal(kpi.kpi_name, "critical", kpi.threshold_critical ?? 0)}
                      onChange={(e) => handleChange(kpi.kpi_name, "critical", e.target.value)}
                      className="w-20 bg-ran-surface border border-ran-danger/30 rounded px-2 py-1 text-ran-danger font-mono text-xs focus:outline-none focus:border-ran-danger"
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Correlation rules */}
      <div className="bg-ran-card border border-ran-border rounded-xl overflow-hidden">
        <div className="px-4 py-3 border-b border-ran-border">
          <h3 className="text-xs font-semibold text-ran-muted uppercase tracking-wider">Correlation Rules</h3>
        </div>
        <div className="divide-y divide-ran-border/50">
          {rules.map((rule: any) => (
            <div key={rule.id} className="px-4 py-4">
              <div className="flex items-center gap-2 mb-2">
                <span className={clsx("text-[10px] font-semibold uppercase px-2 py-0.5 rounded",
                  rule.severity === "critical" ? "bg-ran-danger/15 text-ran-danger" : "bg-ran-warning/15 text-ran-warning"
                )}>{rule.severity}</span>
                <span className="text-sm font-medium text-ran-text">{rule.name}</span>
                <span className="text-[10px] font-mono text-ran-muted ml-auto">{rule.id}</span>
              </div>
              <p className="text-xs text-ran-muted mb-3">{rule.diagnosis}</p>
              <div className="flex flex-wrap gap-2">
                {Object.entries(rule.conditions || {}).map(([kpi, cond]: [string, any]) => (
                  <span key={kpi} className="text-[11px] font-mono px-2.5 py-1 rounded-lg bg-ran-surface border border-ran-border text-ran-text">
                    {kpi} {cond.operator}{" "}
                    <input
                      type="number"
                      step="any"
                      defaultValue={cond.value}
                      onChange={(e) => handleChange(`rule_${rule.id}_${kpi}`, "warning", e.target.value)}
                      className="w-14 bg-transparent border-none outline-none text-ran-accent font-mono text-[11px] inline"
                    />
                  </span>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

// ── WebhooksSubTab ────────────────────────────────────────────────────────────

function WebhooksSubTab() {
  const [configs, setConfigs]   = useState<WebhookConfig[]>(loadWebhooks);
  const [form,    setForm]      = useState<Partial<WebhookConfig>>({ type: "slack", severity: "critical", enabled: true });
  const [testState, setTestState] = useState<Record<string, "idle" | "sending" | "ok" | "err">>({});

  function saveAll(next: WebhookConfig[]) { setConfigs(next); saveWebhooks(next); }

  function handleAdd() {
    if (!form.name?.trim() || !form.url?.trim()) return;
    const entry: WebhookConfig = { id: newId(), name: form.name, url: form.url, type: form.type || "generic", severity: form.severity || "critical", enabled: true };
    saveAll([...configs, entry]);
    setForm({ type: "slack", severity: "critical", enabled: true });
  }

  function handleDelete(id: string) { saveAll(configs.filter((c) => c.id !== id)); }
  function handleToggle(id: string) { saveAll(configs.map((c) => c.id === id ? { ...c, enabled: !c.enabled } : c)); }

  async function handleTest(cfg: WebhookConfig) {
    setTestState((s) => ({ ...s, [cfg.id]: "sending" }));
    const samplePayload = buildPayload(cfg, {
      alert_id: "TEST_001", severity: cfg.severity === "all" ? "major" : cfg.severity,
      rule_name: "Test Alert", cell_id: "CELL_TEST", vendor: "ericsson",
      diagnosis: "This is a test notification from AI-RAN Dashboard", triggered_at: new Date().toISOString(),
    });
    try {
      const result = await sendWebhook(cfg.url, samplePayload) as any;
      setTestState((s) => ({ ...s, [cfg.id]: result.ok ? "ok" : "err" }));
    } catch {
      setTestState((s) => ({ ...s, [cfg.id]: "err" }));
    }
    setTimeout(() => setTestState((s) => ({ ...s, [cfg.id]: "idle" })), 3000);
  }

  function buildPayload(cfg: WebhookConfig, alert: any) {
    if (cfg.type === "slack") {
      return {
        text: `*[${alert.severity?.toUpperCase()}] ${alert.rule_name}*\nCell: ${alert.cell_id} (${alert.vendor})\n${alert.diagnosis}`,
        attachments: [{ color: alert.severity === "critical" ? "danger" : "warning", footer: "AI-RAN Dashboard" }],
      };
    }
    if (cfg.type === "teams") {
      return {
        "@type": "MessageCard",
        "@context": "http://schema.org/extensions",
        themeColor: alert.severity === "critical" ? "FF0000" : "FFA500",
        summary: `[${alert.severity?.toUpperCase()}] ${alert.rule_name}`,
        sections: [{ activityTitle: alert.rule_name, activitySubtitle: `Cell: ${alert.cell_id}`, text: alert.diagnosis }],
      };
    }
    return { source: "ai-ran-dashboard", ...alert };
  }

  return (
    <div className="space-y-6">
      {/* Info banner */}
      <div className="flex items-start gap-3 bg-ran-accent/5 border border-ran-accent/20 rounded-xl px-4 py-3">
        <Webhook className="w-4 h-4 text-ran-accent mt-0.5 flex-shrink-0" />
        <p className="text-xs text-ran-muted">
          Webhooks fire when a new alert arrives via WebSocket matching the severity filter.
          Slack and Teams incoming webhook URLs are supported. The backend proxies the request to avoid CORS issues.
        </p>
      </div>

      {/* Add form */}
      <div className="bg-ran-card border border-ran-border rounded-xl p-4 space-y-3">
        <h3 className="text-xs font-semibold text-ran-muted uppercase tracking-wider">Add Webhook</h3>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <input placeholder="Name (e.g. Slack #alerts)" value={form.name || ""} onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
            className="col-span-2 bg-ran-surface border border-ran-border rounded-lg px-3 py-2 text-xs text-ran-text placeholder-ran-muted focus:outline-none focus:border-ran-accent/50" />
          <select value={form.type} onChange={(e) => setForm((f) => ({ ...f, type: e.target.value as any }))}
            className="bg-ran-surface border border-ran-border rounded-lg px-3 py-2 text-xs text-ran-text focus:outline-none focus:border-ran-accent/50">
            <option value="slack">Slack</option>
            <option value="teams">MS Teams</option>
            <option value="generic">Generic HTTP</option>
          </select>
          <select value={form.severity} onChange={(e) => setForm((f) => ({ ...f, severity: e.target.value as any }))}
            className="bg-ran-surface border border-ran-border rounded-lg px-3 py-2 text-xs text-ran-text focus:outline-none focus:border-ran-accent/50">
            <option value="critical">Critical only</option>
            <option value="major">Major+</option>
            <option value="all">All severities</option>
          </select>
          <input placeholder="Webhook URL (https://...)" value={form.url || ""} onChange={(e) => setForm((f) => ({ ...f, url: e.target.value }))}
            className="col-span-3 bg-ran-surface border border-ran-border rounded-lg px-3 py-2 text-xs text-ran-text placeholder-ran-muted focus:outline-none focus:border-ran-accent/50" />
          <button onClick={handleAdd} disabled={!form.name?.trim() || !form.url?.trim()}
            className="flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-ran-accent text-white text-xs font-medium hover:bg-ran-accent/90 transition-colors disabled:opacity-40 disabled:cursor-not-allowed">
            <Plus className="w-3.5 h-3.5" />Add
          </button>
        </div>
      </div>

      {/* Config list */}
      {configs.length === 0 ? (
        <div className="text-center py-12 text-ran-muted text-sm">No webhooks configured yet.</div>
      ) : (
        <div className="space-y-3">
          {configs.map((cfg) => {
            const state = testState[cfg.id] || "idle";
            return (
              <div key={cfg.id} className={clsx("bg-ran-card border rounded-xl px-4 py-3 flex items-center gap-3 transition-all",
                cfg.enabled ? "border-ran-border" : "border-ran-border/40 opacity-60")}>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-sm font-medium text-ran-text">{cfg.name}</span>
                    <span className="text-[10px] px-1.5 py-0.5 rounded bg-ran-surface border border-ran-border text-ran-muted uppercase">{cfg.type}</span>
                    <span className={clsx("text-[10px] px-1.5 py-0.5 rounded border",
                      cfg.severity === "critical" ? "bg-ran-danger/10 border-ran-danger/20 text-ran-danger" : cfg.severity === "major" ? "bg-ran-warning/10 border-ran-warning/20 text-ran-warning" : "bg-ran-accent/10 border-ran-accent/20 text-ran-accent"
                    )}>{cfg.severity}</span>
                  </div>
                  <p className="text-[11px] text-ran-muted mt-0.5 font-mono truncate">{cfg.url}</p>
                </div>
                <div className="flex items-center gap-2 flex-shrink-0">
                  <button onClick={() => handleTest(cfg)} disabled={state === "sending"}
                    className={clsx("flex items-center gap-1 px-2.5 py-1.5 rounded-lg border text-xs transition-colors",
                      state === "ok"      ? "text-ran-success border-ran-success/30 bg-ran-success/10" :
                      state === "err"     ? "text-ran-danger border-ran-danger/30 bg-ran-danger/10" :
                      state === "sending" ? "text-ran-muted border-ran-border animate-pulse" :
                      "text-ran-muted border-ran-border hover:text-ran-accent hover:border-ran-accent/30")}>
                    <TestTube2 className="w-3 h-3" />
                    {state === "ok" ? "Sent!" : state === "err" ? "Failed" : state === "sending" ? "Sending…" : "Test"}
                  </button>
                  <button onClick={() => handleToggle(cfg.id)}
                    className="px-2.5 py-1.5 rounded-lg border border-ran-border text-xs text-ran-muted hover:text-ran-text transition-colors">
                    {cfg.enabled ? "Pause" : "Enable"}
                  </button>
                  <button onClick={() => handleDelete(cfg.id)}
                    className="p-1.5 rounded-lg text-ran-muted hover:text-ran-danger hover:bg-ran-danger/10 transition-colors">
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

// ── CorrelationSubTab ─────────────────────────────────────────────────────────

function CorrelationSubTab() {
  const { data: historyRaw, isLoading } = useQuery({
    queryKey: ["alert-history-corr"],
    queryFn: () => getAlertHistory({ hours: 48, page_size: 500 }),
    staleTime: 60_000,
  });

  const { matrix, rules: ruleIds } = useMemo(() => {
    const items: any[] = (historyRaw as any)?.items ?? [];
    if (items.length === 0) return { matrix: {}, rules: [] };

    // Bucket alerts into 10-minute windows
    const buckets: Record<string, Set<string>> = {};
    for (const alert of items) {
      const ts = new Date(alert.triggered_at).getTime();
      const bucket = Math.floor(ts / (10 * 60 * 1000)).toString();
      if (!buckets[bucket]) buckets[bucket] = new Set();
      buckets[bucket].add(alert.rule_id || alert.rule_name || "unknown");
    }

    // Collect all rule ids
    const allRules = new Set<string>();
    for (const rules of Object.values(buckets)) rules.forEach((r) => allRules.add(r));
    const ruleIds = [...allRules];

    // Build co-occurrence counts
    const matrix: Record<string, Record<string, number>> = {};
    for (const r of ruleIds) {
      matrix[r] = {};
      for (const r2 of ruleIds) matrix[r][r2] = 0;
    }
    for (const rules of Object.values(buckets)) {
      const arr = [...rules];
      for (let i = 0; i < arr.length; i++) {
        for (let j = 0; j < arr.length; j++) {
          matrix[arr[i]][arr[j]]++;
        }
      }
    }

    return { matrix, rules: ruleIds };
  }, [historyRaw]);

  const maxCount = useMemo(() => {
    let m = 1;
    for (const r of ruleIds) for (const r2 of ruleIds) if (r !== r2) m = Math.max(m, matrix[r]?.[r2] ?? 0);
    return m;
  }, [matrix, ruleIds]);

  function cellColor(r: string, c: string, count: number) {
    if (r === c) return "bg-ran-surface";
    if (count === 0) return "bg-ran-card";
    const intensity = count / maxCount;
    if (intensity > 0.66) return "bg-ran-danger/60";
    if (intensity > 0.33) return "bg-ran-warning/50";
    return "bg-ran-accent/30";
  }

  if (isLoading) {
    return <div className="flex items-center justify-center py-20 text-ran-muted text-sm">Loading alert history…</div>;
  }

  if (ruleIds.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center py-20 text-ran-muted gap-3">
        <Network className="w-12 h-12 opacity-30" />
        <p className="text-sm">No alert history found. Alerts must fire before correlation can be computed.</p>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-sm font-semibold text-ran-text">Alert Co-occurrence Heatmap</h2>
        <p className="text-xs text-ran-muted mt-0.5">
          Counts how often each pair of alert rules fire within the same 10-minute window over the last 48h.
          High co-occurrence (red) indicates rules that trigger together — likely a shared root cause.
        </p>
      </div>

      {/* Legend */}
      <div className="flex items-center gap-4 text-[11px] text-ran-muted">
        <div className="flex items-center gap-1.5"><div className="w-4 h-4 rounded bg-ran-accent/30" />&lt;33% co-occurrence</div>
        <div className="flex items-center gap-1.5"><div className="w-4 h-4 rounded bg-ran-warning/50" />33–66%</div>
        <div className="flex items-center gap-1.5"><div className="w-4 h-4 rounded bg-ran-danger/60" />&gt;66%</div>
        <div className="flex items-center gap-1.5"><div className="w-4 h-4 rounded bg-ran-surface border border-ran-border" />Same rule (diagonal)</div>
      </div>

      {/* Heatmap */}
      <div className="bg-ran-card border border-ran-border rounded-xl overflow-auto p-4">
        <table className="text-[11px] border-separate border-spacing-1">
          <thead>
            <tr>
              <th className="w-28" />
              {ruleIds.map((r) => (
                <th key={r} className="w-20 text-ran-muted font-normal pb-1 text-center">
                  <span className="inline-block -rotate-45 origin-bottom-left truncate max-w-[72px] whitespace-nowrap">{r}</span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {ruleIds.map((row) => (
              <tr key={row}>
                <td className="pr-3 text-right text-ran-muted font-mono whitespace-nowrap">{row}</td>
                {ruleIds.map((col) => {
                  const count = matrix[row]?.[col] ?? 0;
                  return (
                    <td key={col} title={`${row} + ${col}: ${count} co-occurrences`}
                      className={clsx("w-14 h-10 rounded text-center font-bold tabular-nums transition-all cursor-default", cellColor(row, col, count),
                        row === col ? "text-ran-muted" : count > 0 ? "text-ran-text" : "text-ran-muted/30")}>
                      {row === col ? "—" : count || ""}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Top pairs */}
      {ruleIds.length > 1 && (() => {
        const pairs: { r1: string; r2: string; count: number }[] = [];
        for (let i = 0; i < ruleIds.length; i++) {
          for (let j = i + 1; j < ruleIds.length; j++) {
            const count = matrix[ruleIds[i]]?.[ruleIds[j]] ?? 0;
            if (count > 0) pairs.push({ r1: ruleIds[i], r2: ruleIds[j], count });
          }
        }
        pairs.sort((a, b) => b.count - a.count);
        const top = pairs.slice(0, 5);
        if (top.length === 0) return null;
        return (
          <div className="bg-ran-card border border-ran-border rounded-xl p-4">
            <h3 className="text-xs font-semibold text-ran-muted uppercase tracking-wider mb-3">Top Co-occurring Pairs</h3>
            <div className="space-y-2">
              {top.map(({ r1, r2, count }, i) => {
                const pct = Math.round((count / maxCount) * 100);
                return (
                  <div key={i} className="flex items-center gap-3">
                    <span className="text-xs text-ran-muted w-5 text-right">{i + 1}.</span>
                    <span className="text-xs font-mono text-ran-text flex-1">
                      <span className="text-ran-accent">{r1}</span> + <span className="text-ran-accent">{r2}</span>
                    </span>
                    <div className="w-24 h-2 rounded-full bg-ran-surface overflow-hidden">
                      <div className="h-full rounded-full bg-ran-danger" style={{ width: `${pct}%` }} />
                    </div>
                    <span className="text-xs text-ran-text font-mono tabular-nums w-12 text-right">{count}x</span>
                  </div>
                );
              })}
            </div>
          </div>
        );
      })()}
    </div>
  );
}

// ── WebSocket alert → webhook dispatcher ─────────────────────────────────────

function useWebhookDispatch(webhooks: WebhookConfig[]) {
  const webhooksRef = useRef(webhooks);
  useEffect(() => { webhooksRef.current = webhooks; }, [webhooks]);

  return useCallback(async (evt: WsAlertEvent) => {
    const severity = (evt as any).severity as string | undefined;
    const active = webhooksRef.current.filter((w) => {
      if (!w.enabled) return false;
      if (w.severity === "all") return true;
      if (w.severity === "major") return severity === "critical" || severity === "major";
      return severity === "critical";
    });
    for (const cfg of active) {
      const payload =
        cfg.type === "slack"
          ? { text: `*[${severity?.toUpperCase()}] ${(evt as any).rule_name || "Alert"}*\nCell: ${(evt as any).cell_id || "—"}\n${(evt as any).diagnosis || ""}` }
          : cfg.type === "teams"
          ? { "@type": "MessageCard", themeColor: severity === "critical" ? "FF0000" : "FFA500", summary: `[${severity?.toUpperCase()}] Alert`, sections: [{ text: (evt as any).diagnosis || "" }] }
          : { source: "ai-ran", ...evt };
      try { await sendWebhook(cfg.url, payload); } catch { /* ignore */ }
    }
  }, []);
}

// ── Main Component ────────────────────────────────────────────────────────────

const SUB_TABS: { id: SubTab; label: string; icon: React.FC<any> }[] = [
  { id: "alerts",      label: "Alerts",      icon: Bell },
  { id: "rules",       label: "Rules Editor", icon: SlidersHorizontal },
  { id: "webhooks",    label: "Webhooks",     icon: Webhook },
  { id: "correlation", label: "Correlation",  icon: Network },
];

export default function AlertsPage() {
  const [tab,      setTab]      = useState<SubTab>("alerts");
  const [webhooks, setWebhooks] = useState<WebhookConfig[]>(loadWebhooks);

  // Keep webhooks in sync with localStorage changes from child
  useEffect(() => {
    const onStorage = () => setWebhooks(loadWebhooks());
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, []);

  const dispatchWebhooks = useWebhookDispatch(webhooks);

  return (
    <div className="p-6 space-y-6 fade-in">
      {/* Page header */}
      <div>
        <h1 className="text-xl font-bold text-ran-text flex items-center gap-2">
          <Bell className="w-5 h-5 text-ran-accent" />
          Alerts &amp; Rules
        </h1>
      </div>

      {/* Sub-tab navigation */}
      <div className="flex gap-1 bg-ran-surface border border-ran-border rounded-xl p-1 w-fit">
        {SUB_TABS.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            onClick={() => setTab(id)}
            className={clsx(
              "flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-all",
              tab === id
                ? "bg-ran-card text-ran-text shadow-sm"
                : "text-ran-muted hover:text-ran-text"
            )}
          >
            <Icon className="w-3.5 h-3.5" />
            {label}
          </button>
        ))}
      </div>

      {/* Tab content */}
      {tab === "alerts"      && <AlertsSubTab webhooks={webhooks} onNewAlert={dispatchWebhooks} />}
      {tab === "rules"       && <RulesSubTab />}
      {tab === "webhooks"    && <WebhooksSubTab />}
      {tab === "correlation" && <CorrelationSubTab />}
    </div>
  );
}
