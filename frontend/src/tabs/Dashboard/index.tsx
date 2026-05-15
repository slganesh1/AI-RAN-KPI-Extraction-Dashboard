import React from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import {
  LayoutDashboard, Radio, Bell, Shield, TrendingUp,
  AlertOctagon, AlertTriangle, Activity, Map, Search,
  BotMessageSquare, ArrowRight, Zap,
} from "lucide-react";
import { getNetworkSummary, getAlertStats, listCells, getWorstCells } from "../../api/client";
import { format } from "date-fns";
import clsx from "clsx";

function computeHealthScore(summary: any): number {
  const vendors = Object.values(summary?.vendors ?? {}) as any[];
  if (!vendors.length) return 0;
  const avg = (key: string) => {
    const vals = vendors.map((v) => v[key]).filter((x) => x != null);
    return vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : null;
  };
  const sinr = avg("sinr_db");
  const cssr = avg("cssr_pct");
  const drop = avg("drop_call_rate_pct");

  let score = 100;
  if (sinr != null) score -= Math.max(0, (10 - sinr) * 3);
  if (cssr != null) score -= Math.max(0, (98 - cssr) * 5);
  if (drop != null) score -= Math.min(40, drop * 20);
  return Math.round(Math.max(0, Math.min(100, score)));
}

function HealthRing({ score }: { score: number }) {
  const color =
    score >= 80 ? "text-ran-success" : score >= 60 ? "text-ran-warning" : "text-ran-danger";
  const stroke =
    score >= 80 ? "#10b981" : score >= 60 ? "#f59e0b" : "#ef4444";
  const r = 36;
  const circ = 2 * Math.PI * r;
  const dash = (score / 100) * circ;

  return (
    <div className="flex flex-col items-center">
      <svg width="96" height="96" className="-rotate-90">
        <circle cx="48" cy="48" r={r} fill="none" stroke="currentColor" strokeWidth="6"
          className="text-ran-border" />
        <circle cx="48" cy="48" r={r} fill="none" stroke={stroke} strokeWidth="6"
          strokeDasharray={`${dash} ${circ}`} strokeLinecap="round"
          style={{ transition: "stroke-dasharray 0.8s ease" }} />
      </svg>
      <div className="mt-[-64px] flex flex-col items-center">
        <span className={clsx("text-2xl font-bold tabular-nums", color)}>{score}</span>
        <span className="text-[10px] text-ran-muted mt-0.5">/ 100</span>
      </div>
      <div className="mt-8" />
    </div>
  );
}

function StatCard({
  label, value, sub, color, icon: Icon, onClick,
}: {
  label: string; value: string | number; sub?: string;
  color: string; icon: React.FC<any>; onClick?: () => void;
}) {
  return (
    <div
      onClick={onClick}
      className={clsx(
        "bg-ran-card border border-ran-border rounded-xl p-5 flex flex-col gap-2",
        onClick && "cursor-pointer hover:border-ran-accent/50 transition-colors"
      )}
    >
      <div className="flex items-center justify-between">
        <span className="text-xs text-ran-muted">{label}</span>
        <Icon className={clsx("w-4 h-4", color)} />
      </div>
      <span className={clsx("text-3xl font-bold tabular-nums", color)}>{value}</span>
      {sub && <span className="text-[11px] text-ran-muted">{sub}</span>}
    </div>
  );
}

export default function Dashboard() {
  const navigate = useNavigate();

  const { data: summary } = useQuery({
    queryKey: ["network-summary"],
    queryFn: () => getNetworkSummary(),
    refetchInterval: 60_000,
  });

  const { data: stats } = useQuery({
    queryKey: ["alert-stats"],
    queryFn: () => getAlertStats(),
    refetchInterval: 30_000,
  });

  const { data: cellsData } = useQuery({
    queryKey: ["cells-count"],
    queryFn: () => listCells({ page_size: 1 }),
    refetchInterval: 120_000,
  });

  const { data: worstData } = useQuery({
    queryKey: ["worst-cells-sinr"],
    queryFn: () => getWorstCells({ kpi_name: "sinr_db", limit: 5 }),
    refetchInterval: 60_000,
  });

  const _summary = summary as any;
  const _stats   = stats   as any;
  const _cells   = cellsData as any;
  const _worst   = worstData as any;

  const healthScore  = computeHealthScore(_summary);
  const totalCells   = _cells?.pagination?.total ?? _cells?.total ?? "—";
  const critical     = _stats?.by_severity?.critical ?? 0;
  const major        = _stats?.by_severity?.major    ?? 0;
  const totalAlerts  = (_stats?.active_count ?? critical + major);
  const worstCells: any[] = _worst?.cells ?? _worst?.worst_cells ?? [];

  const vendors = Object.entries(_summary?.vendors ?? {}) as [string, any][];

  const QUICK_ACTIONS = [
    { label: "Live KPIs",    icon: Activity,        path: "/realtime",  color: "bg-ran-accent/10 border-ran-accent/30 text-ran-accent" },
    { label: "Cell Map",     icon: Map,             path: "/map",       color: "bg-ran-success/10 border-ran-success/30 text-ran-success" },
    { label: "Run RCA",      icon: Search,          path: "/rca",       color: "bg-ran-warning/10 border-ran-warning/30 text-ran-warning" },
    { label: "Prediction",   icon: TrendingUp,      path: "/prediction",color: "bg-purple-500/10 border-purple-500/30 text-purple-400" },
    { label: "AI Copilot",   icon: BotMessageSquare,path: "/copilot",   color: "bg-ran-accent/10 border-ran-accent/30 text-ran-accent" },
    { label: "Alerts",       icon: Bell,            path: "/alerts",    color: "bg-ran-danger/10 border-ran-danger/30 text-ran-danger" },
  ];

  return (
    <div className="p-6 space-y-6 fade-in">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold text-ran-text flex items-center gap-2">
            <LayoutDashboard className="w-5 h-5 text-ran-accent" />
            Network Operations Dashboard
          </h1>
          <p className="text-ran-muted text-sm mt-0.5">
            {format(new Date(), "EEEE, d MMM yyyy · HH:mm")} — live overview
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs text-ran-muted bg-ran-card border border-ran-border px-3 py-1.5 rounded-lg">
          <Zap className="w-3.5 h-3.5 text-ran-accent" />
          Auto-refreshing
        </div>
      </div>

      {/* Top stat cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <StatCard label="Total Cells"      value={totalCells}   sub="monitored sites"
          color="text-ran-accent"   icon={Radio}         onClick={() => navigate("/cells")} />
        <StatCard label="Critical Alerts"  value={critical}     sub={`${major} major pending`}
          color={critical > 0 ? "text-ran-danger" : "text-ran-success"}
          icon={AlertOctagon}  onClick={() => navigate("/alerts")} />
        <StatCard label="Total Active"     value={totalAlerts}  sub="alerts right now"
          color={totalAlerts > 0 ? "text-ran-warning" : "text-ran-success"}
          icon={Bell}          onClick={() => navigate("/alerts")} />
        <StatCard label="Active Vendors"   value={vendors.length || 3} sub="Ericsson · Nokia · Huawei"
          color="text-ran-text"   icon={Shield} />
      </div>

      {/* Middle row: health ring + vendor KPIs + worst cells */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">

        {/* Network Health */}
        <div className="bg-ran-card border border-ran-border rounded-xl p-5 flex flex-col items-center justify-center gap-1">
          <p className="text-xs text-ran-muted uppercase tracking-wider mb-2">Network Health Score</p>
          <HealthRing score={healthScore} />
          <p className={clsx(
            "text-xs font-medium",
            healthScore >= 80 ? "text-ran-success" : healthScore >= 60 ? "text-ran-warning" : "text-ran-danger"
          )}>
            {healthScore >= 80 ? "Healthy" : healthScore >= 60 ? "Degraded" : "Critical"}
          </p>
        </div>

        {/* Vendor KPI snapshot */}
        <div className="bg-ran-card border border-ran-border rounded-xl p-5">
          <p className="text-xs text-ran-muted uppercase tracking-wider mb-3">Vendor KPI Snapshot</p>
          {vendors.length === 0 ? (
            <p className="text-xs text-ran-muted text-center py-6">No data — start the KPI simulator</p>
          ) : (
            <div className="space-y-4">
              {vendors.map(([vendor, kpis]) => (
                <div key={vendor}>
                  <p className="text-[11px] font-medium text-ran-text capitalize mb-1.5">{vendor}</p>
                  <div className="grid grid-cols-2 gap-x-4 gap-y-1">
                    {[
                      { k: "sinr_db",             label: "SINR",    unit: "dB",   good: (v: number) => v >= 10 },
                      { k: "cssr_pct",             label: "CSSR",    unit: "%",    good: (v: number) => v >= 98 },
                      { k: "prb_utilization_pct",  label: "PRB",     unit: "%",    good: (v: number) => v < 70 },
                      { k: "drop_call_rate_pct",   label: "Drop",    unit: "%",    good: (v: number) => v < 0.5 },
                    ].map(({ k, label, unit, good }) => {
                      const val = kpis[k];
                      return (
                        <div key={k} className="flex items-center justify-between text-[11px]">
                          <span className="text-ran-muted">{label}</span>
                          <span className={clsx(
                            "font-mono tabular-nums",
                            val == null ? "text-ran-muted" :
                            good(val) ? "text-ran-success" : "text-ran-warning"
                          )}>
                            {val != null ? `${val.toFixed(1)}${unit}` : "—"}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Alert severity breakdown */}
        <div className="bg-ran-card border border-ran-border rounded-xl p-5">
          <p className="text-xs text-ran-muted uppercase tracking-wider mb-3">Alert Breakdown</p>
          <div className="space-y-3">
            {[
              { label: "Critical", key: "critical", color: "bg-ran-danger",  text: "text-ran-danger" },
              { label: "Major",    key: "major",    color: "bg-ran-warning", text: "text-ran-warning" },
              { label: "Minor",    key: "minor",    color: "bg-ran-accent",  text: "text-ran-accent" },
            ].map(({ label, key, color, text }) => {
              const count = _stats?.by_severity?.[key] ?? 0;
              const max   = Math.max(critical, major, _stats?.by_severity?.minor ?? 0, 1);
              return (
                <div key={key}>
                  <div className="flex items-center justify-between text-xs mb-1">
                    <span className="text-ran-muted">{label}</span>
                    <span className={clsx("font-bold tabular-nums", text)}>{count}</span>
                  </div>
                  <div className="w-full h-2 rounded-full bg-ran-surface overflow-hidden">
                    <div
                      className={clsx("h-full rounded-full transition-all", color)}
                      style={{ width: `${(count / max) * 100}%` }}
                    />
                  </div>
                </div>
              );
            })}
            <div className="pt-2 border-t border-ran-border text-xs text-ran-muted">
              Last 24h: <span className="text-ran-text font-medium">{_stats?.last_24h ?? "—"}</span>
            </div>
          </div>
        </div>
      </div>

      {/* Worst cells */}
      <div className="bg-ran-card border border-ran-border rounded-xl p-5">
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-sm font-semibold text-ran-text flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-ran-warning" />
            Worst Performing Cells (SINR)
          </h3>
          <button
            onClick={() => navigate("/cells")}
            className="text-xs text-ran-accent hover:underline flex items-center gap-1"
          >
            View all <ArrowRight className="w-3 h-3" />
          </button>
        </div>
        {worstCells.length === 0 ? (
          <p className="text-xs text-ran-muted text-center py-6">No cell data available</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-ran-border text-ran-muted text-left">
                  <th className="py-2 pr-4">Cell ID</th>
                  <th className="py-2 pr-4">Vendor</th>
                  <th className="py-2 pr-4">SINR (dB)</th>
                  <th className="py-2">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-ran-border/50">
                {worstCells.slice(0, 5).map((c: any) => {
                  const sinr = c.sinr_db ?? c.value;
                  const bad  = sinr < 0;
                  const warn = sinr < 5;
                  return (
                    <tr key={`${c.cell_id}-${c.vendor}`}
                      className="hover:bg-ran-surface/40 cursor-pointer"
                      onClick={() => navigate("/cells")}>
                      <td className="py-2.5 pr-4 font-mono text-ran-text">{c.cell_id}</td>
                      <td className="py-2.5 pr-4 capitalize text-ran-muted">{c.vendor}</td>
                      <td className={clsx("py-2.5 pr-4 font-mono font-bold tabular-nums",
                        bad ? "text-ran-danger" : warn ? "text-ran-warning" : "text-ran-success")}>
                        {sinr?.toFixed(1) ?? "—"}
                      </td>
                      <td className="py-2.5">
                        <span className={clsx("px-2 py-0.5 rounded text-[10px] font-medium",
                          bad  ? "bg-ran-danger/10 text-ran-danger"   :
                          warn ? "bg-ran-warning/10 text-ran-warning" :
                                 "bg-ran-success/10 text-ran-success")}>
                          {bad ? "Critical" : warn ? "Degraded" : "OK"}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Quick actions */}
      <div>
        <p className="text-xs text-ran-muted uppercase tracking-wider mb-3">Quick Actions</p>
        <div className="grid grid-cols-3 md:grid-cols-6 gap-3">
          {QUICK_ACTIONS.map(({ label, icon: Icon, path, color }) => (
            <button
              key={path}
              onClick={() => navigate(path)}
              className={clsx(
                "flex flex-col items-center gap-2 p-4 rounded-xl border transition-all hover:scale-105",
                color
              )}
            >
              <Icon className="w-5 h-5" />
              <span className="text-xs font-medium">{label}</span>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
