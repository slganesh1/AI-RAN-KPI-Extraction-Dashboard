import React, { useState, useCallback, useRef } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  LineChart, Line, AreaChart, Area,
  XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend,
  ReferenceArea, ReferenceLine,
} from "recharts";
import { RefreshCw, Wifi, Activity, Signal, Radio, Zap, AlertTriangle } from "lucide-react";
import { format } from "date-fns";
import {
  getNetworkSummary, compareVendors, getAllAnomalyScores,
} from "../../api/client";
import KpiCard from "../../components/KpiCard";
import type {
  AnomalyScore,
  AnomalyScoresResult,
  NetworkSummary,
  TimePoint,
  Vendor,
  VendorCompare,
} from "../../types";
import { useWebSocket } from "../../hooks/useWebSocket";
import type { WsKpiEvent } from "../../hooks/useWebSocket";
import { getGrafanaBaseUrl } from "../../utils/runtimeUrls";

const VENDOR_COLORS: Record<string, string> = {
  ericsson: "#0ea5e9",
  nokia:    "#10b981",
  huawei:   "#f59e0b",
};

type VendorSeriesRow = { time: string } & Partial<Record<Vendor, number>>;
type CustomTooltipEntry = { dataKey?: string | number; color?: string; value?: number | string | null };
type CustomTooltipProps = {
  active?: boolean;
  payload?: CustomTooltipEntry[];
  label?: string | number;
};

// Returns {x1, x2}[] pairs of consecutive time labels where ANY vendor exceeds the critical threshold
function findAnomalyRanges(
  data: VendorSeriesRow[],
  vendors: Vendor[],
  threshold: number,
  dir: "lower_is_better" | "higher_is_better",
): { x1: string; x2: string }[] {
  const ranges: { x1: string; x2: string }[] = [];
  let inRange = false;
  let start = "";

  for (let i = 0; i < data.length; i++) {
    const row = data[i];
    const anomalous = vendors.some((v) => {
      const val = row[v];
      if (val == null) return false;
      return dir === "lower_is_better" ? val >= threshold : val <= threshold;
    });

    if (anomalous && !inRange) {
      inRange = true;
      start = row.time;
    } else if (!anomalous && inRange) {
      inRange = false;
      ranges.push({ x1: start, x2: data[i - 1].time });
    }
  }
  if (inRange && data.length > 0) {
    ranges.push({ x1: start, x2: data[data.length - 1].time });
  }
  return ranges;
}

const TOP_KPIS = [
  { kpi: "sinr_db",             label: "Avg SINR",        unit: "dB",   warn: 5,    crit: 0,    dir: "higher_is_better" as const },
  { kpi: "rsrp_dbm",            label: "Avg RSRP",        unit: "dBm",  warn: -100, crit: -110, dir: "higher_is_better" as const },
  { kpi: "prb_utilization_pct", label: "PRB Utilization", unit: "%",    warn: 70,   crit: 85,   dir: "lower_is_better" as const },
  { kpi: "cssr_pct",            label: "CSSR",            unit: "%",    warn: 98,   crit: 95,   dir: "higher_is_better" as const },
  { kpi: "drop_call_rate_pct",  label: "Drop Call Rate",  unit: "%",    warn: 0.5,  crit: 1.0,  dir: "lower_is_better" as const },
  { kpi: "user_throughput_dl_mbps", label: "DL Throughput", unit: "Mbps", warn: 10, crit: 5,   dir: "higher_is_better" as const },
];

function CustomTooltip({ active, payload, label }: CustomTooltipProps) {
  if (!active || !payload?.length) return null;
  return (
    <div className="bg-ran-card border border-ran-border rounded-lg p-3 text-xs shadow-xl">
      <p className="text-ran-muted mb-2">{label}</p>
      {payload.map((p) => (
        <div key={String(p.dataKey)} className="flex items-center gap-2">
          <div className="w-2 h-2 rounded-full" style={{ background: p.color }} />
          <span className="text-ran-muted capitalize">{p.dataKey}:</span>
          <span className="text-ran-text font-medium">
            {typeof p.value === "number" ? p.value.toFixed(2) : String(p.value ?? "—")}
          </span>
        </div>
      ))}
    </div>
  );
}

export default function RealTime() {
  const [selectedVendor, setSelectedVendor] = useState<Vendor | "all">("all");
  const queryClient = useQueryClient();
  const grafanaBaseUrl = getGrafanaBaseUrl();

  // Debounced invalidation — at most one refetch per 10s regardless of Kafka event rate
  const kpiInvalidateTimer = useRef<ReturnType<typeof setTimeout>>();
  const handleKpi = useCallback((_: WsKpiEvent) => {
    clearTimeout(kpiInvalidateTimer.current);
    kpiInvalidateTimer.current = setTimeout(() => {
      queryClient.invalidateQueries({ queryKey: ["network-summary"] });
    }, 10_000);
  }, [queryClient]);

  const { connected, kpiEvents } = useWebSocket({ onKpi: handleKpi });

  const { data: summary, refetch, isFetching } = useQuery<NetworkSummary>({
    queryKey: ["network-summary"],
    queryFn: () => getNetworkSummary(),
    refetchInterval: 60_000,
  });

  const { data: sinrCompare } = useQuery<VendorCompare>({
    queryKey: ["vendor-compare", "sinr_db"],
    queryFn: () => compareVendors("sinr_db", 24),
    refetchInterval: 60_000,
  });

  const { data: prbCompare } = useQuery<VendorCompare>({
    queryKey: ["vendor-compare", "prb_utilization_pct"],
    queryFn: () => compareVendors("prb_utilization_pct", 24),
    refetchInterval: 60_000,
  });

  // Merge vendor timeseries into single chart data
  function mergeVendorSeries(vendorData: Record<string, TimePoint[]>) {
    const timeMap: Record<string, VendorSeriesRow> = {};
    for (const [vendor, series] of Object.entries(vendorData || {})) {
      for (const pt of series) {
        const t = format(new Date(pt.timestamp), "HH:mm");
        if (!timeMap[t]) timeMap[t] = { time: t };
        timeMap[t][vendor as Vendor] = pt.value;
      }
    }
    return Object.values(timeMap).slice(-48); // last 12h of 15-min points
  }

  const { data: anomalyScores } = useQuery<AnomalyScoresResult>({
    queryKey: ["anomaly-scores-all"],
    queryFn: () => getAllAnomalyScores({ threshold: 0.6, page_size: 200 }),
    refetchInterval: 60_000,
  });

  const sinrData = mergeVendorSeries(sinrCompare?.vendors ?? {});
  const prbData = mergeVendorSeries(prbCompare?.vendors ?? {});

  const CHART_VENDORS = Object.keys(VENDOR_COLORS) as Vendor[];

  // Anomalous time windows: SINR ≤ 0 dB (critical), PRB ≥ 85 % (critical)
  const sinrAnomalyRanges = findAnomalyRanges(sinrData, CHART_VENDORS, 0,  "higher_is_better");
  const prbAnomalyRanges  = findAnomalyRanges(prbData,  CHART_VENDORS, 85, "lower_is_better");

  // Per-vendor anomaly flag from ML scores (threshold 0.6)
  const anomalyItems: AnomalyScore[] = anomalyScores?.items ?? [];
  const vendorAnomalyFlag: Record<string, boolean> = {};
  for (const item of anomalyItems) {
    if ((item.anomaly_score ?? 0) >= 0.6) vendorAnomalyFlag[item.vendor] = true;
  }

  const vendors = summary?.vendors || {};

  return (
    <div className="p-6 space-y-6 fade-in">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold text-white flex items-center gap-2">
            <Activity className="w-5 h-5 text-ran-accent" />
            Real-Time Monitoring
          </h1>
          <p className="text-ran-muted text-sm mt-0.5">
            Live KPI overview · {summary?.timestamp ? format(new Date(summary.timestamp), "HH:mm:ss") : "—"}
          </p>
        </div>
        <div className="flex items-center gap-3">
          {/* WebSocket connection status */}
          <div className={`flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs font-medium ${
            connected
              ? "text-ran-success bg-ran-success/10 border-ran-success/30"
              : "text-ran-muted bg-ran-surface border-ran-border"
          }`}>
            <span className={`w-1.5 h-1.5 rounded-full ${connected ? "bg-ran-success animate-pulse" : "bg-ran-muted"}`} />
            {connected ? "Live" : "Offline"}
          </div>
          {/* Vendor filter */}
          <div className="flex gap-1.5">
            {(["all", "ericsson", "nokia", "huawei"] as const).map((v) => (
              <button
                key={v}
                onClick={() => setSelectedVendor(v)}
                className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors capitalize ${
                  selectedVendor === v
                    ? "bg-ran-accent text-white"
                    : "bg-ran-card border border-ran-border text-ran-muted hover:text-ran-text"
                }`}
              >
                {v}
              </button>
            ))}
          </div>
          <button
            onClick={() => refetch()}
            disabled={isFetching}
            className="p-2 rounded-lg bg-ran-card border border-ran-border text-ran-muted hover:text-ran-accent transition-colors"
          >
            <RefreshCw className={`w-4 h-4 ${isFetching ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {/* KPI Cards — per vendor averages */}
      {["ericsson", "nokia", "huawei"]
        .filter((v) => selectedVendor === "all" || selectedVendor === v)
        .map((vendor) => {
          const kpis = vendors[vendor] || {};
          return (
            <div key={vendor}>
              <div className="flex items-center gap-2 mb-3">
                <div className="w-2 h-2 rounded-full" style={{ background: VENDOR_COLORS[vendor] }} />
                <span className="text-sm font-medium text-ran-text capitalize">{vendor}</span>
                <span className="text-[10px] text-ran-muted">· avg last 1h</span>
                {vendorAnomalyFlag[vendor] && (
                  <span className="flex items-center gap-1 text-[10px] px-2 py-0.5 rounded-full bg-ran-danger/20 text-ran-danger border border-ran-danger/30 font-medium">
                    <AlertTriangle className="w-2.5 h-2.5" />
                    ML Anomaly
                  </span>
                )}
              </div>
              <div className="grid grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-3">
                {TOP_KPIS.map(({ kpi, label, unit, warn, crit, dir }) => (
                  <KpiCard
                    key={kpi}
                    label={label}
                    value={kpis[kpi]}
                    unit={unit}
                    threshold_warning={warn}
                    threshold_critical={crit}
                    direction={dir}
                  />
                ))}
              </div>
            </div>
          );
        })}

      {/* Charts Row */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">

        {/* SINR Trend */}
        <div className="bg-ran-card border border-ran-border rounded-xl p-5">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h3 className="text-sm font-semibold text-ran-text">SINR Trend</h3>
              <p className="text-xs text-ran-muted mt-0.5">Last 12h · all vendors</p>
            </div>
            <Signal className="w-4 h-4 text-ran-muted" />
          </div>
          {sinrAnomalyRanges.length > 0 && (
            <p className="text-[10px] text-ran-danger flex items-center gap-1 mb-2">
              <AlertTriangle className="w-3 h-3" />
              {sinrAnomalyRanges.length} anomalous window{sinrAnomalyRanges.length !== 1 ? "s" : ""} detected (SINR ≤ 0 dB)
            </p>
          )}
          <ResponsiveContainer width="100%" height={200}>
            <LineChart data={sinrData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e2d45" />
              <XAxis dataKey="time" tick={{ fontSize: 10, fill: "#6b7280" }} interval={7} />
              <YAxis tick={{ fontSize: 10, fill: "#6b7280" }} />
              <Tooltip content={<CustomTooltip />} />
              <Legend wrapperStyle={{ fontSize: 11, color: "#6b7280" }} />
              {/* Anomaly shading — behind lines */}
              {sinrAnomalyRanges.map((r, i) => (
                <ReferenceArea key={i} x1={r.x1} x2={r.x2} fill="#ef4444" fillOpacity={0.12} ifOverflow="visible" />
              ))}
              {/* Threshold lines */}
              <ReferenceLine y={5}  stroke="#f59e0b" strokeDasharray="4 3" strokeWidth={1} label={{ value: "warn 5dB", position: "insideTopRight", fontSize: 9, fill: "#f59e0b" }} />
              <ReferenceLine y={0}  stroke="#ef4444" strokeDasharray="4 3" strokeWidth={1} label={{ value: "crit 0dB", position: "insideTopRight", fontSize: 9, fill: "#ef4444" }} />
              {Object.keys(VENDOR_COLORS).map((v) => (
                <Line
                  key={v}
                  type="natural"
                  dataKey={v}
                  stroke={VENDOR_COLORS[v]}
                  strokeWidth={2}
                  dot={false}
                  connectNulls
                />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </div>

        {/* PRB Utilization */}
        <div className="bg-ran-card border border-ran-border rounded-xl p-5">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h3 className="text-sm font-semibold text-ran-text">PRB Utilization</h3>
              <p className="text-xs text-ran-muted mt-0.5">Last 12h · all vendors</p>
            </div>
            <Radio className="w-4 h-4 text-ran-muted" />
          </div>
          {prbAnomalyRanges.length > 0 && (
            <p className="text-[10px] text-ran-danger flex items-center gap-1 mb-2">
              <AlertTriangle className="w-3 h-3" />
              {prbAnomalyRanges.length} anomalous window{prbAnomalyRanges.length !== 1 ? "s" : ""} detected (PRB ≥ 85%)
            </p>
          )}
          <ResponsiveContainer width="100%" height={200}>
            <AreaChart data={prbData}>
              <defs>
                {Object.entries(VENDOR_COLORS).map(([v, c]) => (
                  <linearGradient key={v} id={`grad-${v}`} x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%"  stopColor={c} stopOpacity={0.3} />
                    <stop offset="95%" stopColor={c} stopOpacity={0} />
                  </linearGradient>
                ))}
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e2d45" />
              <XAxis dataKey="time" tick={{ fontSize: 10, fill: "#6b7280" }} interval={7} />
              <YAxis domain={[0, 100]} tick={{ fontSize: 10, fill: "#6b7280" }} unit="%" />
              <Tooltip content={<CustomTooltip />} />
              <Legend wrapperStyle={{ fontSize: 11, color: "#6b7280" }} />
              {/* Anomaly shading — behind areas */}
              {prbAnomalyRanges.map((r, i) => (
                <ReferenceArea key={i} x1={r.x1} x2={r.x2} fill="#ef4444" fillOpacity={0.15} ifOverflow="visible" />
              ))}
              {/* Threshold lines */}
              <ReferenceLine y={70} stroke="#f59e0b" strokeDasharray="4 3" strokeWidth={1} label={{ value: "warn 70%", position: "insideTopRight", fontSize: 9, fill: "#f59e0b" }} />
              <ReferenceLine y={85} stroke="#ef4444" strokeDasharray="4 3" strokeWidth={1} label={{ value: "crit 85%", position: "insideTopRight", fontSize: 9, fill: "#ef4444" }} />
              {Object.entries(VENDOR_COLORS).map(([v, c]) => (
                <Area
                  key={v}
                  type="natural"
                  dataKey={v}
                  stroke={c}
                  strokeWidth={2}
                  fill={`url(#grad-${v})`}
                  dot={false}
                  connectNulls
                />
              ))}
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Live Kafka event ticker */}
      {kpiEvents.length > 0 && (
        <div className="bg-ran-card border border-ran-border rounded-xl p-5">
          <div className="flex items-center gap-2 mb-3">
            <Zap className="w-4 h-4 text-ran-accent" />
            <h3 className="text-sm font-semibold text-ran-text">Live Event Feed</h3>
            <span className="text-[10px] text-ran-muted ml-auto">Kafka → ran.kpi.normalized</span>
          </div>
          <div className="space-y-1 max-h-52 overflow-y-auto">
            {kpiEvents.slice(0, 20).map((e, i) => (
              <div
                key={i}
                className={`flex items-center gap-3 px-3 py-2 rounded-lg text-xs font-mono
                  ${i === 0 ? "bg-ran-accent/10 border border-ran-accent/20" : "bg-ran-surface"}`}
              >
                <span className={`capitalize font-medium w-16 ${
                  e.vendor === "ericsson" ? "text-sky-400"
                  : e.vendor === "nokia" ? "text-emerald-400"
                  : "text-amber-400"
                }`}>{e.vendor}</span>
                <span className="text-ran-muted w-24 truncate">{e.cell_id}</span>
                <span className="text-ran-text flex-1 truncate">
                  {Object.entries(e.kpis).slice(0, 3).map(([k, v]) =>
                    `${k.split("_")[0]}: ${typeof v === "number" ? v.toFixed(1) : v}`
                  ).join(" · ")}
                </span>
                <span className="text-ran-muted shrink-0">
                  {format(new Date(e.timestamp), "HH:mm:ss")}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Grafana links */}
      <div className="bg-ran-card border border-ran-border rounded-xl p-5">
        <div className="flex items-center justify-between mb-4">
          <div className="flex items-center gap-2">
            <Wifi className="w-4 h-4 text-ran-accent" />
            <h3 className="text-sm font-semibold text-ran-text">Grafana Dashboards</h3>
          </div>
          <a
            href={`${grafanaBaseUrl}/d/ran-kpi-main/ai-ran-kpi-dashboard?orgId=1&refresh=30s`}
            target="_blank"
            rel="noopener noreferrer"
            className="text-xs px-3 py-1.5 rounded-lg bg-ran-accent/20 text-ran-accent border border-ran-accent/30 hover:bg-ran-accent/30 transition-colors"
          >
            Open Full Dashboard ↗
          </a>
        </div>
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          {[
            { label: "RSRP Distribution",  panelId: 1 },
            { label: "SINR Trend",         panelId: 3 },
            { label: "PRB Utilization",    panelId: 4 },
            { label: "Drop Call Rate",     panelId: 5 },
            { label: "CSSR %",             panelId: 6 },
            { label: "DL Throughput",      panelId: 7 },
            { label: "HO Failure Rate",    panelId: 8 },
            { label: "VoLTE MOS",          panelId: 9 },
          ].map(({ label, panelId }) => (
            <a
              key={panelId}
              href={`${grafanaBaseUrl}/d/ran-kpi-main/ai-ran-kpi-dashboard?orgId=1&viewPanel=${panelId}&refresh=30s`}
              target="_blank"
              rel="noopener noreferrer"
              className="flex items-center justify-between px-3 py-2.5 rounded-lg bg-ran-surface border border-ran-border hover:border-ran-accent/40 hover:bg-ran-accent/5 transition-colors group"
            >
              <span className="text-xs text-ran-muted group-hover:text-ran-text transition-colors">{label}</span>
              <span className="text-[10px] text-ran-accent opacity-0 group-hover:opacity-100 transition-opacity">↗</span>
            </a>
          ))}
        </div>
      </div>
    </div>
  );
}
