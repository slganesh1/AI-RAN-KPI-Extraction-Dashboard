import React, { useState, useEffect, useCallback } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import {
  Search, ChevronRight, Loader2, AlertOctagon, Lightbulb,
  BarChart2, Brain, GitBranch, Cpu, Network, History,
  Layers, Trash2, Download, TrendingUp, CheckCircle,
} from "lucide-react";
import {
  BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer,
  Cell, LineChart, Line, CartesianGrid,
} from "recharts";
import { triggerRCA, correlateRCA, getKpiSnapshot, listCells, getAllAnomalyScores } from "../../api/client";
import type { RCAReport, Vendor, ConfidenceLevel } from "../../types";
import { useRCAHistory } from "../../hooks/useRCAHistory";
import { exportToJSON } from "../../utils/export";
import { format } from "date-fns";
import clsx from "clsx";

// ── Constants ──────────────────────────────────────────────────────────────────

const CONFIDENCE_STYLES: Record<ConfidenceLevel, string> = {
  HIGH:   "text-ran-success bg-ran-success/10 border-ran-success/30",
  MEDIUM: "text-ran-warning bg-ran-warning/10 border-ran-warning/30",
  LOW:    "text-ran-danger  bg-ran-danger/10  border-ran-danger/30",
};

const CATEGORY_COLORS: Record<string, string> = {
  CONGESTION:        "#f59e0b",
  COVERAGE:          "#ef4444",
  COVERAGE_ISSUE:    "#ef4444",
  INTERFERENCE:      "#8b5cf6",
  CONFIGURATION:     "#0ea5e9",
  HARDWARE:          "#6b7280",
  RADIO_INSTABILITY: "#f97316",
  VOLTE_DEGRADATION: "#10b981",
  UNKNOWN:           "#6b7280",
};

const KPI_LABELS: Record<string, string> = {
  rsrp_dbm:              "RSRP",
  sinr_db:               "SINR",
  rsrq_db:               "RSRQ",
  cqi_avg:               "CQI",
  prb_utilization_pct:   "PRB Util",
  dl_throughput_mbps:    "DL Tput",
  ul_throughput_mbps:    "UL Tput",
  bler_pct:              "BLER",
  harq_retx_pct:         "HARQ ReTx",
  rrc_setup_success_pct: "RRC Setup",
  handover_success_pct:  "HO Success",
  drop_call_rate_pct:    "Drop Rate",
  volte_mos:             "VoLTE MOS",
  packet_loss_pct:       "Pkt Loss",
  latency_ms:            "Latency",
};

const LLM_OPTIONS = [
  { value: "claude",  label: "Claude" },
  { value: "openai",  label: "GPT-4o" },
  { value: "gemini",  label: "Gemini" },
  { value: "local",   label: "Local LLM" },
];

type TabMode = "analyze" | "batch" | "history";

// ── Causal Graph ───────────────────────────────────────────────────────────────

function Arrow() {
  return (
    <div className="flex items-center mx-1">
      <svg width="36" height="20" viewBox="0 0 36 20">
        <line x1="0" y1="10" x2="28" y2="10" stroke="#334155" strokeWidth="1.5" />
        <polygon points="28,6 36,10 28,14" fill="#334155" />
      </svg>
    </div>
  );
}

function CausalNode({ kpi, value, isRoot, isDegraded }: {
  kpi: string; value?: number; isRoot: boolean; isDegraded: boolean;
}) {
  const label = KPI_LABELS[kpi] ?? kpi.replace(/_/g, " ");
  const borderColor = isRoot ? "#ef4444" : isDegraded ? "#f59e0b" : "#10b981";
  const textColor   = isRoot ? "#ef4444" : isDegraded ? "#f59e0b" : "#10b981";
  return (
    <div
      className="flex flex-col items-center justify-center rounded-lg border-2 px-3 py-2 bg-ran-bg text-center min-w-[88px] max-w-[100px]"
      style={{ borderColor, boxShadow: `0 0 8px ${borderColor}20` }}
    >
      <p className="text-[9px] uppercase tracking-wider font-bold" style={{ color: textColor }}>
        {isRoot ? "Root" : isDegraded ? "Affected" : "Normal"}
      </p>
      <p className="text-xs font-semibold text-ran-text mt-0.5 leading-tight">{label}</p>
      {value !== undefined && (
        <p className="text-[11px] font-mono mt-0.5" style={{ color: textColor }}>{value.toFixed(1)}</p>
      )}
    </div>
  );
}

function CausalGraph({ chain, degraded, rootKpi, snapshot, category, confidence }: {
  chain: string[]; degraded: string[]; rootKpi?: string;
  snapshot: Record<string, number>; category: string; confidence: number;
}) {
  const catColor = CATEGORY_COLORS[category] ?? "#6b7280";
  if (!chain.length) return (
    <div className="flex items-center justify-center py-8 text-ran-muted text-xs">No causal chain identified</div>
  );
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3 flex-wrap">
        <span className="text-xs px-2.5 py-1 rounded-full border font-medium flex items-center gap-1.5"
          style={{ color: catColor, borderColor: `${catColor}40`, background: `${catColor}15` }}>
          <Network className="w-3 h-3" /> {category.replace(/_/g, " ")}
        </span>
        <span className="text-xs px-2.5 py-1 rounded-full border border-ran-border text-ran-muted flex items-center gap-1.5">
          <Cpu className="w-3 h-3" /> Graph confidence: {(confidence * 100).toFixed(0)}%
        </span>
        {rootKpi && (
          <span className="text-xs px-2.5 py-1 rounded-full border border-ran-danger/30 bg-ran-danger/10 text-ran-danger">
            Root: {KPI_LABELS[rootKpi] ?? rootKpi}
          </span>
        )}
      </div>
      <div className="overflow-x-auto">
        <div className="flex items-center py-2 min-w-max">
          {chain.map((kpi, idx) => (
            <React.Fragment key={kpi}>
              <CausalNode kpi={kpi} value={snapshot[kpi]} isRoot={idx === 0 || kpi === rootKpi} isDegraded={degraded.includes(kpi)} />
              {idx < chain.length - 1 && <Arrow />}
            </React.Fragment>
          ))}
        </div>
      </div>
    </div>
  );
}

// ── ML Score Badge ─────────────────────────────────────────────────────────────

function MLScoreBadge({ score }: { score: number | undefined }) {
  if (score == null) return null;
  const pct   = Math.round(score * 100);
  const color = pct >= 70 ? "#ef4444" : pct >= 40 ? "#f59e0b" : "#10b981";
  return (
    <div className="flex items-center gap-2">
      <span className="text-xs text-ran-muted flex items-center gap-1">
        <Cpu className="w-3 h-3" /> ML Anomaly Score
      </span>
      <div className="flex items-center gap-1.5">
        <div className="w-24 h-1.5 rounded-full bg-ran-border overflow-hidden">
          <div className="h-full rounded-full transition-all" style={{ width: `${pct}%`, background: color }} />
        </div>
        <span className="text-xs font-mono" style={{ color }}>{pct}%</span>
      </div>
    </div>
  );
}

// ── Confidence Trend Chart ─────────────────────────────────────────────────────

function ConfidenceTrend({ entries }: { entries: { ts: string; overall_confidence: number; severity: string | null }[] }) {
  if (entries.length < 2) return (
    <p className="text-xs text-ran-muted text-center py-4">Run RCA at least twice on this cell to see the trend</p>
  );

  const data = [...entries].reverse().map((e, i) => ({
    label: format(new Date(e.ts), "HH:mm"),
    confidence: Math.round(e.overall_confidence * 100),
    index: i,
  }));

  return (
    <ResponsiveContainer width="100%" height={120}>
      <LineChart data={data} margin={{ top: 5, right: 10, left: -20, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="rgba(30,45,69,0.5)" />
        <XAxis dataKey="label" tick={{ fontSize: 9, fill: "#6b7280" }} />
        <YAxis domain={[0, 100]} tick={{ fontSize: 9, fill: "#6b7280" }} unit="%" />
        <Tooltip
          formatter={(v: any) => [`${v}%`, "Confidence"]}
          contentStyle={{ background: "rgb(26 34 53)", border: "1px solid rgb(30 45 69)", borderRadius: 8, fontSize: 11 }}
          labelStyle={{ color: "#6b7280" }}
        />
        <Line type="monotone" dataKey="confidence" stroke="#0ea5e9" strokeWidth={2} dot={{ fill: "#0ea5e9", r: 3 }} />
      </LineChart>
    </ResponsiveContainer>
  );
}

// ── Batch RCA Row ──────────────────────────────────────────────────────────────

interface BatchResult {
  cell_id:       string;
  vendor:        string;
  severity:      string | null;
  confidence:    number;
  category:      string;
  root_cause_kpi:string | null;
  alerts:        number;
  error?:        string;
}

function BatchResultRow({ r, onRunFull }: { r: BatchResult; onRunFull: (cell: string, vendor: string) => void }) {
  const catColor = CATEGORY_COLORS[r.category] ?? "#6b7280";
  const pct = Math.round(r.confidence * 100);
  return (
    <tr className="hover:bg-ran-surface/40 transition-colors">
      <td className="px-4 py-3 font-mono text-xs text-ran-text">{r.cell_id}</td>
      <td className="px-4 py-3 text-xs capitalize text-ran-muted">{r.vendor}</td>
      <td className="px-4 py-3">
        <span className={clsx("text-[10px] px-2 py-0.5 rounded font-medium capitalize",
          r.severity === "critical" ? "bg-ran-danger/10 text-ran-danger" :
          r.severity === "major"    ? "bg-ran-warning/10 text-ran-warning" :
                                      "bg-ran-surface text-ran-muted"
        )}>
          {r.severity ?? "—"}
        </span>
      </td>
      <td className="px-4 py-3">
        <div className="flex items-center gap-2">
          <div className="w-20 h-1.5 rounded-full bg-ran-border overflow-hidden">
            <div className="h-full rounded-full" style={{ width: `${pct}%`, background: pct > 60 ? "#ef4444" : pct > 30 ? "#f59e0b" : "#10b981" }} />
          </div>
          <span className="text-xs font-mono tabular-nums text-ran-muted">{pct}%</span>
        </div>
      </td>
      <td className="px-4 py-3">
        <span className="text-[10px] px-2 py-0.5 rounded" style={{ color: catColor, background: `${catColor}15` }}>
          {r.category.replace(/_/g, " ")}
        </span>
      </td>
      <td className="px-4 py-3 text-xs text-ran-muted">{r.alerts}</td>
      <td className="px-4 py-3">
        <button
          onClick={() => onRunFull(r.cell_id, r.vendor)}
          className="text-xs text-ran-accent hover:underline"
        >
          Full RCA →
        </button>
      </td>
    </tr>
  );
}

// ── Report Section ─────────────────────────────────────────────────────────────

function ReportSection({ report }: { report: RCAReport }) {
  const featureData = (report?.feature_importance ?? []).map((f) => ({
    name:      f.feature.replace(/_/g, " ").slice(0, 18),
    value:     f.contribution_pct,
    direction: f.direction,
  }));

  return (
    <div className="space-y-4 fade-in">
      {/* Summary bar */}
      <div className="bg-ran-card border border-ran-border rounded-xl p-5 space-y-3">
        <div className="flex flex-wrap items-start gap-3">
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2 mb-2 flex-wrap">
              <span className="text-xs font-mono text-ran-muted">{report.cell_id}</span>
              <span className="text-[10px] px-2 py-0.5 rounded border border-ran-border text-ran-muted uppercase">{report.vendor}</span>
              {report.confidence && (
                <span className={clsx("text-xs px-2 py-0.5 rounded border font-medium", CONFIDENCE_STYLES[report.confidence])}>
                  {report.confidence} confidence
                </span>
              )}
              {report.overall_severity && (
                <span className={clsx(
                  "text-xs px-2 py-0.5 rounded border font-medium",
                  report.overall_severity === "critical" ? "text-ran-danger border-ran-danger/30 bg-ran-danger/10" :
                  report.overall_severity === "major"    ? "text-ran-warning border-ran-warning/30 bg-ran-warning/10" :
                                                          "text-ran-muted border-ran-border"
                )}>
                  {report.overall_severity} severity
                </span>
              )}
            </div>
            <h2 className="text-base font-bold text-ran-text">
              {report.root_cause ?? `Root KPI: ${report.root_cause_kpi ?? "Unknown"}`}
            </h2>
            {report.impact_assessment && (
              <p className="text-sm text-ran-muted mt-1">{report.impact_assessment}</p>
            )}
          </div>
        </div>
        <MLScoreBadge score={report.ml_anomaly_score} />
      </div>

      {/* Causal Graph */}
      {((report.causal_chain ?? []).length > 0 || report.root_cause_kpi) && (
        <div className="bg-ran-card border border-ran-border rounded-xl p-5">
          <h3 className="text-sm font-semibold text-ran-text mb-4 flex items-center gap-2">
            <GitBranch className="w-4 h-4 text-ran-accent" /> Causal Graph
          </h3>
          <CausalGraph
            chain={(report.causal_chain ?? []).length > 0 ? (report.causal_chain ?? []) : (report.root_cause_kpi ? [report.root_cause_kpi] : [])}
            degraded={report.graph_degraded_kpis ?? []}
            rootKpi={report.root_cause_kpi}
            snapshot={report.kpi_snapshot ?? {}}
            category={report.root_cause_category}
            confidence={report.overall_confidence ?? 0}
          />
        </div>
      )}

      {/* Three-column */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        {/* Diagnosis steps */}
        <div className="bg-ran-card border border-ran-border rounded-xl p-5">
          <h3 className="text-sm font-semibold text-ran-text mb-4 flex items-center gap-2">
            <ChevronRight className="w-4 h-4 text-ran-accent" /> Diagnosis Steps
          </h3>
          <div className="space-y-2">
            {(report.cause_chain ?? []).map((step, i) => (
              <div key={i} className="flex gap-3">
                <div className="flex flex-col items-center">
                  <div className="w-5 h-5 rounded-full bg-ran-accent/20 border border-ran-accent/40 flex items-center justify-center text-[10px] text-ran-accent font-bold flex-shrink-0">{i + 1}</div>
                  {i < (report.cause_chain ?? []).length - 1 && <div className="w-px flex-1 bg-ran-border mt-1" />}
                </div>
                <p className="text-xs text-ran-text pb-3">{step}</p>
              </div>
            ))}
            {(report.cause_chain ?? []).length === 0 && (
              <p className="text-xs text-ran-muted">
                {(report.causal_chain ?? []).length > 0
                  ? `Causal path: ${(report.causal_chain ?? []).map((k) => KPI_LABELS[k] ?? k).join(" → ")}`
                  : "No narrative steps — LLM enrichment not requested."}
              </p>
            )}
          </div>
          {(report.evidence ?? []).length > 0 && (
            <div className="mt-4 pt-4 border-t border-ran-border">
              <p className="text-[10px] uppercase tracking-wider text-ran-muted mb-2">Evidence</p>
              <ul className="space-y-1">
                {(report.evidence ?? []).map((e, i) => (
                  <li key={i} className="text-xs text-ran-muted flex gap-2"><span className="text-ran-accent">·</span>{e}</li>
                ))}
              </ul>
            </div>
          )}
        </div>

        {/* Feature importance */}
        <div className="bg-ran-card border border-ran-border rounded-xl p-5">
          <h3 className="text-sm font-semibold text-ran-text mb-4 flex items-center gap-2">
            <BarChart2 className="w-4 h-4 text-ran-accent" /> KPI Contribution %
          </h3>
          {featureData.length > 0 ? (
            <ResponsiveContainer width="100%" height={200}>
              <BarChart data={featureData} layout="vertical">
                <XAxis type="number" tick={{ fontSize: 10, fill: "#6b7280" }} unit="%" />
                <YAxis type="category" dataKey="name" tick={{ fontSize: 9, fill: "#6b7280" }} width={110} />
                <Tooltip formatter={(v: any) => [`${Number(v).toFixed(1)}%`, "Contribution"]}
                  contentStyle={{ background: "rgb(26 34 53)", border: "1px solid rgb(30 45 69)", borderRadius: 8 }}
                  labelStyle={{ color: "#6b7280" }} />
                <Bar dataKey="value" radius={[0, 4, 4, 0]}>
                  {featureData.map((e, i) => <Cell key={i} fill={e.direction === "increases_risk" ? "#ef4444" : "#10b981"} />)}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <p className="text-xs text-ran-muted">Explanation unavailable (model not trained yet).</p>
          )}
        </div>

        {/* Recommendations */}
        <div className="bg-ran-card border border-ran-border rounded-xl p-5">
          <h3 className="text-sm font-semibold text-ran-text mb-4 flex items-center gap-2">
            <Lightbulb className="w-4 h-4 text-ran-warning" /> Recommendations
          </h3>
          <div className="space-y-3">
            {(report.recommendations ?? []).map((rec: any, i) => (
              <div key={i} className="border border-ran-border rounded-lg p-3 bg-ran-surface">
                <div className="flex items-center gap-2 mb-1.5">
                  <span className="text-[10px] font-bold text-ran-accent bg-ran-accent/10 px-1.5 py-0.5 rounded">P{rec.priority ?? i + 1}</span>
                  {rec.timeframe && <span className="text-[10px] text-ran-muted capitalize">{rec.timeframe}</span>}
                </div>
                <p className="text-xs text-ran-text">{rec.action ?? rec}</p>
                {rec.expected_impact && <p className="text-[11px] text-ran-success mt-1">↑ {rec.expected_impact}</p>}
                {rec.vendor_specific && (
                  <p className="text-[10px] font-mono text-ran-muted mt-1 bg-ran-bg rounded px-2 py-1">{rec.vendor_specific}</p>
                )}
              </div>
            ))}
            {(report.recommendations ?? []).length === 0 && (
              <p className="text-xs text-ran-muted">No recommendations — run RCA with LLM insights enabled.</p>
            )}
          </div>
        </div>
      </div>

      {/* Triggered correlation alerts */}
      {report.correlation_alerts?.length > 0 && (
        <div className="bg-ran-card border border-ran-border rounded-xl p-5">
          <h3 className="text-sm font-semibold text-ran-text mb-3">Triggered Correlation Rules</h3>
          <div className="flex flex-wrap gap-2">
            {report.correlation_alerts.map((a: any, i: number) => (
              <div key={i} className={clsx("text-xs px-3 py-1.5 rounded-lg border",
                a.severity === "critical" ? "border-ran-danger/40 bg-ran-danger/10 text-ran-danger" :
                a.severity === "major"    ? "border-ran-warning/40 bg-ran-warning/10 text-ran-warning" :
                                           "border-ran-border bg-ran-surface text-ran-muted"
              )}>
                {a.rule ?? a.rule_id} · <span className="capitalize">{a.severity}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

// ── Main Component ─────────────────────────────────────────────────────────────

export default function RCA() {
  const [searchParams] = useSearchParams();
  const [activeTab, setActiveTab] = useState<TabMode>("analyze");
  const [selectedCell, setSelectedCell] = useState(
    searchParams.get("cell_id") && searchParams.get("vendor")
      ? `${searchParams.get("cell_id")}|${searchParams.get("vendor")}` : ""
  );
  const [cellId, setCellId] = useState(searchParams.get("cell_id") ?? "");
  const [vendor, setVendor] = useState<Vendor>((searchParams.get("vendor") as Vendor) ?? "ericsson");
  const [llm,    setLlm]    = useState<string>(() => localStorage.getItem("ran-rca-llm") ?? "claude");
  const [report, setReport] = useState<RCAReport | null>(null);

  // Batch state
  const [batchRunning,  setBatchRunning]  = useState(false);
  const [batchProgress, setBatchProgress] = useState(0);
  const [batchTotal,    setBatchTotal]    = useState(0);
  const [batchResults,  setBatchResults]  = useState<BatchResult[]>([]);

  const { history, addEntry, clearHistory, entriesForCell } = useRCAHistory();

  useEffect(() => {
    const cid = searchParams.get("cell_id");
    const v   = searchParams.get("vendor");
    if (cid) setCellId(cid);
    if (v)   setVendor(v as Vendor);
    if (cid && v) setSelectedCell(`${cid}|${v}`);
  }, [searchParams]);

  const { data: cellsData } = useQuery({
    queryKey: ["cells"],
    queryFn:  () => listCells({ page_size: 200 }),
  });
  const cells = (cellsData as any)?.items ?? (Array.isArray(cellsData) ? cellsData : []);

  const { data: anomalyData } = useQuery({
    queryKey: ["anomaly-batch"],
    queryFn:  () => getAllAnomalyScores({ page_size: 20 }),
    enabled:  activeTab === "batch",
  });

  function selectCell(combined: string) {
    setSelectedCell(combined);
    const [cid, v] = combined.split("|");
    if (cid) setCellId(cid);
    if (v)   setVendor(v as Vendor);
  }

  function changeLlm(val: string) {
    setLlm(val);
    localStorage.setItem("ran-rca-llm", val);
  }

  // ── Single RCA ───────────────────────────────────────────────────────────────

  const rcaMutation = useMutation({
    mutationFn: () => triggerRCA(cellId, vendor, llm),
    onSuccess: (data) => {
      setReport(data);
      addEntry({
        cell_id:            data.cell_id ?? cellId,
        vendor:             data.vendor  ?? vendor,
        llm,
        root_cause:         data.root_cause ?? data.root_cause_kpi ?? "Unknown",
        severity:           data.overall_severity ?? null,
        confidence:         data.confidence ?? null,
        overall_confidence: data.overall_confidence ?? 0,
        category:           data.root_cause_category ?? "UNKNOWN",
        report:             data,
      });
    },
  });

  // ── Batch RCA ────────────────────────────────────────────────────────────────

  const runBatchRCA = useCallback(async () => {
    const allCells: any[] = (anomalyData as any)?.cells ?? [];
    const targets = allCells.length > 0
      ? allCells.slice(0, 10)
      : cells.slice(0, 10);

    if (!targets.length) return;
    setBatchRunning(true);
    setBatchResults([]);
    setBatchProgress(0);
    setBatchTotal(targets.length);

    const results: BatchResult[] = [];

    for (let i = 0; i < targets.length; i++) {
      const c = targets[i];
      try {
        const snap = await getKpiSnapshot(c.cell_id, c.vendor);
        if (snap) {
          const res = await correlateRCA(c.cell_id, c.vendor, snap);
          results.push({
            cell_id:        c.cell_id,
            vendor:         c.vendor,
            severity:       res.overall_severity ?? null,
            confidence:     res.overall_confidence ?? 0,
            category:       res.root_cause_category ?? "UNKNOWN",
            root_cause_kpi: res.root_cause_kpi ?? null,
            alerts:         res.alerts_triggered ?? 0,
          });
        } else {
          results.push({ cell_id: c.cell_id, vendor: c.vendor, severity: null, confidence: 0, category: "UNKNOWN", root_cause_kpi: null, alerts: 0 });
        }
      } catch {
        results.push({ cell_id: c.cell_id, vendor: c.vendor, severity: null, confidence: 0, category: "UNKNOWN", root_cause_kpi: null, alerts: 0, error: "Failed" });
      }
      setBatchProgress(i + 1);
      // small delay to avoid hammering the backend
      await new Promise((r) => setTimeout(r, 200));
    }

    // Sort: critical first, then by confidence desc
    const severityRank: Record<string, number> = { critical: 3, major: 2, minor: 1 };
    results.sort((a, b) => {
      const sr = (severityRank[b.severity ?? ""] ?? 0) - (severityRank[a.severity ?? ""] ?? 0);
      return sr !== 0 ? sr : b.confidence - a.confidence;
    });

    setBatchResults(results);
    setBatchRunning(false);
  }, [anomalyData, cells]);

  function runFullFromBatch(cid: string, v: string) {
    setActiveTab("analyze");
    setCellId(cid);
    setVendor(v as Vendor);
    setSelectedCell(`${cid}|${v}`);
  }

  // ── History cell trend ───────────────────────────────────────────────────────

  const [historyCell, setHistoryCell] = useState<string>("");
  const cellHistory = historyCell
    ? history.filter((e) => `${e.cell_id}|${e.vendor}` === historyCell)
    : [];

  // ── Render ────────────────────────────────────────────────────────────────────

  return (
    <div className="p-6 space-y-6 fade-in">

      {/* Header */}
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div>
          <h1 className="text-xl font-bold text-ran-text flex items-center gap-2">
            <Search className="w-5 h-5 text-ran-accent" />
            Root Cause Analysis
          </h1>
          <p className="text-ran-muted text-sm mt-0.5">
            AI-powered multi-layer fault diagnosis — Rule + ML + Causal Graph
          </p>
        </div>
        {/* Tab switcher */}
        <div className="flex rounded-lg border border-ran-border overflow-hidden">
          {([
            { id: "analyze", label: "Analyze",   icon: Brain  },
            { id: "batch",   label: "Batch RCA",  icon: Layers },
            { id: "history", label: "History",    icon: History },
          ] as const).map(({ id, label, icon: Icon }) => (
            <button key={id} onClick={() => setActiveTab(id)}
              className={clsx("flex items-center gap-1.5 px-4 py-2 text-xs font-medium transition-colors",
                activeTab === id ? "bg-ran-accent text-white" : "bg-ran-surface text-ran-muted hover:text-ran-text"
              )}>
              <Icon className="w-3.5 h-3.5" />{label}
            </button>
          ))}
        </div>
      </div>

      {/* ═══════════════════ ANALYZE TAB ═══════════════════ */}
      {activeTab === "analyze" && (
        <>
          {/* Query form */}
          <div className="bg-ran-card border border-ran-border rounded-xl p-5">
            <h3 className="text-sm font-semibold text-ran-text mb-4">Analyze Cell</h3>
            <div className="flex flex-wrap gap-3">
              <select value={selectedCell} onChange={(e) => selectCell(e.target.value)}
                className="flex-1 min-w-48 bg-ran-surface border border-ran-border rounded-lg px-3 py-2.5 text-sm text-ran-text focus:outline-none focus:border-ran-accent">
                <option value="">Select cell…</option>
                {cells.map((c: any) => (
                  <option key={`${c.cell_id}|${c.vendor}`} value={`${c.cell_id}|${c.vendor}`}>
                    {c.cell_id} ({c.vendor})
                  </option>
                ))}
              </select>

              <input type="text" placeholder="or type Cell ID" value={cellId}
                onChange={(e) => setCellId(e.target.value)}
                className="w-40 bg-ran-surface border border-ran-border rounded-lg px-3 py-2.5 text-sm text-ran-text placeholder-ran-muted focus:outline-none focus:border-ran-accent" />

              <select value={vendor} onChange={(e) => setVendor(e.target.value as Vendor)}
                className="bg-ran-surface border border-ran-border rounded-lg px-3 py-2.5 text-sm text-ran-text focus:outline-none focus:border-ran-accent">
                <option value="ericsson">Ericsson</option>
                <option value="nokia">Nokia</option>
                <option value="huawei">Huawei</option>
              </select>

              {/* LLM selector */}
              <div className="flex rounded-lg border border-ran-border overflow-hidden">
                {LLM_OPTIONS.map((opt) => (
                  <button key={opt.value} onClick={() => changeLlm(opt.value)}
                    className={clsx("px-3 py-2 text-xs font-medium transition-colors",
                      llm === opt.value ? "bg-ran-accent text-white" : "bg-ran-surface text-ran-muted hover:text-ran-text"
                    )}>
                    {opt.label}
                  </button>
                ))}
              </div>

              <div className="flex flex-col items-end gap-1">
                <button onClick={() => rcaMutation.mutate()} disabled={!cellId || rcaMutation.isPending}
                  className="px-5 py-2.5 bg-ran-accent hover:bg-sky-400 disabled:opacity-50 text-white text-sm font-medium rounded-lg transition-colors flex items-center gap-2">
                  {rcaMutation.isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : <Brain className="w-4 h-4" />}
                  {rcaMutation.isPending ? "Analyzing…" : "Run RCA"}
                </button>
                {rcaMutation.isPending && <span className="text-[10px] text-ran-muted">LLM pipeline ~45–60s</span>}
              </div>
            </div>
          </div>

          {/* Error */}
          {rcaMutation.isError && (
            <div className="flex items-center gap-2 text-ran-danger text-sm bg-ran-danger/10 border border-ran-danger/20 rounded-xl px-4 py-3">
              <AlertOctagon className="w-4 h-4 flex-shrink-0" />
              {(rcaMutation.error as any)?.response?.data?.error?.message ?? "RCA failed. Check cell ID and try again."}
            </div>
          )}

          {/* Report */}
          {report && <ReportSection report={report} />}

          {/* Idle */}
          {!report && !rcaMutation.isPending && (
            <div className="flex flex-col items-center justify-center py-20 text-ran-muted">
              <Brain className="w-12 h-12 mb-4 opacity-20" />
              <p className="text-sm">Select a cell and run RCA to see the analysis</p>
              <p className="text-xs mt-1 opacity-60">Pipeline: Correlation → ML → Causal graph → LLM diagnosis</p>
            </div>
          )}
        </>
      )}

      {/* ═══════════════════ BATCH RCA TAB ═══════════════════ */}
      {activeTab === "batch" && (
        <div className="space-y-4">
          <div className="bg-ran-card border border-ran-border rounded-xl p-5">
            <div className="flex items-center justify-between mb-3">
              <div>
                <h3 className="text-sm font-semibold text-ran-text">Batch RCA — Fast Path (No LLM)</h3>
                <p className="text-xs text-ran-muted mt-0.5">
                  Runs rule+ML correlation on up to 10 high-risk cells and ranks by severity
                </p>
              </div>
              <button onClick={runBatchRCA} disabled={batchRunning}
                className="flex items-center gap-2 px-4 py-2.5 bg-ran-accent hover:bg-sky-400 disabled:opacity-50 text-white text-sm font-medium rounded-lg transition-colors">
                {batchRunning ? <Loader2 className="w-4 h-4 animate-spin" /> : <Layers className="w-4 h-4" />}
                {batchRunning ? `Analyzing ${batchProgress}/${batchTotal}…` : "Run Batch RCA"}
              </button>
            </div>

            {/* Progress bar */}
            {batchRunning && (
              <div className="mb-4">
                <div className="w-full h-1.5 rounded-full bg-ran-border overflow-hidden">
                  <div className="h-full rounded-full bg-ran-accent transition-all"
                    style={{ width: `${batchTotal ? (batchProgress / batchTotal) * 100 : 0}%` }} />
                </div>
                <p className="text-[10px] text-ran-muted mt-1">
                  Fetching snapshot + running fast correlation per cell…
                </p>
              </div>
            )}
          </div>

          {batchResults.length > 0 && (
            <div className="bg-ran-card border border-ran-border rounded-xl overflow-hidden">
              <div className="px-5 py-3 border-b border-ran-border flex items-center justify-between">
                <h3 className="text-sm font-semibold text-ran-text flex items-center gap-2">
                  <TrendingUp className="w-4 h-4 text-ran-warning" />
                  Ranked Results ({batchResults.length} cells)
                </h3>
                <button onClick={() => exportToJSON(batchResults, `batch_rca_${new Date().toISOString().slice(0,10)}.json`)}
                  className="flex items-center gap-1.5 text-xs text-ran-muted hover:text-ran-text transition-colors">
                  <Download className="w-3.5 h-3.5" /> Export
                </button>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="border-b border-ran-border text-ran-muted text-left">
                      {["Cell ID", "Vendor", "Severity", "Confidence", "Category", "Alerts", "Action"].map((h) => (
                        <th key={h} className="px-4 py-3 font-medium uppercase tracking-wider">{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-ran-border">
                    {batchResults.map((r) => (
                      <BatchResultRow key={`${r.cell_id}|${r.vendor}`} r={r} onRunFull={runFullFromBatch} />
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {!batchRunning && batchResults.length === 0 && (
            <div className="flex flex-col items-center justify-center py-20 text-ran-muted">
              <Layers className="w-12 h-12 mb-4 opacity-20" />
              <p className="text-sm">Click "Run Batch RCA" to analyze all high-risk cells at once</p>
            </div>
          )}
        </div>
      )}

      {/* ═══════════════════ HISTORY TAB ═══════════════════ */}
      {activeTab === "history" && (
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-ran-text flex items-center gap-2">
              <History className="w-4 h-4 text-ran-accent" />
              RCA Audit Trail ({history.length} runs)
            </h3>
            <div className="flex items-center gap-2">
              {/* Cell filter for trend */}
              <select value={historyCell} onChange={(e) => setHistoryCell(e.target.value)}
                className="bg-ran-surface border border-ran-border rounded-lg px-3 py-1.5 text-xs text-ran-text focus:outline-none focus:border-ran-accent">
                <option value="">— All cells —</option>
                {[...new Set(history.map((e) => `${e.cell_id}|${e.vendor}`))].map((key) => (
                  <option key={key} value={key}>{key.replace("|", " · ")}</option>
                ))}
              </select>
              {history.length > 0 && (
                <button onClick={clearHistory}
                  className="flex items-center gap-1.5 text-xs text-ran-muted hover:text-ran-danger transition-colors px-2 py-1.5">
                  <Trash2 className="w-3.5 h-3.5" /> Clear
                </button>
              )}
              {history.length > 0 && (
                <button onClick={() => exportToJSON(history, `rca_history_${new Date().toISOString().slice(0,10)}.json`)}
                  className="flex items-center gap-1.5 text-xs text-ran-muted hover:text-ran-text transition-colors px-2 py-1.5">
                  <Download className="w-3.5 h-3.5" /> Export
                </button>
              )}
            </div>
          </div>

          {/* Confidence trend chart */}
          {historyCell && cellHistory.length >= 2 && (
            <div className="bg-ran-card border border-ran-border rounded-xl p-5">
              <h4 className="text-xs font-semibold text-ran-text mb-3 flex items-center gap-2">
                <TrendingUp className="w-3.5 h-3.5 text-ran-accent" />
                Confidence Trend — {historyCell.replace("|", " · ")}
              </h4>
              <ConfidenceTrend entries={cellHistory} />
            </div>
          )}

          {/* History list */}
          {history.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-20 text-ran-muted">
              <History className="w-12 h-12 mb-4 opacity-20" />
              <p className="text-sm">No RCA runs yet — run your first analysis</p>
            </div>
          ) : (
            <div className="bg-ran-card border border-ran-border rounded-xl overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="border-b border-ran-border text-ran-muted text-left">
                      {["Time", "Cell", "Vendor", "LLM", "Severity", "Confidence", "Root Cause", "Action"].map((h) => (
                        <th key={h} className="px-4 py-3 font-medium uppercase tracking-wider">{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-ran-border">
                    {(historyCell ? cellHistory : history).map((e) => (
                      <tr key={e.id} className="hover:bg-ran-surface/40 transition-colors">
                        <td className="px-4 py-3 text-ran-muted whitespace-nowrap">
                          {format(new Date(e.ts), "dd MMM HH:mm")}
                        </td>
                        <td className="px-4 py-3 font-mono text-ran-text">{e.cell_id}</td>
                        <td className="px-4 py-3 capitalize text-ran-muted">{e.vendor}</td>
                        <td className="px-4 py-3 capitalize text-ran-muted">{e.llm}</td>
                        <td className="px-4 py-3">
                          <span className={clsx("text-[10px] px-2 py-0.5 rounded font-medium capitalize",
                            e.severity === "critical" ? "bg-ran-danger/10 text-ran-danger" :
                            e.severity === "major"    ? "bg-ran-warning/10 text-ran-warning" :
                                                        "bg-ran-surface text-ran-muted"
                          )}>
                            {e.severity ?? "—"}
                          </span>
                        </td>
                        <td className="px-4 py-3">
                          <span className={clsx("font-mono tabular-nums",
                            e.overall_confidence > 0.6 ? "text-ran-danger" :
                            e.overall_confidence > 0.3 ? "text-ran-warning" : "text-ran-success"
                          )}>
                            {Math.round(e.overall_confidence * 100)}%
                          </span>
                        </td>
                        <td className="px-4 py-3 text-ran-muted max-w-xs truncate">{e.root_cause}</td>
                        <td className="px-4 py-3">
                          <button
                            onClick={() => { setReport(e.report); setActiveTab("analyze"); setCellId(e.cell_id); setVendor(e.vendor as Vendor); }}
                            className="text-xs text-ran-accent hover:underline whitespace-nowrap"
                          >
                            View →
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
