import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import {
  X, Activity, Bell, Search, TrendingUp, AlertTriangle, Clock, BotMessageSquare,
} from "lucide-react";
import {
  LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer,
  ReferenceLine, Area, AreaChart,
} from "recharts";
import { getKpiSnapshot, getKpiTimeseries, getActiveAlerts } from "../../api/client";
import type { Cell, KpiThreshold } from "../../types";
import clsx from "clsx";

// ── KPI display config ─────────────────────────────────────────────────────────
const KPI_LABELS: Record<string, { label: string; unit: string }> = {
  rsrp_dbm:              { label: "RSRP",        unit: "dBm"  },
  sinr_db:               { label: "SINR",        unit: "dB"   },
  rsrq_db:               { label: "RSRQ",        unit: "dB"   },
  cqi_avg:               { label: "CQI",         unit: ""     },
  prb_utilization_pct:   { label: "PRB Util",    unit: "%"    },
  dl_throughput_mbps:    { label: "DL Tput",     unit: "Mbps" },
  ul_throughput_mbps:    { label: "UL Tput",     unit: "Mbps" },
  bler_pct:              { label: "BLER",        unit: "%"    },
  harq_retx_pct:         { label: "HARQ ReTx",  unit: "%"    },
  rrc_setup_success_pct: { label: "RRC Success", unit: "%"    },
  handover_success_pct:  { label: "HO Success",  unit: "%"    },
  drop_call_rate_pct:    { label: "Drop Rate",   unit: "%"    },
  volte_mos:             { label: "VoLTE MOS",   unit: ""     },
  packet_loss_pct:       { label: "Pkt Loss",    unit: "%"    },
  latency_ms:            { label: "Latency",     unit: "ms"   },
};

const VENDOR_COLORS: Record<string, string> = {
  ericsson: "#0ea5e9",
  nokia:    "#10b981",
  huawei:   "#f59e0b",
};

// ── Helpers ────────────────────────────────────────────────────────────────────

function kpiStatus(val: number, threshold: KpiThreshold): "ok" | "warn" | "critical" {
  const { critical, warning, direction } = threshold;
  if (!critical && !warning) return "ok";
  const isLower = direction?.includes("lower");
  if (isLower) {
    if (critical != null && val >= critical) return "critical";
    if (warning  != null && val >= warning)  return "warn";
  } else {
    if (critical != null && val <= critical) return "critical";
    if (warning  != null && val <= warning)  return "warn";
  }
  return "ok";
}

const STATUS_STYLES = {
  ok:       "border-ran-success/30 bg-ran-success/5  text-ran-success",
  warn:     "border-ran-warning/30 bg-ran-warning/5  text-ran-warning",
  critical: "border-ran-danger/30  bg-ran-danger/5   text-ran-danger",
};

// ── Sub-components ─────────────────────────────────────────────────────────────

function KpiCard({
  name, value, threshold,
}: {
  name: string;
  value: number;
  threshold?: KpiThreshold;
}) {
  const meta   = KPI_LABELS[name] ?? { label: name.replace(/_/g, " "), unit: "" };
  const status = threshold ? kpiStatus(value, threshold) : "ok";

  return (
    <div className={clsx("rounded-lg border p-3", STATUS_STYLES[status])}>
      <p className="text-[10px] uppercase tracking-wider opacity-70 mb-1">{meta.label}</p>
      <p className="text-base font-bold">
        {typeof value === "number" ? value.toFixed(1) : value}
        <span className="text-[10px] ml-1 font-normal opacity-60">{meta.unit}</span>
      </p>
      {status !== "ok" && (
        <p className="text-[9px] mt-0.5 capitalize opacity-80">{status}</p>
      )}
    </div>
  );
}

function TimeseriesChart({
  cellId, vendor, kpiName, color,
}: {
  cellId: string;
  vendor: string;
  kpiName: string;
  color: string;
}) {
  const { data, isLoading } = useQuery({
    queryKey: ["timeseries", cellId, kpiName, vendor],
    queryFn:  () => getKpiTimeseries(cellId, kpiName, vendor, 24, 1, 100),
    enabled:  !!cellId && !!kpiName,
  });

  const points  = data?.items ?? [];
  const meta    = KPI_LABELS[kpiName] ?? { label: kpiName, unit: "" };
  const warn    = data?.thresholds?.warning;
  const crit    = data?.thresholds?.critical;

  if (isLoading) {
    return (
      <div className="h-40 flex items-center justify-center text-xs text-ran-muted">
        Loading…
      </div>
    );
  }
  if (!points.length) {
    return (
      <div className="h-40 flex items-center justify-center text-xs text-ran-muted">
        No data for selected window
      </div>
    );
  }

  return (
    <ResponsiveContainer width="100%" height={160}>
      <AreaChart data={points} margin={{ top: 4, right: 4, bottom: 0, left: 0 }}>
        <defs>
          <linearGradient id="cellGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="5%"  stopColor={color} stopOpacity={0.25} />
            <stop offset="95%" stopColor={color} stopOpacity={0}   />
          </linearGradient>
        </defs>
        <XAxis
          dataKey="timestamp"
          tick={{ fontSize: 9, fill: "#6b7280" }}
          tickFormatter={(v) => new Date(v).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
          tickCount={5}
        />
        <YAxis
          tick={{ fontSize: 9, fill: "#6b7280" }}
          width={36}
          tickFormatter={(v) => `${v}${meta.unit}`}
        />
        <Tooltip
          contentStyle={{ background: "#0f1a2e", border: "1px solid #1e2d45", borderRadius: 8, fontSize: 11 }}
          formatter={(v: number) => [`${v.toFixed(2)} ${meta.unit}`, meta.label]}
          labelFormatter={(l) => new Date(l).toLocaleString()}
        />
        {warn && (
          <ReferenceLine y={warn} stroke="#f59e0b" strokeDasharray="4 2" strokeWidth={1}
            label={{ value: "warn", position: "right", fontSize: 9, fill: "#f59e0b" }} />
        )}
        {crit && (
          <ReferenceLine y={crit} stroke="#ef4444" strokeDasharray="4 2" strokeWidth={1}
            label={{ value: "crit", position: "right", fontSize: 9, fill: "#ef4444" }} />
        )}
        <Area type="monotone" dataKey="value" stroke={color} strokeWidth={1.5}
          fill="url(#cellGrad)" dot={false} />
      </AreaChart>
    </ResponsiveContainer>
  );
}

// ── Main component ─────────────────────────────────────────────────────────────

interface Props {
  cell:    Cell;
  onClose: () => void;
}

export default function CellDetail({ cell, onClose }: Props) {
  const navigate       = useNavigate();
  const [kpiName, setKpiName] = useState("rsrp_dbm");
  const vendorColor    = VENDOR_COLORS[cell.vendor] ?? "#0ea5e9";

  const { data: snapshot } = useQuery({
    queryKey: ["snapshot", cell.cell_id, cell.vendor],
    queryFn:  () => getKpiSnapshot(cell.cell_id, cell.vendor),
  });

  const { data: alertData } = useQuery({
    queryKey: ["alerts", "active", cell.cell_id, cell.vendor],
    queryFn:  () => getActiveAlerts({ cell_id: cell.cell_id, vendor: cell.vendor, page_size: 5 }),
  });

  const kpis       = snapshot?.kpis ?? {};
  const thresholds = snapshot?.thresholds ?? {};
  const kpiKeys    = Object.keys(kpis);
  const alerts     = alertData?.items ?? (Array.isArray(alertData) ? alertData : []);

  return (
    <aside
      className="w-[420px] flex-shrink-0 border-l border-ran-border bg-ran-surface
                 flex flex-col overflow-hidden animate-slide-in"
    >
      {/* ── Header ── */}
      <div className="flex items-start justify-between px-5 py-4 border-b border-ran-border bg-ran-card">
        <div>
          <p className="font-mono text-sm font-bold text-white">{cell.cell_id}</p>
          <div className="flex items-center gap-2 mt-1">
            <span
              className="text-[10px] px-2 py-0.5 rounded border capitalize font-medium"
              style={{ color: vendorColor, borderColor: `${vendorColor}40`, background: `${vendorColor}15` }}
            >
              {cell.vendor}
            </span>
            {cell.region  && <span className="text-[10px] text-ran-muted">{cell.region}</span>}
            {cell.cluster && <span className="text-[10px] text-ran-muted">· {cell.cluster}</span>}
          </div>
          {cell.last_seen && (
            <p className="text-[10px] text-ran-muted mt-1 flex items-center gap-1">
              <Clock className="w-2.5 h-2.5" />
              {new Date(cell.last_seen).toLocaleString()}
            </p>
          )}
        </div>
        <button
          onClick={onClose}
          className="text-ran-muted hover:text-white transition-colors p-1"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {/* ── Quick actions ── */}
      <div className="flex gap-2 px-5 py-3 border-b border-ran-border">
        <button
          onClick={() => navigate(`/rca?cell_id=${cell.cell_id}&vendor=${cell.vendor}`)}
          className="flex items-center gap-1.5 px-3 py-1.5 bg-ran-accent/15 border border-ran-accent/30
                     rounded-lg text-xs text-ran-accent hover:bg-ran-accent/25 transition-colors"
        >
          <Search className="w-3 h-3" /> Run RCA
        </button>
        <button
          onClick={() => navigate(`/prediction?cell_id=${cell.cell_id}&vendor=${cell.vendor}`)}
          className="flex items-center gap-1.5 px-3 py-1.5 bg-ran-surface border border-ran-border
                     rounded-lg text-xs text-ran-muted hover:text-ran-text hover:border-ran-accent/40 transition-colors"
        >
          <TrendingUp className="w-3 h-3" /> Forecast
        </button>
        <button
          onClick={() => navigate(`/copilot?cell_id=${cell.cell_id}&vendor=${cell.vendor}`)}
          className="flex items-center gap-1.5 px-3 py-1.5 bg-indigo-500/10 border border-indigo-500/25
                     rounded-lg text-xs text-indigo-400 hover:bg-indigo-500/20 transition-colors"
        >
          <BotMessageSquare className="w-3 h-3" /> Ask Copilot
        </button>
        <button
          onClick={() => navigate(`/alerts?cell_id=${cell.cell_id}`)}
          className="flex items-center gap-1.5 px-3 py-1.5 bg-ran-surface border border-ran-border
                     rounded-lg text-xs text-ran-muted hover:text-ran-text hover:border-ran-accent/40 transition-colors"
        >
          <Bell className="w-3 h-3" />
          Alerts
          {alerts.length > 0 && (
            <span className="text-[9px] bg-ran-danger text-white rounded-full px-1 font-bold">
              {alerts.length}
            </span>
          )}
        </button>
      </div>

      <div className="flex-1 overflow-y-auto">
        {/* ── KPI Snapshot ── */}
        <section className="px-5 py-4 border-b border-ran-border">
          <h3 className="text-xs font-semibold text-ran-muted uppercase tracking-wider mb-3 flex items-center gap-1.5">
            <Activity className="w-3.5 h-3.5" /> KPI Snapshot
          </h3>
          {kpiKeys.length === 0 ? (
            <p className="text-xs text-ran-muted">No KPI data available.</p>
          ) : (
            <div className="grid grid-cols-2 gap-2">
              {kpiKeys.map((k) => (
                <KpiCard
                  key={k}
                  name={k}
                  value={kpis[k]}
                  threshold={thresholds[k]}
                />
              ))}
            </div>
          )}
        </section>

        {/* ── Timeseries ── */}
        <section className="px-5 py-4 border-b border-ran-border">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-xs font-semibold text-ran-muted uppercase tracking-wider flex items-center gap-1.5">
              <TrendingUp className="w-3.5 h-3.5" /> 24-Hour Trend
            </h3>
            <select
              value={kpiName}
              onChange={(e) => setKpiName(e.target.value)}
              className="bg-ran-bg border border-ran-border rounded px-2 py-1 text-xs
                         text-ran-text focus:outline-none focus:border-ran-accent"
            >
              {(kpiKeys.length > 0 ? kpiKeys : Object.keys(KPI_LABELS)).map((k) => (
                <option key={k} value={k}>
                  {KPI_LABELS[k]?.label ?? k}
                </option>
              ))}
            </select>
          </div>
          <TimeseriesChart
            cellId={cell.cell_id}
            vendor={cell.vendor}
            kpiName={kpiName}
            color={vendorColor}
          />
        </section>

        {/* ── Active Alerts ── */}
        <section className="px-5 py-4">
          <h3 className="text-xs font-semibold text-ran-muted uppercase tracking-wider mb-3 flex items-center gap-1.5">
            <AlertTriangle className="w-3.5 h-3.5" /> Active Alerts
          </h3>
          {alerts.length === 0 ? (
            <p className="text-xs text-ran-muted">No active alerts for this cell.</p>
          ) : (
            <div className="space-y-2">
              {alerts.map((a: any, i: number) => (
                <div
                  key={a.alert_id ?? i}
                  className={clsx(
                    "rounded-lg border p-2.5 text-xs",
                    a.severity === "critical" ? "border-ran-danger/30  bg-ran-danger/5"  :
                    a.severity === "major"    ? "border-ran-warning/30 bg-ran-warning/5" :
                                               "border-ran-border     bg-ran-surface"
                  )}
                >
                  <div className="flex items-center gap-2 mb-1">
                    <span className={clsx(
                      "text-[9px] px-1.5 py-0.5 rounded border font-bold uppercase",
                      a.severity === "critical" ? "text-ran-danger  border-ran-danger/40"  :
                      a.severity === "major"    ? "text-ran-warning border-ran-warning/40" :
                                                 "text-ran-muted   border-ran-border"
                    )}>
                      {a.severity}
                    </span>
                    <span className="text-ran-muted">{a.rule_name ?? a.rule_id ?? "Alert"}</span>
                  </div>
                  {a.diagnosis && (
                    <p className="text-ran-text leading-relaxed">{a.diagnosis}</p>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </aside>
  );
}
