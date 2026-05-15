import React, { useState, useMemo } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  TrendingUp, TrendingDown, Minus, Loader2, AlertTriangle,
  Sliders, ChevronDown, ChevronUp, Zap,
} from "lucide-react";
import {
  ComposedChart, Line, Area, XAxis, YAxis, CartesianGrid,
  Tooltip, ResponsiveContainer, ReferenceLine,
} from "recharts";
import { format } from "date-fns";
import { getForecast, getCapacityRisk, listCells, listCorrelationRules } from "../../api/client";
import type { ForecastResult, Vendor } from "../../types";
import clsx from "clsx";

// ── Constants ─────────────────────────────────────────────────────────────────

const KPI_OPTIONS = [
  { value: "rsrp_dbm",                label: "RSRP (dBm)",           warn: -100, crit: -110, range: [-130, -50] as [number,number], step: 1 },
  { value: "sinr_db",                  label: "SINR (dB)",             warn: 5,    crit: 0,    range: [-20, 30]  as [number,number], step: 0.5 },
  { value: "prb_utilization_pct",      label: "PRB Utilization (%)",   warn: 70,   crit: 85,   range: [0, 100]   as [number,number], step: 1 },
  { value: "drop_call_rate_pct",       label: "Drop Call Rate (%)",    warn: 0.5,  crit: 1.0,  range: [0, 5]     as [number,number], step: 0.1 },
  { value: "user_throughput_dl_mbps",  label: "DL Throughput (Mbps)", warn: 10,   crit: 5,    range: [0, 150]   as [number,number], step: 1 },
];

const WHATIF_KPIS = [
  { key: "sinr_db",              label: "SINR",          unit: "dB",  range: [-20, 30]   as [number,number], step: 0.5, default: 10,   dir: "higher" },
  { key: "rsrp_dbm",             label: "RSRP",          unit: "dBm", range: [-130, -50] as [number,number], step: 1,   default: -90,  dir: "higher" },
  { key: "prb_utilization_pct",  label: "PRB Util",      unit: "%",   range: [0, 100]    as [number,number], step: 1,   default: 50,   dir: "lower"  },
  { key: "bler_pct",             label: "BLER",           unit: "%",   range: [0, 30]     as [number,number], step: 0.5, default: 3,    dir: "lower"  },
  { key: "harq_retx_rate_pct",   label: "HARQ Retx",     unit: "%",   range: [0, 50]     as [number,number], step: 1,   default: 8,    dir: "lower"  },
  { key: "rlc_retx_rate_pct",    label: "RLC Retx",      unit: "%",   range: [0, 5]      as [number,number], step: 0.1, default: 0.3,  dir: "lower"  },
  { key: "handover_failure_rate",label: "HO Fail Rate",  unit: "%",   range: [0, 20]     as [number,number], step: 0.5, default: 1.5,  dir: "lower"  },
  { key: "volte_mos_score",      label: "VoLTE MOS",     unit: "",    range: [1, 5]      as [number,number], step: 0.1, default: 4.0,  dir: "higher" },
];

const TREND_ICON = { increasing: TrendingUp, decreasing: TrendingDown, stable: Minus };
const TREND_COLOR = { increasing: "text-ran-warning", decreasing: "text-ran-danger", stable: "text-ran-muted" };

// ── Helpers ───────────────────────────────────────────────────────────────────

const OPS: Record<string, (a: number, b: number) => boolean> = {
  ">":  (a, b) => a > b,
  "<":  (a, b) => a < b,
  ">=": (a, b) => a >= b,
  "<=": (a, b) => a <= b,
  "==": (a, b) => a === b,
};

function evaluateRules(snapshot: Record<string, number>, rules: any[]): any[] {
  return rules.filter((rule) => {
    const conds = rule.conditions || {};
    const total = Object.keys(conds).length;
    let matched = 0;
    for (const [kpi, cond] of Object.entries(conds) as [string, any][]) {
      const val = snapshot[kpi];
      if (val !== undefined && OPS[cond.operator]?.(val, cond.value)) matched++;
    }
    const needed = rule.min_conditions ?? total;
    return matched >= needed;
  });
}

// ── Sub-components ────────────────────────────────────────────────────────────

function CustomTooltip({ active, payload, label }: any) {
  if (!active || !payload?.length) return null;
  const relevant = payload.filter((p: any) => p.value !== undefined && p.dataKey !== "lower_95" && p.dataKey !== "band_width");
  if (!relevant.length && payload.some((p: any) => p.dataKey === "lower_95")) {
    // show raw values for lower/upper
  }
  return (
    <div className="bg-ran-card border border-ran-border rounded-lg p-3 text-xs shadow-xl">
      <p className="text-ran-muted mb-2">{label}</p>
      {payload.map((p: any) => {
        if (p.dataKey === "band_width") return null;
        const label2 = p.dataKey === "forecast" ? "Forecast"
          : p.dataKey === "lower_95" ? "Lower 95%"
          : p.dataKey === "upper_95" ? "Upper 95%"
          : p.dataKey;
        if (p.value === undefined) return null;
        return (
          <div key={p.dataKey} className="flex items-center gap-2">
            <span className="text-ran-muted">{label2}:</span>
            <span className="text-ran-text font-medium">{Number(p.value).toFixed(2)}</span>
          </div>
        );
      })}
    </div>
  );
}

// ── WhatIfSimulator ───────────────────────────────────────────────────────────

function WhatIfSimulator({ rules }: { rules: any[] }) {
  const [expanded, setExpanded] = useState(false);
  const defaults = Object.fromEntries(WHATIF_KPIS.map((k) => [k.key, k.default]));
  const [snapshot, setSnapshot] = useState<Record<string, number>>(defaults);

  const triggered = useMemo(() => evaluateRules(snapshot, rules), [snapshot, rules]);

  // Find which KPIs are in triggered rule conditions
  const affectedKpis = useMemo(() => {
    const set = new Set<string>();
    for (const rule of triggered) {
      for (const kpi of Object.keys(rule.conditions || {})) set.add(kpi);
    }
    return set;
  }, [triggered]);

  function reset() { setSnapshot(defaults); }

  return (
    <div className="bg-ran-card border border-ran-border rounded-xl overflow-hidden">
      <button
        onClick={() => setExpanded((p) => !p)}
        className="w-full flex items-center justify-between px-5 py-4 hover:bg-ran-surface/50 transition-colors"
      >
        <div className="flex items-center gap-2.5">
          <Sliders className="w-4 h-4 text-ran-accent" />
          <h3 className="text-sm font-semibold text-ran-text">What-If Simulator</h3>
          <p className="text-xs text-ran-muted hidden sm:block">— adjust KPI values to predict failure patterns</p>
        </div>
        <div className="flex items-center gap-2">
          {triggered.length > 0 && (
            <span className="flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-full bg-ran-danger/15 border border-ran-danger/20 text-ran-danger">
              <AlertTriangle className="w-3 h-3" />{triggered.length} rule{triggered.length !== 1 ? "s" : ""} triggered
            </span>
          )}
          {expanded ? <ChevronUp className="w-4 h-4 text-ran-muted" /> : <ChevronDown className="w-4 h-4 text-ran-muted" />}
        </div>
      </button>

      {expanded && (
        <div className="border-t border-ran-border p-5 space-y-5">
          {/* Sliders */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            {WHATIF_KPIS.map(({ key, label, unit, range, step, dir }) => {
              const val = snapshot[key];
              const isAffected = affectedKpis.has(key);
              const isWorse = dir === "higher" ? val < defaults[key] : val > defaults[key];
              return (
                <div key={key} className={clsx("space-y-1.5 p-3 rounded-lg border transition-colors",
                  isAffected && triggered.length > 0
                    ? "border-ran-danger/30 bg-ran-danger/5"
                    : "border-ran-border bg-ran-surface/50"
                )}>
                  <div className="flex items-center justify-between">
                    <span className={clsx("text-xs font-medium", isAffected && triggered.length > 0 ? "text-ran-danger" : "text-ran-text")}>
                      {label}
                      {isAffected && triggered.length > 0 && " ⚠"}
                    </span>
                    <span className={clsx("text-xs font-mono tabular-nums", isWorse ? "text-ran-warning" : "text-ran-success")}>
                      {val.toFixed(step < 1 ? 1 : 0)} {unit}
                    </span>
                  </div>
                  <input
                    type="range"
                    min={range[0]}
                    max={range[1]}
                    step={step}
                    value={val}
                    onChange={(e) => setSnapshot((s) => ({ ...s, [key]: Number(e.target.value) }))}
                    className="w-full accent-ran-accent"
                  />
                  <div className="flex justify-between text-[10px] text-ran-muted">
                    <span>{range[0]}</span>
                    <span className="text-ran-muted/60">default: {defaults[key]}</span>
                    <span>{range[1]}</span>
                  </div>
                </div>
              );
            })}
          </div>

          <div className="flex justify-end">
            <button onClick={reset} className="text-xs text-ran-muted hover:text-ran-text transition-colors px-3 py-1.5 rounded-lg border border-ran-border hover:border-ran-accent/30">
              Reset to defaults
            </button>
          </div>

          {/* Triggered rules */}
          {triggered.length === 0 ? (
            <div className="flex items-center gap-2 px-4 py-3 rounded-lg bg-ran-success/10 border border-ran-success/20 text-ran-success text-xs">
              <Zap className="w-3.5 h-3.5" />
              No alert rules triggered — network looks healthy at these values.
            </div>
          ) : (
            <div className="space-y-2">
              <p className="text-[10px] text-ran-muted uppercase tracking-wider">Predicted Alert Triggers</p>
              {triggered.map((rule) => (
                <div key={rule.id} className={clsx("rounded-lg border px-4 py-3 space-y-2",
                  rule.severity === "critical"
                    ? "border-ran-danger/30 bg-ran-danger/8"
                    : "border-ran-warning/30 bg-ran-warning/8"
                )}>
                  <div className="flex items-center gap-2">
                    <span className={clsx("text-[10px] font-semibold uppercase px-2 py-0.5 rounded",
                      rule.severity === "critical" ? "bg-ran-danger/20 text-ran-danger" : "bg-ran-warning/20 text-ran-warning"
                    )}>{rule.severity}</span>
                    <span className="text-sm font-medium text-ran-text">{rule.name}</span>
                  </div>
                  <p className="text-xs text-ran-muted">{rule.diagnosis}</p>
                  <div className="flex flex-wrap gap-1.5">
                    {Object.entries(rule.conditions || {}).map(([kpi, cond]: [string, any]) => {
                      const val = snapshot[kpi];
                      const triggered2 = val !== undefined && OPS[cond.operator]?.(val, cond.value);
                      return (
                        <span key={kpi} className={clsx("text-[10px] font-mono px-2 py-0.5 rounded border",
                          triggered2 ? "bg-ran-danger/15 border-ran-danger/30 text-ran-danger" : "bg-ran-surface border-ran-border text-ran-muted"
                        )}>
                          {kpi} {cond.operator} {cond.value}
                          {val !== undefined && ` (now: ${val.toFixed(1)})`}
                        </span>
                      );
                    })}
                  </div>
                  {rule.recommendations?.length > 0 && (
                    <ul className="space-y-0.5">
                      {rule.recommendations.slice(0, 2).map((r: string, i: number) => (
                        <li key={i} className="text-[11px] text-ran-muted flex gap-1.5">
                          <span className="text-ran-accent">›</span>{r}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

// ── Main Component ────────────────────────────────────────────────────────────

export default function Prediction() {
  const [selectedCell, setSelectedCell] = useState("");
  const [cellId,  setCellId]  = useState("");
  const [vendor,  setVendor]  = useState<Vendor>("ericsson");
  const [kpiName, setKpiName] = useState("prb_utilization_pct");
  const [horizon, setHorizon] = useState(24);
  const [result,  setResult]  = useState<ForecastResult | null>(null);

  const { data: _cellsData } = useQuery<any>({ queryKey: ["cells"], queryFn: () => listCells() });
  const cells: any[] = (_cellsData as any)?.items ?? (Array.isArray(_cellsData) ? _cellsData : []);

  const { data: capacityRisk } = useQuery({
    queryKey: ["capacity-risk"],
    queryFn: () => getCapacityRisk(),
    refetchInterval: 60_000,
  });

  const { data: rulesRaw } = useQuery({
    queryKey: ["correlation-rules"],
    queryFn: listCorrelationRules,
    staleTime: 300_000,
  });
  const rules: any[] = Array.isArray(rulesRaw) ? rulesRaw : [];

  function selectCell(combined: string) {
    setSelectedCell(combined);
    const [cid, v] = combined.split("|");
    if (cid) setCellId(cid);
    if (v) setVendor(v as Vendor);
  }

  const forecastMutation = useMutation({
    mutationFn: () => getForecast(cellId, vendor, kpiName, horizon),
    onSuccess: (data) => setResult(data),
  });

  // Build chart data with stacked confidence band
  const chartData = useMemo(() => {
    if (!result?.forecast) return [];
    return (result.forecast)
      .filter((_, i) => i % 2 === 0)
      .map((pt) => {
        const lo = pt.lower_95 ?? pt.forecast * 0.95;
        const hi = pt.upper_95 ?? pt.forecast * 1.05;
        return {
          time:       format(new Date(pt.timestamp), "dd HH:mm"),
          forecast:   pt.forecast,
          lower_95:   lo,
          upper_95:   hi,
          band_width: hi - lo,   // stacked on top of lower_95 to fill the CI band
        };
      });
  }, [result]);

  const ciStats = useMemo(() => {
    if (!chartData.length) return null;
    const widths = chartData.map((d) => d.band_width);
    const maxW = Math.max(...widths);
    const avgW = widths.reduce((s, v) => s + v, 0) / widths.length;
    const lastW = widths[widths.length - 1] ?? 0;
    return { maxW, avgW, lastW };
  }, [chartData]);

  const selectedKpi = KPI_OPTIONS.find((o) => o.value === kpiName);
  const TrendIcon = (result?.trend_direction ? TREND_ICON[result.trend_direction as keyof typeof TREND_ICON] : null) ?? Minus;
  const trendColor = (result?.trend_direction ? TREND_COLOR[result.trend_direction as keyof typeof TREND_COLOR] : null) ?? "text-ran-muted";

  return (
    <div className="p-6 space-y-6 fade-in">
      {/* Header */}
      <div>
        <h1 className="text-xl font-bold text-ran-text flex items-center gap-2">
          <TrendingUp className="w-5 h-5 text-ran-accent" />
          Prediction View
        </h1>
        <p className="text-ran-muted text-sm mt-0.5">KPI forecasting · Prophet time-series model · 95% confidence intervals</p>
      </div>

      {/* Query form */}
      <div className="bg-ran-card border border-ran-border rounded-xl p-5">
        <h3 className="text-sm font-semibold text-ran-text mb-4">Forecast Configuration</h3>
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

          <input type="text" placeholder="or type Cell ID" value={cellId} onChange={(e) => setCellId(e.target.value)}
            className="w-44 bg-ran-surface border border-ran-border rounded-lg px-3 py-2.5 text-sm text-ran-text placeholder-ran-muted focus:outline-none focus:border-ran-accent" />

          <select value={vendor} onChange={(e) => setVendor(e.target.value as Vendor)}
            className="bg-ran-surface border border-ran-border rounded-lg px-3 py-2.5 text-sm text-ran-text focus:outline-none focus:border-ran-accent">
            <option value="ericsson">Ericsson</option>
            <option value="nokia">Nokia</option>
            <option value="huawei">Huawei</option>
          </select>

          <select value={kpiName} onChange={(e) => setKpiName(e.target.value)}
            className="bg-ran-surface border border-ran-border rounded-lg px-3 py-2.5 text-sm text-ran-text focus:outline-none focus:border-ran-accent">
            {KPI_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>

          <select value={horizon} onChange={(e) => setHorizon(Number(e.target.value))}
            className="bg-ran-surface border border-ran-border rounded-lg px-3 py-2.5 text-sm text-ran-text focus:outline-none focus:border-ran-accent">
            <option value={6}>6 hours</option>
            <option value={12}>12 hours</option>
            <option value={24}>24 hours</option>
            <option value={48}>48 hours</option>
          </select>

          <button onClick={() => forecastMutation.mutate()} disabled={!cellId || forecastMutation.isPending}
            className="px-5 py-2.5 bg-ran-accent hover:bg-ran-accent/90 disabled:opacity-50 text-white text-sm font-medium rounded-lg transition-colors flex items-center gap-2">
            {forecastMutation.isPending ? <Loader2 className="w-4 h-4 animate-spin" /> : <TrendingUp className="w-4 h-4" />}
            Forecast
          </button>
        </div>
      </div>

      {forecastMutation.isError && (
        <div className="flex items-center gap-3 px-4 py-3 rounded-xl bg-ran-danger/10 border border-ran-danger/30 text-ran-danger text-sm">
          <AlertTriangle className="w-4 h-4 flex-shrink-0" />
          <span>{(forecastMutation.error as any)?.response?.data?.detail || "Forecast failed"}</span>
        </div>
      )}

      {/* Forecast chart */}
      {result && (
        <div className="bg-ran-card border border-ran-border rounded-xl p-5 fade-in">
          <div className="flex items-center justify-between mb-5">
            <div>
              <div className="flex items-center gap-2">
                <h3 className="text-sm font-semibold text-ran-text">
                  {KPI_OPTIONS.find((o) => o.value === result.kpi_name)?.label} Forecast
                </h3>
                <TrendIcon className={clsx("w-4 h-4", trendColor)} />
                <span className={clsx("text-xs capitalize font-medium", trendColor)}>{result.trend_direction}</span>
              </div>
              <p className="text-xs text-ran-muted mt-0.5">
                {result.cell_id} · {result.horizon_hours}h horizon · shaded band = 95% confidence interval
              </p>
            </div>
            {/* CI legend */}
            <div className="flex items-center gap-3 text-[11px] text-ran-muted">
              <div className="flex items-center gap-1.5">
                <div className="w-6 h-0.5 bg-ran-accent" />
                <span>Forecast</span>
              </div>
              <div className="flex items-center gap-1.5">
                <div className="w-6 h-3 rounded" style={{ background: "rgba(14,165,233,0.18)" }} />
                <span>95% CI</span>
              </div>
            </div>
          </div>

          <ResponsiveContainer width="100%" height={300}>
            <ComposedChart data={chartData}>
              <defs>
                <linearGradient id="ciBand" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%"   stopColor="#0ea5e9" stopOpacity={0.22} />
                  <stop offset="100%" stopColor="#0ea5e9" stopOpacity={0.06} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e2d45" />
              <XAxis dataKey="time" tick={{ fontSize: 10, fill: "#6b7280" }} interval={3} />
              <YAxis tick={{ fontSize: 10, fill: "#6b7280" }} />
              <Tooltip content={<CustomTooltip />} />

              {/* Threshold reference lines */}
              {selectedKpi?.warn !== undefined && (
                <ReferenceLine y={selectedKpi.warn} stroke="#f59e0b" strokeDasharray="4 3" strokeWidth={1}
                  label={{ value: "warn", position: "insideTopRight", fill: "#f59e0b", fontSize: 10 }} />
              )}
              {selectedKpi?.crit !== undefined && (
                <ReferenceLine y={selectedKpi.crit} stroke="#ef4444" strokeDasharray="4 3" strokeWidth={1}
                  label={{ value: "crit", position: "insideTopRight", fill: "#ef4444", fontSize: 10 }} />
              )}

              {/* Confidence band — stacked: transparent base up to lower_95, then coloured band_width */}
              <Area
                type="monotone"
                dataKey="lower_95"
                stackId="ci"
                stroke="none"
                fill="none"
                dot={false}
                legendType="none"
                isAnimationActive={false}
              />
              <Area
                type="monotone"
                dataKey="band_width"
                stackId="ci"
                stroke="none"
                fill="url(#ciBand)"
                dot={false}
                legendType="none"
                isAnimationActive={false}
              />

              {/* Upper / lower bound dashed lines */}
              <Line type="monotone" dataKey="upper_95" stroke="rgba(14,165,233,0.35)"
                strokeWidth={1} strokeDasharray="3 3" dot={false} legendType="none" />
              <Line type="monotone" dataKey="lower_95" stroke="rgba(14,165,233,0.35)"
                strokeWidth={1} strokeDasharray="3 3" dot={false} legendType="none" />

              {/* Main forecast line */}
              <Line
                type="monotone"
                dataKey="forecast"
                stroke="#0ea5e9"
                strokeWidth={2.5}
                dot={false}
                strokeDasharray="6 3"
              />
            </ComposedChart>
          </ResponsiveContainer>

          {/* Stats row */}
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 mt-4">
            {[
              { label: "Min Forecast", value: chartData.length ? Math.min(...chartData.map((d) => d.forecast)).toFixed(2) : "—" },
              { label: "Max Forecast", value: chartData.length ? Math.max(...chartData.map((d) => d.forecast)).toFixed(2) : "—" },
              { label: "Avg Forecast", value: chartData.length ? (chartData.reduce((s, d) => s + d.forecast, 0) / chartData.length).toFixed(2) : "—" },
              { label: "Avg CI Width", value: ciStats ? ciStats.avgW.toFixed(2) : "—", dim: true },
              { label: "CI at Horizon", value: ciStats ? `±${(ciStats.lastW / 2).toFixed(2)}` : "—", dim: true },
            ].map(({ label, value, dim }) => (
              <div key={label} className="bg-ran-surface rounded-lg p-3 border border-ran-border">
                <p className="text-[10px] text-ran-muted">{label}</p>
                <p className={clsx("text-base font-bold tabular-nums mt-0.5", dim ? "text-ran-muted" : "text-ran-accent")}>{value}</p>
              </div>
            ))}
          </div>

          {/* LLM insights */}
          {result.llm_insight && (
            <div className="mt-4 px-4 py-3 rounded-lg bg-ran-accent/5 border border-ran-accent/20 text-xs text-ran-muted leading-relaxed">
              <span className="text-ran-accent font-medium mr-2">AI Insight:</span>{result.llm_insight}
            </div>
          )}
        </div>
      )}

      {/* What-If Simulator */}
      <WhatIfSimulator rules={rules} />

      {/* Capacity Risk Table */}
      <div className="bg-ran-card border border-ran-border rounded-xl p-5">
        <h3 className="text-sm font-semibold text-ran-text mb-4 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 text-ran-warning" />
          Capacity Risk — Cells Approaching PRB Saturation
        </h3>
        {(capacityRisk?.cells_at_risk || []).length === 0 ? (
          <p className="text-xs text-ran-muted">No cells at risk</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-ran-border text-ran-muted">
                  <th className="text-left py-2 pr-4">Cell ID</th>
                  <th className="text-left py-2 pr-4">Vendor</th>
                  <th className="text-left py-2 pr-4">PRB Util (avg 1h)</th>
                  <th className="text-left py-2">Risk</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-ran-border">
                {(capacityRisk?.cells_at_risk || []).map((c: any) => (
                  <tr key={`${c.cell_id}-${c.vendor}`}
                    className="hover:bg-ran-surface/50 cursor-pointer group"
                    onClick={() => { selectCell(`${c.cell_id}|${c.vendor}`); setKpiName("prb_utilization_pct"); window.scrollTo({ top: 0, behavior: "smooth" }); }}
                  >
                    <td className="py-2 pr-4 font-mono text-ran-text group-hover:text-ran-accent transition-colors">{c.cell_id}</td>
                    <td className="py-2 pr-4 capitalize text-ran-muted">{c.vendor}</td>
                    <td className="py-2 pr-4">
                      <div className="flex items-center gap-2">
                        <div className="w-24 h-1.5 rounded-full bg-ran-surface overflow-hidden">
                          <div className={`h-full rounded-full ${c.risk_level === "critical" ? "bg-ran-danger" : "bg-ran-warning"}`}
                            style={{ width: `${Math.min(100, c.prb_utilization_avg)}%` }} />
                        </div>
                        <span className={c.risk_level === "critical" ? "text-ran-danger" : "text-ran-warning"}>{c.prb_utilization_avg}%</span>
                      </div>
                    </td>
                    <td className="py-2">
                      <span className={clsx("px-2 py-0.5 rounded text-[10px] font-medium uppercase",
                        c.risk_level === "critical" ? "bg-ran-danger/20 text-ran-danger" : "bg-ran-warning/20 text-ran-warning")}>
                        {c.risk_level}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {!result && !forecastMutation.isPending && !forecastMutation.isError && (
        <div className="flex flex-col items-center justify-center py-12 text-ran-muted">
          <TrendingUp className="w-10 h-10 mb-3 opacity-20" />
          <p className="text-sm">Select a cell and click Forecast</p>
          <p className="text-xs mt-1 opacity-60">Prophet trains on-the-fly from InfluxDB data · 95% confidence intervals shown as shaded band</p>
        </div>
      )}
    </div>
  );
}
