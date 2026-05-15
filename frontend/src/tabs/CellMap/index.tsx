import React, { useState, useMemo, useCallback } from "react";
import { useQuery, useMutation } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import {
  Map, RefreshCw, Brain, Bell, TrendingDown, X, Zap,
  ChevronRight, AlertTriangle, CheckCircle, Loader2,
  SlidersHorizontal, BotMessageSquare, Radio,
} from "lucide-react";
import clsx from "clsx";
import {
  listCells, getAllAnomalyScores, getKpiSnapshot,
  getActiveAlerts, triggerRCA,
} from "../../api/client";

// ── Layout constants ──────────────────────────────────────────────────────────
const W = 820;
const H = 480;

// ── Vendor colours ────────────────────────────────────────────────────────────
const VENDOR_COLORS: Record<string, string> = {
  ericsson: "#38bdf8",
  nokia:    "#34d399",
  huawei:   "#fbbf24",
};

// ── Region quadrant anchors (so cells cluster by region) ──────────────────────
const REGION_ANCHORS: Record<string, { cx: number; cy: number }> = {
  north:  { cx: W * 0.50, cy: H * 0.18 },
  south:  { cx: W * 0.50, cy: H * 0.82 },
  east:   { cx: W * 0.82, cy: H * 0.50 },
  west:   { cx: W * 0.18, cy: H * 0.50 },
  center: { cx: W * 0.50, cy: H * 0.50 },
};

// ── KPI display metadata ──────────────────────────────────────────────────────
const KPI_META: { key: string; label: string; unit: string; warn: number; crit: number; dir: "hi" | "lo" }[] = [
  { key: "sinr_db",                label: "SINR",        unit: "dB",   warn: 5,    crit: 0,   dir: "hi" },
  { key: "rsrp_dbm",               label: "RSRP",        unit: "dBm",  warn: -100, crit: -110,dir: "hi" },
  { key: "prb_utilization_pct",    label: "PRB",         unit: "%",    warn: 70,   crit: 85,  dir: "lo" },
  { key: "cssr_pct",               label: "CSSR",        unit: "%",    warn: 98,   crit: 95,  dir: "hi" },
  { key: "drop_call_rate_pct",     label: "Drop Rate",   unit: "%",    warn: 0.5,  crit: 1.0, dir: "lo" },
  { key: "user_throughput_dl_mbps",label: "DL Thput",    unit: "Mbps", warn: 10,   crit: 5,   dir: "hi" },
  { key: "bler_pct",               label: "BLER",        unit: "%",    warn: 5,    crit: 10,  dir: "lo" },
  { key: "handover_failure_rate",  label: "HO Fail",     unit: "%",    warn: 3,    crit: 8,   dir: "lo" },
  { key: "volte_mos_score",        label: "VoLTE MOS",   unit: "",     warn: 3.5,  crit: 2.5, dir: "hi" },
  { key: "active_users",           label: "Active Users",unit: "",     warn: 80,   crit: 100, dir: "lo" },
];

function kpiStatus(meta: typeof KPI_META[0], val: number): "ok" | "warn" | "crit" {
  if (meta.dir === "hi") {
    if (val <= meta.crit) return "crit";
    if (val <= meta.warn) return "warn";
  } else {
    if (val >= meta.crit) return "crit";
    if (val >= meta.warn) return "warn";
  }
  return "ok";
}

// ── Color-by modes ────────────────────────────────────────────────────────────
type ColorMode = "health" | "sinr" | "prb" | "cssr" | "drop_rate";

const COLOR_MODES: { id: ColorMode; label: string }[] = [
  { id: "health",    label: "Health" },
  { id: "sinr",      label: "SINR" },
  { id: "prb",       label: "PRB" },
  { id: "cssr",      label: "CSSR" },
  { id: "drop_rate", label: "Drop Rate" },
];

function hashPos(id: string, anchor: { cx: number; cy: number }): { x: number; y: number } {
  let h1 = 5381, h2 = 52711;
  for (let i = 0; i < id.length; i++) {
    const c = id.charCodeAt(i);
    h1 = ((h1 << 5) + h1) ^ c;
    h2 = ((h2 << 5) + h2) ^ (c * 31);
  }
  const spread = 100;
  return {
    x: Math.max(24, Math.min(W - 24, anchor.cx + ((h1 % spread) - spread / 2) * 1.6)),
    y: Math.max(24, Math.min(H - 24, anchor.cy + ((h2 % spread) - spread / 2) * 1.6)),
  };
}

// ── Cell node ─────────────────────────────────────────────────────────────────
interface CellNode {
  cell_id:   string;
  vendor:    string;
  region:    string;
  cluster:   string;
  x:         number;
  y:         number;
  score:     number;
  isAnomaly: boolean;
  reasons:   string[];
}

function nodeColorByHealth(n: CellNode) {
  if (!n.isAnomaly) return "#10b981";
  return n.score > 0.6 ? "#ef4444" : "#f59e0b";
}

// ── Side panel — live cell details ────────────────────────────────────────────
function CellDetailPanel({
  node,
  onClose,
}: {
  node: CellNode;
  onClose: () => void;
}) {
  const navigate = useNavigate();
  const [rcaResult, setRcaResult] = useState<any>(null);
  const [rcaState, setRcaState]   = useState<"idle"|"loading"|"done"|"error">("idle");
  const [rcaErr,   setRcaErr]     = useState("");

  const { data: snapshot, isLoading: snapLoading } = useQuery({
    queryKey: ["cell-snapshot", node.cell_id, node.vendor],
    queryFn: () => getKpiSnapshot(node.cell_id, node.vendor),
    staleTime: 30_000,
  });
  const snap = (snapshot as any)?.kpis ?? (snapshot as any) ?? {};

  const { data: alertsData } = useQuery({
    queryKey: ["cell-alerts", node.cell_id],
    queryFn: () => getActiveAlerts({ cell_id: node.cell_id, page_size: 5 } as any),
    staleTime: 30_000,
  });
  const cellAlerts: any[] = (alertsData as any)?.items ?? [];

  async function runRca() {
    setRcaState("loading"); setRcaErr("");
    try {
      const res = await triggerRCA(node.cell_id, node.vendor, undefined,
        Object.keys(snap).length > 0 ? snap : undefined);
      setRcaResult(res);
      setRcaState("done");
    } catch (e: any) {
      setRcaErr(e?.response?.data?.detail || e?.message || "Analysis failed");
      setRcaState("error");
    }
  }

  function openCopilot() {
    const kpiStr = Object.entries(snap).slice(0, 5)
      .map(([k, v]) => `${k}=${typeof v === "number" ? (v as number).toFixed(1) : v}`)
      .join(", ");
    const prompt = `Analyse cell ${node.cell_id} (${node.vendor}, region ${node.region}). ` +
      `Anomaly score: ${Math.round(node.score * 100)}%. ` +
      (kpiStr ? `Current KPIs: ${kpiStr}. ` : "") +
      `What is the root cause and what actions should I take?`;
    sessionStorage.setItem("copilot_prefill", prompt);
    navigate("/copilot");
  }

  const healthColor = nodeColorByHealth(node);
  const alertsBySeverity = {
    critical: cellAlerts.filter(a => a.severity === "critical").length,
    major:    cellAlerts.filter(a => a.severity === "major").length,
  };

  return (
    <div className="flex flex-col h-full">
      {/* Panel header */}
      <div className="flex items-center justify-between px-5 py-4 border-b border-ran-border flex-shrink-0">
        <div className="flex items-center gap-3">
          <div className="w-3 h-3 rounded-full flex-shrink-0" style={{ background: healthColor }} />
          <div>
            <p className="text-sm font-bold font-mono text-ran-text">{node.cell_id}</p>
            <div className="flex items-center gap-2 mt-0.5">
              <span className="text-[10px] capitalize" style={{ color: VENDOR_COLORS[node.vendor] }}>
                {node.vendor}
              </span>
              <span className="text-[10px] text-ran-muted">·</span>
              <span className="text-[10px] text-ran-muted capitalize">{node.region}</span>
              <span className="text-[10px] text-ran-muted">·</span>
              <span className="text-[10px] text-ran-muted">{node.cluster}</span>
            </div>
          </div>
        </div>
        <button onClick={onClose} className="text-ran-muted hover:text-ran-text transition-colors">
          <X className="w-4 h-4" />
        </button>
      </div>

      <div className="flex-1 overflow-y-auto px-5 py-4 space-y-5">

        {/* Anomaly score + active alerts */}
        <div className="grid grid-cols-3 gap-3">
          <div className={clsx("rounded-xl p-3 text-center border",
            node.isAnomaly ? "bg-ran-danger/10 border-ran-danger/30" : "bg-ran-success/10 border-ran-success/30")}>
            <p className="text-[10px] text-ran-muted uppercase tracking-wider">ML Score</p>
            <p className={clsx("text-lg font-bold mt-0.5", node.isAnomaly ? "text-ran-danger" : "text-ran-success")}>
              {Math.round(node.score * 100)}%
            </p>
            <p className="text-[10px] text-ran-muted">{node.isAnomaly ? "Anomalous" : "Healthy"}</p>
          </div>
          <div className={clsx("rounded-xl p-3 text-center border",
            alertsBySeverity.critical > 0 ? "bg-ran-danger/10 border-ran-danger/30" : "bg-ran-surface border-ran-border")}>
            <p className="text-[10px] text-ran-muted uppercase tracking-wider">Critical</p>
            <p className={clsx("text-lg font-bold mt-0.5", alertsBySeverity.critical > 0 ? "text-ran-danger" : "text-ran-muted")}>
              {alertsBySeverity.critical}
            </p>
            <p className="text-[10px] text-ran-muted">alerts</p>
          </div>
          <div className={clsx("rounded-xl p-3 text-center border",
            alertsBySeverity.major > 0 ? "bg-amber-500/10 border-amber-500/30" : "bg-ran-surface border-ran-border")}>
            <p className="text-[10px] text-ran-muted uppercase tracking-wider">Major</p>
            <p className={clsx("text-lg font-bold mt-0.5", alertsBySeverity.major > 0 ? "text-amber-400" : "text-ran-muted")}>
              {alertsBySeverity.major}
            </p>
            <p className="text-[10px] text-ran-muted">alerts</p>
          </div>
        </div>

        {/* Anomaly reasons */}
        {node.reasons.length > 0 && (
          <div className="bg-ran-danger/5 border border-ran-danger/20 rounded-xl px-4 py-3">
            <p className="text-[10px] uppercase tracking-wider text-ran-danger mb-2 font-semibold">
              Anomaly Signals
            </p>
            <ul className="space-y-1">
              {node.reasons.map((r, i) => (
                <li key={i} className="text-xs text-ran-muted flex gap-1.5">
                  <span className="text-ran-danger flex-shrink-0 mt-0.5">›</span>{r}
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Live KPI snapshot */}
        <div>
          <p className="text-[10px] uppercase tracking-wider text-ran-muted mb-2">Live KPI Snapshot</p>
          {snapLoading ? (
            <div className="flex items-center gap-2 text-xs text-ran-muted py-3">
              <Loader2 className="w-3.5 h-3.5 animate-spin" /> Loading KPIs…
            </div>
          ) : Object.keys(snap).length === 0 ? (
            <p className="text-xs text-ran-muted">No snapshot data yet — start the live agent.</p>
          ) : (
            <div className="space-y-1.5">
              {KPI_META.filter(m => snap[m.key] != null).map(meta => {
                const val = snap[meta.key] as number;
                const st  = kpiStatus(meta, val);
                const barW = meta.dir === "hi"
                  ? Math.min(100, Math.max(0, (val - meta.crit) / (meta.warn - meta.crit + 20) * 100))
                  : Math.min(100, Math.max(0, (1 - val / (meta.crit + 10)) * 100));
                return (
                  <div key={meta.key} className="flex items-center gap-3">
                    <span className="text-[10px] text-ran-muted w-20 flex-shrink-0">{meta.label}</span>
                    <div className="flex-1 h-1.5 rounded-full bg-ran-border overflow-hidden">
                      <div
                        className={clsx("h-full rounded-full transition-all duration-500",
                          st === "crit" ? "bg-ran-danger" :
                          st === "warn" ? "bg-amber-400" : "bg-ran-success")}
                        style={{ width: `${barW}%` }}
                      />
                    </div>
                    <span className={clsx("text-[10px] font-mono font-bold w-20 text-right flex-shrink-0",
                      st === "crit" ? "text-ran-danger" :
                      st === "warn" ? "text-amber-400" : "text-ran-success")}>
                      {val.toFixed(1)}{meta.unit}
                    </span>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Active alerts */}
        {cellAlerts.length > 0 && (
          <div>
            <p className="text-[10px] uppercase tracking-wider text-ran-muted mb-2">
              Active Alerts ({cellAlerts.length})
            </p>
            <div className="space-y-1.5">
              {cellAlerts.map((a: any) => (
                <div key={a.alert_id}
                  className={clsx("flex items-start gap-2 px-3 py-2 rounded-lg text-xs border",
                    a.severity === "critical"
                      ? "bg-ran-danger/10 border-ran-danger/20 text-ran-danger"
                      : "bg-amber-500/10 border-amber-500/20 text-amber-400")}>
                  <AlertTriangle className="w-3 h-3 flex-shrink-0 mt-0.5" />
                  <div className="min-w-0">
                    <p className="font-medium">{a.rule_name}</p>
                    <p className="text-[10px] opacity-70 mt-0.5 truncate">{a.diagnosis}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* RCA section */}
        <div className="border-t border-ran-border pt-4 space-y-3">
          {rcaState === "idle" && (
            <div className="flex flex-col gap-2">
              <button onClick={runRca}
                className="w-full flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl
                           bg-ran-accent/15 border border-ran-accent/30 text-ran-accent text-xs font-medium
                           hover:bg-ran-accent/25 transition-colors">
                <Brain className="w-3.5 h-3.5" /> Run AI Root-Cause Analysis
              </button>
              <button onClick={openCopilot}
                className="w-full flex items-center justify-center gap-2 px-4 py-2 rounded-xl
                           border border-ran-border text-ran-muted text-xs hover:text-ran-accent
                           hover:border-ran-accent/30 transition-colors">
                <BotMessageSquare className="w-3.5 h-3.5" /> Ask AI Copilot about this cell
              </button>
            </div>
          )}

          {rcaState === "loading" && (
            <div className="flex items-center gap-3 px-4 py-3 rounded-xl bg-ran-surface border border-ran-border">
              <Loader2 className="w-4 h-4 animate-spin text-ran-accent flex-shrink-0" />
              <div>
                <p className="text-xs font-medium text-ran-text">Analysing {node.cell_id}…</p>
                <p className="text-[10px] text-ran-muted mt-0.5">Correlation · ML · LLM</p>
              </div>
            </div>
          )}

          {rcaState === "error" && (
            <div className="flex items-center justify-between px-3 py-2 rounded-xl bg-ran-danger/10 border border-ran-danger/20">
              <p className="text-xs text-ran-danger">{rcaErr}</p>
              <button onClick={() => setRcaState("idle")} className="text-[10px] text-ran-muted hover:text-ran-text ml-2">Retry</button>
            </div>
          )}

          {rcaState === "done" && rcaResult && (
            <div className="rounded-xl border border-ran-accent/25 bg-ran-accent/5 overflow-hidden">
              <div className="flex items-center justify-between px-4 py-2.5 bg-ran-accent/10 border-b border-ran-accent/20">
                <div className="flex items-center gap-2">
                  <Brain className="w-3.5 h-3.5 text-ran-accent" />
                  <span className="text-xs font-semibold text-ran-accent">RCA Result</span>
                </div>
                <div className="flex items-center gap-2">
                  <span className={clsx("text-[10px] font-bold",
                    (rcaResult.overall_confidence ?? 0) >= 0.7 ? "text-ran-danger" :
                    (rcaResult.overall_confidence ?? 0) >= 0.4 ? "text-amber-400" : "text-ran-success")}>
                    {Math.round((rcaResult.overall_confidence ?? 0) * 100)}% confidence
                  </span>
                  <button onClick={() => setRcaState("idle")} className="text-ran-muted hover:text-ran-text">
                    <X className="w-3 h-3" />
                  </button>
                </div>
              </div>
              <div className="px-4 py-3 space-y-2.5">
                {rcaResult.root_cause_kpi && (
                  <div className="flex items-center gap-2">
                    <TrendingDown className="w-3.5 h-3.5 text-ran-danger flex-shrink-0" />
                    <span className="text-[10px] text-ran-muted">Root cause:</span>
                    <code className="text-xs font-mono font-bold text-ran-danger">{rcaResult.root_cause_kpi}</code>
                  </div>
                )}
                {((rcaResult.causal_chain ?? rcaResult.cause_chain) ?? []).length > 0 && (
                  <div className="flex flex-wrap items-center gap-1">
                    {(rcaResult.causal_chain ?? rcaResult.cause_chain).map((s: string, i: number, arr: string[]) => (
                      <React.Fragment key={i}>
                        <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-ran-surface border border-ran-border text-ran-text">{s}</span>
                        {i < arr.length - 1 && <span className="text-[10px] text-ran-muted">→</span>}
                      </React.Fragment>
                    ))}
                  </div>
                )}
                {((rcaResult.recommendations ?? []) as string[]).slice(0, 3).map((r, i) => (
                  <div key={i} className="flex gap-2 text-xs text-ran-text">
                    <span className="text-ran-accent font-bold flex-shrink-0">{i + 1}.</span>{r}
                  </div>
                ))}
                <button onClick={openCopilot}
                  className="flex items-center gap-1.5 text-[11px] text-ran-accent hover:underline pt-1">
                  <BotMessageSquare className="w-3 h-3" />
                  Deep-dive in AI Copilot →
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

// ── Main CellMap ──────────────────────────────────────────────────────────────
export default function CellMap() {
  const [vendorFilter, setVendorFilter] = useState("all");
  const [colorMode, setColorMode]       = useState<ColorMode>("health");
  const [selected, setSelected]         = useState<CellNode | null>(null);

  const { data: cellsData, isLoading: cellsLoading, refetch } = useQuery({
    queryKey: ["cells-map"],
    queryFn: () => listCells({ page_size: 200 }),
    refetchInterval: 120_000,
  });
  const { data: anomalyData } = useQuery({
    queryKey: ["anomaly-map"],
    queryFn: () => getAllAnomalyScores({ page_size: 200 }),
    refetchInterval: 60_000,
  });

  const rawCells: any[]    = (cellsData as any)?.items ?? [];
  const anomalyCells: any[] = (anomalyData as any)?.cells ?? [];

  const scoreMap = useMemo(() => {
    const m: Record<string, any> = {};
    for (const c of anomalyCells) {
      m[`${c.cell_id}|${c.vendor}`] = c;
    }
    return m;
  }, [anomalyCells]);

  const nodes: CellNode[] = useMemo(() => {
    return rawCells
      .filter(c => vendorFilter === "all" || c.vendor === vendorFilter)
      .map(c => {
        const region = (c.region || "center").toLowerCase();
        const anchor = REGION_ANCHORS[region] ?? REGION_ANCHORS.center;
        const { x, y } = hashPos(c.cell_id + c.vendor, anchor);
        const info = scoreMap[`${c.cell_id}|${c.vendor}`] ?? { anomaly_score: 0, is_anomaly: false, reasons: [] };
        return {
          cell_id:   c.cell_id,
          vendor:    c.vendor,
          region,
          cluster:   c.cluster || "",
          x, y,
          score:     info.anomaly_score ?? 0,
          isAnomaly: info.is_anomaly ?? false,
          reasons:   info.reasons ?? [],
        };
      });
  }, [rawCells, vendorFilter, scoreMap]);

  const healthy   = nodes.filter(n => !n.isAnomaly).length;
  const anomalous = nodes.filter(n => n.isAnomaly).length;
  const critical  = nodes.filter(n => n.isAnomaly && n.score > 0.6).length;

  function getNodeColor(n: CellNode) {
    if (colorMode === "health") return nodeColorByHealth(n);
    return VENDOR_COLORS[n.vendor] ?? "#94a3b8";
  }

  const handleNodeClick = useCallback((node: CellNode) => {
    setSelected(s => (s?.cell_id === node.cell_id && s?.vendor === node.vendor) ? null : node);
  }, []);

  return (
    <div className="p-6 space-y-4 fade-in">
      {/* Header */}
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div>
          <h1 className="text-xl font-bold text-ran-text flex items-center gap-2">
            <Map className="w-5 h-5 text-ran-accent" />
            Cell Network Map
          </h1>
          <p className="text-ran-muted text-sm mt-0.5">
            {nodes.length} cells ·{" "}
            <span className="text-ran-success">{healthy} healthy</span> ·{" "}
            <span className="text-amber-400">{anomalous - critical} warning</span> ·{" "}
            <span className="text-ran-danger">{critical} critical</span>
          </p>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          {/* Color-by */}
          <div className="flex items-center gap-1.5 bg-ran-surface border border-ran-border rounded-lg px-2 py-1">
            <SlidersHorizontal className="w-3 h-3 text-ran-muted" />
            {COLOR_MODES.map(m => (
              <button key={m.id} onClick={() => setColorMode(m.id)}
                className={clsx("px-2 py-0.5 rounded text-[10px] font-medium transition-colors",
                  colorMode === m.id ? "bg-ran-accent text-white" : "text-ran-muted hover:text-ran-text")}>
                {m.label}
              </button>
            ))}
          </div>
          {/* Vendor filter */}
          <div className="flex gap-1">
            {["all", "ericsson", "nokia", "huawei"].map(v => (
              <button key={v} onClick={() => setVendorFilter(v)}
                className={clsx("px-2.5 py-1.5 rounded-lg text-xs font-medium capitalize transition-colors",
                  vendorFilter === v ? "bg-ran-accent text-white"
                    : "bg-ran-card border border-ran-border text-ran-muted hover:text-ran-text")}>
                {v}
              </button>
            ))}
          </div>
          <button onClick={() => refetch()}
            className="p-2 rounded-lg bg-ran-card border border-ran-border text-ran-muted hover:text-ran-accent transition-colors">
            <RefreshCw className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* Legend */}
      <div className="flex items-center gap-4 text-[11px] text-ran-muted flex-wrap">
        <div className="flex items-center gap-1.5"><div className="w-2.5 h-2.5 rounded-full bg-ran-success"/> Healthy</div>
        <div className="flex items-center gap-1.5"><div className="w-2.5 h-2.5 rounded-full bg-amber-400"/> Warning</div>
        <div className="flex items-center gap-1.5"><div className="w-2.5 h-2.5 rounded-full bg-ran-danger" style={{animation:"pulse 1.5s infinite"}}/> Critical (pulsing)</div>
        <div className="flex items-center gap-1 ml-2 pl-3 border-l border-ran-border">
          <Radio className="w-3 h-3 text-ran-muted mr-1"/>Ring = vendor colour
        </div>
        <span className="text-ran-muted">· Click any cell to inspect</span>
      </div>

      {/* Main area: map + side panel */}
      <div className="flex gap-4">
        {/* SVG Map */}
        <div className={clsx("bg-ran-card border border-ran-border rounded-xl overflow-hidden relative transition-all",
          selected ? "flex-1" : "w-full")}>
          {cellsLoading && (
            <div className="absolute inset-0 flex items-center justify-center bg-ran-card/80 z-10">
              <Loader2 className="w-6 h-6 text-ran-accent animate-spin" />
            </div>
          )}
          {!cellsLoading && nodes.length === 0 && (
            <div className="flex flex-col items-center justify-center py-24 gap-3 text-ran-muted">
              <Map className="w-8 h-8 opacity-30" />
              <p className="text-sm">No cells — start the KPI simulator in the Ingest tab</p>
            </div>
          )}
          {nodes.length > 0 && (
            <svg viewBox={`0 0 ${W} ${H}`} className="w-full" style={{ minHeight: 280 }}>
              <defs>
                <pattern id="mapgrid" width="40" height="40" patternUnits="userSpaceOnUse">
                  <path d="M 40 0 L 0 0 0 40" fill="none" stroke="rgba(30,45,69,0.4)" strokeWidth="0.5"/>
                </pattern>
              </defs>
              <rect width={W} height={H} fill="url(#mapgrid)"/>

              {/* Region labels */}
              {Object.entries(REGION_ANCHORS).map(([reg, { cx, cy }]) => (
                <text key={reg} x={cx} y={cy - 55} textAnchor="middle"
                  fontSize="10" fill="rgba(148,163,184,0.35)" fontFamily="monospace">
                  {reg.toUpperCase()}
                </text>
              ))}

              {/* Edges (same-vendor nearby cells) */}
              {nodes.map(a =>
                nodes.filter(b =>
                  b.vendor === a.vendor &&
                  b.cell_id > a.cell_id &&
                  Math.hypot(b.x - a.x, b.y - a.y) < 140
                ).map(b => (
                  <line key={`${a.cell_id}-${b.cell_id}`}
                    x1={a.x} y1={a.y} x2={b.x} y2={b.y}
                    stroke={VENDOR_COLORS[a.vendor] ?? "#94a3b8"}
                    strokeWidth="0.6" opacity="0.12"/>
                ))
              )}

              {/* Nodes */}
              {nodes.map(node => {
                const fill     = getNodeColor(node);
                const ring     = VENDOR_COLORS[node.vendor] ?? "#94a3b8";
                const isSel    = selected?.cell_id === node.cell_id && selected?.vendor === node.vendor;
                const r        = isSel ? 13 : 8 + node.score * 5; // size ~ anomaly severity

                return (
                  <g key={`${node.cell_id}|${node.vendor}`}
                    transform={`translate(${node.x},${node.y})`}
                    style={{ cursor: "pointer" }}
                    onClick={() => handleNodeClick(node)}>
                    {/* Selection glow */}
                    {isSel && <circle r={r + 6} fill={fill} opacity="0.15"/>}
                    {/* Vendor ring */}
                    <circle r={r + 4} fill="none" stroke={ring} strokeWidth={isSel ? 2 : 1.2} opacity="0.55"/>
                    {/* Health dot */}
                    <circle r={r} fill={fill} opacity={isSel ? 1 : 0.82}>
                      {node.isAnomaly && node.score > 0.6 && (
                        <animate attributeName="r" values={`${r - 2};${r + 2};${r - 2}`} dur="1.5s" repeatCount="indefinite"/>
                      )}
                    </circle>
                    {/* Cell label on hover / selected */}
                    {isSel && (
                      <text y={r + 13} textAnchor="middle" fontSize="8.5"
                        fill="#e2e8f0" fontFamily="monospace" fontWeight="600">
                        {node.cell_id}
                      </text>
                    )}
                  </g>
                );
              })}
            </svg>
          )}
        </div>

        {/* Side panel */}
        {selected && (
          <div className="w-80 flex-shrink-0 bg-ran-card border border-ran-border rounded-xl overflow-hidden flex flex-col fade-in"
            style={{ maxHeight: "calc(100vh - 220px)" }}>
            <CellDetailPanel node={selected} onClose={() => setSelected(null)} />
          </div>
        )}
      </div>

      {/* Bottom hint when nothing selected */}
      {!selected && nodes.length > 0 && (
        <p className="text-center text-[11px] text-ran-muted">
          Click any cell node to see live KPIs · anomaly signals · active alerts · AI root-cause analysis
        </p>
      )}
    </div>
  );
}
